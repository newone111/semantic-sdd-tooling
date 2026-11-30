#!/usr/bin/env node
/**
 * SPEC 2.6A — Idempotent Identity & Tenancy Bootstrap
 *
 * Reconciles:
 *   - Keycloak realm: veqtoora
 *   - PostgreSQL tenants: Arish, test_org, test_org2
 *   - PostgreSQL workspace: test_org / Test Workspace
 *   - Keycloak identities: GLOBAL_ADMIN, TENANT_ADMIN, RW, RO
 *   - PostgreSQL memberships: tenant + workspace
 *
 * Authority split:
 *   Keycloak = credentials/identity only
 *   PostgreSQL project_twin = tenant/workspace authorization
 *
 * All passwords sourced from VEQTOORA_*_INITIAL_PASSWORD env vars.
 * No secrets written to logs or stdout.
 * Safe to rerun — all operations are idempotent.
 */

'use strict';

const path = require('path');

// Resolve api/services from repo root
const REPO_ROOT = path.resolve(__dirname, '..', '..');
const API_SERVICES = path.join(REPO_ROOT, 'api', 'services');

// Load keycloakAdminService (has ensureRealm, ensureIdentity)
const keycloakAdmin = require(path.join(API_SERVICES, 'keycloakAdminService'));

// ─── Config Validation ───────────────────────────────────────────────────────

const REQUIRED_ENV = [
  'KEYCLOAK_ADMIN_URL',
  'KEYCLOAK_REALM',
  'KEYCLOAK_ADMIN_CLIENT_ID',
  'KEYCLOAK_ADMIN_CLIENT_SECRET',
  'PG_HOST',
  'PG_PORT',
  'PG_DATABASE',
  'PG_USER',
  'PG_PASSWORD',
];

const SECRET_ENV = [
  'VEQTOORA_GLOBAL_ADMIN_INITIAL_PASSWORD',
  'VEQTOORA_TEST_TENANT_ADMIN_INITIAL_PASSWORD',
  'VEQTOORA_TEST_RW_INITIAL_PASSWORD',
  'VEQTOORA_TEST_RO_INITIAL_PASSWORD',
];

function validateEnv() {
  const missing = [];
  for (const key of [...REQUIRED_ENV, ...SECRET_ENV]) {
    if (!process.env[key]) missing.push(key);
  }
  if (missing.length > 0) {
    console.error(`[BOOTSTRAP] FATAL: Missing required env vars: ${missing.join(', ')}`);
    process.exit(1);
  }
}

// ─── PostgreSQL Helpers ──────────────────────────────────────────────────────

let pgPool;

async function initPg() {
  const { Pool } = require('pg');
  pgPool = new Pool({
    host: process.env.PG_HOST,
    port: parseInt(process.env.PG_PORT || '5432', 10),
    database: process.env.PG_DATABASE,
    user: process.env.PG_USER,
    password: process.env.PG_PASSWORD,
    max: 5,
    connectionTimeoutMillis: 10000,
  });
  // Verify connectivity
  const client = await pgPool.connect();
  await client.query('SELECT 1');
  client.release();
  console.log('[BOOTSTRAP] PostgreSQL connected');
}

async function pgQuery(text, params) {
  const res = await pgPool.query(text, params);
  return res.rows;
}

// ─── Tenant Reconciliation ───────────────────────────────────────────────────

async function ensureTenant(slug, displayName) {
  const rows = await pgQuery(
    `INSERT INTO project_twin.tenants (id, name, slug, status, settings, created_at, updated_at)
     VALUES (gen_random_uuid(), $1, $2, 'ACTIVE', '{}'::jsonb, NOW(), NOW())
     ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name, updated_at = NOW()
     RETURNING id, slug, (xmax = 0) AS inserted`,
    [displayName, slug],
  );
  const row = rows[0];
  const status = row.inserted ? 'CREATED' : 'ALREADY_PRESENT';
  console.log(`[BOOTSTRAP] Tenant ${slug}: ${status} (${row.id})`);
  return { id: row.id, slug: row.slug, status };
}

// ─── Workspace Reconciliation ────────────────────────────────────────────────

