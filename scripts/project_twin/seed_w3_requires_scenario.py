#!/usr/bin/env python3
"""
W3 golden-scenario governed mapping seed (SPEC §16.2/§16.6 — T18 prerequisite).

Adds the governed PROJECT_MAPPING that makes the Week-3 golden scenario
deterministic and NON-EMPTY without touching any W2-frozen contract:

    A-824 (In-progress, plannedStart 2026-09-01) REQUIRES M22-REBAR
        <- SUPPLIES PO-182-1 (ERPNext scheduleDate 2026-09-15, canonicalized by
           the real golden ERP sync)

C2 LATE_PROCUREMENT then fires deterministically: required delivery
(2026-09-15) > activity plannedStart (2026-09-01) with the activity NOT
completed. A-821 stays COMPLETE (W2-frozen) — this mapping is on the separate
non-frozen A-824.

Mechanism mirrors the W2 A1-A4 governed seed exactly: a PROJECT_MAPPING row
(from A-824's openproject source identity -> canonical M22-REBAR entity) is
upserted idempotently, then the golden Falkor graph is REBUILT from PostgreSQL
truth via Projector.rebuild (the exact reset-week2 mechanism) so the mapping is
projected. No direct mutation of twin stores outside the established governed
seed + projector path.

Usage:
  python3 scripts/project_twin/seed_w3_requires_scenario.py
  (run from repo root; POSTGRES_URL/FALKORDB_URL available host-side like reset.py)
"""
import os
import subprocess
import sys
from pathlib import Path

import psycopg2
import psycopg2.extras

REPO_ROOT = Path(__file__).resolve().parents[2]
GOLDEN_PROJECT_ID = "224d21f4-27cb-45a2-b661-dfd97f925f8d"
SYSTEM_UUID = "00000000-0000-0000-0000-000000000001"


def connect():
    return psycopg2.connect(os.environ["POSTGRES_URL"])


def upsert_mapping(cur, project_id, from_si_id, from_conn_id, to_entity_id, rtype, provenance, created_by):
    cur.execute(
        """
        INSERT INTO project_twin.twin_project_mappings (
            project_id, from_source_entity_id, from_source_connection_id,
            to_canonical_entity_id, relationship_type, mapping_authority,
            provenance, created_by
        ) VALUES (%s, %s, %s, %s, %s, 'PROJECT_MAPPING', %s, %s)
        ON CONFLICT (project_id, from_source_entity_id, to_canonical_entity_id, relationship_type)
        DO UPDATE SET updated_at = CURRENT_TIMESTAMP, mapping_authority = 'PROJECT_MAPPING'
        """,
        (
            project_id,
            from_si_id,
            from_conn_id,
            to_entity_id,
            rtype,
            psycopg2.extras.Json(provenance),
            created_by,
        ),
    )


def main() -> int:
    conn = connect()
    try:
        with conn.cursor() as cur:
            # A-824 canonical entity + its ACTIVE openproject source identity.
            cur.execute(
                "SELECT id FROM project_twin.twin_entities "
                "WHERE project_id=%s AND canonical_key='A-824' AND active",
                (GOLDEN_PROJECT_ID,),
            )
            row = cur.fetchone()
            if not row:
                print("FATAL: A-824 canonical entity not found", file=sys.stderr)
                return 2
            a824_id = row[0]

            cur.execute(
                "SELECT si.id, si.source_connection_id FROM project_twin.twin_source_identities si "
                "WHERE si.project_id=%s AND si.entity_id=%s AND si.active "
                "ORDER BY si.created_at LIMIT 1",
                (GOLDEN_PROJECT_ID, a824_id),
            )
            a824_si = cur.fetchone()
            if not a824_si:
                print("FATAL: A-824 source identity not found", file=sys.stderr)
                return 2

            # Canonical M22-REBAR entity.
            cur.execute(
                "SELECT id FROM project_twin.twin_entities "
                "WHERE project_id=%s AND canonical_key='M22-REBAR' AND active",
                (GOLDEN_PROJECT_ID,),
            )
            m22 = cur.fetchone()
            if not m22:
                print("FATAL: M22-REBAR canonical entity not found", file=sys.stderr)
                return 2

            provenance = {
                "governanceDecision": "W3 golden scenario (T18)",
                "decisionUrl": "week-3-working-plan §18 (Week-3 gate)",
                "governanceRecordedAt": "2026-09-07T00:00:00Z",
                "mechanism": "PROJECT_MAPPING",
                "operator": SYSTEM_UUID,
                "target": "W3-REQ-A824",
                "evidence": ["A-824 canonicalized In-progress/start 2026-09-01 via real OP sync",
                             "PO-182-1 scheduleDate 2026-09-15 canonicalized via real golden ERP sync"],
            }
            upsert_mapping(
                cur, GOLDEN_PROJECT_ID,
                a824_si[0], a824_si[1], m22[0], "REQUIRES",
                provenance, SYSTEM_UUID,
            )
            conn.commit()
            print(f"OK: upserted A-824 REQUIRES M22-REBAR governed mapping "
                  f"(a824_si={a824_si[0]}, m22={m22[0]})")
    except Exception as e:  # noqa: BLE001
        conn.rollback()
        print(f"FATAL: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    # Rebuild the golden Falkor graph from PG truth (exact reset-week2 mechanism).
    # Run inside the twin-core container where the app package + env live.
    script = r'''
import os
from app.services.projector import Projector
from app.services.database import Database
db = Database(os.environ["POSTGRES_URL"])
proj = Projector(os.environ["FALKORDB_URL"], db)
pid = "224d21f4-27cb-45a2-b661-dfd97f925f8d"
gname = proj.graph_name("test_55f09eee", pid)
proj.rebuild(pid, "test_55f09eee", gname)
g = proj.redis_client.graph(gname)
r = g.query("MATCH (a:Entity {canonicalKey: 'A-824'})-[rel:REQUIRES]->(b:Entity) RETURN b.canonicalKey").result_set
print(f"REBUILD A-824 REQUIRES -> {r}")
if any('M22-REBAR' in str(x) for x in r):
    raise SystemExit(0)
raise SystemExit(1)
'''
    res = subprocess.run(
        ["docker", "exec", "-w", "/app", "twin-core", "python", "-c", script],
        capture_output=True, text=True, timeout=120,
    )
    print(res.stdout[-400:])
    if res.returncode != 0:
        print(f"FATAL: graph rebuild/verify failed: {res.stderr[-400:]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
