#!/usr/bin/env bash
# SPEC 2.6A — Export B15 test tokens from canonical bootstrap data
# Sources tenant IDs from PostgreSQL and obtains Keycloak tokens for test users.
# Usage: source scripts/bootstrap/export-test-tokens.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

# Required env vars
: "${KEYCLOAK_ADMIN_URL:?KEYCLOAK_ADMIN_URL not set}"
: "${KEYCLOAK_REALM:?KEYCLOAK_REALM not set}"
: "${KEYCLOAK_ADMIN_CLIENT_ID:?KEYCLOAK_ADMIN_CLIENT_ID not set}"
: "${KEYCLOAK_ADMIN_CLIENT_SECRET:?KEYCLOAK_ADMIN_CLIENT_SECRET not set}"
: "${PG_HOST:?PG_HOST not set}"
: "${PG_DATABASE:?PG_DATABASE not set}"
: "${PG_USER:?PG_USER not set}"
: "${PG_PASSWORD:?PG_PASSWORD not set}"
: "${VEQTOORA_TEST_RW_EMAIL:?VEQTOORA_TEST_RW_EMAIL not set}"
: "${VEQTOORA_TEST_RO_EMAIL:?VEQTOORA_TEST_RO_EMAIL not set}"

echo "[export-test-tokens] Fetching test_org tenant ID from PostgreSQL..."
# Use docker exec for reliable DB access (vectordb has no host port mapping)
TEST_ORG_ID=$(docker exec vectordb psql -U myuser -d mydatabase -t -A -c \
  "SELECT id FROM project_twin.tenants WHERE slug = 'test_org' LIMIT 1;" 2>/dev/null)

if [ -z "$TEST_ORG_ID" ]; then
  echo "[export-test-tokens] ERROR: test_org tenant not found in PostgreSQL. Run bootstrap first." >&2
  return 1 2>/dev/null || exit 1
fi

echo "[export-test-tokens] test_org ID: $TEST_ORG_ID"

# Get a second tenant ID for cross-tenant denial test (V2)
TEST_ORG2_ID=$(docker exec vectordb psql -U myuser -d mydatabase -t -A -c \
  "SELECT id FROM project_twin.tenants WHERE slug = 'test_org2' LIMIT 1;" 2>/dev/null)

if [ -z "$TEST_ORG2_ID" ]; then
  echo "[export-test-tokens] WARNING: test_org2 not found; V2 cross-tenant test may fail" >&2
fi

echo "[export-test-tokens] Obtaining Keycloak token for RW user ($VEQTOORA_TEST_RW_EMAIL)..."
# Use password grant with the test user credentials
RW_PASSWORD="${VEQTOORA_TEST_RW_INITIAL_PASSWORD:-}"
if [ -z "$RW_PASSWORD" ]; then
  echo "[export-test-tokens] ERROR: VEQTOORA_TEST_RW_INITIAL_PASSWORD not set" >&2
  return 1 2>/dev/null || exit 1
fi

TOKEN_RESPONSE=$(curl -s -X POST \
  "${KEYCLOAK_ADMIN_URL}/realms/${KEYCLOAK_REALM}/protocol/openid-connect/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "grant_type=password" \
  -d "client_id=${KEYCLOAK_ADMIN_CLIENT_ID}" \
  -d "client_secret=${KEYCLOAK_ADMIN_CLIENT_SECRET}" \
  -d "username=${VEQTOORA_TEST_RW_EMAIL}" \
  -d "password=${RW_PASSWORD}" \
  --max-time 10 2>/dev/null || echo "")

ACCESS_TOKEN=$(echo "$TOKEN_RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin).get('access_token',''))" 2>/dev/null || echo "")

if [ -z "$ACCESS_TOKEN" ]; then
  echo "[export-test-tokens] ERROR: Failed to obtain access token for RW user" >&2
  echo "[export-test-tokens] Response: $TOKEN_RESPONSE" >&2
  return 1 2>/dev/null || exit 1
fi

export KEYCLOAK_TEST_TENANT_A="$ACCESS_TOKEN"
export KEYCLOAK_TEST_TENANT_A_ID="$TEST_ORG_ID"
export KEYCLOAK_TEST_TENANT_B_ID="${TEST_ORG2_ID:-unknown}"

echo "[export-test-tokens] Exported:"
echo "  KEYCLOAK_TEST_TENANT_A=<token> (${#ACCESS_TOKEN} chars)"
echo "  KEYCLOAK_TEST_TENANT_A_ID=$TEST_ORG_ID"
echo "  KEYCLOAK_TEST_TENANT_B_ID=${TEST_ORG2_ID:-NOT_SET}"
echo "[export-test-tokens] Ready for B15 V1-V3 verification."