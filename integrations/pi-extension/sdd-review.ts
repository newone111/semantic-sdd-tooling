/**
 * sdd-review — code review against SPEC (conformance & gap detection).
 *
 * Phase A (run): zero-token deterministic analysis via review.py (R1–R7).
 * Phase C (deep): opt-in LLM deep-check of flagged files via Pi subagents,
 *                 with cost shown first and cap of 10 files per invocation.
 * SPEC: docs/planning/sdd-review/SPEC.md
 */

import { execFile } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { promisify } from "node:util";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";

const execFileAsync = promisify(execFile);

function resolveToolingRoot(projectRoot: string): string | null {
	if (process.env.SEMANTIC_SDD_TOOLING_ROOT && existsSync(join(process.env.SEMANTIC_SDD_TOOLING_ROOT, "scripts", "semantic-sdd", "sddctl"))) {
		return process.env.SEMANTIC_SDD_TOOLING_ROOT;
	}
	const pin = join(projectRoot, ".semantic-sdd-local");
	if (existsSync(pin)) {
		const tooling = readFileSync(pin, "utf8").split("\n")[0]?.trim();
		if (tooling && existsSync(join(tooling, "scripts", "semantic-sdd", "sddctl"))) return tooling;
	}
	const sibling = join(process.env.HOME ?? "", "repos", "semantic-sdd-standalone");
	if (existsSync(join(sibling, "scripts", "semantic-sdd", "sddctl"))) return sibling;
	return null;
}

function latestRunId(stateDir: string): string | null {
	const runsDir = join(stateDir, "runs");
	if (!existsSync(runsDir)) return null;
	try {
		const runs = require("node:fs").readdirSync(runsDir).sort().reverse();
		return runs[0] ?? null;
	} catch {
		return null;
	}
}

function reviewReportPath(stateDir: string, runId: string): string {
	return join(stateDir, "evidence", "review", runId, "REVIEW.md");
}

