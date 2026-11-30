/**
 * SPEC 2.6 v21 TODO-8 — Drop Mongo Tenancy Collections
 *
 * Removes vestigial Mongo collections: tenants, tenantmemberships, workspaces.
 * Authority is PostgreSQL exclusively per SPEC v21 decisions.
 *
 * Usage: node scripts/migrations/drop-mongo-tenancy-collections.js
 */
const mongoose = require('mongoose');
const { logger } = require('@librechat/data-schemas');

const MONGO_URI = process.env.MONGO_URI || process.env.DATABASE_URL;

async function main() {
  if (!MONGO_URI) {
    logger.error('[DropMongoTenancy] Missing MONGO_URI environment variable');
    process.exit(1);
  }

  await mongoose.connect(MONGO_URI);
  logger.info('[DropMongoTenancy] Connected to MongoDB');

  const collections = ['tenants', 'tenantmemberships', 'workspaces'];
  const db = mongoose.connection.db;

  for (const collectionName of collections) {
    try {
      const exists = await db.listCollections({ name: collectionName }).hasNext();
      if (exists) {
        await db.dropCollection(collectionName);
        logger.info(`[DropMongoTenancy] Dropped collection: ${collectionName}`);
      } else {
        logger.info(`[DropMongoTenancy] Collection already absent: ${collectionName}`);
      }
    } catch (err) {
      logger.error(`[DropMongoTenancy] Failed to drop ${collectionName}:`, err.message);
      throw err;
    }
  }

  logger.info('[DropMongoTenancy] All tenancy collections dropped successfully');
  await mongoose.disconnect();
  logger.info('[DropMongoTenancy] Disconnected from MongoDB');
}

main().catch((err) => {
  logger.error('[DropMongoTenancy] Migration failed:', err);
  process.exit(1);
});
