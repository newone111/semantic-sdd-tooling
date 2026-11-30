# T-510 RED Evidence — STATIC-OK Fail-Open Defect

## Date
2026-11-12

## Defect
`scripts/verify/epic-2.6-compliance-gate.sh` line ~131 logs PASS when gateway
tests are skipped due to CI/no-gateway detection:

```bash
log_pass "Gateway contract test file present (live run skipped — CI/no gateway) [C-API-1801/1802 STATIC-OK]"
```

This is a **fail-open** pattern: the gate reports PASS without executing any
gateway contract tests. In CI environments (where `CI` env var is set or the
gateway health endpoint is unreachable), the entire gateway test phase is
bypassed silently.

## Reproduction Scenario
1. Set `CI=true` environment variable
2. Ensure `e2e/gateway/nginx-integration.v18.spec.js` exists (file presence check passes)
3. Run `scripts/verify/epic-2.6-compliance-gate.sh`
4. Observe: gate logs `✅ PASS: Gateway contract test file present (live run skipped — CI/no gateway) [C-API-1801/1802 STATIC-OK]`
5. No gateway tests were executed, yet the gate can still exit 0 if all other checks pass

## Expected Behavior (Post-Fix)
- CI/no-gateway → log BLOCKED/NOT_RUN, set PASS=false, contribute to nonzero exit
- Jest behavioral test failure → gate exits nonzero (already implemented via WIR-011)
- Missing test deps → BLOCKED, not PASS
- Benign grep-count `|| true` patterns preserved (matrix counts, static scans)

## Contract References
- WR-19: Fail-closed CI gate
- G-CI: Gate must fail closed in CI
- IC-19: Integration check enforcement
- WIR-011 / DEC-08: FAIL-CLOSED precedent already applied to Jest sections