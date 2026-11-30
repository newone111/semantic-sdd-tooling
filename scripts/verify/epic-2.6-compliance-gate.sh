#!/bin/bash
# SPEC 2.6 v18 — Automated Compliance Gate (Behavioral + Static)
# R18-400 / C-ENF-1801: Executes real behavioral/integration tests.
# R18-401 / C-ENF-1802: Derives VERIFIED/FAILED from machine output.
# R14-601 / IC-ENF-1461: Fails if matrices contain stale entries.
# Presence-only checks are diagnostics; behavioral tests are authoritative.
# Exit 0 = PASS, Exit 1 = FAIL.
#
# SPEC_EPIC26-GATE-001 fail-closed contract:
#   C-EXEC   - a required runner's true exit status is captured and is authoritative.
#   C-REPORT - a fresh, parseable machine report with executed>0, failed=0, skipped=0
#              and full required-suite coverage is the ONLY proof of success.
#              stdout/stderr are diagnostics and never the verdict.
#   C-GATEWAY- required gateway coverage is never satisfied by file presence, and
#              CI is not an exemption; unavailable => BLOCKED/NOT_RUN + NOT_READY.
#   C-SAFETY - verification never restarts/stops/recreates/migrates a service and
#              never mutates shared state; no bypass can yield final READY.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

PASS=true
FAILURES=()

log_pass() { echo "✅ PASS: $1"; }
log_fail() {
  echo "❌ FAIL: $1";
  FAILURES+=("$1");
  PASS=false;
}
# BLOCKED/NOT_RUN is a failure state. It is never counted as a pass.
log_blocked() {
  echo "⛔ BLOCKED/NOT_RUN: $1";
  FAILURES+=("BLOCKED/NOT_RUN: $1");
  PASS=false;
}

# ─── C-REPORT: fail-closed machine-report runner ────────────────────────────
GATE_TMP="$(mktemp -d "${TMPDIR:-/tmp}/epic26-gate.XXXXXX")"
cleanup_gate_tmp() {
  # Destructive cleanup is confined to the temp dir this process created.
  case "$GATE_TMP" in
    "${TMPDIR:-/tmp}"/epic26-gate.*) rm -rf -- "$GATE_TMP" ;;
    *) : ;;
  esac
}
trap cleanup_gate_tmp EXIT

BEHAVIORAL_EXECUTED=0
GATEWAY_EXECUTED=0
GATEWAY_FAILED=0
JEST_LAST_EXECUTED=0

