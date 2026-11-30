-- =====================================================================
-- M3 Rollback: Remove seeded tenants and revert tenant_uuid column
--
-- WARNING: This removes ALL tenants created by M3. Ensure no other
--          data depends on these tenants before running.
-- =====================================================================

BEGIN;

-- Step 1: Clear tenant_uuid references in twin_projects
UPDATE project_twin.twin_projects
SET tenant_uuid = NULL
WHERE tenant_uuid IS NOT NULL;

-- Step 2: Delete tenant_memberships referencing these tenants (FK constraint)
DELETE FROM project_twin.tenant_memberships
WHERE tenant_id IN (
    SELECT id FROM project_twin.tenants
    WHERE slug IN (SELECT DISTINCT LOWER(REGEXP_REPLACE(tenant_id, '[^a-zA-Z0-9]+', '-', 'g'))
                   FROM project_twin.twin_projects)
);

-- Step 3: Delete the seeded tenants
DELETE FROM project_twin.tenants
WHERE slug IN (
    SELECT DISTINCT LOWER(REGEXP_REPLACE(tenant_id, '[^a-zA-Z0-9]+', '-', 'g'))
    FROM project_twin.twin_projects
);

-- Step 4: Optionally drop tenant_uuid column (commented out for safety)
-- Uncomment after verifying no other code depends on this column
-- ALTER TABLE project_twin.twin_projects DROP COLUMN IF EXISTS tenant_uuid;

DO $$
DECLARE
    _remaining_tenants INT;
    _unlinked_projects INT;
BEGIN
    SELECT COUNT(*) INTO _remaining_tenants FROM project_twin.tenants;
    SELECT COUNT(*) INTO _unlinked_projects FROM project_twin.twin_projects WHERE tenant_uuid IS NOT NULL;
    
    RAISE NOTICE 'M3 Rollback Complete: % tenants remain, % projects still linked',
                 _remaining_tenants, _unlinked_projects;
END $$;

COMMIT;