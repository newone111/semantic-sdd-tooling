/**
 * SPEC 2.6 v21 TODO-9 — Reconcile User Identity Stores
 *
 * Ensures every Keycloak user has a corresponding row in PG project_twin.users.
 * Backfills missing users from Keycloak into PostgreSQL.
 *
 * Usage: node scripts/bootstrap/reconcile-identity-stores.js
 */
const { Pool } = require('pg');
const axios = require('axios');
const { logger } = require('@librechat/data-schemas');

const KC_URL = process.env.KEYCLOAK_URL;
const KC_REALM = process.env.KEYCLOAK_REALM;
const KC_ADMIN_CLIENT_ID = process.env.KEYCLOAK_ADMIN_CLIENT_ID;
const KC_ADMIN_CLIENT_SECRET = process.env.KEYCLOAK_ADMIN_CLIENT_SECRET;
const PG_URL = process.env.TWIN_BFF_POSTGRES_URL;

async function getKcToken() {
  const res = await axios.post(
    `${KC_URL}/realms/${KC_REALM}/protocol/openid-connect/token`,
    new URLSearchParams({
      grant_type: 'client_credentials',
      client_id: KC_ADMIN_CLIENT_ID,
      client_secret: KC_ADMIN_CLIENT_SECRET,
    }),
    { headers: { 'Content-Type': 'application/x-www-form-urlencoded' } },
  );
  return res.data.access_token;
}

async function getKcUsers(token) {
  const res = await axios.get(`${KC_URL}/admin/realms/${KC_REALM}/users`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return res.data;
}

async function getPgUserEmails(pool) {
  const res = await pool.query('SELECT email FROM project_twin.users');
  return new Set(res.rows.map((r) => r.email.toLowerCase()));
}

async function main() {
  if (!KC_URL || !PG_URL) {
    logger.error('[ReconcileIdentity] Missing KEYCLOAK_URL or TWIN_BFF_POSTGRES_URL');
    process.exit(1);
  }

  const token = await getKcToken();
  const kcUsers = await getKcUsers(token);
  logger.info(`[ReconcileIdentity] Found ${kcUsers.length} users in Keycloak`);

  const pool = new Pool({ connectionString: PG_URL });
  const pgEmails = await getPgUserEmails(pool);
  logger.info(`[ReconcileIdentity] Found ${pgEmails.size} users in PostgreSQL`);

  let backfilled = 0;
  for (const user of kcUsers) {
    const email = user.email?.toLowerCase();
    if (!email) continue;

    if (!pgEmails.has(email)) {
      logger.info(`[ReconcileIdentity] Backfilling missing user: ${email}`);
      try {
        await pool.query(
          `INSERT INTO project_twin.users (id, email, display_name, external_subject, status, created_at, updated_at)
           VALUES (gen_random_uuid(), $1, $2, $3, 'ACTIVE', NOW(), NOW())`,
          [email, user.username || email.split('@')[0], user.id],
        );
        backfilled++;
      } catch (err) {
        logger.error(`[ReconcileIdentity] Failed to backfill ${email}:`, err.message);
      }
    }
  }

  logger.info(`[ReconcileIdentity] Backfilled ${backfilled} users into PostgreSQL`);
  await pool.end();
}

main().catch((err) => {
  logger.error('[ReconcileIdentity] Script failed:', err);
  process.exit(1);
});
