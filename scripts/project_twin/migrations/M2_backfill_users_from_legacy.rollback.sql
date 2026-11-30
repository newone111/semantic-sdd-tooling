-- =====================================================================
-- M2 Rollback: Remove users seeded from legacy twin_project_members
--
-- WARNING: Only removes users with legacy_user_id set (synthetic entries).
--          Does NOT remove users created via Keycloak or manual insertion.
-- =====================================================================

BEGIN;

-- Delete tenant_memberships referencing these users first (FK constraint)
DELETE FROM project_twin.tenant_memberships
WHERE user_id IN (
    SELECT id FROM project_twin.users WHERE legacy_user_id IS NOT NULL
);

-- Delete workspace_memberships referencing these users first (FK constraint)
DELETE FROM project_twin.workspace_memberships
WHERE user_id IN (
    SELECT id FROM project_twin.users WHERE legacy_user_id IS NOT NULL
);

-- Delete the seeded users
DELETE FROM project_twin.users
WHERE legacy_user_id IS NOT NULL;

DO $$
DECLARE
    _remaining INT;
BEGIN
    SELECT COUNT(*) INTO _remaining FROM project_twin.users WHERE legacy_user_id IS NOT NULL;
    RAISE NOTICE 'M2 Rollback Complete: % legacy users remain (should be 0)', _remaining;
END $$;

COMMIT;