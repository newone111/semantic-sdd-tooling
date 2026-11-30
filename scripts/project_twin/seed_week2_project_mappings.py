#!/usr/bin/env python3
"""
Week-2 A1-A4 Project Mapping seed (Option P — governed Project Mapping authority).

Discovers canonical entities and source identities by stable canonical key inside a
target project, then upserts the four governed mappings into
project_twin.twin_project_mappings. No hardcoded production UUIDs: every ID is
resolved from the live twin DB by canonical key (SPEC §14.3 forbids hardcoded
mappings in production code).

Targets (frozen Week-1 blockers, 23_SOURCE_AUTHORITY_BLOCKERS.md):
  A1  A-821 BUILDS East Slab         (Activity -> IFC Asset)
  A2  A-821 COSTED_BY BOQ-03.22      (Activity -> BOQItem)
  A3  A-821 REQUIRES M22-REBAR       (Activity -> Material)
  A4  Evidence SUPPORTS RFI-091      (Evidence -> Issue)

Usage:
  python scripts/project_twin/seed_week2_project_mappings.py \
      --project-key proj-18ff7a [--created-by SYSTEM]
"""
import argparse
import os
import sys

import psycopg2
import psycopg2.extras

RELATIONSHIP_TYPES = ("BUILDS", "COSTED_BY", "REQUIRES", "PRECEDES", "CONTAINS", "SUPPLIES", "BLOCKS", "SUPPORTS")


def connect():
    url = os.getenv("TWIN_BFF_POSTGRES_URL") or os.getenv("POSTGRES_URL")
    if not url:
        print("FATAL: TWIN_BFF_POSTGRES_URL or POSTGRES_URL must be set", file=sys.stderr)
        sys.exit(2)
    return psycopg2.connect(url)


def lookup_entity(cur, project_id: str, entity_type: str, canonical_key: str):
    cur.execute(
        "SELECT id, entity_type, canonical_key, display_name FROM project_twin.twin_entities "
        "WHERE project_id=%s AND entity_type=%s AND canonical_key=%s AND active ORDER BY created_at LIMIT 1",
        (project_id, entity_type, canonical_key),
    )
    return cur.fetchone()


def lookup_asset(cur, project_id: str, canonical_like: str):
    cur.execute(
        "SELECT id, entity_type, canonical_key, display_name FROM project_twin.twin_entities "
        "WHERE project_id=%s AND entity_type='Asset' AND canonical_key ILIKE %s AND active "
        "ORDER BY created_at LIMIT 1",
        (project_id, canonical_like),
    )
    return cur.fetchone()


def read_fixture_slab_guid():
    """Discover the East Slab element GUID from the authoritative demo IFC fixture.

    No hardcoded/fabricated GUID: the identity is read from samples/demo.ifc, the
    file the viewer actually streams. worker.py derives the Asset canonical key as
    {model_key}|{element GlobalId}, so the seeded mapping must target the same key.
    """
    import re
    import pathlib
    fixture = pathlib.Path(__file__).resolve().parents[2] / "samples" / "demo.ifc"
    if not fixture.exists():
        raise RuntimeError("samples/demo.ifc missing — cannot discover East Slab element GUID")
    text = fixture.read_text(errors="replace")
    # The IFC STEP line is: IFCSLAB('0eSt5LaB...',#2,...); — capture the
    # GUID INSIDE the single quotes (the prior [^,]+ capture kept the quotes
    # and failed the fullmatch below, breaking the fixture-derived lookup).
    m = re.search(r"IFCSLAB\s*\(\s*'([0-9A-Za-z_$+]{16,64})'", text)
    if not m:
        raise RuntimeError("samples/demo.ifc has no IFCSLAB element — fixture is not the East Slab model")
    guid = m.group(1).strip()
    if not re.fullmatch(r"[0-9A-Za-z_$+]{16,64}", guid):
        raise RuntimeError(f"samples/demo.ifc IFCSLAB GUID looks invalid: {guid!r}")
    return guid


