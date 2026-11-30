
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
