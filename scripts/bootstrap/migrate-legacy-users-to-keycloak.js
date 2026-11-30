#!/usr/bin/env node
/**
 * SPEC 2.6 v10.1 C2 — Legacy User Migration Script
 *
 * Creates Keycloak identities for all provider=local users and links them
 * via external_subject. Never imports password hashes.
 *
 * Usage: node scripts/bootstrap/migrate-legacy-users-to-keycloak.js [--dry-run]
 *
 * Prerequisites:
 *   - KEYCLOAK_URL, KEYCLOAK_REALM, KEYCLOAK_ADMIN_CLIENT_ID, KEYCLOAK_ADMIN_CLIENT_SECRET set
 *   - MONGO_URI set
 *   - Keycloak running and accessible
 */

const axios = require('axios');
const { MongoClient } = require('mongodb');

const DRY_RUN = process.argv.includes('--dry-run');

// --- Keycloak Config ---
const KEYCLOAK_URL = process.env.KEYCLOAK_URL;
const REALM = process.env.KEYCLOAK_REALM || 'arish';
const ADMIN_CLIENT_ID = process.env.KEYCLOAK_ADMIN_CLIENT_ID;
const ADMIN_CLIENT_SECRET = process.env.KEYCLOAK_ADMIN_CLIENT_SECRET;

if (!KEYCLOAK_URL || !ADMIN_CLIENT_ID || !ADMIN_CLIENT_SECRET) {
  console.error(
    'ERROR: Missing required Keycloak env vars: KEYCLOAK_URL, KEYCLOAK_ADMIN_CLIENT_ID, KEYCLOAK_ADMIN_CLIENT_SECRET',
  );
  process.exit(1);
}

// --- Mongo Config ---
const MONGO_URI = process.env.MONGO_URI || 'mongodb://localhost:27017/LibreChat';

async function getAdminToken() {
  const url = `${KEYCLOAK_URL}/realms/${REALM}/protocol/openid-connect/token`;
  const params = new URLSearchParams();
  params.append('grant_type', 'client_credentials');
  params.append('client_id', ADMIN_CLIENT_ID);
  params.append('client_secret', ADMIN_CLIENT_SECRET);
  const res = await axios.post(url, params.toString(), {
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
  });
  return res.data.access_token;
}

async function searchKeycloakUserByEmail(token, email) {
  try {
    const res = await axios.get(`${KEYCLOAK_URL}/admin/realms/${REALM}/users`, {
      params: { email, exact: true, max: 5 },
      headers: { Authorization: `Bearer ${token}` },
    });
    return res.data;
  } catch (err) {
    console.error(`  [WARN] Keycloak search failed for ${email}: ${err.message}`);
    return [];
  }
}

async function createKeycloakUser(token, userData) {
  const payload = {
    username: userData.username || userData.email.split('@')[0],
    email: userData.email,
    enabled: true,
    emailVerified: !!userData.emailVerified,
    firstName: userData.name || '',
    lastName: '',
  };
  const res = await axios.post(`${KEYCLOAK_URL}/admin/realms/${REALM}/users`, payload, {
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
  });
  // Extract user ID from Location header
  const location = res.headers['location'] || '';
  const userId = location.split('/').pop();
  return userId;
}

