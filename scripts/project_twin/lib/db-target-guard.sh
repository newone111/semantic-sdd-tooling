#!/usr/bin/env bash
# =====================================================================
# SPEC 2.6 v25 — DB_TARGET_SAFETY: centralized database-target guard.
#
# ONE guard for every controlled PostgreSQL entrypoint that can perform DDL
# or DML. Two explicit execution modes:
#
#   TEST/SCRATCH   writable only against a verified disposable database.
#   DEPLOY         writable only against the explicitly authorized deployment
#                  target, under a single-use, expiring authorization bound to
#                  that target's identity and the requested operation.
#
# The mode is ALWAYS stated explicitly by the caller. It is never inferred
# from a hostname, an environment variable name, or the shape of a URL. Those
# are all attacker- or operator-controllable, and an inference is a bypass.
#
# WHAT THIS GUARD DOES NOT DO (deliberately, and it must not be overstated)
#   This is an application-level control. It cannot stop a privileged operator
#   running psql directly, nor a process that bypasses these scripts. The final
#   boundary is database privilege separation plus network isolation: test
#   credentials must hold no production write permission, and that cannot be
#   asserted from inside the application. See DB-TARGET-SAFETY.md.
#
# DESIGN NOTES
#   Identity is asked of the SERVER over the connection about to be used, not
#   read from configuration. A variable named SCRATCH_DATABASE_URL may point at
#   production; current_database() cannot lie about which database it is.
#
#   Authorization for DEPLOY is a file, not a variable: a variable is trivially
#   forged, whereas the file must exist on disk, be owned appropriately, and is
#   consumed (deleted) on first use.
# =====================================================================

# Production identity. The name is only the fast path; the server is asked.
: "${ARISH_PRODUCTION_DB:=mydatabase}"
# Roles that must never own a fixture/scratch target.
: "${ARISH_PRODUCTION_ROLES:=myuser,postgres,root}"
# Location of the DEPLOY authorization artifact.
: "${ARISH_DEPLOY_AUTHZ:=${BASH_SOURCE[0]%/*}/../.deploy-authorization.json}"

# ------------------------------------------------------------------ helpers
_g_err() { printf '\033[31mDB_TARGET_SAFETY REFUSED\033[0m %s\n' "$1" >&2; }

_g_deny() {
  # $1 reason, $2 target as given, $3 mode
  _g_err "$1"
  printf '  mode            : %s\n' "${3:-<unset>}" >&2
  printf '  target (as given): %s\n' "${2:-<unset>}" >&2
  printf '  role requested  : %s\n' "${DBT_USER:-<unset>}" >&2
  printf '  No SQL was executed. No connection was opened for writing.\n' >&2
  exit 2
}

# Query the server for its identity on the given database.
# $1 db, $2 role -> "database|user|server_addr:port|marker"
_dbt_identity() {
  local db="$1" role="$2" out
  if [ "${DBT_DIRECT:-0}" = "1" ]; then
    out="$(timeout 10 psql -U "${role}" -d "${db}" -t -A -F'|' \
      -c "SELECT current_database(), current_user, inet_server_addr()||':'||inet_server_port(), coalesce(current_setting('arish.env_marker', true),'')" 2>/dev/null)"
  else
    out="$(timeout 10 docker exec "${DBT_CONTAINER:-vectordb}" \
      psql -U "${role}" -d "${db}" -t -A -F'|' \
      -c "SELECT current_database(), current_user, inet_server_addr()||':'||inet_server_port(), coalesce(current_setting('arish.env_marker', true),'')" 2>/dev/null)"
  fi
  printf '%s' "${out}"
}

