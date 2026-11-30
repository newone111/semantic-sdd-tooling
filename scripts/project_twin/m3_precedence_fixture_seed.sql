-- M3 precedence fixture — SEED (idempotent, additive, scoped to one project id).
--
-- WHY: the two precedence cells that motivated the M3 fix — "GUID absent from the
-- requested revision while canonical rows exist" in an INACTIVE state — were proven
-- only by tests that drive the real route over real IFC bytes with a FAKE database.
-- SPEC §18 forbade fabricating rows to satisfy a gate, but adding fixture coverage as
-- a scoped deliverable is exactly what closes that evidence gap.
--
-- DESIGN CONSTRAINTS (deliberate):
--   * NO MinIO writes. The fixture revisions point at the EXISTING golden objects
--     (twin-ifc/demo-rev2.ifc contains GUID 6fD4rE90Xy12345678Zb, demo-rev3.ifc does
--     not), so only DB rows are created and only DB rows are removed.
--   * The demo project 224d21f4-27cb-45a2-b661-dfd97f925f8d is NEVER touched.
--   * One canonical Asset row, deliberately INACTIVE, under a fixture-only model_key.
--     (>1 ACTIVE rows for one canonical key is impossible by schema invariant:
--     unique index twin_entities_project_id_entity_type_canonical_key_key.)
--   * Re-runnable: every statement is idempotent.
--
-- Cleanup: m3_precedence_fixture_cleanup.sql (deletes exactly what this file creates).

\set ON_ERROR_STOP on

BEGIN;

-- 1. Isolated project
INSERT INTO project_twin.twin_projects (id, tenant_id, project_key, display_name, active)
VALUES (
  'f1c7a000-0000-4000-8000-0000000000f1',
  'm3-fixture',
  'm3-precedence-fixture',
  'M3 precedence fixture (temporary, scoped to this project id)',
  true
)
ON CONFLICT (id) DO NOTHING;

-- 2. Model (model_key drives the canonical key prefix {model_key}|{ifcGuid})
INSERT INTO project_twin.twin_models (id, project_id, model_key, display_name, active)
VALUES (
  'f1c7a001-0000-4000-8000-0000000000f1',
  'f1c7a000-0000-4000-8000-0000000000f1',
  'm3-precedence-fixture',
  'M3 precedence fixture model',
  true
)
ON CONFLICT (project_id, model_key) DO NOTHING;

-- 3. Two revisions over the existing golden bytes:
--    fixture-present -> demo-rev2.ifc  (CONTAINS 6fD4rE90Xy12345678Zb)
--    fixture-absent  -> demo-rev3.ifc  (does NOT contain it)
INSERT INTO project_twin.twin_model_revisions
  (id, project_id, model_id, revision_key, minio_bucket, minio_object_key, active)
VALUES
  ('f1c7a002-0000-4000-8000-0000000000f1', 'f1c7a000-0000-4000-8000-0000000000f1',
   'f1c7a001-0000-4000-8000-0000000000f1', 'fixture-present', 'twin-ifc', 'demo-rev2.ifc', true),
  ('f1c7a003-0000-4000-8000-0000000000f1', 'f1c7a000-0000-4000-8000-0000000000f1',
   'f1c7a001-0000-4000-8000-0000000000f1', 'fixture-absent', 'twin-ifc', 'demo-rev3.ifc', true)
ON CONFLICT (project_id, model_id, revision_key) DO NOTHING;

-- 4. ONE canonical Asset row for the fixture GUID, deliberately INACTIVE.
--    The upsert also ENFORCES the inactive state on re-run.
INSERT INTO project_twin.twin_entities
  (id, project_id, entity_type, canonical_key, display_name, attributes, active, version)
VALUES (
  'f1c7a004-0000-4000-8000-0000000000f1',
  'f1c7a000-0000-4000-8000-0000000000f1',
  'Asset',
  'm3-precedence-fixture|6fD4rE90Xy12345678Zb',
  'Retired fixture asset (inactive)',
  '{}'::jsonb,
  false,
  3
)
ON CONFLICT (project_id, entity_type, canonical_key)
DO UPDATE SET active = false, version = 3, display_name = EXCLUDED.display_name;

COMMIT;

-- Seed summary (printed for the evidence transcript)
SELECT 'project'  AS obj, count(*) AS n FROM project_twin.twin_projects       WHERE id = 'f1c7a000-0000-4000-8000-0000000000f1'
UNION ALL SELECT 'model',    count(*) FROM project_twin.twin_models          WHERE project_id = 'f1c7a000-0000-4000-8000-0000000000f1'
UNION ALL SELECT 'revision', count(*) FROM project_twin.twin_model_revisions WHERE project_id = 'f1c7a000-0000-4000-8000-0000000000f1'
UNION ALL SELECT 'entity',   count(*) FROM project_twin.twin_entities        WHERE project_id = 'f1c7a000-0000-4000-8000-0000000000f1';
