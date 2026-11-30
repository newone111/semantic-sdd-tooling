/**
 * semantic-sdd-orchestrate — automatic SPEC execution orchestration for Pi.
 *
 * WHY THIS EXISTS
 * ---------------
 * The operator must be able to say "Implement SPEC <path>" (or run
 * `/sdd run <spec-path>`) without manually sourcing an env script,
 * constructing manifests/DAGs, computing digests, or invoking the
 * supervisor. This extension reuses the EXISTING mechanisms only:
 *   - sddctl (init / run / status / resume / audit)
 *   - dag-runner.py (the supervisor loop)
 *   - F45/F46 enforcement (sdd-enforcement.ts)
 * No new supervisor, DAG engine, verification or governance layer.
 *
 * Auto-activation: on session_start, if the project root contains a
 * Semantic SDD pin (.semantic-sdd-local) or a tooling sibling exists,
 * SEMANTIC_SDD_STATE_DIR / SEMANTIC_SDD_ROOT are exported so every
 * sddctl invocation and the enforcement extension resolve correctly.
 * Enforcement itself stays dormant unless markers exist (sddEnforcing).
 *
 * Artifact discovery (A03/A15): for `run`, the orchestrator looks for
 * an existing manifest/DAG next to the SPEC (manifest.json, tasks.json,
 * <spec-stem>.manifest.json / <spec-stem>.tasks.json). Existing valid
 * artifacts are reused; if none exist, the operator is asked (single
 * approval, A05) and artifacts are generated from the SPEC's stated
 * verification contract — missing criteria fail explicitly (A04).
 */

import { execFile, spawn } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { promisify } from "node:util";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";
import semanticSddDashboard from "./sdd-dashboard.ts";
import semanticSddReview from "./sdd-review.ts";

const execFileAsync = promisify(execFile);

function resolveToolingRoot(projectRoot: string): string | null {
	if (process.env.SEMANTIC_SDD_TOOLING_ROOT && existsSync(join(process.env.SEMANTIC_SDD_TOOLING_ROOT, "scripts", "semantic-sdd", "sddctl"))) {
		return process.env.SEMANTIC_SDD_TOOLING_ROOT;
	}
	// Machine-local pin: line 1 = tooling path, line 2 = pinned SHA.
	const pin = join(projectRoot, ".semantic-sdd-local");
	if (existsSync(pin)) {
		const tooling = readFileSync(pin, "utf8").split("\n")[0]?.trim();
		if (tooling && existsSync(join(tooling, "scripts", "semantic-sdd", "sddctl"))) return tooling;
	}
	// Default sibling layout: <parent>/semantic-sdd-tooling.
	const sibling = join(dirname(projectRoot), "semantic-sdd-tooling");
	if (existsSync(join(sibling, "scripts", "semantic-sdd", "sddctl"))) return sibling;
	return null;
}

function resolveSddRoot(toolingRoot: string): string {
	// Prefer the env-script contract; fall back to the checkout path.
	const viaRoot = join(toolingRoot, "scripts", "semantic-sdd");
	return existsSync(join(viaRoot, "sddctl")) ? viaRoot : join(toolingRoot, "scripts", "semantic-sdd");
}

function findExisting(specPath: string, name: string): string | null {
	const dir = dirname(specPath);
	const stem = specPath.replace(/\.[^.]+$/, "");
	for (const candidate of [join(dir, name), `${stem}.${name}`]) {
		if (existsSync(candidate)) return candidate;
	}
	return null;
}

