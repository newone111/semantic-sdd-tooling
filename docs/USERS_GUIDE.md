# Semantic SDD Tooling — User's Guide

Revision: `cc4c6200c5b8e06da58dd5c6102eaed0b03a3798` (tag `semantic-sdd-accepted/current`)

## 1. What it is

The Semantic SDD tooling turns an approved SPEC into a continuously supervised, verified execution: a supervisor runs acceptance gates against a task DAG, dispatches real worker dispatches for implementation/remediation, and only declares `VERIFIED_COMPLETE` when every mandatory obligation has evidence. It plugs into Pi/Pi-bolt as an extension — no manual env sourcing, no invented gates.

## 2. Quick start (operator)

```bash
cd /home/gotcha/repos/Arish-v5
pi-bolt
```

Then either:

- **Natural language:** "Implement SPEC `<path>`"
- **Command:** `/sdd run <spec-path>`

Requirements next to the SPEC (reused if they exist, never invented):

- `manifest.json` (or `<spec-stem>.manifest.json`) — frozen gate manifest (`gate-manifest.sh` schema)
- `tasks.json` (or `<spec-stem>.tasks.json`) — task DAG as a JSON array

If artifacts are missing the run fails explicitly with `SDD_ARTIFACTS_MISSING` (missing acceptance criteria are never fabricated).

## 3. The /sdd command and tools

| Command / Tool | What it does |
|---|---|
| `/sdd run <spec-path>` / `sdd_orchestrate {action:"run", spec}` | init (approval binding) → artifact discovery → non-blocking supervisor start. Returns immediately with run-id, monitor and stop instructions |
| `/sdd status` / `sdd_orchestrate {action:"status"}` | Task-level progress: state counts (DONE / REMEDIATION_REQUIRED / UNVERIFIED / BLOCKED / FAILED_NONCONVERGENT), active supervisor PID, dispatch queue, last event + elapsed, failure summary |
| `/sdd monitor` / `sdd_monitor` | Live execution monitor as structured JSON. Zero token consumption — reads only persisted state files |
| `/sdd resume` / `sdd_orchestrate {action:"resume"}` | Reclaims stale leases, then **restarts the supervisor** for the latest run when clean |
| `sdd_dispatch_worker {action:"list"}` | Show pending dispatch requests (task id, failing criteria, attempt, SHA, SPEC) |
| `sdd_dispatch_worker {action:"ack <task-id>"}` | Mark a dispatch request as picked up by a worker |
| `sdd_dispatch_worker {action:"done <task-id>"}` | Mark the worker's correction complete → supervisor re-verifies (RED → GREEN path) |

## 4. Execution semantics

Per authorized task the supervisor enforces:

```
DISPATCH IMPLEMENTER → PRE VERIFICATION → IMPLEMENT → POST VERIFICATION
→ INTEGRATION CHECKS → INDEPENDENT VERIFICATION (F45) → ACCEPT or REMEDIATE
```

On gate failure the task enters `REMEDIATION_REQUIRED`, a dispatch request is written to
`$SEMANTIC_SDD_STATE_DIR/dispatch/<task-id>.json`, and the supervisor **stops re-running failing gates** until a worker completes the correction. `REMEDIATION_REQUIRED` tasks are excluded from eligibility — unchanged failing tests are never counted as remediation. When the worker marks `done`, the task re-enters verification and either reaches `DONE` (pre-transition guard: independent verification record required) or the per-criterion attempt budget is consumed toward `FAILED_NONCONVERGENT`.

## 5. State layout

```
$SEMANTIC_SDD_STATE_DIR/          (default: <project>/.semantic-sdd-state)
├── active.execution              run identity + supervisor PID + startedAt
├── dispatch/<task-id>.json       worker dispatch requests (pending/dispatched/completed)
├── runs/<run-id>/
│   ├── ledger.json               authoritative per-task states
│   ├── events.jsonl              audit events (run_start, state, dispatch_requested, run_end)
│   └── attempts.json             per-criterion attempt budgets
├── tasks/<task-id>/verification.json   F45 independent acceptance records
└── evidence/                     evidence + runtime-acceptance INDEX.json
```

