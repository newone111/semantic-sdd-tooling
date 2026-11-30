#!/usr/bin/env bash
# scripts/deploy/target-restore.sh
#
# Restores named Docker volumes + bind-mount data dirs on the TARGET host
# from artifacts produced by scripts/backup/volume-export.sh and
# scripts/backup/data-bind-export.sh.
#
# Run from the TARGET host after:
#   - Docker Engine is installed (runbook §3.1)
#   - Code is cloned + submodules initialized (runbook §3.3)
#   - Secrets + configs restored (runbook §3.4)
#   - Port-hardening edits to docker-compose.yml done (runbook §3.5)
#
# Inputs (paths configured via env, defaults below):
#   MIG_DIR                     root of migration artifacts on target
#   $MIG_DIR/snapshot/          copied from source backups/migration-snapshot/
#   $MIG_DIR/volumes/           copied from source backups/volumes/
#   $MIG_DIR/bind/              copied from source backups/bind/
#   REPO_DIR                    target checkout of arish-v4 (default /opt/arish-v4)
#
# Usage:
#   bash scripts/deploy/target-restore.sh
#
set -euo pipefail

MIG_DIR="${MIG_DIR:-/opt/arish-v4-migration}"
REPO_DIR="${REPO_DIR:-/opt/arish-v4}"
VOL_DIR="$MIG_DIR/volumes"
BIND_DIR="$MIG_DIR/bind"
SNAPSHOT_DIR="$MIG_DIR/snapshot"
WORK_IMAGE="alpine:3.20"

echo "[restore] migration artifacts: $MIG_DIR"
echo "[restore] target repo:         $REPO_DIR"

# Pre-flight sanity checks
fail=0
for d in "$VOL_DIR" "$BIND_DIR" "$REPO_DIR"; do
  if [ ! -d "$d" ]; then
    echo "[restore] MISSING dir: $d"
    fail=1
  fi
done
[ "$fail" = 1 ] && exit 2

cd "$REPO_DIR"

# Ensure tar tooling on host
command -v tar >/dev/null || { echo "[restore] tar not installed"; exit 2; }

# Need docker for volume restore
docker info >/dev/null 2>&1 || {
  echo "[restore] docker daemon not reachable. Add user to docker group or use sudo."
  exit 2
}

echo "[restore] ensuring work image exists..."
docker pull "$WORK_IMAGE" >/dev/null

# ============================================================================
# Phase 1: restore bind-mount data directories
# ============================================================================
echo ""
echo "=========================================="
echo "[restore] PHASE 1: bind-mount data dirs"
echo "=========================================="

BIND_TGZ="$BIND_DIR/arish-bind-data.tgz"
if [ ! -f "$BIND_TGZ" ]; then
  echo "[restore] FATAL: $BIND_TGZ not found."
  echo "               Did you transfer backups/bind/ from source? (runbook §2.6)"
  exit 2
fi

# Pre-create bind dirs so ownership checks below work even if tar skips
# empty parents.
mkdir -p \
  data-node \
  meili_data_v1.35.1 \
  n8n_data \
  uploads \
  data \
  searxng_data \
  logs

# Extract preserving numeric UIDs/GIDs. tar must run as root to set
# ownership to 999:1000 (mongo data dir).
echo "[restore] extracting bind tar (numeric-owner)..."
if [ "$(id -u)" != 0 ]; then
  SUDO_TAR="sudo"
else
  SUDO_TAR=""
fi

$SUDO_TAR -xzf "$BIND_TGZ" \
  --numeric-owner \
  --same-owner \
  -C "$REPO_DIR" 2>&1 | sed 's/^/[restore-tar] /' || true

# CRITICAL ownership verifications (mongo data-node MUST be 999:1000)
echo ""
echo "[restore] verifying ownership..."
for path_uidgid in "data-node:999:1000" \
                   "meili_data_v1.35.1:1000:1000" \
                   "n8n_data:1000:1000" \
                   "uploads:1000:1000" \
                   "searxng_data:1000:1000"; do
  p="${path_uidgid%%:*}"
  want="${path_uidgid#*:}"
  wuid="${want%%:*}"
  wgid="${want#*:}"
  if [ -e "$p" ]; then
    got=$(stat -c '%u:%g' "$p")
    if [ "$got" != "$wuid:$wgid" ]; then
      echo "[restore] fixing $p ($got -> $wuid:$wgid)"
      $SUDO_TAR chown -R "$wuid:$wgid" "$p"
    else
      echo "[restore] OK: $p ($got)"
    fi
  fi
done

echo ""
echo "[restore] critical file presence:"
for f in data-node/WiredTiger \
         n8n_data/database.sqlite \
         uploads/templates; do
  if [ -e "$f" ]; then
    echo "[restore]   OK: $f"
  else
    echo "[restore]   WARN: $f not found — bind restore may have skipped it"
  fi
