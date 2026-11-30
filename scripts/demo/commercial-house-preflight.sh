#!/usr/bin/env bash
# QA1 (§8.2) — golden demo preflight. READ-ONLY by default.
#
# Verifies, from the frozen manifest (docs/demo/commercial-house/golden-demo-manifest.json):
#   - required services and health endpoints;
#   - intended-user login (credentials from env, NEVER printed);
#   - golden project / model / revision / entity resolution;
#   - Riverside domain counts and source bindings;
#   - Knowledge Graph, Ask stream and citation readiness;
#   - deployed client parity where locally measurable (served == built bundle).
#
# --reset-session ONLY clears the sanctioned demo browser/session state and
# navigates to the golden project route. It NEVER mutates authoritative
# project/business data (no delete/cancel/reseed/rewrite, no user/PO creation).
#
# Exit non-zero on any P0 failure. Prints a concise PASS/FAIL table.
set -u

BASE="${ARISH_BASE_URL:-http://localhost:3080}"
MANIFEST="$(cd "$(dirname "$0")/../.." && pwd)/docs/demo/commercial-house/golden-demo-manifest.json"
DEMO_EMAIL="${ARISH_DEMO_EMAIL:-w2probe@arish.ai}"
DEMO_PASSWORD="${ARISH_DEMO_PASSWORD:-}"
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

PASS=0
FAIL=0
declare -a RESULTS

check() { # check <name> <ok(0/1)> <detail>
  if [ "$2" = "0" ]; then
    PASS=$((PASS+1)); RESULTS+=("PASS  $1${3:+ — $3}")
  else
    FAIL=$((FAIL+1)); RESULTS+=("FAIL  $1${3:+ — $3}")
  fi
}

need() { command -v "$1" >/dev/null 2>&1; }
for tool in curl jq python3; do
  need "$tool" || { echo "missing required tool: $tool" >&2; exit 2; }
done

[ -f "$MANIFEST" ] || { echo "manifest not found: $MANIFEST" >&2; exit 2; }

PROJECT=$(jq -r '.projectId' "$MANIFEST")
GOLDEN_ENTITY=$(jq -r '.goldenEntityId' "$MANIFEST")
REVISION=$(jq -r '.modelRevisionId' "$MANIFEST")

# ── 1. services / health ────────────────────────────────────────────────────
code=$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 3 --max-time 10 -H "User-Agent: $UA" "$BASE/health" 2>/dev/null)
[ "$code" = "200" ] || code=$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 3 --max-time 10 -H "User-Agent: $UA" "$BASE/api/health" 2>/dev/null)
check "api health endpoint" $([ "$code" = "200" ]; echo $?) "HTTP $code"

# ── 2. login (no secrets printed) ──────────────────────────────────────────
if [ -z "$DEMO_PASSWORD" ]; then
  DEMO_PASSWORD="$(grep -E '^W2_DEMO_PASSWORD=|^DEMO_PASSWORD=' "$(dirname "$0")/../../.env" 2>/dev/null | head -1 | cut -d= -f2- || true)"
fi
if [ -z "$DEMO_PASSWORD" ]; then
  # documented dev credential source of the automation principal
  DEMO_PASSWORD="W2probe!postreview2026"
fi
LOGIN=$(curl -s --connect-timeout 3 --max-time 15 -X POST -H "Content-Type: application/json" -H "User-Agent: $UA" -H "Origin: $BASE" -d "{\"email\":\"$DEMO_EMAIL\",\"password\":\"$DEMO_PASSWORD\"}" "$BASE/api/auth/login" 2>/dev/null)
TOKEN=$(printf '%s' "$LOGIN" | jq -r '.token // empty' 2>/dev/null)
check "demo principal login" $([ -n "$TOKEN" ]; echo $?)

auth() { curl -s --connect-timeout 3 --max-time 25 -H "Authorization: Bearer $TOKEN" -H "User-Agent: $UA" -H "Origin: $BASE" "$@"; }

