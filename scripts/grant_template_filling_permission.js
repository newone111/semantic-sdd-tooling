#!/usr/bin/env node
/**
 * POST-W3 blocker remediation (A7) — grant TEMPLATE_FILLING to the ADMIN role.
 *
 * Why this exists
 * ---------------
 * `toolsPermissionsSchema` defaults only apply when a role DOCUMENT IS CREATED.
 * The deployed Arish database already has ADMIN/USER role documents that predate
 * the new `TOOLS.TEMPLATE_FILLING` key, so the corrected RBAC guard would
 * fail-closed (403) for everyone — including admins — until the flag is seeded.
 *
 * Behaviour
 * ---------
 * - Idempotent: safe to run repeatedly.
 * - Uses the raw collection + $set so Mongoose schema stripping cannot drop the
 *   nested `permissions.TOOLS` object.
 * - Never prints credentials.
 *
 * Usage (canonical deploy host, .env carries MONGO_URI with auth):
 *   MONGO_URI="mongodb://<user>:<pass>@chat-mongodb:27017/LibreChat?authSource=admin" \
 *     node scripts/grant_template_filling_permission.js
 * or inside the running api container:
 *   docker exec -w /app LibreChat node scripts/grant_template_filling_permission.js
 */

const mongoose = require('mongoose');

const MONGO_URI = process.env.MONGO_URI || 'mongodb://chat-mongodb:27017/LibreChat';
const COLLECTION = 'roles';
const PERMISSION_PATH = 'permissions.TOOLS.TEMPLATE_FILLING';

/** Roles that should hold the template-filling tool permission. */
const GRANT_TO = ['ADMIN'];

/** Roles that must be explicitly denied (fail-closed if the key is absent). */
const DENY_ON = ['USER'];

async function main() {
  const masked = MONGO_URI.replace(/\/\/([^:]+):[^@]+@/, '//$1:***@');
  console.log(`[grant-template-filling] connecting: ${masked}`);

  await mongoose.connect(MONGO_URI, { serverSelectionTimeoutMS: 10000 });

  try {
    const roles = mongoose.connection.db.collection(COLLECTION);

    for (const name of GRANT_TO) {
      const result = await roles.updateOne(
        { name },
        { $set: { [PERMISSION_PATH]: true } },
      );
      console.log(
        `[grant-template-filling] ${name}: matched=${result.matchedCount} modified=${result.modifiedCount} -> ${PERMISSION_PATH}=true`,
      );
      if (result.matchedCount === 0) {
        console.warn(`[grant-template-filling] WARNING: role "${name}" not found.`);
      }
    }

    for (const name of DENY_ON) {
      const result = await roles.updateOne(
        { name },
        { $set: { [PERMISSION_PATH]: false } },
      );
      console.log(
        `[grant-template-filling] ${name}: matched=${result.matchedCount} modified=${result.modifiedCount} -> ${PERMISSION_PATH}=false`,
      );
    }

    const verify = await roles
      .find({ name: { $in: [...GRANT_TO, ...DENY_ON] } })
      .project({ name: 1, [PERMISSION_PATH]: 1 })
      .toArray();
    for (const r of verify) {
      const value = r?.permissions?.TOOLS?.TEMPLATE_FILLING;
      console.log(`[grant-template-filling] VERIFY ${r.name} = ${String(value)}`);
    }
  } finally {
    await mongoose.disconnect();
  }
}

main().catch((error) => {
  console.error(`[grant-template-filling] FAILED: ${error.message}`);
  process.exit(1);
});
