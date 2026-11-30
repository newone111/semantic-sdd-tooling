#!/usr/bin/env bash
# I08/W-INT-5: Crash recovery and non-convergence handling tests.
# Validates: stale lease reclamation, corrupt state detection,
# worker timeout escalation, per-criterion non-convergence tracking.
#
# Each test uses an isolated STATE_DIR to avoid cross-contamination.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SDDCTL="$(cd "$SCRIPT_DIR/.." && pwd)/sddctl"
DAG_RUNNER="$(cd "$SCRIPT_DIR/../adapter" && pwd)/dag-runner.py"

PASS=0
FAIL=0
TESTS_RUN=()

pass_test() {
  PASS=$((PASS + 1))
  TESTS_RUN+=("PASS: $1")
  echo "  ✓ PASS: $1"
}

fail_test() {
  FAIL=$((FAIL + 1))
  TESTS_RUN+=("FAIL: $1 — $2")
  echo "  ✗ FAIL: $1 — $2"
}

cleanup_dirs=()
make_state_dir() {
  local d
  d=$(mktemp -d /tmp/sdd-i08-test-XXXXXX)
  cleanup_dirs+=("$d")
  echo "$d"
}

cleanup() {
  for d in "${cleanup_dirs[@]}"; do
    rm -rf "$d" 2>/dev/null || true
  done
}
trap cleanup EXIT

