-- =====================================================================
-- M5: Backfill project_twin.workspace_memberships from twin_project_members
--
-- Purpose: Create workspace membership records linking canonical users to
-- their projects (workspaces) with access levels derived from legacy roles.
-- This is the direct migration of twin_project_members into the new
-- canonical authorization model.
--
-- Prerequisites:
-- - M2 completed: project_twin.users populated with legacy_user_id
-- - twin_project_members contains legacy project membership data
--
-- Access Level Mapping: ADMIN -> MANAGE, EDITOR -> EDIT, VIEWER -> VIEW
-- Idempotent: Safe to run multiple times (ON CONFLICT DO NOTHING)
-- =====================================================================

BEGIN;

-- Step 1: Insert workspace memberships from legacy project members
INSERT INTO project_twin.workspace_memberships (
    id,
    user_id,
    workspace_id,
    access_level,
    status,
    created_by,
    created_at,
    updated_at
)
SELECT
    gen_random_uuid(),
    u.id,
    m.project_id,
    CASE
        WHEN m.role = 'ADMIN' THEN 'MANAGE'
        WHEN m.role = 'EDITOR' THEN 'EDIT'
        ELSE 'VIEW'
    END,
    CASE WHEN m.active THEN 'ACTIVE' ELSE 'DISABLED' END,
    NULL, -- created_by unknown for legacy data
    m.created_at,
    NOW()
FROM project_twin.twin_project_members m
JOIN project_twin.users u ON m.user_id = u.legacy_user_id
WHERE u.id IS NOT NULL
ON CONFLICT (user_id, workspace_id) DO NOTHING;

-- Step 2: Log summary for verification
DO $$
DECLARE
    _membership_count INT;
    _active_count INT;
    _manage_count INT;
    _edit_count INT;
    _view_count INT;
BEGIN
    SELECT COUNT(*) INTO _membership_count FROM project_twin.workspace_memberships;
    SELECT COUNT(*) INTO _active_count FROM project_twin.workspace_memberships WHERE status = 'ACTIVE';
    SELECT COUNT(*) INTO _manage_count FROM project_twin.workspace_memberships WHERE access_level = 'MANAGE';
    SELECT COUNT(*) INTO _edit_count FROM project_twin.workspace_memberships WHERE access_level = 'EDIT';
    SELECT COUNT(*) INTO _view_count FROM project_twin.workspace_memberships WHERE access_level = 'VIEW';

    RAISE NOTICE 'M5 Complete: % workspace memberships (% active; MANAGE=%, EDIT=%, VIEW=%)',
        _membership_count, _active_count, _manage_count, _edit_count, _view_count;
END $$;

COMMIT;