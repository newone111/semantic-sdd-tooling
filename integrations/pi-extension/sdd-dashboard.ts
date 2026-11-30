/**
 * sdd-dashboard — zero-token progress widget + footer status for SDD runs.
 *
 * SPEC: docs/planning/sdd-progress-dashboard/SPEC.md (A+B combined).
 * Reads ONLY persisted state files (ledger.json, events.jsonl, dispatch/,
 * active.execution). No agent calls, no tokens. Degrades gracefully.
 * Task-level progress: shows WHICH tasks are in progress, not just counts.
 */

import { watch, type FSWatcher, existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const WIDGET_ID = "sdd-dashboard";
const DEBOUNCE_MS = 250;
const POLL_MS = 30_000;

interface Snapshot {
	runId: string;
	total: number;
	counts: Record<string, number>;
	remediation: Array<{ task: string; attempts: number; failing: string[] }>;
	lastEvent: { kind: string; at: string; task?: string } | null;
	elapsedMins: number | null;
	active: { pid: number; startedAt: string } | null;
	dispatch: { pending: string[] };
	inProgress: string[];
	stale: boolean;
}

function readSnapshot(stateDir: string, prevStale: boolean): Snapshot | null {
	const runsDir = join(stateDir, "runs");
	if (!existsSync(runsDir)) return null;
	let runs: string[];
	try {
		runs = readdirSync(runsDir);
	} catch {
		return null;
	}
	if (runs.length === 0) return null;
	// Latest run by modification time (NOT lexicographic — 'test-*' would
	// beat 'SPEC_*' alphabetically and hide the live run).
	let runId = runs[0];
	let latestM = 0;
	for (const r of runs) {
		try {
			const m = statSync(join(runsDir, r)).mtimeMs;
			if (m > latestM) { latestM = m; runId = r; }
		} catch { /* skip */ }
	}
	const runDir = join(runsDir, runId);

	const snap: Snapshot = {
		runId,
		total: 0,
		counts: {},
		remediation: [],
		lastEvent: null,
		elapsedMins: null,
		active: null,
		dispatch: { pending: [] },
		inProgress: [],
		stale: prevStale,
	};

	try {
		const ledger = JSON.parse(readFileSync(join(runDir, "ledger.json"), "utf8")) as Record<string, Record<string, unknown>>;
		snap.total = Object.keys(ledger).length;
		for (const [tid, entry] of Object.entries(ledger)) {
			const st = String(entry.state ?? "UNKNOWN");
			snap.counts[st] = (snap.counts[st] ?? 0) + 1;
			if (st === "REMEDIATION_REQUIRED") {
				snap.remediation.push({
					task: tid,
					attempts: Number(entry.attempts ?? 0),
					failing: (entry.failing as string[]) ?? [],
				});
			}
		}
		snap.stale = false;
		// In-progress = tasks actively being worked: REMEDIATION_REQUIRED plus
		// UNVERIFIED tasks (ready work the supervisor would dispatch next).
		snap.inProgress = Object.entries(ledger)
			.filter(([, e]) => e.state === "UNVERIFIED" || e.state === "REMEDIATION_REQUIRED")
			.map(([tid]) => tid);
	} catch {
		snap.stale = true;
	}

	try {
		const lines = readFileSync(join(runDir, "events.jsonl"), "utf8").trim().split("\n");
		if (lines.length > 0 && lines[0] !== "") {
			const last = JSON.parse(lines[lines.length - 1]) as { kind?: string; at?: string; task?: string };
			if (last.kind) {
				snap.lastEvent = { kind: last.kind, at: last.at ?? "", task: last.task };
				if (last.at) {
					snap.elapsedMins = Math.max(0, Math.floor((Date.now() - new Date(last.at).getTime()) / 60_000));
				}
			}
		}
	} catch { /* keep null */ }

	try {
		const ae = JSON.parse(readFileSync(join(stateDir, "active.execution"), "utf8")) as { pid?: number; startedAt?: string };
		if (ae.pid) snap.active = { pid: ae.pid, startedAt: ae.startedAt ?? "" };
	} catch { /* none */ }

	try {
		const dp = join(stateDir, "dispatch");
		if (existsSync(dp)) {
			for (const f of readdirSync(dp)) {
				if (!f.endsWith(".json")) continue;
				try {
					const r = JSON.parse(readFileSync(join(dp, f), "utf8")) as { status?: string; task_id?: string };
					if (r.status === "pending") snap.dispatch.pending.push(r.task_id ?? f.replace(/\.json$/, ""));
				} catch { /* skip */ }
			}
		}
	} catch { /* none */ }

	return snap;
}

function bar(done: number, total: number, width = 20): string {
	if (total <= 0) return "";
	const filled = Math.round((done / total) * width);
	return "█".repeat(filled) + "░".repeat(width - filled);
}

function minutesSince(iso: string): number {
	return Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 60_000));
}

