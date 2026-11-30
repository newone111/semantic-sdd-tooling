# SPEC: SDD Progress Dashboard (Widget + Status Line)

Branch: `feature/sdd-progress-dashboard` (semantic-sdd-standalone)
Base: `main` @ 9efca8bfa0c59b78b11b58e0f435f4d8455aa7b4
Status: DRAFT — awaiting approval

## 1. Goal

Give the operator continuous, zero-token visibility into SDD run progress inside Pi-Bolt:

- **A. Persistent editor widget** — a small panel above the editor showing run identity, per-state task counts, active/remediation tasks, and elapsed time since the last supervisor event.
- **B. Footer status line** — a one-line summary via `ctx.ui.setStatus`.

Both are file-watch driven from existing persisted state; **no model calls, no token consumption**, no changes to sddctl/dag-runner semantics.

## 2. Non-goals

- No interactive drill-down overlay (Option C) — future work.
- No new state files, no changes to ledger/events formats.
- No changes to sdd-enforcement.ts, sddctl, or dag-runner.py.

## 3. Data sources (existing only)

| File | Used fields |
|---|---|
| `$SEMANTIC_SDD_STATE_DIR/runs/<latest>/ledger.json` | per-task `state`, `attempts`, `failing` |
| `$SEMANTIC_SDD_STATE_DIR/runs/<latest>/events.jsonl` | last event `kind` + `at`; event kinds: run_start, state, dispatch_requested, remediation_completed, pre_transition_guard_failed, run_end |
| `$SEMANTIC_SDD_STATE_DIR/dispatch/<task>.json` | worker dispatch `status` (pending/dispatched/completed) |
| `$SEMANTIC_SDD_STATE_DIR/active.execution` | supervisor `pid`, `runId`, `startedAt` |

Latest run = most recent entry of `$STATE_DIR/runs/` (same rule as `sdd_monitor`).

## 4. Implementation — single new module, one edit point

### 4.1 New file: `integrations/pi-extension/sdd-dashboard.ts`

Exported default factory `semanticSddDashboard(pi: ExtensionAPI)`. Registered from `sdd-orchestrate.ts` by importing the module and calling the factory after the existing registration block (keeps one extension entrypoint and one auto-activation contract).

Behavior:

1. **Activation (session_start handler):** reuse the existing resolution — only activate when `SEMANTIC_SDD_STATE_DIR` is set (i.e. the orchestrator activated). If `ctx.hasUI === false` (print/JSON mode) do nothing.
2. **Render function (pure):** reads the data sources above and builds:
   - Widget lines (max 8):
     ```
     SDD <run-id-short> · pid 12345 · started 12m ago
     DONE ████████░░░░░░░░░░░░  6/19   BLOCKED 5
     REMEDIATION 1: GR-110 (attempt 5, PRE-GR-110-01…)
     UNVERIFIED 7 · last: run_start (0m ago)
     dispatch queue: 2 pending
     ```
   - Status line: `SDD 6/19 done · 1 REM · 2 dispatch · idle 0m` or `SDD: no runs`.
   - No invented percentages or estimates: the bar is exact DONE/total; every number is read from state.
3. **Refresh trigger:** `fs.watch` on the run directory's `events.jsonl` and the state dir's `dispatch/` + `active.execution` paths, plus a 30 s polling fallback (watch can be unreliable across atomic renames — dag-runner writes via `_atomic` temp+rename, so watch the **directory** and filter by filename, never the renamed file itself).
4. **Refresh path:** debounced (250 ms) → re-render → `ctx.ui.setWidget("sdd-dashboard", lines)` and `ctx.ui.setStatus("sdd-dashboard", summary)`. All UI calls guarded by `ctx.hasUI` and try/catch (UI calls must never crash the extension).
5. **Teardown:** `session_end`/`session_shutdown` (whichever the API exposes; verify at implementation time against `docs/extensions.md` §events) → close watcher, `setWidget("sdd-dashboard", undefined)`, `setStatus("sdd-dashboard", undefined)`.
6. **Degradation:** missing state dir → widget shows `SDD: no active runs` once, watcher stays armed (cheap) so a later run appears automatically. Malformed JSON → show last good render + ` (stale)` marker, never crash.
7. **No new tools/commands:** `/sdd status` and `sdd_monitor` remain the interactive paths; the widget is read-only ambient UI.

### 4.2 Edit: `integrations/pi-extension/sdd-orchestrate.ts`

Two lines: import the dashboard factory; call it from the default export after the existing registrations. Nothing else changes in this file.

### 4.3 Watcher details (correctness contract)

- Watch **directories** (`runs/`, `runs/<latest>/`, `dispatch/`) with recursive:false; on any event touching `events.jsonl` / `ledger.json` / `dispatch/*.json` / `active.execution`, schedule a debounced refresh.
- Re-arm the run-dir watcher when the latest run-id changes (old watcher closed).
- Node `fs.watch` returns a watcher that must be closed on session end; a single active watcher per path, no leaks. If `fs.watch` throws (platform), fall back to the 30 s poll silently.
- All reads are best-effort try/catch; rendering never throws.

## 5. Acceptance criteria

- **AC1:** In an Arish-v5 Pi session (TUI) with the existing pin, the widget renders with the real `sdd-SPEC_Remediation-v4-55323a2f` counts (DONE/BLOCKED/etc. matching `sdd_monitor` output for the same state). Verify: manual visual check + widget lines compared against `sdd_monitor` JSON in the same session state.
- **AC2:** While a deterministic fixture run executes (`SEMANTIC_SDD_TEST_TRANSPORT=deterministic`, the P0 regression fixture), the widget updates within 2 s of each `state` event — verified by appending a synthetic event line to `events.jsonl` and asserting the rendered counts change.
- **AC3:** Zero token consumption: rendering reads files only; verified by code inspection (no `agent`, no `sendMessage`, no provider calls) + session log showing no tool invocations from the dashboard.
- **AC4:** `pi-bolt --print -p` (hasUI=false) and non-SWD projects produce no widget, no watcher, no errors (A12 dormancy preserved).
- **AC5:** Session end closes all watchers (no `EMFILE`/leak after 10 rapid session start/ends in one process — verified by a small node harness that loads the factory 10× with a temp state dir and checks `process.getActiveResourcesInfo()` does not grow unbounded).
- **AC6:** Malformed ledger.json does not crash the extension; widget shows stale marker.
- **AC7:** Extension still loads cleanly (`[SDD-orchestrate] active` + no load errors) and `sdd_monitor` / `sddctl status` behavior unchanged (regression: P0 deterministic RED→GREEN fixture still yields `VERIFIED_COMPLETE`).

## 6. Evidence

- `evidence/sdd-dashboard/AC1-screenshot.txt` (widget lines captured via pi-bolt RPC/print render or manual paste), AC2 event-append log, AC5 leak-check output.
- Tested SHA recorded per AGENTS.md §4.5.

## 7. Rollback

Single-commit feature; revert removes widget entirely. `sdd-orchestrate.ts` edit is additive (two lines) — no interface changes.
