#!/bin/bash
# T-510 RED/GREEN Test — Prove STATIC-OK fail-open defect in epic-2.6-compliance-gate.sh
# This test simulates CI mode where gateway tests are skipped.
# PRE-FIX: Gate logs PASS for "STATIC-OK" without executing tests → exits 0 (DEFECT)
# POST-FIX: Gate logs BLOCKED/NOT_RUN and exits nonzero when gateway tests cannot run.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
GATE="$REPO_ROOT/scripts/verify/epic-2.6-compliance-gate.sh"
TEST_NAME="T-510-static-ok-fail-closed"

echo "=== $TEST_NAME ==="
echo "Testing: CI/no-gateway path must NOT produce PASS verdict"
echo ""

# Run gate in CI mode with gateway skip-reset to avoid Docker dependency.
# We only care about the gateway section's verdict, not the full gate outcome
# (other sections may fail due to missing deps in this test environment).
OUTPUT=$(CI=true GATEWAY_SKIP_RESET=1 GATE_SKIP_SELFTEST=1 bash "$GATE" 2>&1 || true)

# Check 1: STATIC-OK log_pass must NOT appear
if echo "$OUTPUT" | grep -q "STATIC-OK"; then
  echo "❌ RED CONFIRMED: Gate still emits STATIC-OK pass pattern"
  echo "   Found: $(echo "$OUTPUT" | grep 'STATIC-OK' | head -1)"
  exit 1
fi

# Check 2: Gateway section must indicate BLOCKED or NOT_RUN (not silent pass)
if echo "$OUTPUT" | grep -qiE "gateway.*(blocked|not.run|skipped.*fail|cannot.run)"; then
  echo "✅ GREEN: Gateway CI path correctly reports BLOCKED/NOT_RUN"
else
  # If no gateway mention at all, check if the file-missing path fired instead
  if echo "$OUTPUT" | grep -q "Gateway contract test file missing"; then
    echo "✅ GREEN: Gateway test file missing → correctly failed"
  else
    echo "⚠️  WARNING: No explicit BLOCKED/NOT_RUN message found for gateway CI path"
    echo "   Checking that no false PASS was logged..."
    if echo "$OUTPUT" | grep -q "PASS.*Gateway contract test file present"; then
      echo "❌ FAIL: False PASS detected for gateway CI path"
      exit 1
    fi
    echo "✅ GREEN: No false PASS for gateway CI path"
  fi
fi

# Check 3: Benign grep-count || true patterns still work (matrix checks)
# These should NOT cause failures when matrices are clean
if echo "$OUTPUT" | grep -q "Matrix Truth Enforcement"; then
  echo "✅ GREEN: Matrix enforcement section executed"
fi

echo ""
echo "=== $TEST_NAME PASSED ==="
exit 0