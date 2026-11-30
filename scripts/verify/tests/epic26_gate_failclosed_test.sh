#!/usr/bin/env bash
# SPEC_EPIC26-GATE-001 / T-120 — Direct real-gate falsification.
#
# Exercises the ACTUAL gate script (a copy of it, run in a mktemp-owned isolated
# fixture tree) rather than a re-implemented guard_decision simulation. npx/curl/
# docker are PATH spies inside the fixture; no live service, container, database
# or shared system is contacted or mutated. Docker is only ever a spy, and GQ-08
# proves the gate never invokes it.
#
# Emits TAP; exits nonzero on any mismatch.
set -uo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SELF_DIR/../../.." && pwd)"
# GATE_UNDER_TEST allows the same fixtures to be pointed at a pinned historical
# gate (e.g. to capture RED evidence against the pre-fix blob) without editing
# this harness. Defaults to the live working-tree gate.
GATE_SRC="${GATE_UNDER_TEST:-$REPO_ROOT/scripts/verify/epic-2.6-compliance-gate.sh}"
ORIG_PATH="$PATH"

if [ ! -f "$GATE_SRC" ]; then
  echo "Bail out! gate under test not found: $GATE_SRC"
  exit 2
fi

FIXTURE_BASE="${TMPDIR:-/tmp}"
FX="$(mktemp -d "$FIXTURE_BASE/epic26-gate-fixture.XXXXXX")"
cleanup() {
  case "$FX" in
    "$FIXTURE_BASE"/epic26-gate-fixture.*) rm -rf -- "$FX" ;;
    *) : ;;
  esac
}
trap cleanup EXIT

# ─── Required test files (must match the gate's declared lists) ──────────────
REQUIRED_TESTS=(
  "api/server/services/Authorization/__tests__/require_workspace_access.test.js"
  "api/server/services/__tests__/UserLifecycleService.keycloak-import.test.js"
  "api/server/routes/tenant/__tests__/members.explicit-tenant.test.js"
  "api/server/routes/tenant/__tests__/members.cascade.test.js"
  "api/server/routes/admin/__tests__/tenants.canonical-pg-actor.test.js"
  "api/test/services/permissionService.v18-green.spec.js"
  "api/test/services/permissionService.v20-public-enum.spec.js"
  "api/test/services/resourceResolverRegistry.v18.spec.js"
  "api/test/services/resourceResolverRegistry.v20.spec.js"
  "api/test/services/inheritedBlockers.v18.spec.js"
  "api/server/routes/tenant/__tests__/members.v18-contract.test.js"
  "api/server/routes/tenant/__tests__/members.release-once.test.js"
  "api/server/routes/tenant/__tests__/workspaces.v18-contract.test.js"
)
GW_SPEC_REL="e2e/gateway/nginx-integration.v18.spec.js"

# ─── Fixture construction ───────────────────────────────────────────────────
mkdir -p "$FX/scripts/verify/tests" "$FX/bin" "$FX/.fixture" \
         "$FX/contracts/epic-2.6" "$FX/api" "$FX/e2e/gateway"
cp "$GATE_SRC" "$FX/scripts/verify/epic-2.6-compliance-gate.sh"
chmod +x "$FX/scripts/verify/epic-2.6-compliance-gate.sh"

for t in "${REQUIRED_TESTS[@]}"; do
  mkdir -p "$FX/$(dirname "$t")"
  printf '// fixture placeholder\n' > "$FX/$t"
done
printf '// fixture placeholder\n' > "$FX/$GW_SPEC_REL"

# Matrices with zero stale/FAIL rows (clean-valid baseline).
write_clean_matrices() {
  for m in TRACEABILITY_MATRIX INTEGRATION_CHECK_MATRIX; do
    cat > "$FX/contracts/epic-2.6/$m.md" <<'MD'
| Contract | Status |
|---|---|
| C-ENF-1801 | VERIFIED |
| C-API-1801 | VERIFIED |
MD
  done
}
write_clean_matrices

