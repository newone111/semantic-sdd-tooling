const mongoose = require('mongoose');

async function main() {
  const uri = process.env.MONGO_URI || 'mongodb://localhost:27017/arish';
  await mongoose.connect(uri);
  console.log('Connected to MongoDB');

  const db = mongoose.connection.db;
  const collection = db.collection('systemmodelsettings');

  const docs = await collection.find({ provider_id: { $exists: false } }).toArray();
  console.log(`Found ${docs.length} docs missing provider_id`);

  let updated = 0;
  let skipped = 0;

  for (const doc of docs) {
    if (!doc.model_id) {
      console.log(`  SKIP ${doc.setting_id}: no model_id`);
      skipped++;
      continue;
    }

    const model = await db.collection('llmmodels').findOne({ model_id: doc.model_id });
    if (model && model.provider_id) {
      await collection.updateOne(
        { _id: doc._id },
        { $set: { provider_id: model.provider_id } },
      );
      console.log(`  OK ${doc.setting_id}: model_id=${doc.model_id} -> provider_id=${model.provider_id}`);
      updated++;
    } else {
      console.log(`  SKIP ${doc.setting_id}: no LLMModel found for model_id=${doc.model_id}`);
      skipped++;
    }
  }

  console.log(`\nDone: ${updated} updated, ${skipped} skipped`);
  await mongoose.disconnect();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
