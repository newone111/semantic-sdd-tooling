#!/usr/bin/env bash
# SPEC: UCRA owns embedding-model capabilities and runtime configuration.
# No embedding model/dimension/context/batch may be configured via environment,
# compose, Dockerfile, CI or application defaults. Authority sources:
#   1. UCRA  -> model capabilities for the RUNNING process
#   2. persisted collection-generation manifests -> stored vector identity
#
# Exit 0 = PASS (no forbidden config). Exit 1 = FAIL.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT" || exit 2

# Forbidden identifiers anywhere in deploy/runtime configuration.
PATTERN='EMBED_MODEL_NAME|EMBED_MODEL_PATH|EMBED_MODEL_ID|EMBED_DIM|EMBED_CTX_SIZE|EMBED_BATCH'

# Deployment + configuration surfaces only. Docs/evidence may discuss them.
TARGETS=(
  ".env"
  ".env.example"
  "docker-compose.yml"
  "docker-compose.override.yml"
)

FAIL=0
report() { echo "❌ $1"; FAIL=1; }

echo "── 1. forbidden keys in compose/env files"
for f in "${TARGETS[@]}"; do
  [ -f "$f" ] || continue
  hits=$(grep -nE "^[[:space:]]*[-]?[[:space:]]*${PATTERN}=" "$f" 2>/dev/null || true)
  if [ -n "$hits" ]; then
    report "$f still configures embedding authority:"
    echo "$hits" | sed 's/^/     /'
  fi
done

echo "── 2. forbidden keys in Dockerfiles / CI"
while IFS= read -r f; do
  [ -z "$f" ] && continue
  hits=$(grep -nE "${PATTERN}" "$f" 2>/dev/null || true)
  if [ -n "$hits" ]; then
    report "$f configures embedding authority:"
    echo "$hits" | sed 's/^/     /'
  fi
done < <(find . -maxdepth 3 \( -name 'Dockerfile*' -o -path './.github/workflows/*' \) \
          -not -path './node_modules/*' -not -path './.git/*' 2>/dev/null)

echo "── 3. application defaults must not read these from environment"
while IFS= read -r f; do
  [ -z "$f" ] && continue
  hits=$(grep -nE "os\.(getenv|environ)[^)]*[\"'](${PATTERN})[\"']" "$f" 2>/dev/null || true)
  if [ -n "$hits" ]; then
    report "$f reads embedding authority from the environment:"
    echo "$hits" | sed 's/^/     /'
  fi
done < <(find memory-engine/app rag-service/app -name 'config.py' 2>/dev/null)

echo
if [ "$FAIL" -ne 0 ]; then
  echo "GATE FAILED: embedding authority is configured outside UCRA / collection generations."
  exit 1
fi
echo "GATE PASSED: no embedding authority in deployment or application defaults."