# Mandatory self-test stub: exits 0 and emits machine JUnit with cases>0, fails=0.
cat > "$FX/scripts/verify/tests/v26_2_gate_selftest.sh" <<'STUB'
#!/usr/bin/env bash
set -eu
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
d="$root/.evidence/epic-2.6/v27/R27-600"
mkdir -p "$d"
cat > "$d/gate-selftest-junit.xml" <<'XML'
<?xml version="1.0" encoding="UTF-8"?>
<testsuites tests="5" failures="0">
  <testsuite name="fixture-selftest" tests="5" failures="0"></testsuite>
</testsuites>
XML
exit 0
STUB
chmod +x "$FX/scripts/verify/tests/v26_2_gate_selftest.sh"

# Jest report generator used by the npx spy.
cat > "$FX/.fixture/mkreport.py" <<'PY'
import json
import sys

path, mode = sys.argv[1], sys.argv[2]
suites = list(sys.argv[3:])
PER = 2

if mode == "missing_suite" and suites:
    suites = suites[:-1]

total = len(suites) * PER
failed = pending = todo = 0
success = True
counts_as_string = False

if mode == "zero":
    suites = []
    total = 0
elif mode == "failed":
    failed = PER
    success = False
elif mode == "pending":
    pending = PER
elif mode == "todo":
    todo = PER
elif mode == "success_false":
    success = False
elif mode == "corrupt_counts":
    counts_as_string = True

passed = total - failed - pending - todo


def c(value):
    return str(value) if counts_as_string else value


results = []
for suite in suites:
    assertions = []
    for i in range(PER):
        if mode == "failed" and i == 0:
            status = "failed"
        elif mode == "pending" and i == 0:
            status = "pending"
        elif mode == "todo" and i == 0:
            status = "todo"
        else:
            status = "passed"
        assertions.append({
            "title": "assertion-%d" % i,
            "fullName": "%s assertion-%d" % (suite, i),
            "status": status,
        })
    results.append({
        "name": suite,
        "status": "failed" if mode == "failed" else "passed",
        "assertionResults": assertions,
    })

data = {
    "success": success,
    "numTotalTests": c(total),
    "numPassedTests": c(passed),
    "numFailedTests": c(failed),
    "numPendingTests": c(pending),
    "numTodoTests": c(todo),
    "numTotalTestSuites": c(len(suites)),
    "testResults": results,
}

# A run without --outputFile produces no report at all, exactly like real jest.
if path and path != "/dev/null":
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)

# Real jest also prints a human-readable summary. The pre-fix gate derived its
# verdict from THIS text, so the spy reproduces it faithfully — that is the
# surface the RED evidence targets.
parts = []
if failed:
    parts.append("%d failed" % failed)
if pending:
    parts.append("%d skipped" % pending)
if todo:
    parts.append("%d todo" % todo)
parts.append("%d passed" % passed)
parts.append("%d total" % total)
print("Tests:       " + ", ".join(parts))
print("Test Suites: %d passed, %d total" % (len(suites), len(suites)))
PY

# npx spy — models jest process/result states.
cat > "$FX/bin/npx" <<'SPY'
#!/usr/bin/env bash
set -u
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fx="$(cd "$here/.." && pwd)"

report=""
suites=()
for arg in "$@"; do
  case "$arg" in
    --outputFile=*) report="${arg#--outputFile=}" ;;
    --*) : ;;
    jest) : ;;
    *) suites+=("$(cd "$(dirname "$arg")" 2>/dev/null && pwd)/$(basename "$arg")") ;;
  esac
done

if [ "$(basename "$PWD")" = "api" ]; then
  mode="${SPY_RESULT_BEHAVIORAL:-pass}"
else
  mode="${SPY_RESULT_GATEWAY:-pass}"
fi

write() { python3 "$fx/.fixture/mkreport.py" "$1" "$2" "${suites[@]}"; }

