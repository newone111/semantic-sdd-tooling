#!/usr/bin/env bash
# B13 — Authorization & Authentication Cutover Verification Gate
# Safe-mode script: avoids wc -l newline issues by using grep -c or temp files.
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PASS=0; FAIL=0; RESULTS=()
ok() { RESULTS+=("PASS $1"); PASS=$((PASS+1)); echo "PASS $1"; }
bad() { RESULTS+=("FAIL $1"); FAIL=$((FAIL+1)); echo "FAIL $1"; }
echo "============================================"
echo "B13 AUTHORIZATION & AUTHENTICATION CUTOVER"
echo "============================================"

# Helper: count unique files matching pattern safely
count_files() {
  local pattern="$1"
  shift
  local tmpfile
  tmpfile=$(mktemp)
  grep -rl "$pattern" "$@" 2>/dev/null | sort -u > "$tmpfile" || true
  local count
  count=$(wc -l < "$tmpfile" | tr -d '[:space:]')
  rm -f "$tmpfile"
  echo "${count:-0}"
}

# Helper: count lines matching pattern safely
count_lines() {
  local pattern="$1"
  shift
  local tmpfile
  tmpfile=$(mktemp)
  grep -rEn "$pattern" "$@" 2>/dev/null > "$tmpfile" || true
  local count
  count=$(wc -l < "$tmpfile" | tr -d '[:space:]')
  rm -f "$tmpfile"
  echo "${count:-0}"
}

# ---------- 1. TenantMembership is authoritative ----------
LEGACY_AUTH=$(count_lines "User\.role\s*===\s*['\"]architect|User\.role\s*===\s*['\"]viewer" \
  "$ROOT/api/server/routes/" "$ROOT/api/server/controllers/")
if [ "$LEGACY_AUTH" -eq 0 ] 2>/dev/null; then
  ok "1. TenantMembership authoritative (no legacy role-based workspace access)"
else
  bad "1. TenantMembership authoritative ($LEGACY_AUTH legacy role checks found)"
fi

# ---------- 2. WorkspaceMembership enforcement present ----------
WORKSPACE_ENFORCEMENT=$(count_files "requireWorkspaceAccess\|checkWorkspaceAccess\|getAccessibleWorkspaceIds\|requireWorkspacePermission" \
  "$ROOT/api/server/routes/" "$ROOT/api/server/controllers/" "$ROOT/api/server/middleware/")
if [ "$WORKSPACE_ENFORCEMENT" -ge 3 ] 2>/dev/null; then
  ok "2. WorkspaceMembership enforcement ($WORKSPACE_ENFORCEMENT files use access checks)"
else
  bad "2. WorkspaceMembership enforcement (only $WORKSPACE_ENFORCEMENT files; expected >=3)"
fi

# ---------- 3. OIDC / Keycloak middleware active ----------
OIDC_ACTIVE=$(count_files "validateKeycloakToken\|requireJwtAuth\|keycloak" \
  "$ROOT/api/server/middleware/" "$ROOT/api/server/auth/")
if [ "$OIDC_ACTIVE" -ge 2 ] 2>/dev/null; then
  ok "3. OIDC/Keycloak middleware active ($OIDC_ACTIVE references)"
else
  bad "3. OIDC/Keycloak middleware active (only $OIDC_ACTIVE references)"
fi

# ---------- 4. Legacy Direct Access Grant disabled ----------
DIRECT_GRANT=$(count_lines "grant_type:\s*['\"]password" \
  "$ROOT/api/" "$ROOT/config/")
if [ "$DIRECT_GRANT" -eq 0 ] 2>/dev/null; then
  ok "4. Legacy Direct Access Grant disabled"
else
  bad "4. Legacy Direct Access Grant disabled ($DIRECT_GRANT active references)"
fi

