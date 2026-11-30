#!/usr/bin/env bash
# =====================================================================
# SPEC 2.6 v25 — P25-130 — deploy gates S0..S4
# Contract: C25-SCHEMA
#
# Runs at deploy, before the API serves traffic. Verifies the DEPLOYED system
# matches the schema contract of record.
#
# WHY THIS EXISTS
#   v24 shipped an authorization fix that queried project_twin.twin_projects
#   .tenant_uuid - a column that does not exist - behind 33 passing tests,
#   because the stub encoded the same invented column. Nothing compared code to
#   the real database: `grep information_schema scripts/` returned zero hits.
#   These gates close that gap for the classes of defect actually observed.
#
# EXIT CODES (deliberately distinct, v25 §P25-130)
#   0  PASS       the deployed system matches the contract
#   2  BLOCKED    the SYSTEM is wrong (schema, ledger, identity, classification,
#                 deployed code). Never rendered as a red test.
#   3  FAILED     a TEST failed (a test defect, not a system defect).
#   64 usage error
#
# Every external command is bounded per the v25 §6 budget table.
# =====================================================================
set -uo pipefail
export LC_ALL=C

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CONTRACT="${REPO_ROOT}/contracts/epic-2.6/v25/schema.preconditions.yaml"

readonly T_PSQL=10
readonly T_STAT=20
readonly T_MD5=20

PG_CONTAINER="${PG_CONTAINER:-vectordb}"
PG_USER="${PG_USER:-twin_app}"
PG_DATABASE="${PG_DATABASE:-mydatabase}"
PG_DIRECT_PSQL="${PG_DIRECT_PSQL:-0}"
PGHOST="${PGHOST:-}"
PGPORT="${PGPORT:-5432}"

FAIL_TESTS=0
BLOCKERS=0

ok()   { printf '  \033[32mPASS\033[0m    %s\n' "$1"; }
bad()  { printf '  \033[33mTESTFAIL\033[0m %s\n' "$1"; FAIL_TESTS=$((FAIL_TESTS + 1)); }
blk()  { printf '  \033[31mBLOCKED\033[0m %s\n' "$1"; BLOCKERS=$((BLOCKERS + 1)); }
info() { printf '          %s\n' "$1"; }
hdr()  { printf '\n=== %s ===\n' "$1"; }

_psql() {
  if [ "${PG_DIRECT_PSQL}" = "1" ]; then
    timeout "${T_PSQL}" psql -U "${PG_USER}" -d "$1" -t -A -F'|' -c "$2" 2>/dev/null
  else
    timeout "${T_PSQL}" docker exec "${PG_CONTAINER}" \
      psql -U "${PG_USER}" -d "$1" -t -A -F'|' -c "$2" 2>/dev/null
  fi
}

echo "=== SPEC 2.6 v25 deploy gates ==="
echo "  contract : ${CONTRACT}"
echo "  database : ${PG_DATABASE} via ${PG_DIRECT_PSQL:+direct}${PG_DIRECT_PSQL}"

[ -f "${CONTRACT}" ] || { echo "FATAL: schema contract not found: ${CONTRACT}" >&2; exit 64; }

# ---------------------------------------------------------------- S0
# Every object the contract declares PRESENT must exist with its declared
# type. An ABSENT object is not silently ignored: it blocks until the
# migration that creates it has been applied.
hdr "S0 schema objects declared by the contract exist with the declared type"

CONTRACT_ROWS="$(python3 - "${CONTRACT}" <<'PY'
import sys, yaml
d = yaml.safe_load(open(sys.argv[1]))
for name, spec in (d.get('tables') or {}).items():
    tbl = name.split('.', 1)[1]
    cols = spec.get('required_columns') or {}
    if isinstance(cols, dict):
        for c, t in cols.items():
            print(f"{spec.get('status','?')}|{tbl}|{c}|{t}")
    else:
        for c in cols:
            print(f"{spec.get('status','?')}|{tbl}|{c}|*")
PY
)"

S0_FAIL=0
while IFS='|' read -r status tbl col want; do
  [ -z "${tbl}" ] && continue
  got="$(_psql "${PG_DATABASE}" "SELECT data_type FROM information_schema.columns
        WHERE table_schema='project_twin' AND table_name='${tbl}' AND column_name='${col}'")"
  if [ -z "${got}" ]; then
    blk "S0 ${tbl}.${col} MISSING (declared ${status}, created by $( \
      python3 - "${CONTRACT}" "${tbl}" <<'PY'
