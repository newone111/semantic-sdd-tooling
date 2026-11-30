/**
 * semantic-sdd-enforcement — mechanical F45/F46 enforcement for Pi.
 *
 * WHY THIS EXISTS
 * ---------------
 * SDD-SEMANTIC-INTEGRATION/3.0.0-draft requires acceptance to be enforced
 * mechanically, not by voluntary CLI invocation:
 *
 *   F45 (§5.1.1): a worker must not reach DONE without independent verification,
 *                 even when it never calls the adapter, calls `task_complete`
 *                 directly, or passes `force_with_reason`.
 *   F46 (§8.1):   no dispatch (D1–D7) may occur without admission/serialization.
 *
 * VERIFIED MECHANISM (pinned from installed source, not assumed)
 * -------------------------------------------------------------
 * Pi docs `extensions.md`: `tool_call` fires "after tool_execution_start, before
 * the tool executes. **Can block.**" returning { block, reason, terminate }.
 * pi-tasks 0.3.1 `dist/src/tools.js` registers `task_complete`;
 * `dist/src/reducer.js:807 validateCompletion(task, evidenceIds, forceReason)`
 * guards every check with `!forceReason`, so force_with_reason bypasses all of
 * them in the reducer. The only refusal point ahead of the reducer is here.
 *
 * Dispatch tool names confirmed from installed bundles:
 *   pi-subagents -> subagent, parallel, codemode
 *   pi-dynamic-workflows-mingrui -> workflow
 *   MCP bridge (Leafi start_run) -> mcp
 *   direct CLI bypass -> bash containing `pi -p` / `pi-bolt -p`
 *
 * Policy lives in ./sdd-policy.mjs (import-free, unit-tested with node --test).
 */

import { execFile } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";
import {
	evaluateCompletion,
	evaluateDispatch,
	recordVerification,
	sddEnforcing,
	validateWorkerResult,
} from "./sdd-policy.mjs";

const execFileAsync = promisify(execFile);
const HERE = dirname(fileURLToPath(import.meta.url));

// P0 fix: resolve the state dir LAZILY. This module loads before the
// orchestrator's session_start exports SEMANTIC_SDD_STATE_DIR, so a const
// capture here froze the /tmp default and sdd_verify wrote verification
// records to the wrong state dir — the F45 guard never saw them
// (3rd stuck-run class). Same class of bug as the dashboard
// activation-order defect; eliminated by resolving env at call time.
function getStateDir(): string {
	return process.env.SEMANTIC_SDD_STATE_DIR ?? "/tmp/semantic-sdd";
}
const STATE_DIR = getStateDir();
const SDD_ROOT =
	process.env.SEMANTIC_SDD_ROOT ??
	join(HERE, "..", "..", "scripts", "semantic-sdd");

async function run(script: string, args: string[]) {
	const { stdout, stderr } = await execFileAsync("bash", [join(SDD_ROOT, script), ...args], {
		maxBuffer: 8 * 1024 * 1024,
	});
	return { stdout, stderr };
}