# jest_run <label> <report> <marker> <run-dir> <required-count> <required...> -- <cmd...>
# Returns 0 only when the command exited 0 AND the fresh machine report satisfies
# the full C-REPORT contract. Any ambiguity fails closed.
jest_run() {
  local label="$1" report="$2" marker="$3" run_dir="$4" nreq="$5"
  shift 5

  local required=() i
  for (( i = 0; i < nreq; i++ )); do
    required+=("$1")
    shift
  done
  if [ "${1:-}" != "--" ]; then
    log_fail "$label: internal error — command separator missing"
    return 1
  fi
  shift

  JEST_LAST_EXECUTED=0
  rm -f -- "$report"
  : > "$marker"

  local logfile="$GATE_TMP/${label//[^A-Za-z0-9_.-]/_}.log"
  local rc=0
  ( cd "$run_dir" && "$@" ) > "$logfile" 2>&1 || rc=$?
  echo "  ↳ $label runner exit=$rc (log: $logfile)"

  # C-EXEC: exit status is authoritative and is never discarded.
  if [ "$rc" -ne 0 ]; then
    log_fail "$label: runner exited $rc — required suite did not pass (C-EXEC)"
    return 1
  fi
  if [ ! -f "$report" ]; then
    log_fail "$label: machine report missing ($report) — stdout text is not proof (C-REPORT)"
    return 1
  fi
  if [ ! -s "$report" ]; then
    log_fail "$label: machine report is empty (C-REPORT)"
    return 1
  fi
  # A report left behind by an earlier invocation must never certify this run.
  if [ ! "$report" -nt "$marker" ]; then
    log_fail "$label: machine report is stale — not created by this invocation (C-REPORT)"
    return 1
  fi

  local parsed prc=0
  parsed=$(python3 - "$report" ${required[@]+"${required[@]}"} <<'PY' 2>&1
import json, os, sys

report = sys.argv[1]
required = [r for r in sys.argv[2:] if r]


def die(msg):
    sys.stderr.write(msg + "\n")
    sys.exit(1)


try:
    with open(report, encoding="utf-8") as fh:
        data = json.load(fh)
except Exception as exc:  # unparseable / truncated / not JSON
    die("REPORT_UNPARSEABLE: %s" % exc)
if not isinstance(data, dict):
    die("REPORT_NOT_AN_OBJECT")

errs = []

if data.get("success") is not True:
    errs.append("success=%r" % (data.get("success"),))


def count(key):
    val = data.get(key)
    if isinstance(val, bool) or not isinstance(val, int):
        errs.append("%s is not a numeric count (%r)" % (key, val))
        return None
    return val


total = count("numTotalTests")
failed = count("numFailedTests")
pending = count("numPendingTests")
todo = count("numTodoTests")
passed = count("numPassedTests")

if total is not None and total <= 0:
    errs.append("numTotalTests=%d (zero tests executed)" % total)
if failed:
    errs.append("numFailedTests=%d" % failed)
if pending:
    errs.append("numPendingTests=%d (skipped)" % pending)
if todo:
    errs.append("numTodoTests=%d (todo)" % todo)
if total is not None and passed is not None and passed != total:
    errs.append("numPassedTests(%d) != numTotalTests(%d)" % (passed, total))

results = data.get("testResults")
if not isinstance(results, list) or not results:
    errs.append("testResults missing or empty")
    results = []

names = []
for entry in results:
    if not isinstance(entry, dict):
        continue
    name = entry.get("name")
    if isinstance(name, str) and name:
        names.append((name, os.path.realpath(name)))
    for assertion in entry.get("assertionResults") or []:
        if not isinstance(assertion, dict):
            continue
        status = assertion.get("status")
        if status in ("failed", "pending", "todo", "skipped", "disabled"):
            errs.append(
                "assertion %r status=%s"
                % (assertion.get("fullName") or assertion.get("title"), status)
            )

# Required-suite coverage: matched by resolved path, falling back to basename.
# Anything unbound blocks; the gate never guesses a selector.
unbound = []
for req in required:
    req_real = os.path.realpath(req)
    req_base = os.path.basename(req)
    hit = any(
        real == req_real
        or os.path.basename(real) == req_base
        or real.endswith("/" + req_base)
        for _name, real in names
    )
    if not hit:
        unbound.append(req)
if unbound:
    errs.append("required suites not executed: %s" % ", ".join(sorted(unbound)))

if errs:
    die("; ".join(errs))

print("OK executed=%d total=%d" % (passed, total))
PY
  ) || prc=$?

  if [ "$prc" -ne 0 ]; then
    log_fail "$label: machine report rejected — $parsed (C-REPORT)"
    return 1
  fi

  case "$parsed" in
    "OK executed="*) JEST_LAST_EXECUTED="${parsed#OK executed=}" ;;
    *)
      log_fail "$label: machine validator produced unexpected output — $parsed (C-REPORT)"
      return 1
      ;;
  esac
  JEST_LAST_EXECUTED="${JEST_LAST_EXECUTED%% *}"
  return 0
}

echo "═══════════════════════════════════════════"
echo "SPEC 2.6 COMPLIANCE GATE (v18 Behavioral)"
echo "═══════════════════════════════════════════"

