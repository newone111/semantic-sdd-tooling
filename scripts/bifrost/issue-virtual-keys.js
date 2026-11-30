#!/usr/bin/env node
/**
 * Issue Bifrost virtual keys for the 4 LLM callers.
 * Each key is scoped to specific providers with allowed_models lists
 * sourced from MongoDB llmmodels collection.
 *
 * Usage:
 *   MONGO_URI=... API_KEY_ENCRYPTION_KEY=... BIFROST_URL=http://bifrost:8080 node scripts/bifrost/issue-virtual-keys.js
 *
 * Writes output to .env-format lines on stdout (append to your .env).
 */

const BIFROST_URL = (process.env.BIFROST_URL || 'http://bifrost:8080').replace(/\/$/, '');

const VIRTUAL_KEYS = [
  {
    name: 'vk-librechat',
    description: 'LibreChat AI chat UI (all providers)',
    providers: ['groq', 'openrouter', 'cerebras', 'modal-hebatron', 'Modal-Dictalm-24b-Thinking', 'Modal-Hebatron-q3'],
  },
  {
    name: 'vk-bomboq-vlm',
    description: 'BOM/BOQ VLM worker (vision-capable providers)',
    providers: ['openrouter', 'modal-hebatron'],
  },
  {
    name: 'vk-formfilling',
    description: 'Form filling agent (all providers)',
    providers: ['groq', 'openrouter', 'cerebras', 'modal-hebatron', 'Modal-Dictalm-24b-Thinking', 'Modal-Hebatron-q3'],
  },
  {
    name: 'vk-ragapi',
    description: 'RAG API embeddings (openai-compatible)',
    providers: ['openrouter'],
  },
];

async function main() {
  const mongoose = require(require('path').join(__dirname, '..', '..', 'node_modules', 'mongoose'));
  await mongoose.connect(process.env.MONGO_URI, { dbName: 'LibreChat' });
  const db = mongoose.connection.db;

  // Load all active models for the relevant providers
  const allModels = await db.collection('llmmodels').find({ is_active: true }).toArray();
  const providers = await db.collection('llmproviders').find({ is_active: true }).toArray();
  const providerTypeByProviderId = {};
  for (const p of providers) providerTypeByProviderId[p.provider_id] = p.provider_type;

  // Bifrost uses the model_name field (with slashes) as the canonical name.
  // model_id is LibreChat's internal format (with underscores). For openrouter
  // and similar aggregators, model_name is `provider/model-family` (e.g.
  // `anthropic/claude-3-haiku`) which matches Bifrost's catalog exactly.
  const modelsByProviderId = {};
  for (const m of allModels) {
    if (!modelsByProviderId[m.provider_id]) modelsByProviderId[m.provider_id] = [];
    modelsByProviderId[m.provider_id].push(m.model_name);
  }
  // Models grouped by provider_type (for standard Bifrost names like 'groq', 'openrouter').
  const modelsByProviderType = {};
  for (const m of allModels) {
    const type = providerTypeByProviderId[m.provider_id];
    if (!type) continue;
    if (!modelsByProviderType[type]) modelsByProviderType[type] = [];
    modelsByProviderType[type].push(m.model_name);
  }
  console.log(`[vk] Loaded ${allModels.length} models from Mongo`);

  for (const vk of VIRTUAL_KEYS) {
    // For each provider in the VK, get its allowed models.
    // If provider is 'groq' (standard), look up by provider_type.
    // If provider is 'modal-hebatron' (custom), look up by provider_id.
    // Translate Mongo model_id to Bifrost canonical model name by stripping
    // the leading provider_type_ or provider_id_ prefix and keeping the rest.
    const STANDARD_PROVIDER_TYPES = ['openai', 'google', 'anthropic', 'openrouter', 'grok', 'groq', 'cerebras', 'cohere', 'mistral', 'bedrock', 'vertex'];
    // Built-in canonical models for standard Bifrost providers whose Mongo entries
    // are sparse. These match the models Bifrost's catalog ships with.
    const BIFROST_BUILTIN_MODELS = {
      openai: ['gpt-4o', 'gpt-4o-mini', 'gpt-4-turbo', 'gpt-3.5-turbo', 'o1-preview', 'o1-mini', 'o3-mini', 'o4-mini'],
      google: ['gemini-2.5-pro', 'gemini-2.5-flash', 'gemini-2.0-flash', 'gemini-1.5-pro', 'gemini-1.5-flash'],
    };
    const providerConfigs = [];
    for (const provider of vk.providers) {
      // Look up Mongo models for this provider (by provider_id or provider_type)
      let rawModels;
      if (BIFROST_BUILTIN_MODELS[provider]) {
        rawModels = BIFROST_BUILTIN_MODELS[provider];
      } else if (STANDARD_PROVIDER_TYPES.includes(provider)) {
        rawModels = modelsByProviderType[provider] || [];
      } else {
        rawModels = modelsByProviderId[provider] || [];
      }
      // Strip the leading prefix: groq_xxx -> xxx or provider/model -> model
      // Then convert underscores to dots: llama-3_1-8b-instant -> llama-3.1-8b-instant
      // (Bifrost's API uses dots, LibreChat's Mongo uses underscores for imports.)
      const underscorePrefix = provider + '_';
      const slashPrefix = provider + '/';
      const allowedModels = rawModels.map(m => {
        let stripped = m;
        if (m.startsWith(slashPrefix)) {
          // Bifrost canonical format: provider/model-name -> model-name
          stripped = m.slice(slashPrefix.length);
        } else if (m.startsWith(underscorePrefix)) {
          // LibreChat internal format: provider_model-name -> model-name
          stripped = m.slice(underscorePrefix.length);
        }
        return stripped.replace(/_/g, '.');
      });
      if (allowedModels.length === 0) {
        console.log(`[vk] warn  ${vk.name} provider=${provider} has 0 models, skipping`);
        continue;
      }
      // Dedupe (some Mongo entries repeat the same model_name)
      const uniqueModels = [...new Set(allowedModels)];
      providerConfigs.push({
        provider,
        weight: 1,
        allowed_models: uniqueModels,
        // Allow all provider keys for this provider. Without this, Bifrost's
        // default behavior is to use no keys at all (allow_all_keys: false, keys: [])
        // which causes "no keys found" errors.
        key_ids: ['*'],
      });
    }
    if (providerConfigs.length === 0) {
      console.error(`[vk] FAIL ${vk.name} no valid providers`);
      continue;
    }
    const body = {
      name: vk.name,
      description: vk.description,
      provider_configs: providerConfigs,
    };
    const res = await fetch(`${BIFROST_URL}/api/governance/virtual-keys`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const text = await res.text();
    if (res.ok) {
      const data = JSON.parse(text);
      const envName = 'BIFROST_VK_' + vk.name.replace('vk-', '').toUpperCase().replace(/-/g, '_');
      console.log(`[vk] OK  ${vk.name} = ${data.virtual_key.value}`);
      console.log(`${envName}=${data.virtual_key.value}`);
    } else {
      console.error(`[vk] FAIL ${vk.name} status=${res.status} body=${text.slice(0, 300)}`);
    }
  }

  await mongoose.disconnect();
}

main().catch(e => { console.error(e); process.exit(1); });
