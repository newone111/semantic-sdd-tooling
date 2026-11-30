#!/bin/bash
set -euo pipefail

BACKUP_FILE="${1:-}"
if [ -z "$BACKUP_FILE" ]; then
    echo "Usage: $0 <backup-file>"
    echo "Restore a bifrost config backup. File can be .db or .db.gz."
    exit 1
fi

CONTAINER="arish-bifrost"
TMP_FILE="/tmp/restore-config.db"

if [[ "$BACKUP_FILE" == *.gz ]]; then
    gunzip -c "$BACKUP_FILE" > "$TMP_FILE"
else
    cp "$BACKUP_FILE" "$TMP_FILE"
fi

docker cp "$TMP_FILE" "${CONTAINER}:/app/data/config.db"
rm "$TMP_FILE"

docker restart "$CONTAINER"

echo "Config restored from ${BACKUP_FILE}. ${CONTAINER} restarted."