# ─── R14-601 / IC-ENF-1461: Matrix Truth Enforcement ────────────────────────
echo ""
echo "[IC-ENF-1461] Matrix Truth Enforcement..."
STALE_ENTRIES=0
for matrix in contracts/epic-2.6/TRACEABILITY_MATRIX.md contracts/epic-2.6/INTEGRATION_CHECK_MATRIX.md; do
  if [ -f "$matrix" ]; then
    # SPEC 2.6 v15 R15-401 / C-ENF-1501: Reject BOTH stale states AND required
    # FAIL rows. A matrix that still shows FAIL for a contract that must be
    # VERIFIED at closure means the defect was never fixed — gate MUST fail.
    STALE_COUNT=$(grep -cE '\|\s*(PENDING|PARTIAL|UNVERIFIED|UNMAPPED|SKIPPED)\s*\|' "$matrix" 2>/dev/null || true)
    FAIL_COUNT=$(grep -cE '\|\s*FAIL\s*\|' "$matrix" 2>/dev/null || true)
    TOTAL_BAD=$((STALE_COUNT + FAIL_COUNT))
    if [ "$TOTAL_BAD" -gt 0 ]; then
      log_fail "$matrix contains $STALE_COUNT stale + $FAIL_COUNT FAIL entries (C-ENF-1501)"
      STALE_ENTRIES=$((STALE_ENTRIES + TOTAL_BAD))
    fi
  else
    log_fail "Required matrix missing: $matrix"
  fi
done
if [ "$STALE_ENTRIES" -eq 0 ]; then
  log_pass "All required matrices have zero stale entries"
fi

# ─── R18-400: Behavioral Test Execution (v14 + v18) ─────────────────────────
echo ""
echo "[R18-400] Running v14 + v18 Behavioral Tests..."

# Collect all v14 test files
V14_TESTS=(
  "api/server/services/Authorization/__tests__/require_workspace_access.test.js"
  "api/server/services/__tests__/UserLifecycleService.keycloak-import.test.js"
  "api/server/routes/tenant/__tests__/members.explicit-tenant.test.js"
  "api/server/routes/tenant/__tests__/members.cascade.test.js"
  "api/server/routes/admin/__tests__/tenants.canonical-pg-actor.test.js"
)

# Collect all v18 test files
V18_TESTS=(
  "api/test/services/permissionService.v18-green.spec.js"
  "api/test/services/permissionService.v20-public-enum.spec.js"
  "api/test/services/resourceResolverRegistry.v18.spec.js"
  "api/test/services/resourceResolverRegistry.v20.spec.js"
  "api/test/services/inheritedBlockers.v18.spec.js"
  "api/server/routes/tenant/__tests__/members.v18-contract.test.js"
  "api/server/routes/tenant/__tests__/members.release-once.test.js"
  "api/server/routes/tenant/__tests__/workspaces.v18-contract.test.js"
)

ALL_TESTS=("${V14_TESTS[@]}" "${V18_TESTS[@]}")

BEHAVIORAL_PASS=true
for test_file in "${ALL_TESTS[@]}"; do
  if [ ! -f "$test_file" ]; then
    log_fail "Behavioral test missing: $test_file"
    BEHAVIORAL_PASS=false
    continue
  fi
done

if [ "$BEHAVIORAL_PASS" = true ]; then
  # Build jest arguments for all tests
  JEST_ARGS=()
  for test_file in "${ALL_TESTS[@]}"; do
    # Strip 'api/' prefix for jest path resolution
    JEST_ARGS+=("${test_file#api/}")
  done

  # Run all behavioral tests in one jest invocation through the C-REPORT runner.
  BEHAVIORAL_REPORT="$GATE_TMP/behavioral-report.json"
  BEHAVIORAL_MARKER="$GATE_TMP/behavioral.marker"
  REQUIRED_ABS=()
  for test_file in "${ALL_TESTS[@]}"; do
    REQUIRED_ABS+=("$REPO_ROOT/$test_file")
  done

  # C-ENF-1802: VERIFIED/FAILED is derived only from exit status + machine report.
  if jest_run "behavioral" "$BEHAVIORAL_REPORT" "$BEHAVIORAL_MARKER" "$REPO_ROOT/api" \
      "${#REQUIRED_ABS[@]}" "${REQUIRED_ABS[@]}" -- \
      npx jest "${JEST_ARGS[@]}" --no-coverage --silent \
      --json --outputFile="$BEHAVIORAL_REPORT"; then
    BEHAVIORAL_EXECUTED="$JEST_LAST_EXECUTED"
    log_pass "All v14+v18 behavioral tests passed ($BEHAVIORAL_EXECUTED tests) [C-ENF-1802 VERIFIED]"
  else
    BEHAVIORAL_PASS=false
  fi
