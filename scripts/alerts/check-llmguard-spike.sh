#!/bin/bash
set -euo pipefail

THRESHOLD="${LLMGUARD_VIOLATION_THRESHOLD:-10}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CONTAINER="arish-llmguard"

COUNT=$(docker logs "$CONTAINER" --since 1m 2>&1 | grep -cE "INPUT|OUTPUT|BLOCKED|VIOLATION" || true)

if [ "$COUNT" -gt "$THRESHOLD" ]; then
    "$SCRIPT_DIR/dispatcher.sh" warning "LLMGuard Violation Spike" \
        "${COUNT} violations/minute exceeds threshold of ${THRESHOLD}"
fi
