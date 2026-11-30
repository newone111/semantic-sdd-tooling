-- =====================================================================
-- M1b: Add platform_role column to project_twin.users
--
-- Purpose: Provide a canonical PG column for GLOBAL_ADMIN authority.
--          SPEC 2.6 v15 R15-102 / C-AUTH-1505 requires GLOBAL_ADMIN
--          to resolve from one real canonical source. The previous
--          code queried a nonexistent `role` column.
--
-- Idempotent: Uses DO block with column existence check.
-- Authority: This column is THE global admin authority per C-AUTH-1505.
-- =====================================================================

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'project_twin'
          AND table_name = 'users'
          AND column_name = 'platform_role'
    ) THEN
        ALTER TABLE project_twin.users
            ADD COLUMN platform_role VARCHAR(50) DEFAULT NULL;
        RAISE NOTICE 'Added platform_role column to project_twin.users';
    ELSE
        RAISE NOTICE 'platform_role column already exists on project_twin.users';
    END IF;
END $$;

-- Index for fast GLOBAL_ADMIN lookups
CREATE INDEX IF NOT EXISTS idx_users_platform_role
    ON project_twin.users(platform_role)
    WHERE platform_role IS NOT NULL;

-- Grant to twin_app if role exists
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'twin_app') THEN
        GRANT SELECT, UPDATE ON project_twin.users TO twin_app;
        RAISE NOTICE 'Granted permissions on project_twin.users to twin_app';
    END IF;
END $$;