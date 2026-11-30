#!/usr/bin/env bash
# GraphRAG gate (scripts/gates/verify-spec-complete.sh) — real-gate falsification.
#
# Runs the ACTUAL gate script (a copy) inside a mktemp-owned fixture tree with
# npx/npm/docker/curl/python3 PATH spies. No live service, container, database
# or shared system is contacted or mutated. The python3 spy delegates to the
# real interpreter for anything except `-m pytest`, so the gate's own JSON
# validators still execute for real.
#
# Emits TAP; exits nonzero on any mismatch.
set -uo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SELF_DIR/../../.." && pwd)"
GATE_SRC="${GATE_UNDER_TEST:-$REPO_ROOT/scripts/gates/verify-spec-complete.sh}"
ORIG_PATH="$PATH"
REAL_PYTHON="$(command -v python3)"

if [ ! -f "$GATE_SRC" ]; then
  echo "Bail out! gate under test not found: $GATE_SRC"
  exit 2
fi

FIXTURE_BASE="${TMPDIR:-/tmp}"
FX="$(mktemp -d "$FIXTURE_BASE/graphrag-gate-fixture.XXXXXX")"
cleanup() {
  case "$FX" in
    "$FIXTURE_BASE"/graphrag-gate-fixture.*) rm -rf -- "$FX" ;;
    *) : ;;
  esac
}
trap cleanup EXIT

mkdir -p "$FX/scripts/gates" "$FX/bin" "$FX/.fx" \
         "$FX/api/server/controllers/rag" \
         "$FX/api/server/services/RagEngine/__tests__" \
         "$FX/memory-engine/app/routers" \
         "$FX/client" "$FX/client/dist"
cp "$GATE_SRC" "$FX/scripts/gates/verify-spec-complete.sh"
chmod +x "$FX/scripts/gates/verify-spec-complete.sh"

# --- static surfaces the gate inspects -------------------------------------
: > "$FX/api/server/services/RagEngine/client.js"
: > "$FX/api/server/services/RagEngine/__tests__/client.contract.spec.js"
printf 'M = {}  # _cache present\n' > "$FX/memory-engine/app/routers/canonical.py"
printf 'def q():\n    return cache_key  # cache_key\n' > "$FX/memory-engine/app/routers/canonical_query.py"
: > "$FX/client/dist/index.html"
: > "$FX/.env"

# --- npx spy: jest (report + summary) and tsc -------------------------------
cat > "$FX/bin/npx" <<'SPY'
#!/usr/bin/env bash
set -u
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fx="$(cd "$here/.." && pwd)"

tool="${1:-}"; shift || true

if [ "$tool" = "tsc" ]; then
  case "${SPY_TSC:-ok}" in
    ok) exit 0 ;;
    src_error) echo "src/foo.ts(3,1): error TS2322: bad type"; exit 2 ;;
    *) exit 0 ;;
  esac
fi

# --- jest ---
report=""; paths=()
for a in "$@"; do
  case "$a" in
    --outputFile=*) report="${a#--outputFile=}" ;;
    --*) : ;;
    *) paths+=("$a") ;;
  esac
done

# Expected totals mirror each gate's contract: G2=1, G11=3, M2 varies.
total=1
if [ "${#paths[@]}" -gt 1 ]; then
  total=10
elif [ "${#paths[@]}" -eq 1 ]; then
  case "$(basename "${paths[0]}")" in
    chat-search-mode-guard.spec.js) total=3 ;;
    *) total=1 ;;
  esac
fi

mode="${SPY_JEST:-ok}"
failed=0; pending=0; todo=0; npass="$total"; success=true

case "$mode" in
  ok) : ;;
  exit1) : ;;                       # all-passing report, nonzero exit
  no_report) : ;;
  bad_json) : ;;
  skipped) pending=1; npass=$((total-1)) ;;
  todo) todo=1; npass=$((total-1)) ;;
  failed) failed=1; npass=$((total-1)); success=false ;;
  zero) total=0; npass=0 ;;
  exit5) : ;;