case "$mode" in
  pass)          write "$report" pass ;;
  pass_exit1)    write "$report" pass; exit 1 ;;
  no_report)     exit 0 ;;
  bad_json)      printf 'this is not json {{{' > "$report" ;;
  stale)         write "$report" pass; touch -t 200001010000 "$report" 2>/dev/null || true ;;
  zero)          write "$report" zero ;;
  failed)        write "$report" failed ;;
  pending)       write "$report" pending ;;
  todo)          write "$report" todo ;;
  missing_suite) write "$report" missing_suite ;;
  corrupt_counts) write "$report" corrupt_counts ;;
  success_false) write "$report" success_false ;;
  crash)         echo "Cannot find module 'jest-environment-node'" >&2; exit 1 ;;
  *)             echo "spy: unknown mode '$mode'" >&2; exit 2 ;;
esac
exit 0
SPY
chmod +x "$FX/bin/npx"

cat > "$FX/bin/curl" <<'SPY'
#!/usr/bin/env bash
# Gateway health probe spy. Never contacts a network.
case "${SPY_GATEWAY:-up}" in
  up) exit 0 ;;
  *) exit 7 ;;
esac
SPY
chmod +x "$FX/bin/curl"

cat > "$FX/bin/docker" <<'SPY'
#!/usr/bin/env bash
# Records any invocation. The gate under test must never call this.
printf 'docker %s\n' "$*" >> "${SPY_DOCKER_LOG:-/dev/null}"
exit 0
SPY
chmod +x "$FX/bin/docker"

# ─── Runners / assertions ───────────────────────────────────────────────────
RC=0
OUT="$FX/.fixture/out.log"

# Defaults; each case overrides what it needs.
reset_case() {
  SPY_BEHAVIORAL="pass"
  SPY_GATEWAY_RESULT="pass"
  SPY_GATEWAY_STATE="up"
  SPY_CI=""
  SPY_SKIP_SELFTEST=""
  write_clean_matrices
  : > "$FX/.fixture/docker.log"
}

gate_run() {
  RC=0
  env PATH="$FX/bin:$ORIG_PATH" \
      SPY_RESULT_BEHAVIORAL="$SPY_BEHAVIORAL" \
      SPY_RESULT_GATEWAY="$SPY_GATEWAY_RESULT" \
      SPY_GATEWAY="$SPY_GATEWAY_STATE" \
      SPY_DOCKER_LOG="$FX/.fixture/docker.log" \
      CI="$SPY_CI" \
      GATE_SKIP_SELFTEST="$SPY_SKIP_SELFTEST" \
      bash "$FX/scripts/verify/epic-2.6-compliance-gate.sh" > "$OUT" 2>&1 || RC=$?
}

TAP=0
FAILED=0

# expect <desc> <zero|nonzero> <verdict> [required-output-pattern]
expect() {
  local desc="$1" rcmode="$2" verdict="$3" pattern="${4:-}"
  TAP=$((TAP + 1))
  gate_run

  local ok=1 why=""
  case "$rcmode" in
    zero) [ "$RC" -eq 0 ] || { ok=0; why="exit=$RC (wanted 0)"; } ;;
    nonzero) [ "$RC" -ne 0 ] || { ok=0; why="exit=0 (wanted nonzero)"; } ;;
  esac
  if [ "$ok" -eq 1 ]; then
    if ! grep -q "^FINAL_VERDICT=$verdict$" "$OUT"; then
      ok=0
      why="verdict '$(grep -o 'FINAL_VERDICT=.*' "$OUT" | tail -1)' wanted $verdict"
    fi
  fi
  if [ "$ok" -eq 1 ] && [ -n "$pattern" ]; then
    grep -q -- "$pattern" "$OUT" || { ok=0; why="missing evidence: '$pattern'"; }
  fi

  if [ "$ok" -eq 1 ]; then
    echo "ok $TAP - $desc"
  else
    echo "not ok $TAP - $desc"
    echo "  # $why"
    echo "  # ---------------- gate output (tail) ----------------"
    tail -n 14 "$OUT" | sed 's/^/  # /'
    echo "  # ---------------------------------------------------"
    FAILED=$((FAILED + 1))
  fi
}

