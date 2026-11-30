-- =====================================================================
-- M6 Rollback: Revert Keycloak subject linkage back to synthetic legacy subjects
--
-- WARNING: Resets external_subject to 'legacy:<user_id>' for all users
-- that were linked by M6. Does NOT delete the keycloak_user_map staging table.
-- =====================================================================

BEGIN;

-- Step 1: Reset external_subject for users that had legacy_user_id set
UPDATE project_twin.users
SET
    external_subject = 'legacy:' || legacy_user_id,
    updated_at = NOW()
WHERE legacy_user_id IS NOT NULL
  AND external_subject NOT LIKE 'legacy:%';

-- Step 2: Log summary for verification
DO $$
DECLARE
    _reverted_count INT;
    _still_linked INT;
BEGIN
    SELECT COUNT(*) INTO _reverted_count FROM project_twin.users
    WHERE legacy_user_id IS NOT NULL AND external_subject LIKE 'legacy:%';
    
    SELECT COUNT(*) INTO _still_linked FROM project_twin.users
    WHERE legacy_user_id IS NOT NULL AND external_subject NOT LIKE 'legacy:%';
    
    RAISE NOTICE 'M6 Rollback Complete: % users reverted to legacy subjects, % still linked',
        _reverted_count, _still_linked;
END $$;

COMMIT;