esac

if [ "$mode" != "no_report" ] && [ -n "$report" ]; then
  if [ "$mode" = "bad_json" ]; then
    printf 'not-json {{{' > "$report"
  else
    "${SPY_PY:-python3}" - "$report" "$total" "$npass" "$failed" "$pending" "$todo" "$success" "${paths[@]}" <<'PY'
import json, os, sys
path = sys.argv[1]
total, npass, failed, pending, todo = (int(x) for x in sys.argv[2:7])
success = sys.argv[7] == "true"
paths = sys.argv[8:]
per = 1 if total <= 1 else total
results = []
for i, p in enumerate(paths):
    n = per if len(paths) == 1 else max(1, total // max(1, len(paths)))
    asserts = []
    for k in range(n):
        st = "passed"
        if k == 0 and failed:
            st = "failed"
        elif k == 0 and pending:
            st = "pending"
        elif k == 0 and todo:
            st = "todo"
        asserts.append({"title": "t%d" % k, "fullName": "%s t%d" % (p, k), "status": st})
    results.append({"name": os.path.abspath(p), "status": "passed", "assertionResults": asserts})
if total == 0:
    results = []
data = {"success": success, "numTotalTests": total, "numPassedTests": npass,
        "numFailedTests": failed, "numPendingTests": pending, "numTodoTests": todo,
        "numTotalTestSuites": len(results), "testResults": results}
with open(path, "w") as fh:
    json.dump(data, fh)
PY
  fi
fi

# Human summary (the surface the pre-fix gate actually read).
parts=()
[ "$failed" -gt 0 ] && parts+=("$failed failed")
[ "$pending" -gt 0 ] && parts+=("$pending skipped")
[ "$todo" -gt 0 ] && parts+=("$todo todo")
parts+=("$npass passed")
parts+=("$total total")
echo "Tests:       $(IFS=,; echo "${parts[*]}" | sed 's/,/, /g')"

case "$mode" in
  exit1) exit 1 ;;
  exit5) exit 1 ;;
  *) exit 0 ;;
esac
SPY
chmod +x "$FX/bin/npx"

# --- npm spy: client build ---------------------------------------------------
cat > "$FX/bin/npm" <<'SPY'
#!/usr/bin/env bash
set -u
if [ "${SPY_NPM:-ok}" = "ok" ]; then
  mkdir -p dist && : > dist/index.html
  echo "vite build done"
  exit 0
fi
rm -rf dist
echo "build failed"
exit 1
SPY
chmod +x "$FX/bin/npm"

# --- docker spy: logs every mutation, answers reads --------------------------
cat > "$FX/bin/docker" <<'SPY'
#!/usr/bin/env bash
set -u
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fx="$(cd "$here/.." && pwd)"
printf 'docker %s\n' "$*" >> "${SPY_DOCKER_LOG:-/dev/null}"

case "$*" in
  "stop "*)  : > "$fx/.fx/engine_down"; exit 0 ;;
  "start "*)
    if [ "${SPY_RECOVER:-1}" = "1" ]; then rm -f "$fx/.fx/engine_down"; fi
    exit 0 ;;
  *"printenv INTERNAL_API_KEY"*) echo "fixture-key"; exit 0 ;;
  *"generateShortLivedToken"*)   echo "fixture-token"; exit 0 ;;
  *"md5sum"*)
    rel="${!#}"
    rel="${rel#/app/}"
    if [ -f "$fx/$rel" ]; then md5sum "$fx/$rel" | cut -d' ' -f1; else echo "missing"; fi
    exit 0 ;;
  "ps"*) exit 0 ;;
  *) exit 0 ;;
esac
SPY
chmod +x "$FX/bin/docker"

