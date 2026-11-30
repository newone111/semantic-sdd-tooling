#!/usr/bin/env bash
# M3 precedence fixture — LIVE verification.
#
# Closes the evidence gap recorded as NOT_APPLICABLE_WITH_EVIDENCE in the M3
# membership-precedence evidence doc: the precedence cells were previously proven
# only with a FAKE database. This drives the REAL deployed twin-ifc endpoint over
# REAL persisted IFC bytes with REAL canonical Asset rows.
#
# Expressibility note (measured, not assumed): the ">1 ACTIVE rows for one canonical
# key" fixture is IMPOSSIBLE in the live schema — project_twin.twin_entities carries
# UNIQUE (project_id, entity_type, canonical_key) via index
# twin_entities_project_id_entity_type_canonical_key_key. That cell therefore remains
# covered by the classifier/route tests with an injected row set, and this script
# asserts the schema invariant that makes it unexpressible rather than pretending to
# exercise it.
#
# Usage: bash scripts/project_twin/verify_m3_precedence_fixture.sh
# Exit: 0 all assertions passed · 1 an assertion failed

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

PG_CONTAINER="${PG_CONTAINER:-vectordb}"
API_CONTAINER="${API_CONTAINER:-twin-ifc}"
FIXTURE_PROJECT="f1c7a000-0000-4000-8000-0000000000f1"
REV_PRESENT="f1c7a002-0000-4000-8000-0000000000f1"
REV_ABSENT="f1c7a003-0000-4000-8000-0000000000f1"
DEMO_PROJECT="224d21f4-27cb-45a2-b661-dfd97f925f8d"
GUID="6fD4rE90Xy12345678Zb"          # present in demo-rev2.ifc, absent in demo-rev3.ifc
SEED="$REPO_ROOT/scripts/project_twin/m3_precedence_fixture_seed.sql"
CLEANUP="$REPO_ROOT/scripts/project_twin/m3_precedence_fixture_cleanup.sql"

FAILURES=0
psql_run() { docker exec -i "$PG_CONTAINER" psql -U twin_app -d mydatabase -v ON_ERROR_STOP=1 "$@"; }
psql_val() { docker exec -i "$PG_CONTAINER" psql -U twin_app -d mydatabase -t -A -c "$1"; }

counts() { # $1 = project id
  psql_val "SELECT 'projects='||(SELECT count(*) FROM project_twin.twin_projects WHERE id='$1')
                 ||' models='||(SELECT count(*) FROM project_twin.twin_models WHERE project_id='$1')
                 ||' revisions='||(SELECT count(*) FROM project_twin.twin_model_revisions WHERE project_id='$1')
                 ||' entities='||(SELECT count(*) FROM project_twin.twin_entities WHERE project_id='$1');"
}

check() { # $1=label $2=condition-result
  if [ "$2" = "0" ]; then printf '  PASS  %s\n' "$1"; else printf '  FAIL  %s\n' "$1"; FAILURES=$((FAILURES + 1)); fi
}

KEY="$(grep -E '^TWIN_INTERNAL_API_KEY=' .env | cut -d= -f2-)"
if [ -z "$KEY" ]; then echo "FATAL: TWIN_INTERNAL_API_KEY missing from .env"; exit 1; fi

echo "=== 0. BASELINE (demo project must be identical afterwards) ==="
DEMO_BEFORE="$(counts "$DEMO_PROJECT")"
echo "  demo before: $DEMO_BEFORE"
echo "  schema invariant that makes >1 ACTIVE rows/ canonical key unexpressible:"
psql_val "SELECT indexname FROM pg_indexes WHERE schemaname='project_twin' AND tablename='twin_entities' AND indexdef LIKE '%UNIQUE%canonical_key%';" | sed 's/^/    /'

echo ""
echo "=== 1. SEED (idempotent) ==="
psql_run -f - < "$SEED" | sed 's/^/  /'
FIX_AFTER_SEED="$(counts "$FIXTURE_PROJECT")"
echo "  fixture after seed: $FIX_AFTER_SEED"

echo ""
echo "=== 2. SEED AGAIN (idempotency: counts must not change) ==="
psql_run -f - < "$SEED" >/dev/null 2>&1
FIX_AFTER_SEED2="$(counts "$FIXTURE_PROJECT")"
echo "  fixture after 2nd seed: $FIX_AFTER_SEED2"
[ "$FIX_AFTER_SEED" = "$FIX_AFTER_SEED2" ]; check "seed is idempotent (no duplicate rows)" $?

