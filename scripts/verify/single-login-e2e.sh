#!/usr/bin/env bash
# Single-login (Option A) end-to-end verification for Arish-v5.
#
# Proves the whole chain the SPEC requires — ONE login page, no chained logins:
#   /oauth/openid -> single 302 to canonical /keycloak/.../auth
#   -> Keycloak Arish-themed login form -> callback -> app session -> logout
# and that no step ever emits a `localhost` or bare `/realms/` URL.
#
# Usage (BASE_URL is required — there is no default, so a run can never silently
# target the wrong environment):
#   BASE_URL=https://<your-env-host> \
#   OPENID_ISSUER=https://<your-env-host>/keycloak/realms/veqtoora \
#   KC_TEST_USER=<user> \
#   KC_TEST_PASSWORD=<password> \
#     bash scripts/verify/single-login-e2e.sh
#
# OPENID_ISSUER defaults to $BASE_URL/keycloak/realms/$KC_REALM when omitted.
#
# Credentials are read from the environment only — never hardcode or commit them.
# Exits non-zero on the first failed assertion.
#
# NOTE: An edge/WAF in front of BASE_URL (Cloudflare, etc.) may throttle a burst of
# verification requests, surfacing as intermittent curl transport failures on any
# path. Retries are built in; if a run still fails, re-run or point BASE_URL at the
# origin directly to separate throttling from a real regression.
set -uo pipefail

BASE_URL="${BASE_URL:?set BASE_URL to the environment under test, e.g. https://your-env-host}"
REALM="${KC_REALM:-veqtoora}"
EXPECTED_ISSUER="${OPENID_ISSUER:-$BASE_URL/keycloak/realms/$REALM}"
KC_TEST_USER="${KC_TEST_USER:-}"
KC_TEST_PASSWORD="${KC_TEST_PASSWORD:-}"
UA="${UA:-Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36}"

JAR="$(mktemp)"; FORM="$(mktemp)"; HDR="$(mktemp)"; BODY="$(mktemp)"
trap 'rm -f "$JAR" "$FORM" "$HDR" "$BODY"' EXIT

fails=0
pass() { printf '  \033[32mPASS\033[0m %s\n' "$1"; }
fail() { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fails=$((fails + 1)); }
check() { if [ "$2" = "$3" ]; then pass "$1 ($2)"; else fail "$1 — expected '$3', got '$2'"; fi; }

c() { curl -sk --http1.1 --max-time 20 -A "$UA" "$@"; }

# Transient-failure-tolerant GET: edges/WAFs (Cloudflare et al.) intermittently drop
# or throttle a burst of requests, returning an empty body or a curl transport
# failure. Retry a few times with a short backoff so a throttle is not reported as
# a product failure. Only non-credential reads use this.
RETRIES="${RETRIES:-4}"
cg() {
  local out="$1"; shift
  for _ in $(seq 1 "$RETRIES"); do
    if c -o "$out" -w '%{http_code}' "$@" >/tmp/.cg_code 2>/dev/null; then
      # treat an empty body as a throttled/failed response and retry
      if [ -s "$out" ]; then cat /tmp/.cg_code; return 0; fi
    fi
    sleep 2
  done
  cat /tmp/.cg_code 2>/dev/null || echo 000
  return 1
}

# Retry wrapper for GETs whose only useful output is the status code.
cg_code() {
  local code
  for _ in $(seq 1 "$RETRIES"); do
    code="$(c -o /dev/null -w '%{http_code}' "$@")"
    [ -n "$code" ] && [ "$code" != "000" ] && { echo "$code"; return 0; }
    sleep 2
  done
  echo "$code"
  return 1
}

echo "== Single-login E2E: $BASE_URL =="

