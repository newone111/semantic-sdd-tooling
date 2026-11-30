# SPEC: SDD Code Review — Conformance & Gap Detection (Option A + C Hybrid)

Branch: `feature/sdd-review` (semantic-sdd-standalone)
Base: `main` @ 1dfbc7003e2a48ac64f82ca6d88923e68de092e2
Status: DRAFT — awaiting approval

## 1. Goal

Add a code-review capability that runs when a development session reports completion (`[[TASK_COMPLETE]]` or operator request). It identifies **any and all** discrepancies between the approved SPEC and the actual implementation at the tested SHA:

- gaps (requirements not implemented),
- wrong implementations (not as planned / not as approved, interpretation drift),
- stubs, mocks, placeholders, TODO/FIXME markers, empty function bodies,
- wrong logic detectable deterministically, and — via LLM deep-check — semantic drift.

Two phases (hybrid):

- **Phase A (deterministic, zero-token):** mechanical conformance analysis producing a findings list with severity and evidence.
- **Phase C (LLM, opt-in):** deep semantic review of ONLY the files Phase A flags as suspicious — one Pi subagent per cluster, reading the SPEC section + actual source and reporting interpretation drift.

## 2. Non-goals

- No modification of gate semantics, F45/F46 enforcement, or the DAG engine.
- Phase C never runs automatically — it is operator- or agent-initiated per run, with explicit token cost shown first.
- No new state file formats beyond the review evidence directory defined below.

## 3. Architecture

### 3.1 Analysis core: `scripts/semantic-sdd/adapter/review.py`

Pure Python stdlib CLI (same style as `dag-runner.py`):

```
python3 review.py --run-id <id> [--state-dir DIR] [--spec PATH] [--base-sha SHA] [--json]
```

Checks (each produces findings with: id, severity CRITICAL/HIGH/MEDIUM/LOW, task-id or file:line, evidence excerpt):