# --- curl spy ---------------------------------------------------------------
cat > "$FX/bin/curl" <<'SPY'
#!/usr/bin/env bash
set -u
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fx="$(cd "$here/.." && pwd)"
url="${!#:-}"
want_status=0
for a in "$@"; do [ "$a" = "-w" ] && want_status=1; done
statuses="${SPY_STATUSES:-ok}"
engine=0; [ "${SPY_ENGINE_UP:-1}" = "1" ] && [ ! -f "$fx/.fx/engine_down" ] && engine=1
app="${SPY_APP_UP:-1}"

emit_status() { printf '%s' "$1"; exit 0; }

case "$url" in
  *"/api/rag/collections/statuses"*)
    if [ "$want_status" -eq 1 ]; then
      [ "$app" = "1" ] && emit_status 200 || emit_status 503
    fi
    case "$statuses" in
      unavailable) echo '{"engineState":"unavailable"}'; exit 0 ;;
      zeros) echo '{"engineState":"ok","sourceDocuments":0}'; exit 0 ;;
      *) echo '{"engineState":"ok","sourceDocuments":4}'; exit 0 ;;
    esac ;;
  *"/v1/health/live"*|*"/v1/capabilities"*|*"/v1/jobs/"*)
    if [ "$want_status" -eq 1 ]; then
      [ "$engine" = "1" ] && emit_status 200 || emit_status 503
    fi
    [ "$engine" = "1" ] && exit 0 || exit 7 ;;
  *"/v1/query"*) echo '{"code":"OK","results":[]}'; exit 0 ;;
  *"documents:ingest"*) echo 'INGEST_ACCEPTED'; exit 0 ;;
  *"/v1/collections/"*) echo '{}'; exit 0 ;;
  *"/metrics"*) [ "$engine" = "1" ] && { echo "Memory Engine custom metrics"; exit 0; } || exit 7 ;;
  *"/health"*) [ "$app" = "1" ] && { echo "<html>index.html root</html>"; exit 0; } || exit 7 ;;
  *) exit 7 ;;
esac
SPY
chmod +x "$FX/bin/curl"

# --- sleep spy: keeps the recovery poll fast (timing only, no verdict effect) --
printf '#!/usr/bin/env bash\nexit 0\n' > "$FX/bin/sleep"
chmod +x "$FX/bin/sleep"

# --- python3 spy: fake `-m pytest`, delegate everything else ----------------
cat > "$FX/bin/python3" <<SPY
#!/usr/bin/env bash
set -u
if [ "\${1:-}" = "-m" ] && [ "\${2:-}" = "pytest" ]; then
  shift 2
  cov=0
  for a in "\$@"; do case "\$a" in --cov*) cov=1 ;; esac; done
  rc="\${SPY_PYTEST_EXIT:-0}"
  if [ "\$rc" != "0" ]; then
    echo "1 failed in 0.10s"
    exit "\$rc"
  fi
  # Each concrete selector is one test; --ignore=... style flags are not.
  n=0
  for a in "\$@"; do case "\$a" in -*) : ;; no:*) : ;; *) n=\$((n+1)) ;; esac; done
  [ "\$n" -lt 1 ] && n=1
  if [ "\$cov" -eq 1 ]; then
    printf 'Name                 Stmts   Miss  Cover\n----------------------------------------\n'
    printf 'TOTAL                  100     10    90%%\n'
  fi
  echo "\${SPY_PYTEST_PASSED:-\$n} passed in 0.10s"
  exit 0
fi
exec "$REAL_PYTHON" "\$@"
SPY
chmod +x "$FX/bin/python3"

# --- runner -----------------------------------------------------------------
RC=0
OUT="$FX/.fx/out.log"
DLOG="$FX/.fx/docker.log"

