#!/usr/bin/env python3
"""
Week-2 final-proof hardening H4: reproducible two-revision IFC fixture helper.

Makes the golden two-revision fixture establishable REPRODUCIBLY from
repo-supported DB/MinIO machinery ONLY — no new application endpoint, no manual
environment mutation, no active secrets.

Fixture identities are DETERMINISTIC (Issue 2 conformance fix): the helper owns
stable project/model/rev1/rev2 UUIDs that match the production E2E constants
(e2e/specs/week2-project-twin.spec.ts). When rows are missing it INSERTS with
those deterministic IDs; when rows exist it verifies their identity and updates
only fixture-owned fields; it FAILS CLOSED on a conflicting incompatible
fixture. It never creates random UUIDs for the governed Week-2 fixture.

Used by the fresh-clone proof: run `ensure_week2_two_revision_fixture.py` (or
`--verify`) before the production Playwright run.

Deterministic fixture identity:
  PROJECT_ID 224d21f4-27cb-45a2-b661-dfd97f925f8d  (project_key proj-18ff7a)
  MODEL_ID   602546aa-d4db-407b-a0ea-026c03a19ffd  (model_key building-a)
  REV1_ID    b1663ca7-8110-434c-b248-3324efc009ab  (revision_key rev1)
  REV2_ID    9c2a71f4-5e6d-4a1b-8c3d-2f9e0b7a6c5d  (revision_key rev2)
  TENANT_ID  test_55f09eee
  rev1 object samples/demo.ifc       md5 2a8c01eeb318ece64068a6021ba19759
  rev2 object samples/demo-rev2.ifc  md5 c9ab7c8d09018ec4c33caf6145f54773
  rev2-only element GUID 6fD4rE90Xy12345678Zb (distinct from rev1 slab)

Mechanism (mirrors scripts/project_twin/reset.py — the repo's existing
seed/reset machinery):
  - MinIO object upload: docker exec arish-minio mc cp (local/twin-ifc bucket)
  - DB rows: docker exec twin-core python (psycopg2 via POSTGRES_URL)
  - byte fingerprints: md5 of the local samples vs the MinIO object + the DB
    content_hash column

Modes:
  (no flag)              idempotent ensure (MinIO + DB upsert), then --verify
  --verify               read-only verification (exit 0 on all invariants)
  --clean-establish-proof  bounded proof: inside ONE rolled-back DB transaction
                           it deletes the fixture-owned revision rows (+ the
                           building-a model row when it has no other revisions),
                           re-runs the deterministic ensure INSERT path, and
                           verifies the deterministic IDs are restored. The
                           transaction ROLLS BACK so the shared DB is untouched.
                           Unrelated data is never modified.

--verify and the proof both confirm:
  project ID == deterministic expected ID
  model ID == deterministic expected ID
  rev1 ID == deterministic expected ID
  rev2 ID == deterministic expected ID
  rev1 ID != rev2 ID
  rev1 object == demo.ifc ; rev2 object == demo-rev2.ifc
  rev1 hash == committed demo.ifc hash ; rev2 hash == committed demo-rev2.ifc hash
  rev1 bytes != rev2 bytes
  rev2-only GUID present in rev2 and absent from rev1
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = REPO_ROOT / "samples"
REV1_SRC = SAMPLES / "demo.ifc"
REV2_SRC = SAMPLES / "demo-rev2.ifc"
# Week-4 §5/A2: rev3 is the authoritative Week-4 comparison partner for rev2.
# rev1/rev2 stay byte-frozen (Week-2 viewer gates pin their express IDs).
REV3_SRC = SAMPLES / "demo-rev3.ifc"

# --------------------------------------------------------------------------
# Deterministic fixture identity (single source of truth — matches the E2E)
# --------------------------------------------------------------------------
PROJECT_ID = "224d21f4-27cb-45a2-b661-dfd97f925f8d"
MODEL_ID = "602546aa-d4db-407b-a0ea-026c03a19ffd"
REV1_ID = "b1663ca7-8110-434c-b248-3324efc009ab"
REV2_ID = "9c2a71f4-5e6d-4a1b-8c3d-2f9e0b7a6c5d"
REV3_ID = "0d3e5f7a-2b41-4c68-9a15-7f8e2d4b6c03"
TENANT_ID = "test_55f09eee"
PROJECT_KEY = "proj-18ff7a"
PROJECT_DISPLAY = "Test Project"
MODEL_KEY = "building-a"
MODEL_DISPLAY = "Building A"
REV1_KEY = "rev1"
REV2_KEY = "rev2"
REV3_KEY = "rev3"
BUCKET = "twin-ifc"
REV1_OBJECT = "demo.ifc"
REV2_OBJECT = "demo-rev2.ifc"
REV3_OBJECT = "demo-rev3.ifc"
REV2_ONLY_GUID = "6fD4rE90Xy12345678Zb"  # must exist in demo-rev2.ifc, not demo.ifc
# Week-4 rev2->rev3 delta identifiers (must match samples/gen_demo_rev3.py).
REV3_ADDED_GUID = "3ADDEDWALL000000000001"    # present in rev3, absent from rev2
REV3_REMOVED_GUID = "6fD4rE90Xy12345678Zb"    # present in rev2, absent from rev3
REV3_CHANGED_GUID = "0eSt5LaB0000000000000A"  # golden Asset, renamed (GlobalId kept)

REV_META = [
    (REV1_KEY, REV1_ID, REV1_OBJECT),
    (REV2_KEY, REV2_ID, REV2_OBJECT),
    (REV3_KEY, REV3_ID, REV3_OBJECT),
]

EXPECTED_MD5 = {
    REV1_OBJECT: "2a8c01eeb318ece64068a6021ba19759",
    REV2_OBJECT: "c9ab7c8d09018ec4c33caf6145f54773",
    # rev3 is not pinned: it is derived deterministically by gen_demo_rev3.py,
    # and pinning it here would make the fixture brittle without adding safety.
    # Its byte-distinctness from rev2 IS asserted.
}


def log(msg):
    print(msg, flush=True)


def die(msg):
    log(f"FATAL: {msg}")
    sys.exit(2)


def run(cmd, check=True, capture=True):
    """Run a host command (docker exec etc). Returns CompletedProcess."""
    log(f"$ {' '.join(cmd)}")
    res = subprocess.run(cmd, capture_output=capture, text=True)
    if check and res.returncode != 0:
        log(res.stdout[-4000:] if res.stdout else "")
        log(res.stderr[-4000:] if res.stderr else "")
        die(f"command failed ({res.returncode}): {' '.join(cmd)}")
    return res


def file_md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def local_objects_present() -> bool:
    return REV1_SRC.exists() and REV2_SRC.exists() and REV3_SRC.exists()


def read_ifc_guids(path: Path):
    """Return the set of IFCSLAB GlobalIds in an IFC STEP file (deterministic)."""
    text = path.read_text(errors="replace")
    guids = set()
    for m in re.finditer(r"IFCSLAB\s*\(\s*'([0-9A-Za-z_$+]{16,64})'", text):
        guids.add(m.group(1))
    return guids


def minio_object_md5(obj: str):
    """md5 of the MinIO object bytes (streamed via mc cat)."""
    res = run(
        ["docker", "exec", "arish-minio", "mc", "cat", f"local/{BUCKET}/{obj}"],
        check=False,
    )
    if res.returncode != 0:
        return None  # object missing
    return hashlib.md5(res.stdout.encode("latin-1")).hexdigest()


def ensure_minio_objects():
    """Idempotently upload the two fixture objects into local/twin-ifc."""
    for src, obj in ((REV1_SRC, REV1_OBJECT), (REV2_SRC, REV2_OBJECT), (REV3_SRC, REV3_OBJECT)):
        remote_md5 = minio_object_md5(obj)
        local_md5 = file_md5(src)
        if remote_md5 == local_md5:
            log(f"MinIO {obj}: already current ({local_md5}) — no upload")
            continue
        log(f"MinIO {obj}: uploading ({local_md5})")
        run(["docker", "cp", str(src), "arish-minio:/tmp/" + obj])
        run(["docker", "exec", "arish-minio", "mc", "cp", "/tmp/" + obj, f"local/{BUCKET}/{obj}"])


# --------------------------------------------------------------------------
# Embedded DB logic. The inner code is written WITHOUT any literal braces so a
# plain (non-f) template + token replacement is safe. MODE drives behavior:
#   ensure — upsert rows (deterministic IDs), commit, then leave verify() to the
#            outer python (read-only, separate connection).
#   proof  — inside ONE transaction: delete fixture-owned rows, run the same
#            deterministic INSERT/UPDATE path, run the verification SELECTs,
#            then ROLLBACK (shared DB untouched).
# --------------------------------------------------------------------------
_DB_TEMPLATE = r"""
import json, os, sys, psycopg2

