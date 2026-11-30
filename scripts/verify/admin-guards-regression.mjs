#!/usr/bin/env node
/**
 * Regression check — DEF-AUTHZ-001 / DEF-AUTHZ-003
 *
 * admin/tenants.js and admin/subscriptions.js were reachable by ANY authenticated
 * user: their docblocks asserted a parent-router GLOBAL_ADMIN check that
 * api/server/routes/admin/index.js never applied. That leaked every tenant and
 * every subscription (including assigned-user emails) and let any user grant or
 * revoke entitlements.
 *
 * This fails if either router loses its guard. Requires a real non-admin token so
 * a denial is an authorization decision rather than an auth failure — the control
 * call proves the token is good.
 *
 * Usage:
 *   KC_CLIENT_SECRET=<arish-backend-admin secret> node scripts/verify/admin-guards-regression.mjs
 *
 * Env: KC_TOKEN_URL, KC_CLIENT_ID, KC_CLIENT_SECRET, E2E_TEST_USER,
 *      E2E_TEST_PASSWORD, API_BASE, API_HOST
 */
const KC_TOKEN_URL =
  process.env.KC_TOKEN_URL || 'http://localhost:8091/realms/veqtoora/protocol/openid-connect/token';
const CLIENT_ID = process.env.KC_CLIENT_ID || 'arish-backend-admin';
const SECRET = process.env.KC_CLIENT_SECRET;
const USER = process.env.E2E_TEST_USER || 'test-e2e-user';
const PASS = process.env.E2E_TEST_PASSWORD || 'TestPass123!';
// Talk to nginx on its IP with an explicit Host header — the equivalent of
// `curl --resolve`, which neither the browser nor Node does by default here.
const API_BASE = process.env.API_BASE || 'https://192.168.252.135';
const API_HOST = process.env.API_HOST || 'dev5.vectura-ai.com';
const UA =
  'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';

process.env.NODE_TLS_REJECT_UNAUTHORIZED = '0';

async function token() {
  if (!SECRET) throw new Error('KC_CLIENT_SECRET is required');
  const body = new URLSearchParams({
    grant_type: 'password',
    client_id: CLIENT_ID,
    client_secret: SECRET,
    username: USER,
    password: PASS,
    scope: 'openid',
  });
  const res = await fetch(KC_TOKEN_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: body.toString(),
  });
  const text = await res.text();
  if (!res.ok) throw new Error(`token grant failed: ${res.status} ${text}`);
  return JSON.parse(text).access_token;
}

// `emptyBody` sends {} for mutations so the handler's own validation rejects the
// request (400) instead of performing a write. Used for the GLOBAL_ADMIN
// specificity pass: we want to prove the guard ADMITS the admin, not create rows.
// An earlier version sent a valid body and really created a tenant — do not
// regress that.
async function call(method, path, tok, { emptyBody = false } = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${tok}`,
      'User-Agent': UA,
      'Content-Type': 'application/json',
      Host: API_HOST,
    },
    body:
      method === 'GET' || method === 'DELETE'
        ? undefined
        : JSON.stringify(emptyBody ? {} : { name: 'probe', slug: 'probe' }),
    redirect: 'manual',
  });
  return res.status;
}

const CASES = [
  ['DEF-AUTHZ-001', 'GET', '/api/admin/tenants'],
  ['DEF-AUTHZ-001', 'POST', '/api/admin/tenants'],
  ['DEF-AUTHZ-003', 'GET', '/api/admin/subscriptions'],
  ['DEF-AUTHZ-003', 'PATCH', '/api/admin/subscriptions/00000000-0000-0000-0000-000000000000'],
  ['DEF-AUTHZ-003', 'POST', '/api/admin/subscriptions/00000000-0000-0000-0000-000000000000/assign'],
  [
    'DEF-AUTHZ-003',
    'DELETE',
    '/api/admin/subscriptions/00000000-0000-0000-0000-000000000000/assign/victim',
  ],
];

(async () => {
  const tok = await token();

  // Control 1: the token must be valid, otherwise a 401 below would look like a
  // pass while proving nothing.
  const control = await call('GET', '/api/user', tok);
  if (control !== 200) {
    console.error(`FAIL control: GET /api/user returned ${control}, expected 200`);
    process.exit(1);
  }
  console.log(`PASS control: non-admin token is valid (GET /api/user = 200)`);

  // Control 2 (guard SPECIFICITY): a route that 403s *everyone* would satisfy
  // every denial below while locking out real administrators. Supply a
  // GLOBAL_ADMIN token to prove the guard discriminates. Without it, the
  // denials prove the guard is PRESENT but not that it is CORRECT.
  const gaTok = process.env.GA_TOKEN;
  if (!gaTok) {
    console.warn(
      'WARN no GA_TOKEN supplied — guard specificity UNPROVEN. A route that denies\n' +
        '     everyone would pass all checks below. Set GA_TOKEN to a GLOBAL_ADMIN\n' +
        '     access token to assert 200 on the same routes.',
    );
  } else {
    let specFails = 0;
    for (const [defect, method, path] of CASES) {
      const status = await call(method, path, gaTok, { emptyBody: true });
      // GET must succeed for an admin; mutations are asserted only for
      // not-403 (they may 400/404 on bogus ids, which still proves the guard
      // did not deny the administrator).
      // GET must be 200. Mutations are sent with {} so a pass means the handler
      // reached validation (400) rather than the guard (403/401) — and nothing
      // was written.
      const ok =
        method === 'GET' ? status === 200 : status !== 403 && status !== 401 && status !== 201;
      if (ok) {
        console.log(`PASS specificity ${defect}: GA ${method} ${path} -> ${status}`);
      } else {
        console.error(
          `FAIL specificity ${defect}: GA ${method} ${path} -> ${status} (guard denies admins too)`,
        );
        specFails += 1;
      }
    }
    if (specFails > 0) {
      console.error(`\n${specFails} specificity failure(s) — the guard denies administrators`);
      process.exit(1);
    }
  }

  let failures = 0;
  for (const [defect, method, path] of CASES) {
    const status = await call(method, path, tok);
    if (status === 403) {
      console.log(`PASS ${defect}: ${method} ${path} -> 403`);
    } else {
      console.error(`FAIL ${defect}: ${method} ${path} -> ${status}, expected 403`);
      failures += 1;
    }
  }

  if (failures > 0) {
    console.error(
      `\n${failures} guard regression(s) — an admin router lost its GLOBAL_ADMIN check`,
    );
    process.exit(1);
  }
  console.log('\nAll admin guards hold.');
})();
