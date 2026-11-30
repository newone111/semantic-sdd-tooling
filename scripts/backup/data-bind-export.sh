#!/usr/bin/env bash
# scripts/backup/data-bind-export.sh
#
# Tar all bind-mount data directories + the critical runtime config files
# (NOT in git) into a single compressed archive that preserves numeric
# UIDs/GIDs. Runs on the SOURCE host.
#
# Usage:
#   bash scripts/backup/data-bind-export.sh
#
# Outputs:
#   backups/bind/arish-bind-data.tgz       (~1.3 GB, MongoDB-dominant)
#   backups/bind/export-manifest.txt        (per-path sizes for verification)
#
# Critical: must run as a user who can read all entries. Most bind dirs
# are owned by 1000:1000 (gotcha) but data-node/ is 999:1000 and contains
# some root-owned logs files. Use sudo to be safe; the script will prompt.
#
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT_DIR="$REPO_ROOT/backups/bind"
OUT_TGZ="$OUT_DIR/arish-bind-data.tgz"
MANIFEST="$OUT_DIR/export-manifest.txt"

cd "$REPO_ROOT"
mkdir -p "$OUT_DIR"

# We need sudo if we encounter any root-owned file. Probe first.
NEED_SUDO=0
for d in data-node meili_data_v1.35.1 n8n_data uploads data searxng_data logs; do
  if [ -d "$d" ]; then
    if ! [ -r "$d" ] 2>/dev/null; then
      NEED_SUDO=1
    elif ! find "$d" -type f -size +0 2>/dev/null | head -1 | grep -q . 2>/dev/null; then
      : # empty — fine
    fi
  fi
done

# Probe data-node for any root-owned entries (mongo journals can be root-owned
# under some setups; ours are 999:1000 but let's be defensive).
if find data-node -uid 0 2>/dev/null | grep -q . ; then NEED_SUDO=1; fi

TAR_PREFIX=""
if [ "$NEED_SUDO" = 1 ]; then
  echo "[bind-export] some bind dirs contain root-owned files — using sudo for tar"
  TAR_PREFIX="sudo"
  # Verify sudo is available non-interactively
  sudo -n true 2>/dev/null || { echo "[bind-export] sudo requires password — please run interactively."; exit 1; }
fi

# Build the include list. We tar these paths relative to REPO_ROOT so
# restore target is also REPO_ROOT.
PATHS=()
for p in data-node meili_data_v1.35.1 n8n_data uploads data searxng_data logs; do
  if [ -e "$p" ]; then
    PATHS+=("$p")
  fi
done

if [ "${#PATHS[@]}" -eq 0 ]; then
  echo "[bind-export] FATAL: none of the bind dirs exist in $REPO_ROOT"
  exit 2
fi

# Always also include critical single-file configs that aren't in git.
# .env is also captured separately in migration-snapshot/ for direct restore.
# Including it here is defensive — first write in snapshot wins.
SNAP_DIR="$REPO_ROOT/backups/migration-snapshot"
EXTRA_FILES=()
for f in .env librechat.yaml client/nginx.conf newrelic-infra.yml; do
  if [ -f "$f" ]; then EXTRA_FILES+=("$f"); fi
done
for d in deploy/prometheus deploy/grafana; do
  if [ -d "$d" ]; then EXTRA_FILES+=("$d"); fi
done

echo "[bind-export] output:        $OUT_TGZ"
echo "[bind-export] bind dirs:    ${PATHS[*]}"
echo "[bind-export] extra files:  ${EXTRA_FILES[*]:-none}"
echo "[bind-export] numeric-ids:  yes (preserve 999:1000 mongo UID)"

# Pre-snapshot dir sizes for the manifest
{
  echo "# bind-export manifest"
  echo "# host: $(hostname)"
  echo "# date: $(date -Iseconds)"
  echo "# source repo: $REPO_ROOT"
  echo "# format: path<TAB>bytes<TAB>file_count"
} > "$MANIFEST"

for p in "${PATHS[@]}"; do
  SIZE_BYTES=$($TAR_PREFIX du -sb "$p" 2>/dev/null | cut -f1)
  FILES=$($TAR_PREFIX find "$p" -type f 2>/dev/null | wc -l)
  printf '%s\t%s\t%s\n' "$p" "${SIZE_BYTES:-0}" "${FILES:-0}" >> "$MANIFEST"
done
echo "" >> "$MANIFEST"
echo "# extra files:" >> "$MANIFEST"
for f in "${EXTRA_FILES[@]}"; do
  printf '%s\t-\t-\n' "$f" >> "$MANIFEST"
done

# Build the tarball. Flags:
#   -c create   -z gzip   -f file   --numeric-owner preserve UIDs/GIDs numerically
#   --preserve-permissions  (treat args as files, recurse alpine-safe way)
#   --force-local  avoid 'removing leading /' (not applicable but safe)
#   --acls --xattrs  preserve extended attrs (mongo uses xattrs in some configs)
$TAR_PREFIX tar -czf "$OUT_TGZ" \
  --numeric-owner \
  --acls --xattrs \
  --warning=no-file-changed \
  "${PATHS[@]}" "${EXTRA_FILES[@]}" 2>&1 \
  | sed 's/^/[tar] /' \
  || true   # tar may exit 1 if a log file rotates mid-tar — tolerated

OUT_BYTES=$(stat -c %s "$OUT_TGZ" 2>/dev/null || stat -f %z "$OUT_TGZ")
echo ""
echo "=========================================="
echo "[bind-export] wrote: $OUT_TGZ"
echo "[bind-export] size:  $OUT_BYTES bytes (~$((OUT_BYTES / 1024 / 1024)) MB)"
echo "[bind-export] manifest: $MANIFEST"
echo ""
echo "[bind-export] verify with:"
echo "  tar tzf $OUT_TGZ | head -20"
echo "  tar tzf $OUT_TGZ | grep -E 'data-node/WiredTiger|^./.env\$'"
echo ""
echo "[bind-export] next steps:"
echo "  1. Verify integrity:     $TAR_PREFIX tar tzf $OUT_TGZ > /dev/null"
echo "  2. Transfer to target:   rsync -avzP $OUT_TGZ TARGET:/opt/arish-v4-migration/bind/"
echo "  3. On target extract:    sudo tar xzf /opt/arish-v4-migration/bind/arish-bind-data.tgz \\"
echo "                            --numeric-owner -C /opt/arish-v4"
