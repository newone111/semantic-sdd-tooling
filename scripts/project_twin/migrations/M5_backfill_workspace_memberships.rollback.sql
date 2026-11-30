-- =====================================================================
-- M5 Rollback: Remove workspace memberships seeded from legacy data
--
-- WARNING: Removes ALL workspace_memberships created by M5. These are
-- identified by having no created_by (legacy seed marker).
-- =====================================================================

BEGIN;

DELETE FROM project_twin.workspace_memberships
WHERE created_by IS NULL;

DO $$
DECLARE
 _remaining INT;
BEGIN
 SELECT COUNT(*) INTO _remaining FROM project_twin.workspace_memberships WHERE created_by IS NULL;
 RAISE NOTICE 'M5 Rollback Complete: % legacy workspace memberships remain (should be 0)', _remaining;
END $$;

COMMIT;