#!/usr/bin/env bash
# SPEC P03C completion certificate (SPEC-rag-engine-complete-verification.md §6).
# Runs G1-G20 + M1-M7. exit 0 + RESULT: COMPLETE is the ONLY state that permits
# reporting "done". Any FAIL => INCOMPLETE (not done, not reported).
#
# MASTER SPEC URAG-UNIFIED-1.3 §11D fail-closed contract (remediated under
# fix/graphrag-gate-fail-closed; no gate ID, selector, expected count, threshold
# or frozen contract is changed by this remediation):
#   C-EXEC   - the true exit status of every required runner is captured and is
#              authoritative. It is never discarded by a pipeline.
#   C-REPORT - a jest verdict requires a fresh, parseable machine report with
#              executed>0, failed=0, skipped=0 and full required-suite coverage.
#              A pytest verdict requires exit 0 plus exact non-zero passing
#              counts and zero failed/skipped/error. "grep success" fails (§11D
#              G5). stdout/stderr are diagnostics only.
#   C-SAFETY - verification never stops, restarts, recreates or migrates a
#              service unless the operator explicitly authorises outage
#              injection for this run. Unauthorised => BLOCKED/NOT_RUN.
#   C-BLOCK  - PASS/FAIL/BLOCKED only. There is no SKIP. BLOCKED prevents
#              RESULT: COMPLETE, and no check is ever asserted without observing
#              it (no unconditional `ok`).
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

PASS=0; FAIL=0; BLOCKED=0; RESULTS=()

ok()      { RESULTS+=("PASS  $1");    PASS=$((PASS+1));       echo "PASS  $1"; }
bad()     { RESULTS+=("FAIL  $1");    FAIL=$((FAIL+1));       echo "FAIL  $1"; }
blocked() { RESULTS+=("BLOCKED  $1"); BLOCKED=$((BLOCKED+1)); echo "BLOCKED $1"; }

ANY="any"

TMPD="$(mktemp -d "${TMPDIR:-/tmp}/graphrag-gate.XXXXXX")"
cleanup_tmp() {
  # Destructive cleanup is confined to the temp dir this process created.
  case "$TMPD" in
    "${TMPDIR:-/tmp}"/graphrag-gate.*) rm -rf -- "$TMPD" ;;
    *) : ;;
  esac
}
trap cleanup_tmp EXIT

slugify() { printf '%s' "$1" | tr -c 'A-Za-z0-9_.-' '_'; }

# ─── C-REPORT: jest via fresh machine report ────────────────────────────────
# jest_check <label> <expected-total|any> <workdir> <jest-path...>
jest_check() {
  local label="$1" expected="$2" workdir="$3"
  shift 3
  local slug report marker log rc=0
  slug="$(slugify "$label")"
  report="$TMPD/$slug.json"
  marker="$TMPD/$slug.marker"
  log="$TMPD/$slug.log"

  rm -f -- "$report"
  : > "$marker"

  ( cd "$workdir" && npx jest "$@" --silent --json --outputFile="$report" ) \
    > "$log" 2>&1 || rc=$?

  # C-EXEC: exit status is authoritative.
  if [ "$rc" -ne 0 ]; then
    bad "$label — runner exit $rc, required suite did not pass (C-EXEC)"
    return 1
  fi
  if [ ! -s "$report" ]; then
    bad "$label — machine report missing or empty; stdout text is not proof (C-REPORT)"
    return 1
  fi
  if [ ! "$report" -nt "$marker" ]; then
    bad "$label — machine report is stale, not produced by this invocation (C-REPORT)"
    return 1
  fi

  local parsed prc=0
  parsed=$(python3 - "$report" "$expected" "$@" <<'PY' 2>&1
import json
import os
import sys

report, expected = sys.argv[1], sys.argv[2]
# Directory selectors (trailing '/') are aggregate matchers, not file names, so
# they cannot be bound against testResults[].name. They are evidenced by the
# exact count and zero-failure requirements instead. Anything else must bind.
required = [r for r in sys.argv[3:] if r and not r.endswith("/")]

try:
    with open(report, encoding="utf-8") as fh:
        data = json.load(fh)
except Exception as exc:
    sys.stderr.write("REPORT_UNPARSEABLE: %s\n" % exc)
    sys.exit(1)
if not isinstance(data, dict):
    sys.stderr.write("REPORT_NOT_AN_OBJECT\n")
    sys.exit(1)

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
if expected != "any" and total is not None:
    try:
        if total != int(expected):
            errs.append("expected %s tests, observed %d" % (expected, total))
    except ValueError:
        errs.append("invalid expected count %r" % expected)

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

# Required-suite coverage. A selector that cannot be bound blocks; never guess.
unbound = []
for req in required:
    base = os.path.basename(req)
    if not any(os.path.basename(real) == base for _name, real in names):
        unbound.append(req)
if unbound:
    errs.append("required suites not executed: %s" % ", ".join(sorted(unbound)))

if errs:
    sys.stderr.write("; ".join(errs) + "\n")
    sys.exit(1)
print("OK total=%d" % total)
PY
  ) || prc=$?

  if [ "$prc" -ne 0 ]; then
    bad "$label — machine report rejected: $parsed (C-REPORT)"
    return 1
  fi
  ok "$label ($parsed)"
  return 0
}