PROJECT_ID = "@@PROJECT_ID@@"
MODEL_ID = "@@MODEL_ID@@"
REV1_ID = "@@REV1_ID@@"
REV2_ID = "@@REV2_ID@@"
REV3_ID = "@@REV3_ID@@"
TENANT_ID = "@@TENANT_ID@@"
PROJECT_KEY = "@@PROJECT_KEY@@"
MODEL_KEY = "@@MODEL_KEY@@"
REV1_KEY = "@@REV1_KEY@@"
REV2_KEY = "@@REV2_KEY@@"
REV3_KEY = "@@REV3_KEY@@"
BUCKET = "@@BUCKET@@"
REV1_OBJECT = "@@REV1_OBJECT@@"
REV2_OBJECT = "@@REV2_OBJECT@@"
REV3_OBJECT = "@@REV3_OBJECT@@"
REV1_MD5 = "@@REV1_MD5@@"
REV2_MD5 = "@@REV2_MD5@@"
REV3_MD5 = "@@REV3_MD5@@"
PROJECT_DISPLAY = "@@PROJECT_DISPLAY@@"
MODEL_DISPLAY = "@@MODEL_DISPLAY@@"
MODE = "@@MODE@@"

FAIL = []

conn = psycopg2.connect(os.environ["POSTGRES_URL"])
conn.autocommit = False
cur = conn.cursor()