reset_case() {
  SPY_JEST="ok"; SPY_NPM="ok"; SPY_TSC="ok"
  SPY_ENGINE_UP="1"; SPY_APP_UP="1"; SPY_STATUSES="ok"; SPY_RECOVER="1"
  SPY_PYTEST_EXIT="0"; SPY_PYTEST_PASSED=""
  SPY_ALLOW_OUTAGE=""
  rm -f "$FX/.fx/engine_down"
  rm -rf "$FX/client/dist"; mkdir -p "$FX/client/dist"; : > "$FX/client/dist/index.html"
  : > "$DLOG"
}

gate_run() {
  RC=0
  env PATH="$FX/bin:$ORIG_PATH" \
      SPY_JEST="$SPY_JEST" SPY_NPM="$SPY_NPM" SPY_TSC="$SPY_TSC" \
      SPY_ENGINE_UP="$SPY_ENGINE_UP" SPY_APP_UP="$SPY_APP_UP" \
      SPY_STATUSES="$SPY_STATUSES" SPY_RECOVER="$SPY_RECOVER" \
      SPY_PYTEST_EXIT="$SPY_PYTEST_EXIT" SPY_PYTEST_PASSED="$SPY_PYTEST_PASSED" \
      SPY_DOCKER_LOG="$DLOG" SPY_PY="$REAL_PYTHON" \
      GATE_ALLOW_OUTAGE_INJECTION="$SPY_ALLOW_OUTAGE" \
      bash "$FX/scripts/gates/verify-spec-complete.sh" > "$OUT" 2>&1 || RC=$?
}

TAP=0; FAILED=0

expect() { # <desc> <zero|nonzero> <must-contain...>
  local desc="$1" rcmode="$2"; shift 2
  TAP=$((TAP + 1))
  gate_run
  local ok=1 why=""
  case "$rcmode" in
    zero) [ "$RC" -eq 0 ] || { ok=0; why="exit=$RC (wanted 0)"; } ;;
    nonzero) [ "$RC" -ne 0 ] || { ok=0; why="exit=0 (wanted nonzero)"; } ;;
  esac
  local need
  if [ "$ok" -eq 1 ]; then
    for need in "$@"; do
      grep -qF -- "$need" "$OUT" || { ok=0; why="missing evidence: '$need'"; break; }
    done
  fi
  if [ "$ok" -eq 1 ]; then
    echo "ok $TAP - $desc"
  else
    echo "not ok $TAP - $desc"
    echo "  # $why"
    grep -E '^(FAIL|BLOCKED)' "$OUT" 2>/dev/null | sed 's/^/  # /'
    tail -n 3 "$OUT" | sed 's/^/  # /'
    FAILED=$((FAILED + 1))
  fi
}

expect_absent() { # <desc> <forbidden-string>
  TAP=$((TAP + 1))
  if grep -qF -- "$2" "$OUT"; then
    echo "not ok $TAP - $1"
    grep -F -- "$2" "$OUT" | head -3 | sed 's/^/  # /'
    FAILED=$((FAILED + 1))
  else
    echo "ok $TAP - $1"
  fi
}

echo "TAP version 13"
echo "# gate under test: $GATE_SRC"
echo "# blob $(git -C "$REPO_ROOT" hash-object "$GATE_SRC" 2>/dev/null || echo n/a)"
echo "1..12"

# GG-01: jest exits 1 while its summary shows all passing ---------------
reset_case; SPY_JEST="exit1"
expect "GG-01 jest exit 1 with all-passing summary -> FAIL, not COMPLETE" \
  nonzero "FAIL  G2" "RESULT: INCOMPLETE"

# GG-02: exit 0 but the machine report is missing -------------
reset_case; SPY_JEST="no_report"
expect "GG-02 exit 0 with no machine report -> FAIL (summary is not proof)" \
  nonzero "machine report missing or empty" "RESULT: INCOMPLETE"

# GG-03: malformed report -------------
reset_case; SPY_JEST="bad_json"
expect "GG-03 exit 0 with unparseable report -> FAIL" \
  nonzero "REPORT_UNPARSEABLE"

