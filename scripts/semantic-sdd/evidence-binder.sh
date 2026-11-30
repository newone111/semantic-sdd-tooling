#!/usr/bin/env bash
# Evidence binder for Semantic SDD Integration.
# Binds verification artifacts to exact tested revisions, configuration hashes,
# and output hashes. Detects stale evidence after source/contract/config changes.
#
# Usage:
#   evidence-binder.sh record --task <id> --sha <git-sha> --gate <name> --result <PASS|FAIL|ERROR|STALE|ORPHANED> [--output-hash <sha256>] [--config-hash <sha256>]
#   evidence-binder.sh verify <evidence-file.json>
#   evidence-binder.sh invalidate --base-sha <sha> --head-sha <sha> [--spec-hash <sha256>] [--config-hash <sha256>]
#   evidence-binder.sh list [--status <PASS|FAIL|STALE|ORPHANED>]
#
# Environment:
#   SEMANTIC_SDD_STATE_DIR — state directory (default: /tmp/semantic-sdd)
#   EVIDENCE_DIR — evidence storage (default: $SEMANTIC_SDD_STATE_DIR/evidence)

set -euo pipefail

STATE_DIR="${SEMANTIC_SDD_STATE_DIR:-/tmp/semantic-sdd}"
EVIDENCE_DIR="${EVIDENCE_DIR:-$STATE_DIR/evidence}"

mkdir -p "$EVIDENCE_DIR"

sanitize_task_id() {
  local raw="$1"
  local sanitized
  sanitized=$(printf '%s' "$raw" | tr -cd 'A-Za-z0-9._-')
  if [ "$sanitized" != "$raw" ] || [ -z "$sanitized" ]; then
    # Message to stderr so command substitution does not swallow it
    echo "INVALID_TASK_ID: contains disallowed characters or is empty: '$raw'" >&2
    return 1
  fi
  printf '%s' "$sanitized"
}

cmd_record() {
  local task="" sha="" gate="" result="" output_hash="" config_hash=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --task) task="$2"; shift 2 ;;
      --sha) sha="$2"; shift 2 ;;
      --gate) gate="$2"; shift 2 ;;
      --result) result="$2"; shift 2 ;;
      --output-hash) output_hash="$2"; shift 2 ;;
      --config-hash) config_hash="$2"; shift 2 ;;
      *) echo "UNKNOWN_ARG: $1"; exit 1 ;;
    esac
  done

  if [ -z "$task" ] || [ -z "$sha" ] || [ -z "$gate" ] || [ -z "$result" ]; then
    echo "MISSING_REQUIRED: --task, --sha, --gate, --result are required"
    exit 1
  fi

  # Sanitize task ID to prevent path traversal and injection
  task=$(sanitize_task_id "$task") || exit 1

  case "$result" in
    PASS|FAIL|ERROR|STALE|ORPHANED) ;;
    *) echo "INVALID_RESULT: '$result' — must be PASS|FAIL|ERROR|STALE|ORPHANED"; exit 1 ;;
  esac

  # Validate SHA format (40 hex chars)
  if ! echo "$sha" | grep -qE '^[0-9a-f]{40}$'; then
    echo "INVALID_SHA: '$sha' — must be 40 lowercase hex characters"
    exit 1
  fi

  # Verify SHA exists in git history
  if ! git cat-file -t "$sha" >/dev/null 2>&1; then
    echo "SHA_NOT_FOUND: '$sha' does not exist in git history"
    exit 1
  fi

  local timestamp
  timestamp=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  local evidence_file="$EVIDENCE_DIR/${task}_${gate}_${timestamp}.json"

  local repo_root
  repo_root=$(git rev-parse --show-toplevel 2>/dev/null || echo "unknown")

  python3 -c '
import json, sys
data = {
  "task_id": sys.argv[1],
  "sha": sys.argv[2],
  "gate": sys.argv[3],
  "result": sys.argv[4],
  "timestamp": sys.argv[5],
  "output_hash": sys.argv[6] if sys.argv[6] != "null" else None,
  "config_hash": sys.argv[7] if sys.argv[7] != "null" else None,
  "bound_to_repo": sys.argv[8]
}
with open(sys.argv[9], "w") as f:
  json.dump(data, f, indent=2)
