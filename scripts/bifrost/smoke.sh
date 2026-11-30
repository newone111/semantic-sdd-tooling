#!/bin/bash
# Smoke test all 4 virtual keys against each provider.
# Usage: BIFROST_VK_LIBRECHAT=... bash scripts/bifrost/smoke.sh
set -e

BIFROST_URL="${BIFROST_URL:-http://bifrost:8080}"

declare -A CASES
CASES["vk-librechat"]="groq/llama-3.1-8b-instant"
CASES["vk-formfilling"]="groq/llama-3.1-8b-instant"
CASES["vk-bomboq-vlm"]="openrouter/anthropic/claude-3.5-sonnet"
CASES["vk-ragapi"]="openrouter/meta-llama/llama-3-8b-instruct"

for vk_name in vk-librechat vk-formfilling vk-bomboq-vlm vk-ragapi; do
  env_var="BIFROST_VK_${vk_name#vk-}"
  env_var=$(echo "$env_var" | tr 'a-z' 'A-Z' | tr '-' '_')
  vk="${!env_var}"
  if [ -z "$vk" ]; then
    echo "SKIP $vk_name: $env_var not set"
    continue
  fi
  model="${CASES[$vk_name]}"
  echo "--- $vk_name ($model) ---"
  resp=$(curl -sS -m 15 -X POST "$BIFROST_URL/v1/chat/completions" \
    -H "Content-Type: application/json" \
    -H "Authorization: Bearer $vk" \
    -d "{\"model\":\"$model\",\"messages\":[{\"role\":\"user\",\"content\":\"say hi in 3 words\"}],\"max_tokens\":15}" 2>&1)
  if echo "$resp" | python3 -c "import sys,json; d=json.load(sys.stdin); sys.exit(0 if d.get('choices') else 1)" 2>/dev/null; then
    content=$(echo "$resp" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('choices',[{}])[0].get('message',{}).get('content','?')[:60])")
    echo "  OK: $content"
  else
    err=$(echo "$resp" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('error',{}).get('message','?'))" 2>/dev/null || echo "$resp" | head -c 100)
    echo "  FAIL: $err"
  fi
done
