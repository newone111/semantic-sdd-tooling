#!/usr/bin/env bash
# scripts/backup/volume-export.sh
#
# Export all arish-v4_* named Docker volumes to tar archives in
# backups/volumes/<volname>.tgz. Runs on the SOURCE host.
#
# Usage:
#   bash scripts/backup/volume-export.sh
#
# Outputs:
#   backups/volumes/arish-v4_<vol>.tgz   (one per volume)
#   backups/volumes/export-manifest.txt  (list + sizes for verification)
#
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT_DIR="$REPO_ROOT/backups/volumes"
MANIFEST="$OUT_DIR/export-manifest.txt"
WORK_IMAGE="alpine:3.20"

cd "$REPO_ROOT"
mkdir -p "$OUT_DIR"
rm -f "$MANIFEST"

echo "[volume-export] output dir: $OUT_DIR"
echo "[volume-export] ensuring work image exists..."
docker pull "$WORK_IMAGE" >/dev/null

# Resolve the named volume list either from a pre-captured snapshot
# (created in §2.1.3 of the runbook) or by querying Docker live.
SNAPSHOT_LIST="$REPO_ROOT/backups/migration-snapshot/named-volumes.txt"
if [ -f "$SNAPSHOT_LIST" ]; then
  VOLUMES=$(grep -c '^arish-v4_' "$SNAPSHOT_LIST" >/dev/null && grep '^arish-v4_' "$SNAPSHOT_LIST" || true)
fi
if [ -z "${VOLUMES:-}" ]; then
  DEFAULT_TARGET="$(pwd)"
  # Read directly from docker so user can run this script standalone
  VOLUMES="$(docker volume ls --filter name=arish-v4_ --format '{{.Name}}' || true)"
fi

if [ -z "$VOLUMES" ]; then
  echo "[volume-export] FATAL: no arish-v4_* volumes found on this host."
  echo "                 Run from the source host after docker compose up."
  exit 2
fi

# Truncate manifest header
{
  echo "# volume-export manifest"
  echo "# host: $(hostname)"
  echo "# date: $(date -Iseconds)"
  echo "# source repo: $REPO_ROOT"
  echo "# format: volume<TAB>tarball_path<TAB>bytes<TAB>file_count"
} > "$MANIFEST"

TOTAL_BYTES=0
COUNT=0

while IFS= read -r VOL; do
  [ -z "$VOL" ] && continue
  OUT="$OUT_DIR/$VOL.tgz"
  echo "------------------------------------------"
  echo "[volume-export] exporting: $VOL"

  # Sanity-check volume exists
  if ! docker volume inspect "$VOL" >/dev/null 2>&1; then
    echo "[volume-export]   SKIP: volume $VOL not found"
    continue
  fi

  # Probe size before tarring (cheap, no extraction needed on restore)
  SIZE_BYTES="$(docker run --rm -v "$VOL":/__src alpine:3.20 \
    sh -c 'du -sb /__src 2>/dev/null | cut -f1' || echo 0)"

  # Tar the volume content into the host output path. We mount the volume
  # read-only into a throwaway container and stream the tarball out via
  # stdout into gzip on the host. This avoids needing a writable /backup
  # mount inside the container.
  echo "[volume-export]   size on-disk: $SIZE_BYTES bytes"
  docker run --rm -v "$VOL":/__src:ro \
    "$WORK_IMAGE" tar -C /__src -cf - . \
    | gzip -9 > "$OUT"

  OUT_BYTES=$(stat -c %s "$OUT")
  FILES=$(docker run --rm -v "$VOL":/__src:ro \
    "$WORK_IMAGE" sh -c 'find /__src -type f | wc -l' || echo 0)

  printf '%s\t%s\t%s\t%s\n' "$VOL" "$OUT" "$OUT_BYTES" "$FILES" >> "$MANIFEST"
  TOTAL_BYTES=$((TOTAL_BYTES + OUT_BYTES))
  COUNT=$((COUNT + 1))
  echo "[volume-export]   done: $OUT ($OUT_BYTES bytes, $FILES files)"
done <<< "$VOLUMES"

echo "=========================================="
echo "[volume-export] exported $COUNT volume(s)"
echo "[volume-export] total compressed size: $TOTAL_BYTES bytes (~$((TOTAL_BYTES / 1024 / 1024)) MB)"
echo "[volume-export] manifest: $MANIFEST"
echo ""
echo "[volume-export] next steps:"
echo "  1. Verify: tar tzf \$(head -1 $MANIFEST | tail -1 | cut -f2) | head"
echo "  2. Transfer: rsync -avz $OUT_DIR/ TARGET:/opt/arish-v4-migration/volumes/"
echo "  3. On target: bash scripts/deploy/target-restore.sh"