# ── 1. Discovery is canonical and localhost-free ────────────────────────────
DISCO="$(mktemp)"; trap 'rm -f "$JAR" "$FORM" "$HDR" "$BODY" "$DISCO"' EXIT
if cg "$DISCO" "$BASE_URL/keycloak/realms/$REALM/.well-known/openid-configuration" >/dev/null; then
  issuer="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("issuer",""))' "$DISCO")"
  check "discovery issuer is the public /keycloak URL" "$issuer" "$EXPECTED_ISSUER"
  case "$issuer" in *localhost*) fail "issuer contains localhost";; *) pass "issuer has no localhost";; esac
else
  fail "discovery endpoint unreachable"
fi

# ── 2. The bare /realms shape is gone (it was the broken second hop) ────────
check "bare /realms/ returns 404" \
  "$(cg_code "$BASE_URL/realms/$REALM/.well-known/openid-configuration")" "404"

# ── 3. Startup config exposes exactly one credential path ──────────────────
cg "$BODY" "$BASE_URL/api/config" >/dev/null || fail "config endpoint unreachable"
python3 - "$BODY" <<'PY'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception as exc:
    print(f"  \033[31mFAIL\033[0m /api/config unreadable: {exc}")
    sys.exit(1)
def ck(k, want):
    got = d.get(k)
    print(f"  {'\033[32mPASS\033[0m' if got == want else '\033[31mFAIL\033[0m'} {k} = {got} (want {want})")
    return got == want
ok = all([
    ck('openidLoginEnabled', True),
    ck('openidAutoRedirect', True),
    ck('emailLoginEnabled', False),
    ck('registrationEnabled', False),
])
sys.exit(0 if ok else 1)
PY
[ $? -eq 0 ] || fails=$((fails + 1))

# ── 4. Single redirect into Keycloak, canonical path, no localhost ─────────
AUTH_URL=""
for _ in $(seq 1 "$RETRIES"); do
  AUTH_URL="$(c -c "$JAR" -o /dev/null -w '%{redirect_url}' "$BASE_URL/oauth/openid")"
  [ -n "$AUTH_URL" ] && break
  sleep 2
done
AUTH_PATH="${AUTH_URL%%\?*}"
if [ -z "$AUTH_URL" ]; then
  fail "auth endpoint unreachable after $RETRIES tries (edge/WAF throttle, or the API is down)"
