#!/usr/bin/env node
/**
 * Fixture Ownership Guard — MUST pass before any credential write.
 *
 * Incident context: during REM-014 the implementer rotated the password on
 * `gotchab@gmail.com`, a real GLOBAL_ADMIN created 2026-10-08, then destroyed
 * the replacement. See docs/audits/arish-v5-keycloak-e2e-acceptance/v1.6.1/
 * INCIDENT_CREDENTIAL_gotchab.md.
 *
 * This guard exists so that class of write cannot happen again. It fails
 * closed: any ambiguity is a REFUSAL, not a warning.
 *
 * Usage:
 *   node scripts/keycloak/guard-fixture-ownership.mjs --user <username> [--json]
 *
 * Exit codes: 0 = allowed, 1 = REFUSED
 */
import { execFileSync } from 'node:child_process';

const KEYCLOAK_CONTAINER = 'arish_keycloak';
const REALM = 'veqtoora';

/** Test-owned username prefixes. Anything else is not ours to mutate. */
const TEST_OWNED_PREFIXES = [
  'test-',
  // SPEC 2.7-UI CUI-220 names its synthetic DEV users with an underscore:
  // test_user@vectura-ai.com and ga_test_user@vectura-ai.com. Both are created
  // only as UI fixtures by scripts/bootstrap/provision-spec27-ui-users.js.
  'test_',
  'b3-',
  'e2e-',
  'fam-',
  'fin',
  'n1t-',
  'ga_',
  'tst_',
  'ro-',
  'rw-',
];

/** Never mutate these, regardless of pattern match. */
const PROTECTED_PLATFORM_ROLES = ['GLOBAL_ADMIN'];

function kcadm(args) {
  return execFileSync(
    'docker',
    ['exec', KEYCLOAK_CONTAINER, '/opt/keycloak/bin/kcadm.sh', ...args],
    {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
    },
  );
}

function getUsers(username) {
  const out = kcadm([
    'get',
    'users',
    '-r',
    REALM,
    '-q',
    `username=${username}`,
    '--fields',
    'id,username,email,createdTimestamp',
  ]);
  const parsed = JSON.parse(out || '[]');
  const all = Array.isArray(parsed) ? parsed : [];
  // kcadm's `-q username=` is a PARTIAL match: querying `test_user` also returns
  // `ga_test_user`. Without this filter the guard reports a false "ambiguous
  // target" and refuses a legitimate fixture. Compare exactly.
  return all.filter((u) => String(u.username || '').toLowerCase() === username.toLowerCase());
}

function guard(username, { pgPlatformRole } = {}) {
  const refusals = [];
  const facts = { username };

  if (!username || typeof username !== 'string' || !username.trim()) {
    return { allowed: false, refusals: ['no username supplied — refusing on empty target'], facts };
  }

  const users = getUsers(username);
  if (users.length === 0) {
    return { allowed: false, refusals: [`no such user '${username}' in realm ${REALM}`], facts };
  }
  if (users.length > 1) {
    return {
      allowed: false,
      refusals: [`ambiguous target: ${users.length} users match '${username}'`],
      facts,
    };
  }

  const u = users[0];
  facts.keycloakId = u.id;
  facts.email = u.email;
  facts.createdAt = u.createdTimestamp ? new Date(u.createdTimestamp).toISOString() : null;

  // Rule 1: must match a declared test-owned prefix.
  const lname = String(u.username || '').toLowerCase();
  if (!TEST_OWNED_PREFIXES.some((p) => lname.startsWith(p))) {
    refusals.push(
      `username '${u.username}' does not match any test-owned prefix (${TEST_OWNED_PREFIXES.join(', ')}) — this is a real account, not a fixture`,
    );
  }

  // Rule 2: an account carrying a privileged platform role is never a fixture.
  if (pgPlatformRole && PROTECTED_PLATFORM_ROLES.includes(pgPlatformRole)) {
    refusals.push(
      `target holds platform_role=${pgPlatformRole} — privileged real identity, never test-owned`,
    );
  }

  // Rule 3: the incident account specifically.
  if (String(u.email || '').toLowerCase() === 'gotchab@gmail.com') {
    refusals.push('target is the owner account named in INCIDENT_CREDENTIAL_gotchab.md');
  }

  return { allowed: refusals.length === 0, refusals, facts };
}

// ---- CLI ----
const argv = process.argv.slice(2);
const wantJson = argv.includes('--json');
const userIdx = argv.indexOf('--user');
const roleIdx = argv.indexOf('--platform-role');

if (userIdx === -1) {
  console.error('guard-fixture-ownership: --user <username> is required');
  process.exit(1);
}

const username = argv[userIdx + 1];
const platformRole = roleIdx !== -1 ? argv[roleIdx + 1] : undefined;

const result = guard(username, { pgPlatformRole: platformRole });

if (wantJson) {
  console.log(JSON.stringify({ ...result, at: new Date().toISOString() }, null, 2));
} else if (result.allowed) {
  console.log(
    `ALLOW  ${username}  (${result.facts.email}, created ${result.facts.createdAt}) — test-owned fixture`,
  );
} else {
  console.error(`REFUSE ${username}`);
  for (const r of result.refusals) console.error(`  - ${r}`);
}

process.exit(result.allowed ? 0 : 1);