done

# ============================================================================
# Phase 2: restore named Docker volumes
# ============================================================================
echo ""
echo "=========================================="
echo "[restore] PHASE 2: named Docker volumes"
echo "=========================================="

VOL_LIST="$SNAPSHOT_DIR/named-volumes.txt"
if [ ! -f "$VOL_LIST" ]; then
  echo "[restore] $VOL_LIST not found — listing *.tgz in $VOL_DIR instead"
  # Fall back to filename inference
  VOL_LIST=$(mktemp)
  ls "$VOL_DIR"/*.tgz 2>/dev/null \
    | sed 's|.*\([^/]*\)\.tgz$|\1|' > "$VOL_LIST"
fi

# Discover each volume name + tgz path. We use the imported-volume-name
# convention: source's `arish-v4_FOO.tgz` → target's `arish-v4_FOO` volume.
VOLUME_PAIRS=()
while IFS= read -r VOL_NAME; do
  [ -z "$VOL_NAME" ] && continue
  # If line is a full path we accept it raw
  TGZ="$VOL_DIR/${VOL_NAME}.tgz"
  if [ ! -f "$TGZ" ]; then
    echo "[restore]   SKIP volume '$VOL_NAME' — no tgz at $TGZ"
    continue
  fi
  VOLUME_PAIRS+=("$VOL_NAME:$TGZ")
done < "$VOL_LIST"

if [ "${#VOLUME_PAIRS[@]}" -eq 0 ]; then
  echo "[restore] FATAL: no volume tarballs found in $VOL_DIR"
  exit 2
fi

for pair in "${VOLUME_PAIRS[@]}"; do
  VOL_NAME="${pair%%:*}"
  TGZ="${pair#*:}"
  echo "------------------------------------------"
  echo "[restore] volume: $VOL_NAME"
  echo "[restore]   from: $TGZ"

  # Create the volume if it doesn't exist (Docker creates with default driver;
  # the compose stack will reuse it).
  if ! docker volume inspect "$VOL_NAME" >/dev/null 2>&1; then
    docker volume create "$VOL_NAME" >/dev/null
    echo "[restore]   created: $VOL_NAME"
  else
    echo "[restore]   exists: $VOL_NAME (will overwrite contents)"
  fi

  # Restore by piping the tgz from host into the volume via a throwaway
  # container. Mount the volume at /__dst and the tarball's parent dir at
  # /__bk (read-only) so we don't have to feed huge files through stdin.
  BK_DIR=$(dirname "$TGZ")
  BK_BASE=$(basename "$TGZ")

  docker run --rm \
    -v "$VOL_NAME":/__dst \
    -v "$BK_DIR":/__bk:ro \
    "$WORK_IMAGE" \
    sh -c "cd /__dst && tar xzf /__bk/$BK_BASE --numeric-owner && \
           echo '[restore]   restored: $VOL_NAME' && \
           find /__dst -type f | wc -l | xargs -I{} echo '[restore]   files: {}'"

  # Set ownership to match what the consuming container expects.
  # Most arish-v4 volumes are納 owned by root or pulled UID from inside.
  # Leave as root by default; if a container needs a different UID, it
  # will chown on startup. Exception: ucra_model_storage is owned by
  # 1000:1000 (matching the Python process; see Dockerfile.ucra).
  case "$VOL_NAME" in
    arish-v4_ucra_model_storage)
      docker run --rm -v "$VOL_NAME":/__d alpine:3.20 \
        chown -R 1000:1000 /__d
      ;;
    *)
      # Default: leave owned by root (matches source volumes created by
      # docker compose with default driver)
      ;;
  esac
done

# ============================================================================
# Phase 3: sanity summary
# ============================================================================
echo ""
echo "=========================================="
echo "[restore] PHASE 3: summary"
echo "=========================================="
echo "[restore] named volumes restored:"
docker volume ls --filter name=arish-v4_ --format '{{.Name}}\t{{.Driver}}'
echo ""
echo "[restore] bind dir UIDs:"
for p in data-node meili_data_v1.35.1 n8n_data uploads data searxng_data logs; do
  if [ -e "$p" ]; then
    echo "  $(stat -c '%u:%g' $p)  $p"
  fi
done
echo ""
echo "[restore] DONE."
echo ""
echo "[restore] Next steps (runbook §4):"
echo "  1. cd $REPO_DIR && docker compose build --pull"
echo "  2. docker compose up -d mongodb meilisearch vectordb arish-redis arish-minio"
echo "  3. Wait for Mongo healthy: docker inspect --format='{{.State.Health.Status}}' chat-mongodb"
echo "  4. docker compose up -d        # everything else (includes UCRA, SearXNG)"
echo "  5. Verify seed ran: docker logs arish-bifrost-seed | tail -8"
echo "  6. Validate per runbook §5"