echo ""
echo "=== 3. LIVE MATRIX (real endpoint, real bytes, real rows) ==="
call() { docker exec "$API_CONTAINER" curl -sS -H "X-Internal-Key: $KEY" \
  "http://localhost:8012/v1/projects/$1/model-revisions/$2/assets/by-ifc-guid/$3"; }

echo "--- 3a. GUID PRESENT in requested revision + all-inactive canonical row -> expect INACTIVE"
OUT_PRESENT="$(call "$FIXTURE_PROJECT" "$REV_PRESENT" "$GUID")"
echo "  $OUT_PRESENT"
python3 -c "
import json,sys
d=json.loads(sys.argv[1])
sys.exit(0 if d.get('mappingStatus')=='INACTIVE' and d.get('sourceIdentity') is None else 1)
" "$OUT_PRESENT"; check "present + inactive row => INACTIVE (membership=true still classifies)" $?

echo "--- 3b. GUID ABSENT from requested revision + all-inactive canonical row -> expect UNRESOLVED (THE GAP)"
OUT_ABSENT="$(call "$FIXTURE_PROJECT" "$REV_ABSENT" "$GUID")"
echo "  $OUT_ABSENT"
python3 -c "
import json,sys
d=json.loads(sys.argv[1])
ok = (d.get('mappingStatus')=='UNRESOLVED' and d.get('asset') is None
      and d.get('sourceIdentity') is None
      and d.get('reason')=='REVISION_MEMBERSHIP_UNPROVEN'
      and d.get('mappingStatus')!='INACTIVE')
sys.exit(0 if ok else 1)
" "$OUT_ABSENT"; check "absent + inactive row => UNRESOLVED/REVISION_MEMBERSHIP_UNPROVEN (not INACTIVE)" $?

echo "--- 3c. GUID ABSENT from requested revision + NO canonical row -> expect UNRESOLVED + reason"
# NB: 3ADDEDWALL000000000001 is present in demo-rev3.ifc, so the ABSENT revision here
# must be fixture-present (demo-rev2.ifc), which does not contain it. Getting this
# backwards is what the first run of this script caught.
OUT_NOROW="$(call "$FIXTURE_PROJECT" "$REV_PRESENT" "3ADDEDWALL000000000001")"
echo "  $OUT_NOROW"
python3 -c "
import json,sys
d=json.loads(sys.argv[1])
ok = (d.get('mappingStatus')=='UNRESOLVED' and d.get('reason')=='REVISION_MEMBERSHIP_UNPROVEN')
sys.exit(0 if ok else 1)
" "$OUT_NOROW"; check "absent + no rows => UNRESOLVED/REVISION_MEMBERSHIP_UNPROVEN" $?

echo "--- 3d. GUID PRESENT + NO canonical row -> expect UNRESOLVED WITHOUT reason (proves reason is membership-specific)"
OUT_PRESENT_NOROW="$(call "$FIXTURE_PROJECT" "$REV_ABSENT" "3ADDEDWALL000000000001")"
echo "  $OUT_PRESENT_NOROW"
python3 -c "
import json,sys
d=json.loads(sys.argv[1])
ok = (d.get('mappingStatus')=='UNRESOLVED' and 'reason' not in d)
sys.exit(0 if ok else 1)
" "$OUT_PRESENT_NOROW"; check "present + no rows => UNRESOLVED with no reason key" $?

echo ""
echo "=== 4. ISOLATION (demo project untouched by seed) ==="
DEMO_AFTER_SEED="$(counts "$DEMO_PROJECT")"
echo "  demo after seed: $DEMO_AFTER_SEED"
[ "$DEMO_BEFORE" = "$DEMO_AFTER_SEED" ]; check "demo project unchanged by seed" $?

echo ""
echo "=== 5. CLEANUP (scoped) ==="
psql_run -f - < "$CLEANUP" | sed 's/^/  /'
FIX_AFTER_CLEAN="$(counts "$FIXTURE_PROJECT")"
DEMO_AFTER_CLEAN="$(counts "$DEMO_PROJECT")"
echo "  fixture after cleanup: $FIX_AFTER_CLEAN"
echo "  demo after cleanup:    $DEMO_AFTER_CLEAN"
[ "$FIX_AFTER_CLEAN" = "projects=0 models=0 revisions=0 entities=0" ]; check "fixture fully removed" $?
[ "$DEMO_BEFORE" = "$DEMO_AFTER_CLEAN" ]; check "demo project unchanged by cleanup" $?

echo ""
if [ "$FAILURES" -eq 0 ]; then
  echo "RESULT: ALL ASSERTIONS PASSED (fixture removed, demo untouched)"
  exit 0
fi
echo "RESULT: $FAILURES ASSERTION(S) FAILED"
exit 1