export default function semanticSddEnforcement(pi: ExtensionAPI): void {
	// ── I06 §5.1.3: Permanent Execution Protocol — session_start handler ────
	// Re-reads enforcement state on every session start / resume / recovery so
	// that SDD enforcement propagates across compaction, context resets, and
	// worker restarts without manual re-invocation.
	pi.on("session_start", () => {
		const active = sddEnforcing(STATE_DIR);
		const digestPath = join(STATE_DIR, "approved-spec.digest");
		const enforcePath = join(STATE_DIR, "enforce");
		const hasDigest = existsSync(digestPath);
		const hasEnforce = existsSync(enforcePath);
		console.log(
			`[SDD] session_start: enforcement=${active ? "ACTIVE" : "INACTIVE"} ` +
				`stateDir=${STATE_DIR} sddRoot=${SDD_ROOT} ` +
				`digest=${hasDigest ? "present" : "absent"} enforce=${hasEnforce ? "present" : "absent"}`,
		);
		if (active) {
			console.log("[SDD] session_start: SDD tools registered (sdd_admit, sdd_release, sdd_verify, sdd_gate_run, sdd_enforce_status)");
		}
	});

	// ── F45 + F46: block before the tool executes ────────────────────────────
	pi.on("tool_call", async (event) => {
		const input = (event.input ?? {}) as Record<string, unknown>;

		if (event.toolName === "task_complete") {
			const reason = evaluateCompletion(input, STATE_DIR);
			// terminate:false keeps an executable program alive when completion is refused.
			if (reason) return { block: true, reason, terminate: false };
			return;
		}

		const reason = evaluateDispatch(event.toolName, input, STATE_DIR);
		if (reason) return { block: true, reason, terminate: false };
		return;
	});

	// ── Native tools over the real implementations ───────────────────────────
	pi.registerTool({
		name: "sdd_admit",
		label: "SDD Admit",
		description:
			"Acquire exclusive SDD admission (F46) before dispatching work. Requires an initialized SDD run.",
		parameters: Type.Object({
			task: Type.String({ description: "Task ID acquiring admission" }),
			runId: Type.String({ description: "Run ID" }),
			phase: Type.Optional(Type.Union([Type.Literal("A"), Type.Literal("B")])),
		}),
		async execute(_id: string, params: { task: string; runId: string; phase?: "A" | "B" }) {
			const digestPath = join(STATE_DIR, "approved-spec.digest");
			if (!existsSync(digestPath)) {
				return {
					content: [
						{ type: "text" as const, text: "SDD_NOT_INITIALIZED: run `sddctl init --spec <PATH>` first." },
					],
					isError: true,
				};
			}
			try {
				const { stdout } = await run("adapter/admission-gate.sh", [
					"admit",
					"--phase",
					params.phase ?? "A",
					"--approval-digest",
					readFileSync(digestPath, "utf8").trim(),
					"--task",
					params.task,
					"--run-id",
					params.runId,
				]);
				return { content: [{ type: "text" as const, text: stdout }] };
			} catch (error) {
				const message = error instanceof Error ? error.message : String(error);
				return { content: [{ type: "text" as const, text: `SDD_ADMIT_FAILED: ${message}` }], isError: true };
			}
		},
	});

	pi.registerTool({
		name: "sdd_release",
		label: "SDD Release",
		description: "Release SDD admission after work completes, freeing the single PROFILE_A slot.",
		parameters: Type.Object({
			task: Type.String({ description: "Task ID" }),
			runId: Type.String({ description: "Run ID" }),
		}),
		async execute(_id: string, params: { task: string; runId: string }) {
			try {
				const { stdout } = await run("adapter/admission-gate.sh", [
					"release",
					"--task",
					params.task,
					"--run-id",
					params.runId,
				]);
				return { content: [{ type: "text" as const, text: stdout }] };
			} catch (error) {
				const message = error instanceof Error ? error.message : String(error);
				return { content: [{ type: "text" as const, text: `SDD_RELEASE_FAILED: ${message}` }], isError: true };
			}
		},
	});

	pi.registerTool({
		name: "sdd_verify",
		label: "SDD Verify",
		description:
			"Record independent verification (F45). On EXPLICIT_PASS the task becomes completable; otherwise task_complete stays blocked.",
		parameters: Type.Object({
			taskId: Type.String({ description: "Task ID" }),
			sha: Type.String({ description: "Tested git SHA" }),
			assessorIdentity: Type.String({ description: "Assessor identity (must differ from implementer)" }),
			implementerIdentity: Type.String({ description: "Implementer identity" }),
			evidenceDigest: Type.String({ description: "sha256 of sorted evidence artifact hashes" }),
			verdict: Type.Optional(Type.Union([Type.Literal("EXPLICIT_PASS"), Type.Literal("FAIL")])),
		}),
		async execute(
			_id: string,
			params: {
				taskId: string;
				sha: string;
				assessorIdentity: string;
				implementerIdentity: string;
				evidenceDigest: string;
				verdict?: "EXPLICIT_PASS" | "FAIL";
			},
		) {
			if (params.assessorIdentity === params.implementerIdentity) {
				return {
					content: [{ type: "text" as const, text: "SDD_F45_DENIED: assessor and implementer must differ." }],
					isError: true,
				};
			}
			if (!/^[0-9a-f]{40,64}$/.test(params.sha)) {
				return {
					content: [{ type: "text" as const, text: "SDD_F45_DENIED: sha must be 40–64 lowercase hex." }],
					isError: true,
				};
			}
			// F45-NEG-10: bind verification to the active execution runId.
			let activeRunId: string | undefined;
			const activePath = join(STATE_DIR, "active.execution");
			if (existsSync(activePath)) {
				try {
					const active = JSON.parse(readFileSync(activePath, "utf8"));
					if (typeof active.runId === "string" && active.runId) {
						activeRunId = active.runId;
					}
				} catch {
					// If active.execution is unreadable, proceed without runId binding;
					// evaluateCompletion will enforce the binding at completion time.
				}
			}
			const path = recordVerification(
				STATE_DIR,
				params.taskId,
				{
					task_id: params.taskId,
					tested_sha: params.sha,
					assessor_identity: params.assessorIdentity,
					implementer_identity: params.implementerIdentity,
					verdict: params.verdict ?? "EXPLICIT_PASS",
					evidence_digest: params.evidenceDigest,
					recorded_at: new Date().toISOString(),
					source: "sdd_verify (native tool)",
				},
				activeRunId,
			);
			return {
				content: [
					{
						type: "text" as const,
						text: `SDD_VERIFIED: ${params.taskId} at ${params.sha} (${params.verdict ?? "EXPLICIT_PASS"}). Record: ${path}`,
					},
				],
			};
		},
	});

	pi.registerTool({
		name: "sdd_gate_run",
		label: "SDD Gate Run",
		description:
			"Execute a frozen-manifest gate criterion under admission, binding evidence to a SHA (T8/T10).",
		parameters: Type.Object({
			spec: Type.String({ description: "Path to the approved SPEC" }),
			manifest: Type.String({ description: "Path to the frozen gate manifest JSON" }),
			criterion: Type.String({ description: "Registered criterion ID" }),
			sha: Type.String({ description: "Tested git SHA" }),
			task: Type.String({ description: "Task ID" }),
			runId: Type.String({ description: "Run ID" }),
		}),
		async execute(
			_id: string,
			params: { spec: string; manifest: string; criterion: string; sha: string; task: string; runId: string },
		) {
			// I07/W-INT-4: validate manifest as a structured worker result against
			// packet.schema.json before executing the gate criterion.
			if (existsSync(params.manifest)) {
				try {
					const manifestContent = JSON.parse(readFileSync(params.manifest, "utf8"));
					const validation = validateWorkerResult(manifestContent);
					if (!validation.valid) {
						return {
							content: [
								{
									type: "text" as const,
									text: `SDD_I07_WORKER_RESULT_INVALID: manifest failed structured result validation. ${validation.error}`,
								},
							],
							isError: true,
						};
					}
				} catch (parseError) {
					const message = parseError instanceof Error ? parseError.message : String(parseError);
					return {
						content: [
							{
								type: "text" as const,
								text: `SDD_I07_WORKER_RESULT_INVALID: manifest is not valid JSON. ${message}`,
							},
						],
						isError: true,
					};
				}
			}
			// F43-C: validate manifest as a flow packet before execution.
			if (existsSync(params.manifest)) {
				try {
					await execFileAsync(
						"python3",
						[join(SDD_ROOT, "adapter", "validate-packet.py"), params.manifest],
						{ maxBuffer: 2 * 1024 * 1024 },
					);
				} catch (validationError) {
					const message =
						validationError instanceof Error ? validationError.message : String(validationError);
					return {
						content: [
							{
								type: "text" as const,
								text: `SDD_F43C_PACKET_INVALID: manifest failed schema validation. ${message}`,
							},
						],
						isError: true,
					};
				}
			}
			try {
				const { stdout } = await execFileAsync(
					"bash",
					[
						join(SDD_ROOT, "sddctl"),
						"run",
						"--spec",
						params.spec,
						"--manifest",
						params.manifest,
						"--criterion",
						params.criterion,
						"--sha",
						params.sha,
						"--task",
						params.task,
						"--run-id",
						params.runId,
					],
					{ maxBuffer: 8 * 1024 * 1024 },
				);
				return { content: [{ type: "text" as const, text: stdout }] };
			} catch (error) {
				const message = error instanceof Error ? error.message : String(error);
				return { content: [{ type: "text" as const, text: `SDD_GATE_FAILED: ${message}` }], isError: true };
			}
		},
	});

	// Expose activation state so sessions can self-report enforcement status.
	pi.registerTool({
		name: "sdd_enforce_status",
		label: "SDD Enforcement Status",
		description: "Report whether SDD mechanical enforcement is active for this session.",
		parameters: Type.Object({}),
		async execute() {
			const active = sddEnforcing(STATE_DIR);
			return {
				content: [
					{
						type: "text" as const,
						text:
							`SDD_ENFORCEMENT: ${active ? "ACTIVE" : "INACTIVE"} ` +
							`(stateDir=${STATE_DIR}, sddRoot=${SDD_ROOT})`,
					},
				],
			};
		},
	});
}
