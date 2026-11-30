-- =====================================================================
-- M1: Create canonical identity/tenancy schema for SPEC 2.6A
--
-- Purpose: Establish the authoritative PostgreSQL tables for multi-tenant
--          authorization. Keycloak owns credentials; these tables own
--          tenant/workspace membership and authorization.
--
-- Tables created:
--   project_twin.tenants              - Canonical tenant registry
--   project_twin.users                - Canonical user registry (Keycloak link)
--   project_twin.tenant_memberships   - User-to-tenant role assignments
--   project_twin.workspace_memberships - User-to-workspace access levels
--
-- Idempotent: All CREATE TABLE use IF NOT EXISTS
-- Authority: These tables are THE authorization source per SPEC 2.6A §1.3
-- =====================================================================

BEGIN;

-- Step 1: Ensure project_twin schema exists
CREATE SCHEMA IF NOT EXISTS project_twin;

-- Step 2: Tenants table
CREATE TABLE IF NOT EXISTS project_twin.tenants (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(100) NOT NULL UNIQUE,
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'SUSPENDED', 'ARCHIVED')),
    keycloak_org_id VARCHAR(255),
    settings JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_tenants_slug ON project_twin.tenants(slug);
CREATE INDEX IF NOT EXISTS idx_tenants_status ON project_twin.tenants(status);

-- Step 3: Users table (canonical identity registry linked to Keycloak)
CREATE TABLE IF NOT EXISTS project_twin.users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    external_subject VARCHAR(255) UNIQUE,
    legacy_user_id VARCHAR(128),
    email VARCHAR(255),
    email_normalized VARCHAR(255),
    display_name VARCHAR(255),
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'INVITED', 'SUSPENDED', 'DISABLED')),
    identity_provider VARCHAR(50) NOT NULL DEFAULT 'KEYCLOAK',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_external_subject ON project_twin.users(external_subject);
CREATE INDEX IF NOT EXISTS idx_users_email_normalized ON project_twin.users(email_normalized);
-- SPEC 2.6 v15 R15-103 / C-DATA-1501: UNIQUE constraint required for
-- M2's ON CONFLICT (legacy_user_id) DO NOTHING to be valid.
CREATE UNIQUE INDEX IF NOT EXISTS uq_users_legacy_user_id
    ON project_twin.users(legacy_user_id)
    WHERE legacy_user_id IS NOT NULL;
-- Non-unique index retained for non-conflict lookups
CREATE INDEX IF NOT EXISTS idx_users_legacy_user_id ON project_twin.users(legacy_user_id);

-- Step 4: Tenant memberships (user-to-tenant role assignments)
CREATE TABLE IF NOT EXISTS project_twin.tenant_memberships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES project_twin.users(id) ON DELETE CASCADE,
    tenant_id UUID NOT NULL REFERENCES project_twin.tenants(id) ON DELETE CASCADE,
    role VARCHAR(30) NOT NULL CHECK (role IN ('TENANT_ADMIN', 'MEMBER')),
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'SUSPENDED', 'REVOKED')),
    created_by UUID REFERENCES project_twin.users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, tenant_id)
);

CREATE INDEX IF NOT EXISTS idx_tenant_memberships_user ON project_twin.tenant_memberships(user_id);
CREATE INDEX IF NOT EXISTS idx_tenant_memberships_tenant ON project_twin.tenant_memberships(tenant_id);
CREATE INDEX IF NOT EXISTS idx_tenant_memberships_status ON project_twin.tenant_memberships(status);

-- Step 5: Workspace memberships (user-to-workspace access levels)
-- workspace_id references twin_projects.id (the AEC Workspace compatibility facade)
CREATE TABLE IF NOT EXISTS project_twin.workspace_memberships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES project_twin.users(id) ON DELETE CASCADE,
    workspace_id UUID NOT NULL REFERENCES project_twin.twin_projects(id) ON DELETE CASCADE,
    access_level VARCHAR(20) NOT NULL CHECK (access_level IN ('VIEW', 'EDIT', 'MANAGE')),
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'SUSPENDED', 'REVOKED')),
    created_by UUID REFERENCES project_twin.users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, workspace_id)
);

CREATE INDEX IF NOT EXISTS idx_workspace_memberships_user ON project_twin.workspace_memberships(user_id);
CREATE INDEX IF NOT EXISTS idx_workspace_memberships_workspace ON project_twin.workspace_memberships(workspace_id);
CREATE INDEX IF NOT EXISTS idx_workspace_memberships_status ON project_twin.workspace_memberships(status);

-- Step 6: Grant permissions to twin_app role (owner of existing project_twin tables)
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'twin_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON project_twin.tenants TO twin_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON project_twin.users TO twin_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON project_twin.tenant_memberships TO twin_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON project_twin.workspace_memberships TO twin_app;
        RAISE NOTICE 'Granted permissions to twin_app';
    ELSE
        RAISE NOTICE 'twin_app role not found; skipping grants (myuser owns tables)';
    END IF;
END $$;

-- Step 7: Log completion
DO $$
DECLARE
    _tenants_exists BOOLEAN;
    _users_exists BOOLEAN;
    _tm_exists BOOLEAN;
    _wm_exists BOOLEAN;
BEGIN
    SELECT EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema='project_twin' AND table_name='tenants') INTO _tenants_exists;
    SELECT EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema='project_twin' AND table_name='users') INTO _users_exists;
    SELECT EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema='project_twin' AND table_name='tenant_memberships') INTO _tm_exists;
    SELECT EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema='project_twin' AND table_name='workspace_memberships') INTO _wm_exists;
    RAISE NOTICE 'M1 Complete: tenants=%, users=%, tenant_memberships=%, workspace_memberships=%',
        _tenants_exists, _users_exists, _tm_exists, _wm_exists;
END $$;

COMMIT;