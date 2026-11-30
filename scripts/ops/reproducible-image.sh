#!/usr/bin/env bash
#
# Build a service image from a GIT SNAPSHOT instead of the working directory.
#
# Why: the Dockerfiles use `COPY . .`, so whatever is on disk — including
# untracked and half-finished files — ends up in the image. That is how the
# running backend came to contain modules that `main` does not have, and how a
# stale pinned Flarum image kept running after its Dockerfile changed.
#
# This script exports the commit with `git archive` and builds from that
# temporary context, so untracked or modified files CANNOT enter the image.
#
# Usage:
#   scripts/build/reproducible-image.sh --check [ref]
#   scripts/build/reproducible-image.sh [ref] [--service api] [--dockerfile Dockerfile.multi] [--tag TAG]
#
# Options:
#   --check             Only verify the tree is clean enough to build. Exit 0 if
#                       clean, 2 if dirty. No image is produced.
#   --service NAME      Logical service name, used for the default tag. Default: api
#   --dockerfile FILE   Dockerfile inside the repo. Default: Dockerfile.multi
#   --tag TAG           Image tag. Default: arish-v5-<service>:<short-sha>
#   --build-arg K=V     Extra docker build arg; repeatable. Defaults mirror what
#                       compose supplies, notably NODE_MAX_OLD_SPACE_SIZE, whose
#                       Dockerfile fallback of 2048 makes the client build die
#                       with "Reached heap limit".
#   -h, --help          This text.
#
# Ref defaults to HEAD.

set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

REF="HEAD"
SERVICE="api"
DOCKERFILE="Dockerfile.multi"
TAG=""
CHECK_ONLY=0
BUILD_ARGS=()

usage() {
  sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
  case "$1" in
    --check)      CHECK_ONLY=1; shift ;;
    --service)    SERVICE="${2:?--service needs a value}"; shift 2 ;;
    --dockerfile) DOCKERFILE="${2:?--dockerfile needs a value}"; shift 2 ;;
    --tag)        TAG="${2:?--tag needs a value}"; shift 2 ;;
    --build-arg)  BUILD_ARGS+=("--build-arg" "${2:?--build-arg needs K=V}"); shift 2 ;;
    -h|--help)    usage; exit 0 ;;
    -*)           echo "Unknown option: $1" >&2; usage >&2; exit 64 ;;
    *)            REF="$1"; shift ;;
  esac
done

# ── Drift gate ───────────────────────────────────────────────────────────────
# `git status --porcelain` already excludes ignored paths, so anything listed
# here is source that exists on disk but not in the commit being built.
DRIFT="$(git status --porcelain)"
if [ -n "$DRIFT" ]; then
  echo "ERROR: working tree is dirty; the commit under test is not what would run." >&2
  echo "       Building from it would produce an image that no commit describes." >&2
  echo "" >&2
  printf '%s\n' "$DRIFT" | sed 's/^/         /' >&2
  echo "" >&2
  echo "       Commit, stash, or ignore these paths, then re-run." >&2
  exit 2
fi

if [ "$CHECK_ONLY" -eq 1 ]; then
  echo "OK: tree is clean; an image built from $REF is reproducible."
  exit 0
fi

if ! git rev-parse --verify --quiet "$REF" >/dev/null; then
  echo "ERROR: unknown ref '$REF'." >&2
  exit 65
fi

SHA="$(git rev-parse --short "$REF")"
FULL_SHA="$(git rev-parse "$REF")"
[ -n "$TAG" ] || TAG="arish-v5-${SERVICE}:${SHA}"

if [ ! -f "$DOCKERFILE" ]; then
  echo "ERROR: Dockerfile not found: $DOCKERFILE" >&2
  exit 66
fi

CTX="$(mktemp -d)"
cleanup() { rm -rf "$CTX"; }
trap cleanup EXIT

# Mirror the build args compose supplies. Without NODE_MAX_OLD_SPACE_SIZE the
# Dockerfile falls back to a 2048MB heap and the client vite build aborts with
# "Reached heap limit". Only inject the default when the caller passed none.
case " ${BUILD_ARGS[*]:-} " in
  *" NODE_MAX_OLD_SPACE_SIZE="*) : ;;
  *) BUILD_ARGS+=("--build-arg" "NODE_MAX_OLD_SPACE_SIZE=${NODE_MAX_OLD_SPACE_SIZE:-4096}") ;;
esac

echo "Exporting $REF ($SHA) to a clean build context..."
git archive "$REF" | tar -x -C "$CTX"

if [ ! -f "$CTX/$DOCKERFILE" ]; then
  echo "ERROR: $DOCKERFILE is not tracked at $REF; cannot build." >&2
  exit 67
fi

echo "Building $TAG from the snapshot (context has no untracked files)..."
docker build \
  --file "$CTX/$DOCKERFILE" \
  "${BUILD_ARGS[@]}" \
  --label "org.opencontainers.image.revision=$FULL_SHA" \
  --label "org.opencontainers.image.source=git" \
  --tag "$TAG" \
  "$CTX"

echo ""
echo "Built $TAG from commit $SHA."
echo ""
echo "Verify the image contains only committed source, e.g.:"
echo "  docker run --rm --entrypoint sh $TAG -c 'test -e /app/api/models/Run.js' \\"
echo "    && echo 'LEAK: untracked file present' || echo 'OK: no untracked file in image'"
echo ""
echo "Image revision label:"
echo "  docker image inspect $TAG --format '{{index .Config.Labels \"org.opencontainers.image.revision\"}}'"
