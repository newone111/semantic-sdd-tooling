-- =====================================================================
-- M3: Backfill project_twin.tenants from existing twin_projects
--
-- Purpose: Create canonical tenant records from distinct tenant_id values
--          in twin_projects, and add tenant_uuid column to twin_projects
--          for UUID-based references.
--
-- Prerequisites:
--   - M1 completed: project_twin.tenants table exists
--   - twin_projects table populated with legacy data
--
-- Schema Change: Adds nullable tenant_uuid column to twin_projects
-- Idempotent: Safe to run multiple times
-- =====================================================================

BEGIN;

-- Step 1: Add tenant_uuid column to twin_projects (idempotent)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'project_twin'
          AND table_name = 'twin_projects'
          AND column_name = 'tenant_uuid'
    ) THEN
        ALTER TABLE project_twin.twin_projects
            ADD COLUMN tenant_uuid UUID REFERENCES project_twin.tenants(id);
        RAISE NOTICE 'Added tenant_uuid column to twin_projects';
    ELSE
        RAISE NOTICE 'tenant_uuid column already exists on twin_projects';
    END IF;
END $$;

-- Step 2: Create tenants from distinct tenant_id values
INSERT INTO project_twin.tenants (
    id,
    name,
    slug,
    status,
    keycloak_org_id,
    settings,
    created_at,
    updated_at
)
SELECT
    gen_random_uuid(),
    p.tenant_id,  -- Use tenant_id as name
    LOWER(REGEXP_REPLACE(p.tenant_id, '[^a-zA-Z0-9]+', '-', 'g')),  -- Sanitize for slug
    'ACTIVE',
    NULL,  -- keycloak_org_id populated later when Keycloak orgs are created
    '{}'::jsonb,
    MIN(p.created_at),
    NOW()
FROM project_twin.twin_projects p
WHERE p.tenant_id IS NOT NULL
GROUP BY p.tenant_id
ON CONFLICT (slug) DO NOTHING;

-- Step 3: Populate tenant_uuid in twin_projects by matching tenant_id → slug
UPDATE project_twin.twin_projects p
SET tenant_uuid = t.id
FROM project_twin.tenants t
WHERE p.tenant_id = t.name
  AND p.tenant_uuid IS NULL;

-- Step 4: Log summary for verification
DO $$
DECLARE
    _tenant_count INT;
    _project_count INT;
    _linked_count INT;
BEGIN
    SELECT COUNT(*) INTO _tenant_count FROM project_twin.tenants;
    SELECT COUNT(DISTINCT tenant_id) INTO _project_count FROM project_twin.twin_projects;
    SELECT COUNT(*) INTO _linked_count FROM project_twin.twin_projects WHERE tenant_uuid IS NOT NULL;
    
    RAISE NOTICE 'M3 Complete: % tenants created from % distinct tenant_ids, % projects linked',
                 _tenant_count, _project_count, _linked_count;
END $$;

COMMIT;