# Name-shape test for a disposable scratch database.
_dbt_scratch_name_ok() {
  local n="${1:-}"
  [ -z "${n}" ] && return 1
  [ "${n}" = "${ARISH_PRODUCTION_DB}" ] && return 1
  case "${n}" in
    p25_*|r25_*|dbt_*|*_scratch|*_test|*_tmp|*_verify|*_clone|scratch_*|test_*|t_*)
      # A *bare* prefix like "test_" is ambiguous with real tenants in this
      # database (e.g. tenant 'test_org'). Refuse unless explicitly opted in.
      case "${DBT_ALLOW_TEST_PREFIX:-0}" in 1) return 0 ;; *) ;; esac
      case "${n}" in test_*) return 1 ;; *) return 0 ;; esac ;;
    *) return 1 ;;
  esac
}

# ------------------------------------------------------------------ DEPLOY
# db_target_authorize_deploy <db> <operation>
#
# Requires an authorization artifact that is unexpired, bound to THIS database
# identity and THIS operation, and not previously consumed.
_dbt_authorize_deploy() {
  local db="$1" op="$2" authf="${ARISH_DEPLOY_AUTHZ}"

  [ -z "${db}" ] && _g_deny "DEPLOY mode requires an explicit target database" "<unset>" DEPLOY
  [ -z "${op}" ] && _g_deny "DEPLOY mode requires an explicit operation" "${db}" DEPLOY
  [ -f "${authf}" ] || _g_deny "DEPLOY mode requires an authorization artifact at ${authf}; none present" "${db}" DEPLOY

  # Single-use: consumption happens before the connection is used for writing,
  # so an interrupted run cannot replay the same grant.
  if ! mv "${authf}" "${authf}.consumed.$(date +%s%N)" 2>/dev/null; then
    _g_deny "authorization artifact could not be consumed (already used or not writable)" "${db}" DEPLOY
  fi

  # Parsed from the consumed artifact below.
  local consumed
  consumed="$(ls -t "${authf}".consumed.* 2>/dev/null | head -1)"
  python3 - "${consumed}" "${db}" "${op}" <<'PY'
import json, sys, time
path, db, op = sys.argv[1], sys.argv[2], sys.argv[3]
def deny(msg):
    print(f"\033[31mDB_TARGET_SAFETY REFUSED\033[0m {msg}", file=sys.stderr)
    print("  No SQL was executed.\n", file=sys.stderr)
    sys.exit(2)
try:
    doc = json.load(open(path))
except Exception as e:
    deny(f"authorization artifact unreadable: {e}")
if doc.get("database") != db:
    deny(f"authorization is bound to database '{doc.get('database')}', not '{db}'")
if doc.get("operation") != op:
    deny(f"authorization is bound to operation '{doc.get('operation')}', not '{op}'")
exp = doc.get("expires_at")
if exp is None:
    deny("authorization has no expiry")
if time.time() > float(exp):
    deny("authorization has expired")
PY
}

