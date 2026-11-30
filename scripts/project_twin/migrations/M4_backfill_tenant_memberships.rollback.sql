-- =====================================================================
-- M4 Rollback: Remove tenant memberships seeded from legacy data
--
-- WARNING: Removes ALL tenant_memberships created by M4. These are
-- identified by having no created_by (legacy seed marker).
-- =====================================================================

BEGIN;

DELETE FROM project_twin.tenant_memberships
WHERE created_by IS NULL;

DO $$
DECLARE
 _remaining INT;
BEGIN
 SELECT COUNT(*) INTO _remaining FROM project_twin.tenant_memberships WHERE created_by IS NULL;
 RAISE NOTICE 'M4 Rollback Complete: % legacy tenant memberships remain (should be 0)', _remaining;
END $$;

COMMIT;