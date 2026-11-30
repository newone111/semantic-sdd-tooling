#!/usr/bin/env python3
"""
Week-2 Cumulative Reset Script
Extends Week-1 reset foundation with Week-2 behavior.
Per SPEC §2.4 and §16.1: reset-week2 extends/invokes Week-1 reset.
"""

import argparse
import asyncio
import json
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]

# Canonical governed-sync identity (golden browser project, real OP instance).
# Mirrors the documented invocation of twin-core/scripts/prc3_golden_op_sync.py
# (docs/implementation/project-twin/week-2/02_CURRENT_EXECUTION_STATE.md): the
# host shell lacks POSTGRES_URL and cannot resolve the compose service name
# 'vectordb', so the DSN is read from the twin-core container and the DB host is
# rewritten to the vectordb container IP (host-reachable docker bridge).
GOLDEN_PROJECT_KEY = "proj-18ff7a"
GOLDEN_TENANT = "test_55f09eee"
GOLDEN_OP_CONNECTION_ID = "11a23e02-cc40-4dd5-9011-db65bb049b54"
OP_URL_CANONICAL = "http://localhost:8082"

# Deterministic golden fixture identity (matches the production E2E constants
# and ensure_week2_two_revision_fixture.py deterministic IDs).
GOLDEN_PROJECT_ID = "224d21f4-27cb-45a2-b661-dfd97f925f8d"
GOLDEN_MODEL_KEY = "building-a"
GOLDEN_REV1_ID = "b1663ca7-8110-434c-b248-3324efc009ab"
GOLDEN_REV1_OBJECT = "demo.ifc"
GOLDEN_IFC_GUID = "0eSt5LaB0000000000000A"
GOLDEN_ASSET_CANONICAL = f"building-a|{GOLDEN_IFC_GUID}"
# Governed A1-A4 PROJECT_MAPPING expectations: relationship -> canonical target.
A1_A4_EXPECTED = [
    ("BUILDS", GOLDEN_ASSET_CANONICAL),
    ("COSTED_BY", "BOQ-03.22"),
    ("REQUIRES", "M22-REBAR"),
    ("SUPPORTS", "RFI-091"),
]


async def _host_db_env() -> dict:
    """Host-usable env for repo scripts that need the twin Postgres DSN.

    The host shell does not carry POSTGRES_URL and cannot resolve the compose
    service name 'vectordb'. Read the DSN from the twin-core container and
    rewrite the DB host to the vectordb container IP (host-reachable docker
    bridge address) so host-side psycopg2/httpx scripts (seed, governed sync)
    connect truthfully. Fails closed when the DSN or the DB container IP is
    unavailable.
    """
    env = os.environ.copy()
    dsn_res = await run_cmd(
        ['docker', 'exec', 'twin-core', 'printenv', 'POSTGRES_URL'], check=False
    )
    dsn = dsn_res.stdout.strip()
    if not dsn:
        raise RuntimeError('could not read POSTGRES_URL from twin-core container')
    ip_res = await run_cmd([
        'docker', 'inspect', '-f',
        '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}', 'vectordb',
    ], check=False)
    ips = ip_res.stdout.strip().split()
    if not ips:
        raise RuntimeError('could not resolve vectordb container IP for host DB access')
    dsn_host = dsn.replace('@vectordb:', f'@{ips[0]}:')
    env['POSTGRES_URL'] = dsn_host
    env['TWIN_BFF_POSTGRES_URL'] = dsn_host
    return env


async def _create_op_token() -> str:
    """Create a per-use OpenProject admin API token via the real rails instance.

    Uses the documented Token::API.create_and_return_value path (docs cite
    'create via rails Token::API.create_and_return_value then revoke'). Returns
    the plaintext token value; caller MUST revoke it (see _revoke_latest_op_token).
    """
    res = await run_cmd([
        'docker', 'exec', 'openproject-w1', '/app/bin/rails', 'runner',
        'v = Token::API.create_and_return_value(User.find(4)); puts "TOKENVAL=#{v}"',
    ], check=False)
    for line in res.stdout.splitlines():
        line = line.strip()
        if line.startswith('TOKENVAL='):
            token = line[len('TOKENVAL='):].strip()
            if token:
                return token
    raise RuntimeError(f'could not create per-use OP token: {res.stdout[-300:]} {res.stderr[-300:]}')


async def _revoke_latest_op_token():
    """Revoke the most recent per-use OP admin token (cleanup, best-effort)."""
    await run_cmd([
        'docker', 'exec', 'openproject-w1', '/app/bin/rails', 'runner',
        't = Token::API.where(user_id: 4).order(id: :desc).first; t&.destroy',
    ], check=False)


async def _run_governed_golden_sync() -> bool:
    """W2-C2: explicitly run the existing governed golden OP sync.

    Reuses twin-core/scripts/prc3_golden_op_sync.py (real OP -> adapter ->
    SyncRunner -> Twin DB facets + graph + cursor) with the canonical env from
    the documented invocation. A per-use OP admin token is created for the run
    and revoked afterwards (never persisted). Fails closed on any step.
    """
    script = REPO_ROOT / 'twin-core' / 'scripts' / 'prc3_golden_op_sync.py'
    venv_py = REPO_ROOT / 'twin-core' / '.venv' / 'bin' / 'python'
    if not script.exists() or not venv_py.exists():
        logger.error(f'governed sync script/venv missing: {script} / {venv_py}')
        return False
    try:
        env = await _host_db_env()
        token = await _create_op_token()
    except RuntimeError as e:
        logger.error(f'governed sync setup failed: {e}')
        return False
    env.update({
        'OP_URL': OP_URL_CANONICAL,
        'OP_TOKEN': token,
        'OP_PROJECT_ID': '3',
        'TENANT': GOLDEN_TENANT,
        'INSTANCE': 'op-77b2ee',
        'SOURCE_PROJECT_KEY': 'meridian',
        'CONNECTION_ID': GOLDEN_OP_CONNECTION_ID,
        'OP_ARISH_CODE_FIELD_ID': 'customField1',
        'CANDIDATE_RETRY_SCAN_LIMIT': '50',
        'CANDIDATE_MAX_RETRIES': '20',
        'PROJECTOR_DLQ_THRESHOLD': '5',
    })
    try:
        res = await run_cmd([str(venv_py), str(script)], env=env, check=False)
    finally:
        await _revoke_latest_op_token()
    if res.returncode != 0:
        logger.error(f'governed golden sync failed:\n{res.stdout[-600:]}\n{res.stderr[-600:]}')
        return False
    if "'status': 'SUCCEEDED'" not in res.stdout:
        logger.error(f'governed golden sync did not report SUCCEEDED:\n{res.stdout[-600:]}')
        return False
    logger.info(f"governed golden sync SUCCEEDED: {res.stdout.strip().splitlines()[-3:]}")
    return True


