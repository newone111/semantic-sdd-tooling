#!/usr/bin/env bash
# R27-011 (F-R27-09): the community overlay existed but nothing applied it, so
# the Flarum service never started and the API had no provider to reach.
#
# Usage: bash scripts/deploy/up-community.sh [--build]
# Requires: .env.community with COMMUNITY_API_KEY and COMMUNITY_DB_PASSWORD.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

COMPOSE_FILES=(-f docker-compose.yml -f docker-compose.community.yml)

if [[ -f .env.community ]]; then
  # shellcheck disable=SC1091
  set -a; source .env.community; set +a
else
  echo "ERROR: .env.community not found. Copy .env.community.example and fill it." >&2
  exit 1
fi

: "${COMMUNITY_API_KEY:?.env.community: COMMUNITY_API_KEY is required}"
: "${COMMUNITY_DB_PASSWORD:?.env.community: COMMUNITY_DB_PASSWORD is required}"

echo "==> Validating merged compose configuration"
docker compose "${COMPOSE_FILES[@]}" config >/dev/null

echo "==> Bringing up community stack (api + community-flarum)"
if [[ "${1:-}" == "--build" ]]; then
  docker compose "${COMPOSE_FILES[@]}" build api community-flarum
fi
docker compose "${COMPOSE_FILES[@]}" up -d api community-flarum

echo "==> Waiting for Flarum health"
for i in $(seq 1 60); do
  state=$(docker inspect -f '{{.State.Health.Status}}' arish-community-flarum 2>/dev/null || echo "starting")
  if [[ "$state" == "healthy" ]]; then
    echo "    Flarum healthy after ${i}0s"
    break
  fi
  sleep 10
  if [[ "$i" == "60" ]]; then
    echo "ERROR: Flarum did not become healthy; last state: $state" >&2
    docker logs --tail 50 arish-community-flarum >&2 || true
    exit 1
  fi
done

echo "==> Verifying API -> Flarum reachability"
docker exec LibreChat node -e "
  const url = process.env.COMMUNITY_FLARUM_BASE_URL;
  if (!url) { console.error('COMMUNITY_FLARUM_BASE_URL unset'); process.exit(1); }
  fetch(url + '/api').then(r => {
    console.log('reachable:', url, r.status);
    process.exit(r.ok || r.status === 404 ? 0 : 1);
  }).catch(e => { console.error('unreachable:', url, e.message); process.exit(1); });
" || { echo "ERROR: API cannot reach Flarum" >&2; exit 1; }

echo "==> N6: confirming Flarum is not client-reachable on host ports"
if docker ps --format '{{.Names}}\t{{.Ports}}' | grep -q '^arish-community-flarum.*0\.0\.0\.0'; then
  echo "WARN: Flarum publishes a host port; it must not be client-reachable." >&2
  exit 1
fi
echo "    OK: no host port published for arish-community-flarum"

echo "==> Community stack is up"
