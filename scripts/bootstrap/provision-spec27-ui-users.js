#!/usr/bin/env node
/**
 * SPEC 2.7-UI CUI-210 — Synthetic DEV User Provisioning
 *
 * Creates/reconciles exactly two identities for Community UI verification:
 *   1. test_user@vectura-ai.com      — regular member, default tenant
 *   2. ga_test_user@vectura-ai.com   — GLOBAL_ADMIN, all tenants
 *
 * Uses the existing keycloakAdminService.ensureIdentity() and PG helpers
 * from identity-tenancy-bootstrap.js. Idempotent and safe to rerun.
 *
 * Passwords are read from env vars (never logged). Generated securely if absent.
 */
'use strict';

const path = require('path');
const crypto = require('crypto');

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const API_SERVICES = path.join(REPO_ROOT, 'api', 'services');

// Load dotenv from .env at repo root
require('dotenv').config({ path: path.join(REPO_ROOT, '.env') });

const keycloakAdmin = require(path.join(API_SERVICES, 'keycloakAdminService'));

// ─── Config ──────────────────────────────────────────────────────────────────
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

function validateEnv() {
  const missing = REQUIRED_ENV.filter((k) => !process.env[k]);
  if (missing.length > 0) {
    console.error(`[PROVISION] FATAL: Missing env vars: ${missing.join(', ')}`);
    process.exit(1);
  }
}

// Generate secure passwords if not already set
function ensurePassword(envKey) {
  if (!process.env[envKey]) {
    const pw = crypto.randomBytes(16).toString('base64url') + '!A1';
    process.env[envKey] = pw;
    console.log(`[PROVISION] Generated password for ${envKey} (length=${pw.length})`);
  }
}

// ─── PostgreSQL Helpers (mirrored from identity-tenancy-bootstrap.js) ────────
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
  const client = await pgPool.connect();
  await client.query('SELECT 1');
  client.release();
  console.log('[PROVISION] PostgreSQL connected');
}

async function pgQuery(text, params) {
  const res = await pgPool.query(text, params);
  return res.rows;
}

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
  return { id: row.id, status: row.inserted ? 'CREATED' : 'ALREADY_PRESENT' };
}

async function ensureTenantMembership(userId, tenantId, role) {
  const rows = await pgQuery(
    `INSERT INTO project_twin.tenant_memberships (id, user_id, tenant_id, role, status, created_at, updated_at)
     VALUES (gen_random_uuid(), $1, $2, $3, 'ACTIVE', NOW(), NOW())
     ON CONFLICT (user_id, tenant_id) DO UPDATE SET role = EXCLUDED.role, updated_at = NOW()
     RETURNING id, (xmax = 0) AS inserted`,
    [userId, tenantId, role],
  );
  return { id: rows[0].id, status: rows[0].inserted ? 'CREATED' : 'ALREADY_PRESENT' };
}

async function getDefaultTenantId() {
  // Try 'arish' first, then fall back to first active tenant
  let rows = await pgQuery(
    `SELECT id FROM project_twin.tenants WHERE slug = 'arish' AND status = 'ACTIVE' LIMIT 1`,
  );
  if (rows.length === 0) {
    rows = await pgQuery(
      `SELECT id FROM project_twin.tenants WHERE status = 'ACTIVE' ORDER BY created_at ASC LIMIT 1`,
    );
  }
  if (rows.length === 0) {
    throw new Error('No active tenant found in project_twin.tenants');
  }
  return rows[0].id;
}

async function getAllActiveTenantIds() {
  const rows = await pgQuery(
    `SELECT id FROM project_twin.tenants WHERE status = 'ACTIVE' ORDER BY created_at ASC`,
  );
  return rows.map((r) => r.id);
}