def lookup_asset_by_fixture(cur, project_id: str, fixture_guid: str):
    """Resolve the ACTIVE Asset whose canonical key matches {model_key}|{fixture_guid}.

    Mirrors twin-ifc api_main.resolve_ifc_guid: model_key comes from the project's
    active model revision -> twin_models.model_key; the element GUID comes from the
    demo fixture. This is the key the viewer's web-ifc parse will produce, so the
    A1 BUILDS mapping targets the asset a real selection resolves to.
    """
    cur.execute(
        "SELECT m.model_key FROM project_twin.twin_models m "
        "JOIN project_twin.twin_model_revisions mr ON mr.model_id = m.id "
        "WHERE m.project_id=%s AND mr.active ORDER BY mr.created_at LIMIT 1",
        (project_id,),
    )
    row = cur.fetchone()
    if not row:
        raise RuntimeError(f"no active model revision for project {project_id} — cannot derive asset key")
    model_key = row[0]
    canonical = f"{model_key}|{fixture_guid}"
    cur.execute(
        "SELECT id, entity_type, canonical_key, display_name FROM project_twin.twin_entities "
        "WHERE project_id=%s AND entity_type='Asset' AND canonical_key=%s AND active "
        "ORDER BY created_at LIMIT 1",
        (project_id, canonical),
    )
    return cur.fetchone(), canonical


def lookup_source_identity(cur, project_id: str, connection_id: str | None, record_type: str, record_id_like: str):
    if connection_id:
        cur.execute(
            "SELECT si.id, si.source_connection_id, si.record_type, si.record_id "
            "FROM project_twin.twin_source_identities si "
            "WHERE si.project_id=%s AND si.source_connection_id=%s AND si.record_type=%s "
            "AND si.record_id ILIKE %s AND si.active ORDER BY si.created_at LIMIT 1",
            (project_id, connection_id, record_type, record_id_like),
        )
    else:
        cur.execute(
            "SELECT si.id, si.source_connection_id, si.record_type, si.record_id "
            "FROM project_twin.twin_source_identities si "
            "WHERE si.project_id=%s AND si.record_type=%s AND si.record_id ILIKE %s AND si.active "
            "ORDER BY si.created_at LIMIT 1",
            (project_id, record_type, record_id_like),
        )
    return cur.fetchone()


def lookup_source_identity_by_entity(cur, project_id: str, entity_id):
    """Resolve the ACTIVE source identity that points AT the given canonical entity.

    Used for the A4 left endpoint (Evidence -> Issue): the from-endpoint must be
    the Evidence's own source identity, never the Issue's (the previous
    record_id ILIKE '%91%' lookup matched RFI-091's own SI — a numeric-
    coincidence self-loop, SPEC §14.3 forbidden).
    """
    cur.execute(
        "SELECT si.id, si.source_connection_id, si.record_type, si.record_id "
        "FROM project_twin.twin_source_identities si "
        "WHERE si.project_id=%s AND si.entity_id=%s AND si.active "
        "ORDER BY si.created_at LIMIT 1",
        (project_id, entity_id),
    )
    return cur.fetchone()


