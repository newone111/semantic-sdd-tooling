#!/usr/bin/env bash
# Gate executor for Semantic SDD Integration.
# Wraps gate commands with SHA capture, output hashing, tree-integrity checks,
# and typed result binding. Executes acceptance gates OUTSIDE the LLM decision path.
# No agent can override FAIL, BLOCKED, missing evidence or invalid evidence.
#
# Usage:
# gate-executor.sh run "<command>" --task <id> --sha <git-sha> [--write-scope <path>]
# gate-executor.sh verify-evidence <evidence-file.json>
# gate-executor.sh check-write-scope <command> --write-scope <allowed-path>
#
# Environment:
# SEMANTIC_SDD_STATE_DIR — state directory (default: /tmp/semantic-sdd)
# EVIDENCE_DIR — evidence storage (default: $SEMANTIC_SDD_STATE_DIR/evidence)

set -euo pipefail

STATE_DIR="${SEMANTIC_SDD_STATE_DIR:-/tmp/semantic-sdd}"
EVIDENCE_DIR="${EVIDENCE_DIR:-$STATE_DIR/evidence}"

mkdir -p "$EVIDENCE_DIR"

sanitize_task_id() {
  local raw="$1"
  # Allow only alphanumeric, hyphens, underscores, dots
  local sanitized
  sanitized=$(printf '%s' "$raw" | tr -cd 'A-Za-z0-9._-')
  if [ "$sanitized" != "$raw" ] || [ -z "$sanitized" ]; then
    # Message to stderr so command substitution does not swallow it
    echo "INVALID_TASK_ID: contains disallowed characters or is empty: '$raw'" >&2
    return 1
  fi
  printf '%s' "$sanitized"
}

cmd_run() {
 local command="" task="" sha="" write_scope=""
 # First positional arg is the command
 command="${1:-}"; shift || true
 while [ $# -gt 0 ]; do
 case "$1" in
 --task) task="$2"; shift 2 ;;
 --sha) sha="$2"; shift 2 ;;
 --write-scope) write_scope="$2"; shift 2 ;;
 *) echo "UNKNOWN_ARG: $1"; exit 1 ;;
 esac
 done

 if [ -z "$command" ] || [ -z "$task" ] || [ -z "$sha" ]; then
 echo "MISSING_REQUIRED: command, --task, --sha are required"
 exit 1
 fi

 # Sanitize task ID to prevent path traversal and injection
 task=$(sanitize_task_id "$task") || exit 1

 # Validate SHA format
 if ! echo "$sha" | grep -qE '^[0-9a-f]{40}$'; then
 echo "INVALID_SHA: '$sha'"
 exit 1
 fi

 # Pre-execution SHA capture
 local pre_sha
 pre_sha=$(git rev-parse HEAD 2>/dev/null || echo "unknown")
 if [ "$pre_sha" != "$sha" ]; then
 echo "SHA_MISMATCH: expected=$sha actual=$pre_sha"
 exit 1
 fi

 # Write-scope check (preventive authorization)
 if [ -n "$write_scope" ]; then
 if ! cmd_check_write_scope "$command" "$write_scope"; then
 echo "WRITE_SCOPE_VIOLATION: command attempts to modify files outside '$write_scope'"
 exit 1
 fi
 fi

 # Execute gate command directly (no eval — prevents injection)
 local exit_code=0
 local output
 output=$(bash -c "$command" 2>&1) || exit_code=$?

 # Post-execution SHA comparison (reject if tree changed mid-gate)
 local post_sha
 post_sha=$(git rev-parse HEAD 2>/dev/null || echo "unknown")
 if [ "$post_sha" != "$pre_sha" ]; then
 echo "TREE_MODIFIED_DURING_GATE: pre=$pre_sha post=$post_sha"
 exit 1
 fi

 # Compute output hash
 local output_hash
 output_hash=$(printf '%s' "$output" | sha256sum | cut -d' ' -f1)

 # Determine typed result
 local result
 if [ "$exit_code" -eq 0 ]; then
 result="PASS"
 else
 result="FAIL"
 fi

 # Record evidence using python3 for safe JSON construction
 local timestamp
 timestamp=$(date -u +%Y-%m-%dT%H:%M:%SZ)
 local evidence_file="$EVIDENCE_DIR/${task}_gate_${timestamp}.json"
 local repo_root
 repo_root=$(git rev-parse --show-toplevel 2>/dev/null || echo "unknown")

 python3 -c '
import json, sys
data = {
    "task_id": sys.argv[1],
    "sha": sys.argv[2],
    "gate_command": sys.argv[3],
    "result": sys.argv[4],
    "exit_code": int(sys.argv[5]),
    "output_hash": sys.argv[6],
    "timestamp": sys.argv[7],
    "write_scope": sys.argv[8] if sys.argv[8] != "null" else None,
    "bound_to_repo": sys.argv[9]
}
with open(sys.argv[10], "w") as f:
    json.dump(data, f, indent=2)
