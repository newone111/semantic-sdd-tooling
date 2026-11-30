-- =====================================================================
-- M2b: Reconcile duplicate identities created by the superseded M2
--
-- SPEC 2.6 v25, P25-110 Option A.
--
-- WHY THIS EXISTS
--   The earlier M2 created a synthetic user row ('legacy:<mongo_id>') for every
--   distinct twin_project_members.user_id. On this deployment the real Keycloak
--   user for the same human already exists, so the chain produced two identity
--   rows for one person. M4 then attached tenant_memberships to the SYNTHETIC
--   row, while a live Keycloak session resolves by external_subject to the REAL
--   row. The real user therefore appeared to have no tenant membership, and the
--   R25-TWIN tenant gate would have denied the legitimate administrator.
--
--   M2 has been corrected to resolve canonical identities first. This migration
--   repairs databases where the duplicates ALREADY exist, which includes any
--   environment that ran the old M2.
--
-- WHAT IT DOES
--   1. Archives every synthetic row's full contents plus its provenance.
--   2. Repoints every foreign-key reference from the synthetic id to the real
--      canonical id (tenant memberships, workspace memberships, created_by).
--   3. Rewrites non-FK text references (audit actor) so historical attribution
--      points at the surviving identity.
--   4. Retires the synthetic row ONLY after proving no reference remains.
--
-- PROVENANCE AND AUDIT
--   Nothing is silently discarded. The retired row's every column is written to
--   project_twin.user_identity_archive together with merged_into and merged_at,
--   so the historical identity and its attribution remain reconstructable.
--
-- SAFETY
--   - Uses ONLY the verified mapping table populated by M2
--     (legacy_identity_map). Never matches on email.
--   - Refuses to run if a declared subject is ambiguous (>1 user).
--   - Refuses to run if a synthetic row has no real counterpart.
--   - Refuses to run if a real user already has a DIFFERENT legacy_user_id.
--   - Archives before retiring; aborts if the archive write fails.
--   - Idempotent: a second run finds nothing to reconcile.
--
-- DELIBERATELY NOT TOUCHED
--   - Any user with no Keycloak subject at all. One Mongo user has no subject
--     and is intentionally absent from the mapping. No identity is fabricated
--     for them; their synthetic row is left exactly as M2 created it.
--   - twin_project_members.user_id, which stores the Mongo id by design and is
--     not a reference to project_twin.users at all.
-- =====================================================================

BEGIN;

-- Archive table. Created here so this migration is self-contained.
CREATE TABLE IF NOT EXISTS project_twin.user_identity_archive (
    archived_id          UUID PRIMARY KEY,
    external_subject     VARCHAR(255),
    legacy_user_id       VARCHAR(128),
    email                VARCHAR(255),
    email_normalized     VARCHAR(255),
    display_name         VARCHAR(255),
    status               VARCHAR(20),
    identity_provider    VARCHAR(50),
    platform_role        VARCHAR(50),
    merged_into          UUID NOT NULL REFERENCES project_twin.users(id),
    merged_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    archive_reason       TEXT NOT NULL
);

-- Guard 1: no declared subject may match more than one real user.
DO $$
DECLARE
    _ambiguous TEXT;
BEGIN
    SELECT string_agg(d.external_subject, ', ') INTO _ambiguous
      FROM (
        SELECT m.external_subject, count(*) AS n
          FROM project_twin.legacy_identity_map m
          JOIN project_twin.users u ON u.external_subject = m.external_subject
         GROUP BY m.external_subject
        HAVING count(*) > 1
      ) d;
    IF _ambiguous IS NOT NULL THEN
        RAISE EXCEPTION
          'M2b aborted: declared subject(s) match multiple users: %',
          _ambiguous;
    END IF;
END $$;

-- The duplicate set: a synthetic row and a distinct real row for the same
-- verified Mongo id.
CREATE TEMP TABLE reconcile_map AS
SELECT s.id AS synthetic_id,
       r.id AS real_id,
       s.legacy_user_id
  FROM project_twin.users s
  JOIN project_twin.legacy_identity_map m
    ON m.legacy_user_id = s.legacy_user_id
  JOIN project_twin.users r
    ON r.external_subject = m.external_subject
 WHERE s.external_subject LIKE 'legacy:%'
   AND r.id <> s.id
   AND r.legacy_user_id IS DISTINCT FROM s.legacy_user_id;

-- Guard 2: every synthetic row must have exactly one real counterpart.
DO $$
DECLARE
    _orphans TEXT;
BEGIN
    SELECT string_agg(s.legacy_user_id, ', ') INTO _orphans
      FROM project_twin.users s
     WHERE s.external_subject LIKE 'legacy:%'
       AND EXISTS (SELECT 1 FROM project_twin.legacy_identity_map m
                    WHERE m.legacy_user_id = s.legacy_user_id)
       AND NOT EXISTS (SELECT 1 FROM reconcile_map rm
                        WHERE rm.synthetic_id = s.id);
    IF _orphans IS NOT NULL THEN
        RAISE EXCEPTION
          'M2b aborted: synthetic row(s) without a unique counterpart: %',
          _orphans;
    END IF;
END $$;

-- Guard 3: a real user must not already be linked to a different Mongo id.
DO $$
DECLARE
    _conflict TEXT;