def upsert_mapping(cur, mapping: dict):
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
            mapping["project_id"],
            mapping["from_source_entity_id"],
            mapping["from_source_connection_id"],
            mapping["to_canonical_entity_id"],
            mapping["relationship_type"],
            psycopg2.extras.Json(mapping["provenance"]),
            mapping["created_by"],
        ),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-key", required=True, help="Project key that holds the golden chain (e.g. proj-18ff7a)")
    parser.add_argument("--created-by", default="00000000-0000-0000-0000-000000000001", help="creator UUID for audit trail (default = documented SYSTEM operator UUID)")
    args = parser.parse_args()

    # SYSTEM operator UUID documented in 08_AUTHORITY_RESOLUTION.md (governed seeds).
    SYSTEM_UUID = "00000000-0000-0000-0000-000000000001"
    created_by = args.created_by if args.created_by else SYSTEM_UUID

    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM project_twin.twin_projects WHERE project_key=%s AND active", (args.project_key,))
            row = cur.fetchone()
            if not row:
                print(f"FATAL: project_key {args.project_key!r} not found", file=sys.stderr)
                return 2
            project_id = row[0]

            # --- Resolve A1-A4 endpoints by canonical key (no hardcoded UUIDs) ---
            activity_a821 = lookup_entity(cur, project_id, "Activity", "A-821")
            slab = None
            # Derive the Asset identity from the authoritative demo IFC fixture
            # (worker.py canonical key = {model_key}|{element GlobalId}); only if the
            # fixture-derived asset is absent do we fall back to a legacy
            # '%east-slab%' match so pre-existing synthetic rows are still found.
            try:
                fixture_guid = read_fixture_slab_guid()
                slab, fixture_canonical = lookup_asset_by_fixture(cur, project_id, fixture_guid)
                if slab is None:
                    print(f"INFO: no Asset with canonical key {fixture_canonical!r} — "
                          f"fixture-derived asset missing (legacy synthetic row in use)")
            except RuntimeError as e:
                print(f"INFO: {e} — falling back to legacy asset lookup")
            if slab is None:
                slab = lookup_asset(cur, project_id, "%east-slab%")
            boq = lookup_entity(cur, project_id, "BOQItem", "BOQ-03.22")
            m22 = lookup_entity(cur, project_id, "Material", "M22-REBAR")
            rfi = lookup_entity(cur, project_id, "Issue", "RFI-091")
            evidence = lookup_entity(cur, project_id, "Evidence", "doc-1|3|2.1")

            missing = [name for name, ent in [
                ("Activity A-821", activity_a821), ("Asset East Slab", slab),
                ("BOQItem BOQ-03.22", boq), ("Material M22-REBAR", m22),
                ("Issue RFI-091", rfi), ("Evidence doc-1|3|2.1", evidence),
            ] if ent is None]
            if missing:
                print(f"FATAL: missing canonical entities in {args.project_key}: {missing}", file=sys.stderr)
                return 2

            # A-821 openproject work_package source identity
            a821_si = lookup_source_identity(cur, project_id, None, "work_package", "%821%")
            if not a821_si:
                a821_si = lookup_source_identity(cur, project_id, None, "work_package", "A-821")
            if not a821_si:
                print("FATAL: A-821 openproject source identity not found", file=sys.stderr)
                return 2

            # Evidence source identity (A4 left endpoint).
            # FIX: resolve the Evidence ENTITY's own source identity. The prior
            # lookup (record_type='issue', record_id LIKE '%91%') matched the
            # RFI-091 Issue's own SI (record_id 'RFI-091' contains '91') — a
            # numeric-coincidence bug (SPEC §14.3 forbids) that produced a
            # fabricated Issue->Issue self-loop. The frozen contract is
            # SUPPORTS: { from: Evidence, to: Issue }.
            ev_si = lookup_source_identity_by_entity(cur, project_id, evidence[0])
            if not ev_si:
                # Fall back: evidence anchor may be recorded under a document
                # source connection; match by the entity's active SI only.
                print("FATAL: Evidence source identity not found", file=sys.stderr)
                return 2

            # --- Build the four governed mappings ---
            provenance = {
                "governanceDecision": "Option P",
                "decisionUrl": "goal-drafting-2026-09-02",
                "governanceRecordedAt": "2026-09-02T00:00:00Z",
                "mechanism": "PROJECT_MAPPING",
                "operator": created_by,
            }
            mappings = [
                {
                    "project_id": project_id,
                    "from_source_entity_id": a821_si[0],
                    "from_source_connection_id": a821_si[1],
                    "to_canonical_entity_id": slab[0],
                    "relationship_type": "BUILDS",
                    "provenance": {**provenance, "target": "A1", "evidence": ["Week-1 23_SOURCE_AUTHORITY_BLOCKERS.md A1"]},
                    "created_by": created_by,
                },
                {
                    "project_id": project_id,
                    "from_source_entity_id": a821_si[0],
                    "from_source_connection_id": a821_si[1],
                    "to_canonical_entity_id": boq[0],
                    "relationship_type": "COSTED_BY",
                    "provenance": {**provenance, "target": "A2", "evidence": ["Week-1 23_SOURCE_AUTHORITY_BLOCKERS.md A2"]},
                    "created_by": created_by,
                },
                {
                    "project_id": project_id,
                    "from_source_entity_id": a821_si[0],
                    "from_source_connection_id": a821_si[1],
                    "to_canonical_entity_id": m22[0],
                    "relationship_type": "REQUIRES",
                    "provenance": {**provenance, "target": "A3", "evidence": ["Week-1 23_SOURCE_AUTHORITY_BLOCKERS.md A3"]},
                    "created_by": created_by,
                },
                {
                    "project_id": project_id,
                    "from_source_entity_id": ev_si[0],
                    "from_source_connection_id": ev_si[1],
                    "to_canonical_entity_id": rfi[0],
                    "relationship_type": "SUPPORTS",
                    "provenance": {**provenance, "target": "A4", "evidence": ["Week-1 23_SOURCE_AUTHORITY_BLOCKERS.md A4", "Week-1 28_SOURCE_AUTHORITY_RESOLUTION.md A4"]},
                    "created_by": created_by,
                },
            ]

            for m in mappings:
                upsert_mapping(cur, m)
                print(f"upserted {m['relationship_type']} -> {m['to_canonical_entity_id']}")
            conn.commit()
            print(f"OK: seeded A1-A4 Project Mappings for {args.project_key} ({project_id})")
            return 0
    except Exception as e:  # noqa: BLE001
        conn.rollback()
        print(f"FATAL: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())