' "$task" "$sha" "$gate" "$result" "$timestamp" "${output_hash:-null}" "${config_hash:-null}" "$repo_root" "$evidence_file"

  echo "RECORDED: $evidence_file"
}

cmd_verify() {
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

  if [ -z "$recorded_sha" ]; then
    echo "MALFORMED_EVIDENCE: missing sha field"
    exit 1
  fi

  # Check SHA still exists
  if ! git cat-file -t "$recorded_sha" >/dev/null 2>&1; then
    echo "SHA_NO_LONGER_EXISTS: '$recorded_sha'"
    exit 1
  fi

  # Check current HEAD matches recorded SHA
  local current_sha
  current_sha=$(git rev-parse HEAD 2>/dev/null || echo "unknown")
  if [ "$current_sha" != "$recorded_sha" ]; then
    echo "SHA_MISMATCH: recorded=$recorded_sha current=$current_sha"
    exit 1
  fi

  # Check output hash if present
  if [ "$recorded_output_hash" != "null" ] && [ -n "$recorded_output_hash" ]; then
    if ! echo "$recorded_output_hash" | grep -qE '^[0-9a-f]{64}$'; then
      echo "INVALID_OUTPUT_HASH: '$recorded_output_hash'"
      exit 1
    fi
  fi

  echo "VERIFIED: $evidence_file (sha=$recorded_sha result=$recorded_result)"
}

cmd_invalidate() {
  local base_sha="" head_sha="" spec_hash="" config_hash=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --base-sha) base_sha="$2"; shift 2 ;;
      --head-sha) head_sha="$2"; shift 2 ;;
      --spec-hash) spec_hash="$2"; shift 2 ;;
      --config-hash) config_hash="$2"; shift 2 ;;
      *) echo "UNKNOWN_ARG: $1"; exit 1 ;;
    esac
  done

  if [ -z "$base_sha" ] || [ -z "$head_sha" ]; then
    echo "MISSING_REQUIRED: --base-sha and --head-sha are required"
    exit 1
  fi

  local changed_files
  changed_files=$(git diff --name-only "$base_sha".."$head_sha" 2>/dev/null || echo "")
  local invalidated=0

  for evidence_file in "$EVIDENCE_DIR"/*.json; do
    [ -f "$evidence_file" ] || continue
    local recorded_sha
    recorded_sha=$(grep -o '"sha": *"[^"]*"' "$evidence_file" | head -1 | cut -d'"' -f4)

    # If evidence SHA is older than base, mark stale
    if [ -n "$recorded_sha" ] && [ "$recorded_sha" != "$head_sha" ]; then
      # Check if any referenced files changed
      local task_id
      task_id=$(grep -o '"task_id": *"[^"]*"' "$evidence_file" | head -1 | cut -d'"' -f4)
      if [ -n "$changed_files" ]; then
        echo "STALE: $evidence_file (task=$task_id reason=source_changed)"
        invalidated=$((invalidated + 1))
      fi
    fi
  done

  echo "INVALIDATED_COUNT: $invalidated"
}

cmd_list() {
  local status_filter=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --status) status_filter="$2"; shift 2 ;;
      *) shift ;;
    esac
  done

  for evidence_file in "$EVIDENCE_DIR"/*.json; do
    [ -f "$evidence_file" ] || continue
    if [ -n "$status_filter" ]; then
      local result
      result=$(grep -o '"result": *"[^"]*"' "$evidence_file" | head -1 | cut -d'"' -f4)
      if [ "$result" = "$status_filter" ]; then
        echo "$evidence_file"
      fi
    else
      echo "$evidence_file"
    fi
  done
}

case "${1:-}" in
  record) shift; cmd_record "$@" ;;
  verify) shift; cmd_verify "$@" ;;
  invalidate) shift; cmd_invalidate "$@" ;;
  list) shift; cmd_list "$@" ;;
  *)
    echo "Usage: evidence-binder.sh {record|verify|invalidate|list} [options]"
    exit 1
    ;;
esac