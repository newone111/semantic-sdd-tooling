#!/bin/bash
set -euo pipefail

BACKUP_DIR="./backups/llmguard"
TIMESTAMP=$(date +%F)
BACKUP_FILE="${TIMESTAMP}.jsonl"
RETENTION_DAYS=90
CONTAINER="arish-llmguard"

mkdir -p "$BACKUP_DIR"

docker logs "$CONTAINER" --since "24h" 2>&1 | grep -E "INPUT|OUTPUT|BLOCKED|VIOLATION" > "$BACKUP_DIR/$BACKUP_FILE"

find "$BACKUP_DIR" -name "*.jsonl" -mtime +$RETENTION_DAYS -delete

echo "llmguard audit: ${BACKUP_FILE} ($(wc -l < "$BACKUP_DIR/$BACKUP_FILE") entries)"
