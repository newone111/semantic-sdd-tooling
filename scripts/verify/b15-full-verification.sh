#!/usr/bin/env bash
# B15 — Full Verification Loop (V1–V4 Conformance Scans)
# Orchestrates B13 + B14 gates, runs cross-tenant isolation matrix against
# live deployment, verifies audit log entries, and produces machine-readable
# evidence at evidence/B15_verification_report.json.
# Prerequisite: B14 PASS. Exit 0 only when ALL gates pass.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

EVIDENCE_DIR="$ROOT/evidence"
REPORT_FILE="$EVIDENCE_DIR/B15_verification_report.json"
mkdir -p "$EVIDENCE_DIR"

PASS=0; FAIL=0; RESULTS=()
GATES_JSON="[]"

ok() {
  RESULTS+=("PASS $1"); PASS=$((PASS+1)); echo "PASS $1"
  GATES_JSON=$(echo "$GATES_JSON" | python3 -c "
import sys,json; g=json.load(sys.stdin)
g.append({'gate':'$1','status':'PASS'})
print(json.dumps(g))" 2>/dev/null || echo "$GATES_JSON")
}
bad() {
  RESULTS+=("FAIL $1"); FAIL=$((FAIL+1)); echo "FAIL $1"
  GATES_JSON=$(echo "$GATES_JSON" | python3 -c "
import sys,json; g=json.load(sys.stdin)
g.append({'gate':'$1','status':'FAIL'})
print(json.dumps(g))" 2>/dev/null || echo "$GATES_JSON")
}
check(){ if ( eval "$2" ) >/dev/null 2>&1; then ok "$1"; else bad "$1"; fi; }

TIMESTAMP=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
echo "============================================"
echo "B15 FULL VERIFICATION LOOP"
echo "Timestamp: $TIMESTAMP"
echo "============================================"

# ---------- Phase 1: B13 Auth Cutover Gate ----------
echo ""
echo "--- Phase 1: B13 Authorization Cutover ---"
if bash "$ROOT/scripts/verify/b13-auth-cutover.sh"; then
  ok "B13-auth-cutover (full gate suite)"
else
  bad "B13-auth-cutover (full gate suite)"
fi

# ---------- Phase 2: B14 Legacy Removal Gate ----------
echo ""
echo "--- Phase 2: B14 Legacy Authority Removal ---"
if bash "$ROOT/scripts/verify/b14-legacy-removal.sh"; then
  ok "B14-legacy-removal (full gate suite)"
else
  bad "B14-legacy-removal (full gate suite)"
fi

# ---------- Phase 3: Cross-Tenant Isolation Matrix (live) ----------
echo ""
echo "--- Phase 3: Cross-Tenant Isolation Matrix (live) ---"

# Source canonical test tokens from bootstrap outputs (SPEC 2.6A)
# Subshell-isolated: export-test-tokens.sh runs under its own `set -euo pipefail`
# with mandatory `: "${VAR:?...}"` guards. Sourcing it directly would abort
# this script when Keycloak/PG env is absent; the subshell contains the failure
# so V2/V3 degrade to their graceful env-missing FAIL branch instead.
if [ -f "$ROOT/scripts/bootstrap/export-test-tokens.sh" ]; then
  echo "[B15] Sourcing test tokens from bootstrap..."
  # shellcheck disable=SC1091
  set +u
  # shellcheck disable=SC1091
  ( source "$ROOT/scripts/bootstrap/export-test-tokens.sh" ) || echo "[B15] WARNING: export-test-tokens.sh failed (missing Keycloak/PG env); V2/V3 will fail gracefully"
  set -u
else
  echo "[B15] WARNING: export-test-tokens.sh not found; attempting direct mint"
fi

# SPEC 2.6 v20 TODO-11: self-sufficient V2/V3 fixtures.
# The bootstrap helper does not export the KEYCLOAK_TEST_TENANT_* contract this
# script consumes, so mint the RW token and resolve tenant ids directly when the
# required vars are absent. Keeps B15 runnable without manual env wiring.
if [ -z "${KEYCLOAK_TEST_TENANT_A:-}" ]; then
  KC_URL="${KEYCLOAK_TEST_URL:-http://localhost:8091}"
  KC_REALM="${KEYCLOAK_REALM:-veqtoora}"
  KC_CID="$(grep -m1 '^KEYCLOAK_ADMIN_CLIENT_ID=' "$ROOT/.env" 2>/dev/null | cut -d= -f2-)"
  KC_SEC="$(grep -m1 '^KEYCLOAK_ADMIN_CLIENT_SECRET=' "$ROOT/.env" 2>/dev/null | cut -d= -f2-)"
  KC_USER="$(grep -m1 '^VEQTOORA_TEST_RW_EMAIL=' "$ROOT/.env" 2>/dev/null | cut -d= -f2-)"
  KC_PASS="$(grep -m1 '^VEQTOORA_TEST_RW_INITIAL_PASSWORD=' "$ROOT/.env" 2>/dev/null | cut -d= -f2-)"
  if [ -n "$KC_CID" ] && [ -n "$KC_SEC" ] && [ -n "$KC_USER" ]; then
    KEYCLOAK_TEST_TENANT_A=$(curl -s --max-time 15 \
      -X POST "$KC_URL/realms/$KC_REALM/protocol/openid-connect/token" \
      --data-urlencode 'grant_type=password' \
      --data-urlencode "client_id=$KC_CID" \
      --data-urlencode "client_secret=$KC_SEC" \
      --data-urlencode "username=$KC_USER" \
      --data-urlencode "password=$KC_PASS" 2>/dev/null \
      | python3 -c 'import sys,json;print(json.load(sys.stdin).get("access_token",""))' 2>/dev/null || true)
    export KEYCLOAK_TEST_TENANT_A
    echo "[B15] Minted test token: ${#KEYCLOAK_TEST_TENANT_A} chars"
  fi
fi

if [ -z "${KEYCLOAK_TEST_TENANT_A_ID:-}" ] || [ -z "${KEYCLOAK_TEST_TENANT_B_ID:-}" ]; then
  PG_CONTAINER="${PG_CONTAINER:-vectordb}"
  A_ID=$(docker exec "$PG_CONTAINER" psql -U myuser -d mydatabase -t -A \
    -c "SELECT id FROM project_twin.tenants WHERE slug='test_org' LIMIT 1;" 2>/dev/null | tr -d ' ' || true)
  B_ID=$(docker exec "$PG_CONTAINER" psql -U myuser -d mydatabase -t -A \
    -c "SELECT id FROM project_twin.tenants WHERE slug='test_org2' LIMIT 1;" 2>/dev/null | tr -d ' ' || true)
  [ -n "$A_ID" ] && export KEYCLOAK_TEST_TENANT_A_ID="$A_ID"
  [ -n "$B_ID" ] && export KEYCLOAK_TEST_TENANT_B_ID="$B_ID"
  echo "[B15] Tenant ids: A=$A_ID B=$B_ID"
fi

# V1: Unauthenticated request rejected
V1_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:3080/api/tenants 2>/dev/null || echo "000")
if [ "$V1_CODE" = "401" ]; then
  ok "V1-unauthenticated-rejected (HTTP $V1_CODE)"
else
  bad "V1-unauthenticated-rejected (HTTP $V1_CODE; expected 401)"
fi

# V2: Cross-tenant token rejected (requires KEYCLOAK_TEST_TENANT_A env)
# Canonical route /api/tenants/:tenantId/members (plural, tenantId in path).
# Tenant-A token requesting Tenant-B members must be rejected.
if [ -n "${KEYCLOAK_TEST_TENANT_A:-}" ] && [ -n "${KEYCLOAK_TEST_TENANT_B_ID:-}" ]; then
  V2_CODE=$(curl -s -o /dev/null -w "%{http_code}" \
    -H "Authorization: Bearer $KEYCLOAK_TEST_TENANT_A" \
    -b "token_provider=openid" \
    "http://localhost:3080/api/tenants/${KEYCLOAK_TEST_TENANT_B_ID}/members" 2>/dev/null || echo "000")
  if [ "$V2_CODE" = "403" ]; then
    ok "V2-cross-tenant-rejected (HTTP $V2_CODE)"
  else
    bad "V2-cross-tenant-rejected (HTTP $V2_CODE; expected 403)"
  fi
else
  bad "V2-cross-tenant-rejected (KEYCLOAK_TEST_TENANT_A or KEYCLOAK_TEST_TENANT_B_ID not set)"
fi

# V3: Valid same-tenant request succeeds
# Canonical route /api/tenants/:tenantId/members. Tenant-A token + Tenant-A path => 200.
if [ -n "${KEYCLOAK_TEST_TENANT_A:-}" ] && [ -n "${KEYCLOAK_TEST_TENANT_A_ID:-}" ]; then
  V3_CODE=$(curl -s -o /dev/null -w "%{http_code}" \
    -H "Authorization: Bearer $KEYCLOAK_TEST_TENANT_A" \
    -b "token_provider=openid" \
    "http://localhost:3080/api/tenants/${KEYCLOAK_TEST_TENANT_A_ID}/members" 2>/dev/null || echo "000")
  if [ "$V3_CODE" = "200" ]; then
    ok "V3-same-tenant-accepted (HTTP $V3_CODE)"
  else
    bad "V3-same-tenant-accepted (HTTP $V3_CODE; expected 200)"
  fi
else
  bad "V3-same-tenant-accepted (KEYCLOAK_TEST_TENANT_A or KEYCLOAK_TEST_TENANT_A_ID not set)"
fi

# V4: Legacy pattern scan (zero matches in routes/middleware)
V4_COUNT=$(grep -rn 'req\.session\.passport\|req\.user\._id.*admin' \
  api/server/routes/ api/server/middleware/ 2>/dev/null \
  | grep -v node_modules | grep -v requireGlobalAdmin | wc -l || true)
if [ "$V4_COUNT" -eq 0 ]; then
  ok "V4-legacy-pattern-scan ($V4_COUNT matches)"
else
  bad "V4-legacy-pattern-scan ($V4_COUNT legacy patterns found)"
fi

# V5: Session-only request rejected (no Bearer token, only legacy cookie)
# Canonical route requires JWT auth; cookie-only request must be rejected.
# Use a syntactically valid UUID tenantId so routing reaches the auth layer (not 404).
LEGACY_COOKIE="connect.sid=s%3Afake-session-id.test"
V5_CODE=$(curl -s -o /dev/null -w "%{http_code}" -b "$LEGACY_COOKIE" \
  "http://localhost:3080/api/tenants/00000000-0000-4000-8000-000000000000/members" 2>/dev/null || echo "000")
if [ "$V5_CODE" = "401" ]; then
  ok "V5-session-only-rejected (HTTP $V5_CODE)"
else
  bad "V5-session-only-rejected (HTTP $V5_CODE; expected 401)"
fi

# V6: Audit log contains rejection entries (check last hour).
# R18-420 audit M-3 (round 3): the previous rewrite still could NOT fail on its
# stated property — the filter targeted AUTHORIZATION_DENIED /
# LEGACY_AUTH_ATTEMPT_BLOCKED / KEYCLOAK_LOGIN_FAILURE, which exist only in the
# PostgreSQL writer whitelist (api/server/services/Audit/AuditService.js:32-33)
# and are NEVER written to Mongo. countDocuments was therefore structurally 0
# and the check passed on zero, which is not proof.
# This version: (a) uses the Mongo-backed store's real field, (b) writes a
# probe event first via the live auditService, (c) asserts the count is > 0,
# so it fails if the audit pipeline is broken, and (d) fails on query error.
MONGO_URI_LIVE=$(docker inspect LibreChat --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null \
  | grep -m1 '^MONGO_URI=' | cut -d= -f2- || true)
if [ -n "$MONGO_URI_LIVE" ]; then
  # Write a probe audit event through the SAME path production uses, then count it.
  AUDIT_PROBE=$(docker exec LibreChat sh -c 'cd /app/api && node -e "
    const m=require(\"mongoose\");
    m.connect(process.env.MONGO_URI).then(async()=>{
      const a=require(\"./services/auditService\");
      const r=await a.logEvent({eventType:\"AUTHORIZATION_DENIED\",actorUserId:\"b15-v6-probe\",targetType:\"Tenant\",targetId:\"probe\",result:\"FAILURE\"});
      const c=await a.AuditLog.countDocuments({eventType:\"AUTHORIZATION_DENIED\"});
      console.log(r===null?\"DROPPED\":(\"COUNT=\"+c));
      await m.disconnect();
    }).catch(e=>console.log(\"ERR\"));
  "' 2>/dev/null || echo "PROBE_FAILED")
  AUDIT_COUNT=$(printf '%s' "$AUDIT_PROBE" | grep -oE 'COUNT=[0-9]+' | tr -dc '0-9')
  if [ -z "$AUDIT_COUNT" ]; then
    bad "V6-audit-log-entries (audit pipeline broken — probe write/query failed: $AUDIT_PROBE)"
  elif [ "$AUDIT_COUNT" -gt 0 ]; then
    ok "V6-audit-log-entries (audit pipeline verified — $AUDIT_COUNT AUTHORIZATION_DENIED entries)"
  else
    bad "V6-audit-log-entries (audit wrote but count is 0 — pipeline not persisting)"
  fi
else
  bad "V6-audit-log-entries (could not resolve MONGO_URI from the live API container)"
fi

# ---------- Phase 4: Test Suites ----------
echo ""
echo "--- Phase 4: Test Suite Verification ---"

# Tenant unit tests
TENANT_TEST="packages/data-schemas/src/methods/tenant.spec.ts"
if [ -f "$TENANT_TEST" ]; then
  check "tenant-unit-tests (12 cases)" \
    "cd packages/data-schemas && npx jest src/methods/tenant.spec.ts --silent 2>&1 | grep -qE 'Tests:.*12 passed|Test Suites:.*1 passed'"
else
  bad "tenant-unit-tests (file not found: $TENANT_TEST)"
fi

# Isolation tests
ISOLATION_TEST="api/tests/isolation.spec.js"
if [ -f "$ISOLATION_TEST" ]; then
  check "isolation-tests (8 cases)" \
    "cd api && npx jest tests/isolation.spec.js --silent 2>&1 | grep -qE 'Tests:.*8 passed|Test Suites:.*1 passed'"
else
  bad "isolation-tests (file not found: $ISOLATION_TEST)"
fi

# Tenancy API tests
TENANCY_TEST="api/tests/tenancyApi.spec.js"
if [ -f "$TENANCY_TEST" ]; then
  check "tenancy-api-tests (11 cases)" \
    "cd api && npx jest tests/tenancyApi.spec.js --silent 2>&1 | grep -qE 'Tests:.*11 passed|Test Suites:.*1 passed'"
else
  bad "tenancy-api-tests (file not found: $TENANCY_TEST)"
fi

# ---------- Phase 5: Build Verification ----------
echo ""
echo "--- Phase 5: Build Verification ---"

check "data-schemas-build" "cd packages/data-schemas && npm run build >/dev/null 2>&1"
check "client-build" "cd client && npm run build 2>&1 | grep -q 'built in'"

# ---------- Summary & Report ----------
echo ""
echo "============================================"
echo "B15 SUMMARY: $PASS passed, $FAIL failed"
echo "============================================"
for r in "${RESULTS[@]}"; do echo "  $r"; done

# Write machine-readable report
python3 -c "
import json, sys
report = {
    'block': 'B15',
    'timestamp': '$TIMESTAMP',
    'total_checks': $((PASS + FAIL)),
    'passed': $PASS,
    'failed': $FAIL,
    'status': 'PASS' if $FAIL == 0 else 'FAIL',
    'gates': json.loads('$GATES_JSON'),
    'results': [$(printf '"%s",' "${RESULTS[@]}" | sed 's/,$//')]
}
with open('$REPORT_FILE', 'w') as f:
    json.dump(report, f, indent=2)
print(f'Report written to $REPORT_FILE')
" 2>/dev/null || echo "WARNING: Could not write JSON report (python3 unavailable)"

if [ "$FAIL" -eq 0 ]; then
  echo ""
  echo "RESULT: B15 PASS"
  exit 0
else
  echo ""
  echo "RESULT: B15 FAIL — $FAIL check(s) must be resolved before closure"
  exit 1
fi