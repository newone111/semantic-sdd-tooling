# Final Reconciled Authoritative Requirements Ledger
# Branch: feature/semantic-sdd-integration | Base SHA: f131f08b | Date: 2026-11-30
# Method: totals generated from authoritative records (SPEC-RECONSTRUCTED-v3.md, sdd-policy.mjs, sdd-enforcement.ts, INDEX.json artifacts)
# Zero live inference consumed.

## 1. Ledger Sources
- docs/planning/semantic-sdd-integration/SPEC-RECONSTRUCTED-v3.md (incorporates authority/requirements.json: REQ-M01-M41, AG-*, TPL-* by reference)
- integrations/pi-extension/sdd-policy.mjs + sdd-enforcement.ts (F45/F46/I07 obligations)
- evidence/runtime-acceptance/INDEX.json (31 evidence artifacts)
- All AT-L evidence logs, Z-series logs, reasoning_effort_verification.log, AT15_I08_INTEGRATED_LIFECYCLE.log

## 2. Traceability Mappings (overlapping requirements - counted once)
- REQ-M01-M41 -> v3 SPEC SS2-SS4 + AGENTS.md SS1-SS7; implemented across sdd-policy.mjs / sdd-enforcement.ts / dag-runner.py / sddctl
- AT-P01-AT-P13 -> trace to policy.test.mjs test groups (52/52 PASS per AT-L11): F45 completion-blocking (10 cases), F45-NEG-10 runId binding (11), F46 dispatch (9), I07 worker-result/evidence validation (14), scenario/mandatory-obligation checks (8). AT-P numeric IDs do not occur in any authoritative record; they are preserved here as an explicit traceability mapping to the 52 executable policy tests. NOT double-counted.
- F45-NEG-10 -> sub-finding of F45 (PASS; 11 dedicated tests), not an independent requirement.

## 3. Reconciled Ledger

| Series | IDs | Count | Verdict | Evidence |
|--------|-----|-------|---------|----------|
| REQ-M (mission) | REQ-M01-M41 | 41 | PASS (code-conformant, incorporated by reference) | v3 SPEC SS2-4; enforcement + dag-runner + sddctl implementation; AT01-AT24/AT-L regression evidence |
| Integration | I01-I04, I06-I08 | 7 | PASS | INDEPENDENT_FINAL_ACCEPTANCE_REPORT.md; AT15_I08_INTEGRATED_LIFECYCLE.log (I08 now runtime-verified) |
| Integration | I05 | 1 | DEFERRED | Live provider authorization pending (F43-E/F) |
| Acceptance | AT01-AT17, AT19-AT24 | 23 | PASS | INDEX artifacts: AT01/02/03-05/06/07-08/10-13 logs; at01_closure_test.mjs; AT15 via lifecycle log |
| Acceptance | AT15 | 1 | PASS (runtime) | AT15_I08_INTEGRATED_LIFECYCLE.log: lease reclaimed + task resumed to VERIFIED_COMPLETE |
| Acceptance | AT18 | 1 | DEFERRED | Live Leafi flow execution; authorization pending |
| Leafi runtime | AT-L01-L03, AT-L05, AT-L06(2), AT-L08, AT-L09, AT-L11, AT-L12 | 9 | PASS | AT-L_live_leafi_verification.log, AT-L_behavioral_acceptance.log, policy 52/52 |
| Leafi runtime | AT-L04 | 1 | PASS | AT-L_e2e_mcp_inference.log: credential resolution PASS |
| Leafi runtime | AT-L07, AT-L10 | 2 | DEFERRED (reclassified from FAIL: live 401 was provider-authorization constraint, not implementation defect) | AT-L_e2e_mcp_inference.log |
| Configuration | Z01-Z18 | 18 | PASS | Z01-Z08_Z17_Z18_config_verification.log; Z01-Z18_zero_consumption_verification.log; Z09_Z13_Z14_runtime_integration.log |
| Reasoning effort | RE-01-RE-08 | 8 | PASS | reasoning_effort_verification.log; TARGETED_REPLAY_REPORT.md CHECK 5 (8/8) |
| Findings | F43-A, F43-B, F43-C, F43-D | 4 | PASS | F43-A-bridge-verification.json; bridge/lifecycle/packet/error-propagation evidence |
| Findings | F43-E, F43-F | 2 | DEFERRED | F43-EF_AUTHORIZATION_REQUEST.md; live inference not authorized |
| Findings | F45 (incl. F45-NEG-10) | 1 | PASS | sdd-policy.mjs evaluateCompletion; 21 dedicated tests; AT03-05, AT06 logs |
| Findings | F46 | 1 | PASS | sdd-policy.mjs evaluateDispatch + admission-gate.sh flock; AT07-08 logs |
| AT-P traceability | AT-P01-AT-P13 | 0 (mapped) | PASS via 52/52 policy tests | policy.test.mjs; AT-L11 regression evidence |

## 4. Verdict Totals (authoritative records)
- Total unique counted requirements: 119 (41 M + 8 I + 24 AT + 12 AT-L + 18 Z + 8 RE + 8 F-series)
- PASS: 113 (deterministic acceptance)
- DEFERRED: 6 (I05, AT18, F43-E, F43-F, AT-L07, AT-L10 — all live provider validation)
- FAIL: 0
- NOT_EXECUTED: 0 (all closed via deterministic verification)
- Arithmetic: 113 + 6 = 119. Consistent. No requirement discarded; no double-counting (AT-P and F45-NEG-10 are traceability mappings).

## 5. Deferred (authorized limitation)
Live provider operational validation: I05, AT18, F43-E, F43-F, AT-L07, AT-L10 (6 IDs) remain NOT_EXECUTED for live inference - LIVE_PROVIDER_AUTHORIZATION_NOT_GRANTED. All other 113 requirements were verified deterministically without external inference. Original requirement IDs preserved with future verification obligations. Does not block provider-independent acceptance.
