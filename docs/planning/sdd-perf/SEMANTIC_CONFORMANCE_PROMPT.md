# Semantic Conformance Prompt — augment every SPEC with this block

Paste this block at the END of every SPEC (or reference it via `SPEC-AUGMENTATION: semantic-conformance-v1`).
It mandates semantic PRE / POST / DONE analysis on top of the structural gates — the layer that
SPEC_Remediation-v5's gates lacked (clause-coverage ≈ 0.17 → 4 escaped gaps caught only by manual audit).

---

## SEMANTIC CONFORMANCE AUGMENTATION (mandatory — binds the implementing agent and the supervisor)

### A. Clause extraction (PRE, at SPEC acceptance — before any run starts)

1. Extract EVERY MUST / SHALL / MUST NOT clause from every contract (C-xx) into a numbered clause
   register: `CL-<contract>-<nn>: <exact clause text> → affected file(s)/symbol(s) → observable behavior`.
2. For EACH clause, register a deterministic assertion gate in the manifest (grep/node/jest selector):
   - Positive assertion: the required symbol/behavior EXISTS (`grep -q ...`, route mounted, copy present).
   - Negative assertion: forbidden patterns ABSENT (`! grep -q 'permanently remove' <file>`).
   - Scope rule: every grep covers the FULL file list named by the clause (v5 failure: clause said
     `packages/data-provider` but gate grepped only `client/src`).
3. Clause coverage = registered assertion gates ÷ clauses. **The run may not start unless coverage ≥ 0.8.**
   A clause with no assertion gate is a `SPEC_NOT_READY` blocker (AGENTS.md §2.2), not an implementation detail.

### B. Semantic PRE analysis (per task, before first edit)

Before touching source, the implementing agent MUST produce, per assigned clause:
- **Baseline behavior:** what the code does TODAY for this clause (cite file:line), and whether it already
  satisfies, partially satisfies, or violates it (WRONG-IMPLEMENTATION / PARTIAL / NOT-IMPLEMENTED).
- **Expected behavior:** restated in the agent's own words from the clause — NOT copied from the SPEC.
- **PRE proof:** for a defect clause, a failing assertion (test or gate) reproduced on unchanged source (RED).
  If PRE cannot run, record `PRE_UNVERIFIED: <reason>` — never claim RED.

### C. Semantic POST analysis (per task, before proposing DONE)

After the smallest change, the agent MUST produce, per clause:
- **Clause verdict:** SATISFIED / PARTIAL / VIOLATED, with file:line evidence of the NEW behavior.
- **Counter-evidence sweep:** actively search for ways the change satisfies the letter but violates the
  intent: letter-vs-intent mismatch, edge cases, callers/consumers affected outside the diff, UX copy
  claims, error/fallback paths (the v5 orphan-fallback class: fallback existed, typed response did not).
- **Negative case:** at least one adversarial check per clause (the input/state that would expose a
  partial implementation), executed and recorded.
- **Consumer check:** name every caller/consumer of the changed symbol and confirm each still compiles
  and behaves per its own contract.

### D. DONE semantic review (per task, gate before F45)

The task may NOT enter `DONE` until an INDEPENDENT semantic review passes. The implementer cannot
self-certify. The reviewer (distinct identity, F45) MUST:
1. Read the clause register entry and the post-change source at the tested SHA (not the diff summary).
2. Answer for EACH clause: "Does the implementation satisfy the clause AS WRITTEN, including intent,
   error paths, and consumers?" — verdict SATISFIED/PARTIAL/VIOLATED with file:line evidence.
3. Run the clause's assertion gate(s) and confirm exit codes.
4. Record `semantic-review.json` per task: `{clauses: [{id, verdict, evidence}], gaps: [...], verdict}`.
   Any PARTIAL/VIOLATED ⇒ the task returns to REMEDIATION_REQUIRED with the clause id as the failing
   criterion. A DONE without a semantic-review record is `F45_INVALID` (same class as missing verification).

### E. Run-level semantic conformance (before VERIFIED_COMPLETE)

1. `/sdd review` (deterministic R1–R7) MUST have been executed at the tested SHA — mandatory, not opt-in.
2. `sdd_review {action:"deep"}` on every contract-touched file (controllers, contract UX components,
   data-provider packages): one subagent per file (cap 10) answers "does this file satisfy the SPEC's
   behavioral clauses?" — findings merge into the reconciliation record.
3. Reconciliation requires: clause coverage ≥ 0.8, zero unresolved clause verdicts below SATISFIED,
   zero undispositioned deep-review findings. Otherwise the run ends `NON_PASS` with the clause ids as
   the failing criteria — exactly what becomes the next remediation SPEC's TODOs.

### F. Machine-checkable outputs (so the supervisor can enforce this)

- `runs/<run-id>/clauses.json` — the clause register with per-clause gate ids and coverage ratio.
- `runs/<run-id>/tasks/<id>/semantic-pre.json` / `semantic-post.json` / `semantic-review.json`.
- `sddctl status` prints `clause-coverage: X.XX` and `semantic-gaps: N`; the dashboard renders both.
- Escaped gaps found by any later audit are ingested back: each becomes a new clause gate + a lessons
  entry enforced against the next SPEC (self-improving loop).
---

## Why this block exists (evidence)

- v5 gates tested Jest suites that mock Mongo → C22 read-path migration invisible.
- Gate grep scoped to `client/src` → dead export in `packages/data-provider` survived (C24).
- Jest validated rendering, not copy → "permanently remove" survived (C25).
- Fallback path tested "no crash" → missing typed `ORPHAN_CATALOG_ONLY` response invisible (C23).
- Deterministic review never ran on v5; deep review was opt-in and never dispatched.
- This augmentation converts each of those escapes into a mandatory, machine-checkable assertion.
