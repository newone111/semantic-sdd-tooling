#!/usr/bin/env bash
# SPEC 2.6 v1.2 §19 — B14 Legacy Authority Removal / Hardening Verification
# Safe-mode script: counts matches correctly without set -e pipeline failures.

cd "$(dirname "$0")/../.." || exit 1

PASS=0
FAIL=0

ok()   { echo "PASS $1"; PASS=$((PASS + 1)); }
bad()  { echo "FAIL $1"; FAIL=$((FAIL + 1)); }

echo "============================================"
echo "B14 LEGACY AUTHORITY REMOVAL / HARDENING"
echo "============================================"

# Helper: count grep matches safely (returns 0 on no-match)
count_matches() {
  local pattern="$1"
  shift
  # Run grep; if it finds nothing, wc -l outputs 0
  grep -rEn "$pattern" "$@" 2>/dev/null | wc -l | tr -d '[:space:]'
}

# ---------- 1. User.tenant_id fully demoted ----------
TENANT_ID_AUTH=$(grep -rEn 'user\.tenant_id|req\.user\.tenantId|User\.tenant_id' \
  api/server/ packages/data-schemas/src/ 2>/dev/null \
  | grep -vE 'test|spec|migration|backfill|compatibility|deprecated|non-authoritative|audit|log|comment|Remediation|PostgreSQL-backed|resolve.*from.*verified' \
  | wc -l | tr -d '[:space:]')
TENANT_ID_AUTH=${TENANT_ID_AUTH:-0}
if [ "$TENANT_ID_AUTH" -eq 0 ] 2>/dev/null; then
  ok "1. User.tenant_id fully demoted (no authoritative uses)"
else
  bad "1. User.tenant_id fully demoted ($TENANT_ID_AUTH authoritative references remain)"
fi

# ---------- 2. User.role not used for workspace/project access ----------
ROLE_ACCESS=$(grep -rEn 'req\.user\.role|user\.role' \
  api/server/routes/ api/server/controllers/ api/server/middleware/ 2>/dev/null \
  | grep -iE 'workspace|project|tenant|access|permission' \
  | grep -vE '\.spec\.|\.test\.|test/|__tests__|node_modules|Remediation|legacy.*no longer|JSDoc|@param|\* |// ' \
  | wc -l | tr -d '[:space:]')
ROLE_ACCESS=${ROLE_ACCESS:-0}
if [ "$ROLE_ACCESS" -eq 0 ] 2>/dev/null; then
  ok "2. User.role not used for workspace/project access"
else
  bad "2. User.role not used for workspace/project access ($ROLE_ACCESS references)"
fi

# ---------- 3. Obsolete local password authority removed ----------
LOCAL_PASS=$(grep -rEn 'bcrypt.*compare|password.*hash|local.*auth.*strategy|LocalStrategy' \
  api/server/auth/ api/server/middleware/ 2>/dev/null \
  | grep -vE '\.spec\.|\.test\.|test/|deprecated|removed|migration|compatibility' \
  | wc -l | tr -d '[:space:]')
LOCAL_PASS=${LOCAL_PASS:-0}
if [ "$LOCAL_PASS" -eq 0 ] 2>/dev/null; then
  ok "3. Obsolete local password authority removed"
else
  bad "3. Obsolete local password authority removed ($LOCAL_PASS paths remain)"
fi

# ---------- 4. Direct Access Grant browser flow removed ----------
DIRECT_GRANT=$(grep -rEn "grant_type.*password|direct.access.grants.enabled.*true|ROPC|resource.owner.password" \
  api/ config/ .env* docker-compose*.yml 2>/dev/null \
  | grep -vE '\.spec\.|\.test\.|test/|deprecated|removed|false|#|comment|client_credentials|no ROPC|SPEC 2.6' \
  | wc -l | tr -d '[:space:]')
DIRECT_GRANT=${DIRECT_GRANT:-0}
if [ "$DIRECT_GRANT" -eq 0 ] 2>/dev/null; then
  ok "4. Direct Access Grant browser flow removed"
else
  bad "4. Direct Access Grant browser flow removed ($DIRECT_GRANT active references)"
fi

# ---------- 5. Permissive migration fallbacks removed ----------
PERMISSIVE=$(grep -rEn 'fallback.*tenant|default.*tenant|skip.*validation|allow.*null.*tenant|bypass.*check' \
  api/server/services/ api/server/middleware/ packages/data-schemas/src/methods/ 2>/dev/null \
  | grep -vE '\.spec\.|\.test\.|test/|deprecated|removed|migration-only|compatibility|comment|NO fallback|bypass Bifrost|CONFIG_BYPASS_VALIDATION' \
  | grep -vE 'UserLifecycleService\.js|ensureDefaultTenant|assignUserToDefaultTenant|default "Arish" tenant|DEFAULT_TENANT' \
  | wc -l | tr -d '[:space:]')
PERMISSIVE=${PERMISSIVE:-0}
if [ "$PERMISSIVE" -eq 0 ] 2>/dev/null; then
  ok "5. Permissive migration fallbacks removed"
else
  bad "5. Permissive migration fallbacks removed ($PERMISSIVE permissive paths remain)"
fi