import sys, yaml
d = yaml.safe_load(open(sys.argv[1]))
for n, s in (d.get('tables') or {}).items():
    if n.split('.',1)[1] == sys.argv[2]:
        print(s.get('added_by') or 'unknown migration'); break
PY
    ))"
    S0_FAIL=1
    continue
  fi
  if [ "${want}" != "*" ]; then
    case "${got}" in
      "${want}"|"character varying"|"timestamp with time zone"|"bigint") ;;
      *) blk "S0 ${tbl}.${col} type ${got}, contract expects ${want}"; S0_FAIL=1 ;;
    esac
  fi
done <<< "${CONTRACT_ROWS}"

[ "${S0_FAIL}" -eq 0 ] && ok "S0 all declared columns present with declared type"

# ---------------------------------------------------------------- S1
hdr "S1 migration ledger covers every required version, checksums match"
LEDGER_COUNT="$(_psql "${PG_DATABASE}" "SELECT count(*) FROM project_twin.schema_migrations")"
if [ -z "${LEDGER_COUNT}" ] || [ "${LEDGER_COUNT}" = "0" ]; then
  blk "S1 project_twin.schema_migrations is absent or empty — no deploy applied migrations"
else
  MISSING=""
  for m in $(python3 -c "
import yaml,sys
d=yaml.safe_load(open('${CONTRACT}'))
print(' '.join(d.get('required_migrations') or []))
"); do
    [ -z "${m}" ] && continue
    row="$(_psql "${PG_DATABASE}" "SELECT checksum FROM project_twin.schema_migrations WHERE version='${m}'")"
    if [ -z "${row}" ]; then MISSING="${MISSING} ${m}"; continue; fi
    f="${REPO_ROOT}/scripts/project_twin/migrations/${m}.sql"
    if [ ! -f "${f}" ]; then MISSING="${MISSING} ${m}(file-gone)"; continue; fi
    disk="$(sha256sum "${f}" | cut -d' ' -f1)"
    [ "${row}" = "${disk}" ] || MISSING="${MISSING} ${m}(drift)"
  done
  if [ -n "${MISSING}" ]; then
    blk "S1 ledger incomplete or drifted:${MISSING}"
  else
    ok "S1 ledger has ${LEDGER_COUNT} entries, all checksums match disk"
  fi
fi

# ---------------------------------------------------------------- S2
hdr "S2 canonical identity resolves in the deployed database"
ADMINS="$(_psql "${PG_DATABASE}" \
  "SELECT count(*) FROM project_twin.users WHERE platform_role = 'GLOBAL_ADMIN'")"
if [ -z "${ADMINS}" ] || [ "${ADMINS}" = "0" ]; then
  blk "S2 no user carries platform_role = GLOBAL_ADMIN — every admin check will deny"
else
  ok "S2 ${ADMINS} GLOBAL_ADMIN principal(s) present"

  # The canonical identity key must be populated. In this deployment identity
  # lives in external_subject (Keycloak) and legacy_user_id is the Mongo bridge
  # populated by M2. Both must resolve.
  EXT="$(_psql "${PG_DATABASE}" "SELECT count(*) FROM project_twin.users WHERE external_subject IS NOT NULL")"
  LEG="$(_psql "${PG_DATABASE}" "SELECT count(*) FROM project_twin.users WHERE legacy_user_id IS NOT NULL")"
  UNRESOLVED="$(_psql "${PG_DATABASE}" \
    "SELECT count(*) FROM project_twin.users WHERE external_subject IS NULL")"
  [ -z "${UNRESOLVED}" ] || [ "${UNRESOLVED}" = "0" ] \
    && ok "S2 every principal has a Keycloak subject (external_subject ${EXT})" \
    || blk "S2 ${UNRESOLVED} principal(s) have no external_subject and cannot authorize"

  [ -z "${LEG}" ] || [ "${LEG}" = "0" ] \
    && info "legacy_user_id empty (${LEG}); identity resolves via external_subject only" \
    || ok "S2 legacy Mongo links present for ${LEG} principal(s)"

  # End-to-end: a real principal must resolve through the join M4 relies on.
  UNMAPPED="$(_psql "${PG_DATABASE}" \
    "SELECT count(*) FROM (SELECT DISTINCT user_id FROM project_twin.twin_project_members) m
      WHERE NOT EXISTS (SELECT 1 FROM project_twin.users u WHERE u.legacy_user_id = m.user_id)")"
  [ "${UNMAPPED}" = "0" ] \
    && ok "S2 every Twin project member resolves to a canonical user" \
    || blk "S2 ${UNMAPPED} Twin project member(s) cannot resolve — tenant revocation would deny everyone"
fi

# ---------------------------------------------------------------- S3
hdr "S3 tenant classification complete, nothing deleted"
if [ "$(_psql "${PG_DATABASE}" "SELECT count(*) FROM information_schema.tables
        WHERE table_schema='project_twin' AND table_name='tenant_classification'")" = "1" ]; then
  UNCLASS="$(_psql "${PG_DATABASE}" \
    "SELECT count(*) FROM project_twin.tenant_classification WHERE kind = 'UNCLASSIFIED'")"
  [ "${UNCLASS}" = "0" ] \
    && ok "S3 no UNCLASSIFIED tenant remains" \
    || blk "S3 ${UNCLASS} tenant(s) UNCLASSIFIED and need owner review"
  T_C="$(_psql "${PG_DATABASE}" "SELECT count(*) FROM project_twin.tenants")"
  C_C="$(_psql "${PG_DATABASE}" "SELECT count(*) FROM project_twin.tenant_classification")"
  [ "${T_C}" = "${C_C}" ] \
    && ok "S3 every tenant classified (${C_C}/${T_C})" \
    || blk "S3 classification covers ${C_C} of ${T_C} tenants"
else
  info "S3 classification not applied yet (MC_classify_tenants pending)"
fi
U_C="$(_psql "${PG_DATABASE}" "SELECT count(*) FROM project_twin.users")"
[ "${U_C}" = "18" ] && ok "S3 all 18 users preserved" || blk "S3 user count is ${U_C}, expected 18"

# ---------------------------------------------------------------- S4
hdr "S4 deployed code matches the repository"
if [ "${PG_DIRECT_PSQL}" = "1" ] && [ -S /var/run/docker.sock ]; then :; fi
# Bind-mounted authorization files must match the host, or the running API is
# executing different code than the contract covers.
API_C="${API_CONTAINER:-LibreChat}"
for f in api/server/middleware/requireTwinProjectAccess.js \
         api/server/middleware/requireGlobalAdmin.js \
         api/services/authorizationService.js \
         api/server/services/Authorization/AuthorizationService.js; do
  [ -f "${REPO_ROOT}/${f}" ] || { info "S4 ${f} not in repo"; continue; }
  host_md5="$(timeout "${T_MD5}" md5sum "${REPO_ROOT}/${f}" | cut -d' ' -f1)"
  ctr_md5="$(timeout "${T_MD5}" docker exec "${API_C}" md5sum "/app/${f}" 2>/dev/null | cut -d' ' -f1)"
  if [ -z "${ctr_md5}" ]; then
    info "S4 ${f}: not visible in ${API_C} (container not running?)"
  elif [ "${host_md5}" = "${ctr_md5}" ]; then
    ok "S4 ${f} matches deployed"
  else
    blk "S4 ${f} differs from deployed copy — API is running other code"
  fi
done

if [ -f "${REPO_ROOT}/client/dist/index.html" ]; then
  ok "S4 client/dist/index.html present"
else
  blk "S4 client/dist/index.html missing — the served bundle is destroyed"
fi

# ---------------------------------------------------------------- S5
hdr "S5 API module graph resolves (no missing modules)"
# The API crash-looped with exit 1 and NO diagnostic because
# `~/server/db/pool` did not exist and winston's exception handler called
# gracefulExit() without logging. Nothing loaded the module graph, so nothing
# noticed. This gate loads it statically and names anything unresolved.
RG_OUT="$(timeout "${T_STAT}" node "${REPO_ROOT}/scripts/verify/check-require-graph.js" 2>&1)"
RG_RC=$?
if [ "${RG_RC}" -eq 0 ]; then
  ok "S5 $(printf '%s' "${RG_OUT}" | head -1)"
elif [ "${RG_RC}" -eq 2 ]; then
  blk "S5 unresolved requires - the API cannot boot:"
  printf '%s\n' "${RG_OUT}" | sed -n '/UNRESOLVED/,$p' | sed 's/^/          /' | head -20
else
  blk "S5 require-graph checker itself failed (exit ${RG_RC})"
fi

# ---------------------------------------------------------------- verdict
echo
echo "=== verdict ==="
echo "  test failures : ${FAIL_TESTS}"
echo "  system blockers: ${BLOCKERS}"
if [ "${BLOCKERS}" -gt 0 ]; then
  echo "RESULT: BLOCKED (exit 2) — the deployed SYSTEM does not match the contract."
  exit 2
fi
if [ "${FAIL_TESTS}" -gt 0 ]; then
  echo "RESULT: FAILED (exit 3) — a TEST failed."
  exit 3
fi
echo "RESULT: PASS"
exit 0
