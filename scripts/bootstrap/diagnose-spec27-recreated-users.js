#!/usr/bin/env node
/**
 * SPEC 2.7-UI CUI-210 — Diagnose Recreated Users & Realm Profile Blocker
 *
 * Inspects full user state for both recreated synthetic users and checks
 * realm user profile / required action configuration to identify why
 * password grant returns "Account is not fully set up" despite:
 *   - temporary: false
 *   - requiredActions: []
 *   - emailVerified: true
 *   - enabled: true
 */
'use strict';

const path = require('path');
require('dotenv').config({ path: path.resolve(__dirname, '..', '..', '.env') });

const KC_BASE =
  (process.env.OPENID_ISSUER || '').replace(/\/realms\/.*$/, '') ||
  'https://dev5.vectura-ai.com/keycloak';
const ADMIN_USER = process.env.KEYCLOAK_BOOTSTRAP_ADMIN_USER;
const ADMIN_PASS = process.env.KEYCLOAK_BOOTSTRAP_ADMIN_PASSWORD;

const REG_ID = 'b12792f9-89d3-4a5c-b75e-a398aceac323';
const GA_ID = 'a7be566b-0183-41d5-9f04-80415547ff17';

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

async function getUserFullState(token, userId, label) {
  const url = `${KC_BASE}/admin/realms/veqtoora/users/${userId}`;
  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${token}` },
  });
  console.log(`\n[${label}] GET user: HTTP ${res.status}`);
  if (!res.ok) {
    const text = await res.text();
    console.log(`[${label}] Response: ${text.substring(0, 500)}`);
    return null;
  }
  const user = await res.json();
  console.log(`[${label}] username: ${user.username}`);
  console.log(`[${label}] email: ${user.email}`);
  console.log(`[${label}] enabled: ${user.enabled}`);
  console.log(`[${label}] emailVerified: ${user.emailVerified}`);
  console.log(`[${label}] firstName: ${JSON.stringify(user.firstName)}`);
  console.log(`[${label}] lastName: ${JSON.stringify(user.lastName)}`);
  console.log(`[${label}] requiredActions: ${JSON.stringify(user.requiredActions)}`);
  console.log(
    `[${label}] credentials: ${JSON.stringify((user.credentials || []).map((c) => ({ type: c.type, id: c.id })))}`,
  );
  console.log(`[${label}] attributes: ${JSON.stringify(user.attributes)}`);
  console.log(`[${label}] userProfileMetadata: ${JSON.stringify(user.userProfileMetadata)}`);
  return user;
}

async function getRealmRequiredActions(token) {
  const url = `${KC_BASE}/admin/realms/veqtoora/authentication/required-actions`;
  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${token}` },
  });
  console.log(`\n[REALM] Required actions: HTTP ${res.status}`);
  if (!res.ok) {
    const text = await res.text();
    console.log(`[REALM] Response: ${text.substring(0, 500)}`);
    return [];
  }
  const actions = await res.json();
  for (const a of actions) {
    console.log(`  ${a.alias}: default=${a.defaultAction}, enabled=${a.enabled}, name=${a.name}`);
  }
  return actions;
}

async function getRealmUserProfile(token) {
  // Try the user-profile endpoint (Keycloak 24+)
  const url = `${KC_BASE}/admin/realms/veqtoora/ui-ext/user-profile`;
  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${token}` },
  });
  console.log(`\n[PROFILE] User profile config: HTTP ${res.status}`);
  if (!res.ok) {
    // Fallback: try the older endpoint
    const url2 = `${KC_BASE}/admin/realms/veqtoora/users/profile`;
    const res2 = await fetch(url2, {
      headers: { Authorization: `Bearer ${token}` },
    });
    console.log(`[PROFILE] Fallback endpoint: HTTP ${res2.status}`);
    if (res2.ok) {
      const profile = await res2.json();
      console.log(`[PROFILE] userProfileEnabled: ${profile.userProfileEnabled}`);
      for (const attr of profile.attributes || []) {
        console.log(
          `  attr=${attr.name}: required=${JSON.stringify(attr.required)}, validators=${JSON.stringify(attr.validators)}`,
        );
      }
      return profile;
    }
    const text = await res2.text();
    console.log(`[PROFILE] Fallback response: ${text.substring(0, 500)}`);
    return null;
  }
  const profile = await res.json();
  console.log(`[PROFILE] Full config: ${JSON.stringify(profile).substring(0, 1000)}`);
  return profile;
}

async function testTokenGrant(email, password, label) {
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
  console.log(`\n[${label}] Token grant HTTP ${res.status}:`);
  if (data.access_token) {
    console.log(`[${label}] SUCCESS — token length=${data.access_token.length}`);
    return true;
  } else {
    console.log(
      `[${label}] FAILED — error: ${data.error}, description: ${data.error_description || 'none'}`,
    );
    return false;
  }
}

async function main() {
  console.log('[DIAG2] SPEC 2.7-UI — Recreated Users + Realm Profile Diagnosis');
  console.log(`[DIAG2] KC_BASE: ${KC_BASE}`);
  console.log(`[DIAG2] REG_PASS loaded: ${!!REG_PASS} (len=${REG_PASS?.length || 0})`);
  console.log(`[DIAG2] GA_PASS loaded: ${!!GA_PASS} (len=${GA_PASS?.length || 0})`);

  const token = await getAdminToken();
  console.log(`[DIAG2] Admin token acquired (length=${token.length})`);

  // Check realm required actions
  await getRealmRequiredActions(token);

  // Check user profile configuration
  await getRealmUserProfile(token);

  // Check full user state for both recreated users
  await getUserFullState(token, REG_ID, 'REGULAR');
  await getUserFullState(token, GA_ID, 'GA');

  // Test token grants
  if (REG_PASS) await testTokenGrant('test_user@vectura-ai.com', REG_PASS, 'REGULAR');
  if (GA_PASS) await testTokenGrant('ga_test_user@vectura-ai.com', GA_PASS, 'GA');

  console.log('\n[DIAG2] Done');
}

main().catch((err) => {
  console.error('[DIAG2] FATAL:', err.message);
  process.exit(1);
});
