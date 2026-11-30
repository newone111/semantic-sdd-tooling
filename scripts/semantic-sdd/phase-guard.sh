#!/usr/bin/env bash
# Phase-gated concurrency admission control for Semantic SDD Integration.
# Enforces exclusive execution phases (Phase A: Pi-bolt only; Phase B: Leafi only)
# using existing harness controls without custom IPC or Pi-bolt modification.
#
# Usage:
#   phase-guard.sh check-phase          — print current phase (PHASE_A or PHASE_B)
#   phase-guard.sh set-phase <A|B>      — set active phase
#   phase-guard.sh verify-settled       — exit 0 if no active workers/runs, 1 otherwise
#   phase-guard.sh assert-phase <A|B>   — exit 0 if current phase matches, 1 with PHASE_VIOLATION otherwise
#
# Environment:
#   SEMANTIC_SDD_STATE_DIR — state directory (default: /tmp/semantic-sdd)
#   LEAFI_LIST_RUNS_CMD  — command to list active Leafi runs (default: leafi_list_runs)
#   PI_TASK_STATE_CMD    — command to check Pi-bolt task state (default: pi-task-state)

set -euo pipefail

STATE_DIR="${SEMANTIC_SDD_STATE_DIR:-/tmp/semantic-sdd}"
PHASE_FILE="$STATE_DIR/phase.state"
LEAFI_CMD="${LEAFI_LIST_RUNS_CMD:-leafi_list_runs}"
PI_CMD="${PI_TASK_STATE_CMD:-pi-task-state}"

mkdir -p "$STATE_DIR"

cmd_check_phase() {
  if [ ! -f "$PHASE_FILE" ]; then
    echo "PHASE_A"
    return 0
  fi
  local phase
  phase=$(cat "$PHASE_FILE" 2>/dev/null || echo "PHASE_A")
  case "$phase" in
    PHASE_A|PHASE_B) echo "$phase" ;;
    *) echo "PHASE_STATE_CORRUPT"; exit 1 ;;
  esac
}

cmd_set_phase() {
  local requested="${1:-}"
  case "$requested" in
    A) echo "PHASE_A" > "$PHASE_FILE"; echo "PHASE_SET: PHASE_A" ;;
    B) echo "PHASE_B" > "$PHASE_FILE"; echo "PHASE_SET: PHASE_B" ;;
    *) echo "INVALID_PHASE: '$requested' — must be A or B"; exit 1 ;;
  esac
}

cmd_assert_phase() {
  local expected="${1:-}"
  local current
  current=$(cmd_check_phase)
  case "$expected" in
    A) expected="PHASE_A" ;;
    B) expected="PHASE_B" ;;
    *) echo "INVALID_PHASE: '$expected'"; exit 1 ;;
  esac
  if [ "$current" = "$expected" ]; then
    echo "PHASE_OK: $current"
    exit 0
  else
    echo "PHASE_VIOLATION: expected=$expected actual=$current"
    exit 1
  fi
}

cmd_verify_settled() {
  local unsettled=0

  # Check Leafi runs
  if command -v "$LEAFI_CMD" >/dev/null 2>&1; then
    local leafi_output
    leafi_output=$("$LEAFI_CMD" 2>/dev/null || echo "")
    if echo "$leafi_output" | grep -qi '"status".*"running"'; then
      echo "NOT_SETTLED: active Leafi runs detected"
      unsettled=1
    fi
  fi

  # Check Pi-bolt tasks
  if command -v "$PI_CMD" >/dev/null 2>&1; then
    local pi_output
    pi_output=$("$PI_CMD" 2>/dev/null || echo "")
    if echo "$pi_output" | grep -qi '"status".*"running"\|"status".*"in_progress"'; then
      echo "NOT_SETTLED: active Pi-bolt tasks detected"
      unsettled=1
    fi
  fi

  if [ "$unsettled" -eq 0 ]; then
    echo "SETTLED"
    exit 0
  else
    exit 1
  fi
}

case "${1:-}" in
  check-phase)     cmd_check_phase ;;
  set-phase)       cmd_set_phase "${2:-}" ;;
  assert-phase)    cmd_assert_phase "${2:-}" ;;
  verify-settled)  cmd_verify_settled ;;
  *)
    echo "Usage: phase-guard.sh {check-phase|set-phase <A|B>|assert-phase <A|B>|verify-settled}"
    exit 1
    ;;
esac