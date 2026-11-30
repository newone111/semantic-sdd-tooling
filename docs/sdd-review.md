# SDD Code Review — Operator Deep-Dive

Deterministic conformance review of an SDD run against its SPEC. Trigger:
`/sdd review [run-id]` or `sdd_review {action:"run", run_id?: "...", base_sha?: "..."}`.
Zero token consumption (reads persisted state + git diff only).

## Checks (R1–R7)

| Check | What it detects | Severity examples |
|---|---|---|
| R1 AC-coverage gap | registered criteria / gates with no DONE task covering them (PRE/POST/NEG/IC criteria map to their owner task, e.g. IC-GR-110-01 → GR-110) | CRITICAL for frozen-gate criteria |
| R2 task completeness | tasks not DONE: state, attempts, failing criteria, dispatch status | HIGH (remediation/nonconvergent), MEDIUM (unverified), LOW (blocked) |
| R3 F45 record integrity | DONE task without verification.json, assessor == implementer, verdict ≠ EXPLICIT_PASS | CRITICAL |
| R4 stub/placeholder scan | TODO / FIXME / XXX / HACK / placeholder / NotImplemented added in base..tested diff | HIGH |
| R5 file-ownership drift | changed files outside every task's declared `files` scope | MEDIUM |
| R6 suspicious convergence | DONE reached only after ≥2 non-DONE transitions | LOW |
| R7 mock in gate-verified path | test-framework imports / jest.mock / vi.mock / sinon.stub in non-test files | HIGH |

## Outputs

- `evidence/review/<run-id>/REVIEW.md` — human report grouped by severity
- `evidence/review/<run-id>/findings.json` — machine-readable:
  `{"summary": {"tested_sha", "findings_total", "findings_by_severity", "findings_by_kind"}, "findings": [{id, severity, kind, location, evidence, suggestion}]}`

`sddctl status` prints a `review:` line; `sdd_monitor` returns `lastReview`.

## Exit codes

- `0` — no CRITICAL/HIGH findings
- `1` — findings exist (a valid result; inspect the report)
- `2` — invalid invocation / missing run directory

## Phase C — deep semantic review (opt-in)

`sdd_review {action:"deep"}` lists files flagged CRITICAL/HIGH (cap 10 per
invocation) with a dispatch plan. It consumes model tokens: confirm with the
operator first, then dispatch one subagent per file with (1) the governing SPEC
section, (2) the file source at the tested SHA, (3) the finding evidence, and
ask for interpretation drift (implementation not matching SPEC intent). Merge
verdicts into findings.json or convert to remediation tasks.

## False-positive disposition policy

- CRITICAL/HIGH must be dispositioned: **fixed**, **waived with explicit
  authority**, or **converted to a remediation task** (via
  `sdd_dispatch_worker`).
- LOW findings are advisory.
- Blocked-by-authority gaps (contract conflicts, unapproved amendments) are
  documented gaps, not implementation defects.
- Review never downgrades DONE states automatically — acceptance evidence
  stands until independently invalidated.

## Rollback

Self-contained feature: revert removes `sdd-review.ts`, `review.py`, and the
status/monitor fields; review evidence under `evidence/review/` is additive.
