# ACCEPTANCE AND LIMITATIONS

## Acceptance summary

Full ledger: `evidence/runtime-acceptance/FINAL_RECONCILED_LEDGER.md`
(in this repo at pinned SHA). Headline: **119 unique requirements —
113 PASS / 6 DEFERRED / 0 FAIL / 0 NOT_EXECUTED**.

Key evidence artifacts (same directory):
- `INDEPENDENT_FINAL_ACCEPTANCE_REPORT.md` — independent verifier report
- `AT15_I08_INTEGRATED_LIFECYCLE.log` — supervisor lifecycle (dispatch →
  interrupt → lease recovery → resume → VERIFIED_COMPLETE → obligations audit)
- `Z01-Z18_*` logs — configuration + zero-consumption runtime integration
- `reasoning_effort_verification.log` — RE-01..RE-08 (8/8 PASS)
- `TARGETED_REPLAY_REPORT.md`, `DISCREPANCY_CLOSURE_REPORT.md` — independent replays

## Deferred (operator restriction)

Live provider operational validation is **NOT_EXECUTED —
LIVE_PROVIDER_AUTHORIZATION_NOT_GRANTED** for: I05, AT18, F43-E, F43-F,
AT-L07, AT-L10. Original requirement IDs and future verification obligations
are preserved. No live compatibility or production-inference readiness is
claimed without authorized live evidence.

## Known limitations

1. Leafi vendor is an environment-local copy (gitignored by upstream policy);
   reproducibility is via the documented copy procedure.
2. Enforcement activation is deliberate (`sddctl init`); `doctor` reports FAIL
   on the missing approval digest before init — by design.
3. Periodic ledger-wide audit executes inside the dag-runner supervisor loop;
   there is no standalone ledger-wide audit command (per SPEC design).
4. Deterministic usage_metadata (zeros) in adapter responses when using the
   deterministic transport — cost tracking requires live mode.

## Zero consumption

The entire acceptance program consumed **$0.00** provider tokens. The
deterministic transport is opt-in (`SEMANTIC_SDD_TEST_TRANSPORT`), unset by
default, and cannot generate accepted production evidence.