else
  case "$AUTH_PATH" in
    */keycloak/realms/*/protocol/openid-connect/auth) pass "auth endpoint is canonical: $AUTH_PATH";;
    *) fail "auth endpoint unexpected: $AUTH_PATH";;
  esac
  case "$AUTH_URL" in *localhost*) fail "auth URL contains localhost";; *) pass "auth URL has no localhost";; esac
fi

# ── 5. Keycloak serves the Arish-themed login form ────────────────────────
cg "$FORM" -b "$JAR" -c "$JAR" "$AUTH_URL" >/dev/null || fail "login page unreachable"
if grep -q 'login/arish/css/arish.css' "$FORM"; then
  pass "Arish login theme is applied"
else
  fail "Arish login theme not applied (KC fell back to a stock theme)"
fi
ACTION="$(grep -o 'action="[^"]*"' "$FORM" | head -1 | sed 's/action="//;s/"$//;s/&amp;/\&/g')"
case "${ACTION%%\?*}" in
  */keycloak/realms/*/login-actions/authenticate) pass "login form action is canonical";;
  *) fail "login form action unexpected: ${ACTION%%\?*}";;
esac

# ── 6-10. Full authorization-code round trip ───────────────────────────────
# Everything below depends on having reached the Keycloak login form. If step 4/5
# could not get there (edge throttle, API down), report that once instead of
# cascading six misleading failures.
if [ -z "$AUTH_URL" ] || [ ! -s "$FORM" ]; then
  echo "  SKIP authorization-code round trip (could not reach the login form)"
  echo "== $fails failure(s) =="
  exit $((fails > 0))
fi

if [ -z "$KC_TEST_USER" ] || [ -z "$KC_TEST_PASSWORD" ]; then
  echo "  SKIP credential round trip (set KC_TEST_USER / KC_TEST_PASSWORD)"
  echo "== $fails failure(s) =="
  exit $((fails > 0))
fi

CB=""
for _ in 1 2 3 4 5; do
  c -b "$JAR" -c "$JAR" -o /dev/null -D "$HDR" "$ACTION" \
    --data-urlencode "username=$KC_TEST_USER" \
    --data-urlencode "password=$KC_TEST_PASSWORD" \
    --data-urlencode 'credentialId=' >/dev/null 2>&1
  CB="$(grep -i '^location' "$HDR" | sed 's/location: //I' | tr -d '\r')"
  [ -n "$CB" ] && break
  sleep 2
done
if [ -n "$CB" ]; then pass "authorization code received"; else fail "Keycloak rejected the credentials"; fi

STATUS=""
for _ in 1 2 3 4; do
  STATUS="$(c -b "$JAR" -c "$JAR" -o /dev/null -D "$HDR" -w '%{http_code}' "$CB")"
  [ "$STATUS" = "302" ] && break
  sleep 2
done
check "callback establishes the app session" "$STATUS" "302"
if [ "$(grep -ci '^set-cookie' "$HDR")" -ge 1 ]; then
  pass "session cookies issued ($(grep -ci '^set-cookie' "$HDR"))"
else
  fail "no session cookies issued"
fi

TOKEN=""
for _ in 1 2 3 4; do
  TOKEN="$(c -b "$JAR" -c "$JAR" -X POST "$BASE_URL/api/auth/refresh" \
    | python3 -c 'import json,sys;print(json.load(sys.stdin).get("token",""))' 2>/dev/null)"
  [ -n "$TOKEN" ] && break
  sleep 2
done
if [ -n "$TOKEN" ]; then
  pass "JWT issued"
  python3 - "$TOKEN" "$EXPECTED_ISSUER" <<'PY'
import base64, json, sys
tok, expected = sys.argv[1], sys.argv[2]
p = tok.split('.')[1]; p += '=' * (-len(p) % 4)
iss = json.loads(base64.urlsafe_b64decode(p)).get('iss')
if iss == expected:
    print(f"  \033[32mPASS\033[0m token iss matches OPENID_ISSUER ({iss})")
else:
    print(f"  \033[31mFAIL\033[0m token iss {iss!r} != OPENID_ISSUER {expected!r}")
    sys.exit(1)
PY
  [ $? -eq 0 ] || fails=$((fails + 1))

  c -b "$JAR" -H "Authorization: Bearer $TOKEN" -o "$BODY" "$BASE_URL/api/user"
  python3 - "$BODY" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
email = d.get('email')
if email and d.get('provider') == 'openid':
    print(f"  \033[32mPASS\033[0m authenticated as {email} (provider=openid)")
else:
    print(f"  \033[31mFAIL\033[0m /api/user returned {email!r} provider={d.get('provider')!r}")
    sys.exit(1)
PY
  [ $? -eq 0 ] || fails=$((fails + 1))
else
  fail "JWT not issued"
fi

# ── 11. Logout mirrors the single login (RP-initiated end session) ─────────
LO_OUT="$(c -b "$JAR" -H "Authorization: Bearer ${TOKEN:-}" -o "$BODY" -w '%{http_code}' -X POST "$BASE_URL/api/auth/logout")"
check "logout succeeds" "$LO_OUT" "200"
if python3 -c '
import json,sys
d=json.load(open(sys.argv[1]))
u=d.get("redirect") or d.get("logoutUrl") or ""
sys.exit(0 if "protocol/openid-connect/logout" in u else 1)
' "$BODY"; then
  pass "logout routes through Keycloak end-session"
else
  echo "  WARN logout did not return a Keycloak end-session URL"
fi

echo "== $fails failure(s) =="
exit $((fails > 0))
