# SDD Tooling Performance Plan — Items 2, 3, 4 (approved) + 5 (future)

Branch: `feature/sdd-perf` (base `576fb3a` — evidence-cleanup revision).
Goal: close the measured 3–4× runtime gap vs the Pi supervisor **without touching any
acceptance semantics** (frozen gates, `expected_exit`, `timeoutSeconds`, F45 guards,
F46 admission, evidence binding all remain byte-identical).

## Measured baseline (trivial gate, `argv:["true"]`)

| Metric | Value |
|---|---|
| Gate execution overhead | 0.42 s (46 execve: 16 bash + 5 python3) |
| 10 sequential trivial gates | 3.6 s |
| Worker-handoff gaps (live run) | 115 s – 3,086 s (median ~10 min) |
| `sddctl status` cold start | 0.156 s (fine) |

## Item 3 — Persistent gate-runner (implement FIRST; self-contained, measurable)

**Change:** replace per-gate `gate-manifest.sh` execution (bash → 5×python3 →
gate-executor.sh → bash, 46 spawns) with one `gate-runner.py` process that:
1. Loads the frozen manifest once (`--manifest`),
2. Accepts criterion ids on stdin (line-delimited JSON requests),
3. Executes the registered argv per request with identical `timeoutSeconds` /
   `expected_exit` / env-allow semantics,
4. Produces the **same** `GATE_PASS`/`GATE_FAIL` stdout contract and the same
   evidence record via the identical `gate-executor.sh` invocation semantics
   (evidence binding content byte-identical; only transport consolidated).

**Acceptance:**
- AC-P3.1: trivial-gate timing ≤ 50 ms (was 424 ms).
- AC-P3.2: old-vs-new equivalence on the deterministic P0 fixture
  (`/tmp/sdd-p0-regression` style manifest): identical PASS/FAIL per criterion,
  identical evidence records (sha256 equal).
- AC-P3.3: `GATE_FAIL` stderr contract unchanged (exit, expected, tail 2000).
- AC-P3.4: fallback — if the persistent runner cannot spawn, `gate-manifest.sh`
  legacy path still works (no hard dependency).

## Item 2 — Parallel gate evaluation

**Change:**
- Within `evaluate_task`: run the task's criteria concurrently
  (`concurrent.futures.ThreadPoolExecutor`, subprocesses are I/O-bound).
- Across tasks: evaluate independent ready tasks concurrently, bounded
  (default 3, §6.1); **actual dispatch/admission stays serialized** via
  `admission-gate.sh` flock — no double-claim hazard.

**Acceptance:**
- AC-P2.1: results ordering deterministic (sorted by criterion id) regardless
  of completion order; ledger writes remain atomic per transition.
- AC-P2.2: all existing gate tests pass unchanged (`policy.test.mjs`,
  `session-start.test.mjs`, deterministic P0 fixture → `VERIFIED_COMPLETE`).
- AC-P2.3: negative case — a failing criterion in a parallel batch still
  yields REMEDIATION_REQUIRED with identical failing list.

## Item 4 — Stay-alive mode

**Change:** on `WAITING_FOR_WORKER` / `supervisor_idle`, the supervisor does
not exit: it polls `dispatch/` every 30 s (configurable `--poll-seconds`,
default 30, unref'd) and re-enters the loop when any dispatch transitions to
`completed`, or a guard-blocked task gains a valid verification record.
Safety: `--max-idle-minutes` (default 60) → emit `WORKER_TIMEOUT`, write the
usual stop event, exit cleanly (dashboard shows the reason).

**Acceptance:**
- AC-P4.1: simulated worker `done` write is picked up ≤ 30 s without manual
  resume; re-verification runs in the same process.
- AC-P4.2: idle bound fires `WORKER_TIMEOUT` + clean exit; dashboard renders
  the stop reason (existing `waiting_for_worker` path).
- AC-P4.3: `--max-iterations` safety bound still applies across stay-alive
  passes.

## Verification & evidence

Per item: before/after timing capture (commands + numbers), deterministic
fixture regression, gate-equivalence test, all committed on `feature/sdd-perf`
with the tested SHA. Merge order: 3 → 2 → 4 (each independently revertable).
Tag `semantic-sdd-accepted/current` updated only after the full suite passes;
Arish pin reconciled after merge.

## Item 5 — Bounded dispatch re-post on timeout (FUTURE — NOT approved for
implementation)

Documented here for future approval only (dispatch-contract change → needs its
own SPEC per AGENTS.md §2.5):

**Idea:** when a dispatch stays `pending` beyond N minutes with no ack, the
supervisor emits `WORKER_TIMEOUT` and re-posts the dispatch request with an
attempt counter, bounded by existing `max_attempts`. No acceptance semantics
change; keeps runs self-resumable without operator intervention.

**Open design questions (for the future SPEC):**
- Ack-lease ownership: how a claimer registers identity + lease expiry, so a
  dead worker's stale `ack` is safely reclaimable.
- Interaction with F46 single-slot admission if multiple dispatches time out
  simultaneously.
- Whether auto-repost may escalate to auto-dispatch of Pi subagents (that
  variant DOES touch the authority boundary and needs the full auto-worker
  SPEC + F45 identity separation).