' "$task" "$sha" "$command" "$result" "$exit_code" "$output_hash" "$timestamp" "${write_scope:-null}" "$repo_root" "$evidence_file"

 # Save raw output for later hash recomputation at verify time
 printf '%s' "$output" > "${evidence_file%.json}.out"

 echo "GATE_RESULT: $result"
 echo "EVIDENCE: $evidence_file"
 echo "OUTPUT_HASH: $output_hash"

 # Print command output for transparency
 echo "--- OUTPUT ---"
 echo "$output"
 echo "--- END OUTPUT ---"

 return "$exit_code"
}

cmd_verify_evidence() {
 local evidence_file="${1:-}"
 if [ -z "$evidence_file" ] || [ ! -f "$evidence_file" ]; then
 echo "MISSING_EVIDENCE_FILE: '$evidence_file'"
 exit 1
 fi

 # Safe JSON field extraction using python3
 local recorded_sha recorded_result recorded_output_hash
 read -r recorded_sha recorded_result recorded_output_hash < <(
   python3 -c '
import json, sys
try:
    with open(sys.argv[1]) as f:
        d = json.load(f)
    print(d.get("sha",""), d.get("result",""), d.get("output_hash","") or "")
except Exception as e:
    print("ERROR", "ERROR", str(e), file=sys.stderr)
    sys.exit(1)
' "$evidence_file"
 ) || { echo "MALFORMED_EVIDENCE_JSON: failed to parse '$evidence_file'"; exit 1; }

 # Check SHA exists
 if ! git cat-file -t "$recorded_sha" >/dev/null 2>&1; then
 echo "SHA_NOT_FOUND: '$recorded_sha'"
 exit 1
 fi

 # Check current HEAD matches
 local current_sha
 current_sha=$(git rev-parse HEAD 2>/dev/null || echo "unknown")
 if [ "$current_sha" != "$recorded_sha" ]; then
 echo "STALE_EVIDENCE: recorded_sha=$recorded_sha current_sha=$current_sha"
 exit 1
 fi

 # Verify output hash format and recompute against bound output content
 if [ -n "$recorded_output_hash" ] && [ "$recorded_output_hash" != "null" ]; then
 if ! echo "$recorded_output_hash" | grep -qE '^[0-9a-f]{64}$'; then
 echo "FABRICATED_EVIDENCE: invalid output hash format '$recorded_output_hash'"
 exit 1
 fi
 fi

 # Recompute output hash from bound output file if it exists (anti-fabrication)
 local output_file="${evidence_file%.json}.out"
 if [ -n "$recorded_output_hash" ] && [ "$recorded_output_hash" != "null" ]; then
 if [ -f "$output_file" ]; then
 local recomputed
 recomputed=$(printf '%s' "$(cat "$output_file")" | sha256sum | cut -d' ' -f1)
 if [ "$recomputed" != "$recorded_output_hash" ]; then
 echo "FABRICATED_EVIDENCE: recomputed=$recomputed recorded=$recorded_output_hash"
 exit 1
 fi
 else
 echo "FABRICATED_EVIDENCE: bound output file missing: '$output_file'"
 exit 1
 fi
 fi

 echo "VERIFIED: sha=$recorded_sha result=$recorded_result output_hash=$recorded_output_hash"
}

cmd_check_write_scope() {
 local command="$1"
 local allowed_scope="$2"

 # Extract file paths from common write commands
 # This is a preventive check — it catches obvious violations before execution
 local write_targets
 write_targets=$(echo "$command" | grep -oE '(>>|>|tee|mv|cp|rm|chmod|chown)\s+[^ ;|&]+' | sed 's/^[^ ]* *//' || true)

 if [ -z "$write_targets" ]; then
 return 0 # No obvious write targets detected
 fi

 for target in $write_targets; do
 # Normalize path
 local normalized
 normalized=$(realpath -m "$target" 2>/dev/null || echo "$target")
 local scope_normalized
 scope_normalized=$(realpath -m "$allowed_scope" 2>/dev/null || echo "$allowed_scope")

 # Check if target is within allowed scope
 case "$normalized" in
 "$scope_normalized"*|"$(pwd)/$scope_normalized"*)
 continue ;; # Within scope
 *)
 # Also check relative paths
 case "$target" in
 "$allowed_scope"*|./"$allowed_scope"*)
 continue ;; # Within scope (relative)
 *)
 return 1 # Outside scope
 ;;
 esac
 ;;
 esac
 done

 return 0
}

case "${1:-}" in
 run) shift; cmd_run "$@" ;;
 verify-evidence) shift; cmd_verify_evidence "$@" ;;
 check-write-scope) shift; cmd_check_write_scope "$@" ;;
 *)
 echo "Usage: gate-executor.sh {run|verify-evidence|check-write-scope} [options]"
 exit 1
 ;;
esac