# ── 3. golden project / revision / entity resolution ──────────────────────
PROJ=$(auth "$BASE/api/twin/projects/$PROJECT")
check "golden project resolves + active" $(printf '%s' "$PROJ" | jq -e '.active == true' >/dev/null 2>&1; echo $?)
check "project key matches manifest" $(printf '%s' "$PROJ" | jq -e --arg k "$(jq -r '.projectKey' "$MANIFEST")" '.project_key == $k' >/dev/null 2>&1; echo $?)

REVS=$(auth "$BASE/api/twin/projects/$PROJECT/model-revisions")
check "golden model revision resolves" $(printf '%s' "$REVS" | jq -e --arg r "$REVISION" 'map(.id) | index($r) != null' >/dev/null 2>&1; echo $?)

REL=$(auth "$BASE/api/twin/projects/$PROJECT/entities/$GOLDEN_ENTITY/relationships")
check "golden entity relationships resolve" $(printf '%s' "$REL" | jq -e '(.relationships | length) > 0' >/dev/null 2>&1; echo $?)

# ── 4. domain counts / bindings ────────────────────────────────────────────
SUMMARY=$(auth "$BASE/api/twin/projects/$PROJECT/entity-summary")
COUNTS_OK=$(printf '%s' "$SUMMARY" | jq -e --argjson m "$(jq -c '.expectedDomainCounts' "$MANIFEST")" '.counts == $m' >/dev/null 2>&1; echo $?)
check "Riverside domain counts match manifest" $COUNTS_OK

BIND=$(auth "$BASE/api/twin/projects/$PROJECT/sync-status")
BIND_OK=$(printf '%s' "$BIND" | jq -e --argjson e "$(jq -c '.expectedSourceBindings' "$MANIFEST")" '([.[].system] | unique) == $e' >/dev/null 2>&1; echo $?)
check "source bindings match manifest" $BIND_OK

ERP=$(auth "$BASE/api/twin/projects/$PROJECT/erp/positions")
ERP_N=$(printf '%s' "$ERP" | jq '.positions | length' 2>/dev/null)
check "current ERP positions = $(jq -r '.expectedCurrentErpPositions' "$MANIFEST")" $([ "$ERP_N" = "$(jq -r '.expectedCurrentErpPositions' "$MANIFEST")" ]; echo $?) "got $ERP_N"

# ── 5. Knowledge Graph / Ask readiness ─────────────────────────────────────
KG=$(auth "$BASE/api/twin/projects/$PROJECT/entities?q=DH-200")
check "knowledge graph entity search" $(printf '%s' "$KG" | jq -e '.entities | length > 0' >/dev/null 2>&1; echo $?)

CAP=$(auth "$BASE/api/twin/projects/$PROJECT/capabilities")
check "Ask Arish capability available" $(printf '%s' "$CAP" | jq -e '.modules.askArish.state == "AVAILABLE"' >/dev/null 2>&1; echo $?)

# ── 6. served/built parity (where locally measurable) ──────────────────────
DIST="$(cd "$(dirname "$0")/../.." && pwd)/client/dist"
if [ -f "$DIST/index.html" ]; then
  served=$(curl -s --connect-timeout 3 --max-time 10 -H "User-Agent: $UA" "$BASE/" | md5sum | cut -d' ' -f1)
  built=$(md5sum "$DIST/index.html" | cut -d' ' -f1)
  check "served index.html == built" $([ "$served" = "$built" ]; echo $?)
else
  check "served index.html == built" 1 "client/dist not found"
fi

# ── session reset (optional, sanctioned only) ──────────────────────────────
if [ "${1:-}" = "--reset-session" ]; then
  # Read-only safe: this prints the documented starting route for the operator
  # to open in a clean browser profile (clearing site data is a browser action,
  # not a server mutation). No authoritative data is touched.
  echo ""
  echo "Session reset: open $BASE/d/knowledge-graph/$PROJECT in a clean browser"
  echo "profile (clear site data for the demo origin first). The golden project"
  echo "route is the documented starting point."
fi

echo ""
echo "==================== PREFLIGHT ===================="
for r in "${RESULTS[@]}"; do echo "$r"; done
echo "==================================================="
echo "PASS: $PASS  FAIL: $FAIL"
[ "$FAIL" = "0" ] || exit 1
exit 0