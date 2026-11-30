-- =====================================================================
-- M4: Backfill project_twin.tenant_memberships from twin_project_members
--
-- Purpose: Create tenant membership records linking canonical users to
-- canonical tenants based on legacy twin_project_members data.
-- Each unique (user, tenant) pair from project memberships becomes a
-- tenant membership with role mapped from legacy project roles.
--
-- Prerequisites:
-- - M2 completed: project_twin.users populated with legacy_user_id
-- - M3 completed: project_twin.tenants populated, twin_projects has tenant_uuid
-- - twin_project_members contains legacy project membership data
--
-- Role Mapping: ADMIN -> TENANT_ADMIN, EDITOR/VIEWER -> MEMBER
-- Idempotent: Safe to run multiple times (ON CONFLICT DO NOTHING)
-- =====================================================================

BEGIN;

-- Step 1: Insert tenant memberships derived from project memberships
-- Joins twin_project_members -> twin_projects (for tenant_uuid) -> users (for user UUID)
INSERT INTO project_twin.tenant_memberships (
    id,
    user_id,
    tenant_id,
    role,
    status,
    created_by,
    created_at,
    updated_at
)
SELECT DISTINCT
    gen_random_uuid(),
    u.id,
    p.tenant_uuid,
    CASE
        WHEN m.role = 'ADMIN' THEN 'TENANT_ADMIN'
        ELSE 'MEMBER'
    END,
    'ACTIVE',
    NULL::uuid, -- created_by unknown for legacy data
    MIN(m.created_at),
    NOW()
FROM project_twin.twin_project_members m
JOIN project_twin.twin_projects p ON m.project_id = p.id
JOIN project_twin.users u ON m.user_id = u.legacy_user_id
WHERE p.tenant_uuid IS NOT NULL
  AND u.id IS NOT NULL
GROUP BY u.id, p.tenant_uuid,
    CASE WHEN m.role = 'ADMIN' THEN 'TENANT_ADMIN' ELSE 'MEMBER' END
ON CONFLICT (user_id, tenant_id) DO NOTHING;

-- Step 2: Log summary for verification
DO $$
DECLARE
    _membership_count INT;
    _distinct_users INT;
    _distinct_tenants INT;
BEGIN
    SELECT COUNT(*) INTO _membership_count FROM project_twin.tenant_memberships;
    SELECT COUNT(DISTINCT user_id) INTO _distinct_users FROM project_twin.tenant_memberships;
    SELECT COUNT(DISTINCT tenant_id) INTO _distinct_tenants FROM project_twin.tenant_memberships;

    RAISE NOTICE 'M4 Complete: % tenant memberships (% users across % tenants)',
        _membership_count, _distinct_users, _distinct_tenants;
END $$;

COMMIT;