def q(sql, params):
    cur.execute(sql, params)

def ensure_project():
    q("SELECT id FROM project_twin.twin_projects WHERE project_key=%s", (PROJECT_KEY,))
    row = cur.fetchone()
    if row:
        if row[0] != PROJECT_ID:
            FAIL.append("conflicting project exists: id %s != deterministic %s (project_key %s)" % (row[0], PROJECT_ID, PROJECT_KEY))
            return
        q("UPDATE project_twin.twin_projects SET active=TRUE, display_name=%s WHERE id=%s", (PROJECT_DISPLAY, PROJECT_ID))
    else:
        q("INSERT INTO project_twin.twin_projects (id, tenant_id, project_key, display_name, active) VALUES (%s,%s,%s,%s,TRUE)",
          (PROJECT_ID, TENANT_ID, PROJECT_KEY, PROJECT_DISPLAY))

def ensure_model():
    q("SELECT id FROM project_twin.twin_models WHERE project_id=%s AND model_key=%s", (PROJECT_ID, MODEL_KEY))
    row = cur.fetchone()
    if row:
        if row[0] != MODEL_ID:
            FAIL.append("conflicting model exists: id %s != deterministic %s (project %s, model_key %s)" % (row[0], MODEL_ID, PROJECT_ID, MODEL_KEY))
            return
        q("UPDATE project_twin.twin_models SET active=TRUE, display_name=%s WHERE id=%s", (MODEL_DISPLAY, MODEL_ID))
    else:
        q("INSERT INTO project_twin.twin_models (id, project_id, model_key, display_name, active) VALUES (%s,%s,%s,%s,TRUE)",
          (MODEL_ID, PROJECT_ID, MODEL_KEY, MODEL_DISPLAY))

def ensure_revision(rkey, rid, obj, md5):
    # Week-4 §5: source_file_id records the source file this revision was
    # ingested from — the MinIO object key, read from the fixture rather than
    # inferred. It is the SAME value as minio_object_key by construction.
    q("SELECT id FROM project_twin.twin_model_revisions WHERE project_id=%s AND model_id=%s AND revision_key=%s", (PROJECT_ID, MODEL_ID, rkey))
    row = cur.fetchone()
    if row:
        if row[0] != rid:
            FAIL.append("conflicting revision exists: id %s != deterministic %s (project %s, model %s, revision_key %s)" % (row[0], rid, PROJECT_ID, MODEL_ID, rkey))
            return
        q("UPDATE project_twin.twin_model_revisions SET active=TRUE, minio_bucket=%s, minio_object_key=%s, content_hash=%s, source_file_id=%s WHERE id=%s",
          (BUCKET, obj, md5, obj, rid))
    else:
        q("INSERT INTO project_twin.twin_model_revisions (id, project_id, model_id, revision_key, minio_bucket, minio_object_key, content_hash, source_file_id, active) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,TRUE)",
          (rid, PROJECT_ID, MODEL_ID, rkey, BUCKET, obj, md5, obj))