export default function semanticSddReview(pi: ExtensionAPI): void {
	pi.registerTool({
		name: "sdd_review",
		label: "SDD Review",
		description:
			"Review implementation code against the SPEC for a completed SDD run. " +
			"Actions: run (deterministic conformance analysis R1–R7: AC coverage " +
			"gaps, task completeness, F45 record integrity, stubs/TODOs/placeholders, " +
			"file-ownership drift, suspicious convergence, mocks in production paths " +
			"— zero tokens), deep (opt-in LLM semantic drift check of files flagged " +
			"CRITICAL/HIGH — costs tokens, confirm first), status (last review " +
			"summary). Findings are written to evidence/review/<run-id>/REVIEW.md.",
		parameters: Type.Object({
			action: Type.String({ description: "run | deep | status" }),
			run_id: Type.Optional(Type.String({ description: "run id; defaults to the latest run" })),
			base_sha: Type.Optional(Type.String({ description: "base SHA for diff checks (R4/R5/R7); default: repo root or first commit" })),
		}),
		async execute(_id: string, params: { action: string; run_id?: string; base_sha?: string }) {
			const projectRoot = process.cwd();
			const stateDir = process.env.SEMANTIC_SDD_STATE_DIR ?? join(projectRoot, ".semantic-sdd-state");
			const runId = params.run_id ?? latestRunId(stateDir);
			if (!runId) {
				return { content: [{ type: "text" as const, text: "SDD_REVIEW_NO_RUNS: no runs found in " + stateDir }], isError: true };
			}
			const runDir = join(stateDir, "runs", runId);
			if (!existsSync(runDir)) {
				return { content: [{ type: "text" as const, text: `SDD_REVIEW_RUN_NOT_FOUND: ${runDir}` }], isError: true };
			}
			const toolingRoot = resolveToolingRoot(projectRoot);
			if (!toolingRoot) {
				return { content: [{ type: "text" as const, text: "SDD_TOOLING_NOT_FOUND: cannot locate review.py" }], isError: true };
			}
			const reviewPy = join(toolingRoot, "scripts", "semantic-sdd", "adapter", "review.py");

			const action = (params.action ?? "run").trim();

			if (action === "run") {
				// Locate the SPEC next to the run: use run metadata args.json if present.
				let specPath = "";
				try {
					const argsMeta = JSON.parse(readFileSync(join(runDir, "args.json"), "utf8")) as { spec?: string };
					specPath = argsMeta.spec ?? "";
					if (specPath && !specPath.startsWith("/")) specPath = join(projectRoot, specPath);
				} catch { /* fall through */ }
				try {
					const { stdout } = await execFileAsync("python3", [
						reviewPy, "--run-id", runId, "--state-dir", stateDir,
						...(specPath ? ["--spec", specPath] : []),
						...(params.base_sha ? ["--base-sha", params.base_sha] : []),
						"--project-root", projectRoot,
					], { cwd: projectRoot, maxBuffer: 16 * 1024 * 1024 });
					return { content: [{ type: "text" as const, text: stdout }] };
				} catch (error) {
					const e = error as { stdout?: string; stderr?: string; code?: number };
					if (e.code === 1) {
						// Findings exist — still a valid result.
						return { content: [{ type: "text" as const, text: (e.stdout ?? "") + (e.stderr ?? "") }] };
					}
					return { content: [{ type: "text" as const, text: `SDD_REVIEW_FAILED: ${(e.stderr ?? e.message ?? "").slice(0, 400)}` }], isError: true };
				}
			}

			if (action === "status") {
				const reportPath = reviewReportPath(stateDir, runId);
				if (!existsSync(reportPath)) {
					return { content: [{ type: "text" as const, text: `SDD_REVIEW_NONE: no review yet for ${runId}; run sdd_review with action=run first` }] };
				}
				const report = readFileSync(reportPath, "utf8");
				// Header lines only (summary), findings listed on demand via run.
				const head = report.split("\n").slice(0, 8).join("\n");
				return { content: [{ type: "text" as const, text: `SDD_REVIEW_STATUS: run=${runId}\n${head}\n(full report: ${reportPath})` }] };
			}

			if (action === "deep") {
				const findingsPath = join(stateDir, "evidence", "review", runId, "findings.json");
				if (!existsSync(findingsPath)) {
					return { content: [{ type: "text" as const, text: `SDD_REVIEW_DEEP_NEEDS_RUN: run action=run first for ${runId}` }], isError: true };
				}
				const data = JSON.parse(readFileSync(findingsPath, "utf8")) as {
					findings: Array<{ severity: string; kind: string; location: string; evidence: string }>;
				};
				const flagged = data.findings.filter((f) => f.severity === "CRITICAL" || f.severity === "HIGH");
				if (flagged.length === 0) {
					return { content: [{ type: "text" as const, text: "SDD_REVIEW_DEEP_NOTHING_FLAGGED: no CRITICAL/HIGH findings to deep-check" }] };
				}
				// Cap 10 files; produce a dispatch plan for the agent (Phase C runs
				// through the normal agent path — subagent-per-file with SPEC context).
				const files = [...new Set(flagged.map((f) => f.location.split(":")[0]))].slice(0, 10);
				const specRel = (() => {
					try {
						const argsMeta = JSON.parse(readFileSync(join(runDir, "args.json"), "utf8")) as { spec?: string };
						return argsMeta.spec ?? "";
					} catch { return ""; }
				})();
				return { content: [{ type: "text" as const, text:
					`SDD_REVIEW_DEEP_PLAN: run=${runId} flagged_findings=${flagged.length} files=${files.length}\n` +
					`This consumes model tokens (one subagent per file). Confirm with the operator, then for each file dispatch a subagent with:\n` +
					`  1. the SPEC section(s) governing the file${specRel ? ` (SPEC: ${specRel})` : ""}\n` +
					`  2. the file source at the tested SHA\n` +
					`  3. the finding evidence below\n` +
					`and ask it to report interpretation drift (implementation not matching SPEC intent).\n\n` +
					flagged.map((f) => `- [${f.severity}] ${f.kind} @ ${f.location}: ${f.evidence.slice(0, 120)}`).join("\n")
				}] };
			}

			return { content: [{ type: "text" as const, text: `SDD_REVIEW_UNKNOWN_ACTION: ${action}. Use: run | deep | status` }], isError: true };
		},
	});

	// ── /sdd review [run-id] subcommand ───────────────────────────────────
	pi.registerCommand("sdd review", {
		description: "Run deterministic SPEC conformance review for the latest (or given) run",
		handler: async (args: string | undefined, ctx: { ui?: { notify: (msg: string, kind?: string) => void } }) => {
			const projectRoot = process.cwd();
			const stateDir = process.env.SEMANTIC_SDD_STATE_DIR ?? join(projectRoot, ".semantic-sdd-state");
			const runId = (args ?? "").trim() || latestRunId(stateDir) || "";
			if (!runId) {
				ctx.ui?.notify("SDD_REVIEW_NO_RUNS", "error");
				return "SDD_REVIEW_NO_RUNS";
			}
			const toolingRoot = resolveToolingRoot(projectRoot);
			if (!toolingRoot) {
				ctx.ui?.notify("SDD_TOOLING_NOT_FOUND", "error");
				return "SDD_TOOLING_NOT_FOUND";
			}
			let specPath = "";
			try {
				const argsMeta = JSON.parse(readFileSync(join(stateDir, "runs", runId, "args.json"), "utf8")) as { spec?: string };
				specPath = argsMeta.spec ?? "";
				if (specPath && !specPath.startsWith("/")) specPath = join(projectRoot, specPath);
			} catch { /* optional */ }
			try {
				const { stdout } = await execFileAsync("python3", [
					join(toolingRoot, "scripts", "semantic-sdd", "adapter", "review.py"),
					"--run-id", runId, "--state-dir", stateDir,
					...(specPath ? ["--spec", specPath] : []),
					"--project-root", projectRoot,
				], { cwd: projectRoot, maxBuffer: 16 * 1024 * 1024 });
				ctx.ui?.notify(stdout.slice(0, 2000), "info");
				return stdout;
			} catch (error) {
				const e = error as { stdout?: string; stderr?: string };
				const out = (e.stdout ?? "") + (e.stderr ?? "");
				ctx.ui?.notify(out.slice(0, 2000), "info");
				return out;
			}
		},
	});
}
