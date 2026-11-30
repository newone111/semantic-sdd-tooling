#!/usr/bin/env node
/**
 * SPEC 2.7-UI CUI-210 — Recreate Synthetic Users with Permanent Credentials
 *
 * Deletes and recreates both synthetic DEV users with:
 * - temporary: false (no forced password change)
 * - No required actions
 * - emailVerified: true
 * - enabled: true
 *
 * This bypasses the Keycloak bug where PUT /reset-password returns 204
 * but does not persist credentials for users initially created with temporary:true.
 */
'use strict';
const path = require('path');
require('dotenv').config({ path: path.resolve(__dirname, '..', '..', '.env') });

const KC_BASE =
  (process.env.OPENID_ISSUER || '').replace(/\/realms\/.*$/, '') ||
  'https://dev5.vectura-ai.com/keycloak';
const ADMIN_USER = process.env.KEYCLOAK_BOOTSTRAP_ADMIN_USER;
const ADMIN_PASS = process.env.KEYCLOAK_BOOTSTRAP_ADMIN_PASSWORD;

const REG_EMAIL = 'test_user@vectura-ai.com';
const GA_EMAIL = 'ga_test_user@vectura-ai.com';

// Read passwords from .env directly
const fs = require('fs');
const envPath = path.resolve(__dirname, '..', '..', '.env');
const envContent = fs.readFileSync(envPath, 'utf-8');
function getEnvVal(key) {
  const m = envContent.match(new RegExp(`^${key}=(.*)$`, 'm'));
  return m ? m[1].trim() : null;
}
const REG_PASS = process.env.SPEC27_TEST_USER_PASSWORD || getEnvVal('SPEC27_TEST_USER_PASSWORD');
const GA_PASS =
  process.env.SPEC27_GA_TEST_USER_PASSWORD || getEnvVal('SPEC27_GA_TEST_USER_PASSWORD');

if (!REG_PASS || !GA_PASS) {
  console.error('[RECREATE] FATAL: SPEC27 passwords not found');
  process.exit(1);
}

async function getAdminToken() {
  const url = `${KC_BASE}/realms/master/protocol/openid-connect/token`;
  const body = new URLSearchParams({
    grant_type: 'password',
    client_id: 'admin-cli',
    username: ADMIN_USER,
    password: ADMIN_PASS,
  });
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: body.toString(),
  });
  if (!res.ok) throw new Error(`Admin token failed: ${res.status}`);
  const data = await res.json();
  return data.access_token;
}

async function deleteUserByEmail(token, email, label) {
  // Find user by email
  const findUrl = `${KC_BASE}/admin/realms/veqtoora/users?email=${encodeURIComponent(email)}&exact=true`;
  const findRes = await fetch(findUrl, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!findRes.ok) {
    console.log(`[${label}] Find user: HTTP ${findRes.status} — skipping delete`);
    return null;
  }
  const users = await findRes.json();
  if (!users || users.length === 0) {
    console.log(`[${label}] User not found — nothing to delete`);
    return null;
  }
  const userId = users[0].id;
  console.log(`[${label}] Deleting user ${userId}`);
  const delRes = await fetch(`${KC_BASE}/admin/realms/veqtoora/users/${userId}`, {
    method: 'DELETE',
    headers: { Authorization: `Bearer ${token}` },
  });
  console.log(`[${label}] DELETE: HTTP ${delRes.status}`);
  return userId;
}

async function createUserPermanent(token, email, password, globalAdmin, label) {
  const url = `${KC_BASE}/admin/realms/veqtoora/users`;
  const payload = {
    username: email.split('@')[0],
    email,
    firstName: globalAdmin ? 'Global' : 'Test',
    lastName: globalAdmin ? 'Admin' : 'User',
    enabled: true,
    emailVerified: true,
    requiredActions: [],
    credentials: [
      {
        type: 'password',
        value: password,
        temporary: false,
      },
    ],
    attributes: {
      ...(globalAdmin ? { platformRole: ['GLOBAL_ADMIN'] } : {}),
      syntheticDev: ['true'],
      specVersion: ['2.7-UI'],
    },
  };
  const res = await fetch(url, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });
  const text = await res.text();
  console.log(`[${label}] CREATE: HTTP ${res.status}`);
  if (text) console.log(`[${label}] Response: ${text.substring(0, 300)}`);

  // Extract user ID from Location header
  const location = res.headers.get('location');
  const userId = location ? location.split('/').pop() : null;
  return { userId, status: res.status };
}

async function verifyTokenGrant(email, password, label) {
  const url = `${KC_BASE}/realms/veqtoora/protocol/openid-connect/token`;
  const body = new URLSearchParams({
    grant_type: 'password',
    client_id: 'admin-cli',
    username: email,
    password: password,
  });
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: body.toString(),
  });
  const data = await res.json();
  if (data.access_token) {
    console.log(`[${label}] Token grant: SUCCESS (len=${data.access_token.length})`);
    return true;
  } else {
    console.log(
      `[${label}] Token grant: FAILED — ${data.error}: ${data.error_description || 'none'}`,
    );
    return false;
  }
}

async function main() {
  console.log('[RECREATE] SPEC 2.7-UI — Recreate Users with Permanent Credentials');
  console.log(`[RECREATE] KC_BASE: ${KC_BASE}`);
  console.log(`[RECREATE] REG_PASS len=${REG_PASS.length}, GA_PASS len=${GA_PASS.length}`);

  const token = await getAdminToken();
  console.log(`[RECREATE] Admin token acquired (len=${token.length})`);

  // Delete existing users
  await deleteUserByEmail(token, REG_EMAIL, 'REGULAR');
  await deleteUserByEmail(token, GA_EMAIL, 'GA');

  // Recreate with permanent credentials
  console.log('\n[RECREATE] Creating REGULAR user...');
  const regResult = await createUserPermanent(token, REG_EMAIL, REG_PASS, false, 'REGULAR');
  console.log(`[RECREATE] REGULAR userId: ${regResult.userId}`);

  console.log('\n[RECREATE] Creating GA user...');
  const gaResult = await createUserPermanent(token, GA_EMAIL, GA_PASS, true, 'GA');
  console.log(`[RECREATE] GA userId: ${gaResult.userId}`);

  // Verify token grants
  console.log('\n[RECREATE] Verifying token grants...');
  const regOk = await verifyTokenGrant(REG_EMAIL, REG_PASS, 'REGULAR');
  const gaOk = await verifyTokenGrant(GA_EMAIL, GA_PASS, 'GA');

  if (regOk && gaOk) {
    console.log('\n[RECREATE] ALL USERS RECREATED AND VERIFIED SUCCESSFULLY');
    process.exit(0);
  } else {
    console.error('\n[RECREATE] TOKEN GRANT VERIFICATION FAILED');
    process.exit(1);
  }
}

main().catch((err) => {
  console.error('[RECREATE] FATAL:', err.message);
  process.exit(1);
});