# ── Test 1: Stale lease reclamation (dead PID) ──────────────────────────────
test_stale_lease() {
  local name="stale_lease_reclamation"
  local sd
  sd=$(make_state_dir)
  export SEMANTIC_SDD_STATE_DIR="$sd"

  # Create a fake active.execution with a PID that doesn't exist.
  # Use PID 999999 which is extremely unlikely to be alive.
  cat > "$sd/active.execution" <<'EOF'
{"runId":"run-001","taskId":"task-A","phase":"A","pid":999999,"approvalDigest":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","admittedAt":"2025-01-01T00:00:00Z"}
EOF

  local output
  output=$(bash "$SDDCTL" resume 2>&1) || true

  if echo "$output" | grep -q "STALE_LEASE_RECLAIMED"; then
    if [ ! -f "$sd/active.execution" ]; then
      pass_test "$name"
    else
      fail_test "$name" "active.execution not removed after reclaim"
    fi
  else
    fail_test "$name" "expected STALE_LEASE_RECLAIMED in output: $output"
  fi
}

# ── Test 2: Corrupt state — malformed JSON ──────────────────────────────────
test_corrupt_json() {
  local name="corrupt_state_malformed_json"
  local sd
  sd=$(make_state_dir)
  export SEMANTIC_SDD_STATE_DIR="$sd"

  echo "NOT VALID JSON {{{" > "$sd/active.execution"

  local output rc=0
  output=$(bash "$SDDCTL" resume 2>&1) || rc=$?

  if [ "$rc" -ne 0 ] && echo "$output" | grep -q "PHASE_STATE_UNVERIFIED"; then
    pass_test "$name"
  else
    fail_test "$name" "expected PHASE_STATE_UNVERIFIED with non-zero exit; got rc=$rc output=$output"
  fi
}

# ── Test 3: Corrupt state — missing required fields ─────────────────────────
test_corrupt_missing_fields() {
  local name="corrupt_state_missing_fields"
  local sd
  sd=$(make_state_dir)
  export SEMANTIC_SDD_STATE_DIR="$sd"

  # Valid JSON but missing 'pid' and 'admittedAt'.
  echo '{"runId":"run-001","taskId":"task-A","phase":"A","approvalDigest":"abc"}' > "$sd/active.execution"

  local output rc=0
  output=$(bash "$SDDCTL" resume 2>&1) || rc=$?

  if [ "$rc" -ne 0 ] && echo "$output" | grep -q "PHASE_STATE_UNVERIFIED"; then
    pass_test "$name"
  else
    fail_test "$name" "expected PHASE_STATE_UNVERIFIED for missing fields; got rc=$rc output=$output"
  fi
}

# ── Test 4: Clean state — no active execution ───────────────────────────────
test_clean_state() {
  local name="clean_state_no_active_execution"
  local sd
  sd=$(make_state_dir)
  export SEMANTIC_SDD_STATE_DIR="$sd"

  local output
  output=$(bash "$SDDCTL" resume 2>&1)

  if echo "$output" | grep -q "no active execution"; then
    pass_test "$name"
  else
    fail_test "$name" "expected clean resume message; got: $output"
  fi
}

# ── Test 5: Worker timeout — alive PID exceeding 2x duration ────────────────
test_worker_timeout() {
  local name="worker_timeout_duplicate_owner"
  local sd
  sd=$(make_state_dir)
  export SEMANTIC_SDD_STATE_DIR="$sd"
  # Set expected duration to 1 second so 2x = 2 seconds threshold.
  export EXPECTED_TASK_DURATION=1

  # Use our own PID (alive) with an admittedAt far in the past.
  local my_pid=$$
  cat > "$sd/active.execution" <<EOF
{"runId":"run-002","taskId":"task-B","phase":"A","pid":${my_pid},"approvalDigest":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","admittedAt":"2020-01-01T00:00:00Z"}
EOF

  local output rc=0
  output=$(bash "$SDDCTL" resume 2>&1) || rc=$?

  if [ "$rc" -ne 0 ] && echo "$output" | grep -q "DUPLICATE_OWNER"; then
    pass_test "$name"
  else
    fail_test "$name" "expected DUPLICATE_OWNER; got rc=$rc output=$output"
  fi

  unset EXPECTED_TASK_DURATION
}

# ── Test 6: Per-criterion non-convergence in dag-runner.py ──────────────────
test_per_criterion_nonconvergence() {
  local name="per_criterion_nonconvergence_tracking"
  local sd
  sd=$(make_state_dir)
  export SEMANTIC_SDD_STATE_DIR="$sd"

  # Verify the criterion-attempts methods exist and work via a quick Python check.
  local output rc=0
  output=$(python3 -c "
import sys, os, json, tempfile
sys.path.insert(0, '$(dirname "$DAG_RUNNER")')
from pathlib import Path

# Import RunState from dag-runner
import importlib.util
spec = importlib.util.spec_from_file_location('dag_runner', '$DAG_RUNNER')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
RunState = mod.RunState

sd = Path('$sd')
run_dir = sd / 'runs' / 'test-run'
state = RunState(run_dir)

# Simulate 3 attempts on same criterion with same root cause
for i in range(3):
    count = state.bump_criterion_attempt('task-X', 'crit-1', 'root-A')

# 4th attempt with same root cause should be 4
count_same = state.bump_criterion_attempt('task-X', 'crit-1', 'root-A')

# New root cause should reset to 1
count_new = state.bump_criterion_attempt('task-X', 'crit-1', 'root-B')

print(f'same_root={count_same}')
print(f'new_root={count_new}')

# Verify persistence file exists
ca_path = run_dir / 'criterion-attempts.json'
if ca_path.exists():
    print('persisted=yes')
else:
    print('persisted=no')
" 2>&1) || rc=$?

  if [ "$rc" -eq 0 ] \
     && echo "$output" | grep -q "same_root=4" \
     && echo "$output" | grep -q "new_root=1" \
     && echo "$output" | grep -q "persisted=yes"; then
    pass_test "$name"
  else
    fail_test "$name" "unexpected output: $output (rc=$rc)"
  fi
}

# ── Test 7: Resume command exists in sddctl usage ───────────────────────────
test_resume_in_usage() {
  local name="resume_command_registered"
  local output
  output=$(bash "$SDDCTL" 2>&1 || true)

  if echo "$output" | grep -q "resume"; then
    pass_test "$name"
  else
    fail_test "$name" "resume not found in usage output"
  fi
}

# ── Run all tests ────────────────────────────────────────────────────────────
echo "=== I08/W-INT-5 Recovery Tests ==="
echo ""

test_stale_lease
test_corrupt_json
test_corrupt_missing_fields
test_clean_state
test_worker_timeout
test_per_criterion_nonconvergence
test_resume_in_usage

echo ""
echo "=== Results: $PASS passed, $FAIL failed ==="
for t in "${TESTS_RUN[@]}"; do
  echo "  $t"
done

[ "$FAIL" -eq 0 ] || exit 1