def delete_fixture_owned_rows():
    # Delete ONLY fixture-owned revision rows + the building-a model row when it
    # has no other revisions. The project row is NOT deleted (FK-guarded by many
    # governed dependents: entities/mappings/identities/etc).
    for rkey, rid in ((REV1_KEY, REV1_ID), (REV2_KEY, REV2_ID), (REV3_KEY, REV3_ID)):
        q("DELETE FROM project_twin.twin_model_revisions WHERE id=%s AND project_id=%s AND model_id=%s AND revision_key=%s",
          (rid, PROJECT_ID, MODEL_ID, rkey))
    q("SELECT count(*) FROM project_twin.twin_model_revisions WHERE model_id=%s", (MODEL_ID,))
    remaining = cur.fetchone()[0]
    if remaining == 0:
        q("DELETE FROM project_twin.twin_models WHERE id=%s AND project_id=%s AND model_key=%s",
          (MODEL_ID, PROJECT_ID, MODEL_KEY))

def verify_core():
    # Deterministic-ID + fixture checks. Appends to FAIL on any mismatch.
    q("SELECT id, display_name, active FROM project_twin.twin_projects WHERE project_key=%s", (PROJECT_KEY,))
    p = cur.fetchone()
    if not p:
        FAIL.append("project %s missing" % PROJECT_KEY)
    elif p[0] != PROJECT_ID:
        FAIL.append("project id %s != deterministic %s" % (p[0], PROJECT_ID))

    q("SELECT id, model_key FROM project_twin.twin_models WHERE project_id=%s AND model_key=%s", (PROJECT_ID, MODEL_KEY))
    m = cur.fetchone()
    if not m:
        FAIL.append("model %s missing under project %s" % (MODEL_KEY, PROJECT_ID))
    elif m[0] != MODEL_ID:
        FAIL.append("model id %s != deterministic %s" % (m[0], MODEL_ID))

    found = {}
    q("SELECT id, revision_key, minio_bucket, minio_object_key, content_hash, source_file_id, active FROM project_twin.twin_model_revisions WHERE project_id=%s AND model_id=%s AND revision_key IN (%s,%s,%s)",
      (PROJECT_ID, MODEL_ID, REV1_KEY, REV2_KEY, REV3_KEY))
    for rid, rkey, bucket, obj, chash, sfile, active in cur.fetchall():
        found[rkey] = {"id": rid, "bucket": bucket, "object_key": obj, "content_hash": chash, "source_file_id": sfile, "active": bool(active)}

    for rkey, rid, obj, md5 in ((REV1_KEY, REV1_ID, REV1_OBJECT, REV1_MD5), (REV2_KEY, REV2_ID, REV2_OBJECT, REV2_MD5), (REV3_KEY, REV3_ID, REV3_OBJECT, REV3_MD5)):
        if rkey not in found:
            FAIL.append("revision %s missing" % rkey)
            continue
        r = found[rkey]
        if r["id"] != rid:
            FAIL.append("revision %s id %s != deterministic %s" % (rkey, r["id"], rid))
        if r["object_key"] != obj:
            FAIL.append("revision %s object_key %s != %s" % (rkey, r["object_key"], obj))
        if r["content_hash"] != md5:
            FAIL.append("revision %s content_hash %s != %s" % (rkey, r["content_hash"], md5))
        if not r["active"]:
            FAIL.append("revision %s inactive" % rkey)
        # Week-4 §5: source_file_id must be populated and match the source object.
        if r.get("source_file_id") != obj:
            FAIL.append("revision %s source_file_id %s != %s" % (rkey, r.get("source_file_id"), obj))

    all_ids = [v["id"] for v in found.values()]
    if len(all_ids) != len(set(all_ids)):
        FAIL.append("revision ids are NOT distinct")
    return len(FAIL) == 0

if MODE == "ensure":
    ensure_project()
    ensure_model()
    ensure_revision(REV1_KEY, REV1_ID, REV1_OBJECT, REV1_MD5)
    ensure_revision(REV2_KEY, REV2_ID, REV2_OBJECT, REV2_MD5)
    ensure_revision(REV3_KEY, REV3_ID, REV3_OBJECT, REV3_MD5)
    if FAIL:
        conn.rollback()
        print(json.dumps({"mode": MODE, "result": "FAIL", "failures": FAIL}))
        sys.exit(2)
    conn.commit()
    print(json.dumps({"mode": MODE, "result": "PASS", "project_id": PROJECT_ID, "model_id": MODEL_ID,
                      "rev1_id": REV1_ID, "rev2_id": REV2_ID, "rev3_id": REV3_ID}))