else
  log_fail "Cannot run behavioral tests — missing test files"
fi

# ─── Gateway Contract Tests (R18-300 / C-API-1801/1802) ─────────────────────
# C-SAFETY: this gate NEVER restarts, stops, recreates, migrates or otherwise
# mutates a service. The behavioural phase trips LibreChat's in-memory login
# limiter (429 on /oauth/logout, P9); that order-dependence is an environment
# isolation requirement, not something verification may paper over by bouncing
# a live container. Isolate the runtime or fail closed.
#
# C-GATEWAY: required B3 coverage is never satisfied by a file existing, and CI
# is explicitly NOT an exemption. Unavailable => BLOCKED/NOT_RUN => NOT_READY.
echo ""
echo "[R18-300] Running v18 Gateway Contract Tests..."
GW_SPEC="e2e/gateway/nginx-integration.v18.spec.js"
GW_URL="${GATEWAY_TEST_URL:-http://localhost:3080}"
if [ ! -f "$GW_SPEC" ]; then
  log_fail "Gateway contract test file missing: $GW_SPEC"
  GATEWAY_FAILED=1
elif [ -n "${CI:-}" ]; then
  log_blocked "Gateway contract tests not run — CI is not an exemption for required B3 gateway coverage [C-GATEWAY]"
  GATEWAY_FAILED=1
elif ! curl -sf --max-time 3 "$GW_URL/api/health" >/dev/null 2>&1; then
  log_blocked "Gateway contract tests not run — gateway unreachable at $GW_URL; file presence is not proof [C-GATEWAY]"
  GATEWAY_FAILED=1
else
  GW_REPORT="$GATE_TMP/gateway-report.json"
  GW_MARKER="$GATE_TMP/gateway.marker"
  if jest_run "gateway" "$GW_REPORT" "$GW_MARKER" "$REPO_ROOT" 1 "$REPO_ROOT/$GW_SPEC" -- \
      env GATEWAY_TEST_URL="$GW_URL" \
      npx jest "$GW_SPEC" --no-coverage --silent --testTimeout=20000 \
      --json --outputFile="$GW_REPORT"; then
    GATEWAY_EXECUTED="$JEST_LAST_EXECUTED"
    log_pass "Gateway contract tests passed ($GATEWAY_EXECUTED proofs) [C-API-1801/1802 VERIFIED]"
  else
    GATEWAY_FAILED=1
  fi
fi

# ─── Static Checks (diagnostics only — not authoritative) ───────────────────
echo ""
echo "[Static] Diagnostic Checks (non-authoritative)..."

# C-SEC-1401: No committed active Keycloak secret
SECRET_VALUE="${KEYCLOAK_ADMIN_CLIENT_SECRET:-}"
if [ -n "$SECRET_VALUE" ]; then
  COMMITTED_SECRETS=$(git grep -l "$SECRET_VALUE" 2>/dev/null | wc -l || true)
  if [ "$COMMITTED_SECRETS" -gt 0 ]; then
    log_fail "Active Keycloak secret found in $COMMITTED_SECRETS tracked file(s)"
  else
    log_pass "No committed active Keycloak secret (static scan)"
  fi
else
  echo "  ⚠️  KEYCLOAK_ADMIN_CLIENT_SECRET not set — skipping committed-secret scan"
fi

# C-PROV-1401: No duplicate Keycloak adapters
DUPLICATE_ADAPTERS=$(grep -rln "keycloakAdmin\|KeycloakAdapter" \
  api/server/services/Identity/ api/services/identity/ 2>/dev/null \
  | grep -v node_modules \
  | grep -v "keycloakAdminAdapter.js" \
  | grep -v "keycloakAdapter.js" \
  | wc -l || true)