# GG-04: skipped assertions (matches the old 'Tests:.*1 passed' grep) ----
reset_case; SPY_JEST="skipped"
expect "GG-04 skipped assertions -> FAIL despite a passing summary" \
  nonzero "skipped" "RESULT: INCOMPLETE"

# GG-05: zero executed; old M2 grep 'Tests:.*passed' matched '0 passed' --
reset_case; SPY_JEST="zero"
expect "GG-05 zero tests executed -> FAIL (old '0 passed' false PASS)" \
  nonzero "zero tests executed"

# GG-06: engine down, outage injection NOT authorised --------------------
reset_case; SPY_ENGINE_UP="0"; SPY_APP_UP="0"
expect "GG-06 engine down without authorisation -> G7/G9 BLOCKED, never PASS" \
  nonzero "BLOCKED G7" "BLOCKED G9" "RESULT: INCOMPLETE_BLOCKED"

TAP=$((TAP + 1))
if grep -qE '^PASS +G9' "$OUT"; then
  echo "not ok $TAP - GG-06b G9 never emits an unconditional PASS"
  grep -E '^PASS +G9' "$OUT" | sed 's/^/  # /'; FAILED=$((FAILED + 1))
else
  echo "ok $TAP - GG-06b G9 never emits an unconditional PASS"
fi

# GG-07: no docker stop/start when not authorised ------------------------
TAP=$((TAP + 1))
if grep -qE '^docker (stop|start)' "$DLOG"; then
  echo "not ok $TAP - GG-07 unauthorised run performs no service mutation"
  grep -E '^docker (stop|start)' "$DLOG" | sed 's/^/  # /'; FAILED=$((FAILED + 1))
else
  echo "ok $TAP - GG-07 unauthorised run performs no service mutation"
fi

# GG-08: authorised outage injection, engine never recovers -------------
reset_case; SPY_ALLOW_OUTAGE="1"; SPY_RECOVER="0"
expect "GG-08 authorised outage but engine never recovers -> G9 FAIL" \
  nonzero "FAIL  G9" "engine never returned healthy"

# GG-09: build fails -> M3 must not claim success ------------------------
reset_case; SPY_NPM="fail"
expect "GG-09 client build fails -> G6 and derived M3 both FAIL" \
  nonzero "FAIL  G6" "FAIL  M3"

# GG-10: tsc fails with in-scope diagnostics -----------------------------
reset_case; SPY_TSC="src_error"
expect "GG-10 tsc non-test error -> G12 FAIL (exit status honoured)" \
  nonzero "FAIL  G12"

# GG-11: clean-valid world -> COMPLETE (anti always-fail) ----------------
reset_case; SPY_ALLOW_OUTAGE="1"; SPY_STATUSES="unavailable"
expect "GG-11 clean-valid world -> RESULT: COMPLETE, exit 0" \
  zero "RESULT: COMPLETE" "fail=0 blocked=0"

# GG-12: gate IDs preserved (no contract drift) --------------------------
TAP=$((TAP + 1))
DRIFT=0
for id in G1 G2 G3 G4 G5 G6 G7 G8 G10 G11 G12 G13 G14 G17 G18 G19 G20 M1 M2 M3 M4 M5 M6 M7; do
  n=$(grep -cF "\"$id " "$FX/scripts/gates/verify-spec-complete.sh" || true)
  n=${n//[[:space:]]/}
  if [ "${n:-0}" -lt 1 ]; then echo "  # gate id not emitted: $id"; DRIFT=1; fi
done
if [ "$DRIFT" -eq 0 ]; then
  echo "ok $TAP - all 24 original gate IDs still emitted"
else
  echo "not ok $TAP - all 24 original gate IDs still emitted"; FAILED=$((FAILED + 1))
fi

echo ""
if [ "$FAILED" -eq 0 ]; then
  echo "# PASS: $TAP/$TAP graphrag-gate falsification cases"
  exit 0
fi
echo "# FAIL: $FAILED/$TAP graphrag-gate falsification cases failed"
exit 1
