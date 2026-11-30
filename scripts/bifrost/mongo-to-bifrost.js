#!/usr/bin/env node
/**
 * Bifrost provider seed script.
 *
 * Reads LLMProvider + LLMModel rows from MongoDB and POSTs them to Bifrost's
 * admin API so the gateway has the same provider+model config as the app.
 *
 * Usage:
 *   node scripts/bifrost/mongo-to-bifrost.js [--dry-run] [--bifrost-url=http://bifrost:8080]
 *
 * Reads:
 *   MONGO_URI from env
 *   API_KEY_ENCRYPTION_KEY from env (for decrypting stored keys)
 *   BIFROST_URL from --bifrost-url or env (default: http://bifrost:8080)
 */

const path = require('path');
const fs = require('fs');
const crypto = require('crypto');

const projectRoot = path.resolve(__dirname, '..', '..');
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
const urlArg = args.find(a => a.startsWith('--bifrost-url='));
const BIFROST_URL = (urlArg ? urlArg.split('=')[1] : process.env.BIFROST_URL) || 'http://bifrost:8080';

const mongoose = require(path.join(projectRoot, 'node_modules', 'mongoose'));

const ENC_KEY_RAW = process.env.API_KEY_ENCRYPTION_KEY || '';
const ENC_KEY = Buffer.from(ENC_KEY_RAW, 'base64');

function decrypt(encrypted) {
  if (!encrypted) return null;
  const parts = encrypted.split(':');
  if (parts.length !== 3) throw new Error('Bad encrypted format');
  const iv = Buffer.from(parts[0], 'base64');
  const tag = Buffer.from(parts[1], 'base64');
  const ct = Buffer.from(parts[2], 'base64');
  const decipher = crypto.createDecipheriv('aes-256-gcm', ENC_KEY, iv);
  decipher.setAuthTag(tag);
  return Buffer.concat([decipher.update(ct), decipher.final()]).toString('utf8');
}

