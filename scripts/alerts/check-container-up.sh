#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

for SERVICE in arish-bifrost arish-llmguard; do
    STATUS=$(docker ps --filter "name=${SERVICE}" --format "{{.Status}}" 2>/dev/null || true)
    if ! echo "$STATUS" | grep -q "^Up"; then
        "$SCRIPT_DIR/dispatcher.sh" critical "Container Down: ${SERVICE}" \
            "${SERVICE} is not running. Status: ${STATUS:-not found}"
    fi
done
