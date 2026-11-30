# T-510 Post-Check — Fail-Closed Epic26 CI Gate (WR-19)

## Date
2026-11-12

## Change Summary
Converted `STATIC-OK` fail-open pattern in `scripts/verify/epic-2.6-compliance-gate.sh`
to fail-closed `BLOCKED/NOT_RUN` with nonzero exit contribution.

### Before (DEFECT)
```bash
log_pass "Gateway contract test file present (live run skipped — CI/no gateway) [C-API-1801/1802 STATIC-OK]"
```
Gate reported PASS without executing any gateway tests when CI env was set or
gateway health endpoint was unreachable.

### After (FIXED)
```bash
log_fail "Gateway contract tests BLOCKED — CI/no-gateway environment, tests NOT_RUN (WR-19 fail-closed)"
```
Gate now correctly fails when gateway tests cannot execute, preventing silent
pass-through in CI environments.

## Verification Results

### RED Test (Pre-Fix)
```
❌ RED CONFIRMED: Gate still emits STATIC-OK pass pattern
   Found: ✅ PASS: Gateway contract test file present (live run skipped — CI/no gateway) [C-API-1801/1802 STATIC-OK]
```

### GREEN Test (Post-Fix)
```
✅ GREEN: Gateway CI path correctly reports BLOCKED/NOT_RUN
✅ GREEN: Matrix enforcement section executed
=== T-510-static-ok-fail-closed PASSED ===
```

## Preserved Patterns
- Benign `grep -c ... || true` for matrix stale counts: PRESERVED
- Benign `grep -c ... || true` for static scans (secrets, adapters, mongo imports): PRESERVED
- Jest behavioral test fail-closed (WIR-011): ALREADY CORRECT, unchanged
- Gateway live-run fail-closed (WIR-011): ALREADY CORRECT, unchanged

## Contract Compliance
- WR-19: Fail-closed CI gate → SATISFIED
- G-CI: Gate fails closed in CI → SATISFIED
- IC-19: Integration check enforcement → SATISFIED
- No Docker restarts performed → CONFIRMED
- No out-of-scope files modified → CONFIRMED

## Files Changed
- `scripts/verify/epic-2.6-compliance-gate.sh` — STATIC-OK → BLOCKED/NOT_RUN
- `scripts/verify/__tests__/epic26-gate-static-ok.spec.sh` — NEW: shell-based RED/GREEN test
- `evidence/wiring-v2-1/T-510/RED_EVIDENCE.md` — NEW: pre-fix defect evidence
- `evidence/wiring-v2-1/T-510/post-check.md` — THIS FILE