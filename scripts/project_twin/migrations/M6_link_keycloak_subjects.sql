-- =====================================================================
-- M6: Link legacy users to Keycloak subjects
--
-- Purpose: Update project_twin.users records created by M2 with real
-- Keycloak subject identifiers. Matches on email when available,
-- or on legacy_user_id if a mapping table exists.
--
-- Prerequisites:
-- - M2 completed: project_twin.users populated with legacy_user_id
-- - Keycloak user export or mapping available via one of:
--   a) project_twin.keycloak_user_map staging table (preferred)
--   b) External CSV loaded into a temp table before running this script
--
-- This script handles BOTH matching strategies:
-- 1. Direct mapping via keycloak_user_map (legacy_user_id -> external_subject)
-- 2. Email-based matching via keycloak_user_map (email -> external_subject)
--
-- Idempotent: Safe to run multiple times; only updates rows where
-- external_subject still has the 'legacy:' prefix.
-- =====================================================================

BEGIN;

-- Step 0: Create staging table if it doesn't exist (for Keycloak import)
CREATE TABLE IF NOT EXISTS project_twin.keycloak_user_map (
    legacy_user_id VARCHAR(128),
    email VARCHAR(256),
    external_subject VARCHAR(256) NOT NULL,
    display_name VARCHAR(256),
    imported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Step 1: Update users matched by legacy_user_id
UPDATE project_twin.users u
SET
    external_subject = k.external_subject,
    display_name = COALESCE(k.display_name, u.display_name),
    updated_at = NOW()
FROM project_twin.keycloak_user_map k
WHERE u.legacy_user_id = k.legacy_user_id
  AND u.external_subject LIKE 'legacy:%'
  AND k.external_subject IS NOT NULL;

-- Step 2: Update users matched by email (for those not matched by legacy_user_id)
UPDATE project_twin.users u
SET
    external_subject = k.external_subject,
    display_name = COALESCE(k.display_name, u.display_name),
    updated_at = NOW()
FROM project_twin.keycloak_user_map k
WHERE u.email_normalized = LOWER(k.email)
  AND u.external_subject LIKE 'legacy:%'
  AND k.external_subject IS NOT NULL
  AND u.legacy_user_id IS DISTINCT FROM k.legacy_user_id;

-- Step 3: Log summary for verification
DO $$
DECLARE
    _total_users INT;
    _linked_count INT;
    _still_legacy INT;
BEGIN
    SELECT COUNT(*) INTO _total_users FROM project_twin.users;
    SELECT COUNT(*) INTO _linked_count FROM project_twin.users
        WHERE external_subject NOT LIKE 'legacy:%';
    SELECT COUNT(*) INTO _still_legacy FROM project_twin.users
        WHERE external_subject LIKE 'legacy:%';

    RAISE NOTICE 'M6 Complete: % total users, % linked to Keycloak, % still legacy',
        _total_users, _linked_count, _still_legacy;

    IF _still_legacy > 0 THEN
        RAISE WARNING 'M6: % users still have synthetic legacy: subjects — manual Keycloak mapping required', _still_legacy;
    END IF;
END $$;

COMMIT;