async function ensureWorkspace(tenantSlug, workspaceKey, displayName) {
  // twin_projects schema: id, tenant_id (varchar), project_key, display_name, active, created_at, updated_at
  // Unique constraint: (tenant_id, project_key)
  const rows = await pgQuery(
    `INSERT INTO project_twin.twin_projects (id, tenant_id, project_key, display_name, active, created_at, updated_at)
     VALUES (gen_random_uuid(), $1, $2, $3, true, NOW(), NOW())
     ON CONFLICT (tenant_id, project_key) DO UPDATE SET display_name = EXCLUDED.display_name, updated_at = NOW()
     RETURNING id, (xmax = 0) AS inserted`,
    [tenantSlug, workspaceKey, displayName],
  );
  const row = rows[0];
  const status = row.inserted ? 'CREATED' : 'ALREADY_PRESENT';
  console.log(`[BOOTSTRAP] Workspace ${workspaceKey}: ${status} (${row.id})`);
  return { id: row.id, status };
}

// ─── User Reconciliation (PostgreSQL side) ───────────────────────────────────

async function ensurePgUser(email, externalSubject, displayName) {
  const emailNormalized = email ? email.toLowerCase().trim() : null;
  const rows = await pgQuery(
    `INSERT INTO project_twin.users (id, email, email_normalized, display_name, external_subject, status, identity_provider, created_at, updated_at)
     VALUES (gen_random_uuid(), $1, $2, $3, $4, 'ACTIVE', 'KEYCLOAK', NOW(), NOW())
     ON CONFLICT (email_normalized) WHERE email_normalized IS NOT NULL
     DO UPDATE SET external_subject = COALESCE(EXCLUDED.external_subject, project_twin.users.external_subject),
                   display_name = COALESCE(EXCLUDED.display_name, project_twin.users.display_name),
                   updated_at = NOW()
     RETURNING id, (xmax = 0) AS inserted`,
    [email, emailNormalized, displayName, externalSubject],
  );
  const row = rows[0];
  const status = row.inserted ? 'CREATED' : 'ALREADY_PRESENT';
  return { id: row.id, status };
}

// ─── Membership Reconciliation ───────────────────────────────────────────────

async function ensureTenantMembership(userId, tenantId, role) {
  const rows = await pgQuery(
    `INSERT INTO project_twin.tenant_memberships (id, user_id, tenant_id, role, status, created_at, updated_at)
     VALUES (gen_random_uuid(), $1, $2, $3, 'ACTIVE', NOW(), NOW())
     ON CONFLICT (user_id, tenant_id) DO UPDATE SET role = EXCLUDED.role, updated_at = NOW()
     RETURNING id, (xmax = 0) AS inserted`,
    [userId, tenantId, role],
  );
  const row = rows[0];
  const status = row.inserted ? 'CREATED' : 'ALREADY_PRESENT';
  return { id: row.id, status };
}

async function ensureWorkspaceMembership(userId, workspaceId, accessLevel) {
  const rows = await pgQuery(
    `INSERT INTO project_twin.workspace_memberships (id, user_id, workspace_id, access_level, status, created_at, updated_at)
     VALUES (gen_random_uuid(), $1, $2, $3, 'ACTIVE', NOW(), NOW())
     ON CONFLICT (user_id, workspace_id) DO UPDATE SET access_level = EXCLUDED.access_level, updated_at = NOW()
     RETURNING id, (xmax = 0) AS inserted`,
    [userId, workspaceId, accessLevel],
  );
  const row = rows[0];
  const status = row.inserted ? 'CREATED' : 'ALREADY_PRESENT';
  return { id: row.id, status };
}

// ─── Main Bootstrap ──────────────────────────────────────────────────────────