# expect_no_docker <desc>
expect_no_docker() {
  local desc="$1"
  TAP=$((TAP + 1))
  local n
  n=$(wc -l < "$FX/.fixture/docker.log" 2>/dev/null || echo 0)
  n=${n//[[:space:]]/}
  if [ "${n:-0}" -eq 0 ]; then
    echo "ok $TAP - $desc"
  else
    echo "not ok $TAP - $desc"
    echo "  # gate invoked docker $n time(s):"
    sed 's/^/  #   /' "$FX/.fixture/docker.log"
    FAILED=$((FAILED + 1))
  fi
}

echo "TAP version 13"
echo "# Real-gate fail-closed falsification — gate under test:"
echo "#   $GATE_SRC"
echo "#   blob $(git -C "$REPO_ROOT" hash-object "$GATE_SRC" 2>/dev/null || echo n/a)"
echo "# Fixture root: $FX"
echo "1..21"

# ─── GQ-01: nonzero behavioural runner whose output has no 'failed' summary ──
reset_case
SPY_BEHAVIORAL="pass_exit1"
SPY_CI="true"   # isolate attribution: gateway must not colour this case
expect "GQ-01 behavioral jest exits 1 with an all-passing report -> NOT_READY" \
  nonzero NOT_READY "behavioral: runner exited 1"

# ─── GQ-02: exit 0 but report absent / malformed ────────────────────────────
reset_case
SPY_BEHAVIORAL="no_report"
SPY_CI="true"
expect "GQ-02a exit 0 with no machine report -> NOT_READY" \
  nonzero NOT_READY "machine report missing"

reset_case
SPY_BEHAVIORAL="bad_json"
SPY_CI="true"
expect "GQ-02b exit 0 with unparseable report -> NOT_READY" \
  nonzero NOT_READY "REPORT_UNPARSEABLE"

# ─── GQ-03: zero tests executed / required suites absent ────────────────────
reset_case
SPY_BEHAVIORAL="zero"
SPY_CI="true"
expect "GQ-03 exit 0 with numTotalTests=0 -> NOT_READY" \
  nonzero NOT_READY "zero tests executed"

reset_case
SPY_BEHAVIORAL="missing_suite"
SPY_CI="true"
expect "GQ-03b required suite missing from report -> NOT_READY" \
  nonzero NOT_READY "required suites not executed"

# ─── GQ-04: failed / pending / todo mandatory assertions ────────────────────
reset_case
SPY_BEHAVIORAL="failed"
SPY_CI="true"
expect "GQ-04a report says failed tests (runner exit 0) -> NOT_READY" \
  nonzero NOT_READY "numFailedTests=2"

reset_case
SPY_BEHAVIORAL="pending"
SPY_CI="true"
expect "GQ-04b report says pending/skipped assertions -> NOT_READY" \
  nonzero NOT_READY "skipped"

reset_case
SPY_BEHAVIORAL="todo"
SPY_CI="true"
expect "GQ-04c report says todo assertions -> NOT_READY" \
  nonzero NOT_READY "todo"

# ─── GQ-05: gateway missing, CI=true, spec file present ─────────────────────
reset_case
SPY_GATEWAY_STATE="down"
SPY_CI="true"
expect "GQ-05 CI=true + gateway absent + spec file present -> BLOCKED/NOT_RUN, never STATIC-OK" \
  nonzero NOT_READY "BLOCKED/NOT_RUN"

TAP=$((TAP + 1))
if grep -qi "STATIC-OK" "$OUT"; then
  echo "not ok $TAP - GQ-05 file presence never produces a STATIC-OK pass"
  grep -i "STATIC-OK" "$OUT" | sed 's/^/  # /'
  FAILED=$((FAILED + 1))
else
  echo "ok $TAP - GQ-05 file presence never produces a STATIC-OK pass"
fi

# ─── GQ-06: gateway jest nonzero with no recognised summary ─────────────────
reset_case
SPY_GATEWAY_RESULT="crash"
expect "GQ-06 gateway runner nonzero without summary -> NOT_READY" \
  nonzero NOT_READY "gateway: runner exited 1"

# ─── GQ-07: gateway report stale / incomplete ───────────────────────────────
reset_case
SPY_GATEWAY_RESULT="stale"
expect "GQ-07a gateway report predates this invocation -> NOT_READY" \
  nonzero NOT_READY "stale"

reset_case
SPY_GATEWAY_RESULT="missing_suite"
expect "GQ-07b gateway required suite absent from report -> NOT_READY" \
  nonzero NOT_READY "required suites not executed"

# ─── GQ-08: no service mutation ─────────────────────────────────────────────
reset_case
SPY_BEHAVIORAL="pass"
SPY_GATEWAY_RESULT="pass"
expect "GQ-08 clean run is READY (precondition for the mutation check)" \
  zero READY
expect_no_docker "GQ-08 docker is never invoked (no restart/stop/recreate)"

# ─── GQ-09: corrupted counts / success field ────────────────────────────────
reset_case
SPY_BEHAVIORAL="corrupt_counts"
SPY_CI="true"
expect "GQ-09a non-numeric report counts -> NOT_READY" \
  nonzero NOT_READY "is not a numeric count"

reset_case
SPY_BEHAVIORAL="success_false"
SPY_CI="true"
expect "GQ-09b report success=false -> NOT_READY" \
  nonzero NOT_READY "success=False"

# ─── GQ-10: clean valid counter-test (gate must not be always-failing) ──────
reset_case
SPY_BEHAVIORAL="pass"
SPY_GATEWAY_RESULT="pass"
SPY_GATEWAY_STATE="up"
expect "GQ-10 valid complete reports + reachable gateway + passing selftest -> READY" \
  zero READY "FINAL_VERDICT=READY"

# ─── GQ-11: matrix carries a required FAIL row ──────────────────────────────
reset_case
SPY_CI="true"
cat > "$FX/contracts/epic-2.6/TRACEABILITY_MATRIX.md" <<'MD'
| Contract | Status |
|---|---|
| C-ENF-1801 | FAIL |
MD
expect "GQ-11 required FAIL row in matrix -> NOT_READY" \
  nonzero NOT_READY "contains"

# ─── GQ-12: selftest bypass cannot be an acceptance mode ────────────────────
reset_case
SPY_BEHAVIORAL="pass"
SPY_GATEWAY_RESULT="pass"
SPY_SKIP_SELFTEST="1"
expect "GQ-12 GATE_SKIP_SELFTEST=1 is rejected as an acceptance mode" \
  nonzero NOT_READY "not an acceptance mode"

# ─── Drift guard: fixture list must match the gate's declared lists ─────────
TAP=$((TAP + 1))
DRIFT=0
for t in "${REQUIRED_TESTS[@]}"; do
  grep -q "\"$t\"" "$GATE_SRC" || { echo "  # fixture test not declared by gate: $t"; DRIFT=1; }
done
grep -q "\"$GW_SPEC_REL\"" "$GATE_SRC" || { echo "  # gateway spec not declared by gate"; DRIFT=1; }
if [ "$DRIFT" -eq 0 ]; then
  echo "ok $TAP - fixture test lists match the gate's declared required suites"
else
  echo "not ok $TAP - fixture test lists match the gate's declared required suites"
  FAILED=$((FAILED + 1))
fi

echo ""
if [ "$FAILED" -eq 0 ]; then
  echo "# PASS: $TAP/$TAP real-gate falsification cases"
  exit 0
fi
echo "# FAIL: $FAILED/$TAP real-gate falsification cases failed"
exit 1