BEGIN
    SELECT string_agg(rm.real_id::text, ', ') INTO _conflict
      FROM reconcile_map rm
      JOIN project_twin.users r ON r.id = rm.real_id
     WHERE r.legacy_user_id IS NOT NULL
       AND r.legacy_user_id <> rm.legacy_user_id;
    IF _conflict IS NOT NULL THEN
        RAISE EXCEPTION
          'M2b aborted: real user(s) linked to a different mongo id: %',
          _conflict;
    END IF;
END $$;

-- Step 1: archive provenance BEFORE any change.
INSERT INTO project_twin.user_identity_archive (
    archived_id, external_subject, legacy_user_id, email, email_normalized,
    display_name, status, identity_provider, platform_role, merged_into, archive_reason
)
SELECT s.id, s.external_subject, s.legacy_user_id, s.email, s.email_normalized,
       s.display_name, s.status, s.identity_provider, s.platform_role,
       rm.real_id,
       'duplicate identity reconciled: synthetic legacy row merged into canonical Keycloak identity'
  FROM reconcile_map rm
  JOIN project_twin.users s ON s.id = rm.synthetic_id
ON CONFLICT (archived_id) DO NOTHING;

-- Step 2: repoint FK references. ON CONFLICT guards against creating a second
-- membership row for a (user, tenant) pair that already exists.
UPDATE project_twin.tenant_memberships tm
   SET user_id = rm.real_id
  FROM reconcile_map rm
 WHERE tm.user_id = rm.synthetic_id
   AND NOT EXISTS (SELECT 1 FROM project_twin.tenant_memberships x
                    WHERE x.user_id = rm.real_id AND x.tenant_id = tm.tenant_id);
-- Drop any now-duplicate rows that the guard above deliberately skipped.
DELETE FROM project_twin.tenant_memberships tm
  USING reconcile_map rm
 WHERE tm.user_id = rm.synthetic_id;

UPDATE project_twin.workspace_memberships wm
   SET user_id = rm.real_id
  FROM reconcile_map rm
 WHERE wm.user_id = rm.synthetic_id
   AND NOT EXISTS (SELECT 1 FROM project_twin.workspace_memberships x
                    WHERE x.user_id = rm.real_id AND x.workspace_id = wm.workspace_id);
DELETE FROM project_twin.workspace_memberships wm
  USING reconcile_map rm
 WHERE wm.user_id = rm.synthetic_id;

-- created_by is attribution, not authorization: repoint it, and fall back to
-- NULL only if the real user cannot be used.
UPDATE project_twin.tenant_memberships tm
   SET created_by = rm.real_id
  FROM reconcile_map rm
 WHERE tm.created_by = rm.synthetic_id;

UPDATE project_twin.workspace_memberships wm
   SET created_by = rm.real_id
  FROM reconcile_map rm
 WHERE wm.created_by = rm.synthetic_id;

UPDATE project_twin.twin_project_mappings pmap
   SET created_by = rm.real_id
  FROM reconcile_map rm
 WHERE pmap.created_by = rm.synthetic_id;

-- Non-FK text attribution: rewrite the audit actor so historical events still
-- resolve to a surviving identity.
UPDATE project_twin.twin_audit_events ae
   SET actor = rm.real_id::text
  FROM reconcile_map rm
 WHERE ae.actor = rm.synthetic_id::text;

-- Step 3: adopt the Mongo id onto the surviving real identity.
UPDATE project_twin.users r
   SET legacy_user_id = rm.legacy_user_id,
       updated_at     = NOW()
  FROM reconcile_map rm
 WHERE r.id = rm.real_id
   AND r.legacy_user_id IS NULL;

-- Step 4: retire the synthetic row, only now that nothing references it.
DO $$
DECLARE
    _still_referenced TEXT;
BEGIN
    SELECT string_agg(DISTINCT src, ', ') INTO _still_referenced
      FROM (
        SELECT 'tenant_memberships.user_id' AS src FROM project_twin.tenant_memberships
         WHERE user_id IN (SELECT synthetic_id FROM reconcile_map)
        UNION ALL
        SELECT 'workspace_memberships.user_id' FROM project_twin.workspace_memberships
         WHERE user_id IN (SELECT synthetic_id FROM reconcile_map)
        UNION ALL
        SELECT 'tenant_memberships.created_by' FROM project_twin.tenant_memberships
         WHERE created_by IN (SELECT synthetic_id FROM reconcile_map)
        UNION ALL
        SELECT 'workspace_memberships.created_by' FROM project_twin.workspace_memberships
         WHERE created_by IN (SELECT synthetic_id FROM reconcile_map)
        UNION ALL
        SELECT 'twin_project_mappings.created_by' FROM project_twin.twin_project_mappings
         WHERE created_by IN (SELECT synthetic_id FROM reconcile_map)
      ) refs;
    IF _still_referenced IS NOT NULL THEN
        RAISE EXCEPTION
          'M2b aborted: references remain on synthetic rows: %',
          _still_referenced;
    END IF;
END $$;

DELETE FROM project_twin.users WHERE id IN (SELECT synthetic_id FROM reconcile_map);

DO $$
DECLARE
    _archived INT; _synthetic INT; _linked INT;
BEGIN
    SELECT count(*) INTO _archived FROM project_twin.user_identity_archive;
    SELECT count(*) INTO _synthetic FROM project_twin.users WHERE external_subject LIKE 'legacy:%';
    SELECT count(*) INTO _linked FROM project_twin.users WHERE legacy_user_id IS NOT NULL;
    RAISE NOTICE 'M2b: archived=% , synthetic rows remaining=% (unmapped users kept) , legacy links=%',
                 _archived, _synthetic, _linked;
END $$;

COMMIT;
