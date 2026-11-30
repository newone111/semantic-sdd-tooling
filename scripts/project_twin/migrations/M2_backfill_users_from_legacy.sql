-- =====================================================================
-- M2: Backfill project_twin.users from legacy twin_project_members
-- 
-- Purpose: Bridge legacy Mongo User IDs (VARCHAR(128)) to canonical UUIDs
--          with Keycloak subject linkage. Creates user records for each
--          unique user_id found in twin_project_members.
--
-- Prerequisites:
--   - M1 completed: project_twin.users table exists
--   - twin_project_members table populated with legacy data
--
-- Idempotent: Safe to run multiple times (ON CONFLICT DO NOTHING)
-- =====================================================================

BEGIN;

-- Step 1: Insert users from distinct user_id values in twin_project_members
-- Uses synthetic external_subject when no Keycloak mapping available yet
-- M6 will update these with real Keycloak subjects later
INSERT INTO project_twin.users (
    id,
    external_subject,
    legacy_user_id,
    email,
    email_normalized,
    display_name,
    status,
    identity_provider,
    created_at,
    updated_at
)
SELECT
    gen_random_uuid(),
    'legacy:' || m.user_id,  -- Synthetic subject; M6 replaces with real Keycloak sub
    m.user_id,
    NULL,  -- Email not available from twin_project_members alone
    NULL,
    'Legacy User ' || LEFT(m.user_id, 8),  -- Placeholder display name
    'ACTIVE',
    'KEYCLOAK',
    MIN(m.created_at),
    NOW()
FROM project_twin.twin_project_members m
WHERE m.user_id IS NOT NULL
GROUP BY m.user_id
ON CONFLICT (legacy_user_id) WHERE legacy_user_id IS NOT NULL DO NOTHING;

-- Step 2: Log summary for verification
DO $$
DECLARE
    _user_count INT;
    _member_count INT;
BEGIN
    SELECT COUNT(*) INTO _user_count FROM project_twin.users WHERE legacy_user_id IS NOT NULL;
    SELECT COUNT(DISTINCT user_id) INTO _member_count FROM project_twin.twin_project_members;
    
    RAISE NOTICE 'M2 Complete: % users created from % distinct legacy user_ids', 
                 _user_count, _member_count;
END $$;

COMMIT;