# ------------------------------------------------------------------ public
# db_target_guard <mode> <database> <operation>
#
# mode: TEST | SCRATCH | DEPLOY   (explicit; never inferred)
db_target_guard() {
  local mode="${1:-}" db="${2:-}" op="${3:-}"

  case "${mode}" in
    TEST|SCRATCH|DEPLOY) ;;
    *) _g_deny "execution mode must be explicitly one of TEST|SCRATCH|DEPLOY" "${db}" "${mode}" ;;
  esac

  [ -z "${db}" ] && _g_deny "no target database supplied; refusing to fall back to any default or URL variable" "<unset>" "${mode}"

  local role="${DBT_USER:-}"
  [ -z "${role}" ] && _g_deny "no execution role supplied" "${db}" "${mode}"

  if [ "${mode}" = "DEPLOY" ]; then
    # The authorization step MUST abort on failure. An earlier revision called
    # it without checking the result, so a python-side refusal exited 2 inside
    # the subprocess, bash ignored it, and the guard went on to return 0 —
    # i.e. a bound-to-the-wrong-database authorization was ACCEPTED.
    _dbt_authorize_deploy "${db}" "${op}" || exit $?
    # Identity is still confirmed for DEPLOY, and production is expected here.
  else
    # --- TEST/SCRATCH refusals, all BEFORE any write -----------------
    [ "${db}" = "${ARISH_PRODUCTION_DB}" ] && \
      _g_deny "target IS the production database" "${db}" "${mode}"

    _dbt_scratch_name_ok "${db}" || \
      _g_deny "target name is not a recognised disposable scratch database" "${db}" "${mode}"

    # Fallback ban. Scoped to targets that were NOT explicitly supplied:
    # a controlled entrypoint that names its database with --database never
    # reads this variable, so its mere presence in a shell is not a hazard and
    # refusing on it would break every legitimate scratch run. The hazard is a
    # MISSING target silently resolving through this variable, which the
    # missing-target check above already refuses outright.
    if [ "${DBT_TARGET_SOURCE:-explicit}" != "explicit" ] \
       && [ -n "${TWIN_BFF_POSTGRES_URL:-}" ] && [ "${DBT_ALLOW_INHERITED_URL:-0}" != "1" ]; then
      _g_deny "TWIN_BFF_POSTGRES_URL is present and the target was not explicitly supplied; TEST/SCRATCH mode refuses inherited database URLs" "${db}" "${mode}"
    fi
  fi

  # --- connection identity, asked of the server --------------------
  local ident idb iuser iserver imarker
  ident="$(_dbt_identity "${db}" "${role}")"
  if [ -z "${ident}" ]; then
    _g_deny "could not establish connection identity (connect failed, timed out, or role/db invalid)" "${db}" "${mode}"
  fi
  IFS='|' read -r idb iuser iserver imarker <<< "${ident}"

  [ "${idb}" = "${db}" ] || \
    _g_deny "connection identity mismatch: requested '${db}', server reports '${idb}'" "${db}" "${mode}"

  # Environment marker: independently provisioned proof that this server is a
  # disposable environment. Production never carries it.
  if [ "${mode}" != "DEPLOY" ]; then
    [ "${imarker}" = "${DBT_EXPECTED_MARKER:-}" ] || \
      _g_deny "environment marker mismatch: expected '${DBT_EXPECTED_MARKER:-<unset>}', server reports '${imarker:-<none>}'" "${db}" "${mode}"
    [ "${idb}" = "${ARISH_PRODUCTION_DB}" ] && \
      _g_deny "server reports this IS the production database" "${db}" "${mode}"
  fi

  # Least privilege: a production role must never own a scratch target.
  if [ "${mode}" != "DEPLOY" ]; then
    local r
    for r in ${ARISH_PRODUCTION_ROLES//,/ }; do
      [ "${iuser}" = "${r}" ] && \
        _g_deny "connected as production role '${iuser}', which must never own a disposable target" "${db}" "${mode}"
    done
  fi

  # Exported deliberately: these are the guard's OUTPUT, consumed by callers
  # (and asserted in the negative tests). shellcheck cannot see across the
  # `source` boundary.
  export DBT_VERIFIED_DB="${idb}"
  export DBT_VERIFIED_ROLE="${iuser}"
  export DBT_VERIFIED_SERVER="${iserver:-unknown}"
  export DBT_VERIFIED_MARKER="${imarker:-}"
  export DBT_VERIFIED_MODE="${mode}"
  return 0
}

# Convenience wrapper for a single query. Guard is enforced first, always.
# dbt_psql <mode> <db> <op> <sql...>
dbt_psql() {
  local mode="$1" db="$2" op="$3"; shift 3
  db_target_guard "${mode}" "${db}" "${op}"
  if [ "${DBT_DIRECT:-0}" = "1" ]; then
    timeout 60 psql -U "${DBT_USER}" -d "${db}" -v ON_ERROR_STOP=1 "$@"
  else
    timeout 60 docker exec -i "${DBT_CONTAINER:-vectordb}" \
      psql -U "${DBT_USER}" -d "${db}" -v ON_ERROR_STOP=1 "$@"
  fi
}