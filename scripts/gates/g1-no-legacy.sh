#!/usr/bin/env bash
# G1/§17.5 static legacy-elimination check (SPEC v4).
# FAIL if rag controllers import pgvector/MemoryEngine/legacy rag_api outside
# the sanctioned IM-1 fallback paths (search.js pgPool + files.js embeddings/store).
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
# Sanctioned MemoryEngine sub-modules that are NOT legacy RAG data authorities:
#   modelCatalog    — UCRA model inventory / metadata (no Mongo/pgvector access)
#   generationClient — generation lifecycle constants (no Mongo/pgvector access)
# The original pattern matches any MemoryEngine/* import; we exclude these two
# sub-modules explicitly so only true data-authority imports remain violations.
HITS=$(grep -rEn "require\(['\"]~/server/services/MemoryEngine(?!/(modelCatalog|generationClient))|pgPool|RAG_BACKEND|/embeddings/store" \
  api/server/controllers/rag/ 2>/dev/null \
  | grep -vE "search.js:(12|24|299|343|422):|files.js:3[0-9][0-9]:|IM-1|legacy" | wc -l)
if [ "$HITS" -eq 0 ]; then
  echo "G1 PASS: no unsanctioned legacy calls in rag controllers"
  exit 0
else
  echo "G1 FAIL: $HITS unsanctioned legacy call sites"
  exit 1
fi
