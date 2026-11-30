#!/usr/bin/env bash
# Atomic admission gate — semantic-sdd-v3 adapter (T5, F46).
# PROFILE_A serialization: exclusive flock-held admission across ALL dispatch
# paths (D1–D7). Check (phase + quiescence) and act (write active execution
# record) happen inside one critical section — no check-then-act race.
#
# Usage:
#   admission-gate.sh admit  --phase <A|B> --approval-digest <sha256> --task <id> --run-id <id>
#   admission-gate.sh release --task <id> --run-id <id>
#   admission-gate.sh status
#
# State: $SEMANTIC_SDD_STATE_DIR (default /tmp/semantic-sdd)
#   admission.lock     — flock target
#   phase.state        — current phase (A|B)
#   active.execution   — JSON record of the single admitted execution

set -euo pipefail

STATE_DIR="${SEMANTIC_SDD_STATE_DIR:-/tmp/semantic-sdd}"
LOCK="$STATE_DIR/admission.lock"
PHASE_FILE="$STATE_DIR/phase.state"
ACTIVE_FILE="$STATE_DIR/active.execution"
mkdir -p "$STATE_DIR"
touch "$LOCK" "$PHASE_FILE"

die() { echo "$1" >&2; exit 1; }

write_active() {
  # atomic tempfile+rename under lock
  local tmp="$ACTIVE_FILE.tmp.$$"
  printf '%s\n' "$1" > "$tmp"
  mv "$tmp" "$ACTIVE_FILE"
}

cmd_admit() {
  local phase="" approval="" task="" runid=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --phase) phase="$2"; shift 2 ;;
      --approval-digest) approval="$2"; shift 2 ;;
      --task) task="$2"; shift 2 ;;
      --run-id) runid="$2"; shift 2 ;;
      *) die "UNKNOWN_ARG: $1" ;;
    esac
  done
  [ -n "$phase" ] && [ -n "$approval" ] && [ -n "$task" ] && [ -n "$runid" ] \
    || die "MISSING_REQUIRED: --phase --approval-digest --task --run-id"
  [ "$phase" = "A" ] || [ "$phase" = "B" ] || die "PHASE_VIOLATION: phase must be A or B"
  echo "$approval" | grep -qE '^[0-9a-f]{64}$' || die "BLOCKED_AUTHORITY: approval digest must be 64 hex"

  # Atomic critical section: non-blocking exclusive flock.
  exec 9>"$LOCK"
  if ! flock -n 9; then
    die "BLOCKED_SERIALIZE_LOCK_HELD: another dispatcher holds admission.lock"
  fi

  # Quiescence: no active execution record may exist (PROFILE_A single slot).
  if [ -s "$ACTIVE_FILE" ]; then
    die "NOT_SETTLED: active execution exists: $(cat "$ACTIVE_FILE")"
  fi

  # Phase validation under the same lock.
  local cur
  cur=$(cat "$PHASE_FILE" 2>/dev/null || echo "")
  if [ -n "$cur" ] && [ "$cur" != "$phase" ]; then
    die "PHASE_VIOLATION: expected=$cur requested=$phase"
  fi

  # Approval digest binding (current approved SPEC digest).
  local digest_file="$STATE_DIR/approved-spec.digest"
  if [ -f "$digest_file" ]; then
    local required
    required=$(cat "$digest_file")
    [ "$approval" = "$required" ] || die "BLOCKED_AUTHORITY: digest mismatch presented=$approval required=$required"
  fi

  # Atomic write of the active execution record, still under lock.
  write_active "{\"runId\":\"$runid\",\"taskId\":\"$task\",\"phase\":\"$phase\",\"pid\":$$,\"approvalDigest\":\"$approval\",\"admittedAt\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}"
  echo "$phase" > "$PHASE_FILE"
  echo "ADMITTED: $ACTIVE_FILE"
  # lock released on exec/exit via fd 9
}

cmd_release() {
  local task="" runid=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --task) task="$2"; shift 2 ;;
      --run-id) runid="$2"; shift 2 ;;
      *) die "UNKNOWN_ARG: $1" ;;
    esac
  done
  [ -n "$task" ] && [ -n "$runid" ] || die "MISSING_REQUIRED: --task --run-id"
  exec 9>"$LOCK"
  flock 9
  if [ -s "$ACTIVE_FILE" ]; then
    grep -q "\"taskId\":\"$task\"" "$ACTIVE_FILE" && grep -q "\"runId\":\"$runid\"" "$ACTIVE_FILE" \
      || die "RELEASE_SCOPE_MISMATCH: active record does not match --task/--run-id"
    rm -f "$ACTIVE_FILE"
    echo "RELEASED: $task/$runid"
  else
    echo "RELEASED: no active record"
  fi
}

cmd_status() {
  echo "phase: $(cat "$PHASE_FILE" 2>/dev/null || echo unset)"
  if [ -s "$ACTIVE_FILE" ]; then
    echo "active: $(cat "$ACTIVE_FILE")"
  else
    echo "active: none (settled)"
  fi
}

case "${1:-}" in
  admit) shift; cmd_admit "$@" ;;
  release) shift; cmd_release "$@" ;;
  status) cmd_status ;;
  *) echo "Usage: admission-gate.sh {admit|release|status} [options]" >&2; exit 1 ;;
esac