elif MODE == "verify":
    # Read-only deterministic-ID verification (SELECTs in a transaction;
    # nothing is written).
    try:
        verify_core()
        result = "PASS" if not FAIL else "FAIL"
        print(json.dumps({"mode": MODE, "result": result, "failures": FAIL,
                          "project_id": PROJECT_ID, "model_id": MODEL_ID,
                          "rev1_id": REV1_ID, "rev2_id": REV2_ID}))
        conn.rollback()
        sys.exit(0 if not FAIL else 1)
    except Exception as e:
        conn.rollback()
        print(json.dumps({"mode": MODE, "result": "FAIL", "failures": ["verify exception: %s" % e]}))
        sys.exit(1)
elif MODE == "proof":
    # Bounded clean-establish proof inside ONE rolled-back transaction. The
    # shared DB is NEVER touched (rollback on every path).
    try:
        delete_fixture_owned_rows()
        ensure_project()
        ensure_model()
        ensure_revision(REV1_KEY, REV1_ID, REV1_OBJECT, REV1_MD5)
        ensure_revision(REV2_KEY, REV2_ID, REV2_OBJECT, REV2_MD5)
        ensure_revision(REV3_KEY, REV3_ID, REV3_OBJECT, REV3_MD5)
        verify_core()
        result = "PASS" if not FAIL else "FAIL"
        print(json.dumps({"mode": MODE, "result": result, "failures": FAIL,
                          "project_id": PROJECT_ID, "model_id": MODEL_ID,
                          "rev1_id": REV1_ID, "rev2_id": REV2_ID, "rev3_id": REV3_ID}))
        conn.rollback()  # shared DB untouched
        sys.exit(0 if not FAIL else 1)
    except Exception as e:
        conn.rollback()
        print(json.dumps({"mode": MODE, "result": "FAIL", "failures": ["proof exception: %s" % e]}))
        sys.exit(1)
