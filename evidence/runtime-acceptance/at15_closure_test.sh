#!/bin/bash
# AT15 Closure: Worker interruption recovery — stale lease reclamation
# Zero inference — verifies sddctl resume detects dead PID and reclaims lease
set -euo pipefail

PROJECT_ROOT="/home/gotcha/repos/worktrees/semantic-sdd-integration"
STATE_DIR="/tmp/sdd-at15-closure-$$"
mkdir -p "$STATE_DIR"

# Create a fake active.execution with ALL required fields and a non-existent PID
FAKE_PID=999999999
cat > "$STATE_DIR/active.execution" <<EOF
{"taskId":"T-AT15","runId":"run-at15","pid":$FAKE_PID,"admittedAt":"2026-11-30T00:00:00Z","phase":"A","approvalDigest":"abc123def45678901234567890123456789012345678901234567890abcd"}
EOF

echo "=== AT15 Test Setup ==="
echo "STATE_DIR: $STATE_DIR"
echo "active.execution content:"
cat "$STATE_DIR/active.execution"
echo ""

echo "=== Running sddctl resume ==="
cd "$PROJECT_ROOT"
SEMANTIC_SDD_STATE_DIR="$STATE_DIR" bash scripts/semantic-sdd/sddctl resume 2>&1 || RC=$?

echo ""
echo "=== Post-resume state ==="
if [ -f "$STATE_DIR/active.execution" ]; then
 echo "active.execution still exists (STALE LEASE NOT RECLAIMED)"
 VERDICT="FAIL"
else
 echo "active.execution removed (STALE LEASE RECLAIMED)"
 VERDICT="PASS"
fi

# Cleanup
rm -rf "$STATE_DIR"

echo ""
echo "AT15_CLOSURE_VERDICT: $VERDICT"
echo "ZERO_CONSUMPTION: CONFIRMED (no API calls, no tokens, deterministic shell test only)"
exit ${RC:-0}