// ─── Main ────────────────────────────────────────────────────────────────────
async function main() {
  console.log('[PROVISION] SPEC 2.7-UI CUI-210 — Synthetic DEV User Provisioning');
  validateEnv();

  // Ensure passwords exist for our two test users
  ensurePassword('SPEC27_TEST_USER_PASSWORD');
  ensurePassword('SPEC27_GA_TEST_USER_PASSWORD');

  const report = { identities: {}, memberships: {}, errors: [] };

  // Step 1: Connect to PostgreSQL
  try {
    await initPg();
  } catch (err) {
    console.error(`[PROVISION] PostgreSQL FAILED: ${err.message}`);
    process.exit(1);
  }

  // Step 2: Discover default tenant
  let defaultTenantId;
  try {
    defaultTenantId = await getDefaultTenantId();
    console.log(`[PROVISION] Default tenant: ${defaultTenantId}`);
  } catch (err) {
    console.error(`[PROVISION] Tenant discovery FAILED: ${err.message}`);
    process.exit(1);
  }

  // Step 3: Provision regular user
  const REGULAR_EMAIL = 'test_user@vectura-ai.com';
  console.log(`\n[PROVISION] Provisioning regular user: ${REGULAR_EMAIL}`);
  try {
    const kcResult = await keycloakAdmin.ensureIdentity({
      email: REGULAR_EMAIL,
      passwordEnvKey: 'SPEC27_TEST_USER_PASSWORD',
      globalAdmin: false,
      attributes: { syntheticDev: ['true'], specVersion: ['2.7-UI'] },
    });
    report.identities.regular = kcResult;
    console.log(`[PROVISION] Regular KC: ${kcResult.status} (${kcResult.userId || 'N/A'})`);

    if (kcResult.status !== 'FAILED' && kcResult.userId) {
      const pgUser = await ensurePgUser(REGULAR_EMAIL, kcResult.userId, 'SPEC 2.7 Test User');
      report.identities.regular.pg = pgUser;
      console.log(`[PROVISION] Regular PG: ${pgUser.status} (${pgUser.id})`);

      // Add to default tenant as MEMBER
      const membership = await ensureTenantMembership(pgUser.id, defaultTenantId, 'MEMBER');
      report.memberships['regular:default'] = membership;
      console.log(`[PROVISION] Regular membership: ${membership.status}`);
    }
  } catch (err) {
    report.errors.push(`Regular user: ${err.message}`);
    console.error(`[PROVISION] Regular user FAILED: ${err.message}`);
  }

  // Step 4: Provision Global Admin user
  const GA_EMAIL = 'ga_test_user@vectura-ai.com';
  console.log(`\n[PROVISION] Provisioning GA user: ${GA_EMAIL}`);
  try {
    const kcResult = await keycloakAdmin.ensureIdentity({
      email: GA_EMAIL,
      passwordEnvKey: 'SPEC27_GA_TEST_USER_PASSWORD',
      globalAdmin: true,
      attributes: { syntheticDev: ['true'], specVersion: ['2.7-UI'] },
    });
    report.identities.ga = kcResult;
    console.log(`[PROVISION] GA KC: ${kcResult.status} (${kcResult.userId || 'N/A'})`);

    if (kcResult.status !== 'FAILED' && kcResult.userId) {
      const pgUser = await ensurePgUser(GA_EMAIL, kcResult.userId, 'SPEC 2.7 GA Test User');
      report.identities.ga.pg = pgUser;
      console.log(`[PROVISION] GA PG: ${pgUser.status} (${pgUser.id})`);

      // Add to ALL active tenants as TENANT_ADMIN (global admin authority)
      const allTenants = await getAllActiveTenantIds();
      for (const tid of allTenants) {
        const m = await ensureTenantMembership(pgUser.id, tid, 'TENANT_ADMIN');
        report.memberships[`ga:${tid.slice(0, 8)}`] = m;
      }
      console.log(`[PROVISION] GA memberships: ${allTenants.length} tenants`);
    }
  } catch (err) {
    report.errors.push(`GA user: ${err.message}`);
    console.error(`[PROVISION] GA user FAILED: ${err.message}`);
  }

  // Cleanup
  if (pgPool) await pgPool.end();

  // Summary
  console.log('\n═══════════════════════════════════════════');
  console.log('SPEC 2.7-UI PROVISION REPORT');
  console.log('═══════════════════════════════════════════');
  for (const [key, data] of Object.entries(report.identities)) {
    const kcStatus = data.status || 'NOT_RUN';
    const pgStatus = data.pg?.status || 'NOT_RUN';
    console.log(`  ${key}: KC=${kcStatus} PG=${pgStatus}`);
  }
  if (report.errors.length > 0) {
    console.log('ERRORS:');
    for (const e of report.errors) console.log(`  ✗ ${e}`);
  }
  console.log('═══════════════════════════════════════════');

  if (report.errors.length > 0) {
    process.exit(1);
  } else {
    console.log('[PROVISION] ALL RECONCILIATIONS SUCCESSFUL');
    process.exit(0);
  }
}

main().catch((err) => {
  console.error('[PROVISION] Unhandled error:', err.message);
  process.exit(1);
});
