#!/usr/bin/env node
/**
 * Migrate mangled llmmodels + systemmodelsettings entries to canonical names.
 *
 * Fixes the recurring bug where Modal/Ollama-style model names land with:
 *   model_id:  openai__model_Qwen3_6-27B-Q4_K_M_gguf   (providerType prefix, mangled)
 *   model_name: /model/Qwen3.6-27B-Q4_K_M.gguf          (upstream path prefix kept)
 *
 * Rewrites both collections to canonical form:
 *   model_name: Qwen3.6-27B-Q4_K_M.gguf
 *   model_id:   <provider_id>_Qwen3_6-27B-Q4_K_M_gguf
 *
 * Idempotent: skips entries that are already canonical.
 *
 * Usage: node scripts/migrate-fix-model-names.js [--dry-run]
 */

const path = require('path');
const fs = require('fs');
const crypto = require('crypto');

const projectRoot = path.resolve(__dirname, '..');
const envPath = path.join(projectRoot, '.env');
if (fs.existsSync(envPath)) {
  const envContent = fs.readFileSync(envPath, 'utf8');
  for (const line of envContent.split('\n')) {
    const m = line.match(/^([A-Z0-9_]+)=(.*)$/);
    if (m && !process.env[m[1]]) {
      process.env[m[1]] = m[2].replace(/^["']|["']$/g, '');
    }
  }
}

const args = process.argv.slice(2);
const dryRun = args.includes('--dry-run');

const mongoose = require(path.join(projectRoot, 'node_modules', 'mongoose'));

function canonicalModelName(rawName) {
  let name = String(rawName || '').trim();
  name = name.replace(/^\/+model\/?/i, '');
  name = name.replace(/^\/+/, '');
  return name;
}

function librechatModelId(providerId, rawName) {
  return `${providerId}_${canonicalModelName(rawName)}`.replace(/[^a-zA-Z0-9_-]/g, '_');
}

async function main() {
  if (!process.env.MONGO_URI) throw new Error('MONGO_URI not set');
  await mongoose.connect(process.env.MONGO_URI, { dbName: 'LibreChat' });
  const db = mongoose.connection.db;
  console.log(`[migrate] Connected (dry-run: ${dryRun})`);

  // 1. Fix llmmodels
  const models = await db.collection('llmmodels').find({}).toArray();
  let modelFixes = 0;
  for (const m of models) {
    const isMangled =
      m.model_id && m.model_id !== librechatModelId(m.provider_id, m.model_name) &&
      (String(m.model_id).includes('__model_') ||
       String(m.model_name || '').match(/^\/+/));
    if (!isMangled) continue;

    const newId = librechatModelId(m.provider_id, m.model_name);
    const newName = canonicalModelName(m.model_name);
    if (dryRun) {
      console.log(`[dry] llmmodels ${m.provider_id}: ${m.model_id} → ${newId} | ${m.model_name} → ${newName}`);
      modelFixes++;
      continue;
    }
    await db.collection('llmmodels').updateOne(
      { _id: m._id },
      { $set: { model_id: newId, model_name: newName, display_name: newName } },
    );
    modelFixes++;
  }
  console.log(`[migrate] llmmodels fixed: ${modelFixes}`);

  // 2. Fix systemmodelsettings referencing old ids
  const settings = await db.collection('systemmodelsettings').find({}).toArray();
  let settingFixes = 0;
  for (const s of settings) {
    if (!s.model_id || !s.provider_id) continue;
    const isMangled =
      String(s.model_id).includes('__model_') || String(s.model_id).match(/^\/+/);
    if (!isMangled) continue;

    // Find the canonical model from llmmodels for this provider.
    // The mangled setting id (e.g. openai__model_Qwen3_6-27B-Q4_K_M_gguf)
    // contains the canonical name with punctuation replaced by '_'.
    // NOTE: setting.model_id must equal llmmodels.model_id (the lookup key used
    // by getTaskModel). The Bifrost `provider/model` form is derived at routing
    // time by taskModelResolver.normalizeTaskModelName.
    const providerModels = await db
      .collection('llmmodels')
      .find({ provider_id: s.provider_id })
      .toArray();
    const mangledStem = canonicalModelName(s.model_id).replace(/[^a-zA-Z0-9_-]/g, '_');
    const matched = providerModels.find((m) => {
      const mStem = String(m.model_name || '').replace(/[^a-zA-Z0-9_-]/g, '_');
      return mStem === mangledStem || mangledStem.includes(mStem);
    });
    const canonical = matched ? matched.model_id : librechatModelId(s.provider_id, s.model_id);

    if (dryRun) {
      console.log(`[dry] systemmodelsettings ${s.task_type}: ${s.model_id} → ${canonical}`);
      settingFixes++;
      continue;
    }
    await db.collection('systemmodelsettings').updateOne(
      { _id: s._id },
      { $set: { model_id: canonical } },
    );
    settingFixes++;
  }
  console.log(`[migrate] systemmodelsettings fixed: ${settingFixes}`);

  await mongoose.disconnect();
  console.log('[migrate] Done.');
}

main().catch((e) => { console.error(e); process.exit(1); });
