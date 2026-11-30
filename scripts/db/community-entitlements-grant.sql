-- SPEC 2.7-B — restore read/write access to the entitlement table.
--
-- Defect: project_twin.plan_entitlements was created by the DATABASE OWNER
-- (myuser) instead of the application role (twin_app) that the API connects as.
-- PostgreSQL's information_schema only lists objects the current role may
-- access, so entitlementPolicy.resolvePlanEntitlements() concluded the table did
-- not exist and every tenant-scoped user silently fell back to the reduced
-- baseline: no forum.write, no chat.*. That is what produced
-- "Chat Not Available" and the missing forum actions.
--
-- Run as a role with grant rights (the table owner or a superuser), e.g.:
--   docker exec -i vectordb psql -U myuser -d mydatabase \
--     < scripts/db/community-entitlements-grant.sql
--
-- Idempotent: safe to re-run.

\set ON_ERROR_STOP on

-- Preferred: hand ownership to the application role so future bootstraps and
-- migrations run as the correct owner and this drift cannot recur.
DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'project_twin'
      AND c.relname = 'plan_entitlements'
      AND pg_get_userbyid(c.relowner) <> 'twin_app'
  ) THEN
    ALTER TABLE project_twin.plan_entitlements OWNER TO twin_app;
    RAISE NOTICE 'ownership of project_twin.plan_entitlements moved to twin_app';
  ELSE
    RAISE NOTICE 'project_twin.plan_entitlements already owned by twin_app';
  END IF;
END
$$;

-- Belt and braces: explicit privileges for the application role.
GRANT SELECT, INSERT, UPDATE, DELETE
  ON project_twin.plan_entitlements TO twin_app;

-- Read-only consumers keep read access.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'twin_ro') THEN
    EXECUTE 'GRANT SELECT ON project_twin.plan_entitlements TO twin_ro';
  END IF;
END
$$;

-- Verification: must report can_select = t and rows visible as twin_app.
SELECT current_user AS granting_role,
       has_table_privilege('twin_app', 'project_twin.plan_entitlements', 'SELECT') AS twin_app_can_select,
       pg_get_userbyid(c.relowner) AS owner
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'project_twin' AND c.relname = 'plan_entitlements';

SET ROLE twin_app;
SELECT count(*) AS plan_entitlement_rows_visible_to_twin_app
FROM project_twin.plan_entitlements;
RESET ROLE;