async function main() {
  if (!process.env.MONGO_URI) throw new Error('MONGO_URI not set');
  if (!process.env.API_KEY_ENCRYPTION_KEY) throw new Error('API_KEY_ENCRYPTION_KEY not set');

  await mongoose.connect(process.env.MONGO_URI, { dbName: 'LibreChat' });
  const db = mongoose.connection.db;
  console.log(`[seed] Connected to MongoDB`);

  const providers = await db.collection('llmproviders').find({ is_active: true }).toArray();
  console.log(`[seed] Found ${providers.length} active providers`);

  for (const p of providers) {
    const models = await db.collection('llmmodels').find({
      provider_id: p.provider_id,
      is_active: true,
    }).toArray();
    // Use model_name (Bifrost canonical, e.g. "anthropic/claude-3-haiku") not model_id
    // (LibreChat internal, e.g. "openrouter_anthropic_claude-3-haiku").

    if (dryRun) {
      console.log(`[dry-run] ${p.provider_id} (${p.provider_type}) @ ${p.api_base_url} key=${p.api_key_encrypted ? 'yes' : 'no'} models=${models.length}`);
      continue;
    }

    const isLocal = ['ollama', 'lmstudio', 'xinference'].includes(p.provider_type);
    let apiKey = null;
    if (!isLocal && p.api_key_encrypted) {
      try {
        apiKey = decrypt(p.api_key_encrypted);
      } catch (e) {
        console.error(`[seed] decrypt failed for ${p.provider_id}: ${e.message}`);
        continue;
      }
    }

    const keys = [];
    if (apiKey) {
      keys.push({
        name: `${p.provider_id}-key-1`,
        value: apiKey,
        models: ['*'],
        weight: 1,
      });
    }

    const STANDARD_PROVIDER_TYPES = ['openai', 'google', 'anthropic', 'openrouter', 'grok', 'groq', 'cerebras', 'cohere', 'mistral', 'bedrock', 'vertex'];
    const isStandard = STANDARD_PROVIDER_TYPES.includes(p.provider_type);
    const providerName = isStandard ? p.provider_type : p.provider_id;

    const body = {
      provider: providerName,
      keys,
    };

    if (!isStandard && p.api_base_url) {
      const baseProviderType = p.provider_type === 'google' ? 'google' : 'openai';
      body.custom_provider_config = {
        base_provider_type: baseProviderType,
        base_url: p.api_base_url,
      };
    } else if (!isStandard && !p.api_base_url) {
      console.log(`[dry-run] SKIP ${p.provider_id} (${p.provider_type}) no api_base_url for custom provider`);
      continue;
    }

    if (dryRun) {
      console.log(`[dry-run] ${p.provider_id} (${p.provider_type}) @ ${p.api_base_url} key=${p.api_key_encrypted ? 'yes' : 'no'} models=${models.length}`);
      continue;
    }

    const isLocal = ['ollama', 'lmstudio', 'xinference'].includes(p.provider_type);
    let apiKey = null;
    if (!isLocal && p.api_key_encrypted) {
      try {
        apiKey = decrypt(p.api_key_encrypted);
      } catch (e) {
        console.error(`[seed] decrypt failed for ${p.provider_id}: ${e.message}`);
        continue;
      }
    }

    // Bifrost standard providers are: openai, google, anthropic, openrouter, grok, groq, cerebras, cohere, mistral, bedrock, vertex.
    // Others (lmstudio, modal-hebatron, ollama, xinference) need custom_provider_config with base_provider_type.
    // A standard type with a non-matching provider_id is also a custom provider
    // (e.g. modal-hebatron has provider_type: 'openai' but provider_id: 'modal-hebatron').
    const STANDARD_PROVIDER_TYPES = ['openai', 'google', 'anthropic', 'openrouter', 'grok', 'groq', 'cerebras', 'cohere', 'mistral', 'bedrock', 'vertex'];
    const isStandard = STANDARD_PROVIDER_TYPES.includes(p.provider_type) && p.provider_id === p.provider_type;
    const providerName = isStandard ? p.provider_type : p.provider_id;

    const body = { provider: providerName };

    if (!isStandard && p.api_base_url) {
      const baseProviderType = p.provider_type === 'google' ? 'google' : 'openai';
      body.custom_provider_config = {
        base_provider_type: baseProviderType,
        base_url: p.api_base_url,
      };
    } else if (!isStandard && !p.api_base_url) {
      console.log(`[seed] SKIP ${p.provider_id} (${p.provider_type}) no api_base_url for custom provider`);
      continue;
    }

    // Step 1: create provider (409 = already exists, treat as success)
    const res = await fetch(`${BIFROST_URL}/api/providers`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!res.ok && res.status !== 409) {
      const text = await res.text();
      console.error(`[seed] FAIL ${p.provider_id} provider create status=${res.status} body=${text.slice(0, 200)}`);
      continue;
    }

    // Step 2: add keys
    if (apiKey) {
      const keyRes = await fetch(`${BIFROST_URL}/api/providers/${encodeURIComponent(providerName)}/keys`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: `${p.provider_id}-key-1`,
          key_id: `${p.provider_id}-key-1`,
          value: apiKey,
          models: ['*'],
          weight: 1,
          enabled: true,
        }),
      });
      const keyText = await keyRes.text();
      if (keyRes.ok) {
        console.log(`[seed] OK  ${p.provider_id} (${p.provider_type}) models=${models.length} provider+key`);
      } else {
        console.error(`[seed] FAIL ${p.provider_id} key add status=${keyRes.status} body=${keyText.slice(0, 200)}`);
      }
    } else {
      console.log(`[seed] OK  ${p.provider_id} (${p.provider_type}) models=${models.length} (local, no key)`);
    }
  }

  await mongoose.disconnect();
  console.log(`[seed] Done.`);
}

main().catch(e => { console.error(e); process.exit(1); });