| # | Check | Source data |
|---|---|---|
| R1 | **AC coverage gap** — every SPEC acceptance criterion (parsed from `## Acceptance Criteria` / `- AC…` headings, plus manifest gates) maps to ≥1 task whose ledger state is DONE with criteria evidence | SPEC, manifest.json, tasks.json, ledger.json |
| R2 | **Task completeness** — tasks not DONE (REMEDIATION_REQUIRED/UNVERIFIED/BLOCKED/NONCONVERGENT) listed with attempts, failing criteria, dispatch status | ledger.json, dispatch/*.json |
| R3 | **F45 record integrity** — DONE tasks missing verification.json, or assessor == implementer, or verdict ≠ EXPLICIT_PASS | tasks/<tid>/verification.json, ledger.json |
| R4 | **Stub/placeholder scan** — diff of base-sha..tested-sha scanned for `TODO`, `FIXME`, `XXX`, `HACK`, `mock`, `stub`, `placeholder`, `NotImplemented`, `pass  #`, empty bodies `{}; return;`, commented-out code blocks | git diff at tested SHA |
| R5 | **File-ownership drift** — changed files (base..tested) not covered by any task's declared scope → unmapped change (drift per AGENTS.md §4.1) | tasks.json (task file scopes if present), git diff |
| R6 | **Suspicious convergence** — tasks that reached DONE only after ≥ max_attempts-1 retries, or whose failing-criteria set changed mid-run (root-cause signature shift) | events.jsonl, attempts.json, criterion-attempts.json |
| R7 | **Mock/shortcut in gate-verified paths** — diff hunks inside files named by a task's checks that introduce mock/fixture/test-only branches in production paths (heuristic: test-framework imports in non-test files) | git diff, manifest gates |

Output:
- Human report → `$STATE_DIR/evidence/review/<run-id>/REVIEW.md`
- Machine findings → `$STATE_DIR/evidence/review/<run-id>/findings.json` (array; each finding has `id, severity, kind, location, evidence, suggestion`)
- Exit code: 0 = no CRITICAL/HIGH findings; 1 = findings exist; 2 = invalid invocation.

### 3.2 Tool + command: `sdd_review` / `/sdd review`

In `integrations/pi-extension/sdd-review.ts` (wired from `sdd-orchestrate.ts` like the dashboard):

- **Tool** `sdd_review`, parameters: `{ action: "run" | "deep" | "status", run_id?: string, base_sha?: string }`
  - `run` — executes `review.py` (Phase A), returns the report path + findings summary. Zero tokens.
  - `deep` (Phase C, opt-in) — reads `findings.json`, selects files flagged CRITICAL/HIGH (cap: 10 files per invocation, cost shown first), dispatches one Pi subagent per file cluster with the SPEC section + source; merges verdicts into `findings.json` as `kind: "semantic-drift"` entries. Requires operator confirmation of token cost.
  - `status` — shows last review report summary for the run.
- **Command** `/sdd review [run-id]` → same as `run`; `/sdd review deep [run-id]` → Phase C.

### 3.3 Widget/status integration

`sddctl status` gains one line when a review exists: `review: 7 findings (2 CRITICAL, 3 HIGH) — evidence/review/<run-id>/REVIEW.md`. The `sdd_monitor` JSON gains `lastReview: { at, findings: {total, critical, high, medium, low} }`. No widget change needed (data flows through existing monitor fields).

## 4. Documentation updates (mandatory in same change)

1. **`docs/USERS_GUIDE.md`** — new section "Code review (conformance)": when to run `/sdd review`, what the 7 checks cover, how to read REVIEW.md, how to trigger Phase C deep review and its token cost, how findings feed remediation dispatch (HIGH/CRITICAL findings on DONE tasks → open a remediation task, do NOT auto-downgrade states).
2. **New `docs/sdd-review.md`** — operator deep-dive: each check R1–R7 explained with examples of real findings, exit codes, JSON schema of findings.json, Phase C subagent prompt contract and cost cap, false-positive policy (LOW findings are advisory; CRITICAL/HIGH must be dispositioned — fixed, waived with authority, or converted to a remediation task).
3. **`README.md`** — one-line mention + link.

## 5. Acceptance criteria

- **AC1:** `sdd_review run` on the real `sdd-SPEC_Remediation-v4-55323a2f` run produces REVIEW.md + findings.json; the known legitimate blockers (CC-01, CCR-01) appear as documented gaps (MEDIUM, `kind: blocked-by-authority`) — NOT as implementation defects; the 14 DONE tasks produce no false CRITICAL findings.
- **AC2:** Deterministic fixture with an intentional stub (`// TODO implement`) and an unowned changed file yields exactly one HIGH R4 finding and one MEDIUM R5 finding, at correct locations.
- **AC3:** Fixture with a DONE task lacking verification.json yields an R3 CRITICAL finding (assessor≠implementer violation detectable).
- **AC4:** Zero-token: `run`/`status` actions make no model calls (code inspection + session log); `deep` action prints cost estimate and requires confirmation before any subagent dispatch.
- **AC5:** `sddctl status` and `sdd_monitor` show review summary fields after a review exists; widget unaffected.
- **AC6:** Exit codes per §3.1; malformed/missing run dir → exit 2 with explicit error.
- **AC7:** Regression: dashboard, monitor, dispatch, resume behaviors unchanged (deterministic P0 fixture still VERIFIED_COMPLETE).
- **AC8:** Docs updated per §4; USERS_GUIDE section renders correctly (markdown lint pass).

## 6. Evidence

- `evidence/sdd-review/AC1-real-run-report.md` (findings summary for the real run), AC2/AC3 fixture logs, AC4 session-log excerpt, AC7 regression output.
- Tested SHA recorded per AGENTS.md §4.5.

## 7. Rollback

Self-contained feature: revert removes `sdd-review.ts`, `review.py`, docs additions; no shared state formats change (review evidence is additive under `evidence/review/`).

## 8. Implementation order

1. `review.py` (R1–R7) + unit fixture tests (AC2/AC3/AC6).
2. `sdd-review.ts` tool/command wiring + status/monitor fields (AC4/AC5/AC7).
3. Docs: USERS_GUIDE section, `docs/sdd-review.md`, README line (AC8).
4. Validate on real run (AC1); commit per-step; merge after independent verification.
