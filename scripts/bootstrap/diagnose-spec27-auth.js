#!/usr/bin/env node
/**
 * SPEC 2.7-UI CUI-210 — Diagnose Keycloak Auth Blocker
 *
 * Inspects user state, admin-cli client config, and token grant response
 * to identify why password grant returns invalid_grant despite HTTP 204
 * on password reset.
 */
'use strict';
const path = require('path');
require('dotenv').config({ path: path.resolve(__dirname, '..', '..', '.env') });

const KC_BASE =
  (process.env.OPENID_ISSUER || '').replace(/\/realms\/.*$/, '') ||
  'https://dev5.vectura-ai.com/keycloak';
const ADMIN_USER = process.env.KEYCLOAK_BOOTSTRAP_ADMIN_USER;
const ADMIN_PASS = process.env.KEYCLOAK_BOOTSTRAP_ADMIN_PASSWORD;
const REG_ID = 'aed785a6-16d2-48d4-bdb7-52f1efb490bf';
const GA_ID = '81cd36a5-3c71-427a-933e-3d5630a8242a';
const REG_EMAIL = 'test_user@vectura-ai.com';
const GA_EMAIL = 'ga_test_user@vectura-ai.com';

// Read passwords from .env directly since container env may not have them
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

async function getUserState(token, userId, label) {
  const url = `${KC_BASE}/admin/realms/veqtoora/users/${userId}`;
  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${token}` },
  });
  console.log(`\n[${label}] GET user state: HTTP ${res.status}`);
  if (!res.ok) {
    const text = await res.text();
    console.log(`[${label}] Response: ${text.substring(0, 200)}`);
    return null;
  }
  const user = await res.json();
  console.log(`[${label}] enabled: ${user.enabled}`);
  console.log(`[${label}] emailVerified: ${user.emailVerified}`);
  console.log(`[${label}] requiredActions: ${JSON.stringify(user.requiredActions)}`);
  console.log(
    `[${label}] credentials: ${JSON.stringify((user.credentials || []).map((c) => c.type))}`,
  );
  console.log(`[${label}] attributes: ${JSON.stringify(user.attributes)}`);
  return user;
}

async function getClientConfig(token, clientId) {
  const url = `${KC_BASE}/admin/realms/veqtoora/clients?clientId=${clientId}`;
  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${token}` },
  });
  console.log(`\n[CLIENT] GET ${clientId}: HTTP ${res.status}`);
  if (!res.ok) {
    const text = await res.text();
    console.log(`[CLIENT] Response: ${text.substring(0, 200)}`);
    return null;
  }
  const clients = await res.json();
  if (!clients || clients.length === 0) {
    console.log(`[CLIENT] ${clientId} NOT FOUND in veqtoora realm`);
    return null;
  }
  const c = clients[0];
  console.log(`[CLIENT] directAccessGrantsEnabled: ${c.directAccessGrantsEnabled}`);
  console.log(`[CLIENT] publicClient: ${c.publicClient}`);
  console.log(`[CLIENT] enabled: ${c.enabled}`);
  console.log(`[CLIENT] standardFlowEnabled: ${c.standardFlowEnabled}`);
  return c;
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
  } else {
    console.log(
      `[${label}] FAILED — error: ${data.error}, description: ${data.error_description || 'none'}`,
    );
  }
  return data;
}

async function main() {
  console.log('[DIAG] SPEC 2.7-UI Auth Diagnosis');
  console.log(`[DIAG] KC_BASE: ${KC_BASE}`);
  console.log(`[DIAG] REG_PASS loaded: ${!!REG_PASS} (len=${REG_PASS?.length || 0})`);
  console.log(`[DIAG] GA_PASS loaded: ${!!GA_PASS} (len=${GA_PASS?.length || 0})`);

  const token = await getAdminToken();
  console.log(`[DIAG] Admin token acquired (length=${token.length})`);

  // Check admin-cli client config
  await getClientConfig(token, 'admin-cli');

  // Check user states
  await getUserState(token, REG_ID, 'REGULAR');
  await getUserState(token, GA_ID, 'GA');

  // Test token grants
  if (REG_PASS) await testTokenGrant(REG_EMAIL, REG_PASS, 'REGULAR');
  if (GA_PASS) await testTokenGrant(GA_EMAIL, GA_PASS, 'GA');

  console.log('\n[DIAG] Done');
}

main().catch((err) => {
  console.error('[DIAG] FATAL:', err.message);
  process.exit(1);
});
