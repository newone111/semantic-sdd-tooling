#!/bin/bash
set -euo pipefail

BACKUP_DIR="./backups/bifrost"
TIMESTAMP=$(date +%F)
BACKUP_FILE="bifrost-config-${TIMESTAMP}.db"
COMPRESSED_FILE="${BACKUP_FILE}.gz"
RETENTION_DAYS=14
CONTAINER="arish-bifrost"

mkdir -p "$BACKUP_DIR"

docker cp "${CONTAINER}:/app/data/config.db" "$BACKUP_DIR/$BACKUP_FILE"
gzip -f "$BACKUP_DIR/$BACKUP_FILE"

find "$BACKUP_DIR" -name "*.gz" -mtime +$RETENTION_DAYS -delete

echo "bifrost-config backup: ${COMPRESSED_FILE} ($(ls -lh "$BACKUP_DIR/$COMPRESSED_FILE" | awk '{print $5}'))"