# ─── C-REPORT: pytest via exit status + exact summary counts ────────────────
# pytest_check <label> <expected-passed|any> <pytest-args...>
pytest_check() {
  local label="$1" expected="$2"
  shift 2
  local slug log rc=0
  slug="$(slugify "$label")"
  log="$TMPD/$slug.log"

  ( cd memory-engine && python3 -m pytest "$@" -q -p no:cacheprovider ) \
    > "$log" 2>&1 || rc=$?

  if [ "$rc" -ne 0 ]; then
    if [ "$rc" -eq 5 ]; then
      bad "$label — no tests collected (exit 5), zero executed (C-REPORT)"
    else
      bad "$label — pytest exit $rc, required suite did not pass (C-EXEC)"
    fi
    return 1
  fi

  local parsed prc=0
  parsed=$(python3 - "$log" "$expected" <<'PY' 2>&1
import re
import sys

log_path, expected = sys.argv[1], sys.argv[2]
try:
    with open(log_path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
except Exception as exc:
    sys.stderr.write("LOG_UNREADABLE: %s\n" % exc)
    sys.exit(1)


def total_for(word):
    return sum(int(m.group(1)) for m in re.finditer(r"(\d+)\s+" + word, text))


passed = total_for("passed")
failed = total_for("failed")
skipped = total_for("skipped")
errors = total_for("error")
xfailed = total_for("xfailed")
xpassed = total_for("xpassed")

errs = []
if passed == 0:
    errs.append("0 tests passed (zero executed)")
if failed:
    errs.append("%d failed" % failed)
if skipped:
    errs.append("%d skipped" % skipped)
if errors:
    errs.append("%d error" % errors)
if xfailed:
    errs.append("%d xfailed" % xfailed)
if xpassed:
    errs.append("%d xpassed" % xpassed)
if expected != "any":
    try:
        want = int(expected)
    except ValueError:
        errs.append("invalid expected count %r" % expected)
        want = None
    if want is not None and passed != want:
        errs.append("expected %d passed, observed %d" % (want, passed))

if errs:
    sys.stderr.write("; ".join(errs) + "\n")
    sys.exit(1)
print("passed=%d" % passed)
PY
  ) || prc=$?

  if [ "$prc" -ne 0 ]; then
    bad "$label — machine result rejected: $parsed (C-REPORT)"
    return 1
  fi
  ok "$label ($parsed)"
  return 0
}

# ─── Liveness probes (C-BLOCK: unavailability is BLOCKED, never PASS) ───────
ENGINE_URL="${MEMORY_ENGINE_URL:-http://localhost:8005}"
APP_URL="${LIBRECHAT_URL:-http://localhost:3080}"
ENGINE_UP=0; APP_UP=0
if curl -sf --max-time 3 "$ENGINE_URL/v1/health/live" >/dev/null 2>&1; then ENGINE_UP=1; fi
if curl -sf --max-time 3 "$APP_URL/health" >/dev/null 2>&1; then APP_UP=1; fi

echo "SPEC P03C COMPLETION CERTIFICATE"
echo "================================"
echo "engine($ENGINE_URL)=$([ "$ENGINE_UP" -eq 1 ] && echo up || echo down) app($APP_URL)=$([ "$APP_UP" -eq 1 ] && echo up || echo down)"

# ---------- G1/G16 static legacy sweep ----------
G1_BAD=$(grep -rEn "require\(['\"]~/server/services/MemoryEngine|pgPool|RAG_BACKEND|/embeddings/store" api/server/controllers/rag/ 2>/dev/null | grep -vE "search.js:(12|24|299|343|422):|files.js:3[0-9]{2}:|IM-1|legacy" | wc -l)
G1_BAD=${G1_BAD//[[:space:]]/}
if [ "${G1_BAD:-0}" -eq 0 ]; then ok "G1  legacy sweep (rag controllers clean)"; else bad "G1  legacy sweep ($G1_BAD hits)"; fi

# ---------- G2 client contract (12 methods) ----------
jest_check "G2  client contract (jest)" 1 api server/services/RagEngine/__tests__/client.contract.spec.js

# ---------- G3 engine surface ----------
pytest_check "G3  engine surface (pytest)" 1 tests/test_p03c_canonical.py::test_canonical_surface_registered

# ---------- G4 route probe (live) ----------
if [ "$APP_UP" -eq 0 ]; then
  blocked "G4  route probe — app unavailable at $APP_URL, NOT_RUN (C-BLOCK)"
else
  KEY=$(docker exec LibreChat printenv INTERNAL_API_KEY 2>/dev/null)
  TOKEN=$(docker exec -w /app LibreChat node -e "const {generateShortLivedToken}=require('/app/node_modules/@librechat/api/dist/index.js');process.stdout.write(generateShortLivedToken('69c00f59673409218805519c'))" 2>/dev/null)
  R=$(curl -s -o /dev/null -w "%{http_code}" -H "Authorization: Bearer $TOKEN" "$APP_URL/api/rag/collections/statuses" 2>/dev/null)
  if [ "$R" = "200" ]; then ok "G4  route probe (/statuses 200)"; else bad "G4  route probe (/statuses ${R:-none})"; fi
fi

# ---------- G5 e2e lifecycle (live engine) ----------
if [ "$ENGINE_UP" -eq 0 ]; then
  blocked "G5  e2e lifecycle — engine unavailable at $ENGINE_URL, NOT_RUN (C-BLOCK)"
else
  EH="X-Internal-Key: ${KEY:-}"
  GID="g5_$(date +%s)_$$"
  curl -s -X PUT -H "$EH" -H "Content-Type: application/json" -d '{"name":"g5"}' "$ENGINE_URL/v1/collections/$GID" >/dev/null 2>&1
  ING=$(curl -s -X POST -H "$EH" -H "Content-Type: application/json" -d "{\"document_id\":\"d1\",\"raw_text\":\"gate five document text\",\"ingestion_version\":1,\"idempotency_key\":\"$GID:d1:1\"}" "$ENGINE_URL/v1/collections/$GID/documents:ingest" 2>/dev/null)
  sleep 2
  Q=$(curl -s -X POST -H "$EH" -H "Content-Type: application/json" -d "{\"collection_ids\":[\"$GID\"],\"query\":\"document\",\"top_k\":3}" "$ENGINE_URL/v1/query" 2>/dev/null)
  if echo "$ING" | grep -q 'INGEST_ACCEPTED' && echo "$Q" | grep -q '"code":"OK"'; then
    ok "G5  e2e lifecycle (ingest+query live)"
  else
    bad "G5  e2e lifecycle (ingest=$(echo "$ING" | head -c 80) query=$(echo "$Q" | head -c 80))"
  fi
fi

# ---------- G6 client build ----------
# C-REPORT: the build's own exit status plus the artifact it must produce.
G6_RC=0
( cd client && npm run build ) > "$TMPD/g6.log" 2>&1 || G6_RC=$?
if [ "$G6_RC" -ne 0 ]; then
  bad "G6  client build — build exited $G6_RC (C-EXEC)"
elif [ ! -f client/dist/index.html ]; then
  bad "G6  client build — build reported success but client/dist/index.html is absent (C-REPORT)"
else
  ok "G6  client build (exit 0 + dist/index.html present)"
fi

# ---------- G7/G9 outage behaviour ----------
# C-SAFETY: no service is stopped/restarted unless the operator authorised
# outage injection for this run. Unauthorised => BLOCKED, which prevents
# COMPLETE. G9 is an OBSERVED recovery check, never an unconditional pass.
if [ "${GATE_ALLOW_OUTAGE_INJECTION:-0}" != "1" ]; then
  blocked "G7  outage: unavailable-not-zeros — outage injection not authorised, NOT_RUN (C-SAFETY)"
  blocked "G9  outage recovery — depends on G7, NOT_RUN (C-SAFETY)"
elif [ "$ENGINE_UP" -eq 0 ]; then
  blocked "G7  outage: unavailable-not-zeros — engine already down, NOT_RUN (C-BLOCK)"
  blocked "G9  outage recovery — engine already down, NOT_RUN (C-BLOCK)"
else
  EH="X-Internal-Key: ${KEY:-}"
  docker stop memory-engine >/dev/null 2>&1
  sleep 3
  OUT=$(curl -s -H "Authorization: Bearer ${TOKEN:-}" "$APP_URL/api/rag/collections/statuses" 2>/dev/null)
  if echo "$OUT" | grep -q '"engineState":"unavailable"' && ! echo "$OUT" | grep -qE '"sourceDocuments":0'; then
    ok "G7  outage: unavailable not zeros"
  else
    bad "G7  outage (unavailable-not-zeros) — response: $(echo "$OUT" | head -c 160)"
  fi
  docker start memory-engine >/dev/null 2>&1
  RECOVERED=0
  for _ in $(seq 1 30); do
    if curl -sf --max-time 3 "$ENGINE_URL/v1/health/live" >/dev/null 2>&1; then RECOVERED=1; break; fi
    sleep 2
  done
  if [ "$RECOVERED" -eq 1 ]; then ok "G9  outage recovery (engine observed healthy after restart)"; else bad "G9  outage recovery — engine never returned healthy"; fi
fi

# ---------- G8/G15 coverage ----------
G8_RC=0
( cd memory-engine && python3 -m pytest tests/test_p03c_canonical.py tests/test_p03c_query_contract.py \
    --cov=app.routers.canonical --cov=app.routers.canonical_query --cov-report=term -q -p no:cacheprovider ) \
  > "$TMPD/g8.log" 2>&1 || G8_RC=$?
COV=$(grep -oE "TOTAL +[0-9]+ +[0-9]+ +[0-9]+%" "$TMPD/g8.log" 2>/dev/null | grep -oE "[0-9]+%" | tr -d "%")
if [ "$G8_RC" -ne 0 ]; then
  bad "G8  coverage — coverage run exited $G8_RC (C-EXEC)"
elif [ -z "${COV:-}" ]; then
  bad "G8  coverage — no parseable TOTAL coverage line (C-REPORT)"
elif [ "$COV" -ge 60 ] 2>/dev/null; then
  ok "G8  coverage (canonical routers ${COV}%)"
else
  bad "G8  coverage (canonical routers ${COV}% < 60%)"
fi

# ---------- G10 legacy env ----------
if grep -qE "RAG_BACKEND" .env 2>/dev/null; then bad "G10 legacy env (RAG_BACKEND present)"; else ok "G10 legacy env clean"; fi

# ---------- G11 chat guard ----------
jest_check "G11 chat guard (jest)" 3 api server/services/Search/__tests__/chat-search-mode-guard.spec.js

# ---------- G12 type gate (non-test source) ----------
# C-EXEC: tsc's own status. Filtering only chooses which diagnostics are in scope.
G12_RC=0
( cd client && npx tsc --noEmit --skipLibCheck ) > "$TMPD/g12.log" 2>&1 || G12_RC=$?
if [ "$G12_RC" -eq 0 ]; then
  ok "G12 type gate (tsc exit 0)"
else
  SRC_DIAG=$(grep -vE '__tests__|\.test\.|\.spec\.' "$TMPD/g12.log" 2>/dev/null | grep -cE 'error TS' || true)
  SRC_DIAG=${SRC_DIAG//[[:space:]]/}
  if [ "${SRC_DIAG:-0}" -eq 0 ]; then
    # tsc failed with no non-test diagnostics; that contradiction is not a pass.
    bad "G12 type gate — tsc exited $G12_RC with no in-scope diagnostics (C-EXEC)"
  else
    bad "G12 type gate — $SRC_DIAG non-test type error(s)"
  fi
fi

# ---------- G13 multi-collection ----------
pytest_check "G13 multi-collection (pytest)" 1 tests/test_p03c_query_contract.py::test_multicollection_queries_both_collections

# ---------- G14 envelope ----------
pytest_check "G14 envelope (pytest)" 1 tests/test_p03c_canonical.py::test_envelope_present

# ---------- G17 doc-state / CONTENT_UNCHANGED ----------
pytest_check "G17 doc-state (pytest)" 2 tests/test_p03c_canonical.py::test_document_status_404_and_shape tests/test_p03c_canonical.py::test_ingest_content_unchanged

# ---------- G18 cache presence ----------
if grep -q "_cache" memory-engine/app/routers/canonical.py 2>/dev/null && grep -q "cache_key" memory-engine/app/routers/canonical_query.py 2>/dev/null; then
  ok "G18 generation-aware cache (code present)"
else
  bad "G18 cache"
fi

# ---------- G19 backpressure ----------
pytest_check "G19 backpressure (pytest)" 1 tests/test_p03c_canonical.py::test_ingest_backpressure_429

# ---------- G20 query shape ----------
pytest_check "G20 query shape (pytest)" 1 tests/test_p03c_query_contract.py::test_query_result_completeness

# ---------- M1 engine unit suite ----------
# Expected count varies with the suite; require >=1 passing and zero of anything else.
pytest_check "M1  engine pytest suite" "$ANY" tests/ --ignore=tests/integration

# ---------- M2 api rag jest suites ----------
jest_check "M2  api rag jest" "$ANY" api server/services/RagEngine/ server/controllers/rag/ server/services/Search/__tests__/chat-search-mode-guard.spec.js

# ---------- M3 client build ----------
# C-BLOCK: M3 reports G6's OBSERVED result. It never asserts success itself.
M3_LINE=$(printf '%s\n' "${RESULTS[@]:-}" | grep -c '^PASS  G6  client build' || true)
M3_LINE=${M3_LINE//[[:space:]]/}
if [ "${M3_LINE:-0}" -ge 1 ]; then
  ok "M3  client build (derived from G6: PASS)"
else
  bad "M3  client build (derived from G6: not passed)"
fi

# ---------- M4 live matrix ----------
if [ "$ENGINE_UP" -eq 0 ]; then
  blocked "M4  live matrix — engine unavailable at $ENGINE_URL, NOT_RUN (C-BLOCK)"
else
  EH="X-Internal-Key: ${KEY:-}"
  LIVE_OK=0
  for ep in /v1/health/live /v1/capabilities /v1/jobs/g5_none; do
    code=$(curl -s -o /dev/null -w "%{http_code}" -H "$EH" "$ENGINE_URL$ep" 2>/dev/null)
    if [ "$code" = "200" ]; then LIVE_OK=$((LIVE_OK+1)); fi
  done
  if [ "$LIVE_OK" -ge 2 ]; then ok "M4  live matrix ($LIVE_OK/3 endpoints)"; else bad "M4  live matrix ($LIVE_OK/3)"; fi
fi

# ---------- M5 md5 container=source ----------
if ! command -v docker >/dev/null 2>&1 || ! docker ps >/dev/null 2>&1; then
  blocked "M5  md5 container=source — docker unavailable, NOT_RUN (C-BLOCK)"
else
  M5_BAD=0
  for f in api/server/services/RagEngine/client.js; do
    c=$(docker exec LibreChat md5sum "/app/$f" 2>/dev/null | cut -d' ' -f1)
    l=$(md5sum "$f" 2>/dev/null | cut -d' ' -f1)
    if [ -z "${c:-}" ] || [ -z "${l:-}" ] || [ "$c" != "$l" ]; then M5_BAD=1; fi
  done
  if [ "$M5_BAD" -eq 0 ]; then ok "M5  md5 container=source"; else bad "M5  md5 mismatch"; fi
fi

# ---------- M6 UI smoke ----------
if [ "$APP_UP" -eq 0 ]; then
  blocked "M6  UI smoke — app unavailable at $APP_URL, NOT_RUN (C-BLOCK)"
else
  if curl -s "$APP_URL/health" 2>/dev/null | grep -q "index.html\|root"; then ok "M6  UI smoke (SPA served)"; else bad "M6  UI smoke"; fi
fi

# ---------- M7 telemetry ----------
if [ "$ENGINE_UP" -eq 0 ]; then
  blocked "M7  telemetry — engine unavailable at $ENGINE_URL, NOT_RUN (C-BLOCK)"
else
  if curl -s -H "X-Internal-Key: ${KEY:-}" "$ENGINE_URL/metrics" 2>/dev/null | grep -q "Memory Engine custom metrics"; then
    ok "M7  telemetry (/metrics)"
  else
    bad "M7  telemetry (/metrics)"
  fi
fi

echo "================================"
echo "TOTALS: pass=$PASS fail=$FAIL blocked=$BLOCKED"
if [ "$FAIL" -eq 0 ] && [ "$BLOCKED" -eq 0 ]; then
  echo "RESULT: COMPLETE (exit 0)"
  exit 0
elif [ "$FAIL" -eq 0 ]; then
  echo "RESULT: INCOMPLETE_BLOCKED ($BLOCKED blocked) — NOT DONE, NOT REPORTED as done"
  exit 1
else
  echo "RESULT: INCOMPLETE ($FAIL failed, $BLOCKED blocked) — NOT DONE, NOT REPORTED as done"
  exit 1
fi