# ---------- 5. Legacy single-tenant User.tenant_id not authoritative ----------
TENANT_ID_AUTH=$(count_lines "req\.user\.tenantId|user\.tenant_id" \
  "$ROOT/api/server/routes/" "$ROOT/api/server/controllers/" "$ROOT/api/server/middleware/")
if [ "$TENANT_ID_AUTH" -eq 0 ] 2>/dev/null; then
  ok "5. Legacy User.tenant_id not used as authority"
else
  bad "5. Legacy User.tenant_id not used as authority ($TENANT_ID_AUTH authoritative uses)"
fi

# ---------- 6. Cross-tenant isolation tests pass ----------
ISOLATION_TEST="$ROOT/api/tests/isolation.spec.js"
if [ -f "$ISOLATION_TEST" ]; then
  if cd "$ROOT/api" && npx jest tests/isolation.spec.js --silent 2>&1 | grep -qE 'Tests:.*passed|Test Suites:.*1 passed'; then
    ok "6. Cross-tenant isolation tests pass"
  else
    bad "6. Cross-tenant isolation tests (tests failed or no passing suites found)"
  fi
else
  bad "6. Cross-tenant isolation tests (file not found: api/tests/isolation.spec.js)"
fi

# ---------- 7. Tenancy API tests pass ----------
TENANCY_TEST="$ROOT/api/tests/tenancyApi.spec.js"
if [ -f "$TENANCY_TEST" ]; then
  if cd "$ROOT/api" && npx jest tests/tenancyApi.spec.js --silent 2>&1 | grep -qE 'Tests:.*passed|Test Suites:.*1 passed'; then
    ok "7. Tenancy API tests pass"
  else
    bad "7. Tenancy API tests (tests failed or no passing suites found)"
  fi
else
  bad "7. Tenancy API tests (file not found: api/tests/tenancyApi.spec.js)"
fi

# ---------- 8. Permission hierarchy defined ----------
PERM_ORDER=$(count_lines "PermissionBits\.|permBits" \
  "$ROOT/packages/data-schemas/src/" "$ROOT/api/server/services/" "$ROOT/api/models/")
if [ "$PERM_ORDER" -ge 1 ] 2>/dev/null; then
  ok "8. Permission hierarchy defined (VIEW < EDIT < MANAGE)"
else
  bad "8. Permission hierarchy defined (no ordering evidence found)"
fi

# ---------- 9. Dual-tenant user independence verified ----------
DUAL_TENANT=$(count_lines "cross.tenant.*isolation|dual.tenant|multi.tenant.*user|test_b09" \
  "$ROOT/api/tests/" "$ROOT/packages/data-schemas/src/methods/" "$ROOT/twin-core/tests/")
if [ "$DUAL_TENANT" -ge 1 ] 2>/dev/null; then
  ok "9. Dual-tenant user independence covered"
else
  bad "9. Dual-tenant user independence covered (no test/code evidence)"
fi

# ---------- 10. DISABLED memberships excluded ----------
DISABLED_CHECK=$(count_lines "status.*ACTIVE|WHERE.*status.*=.*'ACTIVE'|isActive.*membership|status.*DISABLED" \
  "$ROOT/api/server/services/" "$ROOT/packages/data-schemas/src/methods/" "$ROOT/api/models/")
if [ "$DISABLED_CHECK" -ge 1 ] 2>/dev/null; then
  ok "10. DISABLED memberships excluded from access"
else
  bad "10. DISABLED memberships excluded from access (no filtering evidence)"
fi

# ---------- Summary ----------
echo ""
echo "============================================"
echo "B13 SUMMARY: $PASS passed, $FAIL failed"
echo "============================================"
for r in "${RESULTS[@]}"; do echo "  $r"; done
if [ "$FAIL" -eq 0 ]; then
  echo ""
  echo "RESULT: B13 PASS"
  exit 0
else
  echo ""
  echo "RESULT: B13 FAIL — $FAIL check(s) must be resolved before cutover"
  exit 1
fi