if [ "$DUPLICATE_ADAPTERS" -gt 0 ]; then
  log_fail "Duplicate active Keycloak adapters found ($DUPLICATE_ADAPTERS files)"
else
  log_pass "No duplicate Keycloak adapters in legacy paths (static scan)"
fi

# Forbidden patterns: Mongo authorization authority in authz service
# Exclude comment lines (lines starting with // or *) to avoid false positives
MONGO_AUTHZ=$(grep -v '^\s*//' api/services/authorizationService.js 2>/dev/null \
  | grep -v '^\s*\*' 2>/dev/null \
  | grep -c 'require.*db/models\|createModels\|mongoose' 2>/dev/null || true)
if [ "$MONGO_AUTHZ" -gt 0 ]; then
  log_fail "MongoDB imports found in authorizationService.js ($MONGO_AUTHZ occurrences)"
else
  log_pass "No MongoDB imports in authorizationService.js (static scan)"
fi

# Generic workspace ID fallback check — only flag actual assignments, not comments
# Pattern: req.params.id used as workspaceId source (not resourceId or tenantId)
GENERIC_WS_FALLBACK=$(grep -v '^\s*//' api/services/authorizationService.js 2>/dev/null \
  | grep -v '^\s*\*' 2>/dev/null \
  | grep -E 'workspaceId\s*=.*req\.params\.id|req\.params\.id.*\|\|.*workspaceId' 2>/dev/null \
  | wc -l || true)
if [ "$GENERIC_WS_FALLBACK" -gt 0 ]; then
  log_fail "Generic req.params.id workspace fallback detected ($GENERIC_WS_FALLBACK occurrences)"
else
  log_pass "No generic workspace ID fallback in authorizationService.js (static scan)"
fi

# ─── R18-300 / AC-1825: Gateway-Down FAIL Check (P10-v18) ─────────────────────
# If GATEWAY_TEST_URL is explicitly set but unreachable, the gate MUST fail.
# This proves the gate does not silently pass when the gateway is absent.
if [ -n "${GATEWAY_TEST_URL:-}" ]; then
  echo ""
  echo "[P10-v18] Checking gateway reachability at $GATEWAY_TEST_URL ..."
  if ! curl -sf --max-time 5 "$GATEWAY_TEST_URL/health" >/dev/null 2>&1; then
    log_fail "P10-v18: Gateway unreachable at $GATEWAY_TEST_URL (AC-1825)"
  else
    log_pass "P10-v18: Gateway reachable at $GATEWAY_TEST_URL"
  fi
fi

# ─── C-ENF-1805: Gate Mutation Self-Tests ─────────────────────────────────────
# Proves the gate logic itself is sound by verifying it would reject known-bad
# states. These are meta-checks on the gate's own output variables.
echo ""
echo "[C-ENF-1805] Gate Mutation Self-Tests..."

# Self-test 1: Zero-tests rejection — a verified pass requires executed > 0
if [ "$BEHAVIORAL_PASS" = true ] && [ "${BEHAVIORAL_EXECUTED:-0}" -eq 0 ]; then
  log_fail "C-ENF-1805-ST1: Gate passed with zero machine-reported behavioral tests"
else
  log_pass "C-ENF-1805-ST1: Non-zero machine-reported test count verified (${BEHAVIORAL_EXECUTED:-0} tests)"
fi

# Self-test 2: Failed-test rejection — failed behavioural phase must imply FAIL
if [ "$BEHAVIORAL_PASS" = false ] && [ "$PASS" = true ]; then
  log_fail "C-ENF-1805-ST2: Gate passed despite failed behavioral tests"
else
  log_pass "C-ENF-1805-ST2: Failed-test rejection logic verified"
fi

