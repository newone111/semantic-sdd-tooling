#!/usr/bin/env node
/**
 * Seed script for the bifrost-seed init container.
 * Self-contained: no module-aliases, no LLMProvider model imports.
 * Reads env: MONGO_URI, API_KEY_ENCRYPTION_KEY, BIFROST_URL.
 */

const crypto = require('crypto');
const mongoose = require('mongoose');

const ENC_KEY = Buffer.from(process.env.API_KEY_ENCRYPTION_KEY || '', 'base64');
const BIFROST_URL = (process.env.BIFROST_URL || 'http://arish-bifrost:8080').replace(/\/$/, '');
const BIFROST_ADMIN_USERNAME = process.env.BIFROST_ADMIN_USERNAME;
const BIFROST_ADMIN_PASSWORD = process.env.BIFROST_ADMIN_PASSWORD;

function getHeaders() {
  const headers = { 'Content-Type': 'application/json' };
  if (BIFROST_ADMIN_USERNAME && BIFROST_ADMIN_PASSWORD) {
    headers['Authorization'] = 'Basic ' + Buffer.from(`${BIFROST_ADMIN_USERNAME}:${BIFROST_ADMIN_PASSWORD}`).toString('base64');
  }
  return headers;
}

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
  console.log('[seed] Connecting to MongoDB...');
  await mongoose.connect(process.env.MONGO_URI);
  const db = mongoose.connection.db;

  const providers = await db.collection('llmproviders').find({ is_active: true }).toArray();
  console.log(`[seed] Found ${providers.length} active providers`);

  for (const p of providers) {
    const models = await db.collection('llmmodels').find({
      provider_id: p.provider_id,
      is_active: true,
    }).toArray();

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

    // Bifrost has a fixed set of "standard" provider types. For those, the URL is
    // built in. For non-standard types (lmstudio, modal-hebatron, ollama, xinference),
    // we send a custom_provider_config wrapping a base openai/google provider.
    const STANDARD_PROVIDER_TYPES = ['openai', 'google', 'anthropic', 'openrouter', 'grok', 'groq', 'cerebras', 'cohere', 'mistral', 'bedrock', 'vertex'];
    const isStandard = STANDARD_PROVIDER_TYPES.includes(p.provider_type);

    // Bifrost provider "name" is the type for standards, or the provider_id for customs.
    // Use provider_id for non-standard so we keep both lmstudio instances distinct.
    // For modal-hebatron: provider_type is 'openai' (standard), provider_id is 'modal-hebatron'.
    // We use the provider_id to disambiguate from a real openai provider.
    const providerName = isStandard && p.provider_id === p.provider_type ? p.provider_type : p.provider_id;

    // Key name: include provider_type so different providers with the same id don't clash.
    // e.g. groq-key-1 (groq/groq) and modal-hebatron-key-1 (modal-hebatron/openai) are different.
    const keyName = `${p.provider_id}-${p.provider_type}-key-1`;

    const body = {
      provider: providerName,
    };

    const needsCustomUrl = p.api_base_url && providerName !== p.provider_type;
    if (needsCustomUrl) {
      const baseProviderType = p.provider_type === 'google' ? 'google' : 'openai';
      body.custom_provider_config = {
        base_provider_type: baseProviderType,
        base_url: p.api_base_url,
      };
    } else if (!isStandard && !p.api_base_url) {
      console.error(`[seed] SKIP ${p.provider_id} (${p.provider_type}) no api_base_url for custom provider`);
      continue;
    }

    try {
      // Step 1: create provider
      const res = await fetch(`${BIFROST_URL}/api/providers`, {
        method: 'POST',
        headers: getHeaders(),
        body: JSON.stringify(body),
      });
      const text = await res.text();
      if (!res.ok && res.status !== 409) {
        // 409 = already exists, treat as success
        console.error(`[seed] FAIL ${p.provider_id} provider create status=${res.status} body=${text.slice(0, 200)}`);
        continue;
      }

      // Step 2: add keys (separate endpoint, POST /api/providers/{name}/keys)
      if (apiKey) {
        const keyRes = await fetch(`${BIFROST_URL}/api/providers/${encodeURIComponent(providerName)}/keys`, {
          method: 'POST',
          headers: getHeaders(),
          body: JSON.stringify({
            name: keyName,
            key_id: keyName,
            value: apiKey,
            models: ['*'],
            weight: 1,
            enabled: true,
            use_for_batch_api: false,
          }),
        });
        const keyText = await keyRes.text();
        if (keyRes.ok) {
          console.log(`[seed] OK  ${p.provider_id} (${p.provider_type}) models=${models.length} provider+key`);
        } else if (keyText.includes('unsupported provider')) {
          // Bifrost rejects this provider type for key creation. Skip gracefully.
          console.log(`[seed] OK  ${p.provider_id} (${p.provider_type}) models=${models.length} (Bifrost: unsupported, key skipped)`);
        } else {
          console.error(`[seed] FAIL ${p.provider_id} key add status=${keyRes.status} body=${keyText.slice(0, 200)}`);
        }
      } else {
        console.log(`[seed] OK  ${p.provider_id} (${p.provider_type}) models=${models.length} (local, no key)`);
      }
    } catch (e) {
      console.error(`[seed] FAIL ${p.provider_id} ${e.message}`);
    }
  }

  // Step 3: sync all registered providers into the LibreChat VK's provider_configs
  // so every provider (current + future) is authorized for the LibreChat Virtual Key.
  console.log('[seed] Syncing VK provider configs...');
  const VK_NAME = 'vk-librechat';
  try {
    // 3a: find the LibreChat VK
    const vkListRes = await fetch(`${BIFROST_URL}/api/governance/virtual-keys`, {
      headers: getHeaders(),
    });
    if (!vkListRes.ok) {
      const txt = await vkListRes.text();
      console.error(`[seed] FAIL listing VKs: status=${vkListRes.status} body=${txt.slice(0, 200)}`);
    } else {
      const vkData = await vkListRes.json();
      const libreVK = (vkData.virtual_keys || []).find(v => v.name === VK_NAME);
      if (!libreVK) {
        console.error(`[seed] FAIL ${VK_NAME} not found`);
      } else {
        // 3b: get all registered Bifrost providers (via governance API returns provider_configs)
        const provRes = await fetch(`${BIFROST_URL}/api/providers`, {
          headers: getHeaders(),
        });
        const providerNames = [];
        if (provRes.ok) {
          const provData = await provRes.json();
          for (const p of (provData.providers || [])) {
            if (p.name) providerNames.push(p.name);
          }
        }
        // Fallback: use the seed provider list
        if (providerNames.length === 0) {
          for (const p of providers) {
            const isStandard = ['openai','google','anthropic','openrouter','grok','groq','cerebras','cohere','mistral','bedrock','vertex'].includes(p.provider_type);
            providerNames.push(isStandard && p.provider_id === p.provider_type ? p.provider_type : p.provider_id);
          }
        }
        // Deduplicate
        const uniqueProviders = [...new Set(providerNames)].sort();
        console.log(`[seed] Syncing ${uniqueProviders.length} providers to ${VK_NAME}: ${uniqueProviders.join(', ')}`);

        // 3c: build provider configs — each with ["*"] allowed_models so new models work automatically
        const providerConfigs = uniqueProviders.map(provider => ({
          provider,
          weight: 1,
          allow_all_keys: true,
          allowed_models: ['*'],
          blacklisted_models: [],
        }));

        // 3d: update the VK
        const updateRes = await fetch(`${BIFROST_URL}/api/governance/virtual-keys/${libreVK.id}`, {
          method: 'PUT',
          headers: getHeaders(),
          body: JSON.stringify({
            name: VK_NAME,
            description: libreVK.description || 'LibreChat AI chat UI (all providers)',
            provider_configs: providerConfigs,
            is_active: true,
          }),
        });
        if (updateRes.ok) {
          console.log(`[seed] OK  VK ${VK_NAME} updated with ${uniqueProviders.length} providers`);
        } else {
          const txt = await updateRes.text();
          console.error(`[seed] FAIL VK update: status=${updateRes.status} body=${txt.slice(0, 300)}`);
        }
      }
    }
  } catch (e) {
    console.error(`[seed] FAIL VK sync: ${e.message}`);
  }

  await mongoose.disconnect();
  console.log('[seed] Done.');
}

main().catch(e => { console.error(e); process.exit(1); });