async function main() {
  const dryRun = process.argv.includes('--dry-run');
  console.log(
    `[BOOTSTRAP] Starting SPEC 2.6A identity/tenancy bootstrap${dryRun ? ' (DRY RUN)' : ''}`,
  );
  console.log(`[BOOTSTRAP] Realm: ${process.env.KEYCLOAK_REALM}`);

  validateEnv();

  const report = {
    realm: null,
    tenants: {},
    workspace: null,
    identities: {},
    memberships: {},
    errors: [],
  };

  if (dryRun) {
    console.log('[BOOTSTRAP] DRY RUN — no changes will be made');
    console.log(
      '[BOOTSTRAP] Would reconcile: realm veqtoora, 3 tenants, 1 workspace, 4 identities, memberships',
    );
    process.exit(0);
  }

  // Step 1: Ensure Keycloak realm
  try {
    report.realm = await keycloakAdmin.ensureRealm(process.env.KEYCLOAK_REALM);
    console.log(`[BOOTSTRAP] Realm: ${report.realm.status}`);
  } catch (err) {
    report.errors.push(`Realm: ${err.message}`);
    console.error(`[BOOTSTRAP] Realm FAILED: ${err.message}`);
  }

  // Step 2: Connect to PostgreSQL
  try {
    await initPg();
  } catch (err) {
    report.errors.push(`PostgreSQL: ${err.message}`);
    console.error(`[BOOTSTRAP] PostgreSQL connection FAILED: ${err.message}`);
    printReport(report);
    process.exit(1);
  }

  // Step 3: Ensure tenants
  const tenantDefs = [
    { slug: 'arish', name: 'Arish' },
    { slug: 'test_org', name: 'test_org' },
    { slug: 'test_org2', name: 'test_org2' },
  ];
  const tenantIds = {};
  for (const t of tenantDefs) {
    try {
      const result = await ensureTenant(t.slug, t.name);
      report.tenants[t.slug] = result;
      tenantIds[t.slug] = result.id;
    } catch (err) {
      report.errors.push(`Tenant ${t.slug}: ${err.message}`);
      console.error(`[BOOTSTRAP] Tenant ${t.slug} FAILED: ${err.message}`);
    }
  }

  // Step 4: Ensure workspace under test_org (uses tenant slug, not UUID)
  if (tenantIds.test_org) {
    try {
      report.workspace = await ensureWorkspace('test_org', 'test_workspace', 'Test Workspace');
    } catch (err) {
      report.errors.push(`Workspace: ${err.message}`);
      console.error(`[BOOTSTRAP] Workspace FAILED: ${err.message}`);
    }
  }

  // Step 5: Ensure identities in Keycloak + PostgreSQL
  const identityDefs = [
    {
      key: 'GLOBAL_ADMIN',
      emailEnv: 'VEQTOORA_GLOBAL_ADMIN_EMAIL',
      passwordEnvKey: 'VEQTOORA_GLOBAL_ADMIN_INITIAL_PASSWORD',
      globalAdmin: true,
      displayName: 'Global Administrator',
    },
    {
      key: 'TEST_TENANT_ADMIN',
      emailEnv: 'VEQTOORA_TEST_TENANT_ADMIN_EMAIL',
      passwordEnvKey: 'VEQTOORA_TEST_TENANT_ADMIN_INITIAL_PASSWORD',
      globalAdmin: false,
      displayName: 'Test Tenant Admin',
    },
    {
      key: 'TEST_RW',
      emailEnv: 'VEQTOORA_TEST_RW_EMAIL',
      passwordEnvKey: 'VEQTOORA_TEST_RW_INITIAL_PASSWORD',
      globalAdmin: false,
      displayName: 'Test RW User',
    },
    {
      key: 'TEST_RO',
      emailEnv: 'VEQTOORA_TEST_RO_EMAIL',
      passwordEnvKey: 'VEQTOORA_TEST_RO_INITIAL_PASSWORD',
      globalAdmin: false,
      displayName: 'Test RO User',
    },
  ];

  const userIds = {};
  for (const ident of identityDefs) {
    const email = process.env[ident.emailEnv];
    if (!email) {
      report.errors.push(`Identity ${ident.key}: missing env ${ident.emailEnv}`);
      console.error(`[BOOTSTRAP] Identity ${ident.key}: missing ${ident.emailEnv}`);
      continue;
    }
    try {
      // Create/update in Keycloak
      const kcResult = await keycloakAdmin.ensureIdentity({
        email,
        passwordEnvKey: ident.passwordEnvKey,
        globalAdmin: ident.globalAdmin,
      });
      report.identities[ident.key] = { keycloak: kcResult };

      if (kcResult.status !== 'FAILED') {
        // Create/update in PostgreSQL
        const pgUser = await ensurePgUser(email, kcResult.userId, ident.displayName);
        report.identities[ident.key].postgres = pgUser;
        userIds[ident.key] = pgUser.id;
      }
    } catch (err) {
      report.errors.push(`Identity ${ident.key}: ${err.message}`);
      console.error(`[BOOTSTRAP] Identity ${ident.key} FAILED: ${err.message}`);
    }
  }

  // Step 6: Ensure memberships
  // GLOBAL_ADMIN → tenant membership in all tenants (as TENANT_ADMIN for platform authority)
  if (userIds.GLOBAL_ADMIN) {
    for (const [slug, tid] of Object.entries(tenantIds)) {
      try {
        const m = await ensureTenantMembership(userIds.GLOBAL_ADMIN, tid, 'TENANT_ADMIN');
        report.memberships[`GLOBAL_ADMIN:${slug}`] = { type: 'tenant', role: 'TENANT_ADMIN', ...m };
      } catch (err) {
        report.errors.push(`Membership GLOBAL_ADMIN:${slug}: ${err.message}`);
      }
    }
  }

  // TEST_TENANT_ADMIN → test_org as TENANT_ADMIN
  if (userIds.TEST_TENANT_ADMIN && tenantIds.test_org) {
    try {
      const m = await ensureTenantMembership(
        userIds.TEST_TENANT_ADMIN,
        tenantIds.test_org,
        'TENANT_ADMIN',
      );
      report.memberships['TEST_TENANT_ADMIN:test_org'] = {
        type: 'tenant',
        role: 'TENANT_ADMIN',
        ...m,
      };
    } catch (err) {
      report.errors.push(`Membership TEST_TENANT_ADMIN:test_org: ${err.message}`);
    }
  }

  // TEST_RW → test_org as MEMBER + workspace EDIT
  if (userIds.TEST_RW && tenantIds.test_org) {
    try {
      const tm = await ensureTenantMembership(userIds.TEST_RW, tenantIds.test_org, 'MEMBER');
      report.memberships['TEST_RW:test_org'] = { type: 'tenant', role: 'MEMBER', ...tm };
    } catch (err) {
      report.errors.push(`Membership TEST_RW:test_org: ${err.message}`);
    }
    if (report.workspace?.id) {
      try {
        const wm = await ensureWorkspaceMembership(userIds.TEST_RW, report.workspace.id, 'EDIT');
        report.memberships['TEST_RW:test_workspace'] = {
          type: 'workspace',
          accessLevel: 'EDIT',
          ...wm,
        };
      } catch (err) {
        report.errors.push(`Membership TEST_RW:test_workspace: ${err.message}`);
      }
    }
  }

  // TEST_RO → test_org as MEMBER + workspace VIEW
  if (userIds.TEST_RO && tenantIds.test_org) {
    try {
      const tm = await ensureTenantMembership(userIds.TEST_RO, tenantIds.test_org, 'MEMBER');
      report.memberships['TEST_RO:test_org'] = { type: 'tenant', role: 'MEMBER', ...tm };
    } catch (err) {
      report.errors.push(`Membership TEST_RO:test_org: ${err.message}`);
    }
    if (report.workspace?.id) {
      try {
        const wm = await ensureWorkspaceMembership(userIds.TEST_RO, report.workspace.id, 'VIEW');
        report.memberships['TEST_RO:test_workspace'] = {
          type: 'workspace',
          accessLevel: 'VIEW',
          ...wm,
        };
      } catch (err) {
        report.errors.push(`Membership TEST_RO:test_workspace: ${err.message}`);
      }
    }
  }

  // Cleanup
  if (pgPool) await pgPool.end();

  printReport(report);

  if (report.errors.length > 0) {
    console.error(`\n[BOOTSTRAP] COMPLETED WITH ${report.errors.length} ERROR(S)`);
    process.exit(1);
  } else {
    console.log('\n[BOOTSTRAP] ALL RECONCILIATIONS SUCCESSFUL');
    process.exit(0);
  }
}

