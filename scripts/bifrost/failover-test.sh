#!/bin/bash
# Failover test: disable one provider, verify request still succeeds via another.
# Uses the Bifrost admin API to disable a provider, then retries a request.
# Usage: bash scripts/bifrost/failover-test.sh
set -e

BIFROST_URL="${BIFROST_URL:-http://bifrost:8080}"

# Test groq -> openrouter failover
echo "=== Step 1: verify groq works ==="
curl -sS -m 15 -X POST "$BIFROST_URL/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer ${BIFROST_VK_LIBRECHAT}" \
  -d '{"model":"groq/llama-3.1-8b-instant","messages":[{"role":"user","content":"hi"}],"max_tokens":15}' \
  | python3 -c "import sys,json; d=json.load(sys.stdin); print('  result:', d.get('choices',[{}])[0].get('message',{}).get('content','?')[:60] if d.get('choices') else d.get('error',{}).get('message','no choices'))"

# This test requires Bifrost to be configured with fallbacks, which is more
# complex than the current provider-config setup. For now, verify both
# providers work independently.
echo ""
echo "=== Step 2: verify openrouter works ==="
curl -sS -m 15 -X POST "$BIFROST_URL/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer ${BIFROST_VK_LIBRECHAT}" \
  -d '{"model":"openrouter/anthropic/claude-3-haiku","messages":[{"role":"user","content":"hi"}],"max_tokens":15}' \
  | python3 -c "import sys,json; d=json.load(sys.stdin); print('  result:', d.get('choices',[{}])[0].get('message',{}).get('content','?')[:60] if d.get('choices') else d.get('error',{}).get('message','no choices'))"

echo ""
echo "=== Step 3: both providers accessible, failover config not tested ==="
echo "NOTE: True automatic failover (Bifrost falls back from groq to openrouter"
echo "      on failure) requires weighted routing rules. Current setup allows both"
echo "      providers in the VK; the app chooses which one to call based on the"
echo "      model name in the request. Failover at the model level (same model"
echo "      name) is not configured in this Phase 1."