function renderWidget(s: Snapshot): string[] {
	const lines: string[] = [];
	const shortRun = s.runId.replace(/^sdd-/, "");
	if (s.active) lines.push(`SDD ${shortRun} · pid ${s.active.pid} · started ${minutesSince(s.active.startedAt)}m ago`);
	else if (s.lastEvent && s.lastEvent.kind === "waiting_for_worker") lines.push(`SDD ${shortRun} · WAITING FOR WORKER: ${s.lastEvent.task ?? "pending dispatches"}`);
	else lines.push(`SDD ${shortRun} · supervisor idle`);
	const done = s.counts["DONE"] ?? 0;
	const blocked = s.counts["BLOCKED"] ?? 0;
	lines.push(`DONE ${bar(done, s.total)}  ${done}/${s.total}${blocked ? `   BLOCKED ${blocked}` : ""}`);
	if (s.remediation.length > 0) {
		for (const r of s.remediation.slice(0, 3)) {
			const crit = r.failing.length > 0 ? `, ${r.failing[0]}…` : "";
			lines.push(`⚠ REMEDIATION ${r.task} (attempt ${r.attempts}${crit})`);
		}
	}
	if (s.inProgress.length > 0) {
		lines.push(`▶ IN PROGRESS (${s.inProgress.length}): ${s.inProgress.slice(0, 6).join(", ")}${s.inProgress.length > 6 ? ", …" : ""}`);
	}
	const unverified = s.counts["UNVERIFIED"] ?? 0;
	const parts = [];
	if (unverified) parts.push(`UNVERIFIED ${unverified}`);
	if (s.lastEvent) parts.push(`last: ${s.lastEvent.kind}${s.lastEvent.task ? " " + s.lastEvent.task : ""} (${s.elapsedMins ?? "?"}m ago)`);
	if (parts.length > 0) lines.push(parts.join(" · "));
	if (s.dispatch.pending.length > 0) lines.push(`⚙ dispatch queue (${s.dispatch.pending.length}): ${s.dispatch.pending.slice(0, 6).join(", ")}${s.dispatch.pending.length > 6 ? ", …" : ""}`);
	if (s.stale) lines.push("(stale — state unreadable)");
	return lines.slice(0, 8);
}

function renderStatus(s: Snapshot): string {
	const done = s.counts["DONE"] ?? 0;
	const rem = s.counts["REMEDIATION_REQUIRED"] ?? 0;
	const idle = s.elapsedMins ?? 0;
	const staleMark = s.stale ? " (stale)" : "";
	const working = s.remediation.map((r) => r.task).concat(s.inProgress).slice(0, 2).join(",");
	return `SDD ${done}/${s.total} done · ${rem} REM · ${s.dispatch.pending.length} dispatch${working ? ` · ${working}` : ""} · idle ${idle}m${staleMark}`;
}

export default function semanticSddDashboard(pi: ExtensionAPI): void {
	let watchers: FSWatcher[] = [];
	let pollTimer: ReturnType<typeof setInterval> | null = null;
	let debounceTimer: ReturnType<typeof setTimeout> | null = null;
	let lastStale = false;
	let currentRunDir: string | null = null;

	function teardown(): void {
		for (const w of watchers.splice(0)) {
			try { w.close(); } catch { /* already closed */ }
		}
		if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
		if (debounceTimer) { clearTimeout(debounceTimer); debounceTimer = null; }
		currentRunDir = null;
	}

	function scheduleRefresh(refresh: () => void): void {
		if (debounceTimer) clearTimeout(debounceTimer);
		debounceTimer = setTimeout(refresh, DEBOUNCE_MS);
	}

	pi.on("session_start", async (_event, ctx) => {
		teardown();
		if (!ctx.hasUI) return; // AC4: inert in print/JSON mode

		// NOTE: this handler may run BEFORE the orchestrator's session_start
		// exports SEMANTIC_SDD_STATE_DIR (handler order = registration order,
		// and the dashboard factory is called first). Resolve the state dir
		// lazily on every refresh instead of capturing it here.
		const getStateDir = () => process.env.SEMANTIC_SDD_STATE_DIR;

		const refresh = () => {
			try {
				const stateDir = getStateDir();
				if (!stateDir) return; // not activated yet; 30s poll re-checks
				const snap = readSnapshot(stateDir, lastStale);
				lastStale = snap?.stale ?? false;
				if (!snap) {
					ctx.ui.setWidget(WIDGET_ID, ["SDD: no active runs"]);
					ctx.ui.setStatus(WIDGET_ID, "SDD: no runs");
					return;
				}
				ctx.ui.setWidget(WIDGET_ID, renderWidget(snap));
				ctx.ui.setStatus(WIDGET_ID, renderStatus(snap));
				// Re-arm run-dir watcher when the latest run changes.
				const runDir = join(stateDir, "runs", snap.runId);
				if (currentRunDir !== runDir) {
					currentRunDir = runDir;
					try {
						watchers.push(watch(runDir, { persistent: false }, () => scheduleRefresh(refresh)));
					} catch { /* poll fallback covers it */ }
					// Arm the state-dir + dispatch watchers on first activation.
					if (watchers.length <= 1) {
						try {
							watchers.push(watch(stateDir, { persistent: false }, (_e, f) => {
								if (!f || f === "active.execution" || f === "dispatch") scheduleRefresh(refresh);
							}));
						} catch { /* poll fallback */ }
						try {
							watchers.push(watch(join(stateDir, "dispatch"), { persistent: false }, () => scheduleRefresh(refresh)));
						} catch { /* dir may not exist yet */ }
					}
				}
			} catch { /* rendering never throws (AC6) */ }
		};

		// 30s poll fallback + elapsed-time ticking.
		pollTimer = setInterval(refresh, POLL_MS);
		// Unref so the timers never keep the process alive.
		pollTimer.unref?.();

		refresh();
	});

	pi.on("session_end", async (_event, ctx) => {
		teardown();
		try {
			ctx.ui.setWidget(WIDGET_ID, undefined);
			ctx.ui.setStatus(WIDGET_ID, undefined);
		} catch { /* UI may be gone */ }
	});
}