function printReport(report) {
  console.log('\n═══════════════════════════════════════════');
  console.log('SPEC 2.6A BOOTSTRAP REPORT');
  console.log('═══════════════════════════════════════════');
  console.log(`REALM: ${report.realm?.status || 'NOT_RUN'}`);
  console.log('TENANTS:');
  for (const [slug, data] of Object.entries(report.tenants)) {
    console.log(`  ${slug}: ${data.status} (${data.id})`);
  }
  console.log(
    `WORKSPACE: ${report.workspace?.status || 'NOT_RUN'}${report.workspace?.id ? ` (${report.workspace.id})` : ''}`,
  );
  console.log('IDENTITIES:');
  for (const [key, data] of Object.entries(report.identities)) {
    const kcStatus = data.keycloak?.status || 'NOT_RUN';
    const pgStatus = data.postgres?.status || 'NOT_RUN';
    console.log(`  ${key}: KC=${kcStatus} PG=${pgStatus}`);
  }
  console.log('MEMBERSHIPS:');
  for (const [key, data] of Object.entries(report.memberships)) {
    console.log(`  ${key}: ${data.type} ${data.role || data.accessLevel} ${data.status}`);
  }
  if (report.errors.length > 0) {
    console.log('ERRORS:');
    for (const e of report.errors) console.log(`  ✗ ${e}`);
  }
  console.log('═══════════════════════════════════════════');
}

main().catch((err) => {
  console.error('[BOOTSTRAP] Unhandled error:', err.message);
  process.exit(1);
});