# Self-test 3: Stale matrix rejection — if STALE_ENTRIES > 0, PASS must be false
if [ "${STALE_ENTRIES:-0}" -gt 0 ] && [ "$PASS" = true ]; then
  log_fail "C-ENF-1805-ST3: Gate passed despite stale matrix entries"
else
  log_pass "C-ENF-1805-ST3: Stale-matrix rejection logic verified"
fi

# Self-test 4: Gateway failure rejection — failed/blocked gateway must imply FAIL
if [ "${GATEWAY_FAILED:-0}" -eq 1 ] && [ "$PASS" = true ]; then
  log_fail "C-ENF-1805-ST4: Gate passed despite gateway test failure or NOT_RUN"
else
  log_pass "C-ENF-1805-ST4: Gateway-failure/NOT_RUN rejection logic verified"
fi

# ─── C-ENF-1801/1805: Wave 4 gate self-test / falsification harness ──────────
# R27-600: execute the executable-binding self-test harness (REQ-26-018 / AC-27-018).
# Proves the gate is genuinely falsifiable and not presence-only. Fail-closed.
SELFTEST="$REPO_ROOT/scripts/verify/tests/v26_2_gate_selftest.sh"
if [ "${GATE_SKIP_SELFTEST:-0}" = "1" ]; then
  # C-SAFETY / GQ-12: the bypass may exist only inside a fixture subprocess to
  # avoid nested self-tests. Any run that could be offered as acceptance with
  # the mandatory self-test bypassed is itself a hard failure.
  log_fail "Gate self-test bypassed via GATE_SKIP_SELFTEST=1 — not an acceptance mode (C-ENF-1801)"
else
  echo ""
  echo "[R27-600] Executable Gate Self-Test / Falsification Harness..."
  if [ -f "$SELFTEST" ]; then
    bash "$SELFTEST" >/dev/null 2>&1 && ST_RC=0 || ST_RC=$?
    # Prefer the machine JUNIT report; fall back to stdout counting.
    ST_JUNIT="$REPO_ROOT/.evidence/epic-2.6/v27/R27-600/gate-selftest-junit.xml"
    ST_CASES=0; ST_FAILS=0
    if [ -f "$ST_JUNIT" ]; then
      ST_CASES=$(grep -o 'tests="[0-9]*"' "$ST_JUNIT" | head -1 | grep -o '[0-9]*' | head -1)
      ST_FAILS=$(grep -o 'failures="[0-9]*"' "$ST_JUNIT" | head -1 | grep -o '[0-9]*' | head -1)
    fi
    [ -z "$ST_CASES" ] && ST_CASES=0
    [ -z "$ST_FAILS" ] && ST_FAILS=0
    if [ "$ST_RC" -eq 0 ] && [ "$ST_CASES" -gt 0 ] && [ "$ST_FAILS" -eq 0 ]; then
      log_pass "Gate self-test harness passed ($ST_CASES cases) [C-ENF-1805 VERIFIED]"
    else
      log_fail "Gate self-test harness failed ($ST_FAILS/$ST_CASES cases failed, exit=$ST_RC)"
    fi
  else
    log_fail "Gate self-test harness missing: scripts/verify/tests/v26_2_gate_selftest.sh (C-ENF-1801)"
  fi
fi

# ─── Summary ─────────────────────────────────────────────────────────────────
echo ""
echo "═══════════════════════════════════════════"
if [ "$PASS" = true ]; then
  echo "🎉 SPEC 2.6 COMPLIANCE GATE v18 PASSED"
  echo "All behavioral tests executed and passed."
  echo "Machine-derived verdict: VERIFIED [C-ENF-1802]"
  echo "Matrix truth enforced. Static diagnostics clean."
  echo "FINAL_VERDICT=READY"
  exit 0
else
  echo "🛑 SPEC 2.6 COMPLIANCE GATE v18 FAILED"
  echo ""
  echo "Failures:"
  for f in "${FAILURES[@]}"; do
    echo "  - $f"
  done
  echo ""
  echo "Fix the issues above before merging."
  echo "FINAL_VERDICT=NOT_READY"
  exit 1
fi