Useful commands:

```bash
# Follow live progress
tail -f "$SEMANTIC_SDD_STATE_DIR/runs/<run-id>/events.jsonl"

# Stop the supervisor (preserves ledger + evidence)
kill <pid from active.execution>

# Continue an interrupted run without repeating accepted work
/sdd resume
```

## 6. Acceptance gates

- **F46 admission:** exclusive admission is acquired before gate execution (`sdd_admit` / admission-gate.sh).
- **F45 pre-transition guard:** `DONE` requires an independent verification record with assessor ≠ implementer and verdict `EXPLICIT_PASS`.
- **Obligations gate:** the run is not `VERIFIED_COMPLETE` until mandatory runtime-acceptance obligations (AT01, AT02, I04, F45) have evidence in `evidence/runtime-acceptance/INDEX.json`.
- **Zero-inference testing:** set `SEMANTIC_SDD_TEST_TRANSPORT=deterministic` for all acceptance runs — $0 token cost.

## 7. Result codes

| Result | Meaning |
|---|---|
| `VERIFIED_COMPLETE` (exit 0) | All tasks DONE + all mandatory obligations evidenced |
| `OBLIGATIONS_PENDING` | Tasks DONE but runtime-acceptance evidence missing |
| `NON_PASS` | Unfinished tasks remain (remediation / blocked / unverified) |
| `SDD_ARTIFACTS_MISSING` | No manifest/DAG next to the SPEC — author them, never invent gates |
| `SDD_RUN_STARTED` | Non-blocking start succeeded; monitor with `/sdd monitor` |

## 8. Consumer integration (Arish-v5)

Arish-v5 consumes the tooling through a version pin:

- `.semantic-sdd-local` — line 1: tooling path, line 2: pinned SHA
- `scripts/semantic-sdd-tooling.json` — `pinned_sha`
- Remote refs: branch `tooling/release-70678be5`, tag `semantic-sdd-accepted/current` on `origin`

To update the pin to a new accepted tooling revision, set both pin files to the new SHA and commit through existing Git governance.

## 9. Health check

```bash
source scripts/semantic-sdd-env.sh
bash "$SEMANTIC_SDD_ROOT/sddctl" doctor   # CHECK phase-guard / adapters / leafi server → DOCTOR: OK
bash "$SEMANTIC_SDD_ROOT/sddctl" status   # task-level progress
```

## 10. Code review (conformance)

When a development session reports completion, review the implementation against the SPEC:

- **Tool:** `sdd_review` with `action="run"` (or `/sdd review [run-id]`). Zero tokens.
- **Checks (R1–R7):** AC-coverage gaps (R1), task completeness (R2), F45 record integrity (R3), stubs/TODOs/placeholders in the diff (R4), file-ownership drift (R5), suspicious convergence after retries (R6), mocks in production paths (R7).
- **Output:** `evidence/review/<run-id>/REVIEW.md` (human) + `findings.json` (machine). `sddctl status` and `sdd_monitor` show the summary.
- **Exit codes:** 0 = no CRITICAL/HIGH findings; 1 = findings exist (still a valid result); 2 = invalid invocation.

### Deep semantic review (Phase C, opt-in)

`sdd_review` with `action="deep"` produces a dispatch plan for LLM review of only the files flagged CRITICAL/HIGH (cap 10 files). It consumes model tokens — review the plan and confirm before dispatching subagents. Each subagent reads the SPEC section + source and reports interpretation drift; merge verdicts back into findings.json manually or via a follow-up remediation task.

### Disposition policy

- CRITICAL/HIGH findings must be dispositioned: fixed, waived with explicit authority, or converted to a remediation task.
- LOW findings are advisory.
- Blocked-by-authority gaps (e.g. contract conflicts) are documented, not defects.
