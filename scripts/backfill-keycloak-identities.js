/**
 * SPEC 2.6 Remediation — Backfill missing external_subject for Keycloak-linked users
 *
 * Users created before the Keycloak integration or via legacy flows may have
 * provider='openid' but no external_subject in MongoDB. This prevents password
 * resets and other Keycloak-dependent operations.
 *
 * This script:
 * 1. Finds all MongoDB users with provider='openid' and missing/null external_subject
 * 2. Queries Keycloak Admin API for matching identities by email
 * 3. Updates MongoDB user.external_subject with the Keycloak sub (UUID)
 *
 * Usage: node scripts/backfill-keycloak-identities.js [--dry-run]
 *
 * Requires: MONGO_URI, KEYCLOAK_URL, KEYCLOAK_ADMIN_CLIENT_ID,
 *           KEYCLOAK_ADMIN_CLIENT_SECRET, KEYCLOAK_REALM in environment
 */

const mongoose = require('mongoose');

const DRY_RUN = process.argv.includes('--dry-run');

async function getKeycloakAdminToken() {
  const url = `${process.env.KEYCLOAK_URL}/realms/${process.env.KEYCLOAK_REALM || 'arish'}/protocol/openid-connect/token`;
  const params = new URLSearchParams({
    grant_type: 'client_credentials',
    client_id: process.env.KEYCLOAK_ADMIN_CLIENT_ID || 'admin-cli',
    client_secret: process.env.KEYCLOAK_ADMIN_CLIENT_SECRET || '',
  });

  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: params.toString(),
  });

  if (!res.ok) {
    throw new Error(`Keycloak token request failed: ${res.status} ${await res.text()}`);
  }

  const data = await res.json();
  return data.access_token;
}

async function findKeycloakUserByEmail(token, email) {
  const realm = process.env.KEYCLOAK_REALM || 'arish';
  const url = `${process.env.KEYCLOAK_URL}/admin/realms/${realm}/users?email=${encodeURIComponent(email)}&exact=true&max=1`;

  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${token}` },
  });

  if (!res.ok) {
    console.error(`  Keycloak lookup failed for ${email}: ${res.status}`);
    return null;
  }

  const users = await res.json();
  if (!Array.isArray(users) || users.length === 0) return null;
  return users[0]; // { id, username, email, ... }
}

async function main() {
  const mongoUri = process.env.MONGO_URI;
  if (!mongoUri) {
    console.error('ERROR: MONGO_URI environment variable is required');
    process.exit(1);
  }

  console.log(`=== Keycloak Identity Backfill (${DRY_RUN ? 'DRY RUN' : 'LIVE'}) ===`);
  console.log(`MongoDB: ${mongoUri.replace(/\/\/.*@/, '//***:***@')}`);
  console.log(`Keycloak: ${process.env.KEYCLOAK_URL || '(not set)'}`);
  console.log('');

  await mongoose.connect(mongoUri);
  const db = mongoose.connection.db;
  const usersCol = db.collection('users');

  // Find users with provider='openid' but no external_subject
  const orphanedUsers = await usersCol
    .find({
      provider: 'openid',
      $or: [
        { external_subject: null },
        { external_subject: '' },
        { external_subject: { $exists: false } },
      ],
    })
    .toArray();

  console.log(
    `Found ${orphanedUsers.length} users with provider='openid' and missing external_subject`,
  );
  if (orphanedUsers.length === 0) {
    console.log('Nothing to do.');
    await mongoose.disconnect();
    return;
  }

  let token;
  try {
    token = await getKeycloakAdminToken();
    console.log('✓ Keycloak admin token obtained');
  } catch (err) {
    console.error(`✗ Failed to obtain Keycloak admin token: ${err.message}`);
    console.error(
      '  Set KEYCLOAK_URL, KEYCLOAK_REALM, KEYCLOAK_ADMIN_CLIENT_ID, KEYCLOAK_ADMIN_CLIENT_SECRET',
    );
    await mongoose.disconnect();
    process.exit(1);
  }

  let matched = 0;
  let unmatched = 0;
  let errors = 0;

  for (const user of orphanedUsers) {
    const email = user.email;
    if (!email) {
      console.log(`  SKIP ${user._id}: no email`);
      unmatched++;
      continue;
    }

    try {
      const kcUser = await findKeycloakUserByEmail(token, email);
      if (!kcUser || !kcUser.id) {
        console.log(`  UNMATCHED ${email}: no Keycloak identity found`);
        unmatched++;
        continue;
      }

      const kcSub = kcUser.id;
      console.log(`  MATCH ${email} → Keycloak sub: ${kcSub}`);

      if (!DRY_RUN) {
        await usersCol.updateOne({ _id: user._id }, { $set: { external_subject: kcSub } });
        console.log(`    ✓ Updated MongoDB user ${user._id}`);
      } else {
        console.log(`    (dry run — would update external_subject to ${kcSub})`);
      }
      matched++;
    } catch (err) {
      console.error(`  ERROR ${email}: ${err.message}`);
      errors++;
    }
  }

  console.log('');
  console.log(`=== Summary ===`);
  console.log(`Total orphaned: ${orphanedUsers.length}`);
  console.log(`Matched & updated: ${matched}`);
  console.log(`Unmatched (no KC identity): ${unmatched}`);
  console.log(`Errors: ${errors}`);
  if (DRY_RUN) {
    console.log('(DRY RUN — no changes were made)');
  }

  await mongoose.disconnect();
}

main().catch((err) => {
  console.error('FATAL:', err);
  process.exit(1);
});