async def _verify_a821_facet_100() -> bool:
    """W2-C2 semantic proof: A-821's newest openproject facet is progress=1.0."""
    script = r'''
import json, os, psycopg2
conn = psycopg2.connect(os.environ["POSTGRES_URL"])
cur = conn.cursor()
cur.execute("""SELECT f.source_payload, f.raw_attributes FROM project_twin.twin_entity_facets f
  JOIN project_twin.twin_entities e ON e.id = f.entity_id
  JOIN project_twin.twin_projects p ON p.id = e.project_id
  WHERE p.project_key='proj-18ff7a' AND e.canonical_key='A-821' AND f.record_id='38'
    AND f.active ORDER BY f.last_seen_at DESC LIMIT 1""")
row = cur.fetchone()
if not row:
    print("FACET: MISSING")
    raise SystemExit(1)
payload = json.loads(row[0]) if isinstance(row[0], str) else row[0]
attrs = (payload.get("entity") or {}).get("attributes") or {}
progress = attrs.get("progress")
src = (payload.get("source") or {}).get("system")
print(f"FACET: progress={progress} source={src}")
conn.close()
if progress == 1.0 and src == "openproject":
    raise SystemExit(0)
raise SystemExit(1)
'''
    res = await run_cmd(['docker', 'exec', 'twin-core', 'python', '-c', script], check=False)
    if res.returncode == 0:
        logger.info(f"A-821 facet 100% OK: {res.stdout.strip()}")
        return True
    logger.error(f"A-821 facet check failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def _rebuild_golden_graph_and_verify(rebuild: bool = True) -> bool:
    """W2-C1 / V4: golden-project Falkor graph check (optionally rebuild first).

    rebuild=True  (reset path): deletes ONLY project_<tenant>_<golden-project>
        and rebuilds it from PostgreSQL truth via the existing
        Projector.rebuild path (run inside the twin-core container where the
        app package + env live). Unrelated graphs are preserved.
    rebuild=False (verify-week2 V4): read-only — verifies the existing golden
        graph without mutating it.

    Fails closed unless FalkorDB responds, the golden graph exists, is
    non-empty, and the required golden chain (A-821 BUILDS East Slab) is
    queryable.
    """
    script = r'''
import os, sys
from app.services.projector import Projector
from app.services.database import Database
db = Database(os.environ["POSTGRES_URL"])
proj = Projector(os.environ["FALKORDB_URL"], db)
import psycopg2
conn = psycopg2.connect(os.environ["POSTGRES_URL"])
cur = conn.cursor()
cur.execute("SELECT id, tenant_id FROM project_twin.twin_projects WHERE project_key='proj-18ff7a' AND active")
row = cur.fetchone()
conn.close()
if not row:
    print("GRAPH: GOLDEN_PROJECT_MISSING")
    raise SystemExit(1)
pid, tenant = str(row[0]), row[1]
gname = proj.graph_name(tenant, pid)
REBUILD = __REBUILD_FLAG__
if REBUILD:
    proj.rebuild(pid, tenant, gname)
g = proj.redis_client.graph(gname)
r = g.query("MATCH (a:Entity)-[rel]->(b:Entity) RETURN count(*) AS n")
nodes = g.query("MATCH (n:Entity) RETURN count(*) AS n").result_set[0][0]
edges = g.query("MATCH ()-[r]->() RETURN count(*) AS n").result_set[0][0]
chain = g.query(
    "MATCH (a:Entity)-[rel:BUILDS]->(b:Entity) "
    "WHERE a.canonicalKey='A-821' RETURN b.canonicalKey"
)
keys = [str(x[0]) for x in chain.result_set]
print(f"GRAPH: name={gname} nodes={nodes} edges={edges} builds_targets={keys}")
if nodes > 0 and edges > 0 and any("0eSt5LaB" in k for k in keys):
    raise SystemExit(0)
raise SystemExit(1)
'''
    script = script.replace('__REBUILD_FLAG__', 'True' if rebuild else 'False')
    res = await run_cmd(
        ['docker', 'exec', '-w', '/app', 'twin-core', 'python', '-c', script], check=False
    )
    if res.returncode == 0:
        logger.info(f"Falkor graph {'rebuild + ' if rebuild else ''}verify OK: {res.stdout.strip()}")
        return True
    logger.error(f"Falkor graph {'rebuild/' if rebuild else ''}verify failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def run_cmd(cmd: list, cwd: Path = None, env: dict = None, check: bool = True) -> subprocess.CompletedProcess:
    """Run command and return result. Fail closed: raises on non-zero exit when check=True."""
    cwd = cwd or REPO_ROOT
    env = env or os.environ.copy()
    logger.info(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(
            f"command failed ({result.returncode}): {' '.join(cmd)} :: "
            f"{result.stderr[-800:]} {result.stdout[-400:]}"
        )
    return result

async def reset_week1_foundation() -> bool:
    """Run Week-1 reset foundation (twin-schema-bootstrap equivalent)."""
    logger.info("=== Resetting Week-1 Foundation ===")
    
    # 1. Verify twin-schema-bootstrap has run (schema_meta exists)
    result = await run_cmd([
        'docker', 'exec', 'twin-core',
        'python', '-c', '''
import os, psycopg2
conn = psycopg2.connect(os.environ["POSTGRES_URL"])
cur = conn.cursor()
cur.execute("SELECT schema_hash FROM project_twin.schema_meta WHERE schema_id=\'week1\'")
row = cur.fetchone()
if row:
    print("SCHEMA_BOOTSTRAPPED")
else:
    print("SCHEMA_MISSING")
'''
    ])
    
    if "SCHEMA_MISSING" in result.stdout:
        logger.error("Week-1 schema not bootstrapped. Run twin-schema-bootstrap service first.")
        return False
    
    logger.info("Week-1 schema verified")

    # 2. FalkorDB graph reset is SCOPED per project and performed at the end of
    #    the cumulative Week-2 flow (W2-C1): the old global FLUSHALL destroyed
    #    unrelated projects' graphs and did not rebuild the required golden
    #    graph. Week-1 now leaves FalkorDB untouched so unrelated graphs are
    #    preserved; reset_week2_behavior() deletes + rebuilds ONLY the golden
    #    project graph from PostgreSQL truth (existing Projector.rebuild path)
    #    and fails closed if the required projection is absent.
    logger.info("FalkorDB untouched here (W2-C1: scoped golden-project graph reset in Week-2 behavior)")
    
    # 3. Reset MinIO IFC buckets (remove objects, keep buckets)
    logger.info("Resetting MinIO IFC objects...")
    await run_cmd(['docker', 'exec', 'arish-minio', 'mc', 'rm', '--recursive', '--force', 'local/twin-ifc'])
    await run_cmd(['docker', 'exec', 'arish-minio', 'mc', 'mb', '--ignore-existing', 'local/twin-ifc'])
    
    # 4. Clear per-stream sync cursor state so the next governed sync performs
    #    a full re-sync from the real source. (Truthful label: this clears
    #    cursors — it does NOT mutate the OpenProject source data itself.)
    logger.info("Clearing sync cursor state (forces full re-sync from real source)...")
    await run_cmd([
        'docker', 'exec', 'twin-core',
        'python', '-c', '''
import os, psycopg2
conn = psycopg2.connect(os.environ["POSTGRES_URL"])
cur = conn.cursor()
# Clear per-stream sync cursors so the governed sync re-reads the source.
cur.execute("DELETE FROM project_twin.twin_source_sync_state")
cur.execute("DELETE FROM project_twin.twin_source_stream_state")
conn.commit()
print("sync cursor state cleared")
'''
    ])
    
    logger.info("Week-1 foundation reset complete")
    return True

async def reset_week2_behavior() -> bool:
    """Apply Week-2 specific reset behavior (cumulative contract §16.1).

    Uses the REAL golden project (proj-18ff7a) via the deterministic
    two-revision fixture helper — no synthetic 'demo' project, no random
    UUIDs. Then restores the governed A1-A4 PROJECT_MAPPING golden mappings
    and the OpenProject golden source baseline.
    """
    logger.info("=== Applying Week-2 Reset Behavior ===")

    # Host env for the host-side steps (A1-A4 seed + governed sync): the host
    # shell lacks POSTGRES_URL and cannot resolve the compose service name
    # 'vectordb'. The DSN is read from the twin-core container and the DB host
    # rewritten to the reachable vectordb container IP. Fails closed.
    try:
        host_env = await _host_db_env()
    except RuntimeError as e:
        logger.error(f"Could not build host DB env: {e}")
        return False

    # 1. Restore the deterministic two-revision fixture (MinIO demo.ifc +
    #    demo-rev2.ifc, golden project/model/rev1/rev2 rows, content hashes).
    #    The helper is idempotent, fails closed, and inserts deterministic IDs
    #    (project 224d21f4..., model 602546aa..., rev1 b1663ca7..., rev2
    #    9c2a71f4...) matching the E2E constants — never random UUIDs.
    logger.info("Restoring deterministic two-revision fixture (golden project)...")
    ensure_script = REPO_ROOT / "scripts" / "project_twin" / "ensure_week2_two_revision_fixture.py"
    if not ensure_script.exists():
        logger.error(f"Deterministic fixture helper missing: {ensure_script}")
        return False
    await run_cmd([sys.executable, str(ensure_script)], env=host_env)
    logger.info("Deterministic fixture restored (golden project + rev1/rev2)")

    # 2. Restore the governed A1-A4 PROJECT_MAPPING golden mappings through the
    #    supported seed mechanism (canonical-key discovery -> real UUIDs).
    logger.info("Reseeding governed A1-A4 Project Mappings...")
    seed_script = REPO_ROOT / "scripts" / "project_twin" / "seed_week2_project_mappings.py"
    if not seed_script.exists():
        logger.error(f"Mapping seed script missing: {seed_script}")
        return False
    try:
        await run_cmd(
            [sys.executable, str(seed_script), "--project-key", "proj-18ff7a"],
            env=host_env,
        )
    except RuntimeError as e:
        # The seed fails closed when a governed canonical entity is missing
        # (e.g. after a destructive DB wipe that removed golden entities).
        logger.error(f"A1-A4 seed failed: {e}")
        return False
    logger.info("A1-A4 Project Mappings restored")

    # 3. Restore the OpenProject golden source baseline truthfully. The
    #    governed source reset sets the golden WPs back to their baseline
    #    schedule/progress through the real OP instance (rails runner).
    logger.info("Restoring OpenProject golden source baseline...")
    try:
        ok = await restore_openproject_baseline()
        if not ok:
            logger.error("OpenProject baseline restore failed")
            return False
    except RuntimeError as e:
        logger.error(f"OpenProject baseline restore raised: {e}")
        return False

    # 3b. Week-4: ensure the golden fixture carries an authoritative BLOCKS edge
    #     onto a DATED, INCOMPLETE activity, so the SPEC-mandated
    #     "Resolve RFI today" demo is genuinely calculable. Created on the real OP
    #     SOURCE and projected by the governed sync below — never hand-written.
    try:
        if not await ensure_openproject_demo_blocking_relation():
            logger.error("OpenProject demo blocking relation ensure failed")
            return False
    except RuntimeError as e:
        logger.error(f"OpenProject demo blocking relation raised: {e}")
        return False

    # W2-C2: explicitly run the existing governed golden OP sync so Twin DB
    # facets (and the graph) reflect the restored source, then prove A-821
    # progress=100% source=openproject from Twin persistence. Fails closed.
    if not await _run_governed_golden_sync():
        logger.error("governed golden OP sync failed")
        return False
    if not await _verify_a821_facet_100():
        logger.error("A-821 facet is not 100% from the governed openproject source")
        return False

    # 4. Verify viewer-ready metadata (golden project has an active Asset +
    #    active model revision after the fixture restore).
    logger.info("Verifying viewer-ready metadata...")
    try:
        await run_cmd([
            'docker', 'exec', 'twin-core',
            'python', '-c', '''
import os, psycopg2
conn = psycopg2.connect(os.environ["POSTGRES_URL"])
cur = conn.cursor()
cur.execute("SELECT count(*) FROM project_twin.twin_entities WHERE entity_type = 'Asset' AND active")
count = cur.fetchone()[0]
print(f"Assets loaded: {count}")
'''
        ])
    except RuntimeError as e:
        logger.error(f"Viewer metadata check failed: {e}")
        return False

    # W2-C1: scoped golden-project Falkor graph reset + fail-closed check. The
    # destructive FLUSHALL was removed from Week-1; here ONLY the golden
    # project's graph is deleted + rebuilt from PostgreSQL truth (existing
    # Projector.rebuild), preserving unrelated graphs. Fails closed unless the
    # golden graph exists, is non-empty, and the A-821 -> East Slab chain is
    # queryable.
    if not await _rebuild_golden_graph_and_verify():
        logger.error("Falkor golden graph rebuild/verify failed")
        return False

    logger.info("Week-2 reset behavior applied")
    return True


async def restore_openproject_baseline() -> bool:
    """Restore the OpenProject golden source baseline truthfully.

    The Week-2 golden schedule/progress state (WPs 37-41 in the real OP
    instance, A-821 = WP#38 at COMPLETE) is returned to its baseline THROUGH
    the real OpenProject instance via its rails runner (the supported source
    mechanism) — never by deleting sync cursors and calling it a reset.

    Baseline (golden, deterministic):
      WP#38 A-821 done_ratio=100 (COMPLETE — the frozen golden view-state)
      WP#37 A-800, WP#39 A-824, WP#40 A-831, WP#41 RFI-091 done_ratio=0

    The rails runner executes server-side in the OP container (no API token
    needed). The DB facets for these golden WPs already reflect this baseline
    (newest-facet-wins); setting the source to the same deterministic values
    keeps source and DB consistent and idempotent. Fails closed (non-zero /
    False) when the OP container or a WP update fails.
    """
    logger.info("Restoring OpenProject golden WPs to baseline...")
    baseline = {
        "38": 100,  # A-821 golden COMPLETE (frozen view-state baseline)
        "37": 0,
        "39": 0,
        "40": 0,
        "41": 0,
    }
    try:
        # Confirm the OP container is present and rails runner works.
        probe = await run_cmd(
            ['docker', 'exec', 'openproject-w1', '/app/bin/rails', 'runner', 'puts "RAILS_OK"'],
            check=False,
        )
        if probe.returncode != 0 or "RAILS_OK" not in probe.stdout:
            logger.error("openproject-w1 rails runner unavailable — cannot restore OP baseline")
            return False

        # Set golden WPs to their baseline done_ratio through the real instance.
        for wp_id, ratio in baseline.items():
            upd = await run_cmd([
                'docker', 'exec', 'openproject-w1', '/app/bin/rails', 'runner',
                f'w=WorkPackage.find({wp_id}); w.done_ratio={ratio}; w.save!'
            ], check=False)
            if upd.returncode != 0:
                logger.error(
                    f"OP WP#{wp_id} baseline update failed: {upd.stdout[-300:]} {upd.stderr[-300:]}"
                )
                return False

        # Verify the baseline landed on the real source. The rails runner may
        # interleave INFO log lines on stdout — filter to id=ratio pairs only.
        chk = await run_cmd([
            'docker', 'exec', 'openproject-w1', '/app/bin/rails', 'runner',
            'puts WorkPackage.where(id: [37,38,39,40,41]).map{|w| "#{w.id}=#{w.done_ratio}"}.sort.join(",")'
        ], check=False)
        logger.info(f"OP baseline after restore: {chk.stdout.strip()}")
        expected = sorted(f"{wid}={ratio}" for wid, ratio in baseline.items())
        actual = sorted(
            part.strip()
            for part in re.split(r"[,\n]", chk.stdout)
            if re.fullmatch(r"\d+=\d+", part.strip())
        )
        if actual != expected:
            logger.error(f"OP baseline verification mismatch: got {actual} expected {expected}")
            return False

        logger.info("OpenProject golden source baseline restored (real OP instance, rails)")
        return True
    except RuntimeError as e:
        logger.error(f"OpenProject baseline restore failed: {e}")
        return False


async def ensure_openproject_demo_blocking_relation() -> bool:
    """Ensure the golden fixture blocks a DATED, INCOMPLETE activity (Week-4).

    WHY THIS EXISTS
      The Week-4 SPEC makes "Resolve RFI today" the MANDATORY demo scenario. That
      requires an authoritative issue -> activity BLOCKS relationship whose target
      activity has calculable planned/forecast dates. The original golden fixture
      satisfied only half of it: RFI-091 (WP#41) blocked A-821 (WP#38), and A-821's
      authoritative openproject facet carries startDate=null / dueDate=null at
      done_ratio=100 (COMPLETE). A completed, undated activity has no baseline
      forecast finish, so RESOLVE_ISSUE_TODAY correctly returned
      SCENARIO_NOT_CALCULABLE and the mandated demo could not be produced.

    WHAT IS ADDED (minimum, authoritative, reproducible)
      ONE relation on the REAL OpenProject instance: WP#41 (RFI-091) blocks
      WP#39 (A-824 "East Slab completion"). A-824 is ALREADY a golden entity —
      dated 2026-09-01 -> 2026-09-21, done_ratio=0 (INCOMPLETE) — and the fixture
      ALREADY models it as the downstream successor of A-821 (relation id=8,
      follows from=39 to=38). The same unresolved rebar-approval RFI also blocking
      the dependent completion activity is therefore the fixture's OWN semantics,
      not an invented one, and no new entity or date is fabricated.

    WHAT IS DELIBERATELY NOT TOUCHED
      - RFI-091 -> A-821 (relation id=11) is preserved untouched.
      - No dates are invented (A-821 stays exactly as it is, still COMPLETE).
      - No canonical DB/graph row is hand-written: the fact is created on the
        governed SOURCE and reaches Twin only through the normal sync/projection
        path, so it is reproducible from the fixture.
      - Idempotent: a pre-existing (41 -> 39, 'blocks') relation is left as is.

    Fails closed when the OP container/rails runner is unavailable or the relation
    does not verify.
    """
    logger.info("Ensuring OpenProject demo blocking relation (RFI-091 -> A-824)...")
    try:
        probe = await run_cmd(
            ['docker', 'exec', 'openproject-w1', '/app/bin/rails', 'runner', 'puts "RAILS_OK"'],
            check=False,
        )
        if probe.returncode != 0 or "RAILS_OK" not in probe.stdout:
            logger.error("openproject-w1 rails runner unavailable — cannot add blocking relation")
            return False

        # Create only if absent (explicit check-then-create keeps the intent and
        # the log line unambiguous about whether this run mutated the source).
        created = await run_cmd([
            'docker', 'exec', 'openproject-w1', '/app/bin/rails', 'runner',
            'existing = Relation.where(from_id: 41, to_id: 39, relation_type: "blocks").first; '
            'if existing; puts "EXISTING=#{existing.id}"; '
            'else; r = Relation.create!(from_id: 41, to_id: 39, relation_type: "blocks"); '
            'puts "CREATED=#{r.id}"; end'
        ], check=False)
        if created.returncode != 0:
            logger.error(
                f"OP blocking relation create failed: {created.stdout[-300:]} {created.stderr[-300:]}"
            )
            return False

        # Verify BOTH edges are present on the real source: the preserved original
        # and the newly required one. Sorted compare so ordering is stable.
        chk = await run_cmd([
            'docker', 'exec', 'openproject-w1', '/app/bin/rails', 'runner',
            'puts Relation.where(relation_type: "blocks").map{|r| "#{r.from_id}->#{r.to_id}"}.sort.join(",")'
        ], check=False)
        actual = sorted(
            part.strip()
            for part in re.split(r"[,\n]", chk.stdout)
            if re.fullmatch(r"\d+->\d+", part.strip())
        )
        expected = sorted(["41->38", "41->39"])
        logger.info(f"OP blocks relations after ensure: {actual}")
        if actual != expected:
            logger.error(f"OP blocks verification mismatch: got {actual} expected {expected}")
            return False

        logger.info("OpenProject demo blocking relation ensured (real OP instance, rails)")
        return True
    except RuntimeError as e:
        logger.error(f"OpenProject blocking relation ensure failed: {e}")
        return False


async def _verify_fixture() -> bool:
    """V1: deterministic model/revision fixture state (golden project).

    Proves from persistence (not HTTP) the full ownership chain: golden
    project -> active model (building-a) -> expected revision (rev1 =
    demo.ifc) explicitly owned by that model within that project, plus the
    model file metadata (minio bucket/object) is present.
    """
    script = r'''
import os, sys, psycopg2
conn = psycopg2.connect(os.environ["POSTGRES_URL"])
cur = conn.cursor()
exp_proj = "224d21f4-27cb-45a2-b661-dfd97f925f8d"
exp_rev = "b1663ca7-8110-434c-b248-3324efc009ab"
exp_obj = "demo.ifc"
cur.execute("SELECT id, project_key FROM project_twin.twin_projects WHERE id=%s AND active", (exp_proj,))
prow = cur.fetchone()
if not prow:
    print("FIXTURE: PROJECT_MISSING"); raise SystemExit(1)
cur.execute("SELECT id FROM project_twin.twin_models WHERE project_id=%s AND model_key=%s AND active", (exp_proj, "building-a"))
mrow = cur.fetchone()
if not mrow:
    print("FIXTURE: MODEL_MISSING"); raise SystemExit(1)
model_id = mrow[0]
# Prove ownership explicitly: expected rev1 must belong to the verified
# building-a model AND the golden project (not merely exist by UUID).
cur.execute("SELECT id, revision_key, minio_bucket, minio_object_key FROM project_twin.twin_model_revisions WHERE id=%s AND model_id=%s AND project_id=%s AND active", (exp_rev, model_id, exp_proj))
rrow = cur.fetchone()
if not rrow:
    print("FIXTURE: REVISION_MISSING_OR_NOT_OWNED"); raise SystemExit(1)
rev_key, bucket, obj = rrow[1], rrow[2], rrow[3]
print(f"FIXTURE: project={prow[1]} model=building-a({str(model_id)[:8]}) rev={rev_key}(owned) object={obj}")
if rev_key == "rev1" and obj == exp_obj and bucket and obj:
    raise SystemExit(0)
raise SystemExit(1)
'''
    res = await run_cmd(['docker', 'exec', 'twin-core', 'python', '-c', script], check=False)
    if res.returncode == 0:
        logger.info(f"Model/revision fixture OK: {res.stdout.strip()}")
        return True
    logger.error(f"Model/revision fixture check failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def _verify_ifc_resolution() -> bool:
    """V2: IFC GUID -> canonical Asset (real resolution).

    Proves the golden IFC GUID resolves through the real by-ifc-guid path AND
    that the resolved canonical Asset row actually exists in persistence
    (mappingStatus RESOLVED + expected canonical key present, not an HTTP body
    alone).
    """
    script = r'''
import json, os, sys, psycopg2
pid = "224d21f4-27cb-45a2-b661-dfd97f925f8d"
rev = "b1663ca7-8110-434c-b248-3324efc009ab"
guid = "0eSt5LaB0000000000000A"
import urllib.request
req = urllib.request.Request(
    f"http://localhost:8012/v1/projects/{pid}/model-revisions/{rev}/assets/by-ifc-guid/{guid}",
    headers={"X-Internal-Key": os.environ.get("TWIN_INTERNAL_API_KEY", "")},
)
try:
    with urllib.request.urlopen(req, timeout=15) as r:
        body = json.loads(r.read())
except Exception as e:
    print(f"IFC: HTTP_ERR {e}"); raise SystemExit(1)
status = body.get("mappingStatus")
asset = body.get("asset") or {}
canon = asset.get("canonicalKey") or ""
print(f"IFC: mappingStatus={status} asset={canon}")
if status != "RESOLVED" or not canon:
    raise SystemExit(1)
conn = psycopg2.connect(os.environ["POSTGRES_URL"])
cur = conn.cursor()
cur.execute("SELECT id FROM project_twin.twin_entities WHERE project_id=%s AND entity_type=%s AND canonical_key=%s AND active",
            (pid, "Asset", canon))
if cur.fetchone():
    raise SystemExit(0)
print("IFC: RESOLVED but Asset row missing in persistence")
raise SystemExit(1)
'''
    res = await run_cmd(['docker', 'exec', '-w', '/app', 'twin-ifc', 'python', '-c', script], check=False)
    if res.returncode == 0:
        logger.info(f"IFC GUID resolution OK: {res.stdout.strip()}")
        return True
    logger.error(f"IFC GUID resolution failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def _verify_a1_a4_mappings() -> bool:
    """V3: exact A1-A4 governed mappings (project-scoped).

    Verifies the golden project has EXACTLY the expected active A1-A4
    PROJECT_MAPPING mappings (relationship_type -> canonical target). No global
    count: each expected relationship is enumerated with its expected target
    and fails on missing mapping / revoked required mapping / wrong project /
    unexpected substitution (an active mapping of the same relationship to a
    different target).
    """
    script = r'''
import os, sys, psycopg2
conn = psycopg2.connect(os.environ["POSTGRES_URL"])
cur = conn.cursor()
pid = "224d21f4-27cb-45a2-b661-dfd97f925f8d"
expected = {
    "BUILDS": "building-a|0eSt5LaB0000000000000A",
    "COSTED_BY": "BOQ-03.22",
    "REQUIRES": "M22-REBAR",
    "SUPPORTS": "RFI-091",
}
cur.execute("""
    SELECT m.relationship_type, t.canonical_key, (m.revoked_at IS NOT NULL)
    FROM project_twin.twin_project_mappings m
    JOIN project_twin.twin_entities t ON t.id = m.to_canonical_entity_id
    WHERE m.project_id = %s AND m.mapping_authority = 'PROJECT_MAPPING'
""", (pid,))
# Only ACTIVE rows constitute the live governed chain. Superseded/revoked
# history rows (e.g. the pre-fix SUPPORTS seed on the golden conn) are
# deliberate fixtures the resolver drops (C5-A revoked test) and must NOT
# fail the required mapping when an active twin exists.
active = {}   # relationship_type -> set(canonical targets) among ACTIVE rows
for rel, canon, revoked in cur.fetchall():
    if not revoked:
        active.setdefault(rel, set()).add(canon)
print("A1A4: active=" + str({k: sorted(v) for k, v in active.items()}))
ok = True
for rel, target in expected.items():
    got = active.get(rel)
    if not got:
        print(f"A1A4: FAIL missing active {rel} -> {target}")
        ok = False
    elif got != {target}:
        print(f"A1A4: FAIL substituted {rel}: expected {target}, got {sorted(got)}")
        ok = False
if not ok:
    raise SystemExit(1)
raise SystemExit(0)
'''
    res = await run_cmd(['docker', 'exec', 'twin-core', 'python', '-c', script], check=False)
    if res.returncode == 0:
        logger.info(f"A1-A4 mappings OK: {res.stdout.strip()}")
        return True
    logger.error(f"A1-A4 mappings check failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def _verify_context_semantics() -> bool:
    """V6: Context JSON semantic values (East Slab context).

    HTTP 200 alone is FAIL: fetches the real Context JSON (from twin-core to
    twin-context-api) and asserts the frozen golden semantic values:
      Schedule progress = 100% (schedule.progress == 1)
      BOQ contains BOQ-03.22
      Procurement contains PO-182 with M22-REBAR line
      Issues contains RFI-091
      Evidence contains Evidence doc-1
    """
    script = r'''
import json, os, sys, urllib.request
pid = "224d21f4-27cb-45a2-b661-dfd97f925f8d"
eid = "d30d8b8c-9777-433d-bca4-432f47756c8a"
req = urllib.request.Request(
    f"http://twin-context-api:8020/v1/projects/{pid}/entities/{eid}/context",
    headers={"X-Internal-Key": os.environ.get("TWIN_INTERNAL_API_KEY", "")},
)
try:
    with urllib.request.urlopen(req, timeout=15) as r:
        ctx = json.loads(r.read())
except Exception as e:
    print(f"CTX: HTTP_ERR {e}"); raise SystemExit(1)
fails = []
sched = ctx.get("schedule") or {}
if sched.get("progress") != 1:
    fails.append(f"schedule.progress={sched.get('progress')} != 1 (100%)")
boq = [b.get("boqNumber") for b in (ctx.get("boq") or [])]
if "BOQ-03.22" not in boq:
    fails.append("BOQ missing BOQ-03.22")
proc = ctx.get("procurement") or []
po182 = [p for p in proc if p.get("poNumber") == "PO-182"]
if not po182:
    fails.append("Procurement missing PO-182")
elif "M22-REBAR" not in (po182[0].get("items") or []):
    fails.append("PO-182 missing M22-REBAR line")
issues = ctx.get("issues") or []
if not any("RFI-091" in (i.get("title") or "") or "RFI-091" in str(i.get("id", "")) for i in issues):
    fails.append("Issues missing RFI-091")
evidence = ctx.get("evidence") or []
if not any("Evidence doc-1" in json.dumps(ev) for ev in evidence):
    fails.append("Evidence missing 'Evidence doc-1'")
print(f"CTX: schedule_progress={sched.get('progress')} boq={boq} po182={'yes' if po182 else 'no'} issues={len(issues)} evidence={len(evidence)}")
if not fails:
    raise SystemExit(0)
print("CTX_FAILS: " + "; ".join(fails))
raise SystemExit(1)
'''
    res = await run_cmd(['docker', 'exec', 'twin-core', 'python', '-c', script], check=False)
    if res.returncode == 0:
        logger.info(f"Context semantics OK: {res.stdout.strip()}")
        return True
    logger.error(f"Context semantics failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def _verify_view_state_semantics() -> bool:
    """V7: View-State JSON golden baseline (frozen Week-2 semantics).

    HTTP 200 alone is FAIL: fetches the real View-State JSON (from twin-core to
    twin-state-api) and asserts the frozen golden baseline used by the existing
    Week-2 state derivation tests/services:
      overlay=PROGRESS, mode=PLAN_VS_ACTUAL
      exactly one element: East Slab (golden IFC GUID)
      state=COMPLETE (derived from progress >= 1.0 per stateDerivation tests)
      actualProgress=1, forecastProgress=1
    """
    script = r'''
import json, os, sys, urllib.request
pid = "224d21f4-27cb-45a2-b661-dfd97f925f8d"
rev = "b1663ca7-8110-434c-b248-3324efc009ab"
guid = "0eSt5LaB0000000000000A"
req = urllib.request.Request(
    f"http://twin-state-api:8021/v1/projects/{pid}/view-state?modelRevisionId={rev}",
    headers={"X-Internal-Key": os.environ.get("TWIN_INTERNAL_API_KEY", "")},
)
try:
    with urllib.request.urlopen(req, timeout=15) as r:
        vs = json.loads(r.read())
except Exception as e:
    print(f"VS: HTTP_ERR {e}"); raise SystemExit(1)
fails = []
if vs.get("overlay") != "PROGRESS":
    fails.append(f"overlay={vs.get('overlay')} != PROGRESS")
if vs.get("mode") != "PLAN_VS_ACTUAL":
    fails.append(f"mode={vs.get('mode')} != PLAN_VS_ACTUAL")
elems = vs.get("elements") or []
if len(elems) != 1:
    fails.append(f"elements count={len(elems)} != 1")
else:
    e0 = elems[0]
    if e0.get("ifcGuid") != guid:
        fails.append(f"element ifcGuid={e0.get('ifcGuid')} != {guid}")
    if e0.get("state") != "COMPLETE":
        fails.append(f"element state={e0.get('state')} != COMPLETE")
    if e0.get("actualProgress") != 1:
        fails.append(f"actualProgress={e0.get('actualProgress')} != 1")
    if e0.get("forecastProgress") != 1:
        fails.append(f"forecastProgress={e0.get('forecastProgress')} != 1")
print(f"VS: overlay={vs.get('overlay')} mode={vs.get('mode')} elems={len(elems)}")
if not fails:
    raise SystemExit(0)
print("VS_FAILS: " + "; ".join(fails))
raise SystemExit(1)
'''
    res = await run_cmd(['docker', 'exec', 'twin-core', 'python', '-c', script], check=False)
    if res.returncode == 0:
        logger.info(f"View-State semantics OK: {res.stdout.strip()}")
        return True
    logger.error(f"View-State semantics failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def verify_week2() -> bool:
    """Verify Week-2 semantics against the LIVE stack (V1-V7, bounded).

    Each check proves actual Week-2 state, not merely HTTP success:
      V1 Model/revision fixture      V2 IFC GUID -> canonical Asset
      V3 A1-A4 governed mappings     V4 Falkor golden graph semantics
      V5 A-821 OpenProject facet     V6 Context JSON semantic values
      V7 View-State JSON baseline
    The pass count is generated from the executed check collection (no manual
    arithmetic). Fails closed (non-zero exit) on any semantic FAIL.
    """
    logger.info("=== Verifying Week-2 (semantic) ===")
    # V4 / V5 reuse the existing golden graph + facet helpers read-only.
    checks = [
        ("Model/revision fixture", _verify_fixture),
        ("IFC GUID resolution", _verify_ifc_resolution),
        ("A1-A4 mappings", _verify_a1_a4_mappings),
        ("Falkor graph semantics", lambda: _rebuild_golden_graph_and_verify(rebuild=False)),
        ("A-821 OpenProject facet", _verify_a821_facet_100),
        ("Context semantics", _verify_context_semantics),
        ("View-State semantics", _verify_view_state_semantics),
    ]
    results = {}
    for name, fn in checks:
        logger.info(f"Checking: {name}...")
        results[name] = await fn()

    passed = sum(1 for v in results.values() if v)
    total = len(results)
    logger.info(f"verify-week2: {'PASS' if passed == total else 'FAIL'} ({passed}/{total} semantic checks passed)")
    for name, ok in results.items():
        logger.info(f"  {name}: {'PASS' if ok else 'FAIL'}")
    return passed == total


# ---------------------------------------------------------------------------
# Week-3 cumulative verify (SPEC §16.7) — deterministic backend semantic checks
# against the LIVE stack. verify-week3 COMPOSES verify-week2 (W1/W2 guards) and
# adds the W3 checks; it never reruns passing suites for ceremony.
# ---------------------------------------------------------------------------

GOLDEN_ENTITY_ID = "d30d8b8c-9777-433d-bca4-432f47756c8a"  # East Slab Asset
GOLDEN_ACTIVITY_ID = "14ecb161-2690-4789-b994-20bf577d5342"  # A-821

# Memory-engine golden tenant (W2 R2 demo evidence document).
#
# reset-week3 must RESTORE and VERIFY this, not just reseed the project graph:
# recreating FalkorDB wipes graph memory_test_<tenant> while the Postgres
# memory_engine.document_registry row survives, so memory-engine returns
# 409 INDEX_NOT_READY and TwinContext degrades to memory=[] + MEMORY_UNAVAILABLE.
# The user-visible symptom is the W2 golden e2e failing with a misleading
# "No memory enrichments for this entity" message that looks like a code bug.
GOLDEN_MEMORY_TENANT = GOLDEN_TENANT
GOLDEN_MEMORY_DOC_ID = "east-slab-structural-report"
GOLDEN_MEMORY_DOC_TITLE = "East Slab Structural Report"
# The documented W2 R2 demo content (identical to what /v1/query returns live).
GOLDEN_MEMORY_DOC_TEXT = (
    "East Slab Structural Report. Building A, Project 18FF7A. The East Slab is a "
    "reinforced concrete slab element with IFC GUID 0eSt5LaB0000000000000A, mapped to "
    "canonical Asset building-a|0eSt5LaB0000000000000A. Structural reinforcement is "
    "provided by M22-REBAR, supplied under Purchase Order PO-182. The slab completion "
    "Activity is A-821. Open issue RFI-091 (rebar approval) is recorded against this "
    "work. This document is the governed evidence reference for the East Slab "
    "structural scope."
)

# The W3-V3 constraint predicate (SPEC §6 P3.4).
#
# Held as source text for two reasons:
#   1. it is embedded verbatim into the snippet executed inside the twin-core
#      container (where this module does not exist);
#   2. it can be exec()'d on the host by
#      scripts/project_twin/test_verify_week3_predicate.py, which proves the
#      predicate is NON-VACUOUS (it rejects empty / unsorted / mis-typed
#      payloads) without needing the live stack.
#
# The rule this encodes: the seeded golden scenario MUST produce a non-empty,
# correctly-ranked constraint set with the expected rule firing. An
# always-empty constraints regression MUST fail verify-week3 — the previous
# implementation accepted valid-empty and so could not detect one.
_W3_CONSTRAINT_PREDICATE = r'''
EXPECTED_RULE = "LATE_PROCUREMENT"
REQUIRED_CONSTRAINT_FIELDS = ("id", "projectId", "sourceEntityId", "type", "severity", "score", "evidence")
C3_STATUS_EXPECTED = "NOT_AVAILABLE_DATA"


def check_constraints(status, data):
    """Return a list of failure strings for the live constraints payload.

    Non-vacuous by construction: emptiness is an explicit failure, the expected
    seeded rule must have fired, ranking order must hold, and the C3
    availability status must be exposed (SPEC §5 P2.2 / §6 P3.4).
    """
    fails = []
    if status != 200:
        return ["constraints HTTP " + str(status) + " (expected 200)"]

    cs = data.get("constraints")
    if not isinstance(cs, list):
        return ["constraints not an array"]
    if data.get("count") != len(cs):
        fails.append("count " + str(data.get("count")) + " != len(constraints) " + str(len(cs)))

    # NON-EMPTY (SPEC §6 P3.4): the seeded golden scenario must yield >=1
    # constraint. This is the assertion that makes an always-empty regression
    # fail the cumulative gate.
    if len(cs) == 0:
        fails.append(
            "constraints EMPTY: the seeded golden scenario must produce >=1 constraint "
            "(always-empty is a regression, not a valid empty state)"
        )

    for c in cs:
        for k in REQUIRED_CONSTRAINT_FIELDS:
            if k not in c:
                fails.append("constraint " + str(c.get("sourceEntityId")) + " missing " + k)
        if not isinstance(c.get("evidence"), list):
            fails.append("constraint " + str(c.get("sourceEntityId")) + " evidence not an array")

    # The seeded scenario's expected deterministic rule must actually fire.
    types = sorted({c.get("type") for c in cs})
    if cs and EXPECTED_RULE not in types:
        fails.append(
            "expected rule " + EXPECTED_RULE + " did not fire for the seeded golden scenario; got " + repr(types)
        )

    # Ranking order: score DESC, then sourceEntityId ASC (frozen §4 contract).
    prev_score = None
    prev_src = None
    for c in cs:
        score = c.get("score")
        src = c.get("sourceEntityId")
        if not isinstance(score, int):
            fails.append("constraint " + str(src) + " score is not an integer")
        elif prev_score is not None:
            if score > prev_score:
                fails.append("constraints not sorted score DESC at " + str(src))
            elif score == prev_score and prev_src is not None and str(src) < str(prev_src):
                fails.append("constraints tie not sorted sourceEntityId ASC at " + str(src))
        prev_score, prev_src = score, src

    # C3 availability exposure (SPEC §5 P2.2): the consumer must be able to
    # distinguish "no approvals pending" from "approval checking unavailable".
    rules_status = data.get("rulesStatus")
    if not isinstance(rules_status, dict):
        fails.append("missing rulesStatus (C3 availability must be exposed, SPEC P2.2)")
    elif rules_status.get("UNRESOLVED_APPROVAL") != C3_STATUS_EXPECTED:
        fails.append(
            "rulesStatus.UNRESOLVED_APPROVAL="
            + repr(rules_status.get("UNRESOLVED_APPROVAL"))
            + " != "
            + C3_STATUS_EXPECTED
        )

    return fails
'''


# The W3-V5 memory-tenant predicate (SPEC v2.0 §7 R3).
#
# Held as source text for the same two reasons as the constraint predicate:
#   1. it is embedded verbatim into the snippet executed inside the
#      memory-engine container (where this module does not exist);
#   2. it can be exec()'d on the host by
#      scripts/project_twin/test_verify_week3_predicate.py, which proves it is
#      NON-VACUOUS (it rejects the exact 409 INDEX_NOT_READY shape the FalkorDB
#      recreate incident produced) without needing the live stack.
#
# Why this check exists: reset-week3 reseeded the PROJECT graph but nothing
# restored the MEMORY tenant. A FalkorDB recreate therefore wiped
# memory_test_<tenant> while the Postgres registry row survived, so
# memory-engine returned 409 INDEX_NOT_READY and the W2 golden e2e failed with a
# misleading "No memory enrichments for this entity" message. That loss was
# silent to verify-week3, which never touched memory. This predicate makes it
# loud, and reset_week3() below now repairs it.
_W3_MEMORY_PREDICATE = r'''
EXPECTED_MEMORY_TENANT = "test_55f09eee"
EXPECTED_MEMORY_DOC_ID = "east-slab-structural-report"


def check_memory(status, data):
    """Return a list of failure strings for the live /v1/query payload.

    Non-vacuous by construction: a non-200, a non-OK code (including the
    409 INDEX_NOT_READY that a wiped FalkorDB graph produces), or an empty
    result list is an explicit FAILURE. The tenant must hold at least one
    retrievable chunk for the golden demo document.
    """
    fails = []
    if status != 200:
        return [
            "memory /v1/query HTTP " + str(status)
            + " (expected 200; 409 INDEX_NOT_READY means the canonical store was "
            + "wiped while the registry survived - run reset-week3 to repair)"
        ]
    if not isinstance(data, dict):
        return ["memory /v1/query body is not an object"]

    code = data.get("code")
    if code != "OK":
        fails.append(
            "memory /v1/query code=" + repr(code)
            + " (expected OK; " + repr(data.get("message"))
            + ")"
        )

    results = data.get("results")
    if not isinstance(results, list):
        fails.append("memory results not an array")
        return fails
    if len(results) == 0:
        fails.append(
            "memory results EMPTY: the golden tenant " + EXPECTED_MEMORY_TENANT
            + " must hold >=1 retrievable chunk (a wiped canonical store is a "
            + "regression, not a valid empty state)"
        )
        return fails

    doc_ids = {r.get("document_id") for r in results if isinstance(r, dict)}
    if EXPECTED_MEMORY_DOC_ID not in doc_ids:
        fails.append(
            "expected demo document " + EXPECTED_MEMORY_DOC_ID
            + " not among retrieved document_ids " + repr(sorted(d for d in doc_ids if d))
        )

    for r in results:
        if not isinstance(r, dict):
            continue
        if not r.get("text"):
            fails.append(
                "memory result " + str(r.get("document_id"))
                + " carries no text (retrieval would be ungrounded)"
            )

    return fails
'''


# The W3-V6 constraints time-scoping predicate (SPEC v2.0 §8 R7).
#
# Held as source text for the same two reasons as the other predicates:
#   1. it is embedded verbatim into the snippet executed inside the twin-core
#      container (where this module does not exist);
#   2. it can be exec()'d on the host by
#      scripts/project_twin/test_verify_week3_predicate.py, which proves it is
#      NON-VACUOUS without needing the live stack.
#
# WHY THIS CHECK EXISTS: the constraint-side `asOf` filter had NO falsifiable
# test anywhere. Reverting it (enrichGraphEdges(projectId, flat) instead of
# enrichGraphEdges(projectId, flat, evaluationTime)) left the entire unit suite
# green, because those fixtures are timeless. The filter is a no-op at
# current time -- in the live data every active twin_relationships row has
# valid_from <= now -- so only a HISTORICAL asOf can distinguish a wired filter
# from an un-wired one. This is the live counterpart of the R1 unit tests and is
# the check that would have caught an un-wired filter.
#
# WHY 2020 IS NOT AN ARBITRARY THRESHOLD: the golden scenario's supporting
# relationships carry valid_from well after 2020, so a pre-validity instant must
# yield a valid-but-EMPTY constraint list. HTTP 200 + empty is the correct
# "valid empty" signal (SPEC §15); emptiness at that instant is the EXPECTED
# result, and a NON-EMPTY result there is the failure (it means asOf was ignored).
_W3_ASOF_PREDICATE = r'''
PRE_VALIDITY_ASOF = "2020-01-01T00:00:00.000Z"


def check_constraints_time_scoped(now_status, now_data, past_status, past_data):
    """Return a list of failure strings for the two live constraints payloads.

    Non-vacuous by construction:
      - the present-tense payload must be NON-EMPTY (otherwise an always-empty
        regression would make the historical assertion trivially true), and
      - the pre-validity payload must be HTTP 200 with ZERO constraints.
    A non-empty historical payload means the asOf filter is not wired, which is
    exactly the regression this check exists to catch.
    """
    fails = []

    if now_status != 200:
        return ["constraints (now) HTTP " + str(now_status) + " (expected 200)"]
    now_cs = now_data.get("constraints")
    if not isinstance(now_cs, list):
        return ["constraints (now) not an array"]
    if len(now_cs) == 0:
        fails.append(
            "constraints (now) EMPTY: the seeded golden scenario must produce >=1 "
            "constraint, otherwise the historical assertion below is vacuous"
        )

    if past_status != 200:
        fails.append(
            "constraints (asOf=" + PRE_VALIDITY_ASOF + ") HTTP " + str(past_status)
            + " (expected 200 with a valid-empty list, not an error)"
        )
        return fails
    past_cs = past_data.get("constraints")
    if not isinstance(past_cs, list):
        fails.append("constraints (asOf=" + PRE_VALIDITY_ASOF + ") not an array")
        return fails

    if len(past_cs) > 0:
        fails.append(
            "constraints NOT time-scoped: asOf=" + PRE_VALIDITY_ASOF
            + " (before every supporting relationship's valid_from) returned "
            + str(len(past_cs)) + " constraint(s) "
            + repr(sorted({c.get("type") for c in past_cs}))
            + " -- the asOf filter is not wired (the historical payload must be empty)"
        )

    return fails
'''


def _w3_py_script(body: str) -> str:
    """Wrap a python snippet with the shared golden headers (urllib, bounded)."""
    return f'''
import json, os, sys, urllib.request
pid = "{GOLDEN_PROJECT_ID}"
eid = "{GOLDEN_ENTITY_ID}"
TWIN_KEY = os.environ.get("TWIN_INTERNAL_API_KEY", "")

def twin_get(path):
    req = urllib.request.Request(
        f"http://twin-context-api:8020/v1/projects/{{pid}}{{path}}",
        headers={{"X-Internal-Key": TWIN_KEY}},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{{}}")
    except Exception as e:
        return 0, {{"error": str(e)}}
{body}
'''


async def _verify_w3_context_envelope() -> bool:
    """W3-V1: live Context envelope carries W2 fields + top-level impact/constraints
    and returns valid-shaped values for the golden entity."""
    script = _w3_py_script(r'''
status, ctx = twin_get(f"/entities/{eid}/context?include=impact,constraints,evidence,memory")
fails = []
if status != 200:
    fails.append("context HTTP " + str(status))
else:
    for k in ("documents", "evidence", "memory", "schedule", "procurement", "issues", "freshness", "warnings"):
        if k not in ctx:
            fails.append("missing W2 field " + k)
    if "impact" not in ctx or "constraints" not in ctx:
        fails.append("missing top-level impact/constraints")
    elif not isinstance(ctx["impact"].get("affected"), list) or not isinstance(ctx["constraints"], list):
        fails.append("impact.affected/constraints not arrays")
    if ctx.get("knowledge", {}).get("classesPresent") is None:
        fails.append("missing knowledge.classesPresent")
print("W3V1: status=" + str(status) + " impact_affected=" + str(len(ctx.get("impact", {}).get("affected", []))) +
      " constraints=" + str(len(ctx.get("constraints", []))) + " evidence=" + str(len(ctx.get("evidence", []))) +
      " warnings=" + str(len(ctx.get("warnings", []))))
if not fails:
    raise SystemExit(0)
print("W3V1_FAILS: " + "; ".join(fails))
raise SystemExit(1)
''')
    res = await run_cmd(["docker", "exec", "twin-core", "python", "-c", script], check=False)
    if res.returncode == 0:
        logger.info(f"W3 Context envelope OK: {res.stdout.strip()}")
        return True
    logger.error(f"W3 Context envelope failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def _verify_w3_impact_endpoint() -> bool:
    """W3-V2: live /impact endpoint returns a valid ImpactEnvelope (200, entityId,
    affected array) for the golden entity — no raw Falkor records, no 5xx."""
    script = _w3_py_script(r'''
status, env = twin_get(f"/entities/{eid}/impact")
fails = []
if status != 200:
    fails.append("impact HTTP " + str(status) + " (expected 200)")
elif env.get("entityId") != eid:
    fails.append("impact.entityId=" + str(env.get("entityId")) + " != " + eid)
elif not isinstance(env.get("affected"), list):
    fails.append("impact.affected not an array")
else:
    for a in env["affected"]:
        if "path" not in a or not isinstance(a["path"], list):
            fails.append("affected entity " + str(a.get("entityId")) + " missing path array")
print("W3V2: impact_affected=" + str(len(env.get("affected", []))))
if not fails:
    raise SystemExit(0)
print("W3V2_FAILS: " + "; ".join(fails))
raise SystemExit(1)
''')
    res = await run_cmd(["docker", "exec", "twin-core", "python", "-c", script], check=False)
    if res.returncode == 0:
        logger.info(f"W3 Impact endpoint OK: {res.stdout.strip()}")
        return True
    logger.error(f"W3 Impact endpoint failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def _verify_w3_constraints_endpoint() -> bool:
    """W3-V3: live /constraints endpoint returns a NON-EMPTY, correctly-ranked
    constraint set for the seeded golden scenario, with the expected rule firing
    and C3 availability exposed (SPEC §6 P3.4).

    Previously this check accepted valid-empty, so an always-empty-constraints
    regression still printed PASS 5/5. The predicate now fails on empty output.
    """
    script = _w3_py_script(_W3_CONSTRAINT_PREDICATE + r'''
status, data = twin_get(f"/constraints")
fails = check_constraints(status, data)
cs = data.get("constraints") if isinstance(data, dict) else None
print("W3V3: status=" + str(status) + " constraints=" + str(data.get("count", 0)) +
      " types=" + str(sorted({c.get("type") for c in (cs or [])})) +
      " rulesStatus=" + str(data.get("rulesStatus")))
if not fails:
    raise SystemExit(0)
print("W3V3_FAILS: " + "; ".join(fails))
raise SystemExit(1)
''')
    res = await run_cmd(["docker", "exec", "twin-core", "python", "-c", script], check=False)
    if res.returncode == 0:
        logger.info(f"W3 Constraints endpoint OK: {res.stdout.strip()}")
        return True
    logger.error(f"W3 Constraints endpoint failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def _verify_w3_unit_mismatch_endpoint() -> bool:
    """W3-V4: /procurement/mismatches returns a list (truthful UNIT_MISMATCH
    exposure — never a conclusion). Valid empty allowed."""
    script = _w3_py_script(r'''
status, data = twin_get(f"/procurement/mismatches")
fails = []
if status != 200:
    fails.append("mismatches HTTP " + str(status) + " (expected 200)")
elif not isinstance(data.get("mismatches"), list):
    fails.append("mismatches not an array")
print("W3V4: mismatches=" + str(data.get("count", 0)))
if not fails:
    raise SystemExit(0)
print("W3V4_FAILS: " + "; ".join(fails))
raise SystemExit(1)
''')
    res = await run_cmd(["docker", "exec", "twin-core", "python", "-c", script], check=False)
    if res.returncode == 0:
        logger.info(f"W3 UNIT_MISMATCH endpoint OK: {res.stdout.strip()}")
        return True
    logger.error(f"W3 UNIT_MISMATCH endpoint failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def _verify_w3_memory_tenant() -> bool:
    """W3-V5: the golden memory tenant is indexed and retrievable (SPEC v2.0 §7 R3).

    Why this check exists: reset-week3 previously reseeded only the PROJECT graph,
    so a FalkorDB recreate wiped graph memory_test_<tenant> while the Postgres
    memory_engine.document_registry row survived. memory-engine then answered
    409 INDEX_NOT_READY and the W2 golden e2e failed with a misleading
    "No memory enrichments for this entity" message that looked like a code bug.
    verify-week3 never touched memory, so the loss was silent to the gate.

    Note the registry is NOT a readiness authority: it reports stage="ready"
    even with the graph wiped, so this check queries the engine's retrieval path,
    which is the only authority on whether memory can actually be retrieved.

    Runs INSIDE the memory-engine container because that is where the engine's
    own INTERNAL_API_KEY lives; twin-core carries only TWIN_INTERNAL_API_KEY,
    which the memory engine rejects with 401.
    """
    script = _W3_MEMORY_PREDICATE + r'''
import json as _json, os as _os, urllib.error as _ue, urllib.request as _ur

_url = "http://localhost:8005/v1/query"
_body = _json.dumps({
    "collection_ids": [EXPECTED_MEMORY_TENANT],
    "query": "East Slab Structural Report",
    "top_k": 5,
    "document_ids": [],
    "retrieval": {"vector": True},
    "tenant_id": EXPECTED_MEMORY_TENANT,
}).encode()
_req = _ur.Request(
    _url, data=_body,
    headers={"X-Internal-Key": _os.environ.get("INTERNAL_API_KEY", ""),
             "Content-Type": "application/json"},
    method="POST",
)
try:
    with _ur.urlopen(_req, timeout=30) as _r:
        _status, _data = _r.status, _json.loads(_r.read())
except _ue.HTTPError as _e:
    _status = _e.code
    try:
        _data = _json.loads(_e.read() or b"{}")
    except Exception:
        _data = {}
except Exception as _e:
    _status, _data = 0, {"error": str(_e)}

fails = check_memory(_status, _data)
print("W3V5: status=" + str(_status) + " code=" + str(_data.get("code")) +
      " results=" + str(len(_data.get("results") or [])))
if not fails:
    raise SystemExit(0)
print("W3V5_FAILS: " + "; ".join(fails))
raise SystemExit(1)
'''
    res = await run_cmd(["docker", "exec", "memory-engine", "python3", "-c", script], check=False)
    if res.returncode == 0:
        logger.info(f"W3 memory tenant OK: {res.stdout.strip()}")
        return True
    logger.error(f"W3 memory tenant failed: {res.stdout.strip()} {res.stderr.strip()}")
    return False


async def _verify_w3_constraints_time_scoped() -> bool:
    """W3-V6: the constraint surface is TIME-SCOPED by the request's evaluationTime
    (SPEC v2.0 §8 R7).

    Why this check exists: the constraint-side `asOf` filter had NO falsifiable test
    anywhere. Reverting it left the whole unit suite green because those fixtures are
    timeless, and at current time the filter is a NO-OP in the live data (every active
    twin_relationships row has valid_from <= now). Only a HISTORICAL asOf can tell a
    wired filter from an un-wired one, so this is the live counterpart of the R1 unit
    tests and the check that would have caught an un-wired filter.

    Observed behaviour this asserts (verified live before writing it):
      GET /constraints                              -> 200, count=1 [LATE_PROCUREMENT]
      GET /constraints?asOf=2020-01-01T00:00:00.000Z -> 200, count=0 []
    HTTP 200 + empty is the correct "valid empty" signal (SPEC §15): emptiness at a
    pre-validity instant is EXPECTED, and a NON-EMPTY result there is the failure.
    """
    asof = "2020-01-01T00:00:00.000Z"
    script = _w3_py_script(
        _W3_ASOF_PREDICATE
        + r'''
now_status, now_data = twin_get("/constraints")
past_status, past_data = twin_get("/constraints?asOf=''' + asof + r'''")
fails = check_constraints_time_scoped(now_status, now_data, past_status, past_data)
print("W3V6: now_status=" + str(now_status) + " now_count=" + str(now_data.get("count")) +
      " past_status=" + str(past_status) + " past_count=" + str(past_data.get("count")) +
      " asof=" + "''' + asof + r'''")
if not fails:
    raise SystemExit(0)
print("W3V6_FAILS: " + "; ".join(fails))
raise SystemExit(1)
'''
    )
    res = await run_cmd(["docker", "exec", "twin-core", "python", "-c", script], check=False)
    if res.returncode == 0:
        logger.info(f"W3 constraints time-scoping OK: {res.stdout.strip()}")
        return True
    logger.error(
        f"W3 constraints time-scoping failed: {res.stdout.strip()} {res.stderr.strip()}"
    )
    return False


async def verify_week3() -> bool:
    """Cumulative Week-3 verification (SPEC §16.7 / §17 T19-T20).

    Composes the Week-2 semantic guard (W1/W2 frozen-contract regression) with
    the W3 deterministic-backend checks. Does not rerun passing suites for
    ceremony. Fails closed (non-zero exit) on any semantic FAIL.
    """
    logger.info("=== Verifying Week-3 (cumulative semantic) ===")
    checks = [
        ("Week-2 semantic guard (W1/W2 regression)", verify_week2),
        ("W3 Context envelope (W2 fields + impact/constraints)", _verify_w3_context_envelope),
        ("W3 Impact endpoint (valid envelope)", _verify_w3_impact_endpoint),
        ("W3 Constraints endpoint (non-empty, ranked, expected rule, C3 status)", _verify_w3_constraints_endpoint),
        ("W3 UNIT_MISMATCH endpoint (truthful exposure)", _verify_w3_unit_mismatch_endpoint),
        ("W3 Memory tenant readiness (canonical store indexed)", _verify_w3_memory_tenant),
        ("W3 Constraints time-scoping (historical asOf excludes not-yet-valid)", _verify_w3_constraints_time_scoped),
    ]
    results = {}
    for name, fn in checks:
        logger.info(f"Checking: {name}...")
        results[name] = await fn()

    passed = sum(1 for v in results.values() if v)
    total = len(results)
    logger.info(f"verify-week3: {'PASS' if passed == total else 'FAIL'} ({passed}/{total} semantic checks passed)")
    for name, ok in results.items():
        logger.info(f"  {name}: {'PASS' if ok else 'FAIL'}")
    return passed == total


async def _restore_w3_memory_tenant() -> bool:
    """Ensure the golden memory tenant is indexed and retrievable (SPEC v2.0 §7 R3).

    WHY: reset-week3 reseeded only the PROJECT graph. A FalkorDB recreate wiped
    graph memory_test_<tenant> while the Postgres registry row survived, so
    memory-engine returned 409 INDEX_NOT_READY and TwinContext degraded to
    memory=[] + MEMORY_UNAVAILABLE — surfacing as a misleading "No memory
    enrichments for this entity" W2 e2e failure that looked like a code bug.

    IDEMPOTENT BY CONSTRUCTION: if /v1/query already answers OK with >=1 chunk,
    this is a NO-OP (no write at all). It only ingests when the tenant is not
    actually retrievable.

    WHY A VERSION BUMP: the engine applies a content-addressed embed-skip
    (ingestor.py: same tenant/doc/version + identical content_hash => skip the
    embed AND the graph write). Re-ingesting the same version therefore returns
    embedding_dim=0 and does NOT repopulate a wiped graph. Bumping past the
    registry's active_version forces a genuine re-embed + re-index. Nothing in
    the repo asserts a specific active_version, so this is safe.

    WHY THE ENGINE'S OWN ROUTES: /ingest and /v1/query are the engine's
    supported contract. No direct FalkorDB or registry writes are performed, so
    the restore exercises the same path production uses.

    Runs INSIDE the memory-engine container: it holds the engine's own
    INTERNAL_API_KEY, which is the key /ingest and /v1/query actually validate.
    """
    body = _W3_MEMORY_PREDICATE + '''
import json as _json, os as _os, urllib.error as _ue, urllib.request as _ur

_TENANT = EXPECTED_MEMORY_TENANT
_DOC_ID = EXPECTED_MEMORY_DOC_ID
_TITLE = ''' + json.dumps(GOLDEN_MEMORY_DOC_TITLE) + '''
_RAW = ''' + json.dumps(GOLDEN_MEMORY_DOC_TEXT) + '''
_KEY = _os.environ.get("INTERNAL_API_KEY", "")
_BASE = "http://localhost:8005"


def _get(path):
    _req = _ur.Request(_BASE + path, headers={"X-Internal-Key": _KEY})
    try:
        with _ur.urlopen(_req, timeout=30) as _r:
            return _r.status, _json.loads(_r.read())
    except _ue.HTTPError as _e:
        try:
            return _e.code, _json.loads(_e.read() or b"{}")
        except Exception:
            return _e.code, {}
    except Exception as _e:
        return 0, {"error": str(_e)}


def _post(path, obj, timeout=180):
    _req = _ur.Request(
        _BASE + path, data=_json.dumps(obj).encode(),
        headers={"X-Internal-Key": _KEY, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with _ur.urlopen(_req, timeout=timeout) as _r:
            return _r.status, _json.loads(_r.read())
    except _ue.HTTPError as _e:
        try:
            return _e.code, _json.loads(_e.read() or b"{}")
        except Exception:
            return _e.code, {}
    except Exception as _e:
        return 0, {"error": str(_e)}


def _query():
    return _post("/v1/query", {
        "collection_ids": [_TENANT],
        "query": "East Slab Structural Report",
        "top_k": 5,
        "document_ids": [],
        "retrieval": {"vector": True},
        "tenant_id": _TENANT,
    }, timeout=60)


# 1. Already retrievable? Then this is a no-op — never mutate a healthy tenant.
_s, _d = _query()
if not check_memory(_s, _d):
    print("W3V5_RESTORE: already ready (status=" + str(_s) + " results="
          + str(len(_d.get("results") or [])) + ") - no-op")
    raise SystemExit(0)

print("W3V5_RESTORE: tenant not retrievable (status=" + str(_s)
      + " code=" + str(_d.get("code")) + ") - restoring")

# 2. Determine the version that forces a real re-index.
_current, _found = 1, False
_ls, _ld = _get("/v1/collections/" + _TENANT + "/documents")
if _ls == 200:
    for _f in (_ld.get("files") or []):
        if isinstance(_f, dict) and _f.get("file_id") == _DOC_ID:
            _found = True
            try:
                _current = int(((_f.get("engine_status") or {}).get("version")) or 1)
            except Exception:
                _current = 1
_next_version = (_current + 1) if _found else 1

# 3. Ingest via the engine's own route.
_is, _id = _post("/ingest", {
    "tenant_id": _TENANT,
    "doc_id": _DOC_ID,
    "title": _TITLE,
    "version": _next_version,
    "raw_text": _RAW,
})
if _is != 200 or _id.get("status") != "ok":
    print("W3V5_RESTORE_FAILS: ingest HTTP " + str(_is) + " " + _json.dumps(_id)[:300])
    raise SystemExit(1)
print("W3V5_RESTORE: ingested " + _DOC_ID + " v" + str(_next_version)
      + " chunks=" + str(_id.get("chunks")) + " embedding_dim=" + str(_id.get("embedding_dim")))

# 4. Confirm the restore actually made memory retrievable.
_s2, _d2 = _query()
_fails = check_memory(_s2, _d2)
if _fails:
    print("W3V5_RESTORE_FAILS: post-restore verify: " + "; ".join(_fails))
    raise SystemExit(1)
print("W3V5_RESTORE_OK: retrievable, results=" + str(len(_d2.get("results") or [])))
raise SystemExit(0)
'''
    res = await run_cmd(
        ["docker", "exec", "memory-engine", "python3", "-c", body], check=False
    )
    if res.returncode == 0:
        logger.info(f"W3 memory tenant restore OK: {res.stdout.strip()}")
        return True
    logger.error(
        f"W3 memory tenant restore failed: {res.stdout.strip()} {res.stderr.strip()}"
    )
    return False


async def reset_week3() -> bool:
    """Cumulative Week-3 reset (SPEC §16.7). Restores the Week-2 viewer/model
    baseline plus the Week-3 source states via the EXISTING cumulative reset;
    no demo-only direct mutation of canonical Twin stores when the source path
    is the behavior under test."""
    logger.info("=== Resetting Week-3 (cumulative) ===")
    # Week-1 foundation once, then Week-2 behavior, then verify-week2 to confirm
    # the baseline the W3 checks compose on top of.
    ok = await reset_week1_foundation()
    ok = ok and await reset_week2_behavior()
    ok = ok and await verify_week2()
    # The MEMORY tenant is part of the Week-2 baseline the W3 checks and the W2
    # golden e2e depend on: a FalkorDB recreate wipes graph memory_test_<tenant>
    # while the registry survives, which previously surfaced only as a misleading
    # W2 e2e "No memory enrichments" failure. Restore it explicitly (no-op when
    # already retrievable).
    ok = ok and await _restore_w3_memory_tenant()
    logger.info(f"reset-week3: {'PASS' if ok else 'FAIL'}")
    return ok


async def main():
    parser = argparse.ArgumentParser(description='Week-3 Cumulative Reset/Verify Script')
    parser.add_argument('command', choices=['reset-week1', 'reset-week2', 'verify-week2', 'reset-all', 'verify-all', 'reset-week3', 'verify-week3'])
    args = parser.parse_args()

    success = True
    try:
        if args.command == 'reset-week1':
            success = await reset_week1_foundation()
        elif args.command == 'reset-week2':
            # CUMULATIVE (SPEC §2.4/§16.1): Week-1 foundation first, then Week-2.
            success = await reset_week1_foundation()
            success = success and await reset_week2_behavior()
        elif args.command == 'reset-week3':
            success = await reset_week3()
        elif args.command == 'reset-all':
            # Week-1 runs exactly ONCE, then Week-2, then Week-3 reset, then verify-week3.
            success = await reset_week1_foundation()
            success = success and await reset_week2_behavior()
            success = success and await verify_week3()
        elif args.command == 'verify-week2':
            success = await verify_week2()
        elif args.command == 'verify-week3':
            success = await verify_week3()
        elif args.command == 'verify-all':
            # verify-all = cumulative reset then verify-week3 (composes W1/W2).
            success = await reset_week1_foundation()
            success = success and await reset_week2_behavior()
            success = success and await verify_week3()
    except RuntimeError as e:
        logger.error(f"FATAL: {e}")
        sys.exit(1)

    # Fail closed: any non-passing step yields a non-zero exit.
    sys.exit(0 if success else 1)

if __name__ == '__main__':
    asyncio.run(main())