async function sendResetPasswordEmail(token, keycloakUserId) {
  try {
    await axios.put(
      `${KEYCLOAK_URL}/admin/realms/${REALM}/users/${keycloakUserId}/execute-actions-email`,
      ['UPDATE_PASSWORD'],
      { headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' } },
    );
    return true;
  } catch (err) {
    console.error(
      `  [WARN] Failed to send reset email for KC user ${keycloakUserId}: ${err.message}`,
    );
    return false;
  }
}

async function main() {
  console.log(`=== SPEC 2.6 v10.1 C2: Legacy User Migration ===`);
  console.log(`Mode: ${DRY_RUN ? 'DRY RUN' : 'LIVE'}`);
  console.log(`Keycloak: ${KEYCLOAK_URL} / realm=${REALM}`);
  console.log(`Mongo: ${MONGO_URI.replace(/\/\/.*@/, '//***@')}`);
  console.log('');

  // Get Keycloak admin token
  let token;
  try {
    token = await getAdminToken();
    console.log('[OK] Keycloak admin token obtained');
  } catch (err) {
    console.error(`[FAIL] Cannot obtain Keycloak admin token: ${err.message}`);
    process.exit(1);
  }

  // Connect to MongoDB
  const client = new MongoClient(MONGO_URI);
  try {
    await client.connect();
    console.log('[OK] MongoDB connected');
  } catch (err) {
    console.error(`[FAIL] Cannot connect to MongoDB: ${err.message}`);
    process.exit(1);
  }

  const db = client.db();
  const usersCol = db.collection('users');

  // Fetch all local-provider users
  const localUsers = await usersCol.find({ provider: 'local' }).toArray();
  console.log(`\nFound ${localUsers.length} local-provider users to migrate\n`);

  const results = {
    MATCHED_EXISTING_KEYCLOAK: 0,
    CREATED_IN_KEYCLOAK: 0,
    NEEDS_ACTIVATION: 0,
    DUPLICATE_EMAIL_CONFLICT: 0,
    MISSING_EMAIL: 0,
    DISABLED_LEGACY_USER: 0,
    MANUAL_REVIEW_REQUIRED: 0,
    FAILED: 0,
  };

  const migrationLog = [];

  for (const user of localUsers) {
    const label = `${user.username || '(no-username)'} (${user.email || 'NO_EMAIL'})`;

    // Skip disabled users
    if (user.disabled || user.isEnabled === false) {
      console.log(`  [SKIP] ${label} — disabled`);
      results.DISABLED_LEGACY_USER++;
      migrationLog.push({ userId: user._id, email: user.email, status: 'DISABLED_LEGACY_USER' });
      continue;
    }

    // Skip users without email
    if (!user.email || user.email.trim() === '') {
      console.log(`  [SKIP] ${label} — missing email`);
      results.MISSING_EMAIL++;
      migrationLog.push({ userId: user._id, email: user.email, status: 'MISSING_EMAIL' });
      continue;
    }

    const normalizedEmail = user.email.trim().toLowerCase();

    // Search Keycloak for existing user with this email
    const kcMatches = await searchKeycloakUserByEmail(token, normalizedEmail);

    let keycloakUserId = null;
    let classification = '';

    if (kcMatches.length === 1) {
      // Exact match — link to existing Keycloak user
      keycloakUserId = kcMatches[0].id;
      classification = 'MATCHED_EXISTING_KEYCLOAK';
      console.log(`  [MATCH] ${label} → KC user ${keycloakUserId}`);
      results.MATCHED_EXISTING_KEYCLOAK++;
    } else if (kcMatches.length > 1) {
      // Multiple matches — manual review
      console.log(
        `  [CONFLICT] ${label} — ${kcMatches.length} Keycloak matches, needs manual review`,
      );
      results.DUPLICATE_EMAIL_CONFLICT++;
      classification = 'DUPLICATE_EMAIL_CONFLICT';
      migrationLog.push({
        userId: user._id,
        email: user.email,
        status: classification,
        kcMatches: kcMatches.map((m) => m.id),
      });
      continue;
    } else {
      // No match — create new Keycloak user
      classification = 'CREATED_IN_KEYCLOAK';
      if (DRY_RUN) {
        console.log(`  [DRY-RUN CREATE] ${label} — would create in Keycloak`);
        keycloakUserId = 'DRY-RUN-ID';
      } else {
        try {
          keycloakUserId = await createKeycloakUser(token, user);
          console.log(`  [CREATED] ${label} → KC user ${keycloakUserId}`);
        } catch (err) {
          const detail = err.response?.data?.errorMessage || err.message;
          if (err.response?.status === 409) {
            console.log(
              `  [CONFLICT] ${label} — already exists in Keycloak (409), searching again...`,
            );
            const retryMatches = await searchKeycloakUserByEmail(token, normalizedEmail);
            if (retryMatches.length === 1) {
              keycloakUserId = retryMatches[0].id;
              classification = 'MATCHED_EXISTING_KEYCLOAK';
              results.MATCHED_EXISTING_KEYCLOAK++;
              console.log(`  [RE-MATCHED] ${label} → KC user ${keycloakUserId}`);
            } else {
              console.error(`  [FAIL] ${label} — 409 but cannot find user: ${detail}`);
              results.FAILED++;
              classification = 'MANUAL_REVIEW_REQUIRED';
              migrationLog.push({
                userId: user._id,
                email: user.email,
                status: classification,
                error: detail,
              });
              continue;
            }
          } else {
            console.error(`  [FAIL] ${label} — creation failed: ${detail}`);
            results.FAILED++;
            classification = 'MANUAL_REVIEW_REQUIRED';
            migrationLog.push({
              userId: user._id,
              email: user.email,
              status: classification,
              error: detail,
            });
            continue;
          }
        }
      }
      if (classification === 'CREATED_IN_KEYCLOAK') {
        results.CREATED_IN_KEYCLOAK++;
      }
    }

    // Update MongoDB record with external_subject and provider=keycloak
    if (!DRY_RUN && keycloakUserId && keycloakUserId !== 'DRY-RUN-ID') {
      try {
        await usersCol.updateOne(
          { _id: user._id },
          {
            $set: {
              external_subject: keycloakUserId,
              provider: 'keycloak',
              migrated_at: new Date(),
            },
          },
        );
        console.log(`  [UPDATED] MongoDB record linked: external_subject=${keycloakUserId}`);
      } catch (err) {
        console.error(`  [FAIL] MongoDB update failed for ${label}: ${err.message}`);
        results.FAILED++;
        continue;
      }

      // Trigger password reset email so user can set their own password
      const emailSent = await sendResetPasswordEmail(token, keycloakUserId);
      if (emailSent) {
        console.log(`  [EMAIL] Password reset email triggered for ${label}`);
        results.NEEDS_ACTIVATION++;
      }
    }

    migrationLog.push({
      userId: user._id,
      email: user.email,
      username: user.username,
      status: classification,
      keycloakUserId,
    });
  }

  // Summary
  console.log('\n=== MIGRATION SUMMARY ===');
  console.log(`MATCHED_EXISTING_KEYCLOAK: ${results.MATCHED_EXISTING_KEYCLOAK}`);
  console.log(`CREATED_IN_KEYCLOAK:       ${results.CREATED_IN_KEYCLOAK}`);
  console.log(`NEEDS_ACTIVATION:          ${results.NEEDS_ACTIVATION}`);
  console.log(`DUPLICATE_EMAIL_CONFLICT:  ${results.DUPLICATE_EMAIL_CONFLICT}`);
  console.log(`MISSING_EMAIL:             ${results.MISSING_EMAIL}`);
  console.log(`DISABLED_LEGACY_USER:      ${results.DISABLED_LEGACY_USER}`);
  console.log(`MANUAL_REVIEW_REQUIRED:    ${results.MANUAL_REVIEW_REQUIRED}`);
  console.log(`FAILED:                    ${results.FAILED}`);
  console.log(`TOTAL PROCESSED:           ${localUsers.length}`);

  if (DRY_RUN) {
    console.log('\n[DRY RUN] No changes were made. Run without --dry-run to execute.');
  }

  await client.close();
  console.log('\n[OK] Migration complete.');

  // Exit with error if any failures
  if (results.FAILED > 0 || results.MANUAL_REVIEW_REQUIRED > 0) {
    process.exit(1);
  }
}

main().catch((err) => {
  console.error('FATAL:', err);
  process.exit(1);
});
