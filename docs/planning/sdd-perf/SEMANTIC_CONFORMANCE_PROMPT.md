# Semantic Conformance Augmentation — generic SPEC block (v1)

Paste this block at the END of ANY SPEC (or reference `SPEC-AUGMENTATION: semantic-conformance-v1`).
It mandates semantic PRE / POST / DONE analysis, verification, and conformance on top of the
structural gates. It is SPEC-agnostic: nothing below refers to a particular contract, repository,
or implementation.

---

## SEMANTIC CONFORMANCE AUGMENTATION (mandatory — binds the implementing agent and the supervisor)

### A. Clause extraction and coverage gate (PRE, at SPEC acceptance — before any run starts)

1. Extract EVERY MUST / SHALL / MUST NOT clause from every contract into a numbered clause register:
   `CL-<contract>-<nn>: <exact clause text> → affected file(s)/symbol(s) → observable behavior`.
2. For EACH clause register a deterministic assertion gate in the manifest (grep / node / test selector):
   - **Positive assertion:** the required symbol, behavior, route, or copy EXISTS.
   - **Negative assertion:** forbidden patterns are ABSENT.
   - **Scope rule:** every search/assertion covers the FULL set of files and packages the clause names —
     never a subset (mis-scoped checks are the primary escape vector).
3. Clause coverage = registered assertion gates ÷ extracted clauses.
   **The run may not start unless clause coverage ≥ 0.8.** A clause with no assertion gate is a
   `SPEC_NOT_READY` blocker, not an implementation detail.

### B. Semantic PRE analysis (per task, before first edit)

Before touching source, the implementing agent MUST produce, per assigned clause:
- **Baseline behavior:** what the code does TODAY for this clause (cite file:line), classified
  SATISFIED / PARTIAL / WRONG-IMPLEMENTATION / NOT-IMPLEMENTED.
- **Expected behavior:** restated in the agent's own words from the clause — not copied from the SPEC.
- **PRE proof:** for a defect clause, a failing assertion (test or gate) reproduced on unchanged source
  (RED). If PRE cannot run, record `PRE_UNVERIFIED: <reason>` — never claim RED.

### C. Semantic POST analysis (per task, before proposing DONE)

After the smallest change, per clause the agent MUST produce:
- **Clause verdict:** SATISFIED / PARTIAL / VIOLATED, with file:line evidence of the NEW behavior.
- **Counter-evidence sweep:** actively search for ways the change satisfies the letter but violates the
  intent: letter-vs-intent mismatch, error and fallback paths, edge cases, callers/consumers affected
  outside the diff, user-facing claims made by UI copy or responses.
- **Negative case:** at least one executed adversarial check per clause (the input/state that would
  expose a partial implementation).
- **Consumer check:** name every caller/consumer of each changed symbol and confirm each still behaves
  per its own contract.

### D. DONE semantic review (per task, gate before F45 verification)

A task may NOT enter DONE until an INDEPENDENT semantic review passes. The implementer cannot
self-certify. The reviewer (distinct identity, per F45) MUST:
1. Read the clause register entry and the post-change source at the tested SHA (not the diff summary).
2. Answer for each clause: "Does the implementation satisfy the clause AS WRITTEN, including intent,
   error paths, and consumers?" — verdict SATISFIED / PARTIAL / VIOLATED with file:line evidence.
3. Run the clause's assertion gate(s) and confirm exit codes.
4. Record `semantic-review.json` per task: `{clauses: [{id, verdict, evidence}], gaps: [...], verdict}`.
   Any PARTIAL/VIOLATED verdict returns the task to REMEDIATION_REQUIRED with the clause id as the
   failing criterion. A DONE without a semantic-review record is `F45_INVALID`.

### E. Run-level semantic conformance (before VERIFIED_COMPLETE)

1. Deterministic review (`/sdd review`, R1–R7) MUST have been executed at the tested SHA — mandatory,
   not opt-in.
2. Deep semantic review on every contract-touched file: one subagent per file (cap 10) answers "does
   this file satisfy the SPEC's behavioral clauses?"; findings merge into the reconciliation record.
3. Reconciliation requires: clause coverage ≥ 0.8, zero unresolved clause verdicts below SATISFIED,
   zero undispositioned deep-review findings. Otherwise the run ends NON_PASS with the failing clause
   ids — which become the next remediation SPEC's TODOs.

### F. Machine-checkable outputs (so the supervisor can enforce this)

- `runs/<run-id>/clauses.json` — the clause register with per-clause gate ids and the coverage ratio.
- `runs/<run-id>/tasks/<id>/semantic-pre.json`, `semantic-post.json`, `semantic-review.json`.
- `sddctl status` prints `clause-coverage: X.XX` and `semantic-gaps: N`; the dashboard renders both.
- Escaped gaps found by any later audit are ingested back: each becomes a new assertion gate plus a
  lessons entry enforced against the next SPEC (self-improving loop).

### G. Self-improvement loop (continuous, SPEC-agnostic)

Every post-run audit that finds gaps MUST be ingested: each escaped gap converts into (a) a new
assertion gate template, (b) a scope rule, or (c) a deep-review check, persisted in a lessons ledger
and enforced against every subsequent SPEC. Reviewer recall (deep-review findings vs. later external
audit findings) is itself measured per SPEC and drives reviewer-prompt escalation.