export default function semanticSddOrchestrate(pi: ExtensionAPI): void {
	semanticSddDashboard(pi);
	semanticSddReview(pi);

	// ── A01: automatic activation — no manual env sourcing ────────────────
	pi.on("session_start", () => {
		const projectRoot = process.cwd();
		const toolingRoot = resolveToolingRoot(projectRoot);
		if (!toolingRoot) return; // ordinary non-SDD project: do nothing (A12)
		const sddRoot = resolveSddRoot(toolingRoot);
		if (!process.env.SEMANTIC_SDD_ROOT) process.env.SEMANTIC_SDD_ROOT = sddRoot;
		if (!process.env.SEMANTIC_SDD_PROJECT_ROOT) process.env.SEMANTIC_SDD_PROJECT_ROOT = projectRoot;
		if (!process.env.SEMANTIC_SDD_STATE_DIR) process.env.SEMANTIC_SDD_STATE_DIR = join(projectRoot, ".semantic-sdd-state");
		if (!process.env.SEMANTIC_SDD_LEAFI_ROOT) {
			const leafi = join(toolingRoot, "vendor", "pi-leafi");
			if (existsSync(leafi)) process.env.SEMANTIC_SDD_LEAFI_ROOT = leafi;
		}
		console.log(
			`[SDD-orchestrate] active: sddRoot=${process.env.SEMANTIC_SDD_ROOT} stateDir=${process.env.SEMANTIC_SDD_STATE_DIR} tooling=${toolingRoot} (use /sdd run <spec-path> or ask: "Implement SPEC <path>")`,
		);
	});

	// Shared runner: execute sddctl with the resolved per-repo environment.
	async function sddctl(args: string[], projectRoot: string): Promise<{ ok: boolean; out: string }> {
		const toolingRoot = resolveToolingRoot(projectRoot);
		if (!toolingRoot) return { ok: false, out: "SDD_TOOLING_NOT_FOUND: no .semantic-sdd-local pin or sibling tooling checkout" };
		const sddRoot = resolveSddRoot(toolingRoot);
		const env = {
			...process.env,
			SEMANTIC_SDD_ROOT: sddRoot,
			SEMANTIC_SDD_PROJECT_ROOT: projectRoot,
			SEMANTIC_SDD_STATE_DIR: process.env.SEMANTIC_SDD_STATE_DIR ?? join(projectRoot, ".semantic-sdd-state"),
		};
		try {
			const { stdout, stderr } = await execFileAsync("bash", [join(sddRoot, "sddctl"), ...args], {
				cwd: projectRoot,
				env,
				maxBuffer: 16 * 1024 * 1024,
			});
			return { ok: true, out: (stdout + (stderr ? `\n${stderr}` : "")).trim() };
		} catch (error) {
			const e = error as { stdout?: string; stderr?: string; message?: string };
			return { ok: false, out: (e.stdout ?? "") + (e.stderr ?? "") + (e.message ?? "") };
		}
	}

	// Core orchestration for "run": init → artifact discovery → supervisor start.
	async function orchestrateRun(specArg: string, projectRoot: string): Promise<string> {
		const lines: string[] = [];
		const specPath = specArg.startsWith("/") ? specArg : join(projectRoot, specArg);
		if (!existsSync(specPath)) return `SPEC_NOT_FOUND: ${specPath}`;

		// 1. Version pin validation + init (approval binding, A05: existing approval reused).
		const init = await sddctl(["init", "--spec", specPath], projectRoot);
		lines.push(init.out);
		if (!init.ok) return lines.join("\n");

		// 2. Artifact discovery: reuse existing manifest/DAG (A03/A15).
		const manifest = findExisting(specPath, "manifest.json");
		const dag = findExisting(specPath, "tasks.json");
		if (!manifest || !dag) {
			return lines.concat([
				"",
				"SDD_ARTIFACTS_MISSING: no frozen gate manifest (manifest.json) and/or task DAG (tasks.json) found next to the SPEC.",
				"Required locations tried: <spec-dir>/manifest.json, <spec-stem>.manifest.json, same for tasks.json.",
				"Per A04: missing acceptance criteria fail explicitly — the orchestrator does not invent gates.",
				"Author the manifest gates from the SPEC verification contract (gate-manifest.sh schema) and the DAG as a JSON array of tasks, then re-run /sdd run.",
			]).join("\n");
		}
		lines.push(`manifest: ${manifest}`, `dag: ${dag}`);

		// 3. Baseline SHA + run id (A15: no manual run-ID assignment).
		let sha = "";
		try {
			const { stdout } = await execFileAsync("git", ["rev-parse", "HEAD"], { cwd: projectRoot });
			sha = stdout.trim();
		} catch {
			return lines.concat("", "SDD_SHA_FAILED: git rev-parse HEAD failed in project root").join("\n");
		}
		const runId = `sdd-${specPath.split("/").pop()?.replace(/\.[^.]+$/, "") ?? "run"}-${sha.slice(0, 8)}`;

		// 4. Supervisor start — NON-BLOCKING (P0 §4): spawn detached so the
		//    tool call returns immediately. The supervisor writes its own
		//    events to $STATE_DIR/runs/<runId>/events.jsonl.
		const stateDir = process.env.SEMANTIC_SDD_STATE_DIR ?? join(projectRoot, ".semantic-sdd-state");
		const dispatchDir = join(stateDir, "dispatch");
		mkdirSync(dispatchDir, { recursive: true });

		const toolingRoot = resolveToolingRoot(projectRoot);
		if (!toolingRoot) return lines.concat("", "SDD_TOOLING_NOT_FOUND: cannot start supervisor").join("\n");
		const sddRoot = resolveSddRoot(toolingRoot);
		const env = {
			...process.env,
			SEMANTIC_SDD_ROOT: sddRoot,
			SEMANTIC_SDD_PROJECT_ROOT: projectRoot,
			SEMANTIC_SDD_STATE_DIR: stateDir,
		};

		const child = spawn(
			"bash",
			[join(sddRoot, "sddctl"), "run", "--spec", specPath, "--manifest", manifest, "--dag", dag, "--run-id", runId, "--sha", sha],
			{ cwd: projectRoot, env, detached: true, stdio: "ignore" },
		);
		child.unref();

		// Persist run metadata so sdd_monitor and sddctl resume can find it.
		writeFileSync(join(stateDir, "active.execution"), JSON.stringify({
			runId, sha, pid: child.pid, startedAt: new Date().toISOString(),
			spec: specPath, manifest, dag,
		}));

		lines.push(
			"",
			`SDD_RUN_STARTED: run-id=${runId} pid=${child.pid}`,
			`Monitor: /sdd monitor | tail -f "${stateDir}/runs/${runId}/events.jsonl"`,
			`Status:  /sdd status`,
			`Stop:    kill ${child.pid}`,
		);
		return lines.join("\n");
	}

	const runHandler = async (args: string, projectRoot: string) => {
		const spec = (args ?? "").trim();
		if (!spec) return "SDD_USAGE: /sdd run <spec-path> | /sdd status | /sdd resume";
		return orchestrateRun(spec, projectRoot);
	};

	// ── A02: single native command — same implementation as the tool ──────
	pi.registerCommand("sdd", {
		description: "Semantic SDD orchestration: /sdd run <spec-path> | /sdd status | /sdd resume",
		handler: async (args: string | undefined, ctx: { ui?: { notify: (msg: string, kind?: string) => void } }) => {
			const projectRoot = process.cwd();
			const sub = (args ?? "").trim();
			let out: string;
			if (sub.startsWith("run")) out = await runHandler(sub.slice(3).trim(), projectRoot);
			else if (sub === "status") out = (await sddctl(["status"], projectRoot)).out;
			else if (sub === "resume") out = (await sddctl(["resume"], projectRoot)).out;
			else out = "SDD_USAGE: /sdd run <spec-path> | /sdd status | /sdd resume";
			ctx.ui?.notify(out.slice(0, 2000), sub === "status" ? "info" : "info");
			return out;
		},
	});

	// ── Natural-language path: the agent calls this tool with the SPEC path ─
	pi.registerTool({
		name: "sdd_orchestrate",
		label: "SDD Orchestrate",
		description:
			"Orchestrate an existing approved SPEC through the shared Semantic SDD platform. " +
			"Actions: run (init + supervisor start; auto-discovers manifest/tasks.json next to the SPEC), " +
			"status, resume. Use when the operator asks to implement a SPEC. F46 admission and F45 " +
			"completion gates apply automatically via sdd-enforcement.",
		parameters: Type.Object({
			action: Type.String({ description: "run | status | resume" }),
			spec: Type.Optional(Type.String({ description: "SPEC path (relative to project root or absolute); required for run" })),
		}),
		async execute(_id: string, params: { action: string; spec?: string }) {
			const projectRoot = process.cwd();
			let out: string;
			if (params.action === "run") {
				if (!params.spec) return { content: [{ type: "text" as const, text: "SDD_USAGE: sdd_orchestrate run requires spec path" }], isError: true };
				out = await orchestrateRun(params.spec, projectRoot);
			} else if (params.action === "status") {
				out = (await sddctl(["status"], projectRoot)).out;
			} else if (params.action === "resume") {
				out = (await sddctl(["resume"], projectRoot)).out;
			} else {
				return { content: [{ type: "text" as const, text: `SDD_UNKNOWN_ACTION: ${params.action}` }], isError: true };
			}
			return { content: [{ type: "text" as const, text: out }] };
		},
	});

	// ── P0 §3: Worker dispatch — reads pending dispatch requests written by
	// dag-runner.py when tasks enter REMEDIATION_REQUIRED. The Pi agent calls
	// this tool to discover work, then launches subagents or implements
	// directly. This replaces the verification-only loop defect.
	pi.registerTool({
		name: "sdd_dispatch_worker",
		label: "SDD Dispatch Worker",
		description:
			"Read pending SDD worker dispatch requests from the supervisor. " +
			"Returns a list of tasks needing implementation or remediation with their " +
			"failing criteria, attempt count, and SPEC context. Call this when the " +
			"supervisor reports REMEDIATION_REQUIRED tasks. After implementing, use " +
			"sdd_orchestrate status to verify progress.",
		parameters: Type.Object({
			action: Type.String({ description: "list (show pending) | ack <task-id> (mark dispatched) | done <task-id> (mark completed by worker)" }),
		}),
		async execute(_id: string, params: { action: string }) {
			const projectRoot = process.cwd();
			const stateDir = process.env.SEMANTIC_SDD_STATE_DIR ?? join(projectRoot, ".semantic-sdd-state");
			const dispatchDir = join(stateDir, "dispatch");

			if (!existsSync(dispatchDir)) {
				return { content: [{ type: "text" as const, text: "SDD_DISPATCH_EMPTY: no dispatch directory (no active run or no pending work)" }] };
			}

			const action = (params.action ?? "list").trim();

			if (action === "list") {
				const files = existsSync(dispatchDir)
					? require("node:fs").readdirSync(dispatchDir).filter((f: string) => f.endsWith(".json"))
					: [];
				if (files.length === 0) {
					return { content: [{ type: "text" as const, text: "SDD_DISPATCH_EMPTY: no pending dispatch requests" }] };
				}
				const pending: object[] = [];
				for (const f of files) {
					try {
						const req = JSON.parse(readFileSync(join(dispatchDir, f), "utf8"));
						if (req.status === "pending") pending.push(req);
					} catch { /* skip malformed */ }
				}
				if (pending.length === 0) {
					return { content: [{ type: "text" as const, text: "SDD_DISPATCH_EMPTY: all dispatch requests already acknowledged" }] };
				}
				return { content: [{ type: "text" as const, text: JSON.stringify({ pending, count: pending.length }, null, 2) }] };
			}

			if (action.startsWith("ack ")) {
				const taskId = action.slice(4).trim();
				const reqPath = join(dispatchDir, `${taskId}.json`);
				if (!existsSync(reqPath)) {
					return { content: [{ type: "text" as const, text: `SDD_DISPATCH_NOT_FOUND: no dispatch request for task ${taskId}` }], isError: true };
				}
				const req = JSON.parse(readFileSync(reqPath, "utf8"));
				req.status = "dispatched";
				req.dispatched_at = new Date().toISOString();
				writeFileSync(reqPath, JSON.stringify(req, null, 2));
				return { content: [{ type: "text" as const, text: `SDD_DISPATCH_ACK: task ${taskId} marked as dispatched at ${req.dispatched_at}` }] };
			}

			if (action.startsWith("done ")) {
				const taskId = action.slice(5).trim();
				const reqPath = join(dispatchDir, `${taskId}.json`);
				if (!existsSync(reqPath)) {
					return { content: [{ type: "text" as const, text: `SDD_DISPATCH_NOT_FOUND: no dispatch request for task ${taskId}` }], isError: true };
				}
				const req = JSON.parse(readFileSync(reqPath, "utf8"));
				req.status = "completed";
				req.completed_at = new Date().toISOString();
				writeFileSync(reqPath, JSON.stringify(req, null, 2));
				return { content: [{ type: "text" as const, text: `SDD_DISPATCH_DONE: task ${taskId} marked completed; supervisor will re-verify on next iteration` }] };
			}

			return { content: [{ type: "text" as const, text: `SDD_DISPATCH_UNKNOWN_ACTION: ${action}. Use: list | ack <task-id> | done <task-id>` }], isError: true };
		},
	});

	// ── P0 §5: Live execution monitor — returns structured state without
	// model invocation. Zero token consumption. The agent or operator calls
	// this to inspect progress during long-running supervisor executions.
	pi.registerTool({
		name: "sdd_monitor",
		label: "SDD Monitor",
		description:
			"Live SDD execution monitor. Returns structured JSON with task states, " +
			"active workers, dispatch queue, last event, elapsed time, and failure reasons. " +
			"Zero token consumption — reads only persisted state files. Call this to " +
			"check progress during long-running SPEC executions without consuming model budget.",
		parameters: Type.Object({}),
		async execute() {
			const projectRoot = process.cwd();
			const stateDir = process.env.SEMANTIC_SDD_STATE_DIR ?? join(projectRoot, ".semantic-sdd-state");
			const runsDir = join(stateDir, "runs");
			const dispatchDir = join(stateDir, "dispatch");
			const activeExecPath = join(stateDir, "active.execution");

			const result: Record<string, unknown> = { stateDir };

			// Find latest run
			if (!existsSync(runsDir)) {
				result.error = "NO_RUNS_DIR";
				return { content: [{ type: "text" as const, text: JSON.stringify(result, null, 2) }] };
			}
			const runs = require("node:fs").readdirSync(runsDir);
			if (runs.length === 0) {
				result.error = "NO_RUNS";
				return { content: [{ type: "text" as const, text: JSON.stringify(result, null, 2) }] };
			}
			// Latest run by mtime (not lexicographic order).
			let latestRun = runs[0];
			let lm = 0;
			for (const r of runs) {
				try {
					const m = require("node:fs").statSync(join(runsDir, r)).mtimeMs;
					if (m > lm) { lm = m; latestRun = r; }
				} catch { /* skip */ }
			}
			result.runId = latestRun;

			// Ledger → task states
			const ledgerPath = join(runsDir, latestRun, "ledger.json");
			if (existsSync(ledgerPath)) {
				try {
					const ledger = JSON.parse(readFileSync(ledgerPath, "utf8"));
					const counts: Record<string, number> = {};
					const remediation: Array<{ task: string; failing: string[]; attempts: number }> = [];
					for (const [tid, entry] of Object.entries(ledger)) {
						const e = entry as Record<string, unknown>;
						const st = String(e.state ?? "UNKNOWN");
						counts[st] = (counts[st] ?? 0) + 1;
						if (st === "REMEDIATION_REQUIRED") {
							remediation.push({
								task: tid,
								failing: (e.failing as string[]) ?? [],
								attempts: Number(e.attempts ?? 0),
							});
						}
					}
					result.taskCounts = counts;
					result.totalTasks = Object.keys(ledger).length;
					if (remediation.length > 0) result.remediationRequired = remediation.slice(0, 10);
				} catch { result.ledgerError = "PARSE_FAILED"; }
			}

			// Events tail → last event + elapsed
			const eventsPath = join(runsDir, latestRun, "events.jsonl");
			if (existsSync(eventsPath)) {
				try {
					const lines = readFileSync(eventsPath, "utf8").trim().split("\n");
					if (lines.length > 0) {
						const last = JSON.parse(lines[lines.length - 1]);
						result.lastEvent = { kind: last.kind, at: last.at };
						if (last.at) {
							const elapsedMs = Date.now() - new Date(last.at).getTime();
							result.elapsedSinceLastMs = elapsedMs;
							result.elapsedSinceLastHuman = `${Math.floor(elapsedMs / 60000)}m`;
						}
					}
				} catch { result.eventsError = "PARSE_FAILED"; }
			}

			// Active execution
			if (existsSync(activeExecPath)) {
				try {
					const ae = JSON.parse(readFileSync(activeExecPath, "utf8"));
					result.activeExecution = { pid: ae.pid, startedAt: ae.startedAt, runId: ae.runId };
				} catch { result.activeExecutionError = "PARSE_FAILED"; }
			} else {
				result.activeExecution = null;
			}

			// Last conformance review summary, if one exists (P0-review).
			try {
				const fp = join(stateDir, "evidence", "review", latestRun, "findings.json");
				if (existsSync(fp)) {
					const r = JSON.parse(readFileSync(fp, "utf8")) as { summary?: { findings_total?: number; findings_by_severity?: Record<string, number> } };
					result.lastReview = {
						total: r.summary?.findings_total ?? 0,
						bySeverity: r.summary?.findings_by_severity ?? {},
					};
				}
			} catch { /* optional field */ }

			// Dispatch queue
			if (existsSync(dispatchDir)) {
				try {
					const files = require("node:fs").readdirSync(dispatchDir).filter((f: string) => f.endsWith(".json"));
					const pending: string[] = [];
					const dispatched: string[] = [];
					for (const f of files) {
						const req = JSON.parse(readFileSync(join(dispatchDir, f), "utf8"));
						if (req.status === "pending") pending.push(req.task_id);
						else if (req.status === "dispatched") dispatched.push(req.task_id);
					}
					result.dispatchQueue = { pending, dispatched, pendingCount: pending.length };
				} catch { result.dispatchError = "PARSE_FAILED"; }
			} else {
				result.dispatchQueue = { pending: [], dispatched: [], pendingCount: 0 };
			}

			return { content: [{ type: "text" as const, text: JSON.stringify(result, null, 2) }] };
		},
	});
}
