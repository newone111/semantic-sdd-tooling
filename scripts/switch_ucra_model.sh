#!/usr/bin/env bash
# Switch the UCRA embedding model at RUNTIME via UCRA's own API.
#
# UCRA is the sole authority for embedding-model capabilities. This script
# therefore never edits docker-compose.yml, .env or any deployment file: doing
# so would reintroduce environment-based embedding authority, which is
# forbidden (see docs/planning/ucra-embedding-authority/ and
# scripts/gates/g-embedding-config-authority.sh).
#
# The active model, its dimension, context size, batch size and task policy are
# all reported by UCRA itself (/v1/models, /v1/models/<id>/config) and recorded
# per collection in the persisted embedding-generation manifest.
#
# Usage: ./scripts/switch_ucra_model.sh <model-id-or-path> [production]
#   e5_base_q8 | eg2_q8 | eg2_q4 | qw3_06b_q8 | bge_m3_q8   (model aliases)
#
# Scope defaults to "benchmark" (cannot affect the production active model).
# Pass "production" to hot-switch the served model; requires operator role.

set -euo pipefail

UCRA_URL="${UCRA_URL:-http://localhost:8000}"
OPERATOR_ROLE="${OPERATOR_ROLE:-admin}"

KEY="${1:-}"
SCOPE="${2:-benchmark}"

if [[ -z "$KEY" ]]; then
  echo "Usage: $0 <model-alias-or-path> [benchmark|production]"
  echo "Aliases: e5_base_q8, eg2_q8, eg2_q4, qw3_06b_q8, bge_m3_q8"
  exit 1
fi

resolve_alias() {
  case "$1" in
    e5_base_q8)
      MODEL_NAME="dinab/multilingual-e5-base-Q8_0-GGUF"
      MODEL_PATH="/app/model_cache/multilingual-e5-base-q8_0.gguf" ;;
    eg2_q8)
      MODEL_NAME="google/embeddinggemma-2-Q8_0-GGUF"
      MODEL_PATH="/app/model_cache/embeddinggemma-2-Q8_0.gguf" ;;
    eg2_q4)
      MODEL_NAME="google/embeddinggemma-2-UD-Q4_K_XL-GGUF"
      MODEL_PATH="/app/model_cache/embeddinggemma-2-UD-Q4_K_XL.gguf" ;;
    qw3_06b_q8)
      MODEL_NAME="Qwen/Qwen3-Embedding-0.6B-GGUF"
      MODEL_PATH="/app/model_cache/Qwen3-Embedding-0.6B-Q8_0.gguf" ;;
    bge_m3_q8)
      MODEL_NAME="BAAI/bge-m3"
      MODEL_PATH="/app/model_cache/bge-m3-Q8_0.gguf" ;;
    /*)
      # A direct container-side path: let UCRA report the model identity.
      MODEL_NAME=""
      MODEL_PATH="$1" ;;
    *)
      echo "Unknown model alias: $1" >&2
      exit 1 ;;
  esac
}

resolve_alias "$KEY"

echo "Requesting UCRA hot-switch (scope=$SCOPE)"
echo "  model_path=$MODEL_PATH"
[ -n "${MODEL_NAME:-}" ] && echo "  model_name=$MODEL_NAME"

BODY=$(python3 - "$MODEL_PATH" "${MODEL_NAME:-}" "$SCOPE" <<'PY'
import json, sys
path, name, scope = sys.argv[1], sys.argv[2], sys.argv[3]
payload = {"model_path": path, "scope": scope}
if name:
    payload["model_name"] = name
print(json.dumps(payload))
PY
)

RESP=$(curl -sS -m 120 -X POST "$UCRA_URL/v1/models/switch" \
  -H 'Content-Type: application/json' \
  -H "X-Operator-Role: $OPERATOR_ROLE" \
  -d "$BODY")

echo "$RESP" | python3 -c '
import json, sys
d = json.load(sys.stdin)
if d.get("status") != "ok":
    print("SWITCH FAILED:", d.get("error", d), file=sys.stderr)
    sys.exit(1)
eff = d.get("effective", {})
print("  status          :", d.get("status"))
print("  model           :", d.get("model_name"))
print("  generation_id   :", d.get("previous_generation_id"), "->", d.get("generation_id"))
print("  native_dimension:", eff.get("native_dimension"))
print("  context_size    :", eff.get("context_size"))
print("  batch_size      :", eff.get("batch_size"))
'

echo
echo "No deployment file was modified. UCRA is the authority for these values;"
echo "per-collection dimensions are recorded in the embedding-generation manifest."