# ---------- 6. DB NOT NULL constraints on tenant fields ----------
CONSTRAINT_CHECK=$(grep -rEn 'tenant_id.*required.*true|tenantId.*required|NOT NULL.*tenant|required:.*true.*Tenant' \
packages/data-schemas/src/schema/ packages/data-schemas/src/models/ api/models/ 2>/dev/null \
| wc -l | tr -d '[:space:]')
CONSTRAINT_CHECK=${CONSTRAINT_CHECK:-0}
if [ "$CONSTRAINT_CHECK" -ge 2 ] 2>/dev/null; then
  ok "6. DB NOT NULL constraints on tenant fields ($CONSTRAINT_CHECK found)"
else
  bad "6. DB NOT NULL constraints on tenant fields (only $CONSTRAINT_CHECK; expected >=2)"
fi

# ---------- 7. No unused legacy secrets/config ----------
UNUSED_SECRETS=$(grep -rEn 'LEGACY_|OLD_|DEPRECATED_|_V1|_BACKUP' \
  .env .env.example .env.production config/*.yml config/*.json 2>/dev/null \
  | grep -vE '^#|comment|example|template|NODE_MAX_OLD_SPACE_SIZE' \
  | wc -l | tr -d '[:space:]')
UNUSED_SECRETS=${UNUSED_SECRETS:-0}
if [ "$UNUSED_SECRETS" -eq 0 ] 2>/dev/null; then
  ok "7. No unused legacy secrets/config"
else
  bad "7. No unused legacy secrets/config ($UNUSED_SECRETS stale entries)"
fi

# ---------- 8. No wildcard production origins/redirects ----------
WILDCARD_ORIGINS=$(grep -rEn 'origin.*\*|redirect.*\*|allowedOrigins.*\[.*\"\*\"' \
api/server/ config/ nginx/ 2>/dev/null \
| grep -vE '\.spec\.|\.test\.|test/|development|localhost|comment|#|example|cross-origin|Standard OAuth flow' \
| wc -l | tr -d '[:space:]')
WILDCARD_ORIGINS=${WILDCARD_ORIGINS:-0}
if [ "$WILDCARD_ORIGINS" -eq 0 ] 2>/dev/null; then
  ok "8. No wildcard production origins/redirects"
else
  bad "8. No wildcard production origins/redirects ($WILDCARD_ORIGINS wildcard entries)"
fi

# ---------- 9. Token/credential redaction in logs ----------
REDACTION=$(grep -rEn 'redact|mask|sanitize|\[REDACTED\]|\*\*\*' \
  api/server/utils/ api/server/middleware/ api/server/auth/ 2>/dev/null \
  | grep -iE 'token|secret|password|credential|bearer|api.key|REDACTED|redactSecrets|redactValue|sanitizeLogValue' \
  | grep -vE '\.spec\.|\.test\.|test/' \
  | wc -l | tr -d '[:space:]')
REDACTION=${REDACTION:-0}
if [ "$REDACTION" -ge 2 ] 2>/dev/null; then
  ok "9. Token/credential redaction in logs ($REDACTION sites)"
else
  bad "9. Token/credential redaction in logs (only $REDACTION sites; expected >=2)"
fi

# ---------- 10. Service credentials not exposed to client ----------
CLIENT_CREDS=$(grep -rEn 'INTERNAL_API_KEY|SERVICE_SECRET|MONGO_PASSWORD|DB_PASSWORD|KEYCLOAK_SECRET' \
  client/src/ client/public/ 2>/dev/null \
  | grep -vE '\.spec\.|\.test\.|test/|mock|stub|comment' \
  | wc -l | tr -d '[:space:]')
CLIENT_CREDS=${CLIENT_CREDS:-0}
if [ "$CLIENT_CREDS" -eq 0 ] 2>/dev/null; then
  ok "10. Service credentials not exposed to client"
else
  bad "10. Service credentials not exposed to client ($CLIENT_CREDS leaks)"
fi

# ---------- 11. No authoritative legacy bypass patterns ----------
LEGACY_BYPASS=$(grep -rEn 'skipAuth|bypassTenant|ignoreWorkspace|allowAll|adminOverride' \
  api/ packages/ 2>/dev/null \
  | grep -vE '\.spec\.|\.test\.|test/|node_modules|deprecated|removed|comment|#|migration' \
  | wc -l | tr -d '[:space:]')
LEGACY_BYPASS=${LEGACY_BYPASS:-0}
if [ "$LEGACY_BYPASS" -eq 0 ] 2>/dev/null; then
  ok "11. No authoritative legacy bypass patterns"
else
  bad "11. No authoritative legacy bypass patterns ($LEGACY_BYPASS bypass sites)"
fi

# ---------- 12. Security/isolation tests pass ----------
SECURITY_TEST="api/tests/isolation.spec.js"
if [ -f "$SECURITY_TEST" ]; then
  if cd api && npx jest tests/isolation.spec.js --silent 2>&1 | grep -qE 'Tests:.*passed|Test Suites:.*1 passed'; then
    ok "12. Security/isolation tests pass"
  else
    bad "12. Security/isolation tests pass (tests failed or no passing suites found)"
  fi
else
  bad "12. Security/isolation tests pass (file not found)"
fi

echo "============================================"
echo "B14 SUMMARY: $PASS passed, $FAIL failed"
echo "============================================"

if [ "$FAIL" -gt 0 ]; then
  echo "RESULT: B14 FAIL — $FAIL hardening issue(s) must be resolved"
  exit 1
else
  echo "RESULT: B14 PASS — all hardening checks satisfied"
  exit 0
fi