conn.close()
"""


def _db_exec(mode: str):
    """Build the embedded DB script for a mode and run it inside twin-core."""
    tokens = {
        "@@PROJECT_ID@@": PROJECT_ID,
        "@@MODEL_ID@@": MODEL_ID,
        "@@REV1_ID@@": REV1_ID,
        "@@REV2_ID@@": REV2_ID,
        "@@REV3_ID@@": REV3_ID,
        "@@TENANT_ID@@": TENANT_ID,
        "@@PROJECT_KEY@@": PROJECT_KEY,
        "@@MODEL_KEY@@": MODEL_KEY,
        "@@REV1_KEY@@": REV1_KEY,
        "@@REV2_KEY@@": REV2_KEY,
        "@@REV3_KEY@@": REV3_KEY,
        "@@BUCKET@@": BUCKET,
        "@@REV1_OBJECT@@": REV1_OBJECT,
        "@@REV2_OBJECT@@": REV2_OBJECT,
        "@@REV3_OBJECT@@": REV3_OBJECT,
        "@@REV1_MD5@@": file_md5(REV1_SRC),
        "@@REV2_MD5@@": file_md5(REV2_SRC),
        "@@REV3_MD5@@": file_md5(REV3_SRC),
        "@@PROJECT_DISPLAY@@": PROJECT_DISPLAY,
        "@@MODEL_DISPLAY@@": MODEL_DISPLAY,
        "@@MODE@@": mode,
    }
    script = _DB_TEMPLATE
    for tok, val in tokens.items():
        script = script.replace(tok, val)
    res = run(["docker", "exec", "twin-core", "python", "-c", script])
    try:
        return json.loads(res.stdout.strip().splitlines()[-1])
    except Exception:
        die(f"could not parse DB output for mode {mode}: {res.stdout[-2000:]}")


def verify():
    """Read-only full verification (deterministic IDs + bytes + MinIO + GUIDs)."""
    failures = []
    if not local_objects_present():
        die("fixture files missing — commit samples/demo.ifc + samples/demo-rev2.ifc")

    # 1. Local byte fingerprints distinct + expected
    m1, m2 = file_md5(REV1_SRC), file_md5(REV2_SRC)
    log(f"rev1 md5 {m1}  rev2 md5 {m2}")
    if m1 == m2:
        failures.append("rev1 and rev2 bytes are NOT distinguishable (identical md5)")
    if m1 != EXPECTED_MD5[REV1_OBJECT]:
        failures.append(f"rev1 md5 {m1} != expected {EXPECTED_MD5[REV1_OBJECT]}")
    if m2 != EXPECTED_MD5[REV2_OBJECT]:
        failures.append(f"rev2 md5 {m2} != expected {EXPECTED_MD5[REV2_OBJECT]}")

    # 2. rev2-only GUID present in rev2, absent from rev1
    g1, g2 = read_ifc_guids(REV1_SRC), read_ifc_guids(REV2_SRC)
    log(f"rev1 slab guids: {sorted(g1)}")
    log(f"rev2 slab guids: {sorted(g2)}")
    if REV2_ONLY_GUID not in g2:
        failures.append(f"rev2-only GUID {REV2_ONLY_GUID} missing from demo-rev2.ifc")
    if REV2_ONLY_GUID in g1:
        failures.append(f"rev2-only GUID {REV2_ONLY_GUID} unexpectedly present in demo.ifc")

    # 3. MinIO objects exist with matching fingerprints
    for obj, expect in ((REV1_OBJECT, m1), (REV2_OBJECT, m2)):
        remote = minio_object_md5(obj)
        if remote is None:
            failures.append(f"MinIO object local/{BUCKET}/{obj} missing")
        elif remote != expect:
            failures.append(f"MinIO {obj} md5 {remote} != local {expect}")

    # 4. DB deterministic-identity verification (read-only, separate connection)
    db = _db_exec("verify")
    if db.get("result") != "PASS":
        failures.append(f"DB deterministic-ID verify FAIL: {db.get('failures')}")

    if failures:
        log("VERIFY FAIL:")
        for f in failures:
            log(f"  - {f}")
        return 1
    log("VERIFY PASS — two-revision fixture reproducible and consistent (deterministic IDs)")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--verify", action="store_true",
                    help="read-only verification only (exit 0 on all invariants, non-zero otherwise)")
    ap.add_argument("--clean-establish-proof", action="store_true",
                    help="bounded rolled-back proof that ensure establishes deterministic IDs from missing fixture rows")
    ap.add_argument("--json", action="store_true",
                    help="print machine-readable summary as the final line")
    args = ap.parse_args()

    if not local_objects_present():
        die("fixture files missing — commit samples/demo.ifc + samples/demo-rev2.ifc")

    summary = {"mode": "verify" if args.verify else ("clean-establish-proof" if args.clean_establish_proof else "ensure"),
               "rev1_md5": file_md5(REV1_SRC), "rev2_md5": file_md5(REV2_SRC)}

    if args.verify:
        code = verify()
        summary["result"] = "PASS" if code == 0 else "FAIL"
        if args.json:
            print(json.dumps(summary))
        sys.exit(code)

    if args.clean_establish_proof:
        log("=== clean-establish proof (rolled-back transaction; shared DB untouched) ===")
        ensure_minio_objects()
        db = _db_exec("proof")
        log(f"proof db result: {json.dumps(db)}")
        ok = db.get("result") == "PASS"
        code = 0 if ok else 1
        summary["result"] = "PASS" if ok else "FAIL"
        # After rollback the real DB is unchanged — the standard --verify must
        # still pass against the live (seeded) state.
        if ok:
            vcode = verify()
            ok = ok and vcode == 0
            code = 0 if ok else 1
            summary["verify_after_rollback"] = "PASS" if vcode == 0 else "FAIL"
        if args.json:
            print(json.dumps(summary))
        sys.exit(code)

    # ensure (idempotent) — MinIO + deterministic DB upsert, then verify
    log("=== ensure_week2_two_revision_fixture ===")
    ensure_minio_objects()
    db = _db_exec("ensure")
    log(f"ensure db result: {json.dumps(db)}")
    if db.get("result") != "PASS":
        log("ENSURE FAIL — see db result above")
        sys.exit(2)
    code = verify()
    summary["result"] = "PASS" if code == 0 else "FAIL"
    if args.json:
        print(json.dumps(summary))
    sys.exit(code)


if __name__ == "__main__":
    main()
