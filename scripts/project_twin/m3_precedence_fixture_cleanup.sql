-- M3 precedence fixture — CLEANUP.
-- Deletes EXACTLY what m3_precedence_fixture_seed.sql created, scoped by the fixture
-- project id. The demo project 224d21f4-27cb-45a2-b661-dfd97f925f8d is never touched.
-- Child rows first (FK order), then the project.

\set ON_ERROR_STOP on

BEGIN;

DELETE FROM project_twin.twin_entities
 WHERE project_id = 'f1c7a000-0000-4000-8000-0000000000f1';

DELETE FROM project_twin.twin_model_artifacts
 WHERE model_revision_id IN (
   SELECT id FROM project_twin.twin_model_revisions
    WHERE project_id = 'f1c7a000-0000-4000-8000-0000000000f1');

DELETE FROM project_twin.twin_model_revisions
 WHERE project_id = 'f1c7a000-0000-4000-8000-0000000000f1';

DELETE FROM project_twin.twin_models
 WHERE project_id = 'f1c7a000-0000-4000-8000-0000000000f1';

DELETE FROM project_twin.twin_projects
 WHERE id = 'f1c7a000-0000-4000-8000-0000000000f1';

COMMIT;

SELECT 'project'  AS obj, count(*) AS remaining FROM project_twin.twin_projects       WHERE id = 'f1c7a000-0000-4000-8000-0000000000f1'
UNION ALL SELECT 'model',    count(*) FROM project_twin.twin_models          WHERE project_id = 'f1c7a000-0000-4000-8000-0000000000f1'
UNION ALL SELECT 'revision', count(*) FROM project_twin.twin_model_revisions WHERE project_id = 'f1c7a000-0000-4000-8000-0000000000f1'
UNION ALL SELECT 'entity',   count(*) FROM project_twin.twin_entities        WHERE project_id = 'f1c7a000-0000-4000-8000-0000000000f1';
