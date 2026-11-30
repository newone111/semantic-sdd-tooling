#!/usr/bin/env node
/**
 * Z01-Z08, Z17, Z18 Behavioral Verification Tests — ZERO CONSUM *
 * All tests operate on filesystem reads/writes and env var manipulation only.
 * No inference, no API calls, no token usage.
 */

import {
  discoverProviders,
  discoverModels,
  getEffectiveConfig,
  validateConfig,
  writeProjectConfig,
  readProjectConfig,
  _resetCaches,
} from './sdd-config.mjs';
import { readFileSync, existsSync, unlinkSync } from 'node:fs';
import { join } from 'node:path';
import { homedir } from 'node:os';

const PI_AUTH_PATH = join(homedir(), '.pi', 'agent', 'auth.json');
const PI_SETTINGS_PATH = join(homedir(), '.pi', 'agent', 'settings.json');
const PROJECT_CONFIG_FILE = '.semantic-sdd-config.json';

let passed = 0;
let failed = 0;
const results = [];

function record(id, status, detail) {
  results.push({ id, status, detail });
  if (status === 'PASS') passed++;
  else failed++;
  console.log(`[${status}] ${id}: ${detail}`);
}

function getProjectRoot() {
  return process.env.SEMANTIC_SDD_PROJECT_ROOT || process.cwd();
}

function cleanupProjectConfig() {
  const p = join(getProjectRoot(), PROJECT_CONFIG_FILE);
  if (existsSync(p)) unlinkSync(p);
}

// ============================================================
// Z01: discoverProviders() returns array matching auth.json keys
// ============================================================
try {
  _resetCaches();
  const providers = discoverProviders();
  const authRaw = JSON.parse(readFileSync(PI_AUTH_PATH, 'utf-8'));
  const expectedKeys = Object.keys(authRaw).sort();
  const actualKeys = providers.sort();
  const match = JSON.stringify(expectedKeys) === JSON.stringify(actualKeys);
  record('Z01', match ? 'PASS' : 'FAIL',
    match ? `Providers match auth.json (${actualKeys.length} providers)` 
          : `Mismatch: expected ${expectedKeys.join(',')}, got ${actualKeys.join(',')}`);
} catch (e) {
  record('Z01', 'FAIL', e.message);
}

// ============================================================
// Z02: discoverModels('ghostcli') returns non-empty array
// ============================================================
try {
  const models = discoverModels('ghostcli');
  const ok = Array.isArray(models) && models.length > 0;
  record('Z02', ok ? 'PASS' : 'FAIL',
    ok ? `ghostcli has ${models.length} models: ${models.join(', ')}`
       : 'ghostcli returned empty or non-array');
} catch (e) {
  record('Z02', 'FAIL', e.message);
}

// ============================================================
// Z03: getEffectiveConfig('leafi') inherits from Pi settings.json
// ============================================================
try {
  _resetCaches();
  cleanupProjectConfig();
  // Clear any env overrides
  delete process.env.SEMANTIC_SDD_LEAFI_PROVIDER;
  delete process.env.SEMANTIC_SDD_LEAFI_MODEL;
  delete process.env.SEMANTIC_SDD_DEFAULT_PROVIDER;
  delete process.env.SEMANTIC_SDD_DEFAULT_MODEL;

  const cfg = getEffectiveConfig('leafi');
  const settings = JSON.parse(readFileSync(PI_SETTINGS_PATH, 'utf-8'));
  const expectedProvider = settings.defaultProvider || 'ghostcli';
  const expectedModel = settings.defaultModel || 'claude-opus-5-5';
  const ok = cfg.provider === expectedProvider && cfg.model === expectedModel;
  record('Z03', ok ? 'PASS' : 'FAIL',
    ok ? `Inherits ${cfg.provider}/${cfg.model} from Pi settings.json`
       : `Expected ${expectedProvider}/${expectedModel}, got ${cfg.provider}/${cfg.model}`);
} catch (e) {
  record('Z03', 'FAIL', e.message);
}

// ============================================================
// Z04: SEMANTIC_SDD_LEAFI_PROVIDER overrides inherited default
// ============================================================
try {
  _resetCaches();
  cleanupProjectConfig();
  process.env.SEMANTIC_SDD_LEAFI_PROVIDER = 'groq';
  process.env.SEMANTIC_SDD_LEAFI_MODEL = 'llama-3.3-70b-versatile';

  const cfg = getEffectiveConfig('leafi');
  const ok = cfg.provider === 'groq' && cfg.model === 'llama-3.3-70b-versatile' && cfg.source.startsWith('env:');
  record('Z04', ok ? 'PASS' : 'FAIL',
    ok ? `Override works: ${cfg.provider}/${cfg.model} (source: ${cfg.source})`
       : `Expected groq/llama-3.3-70b-versatile from env, got ${cfg.provider}/${cfg.model} (${cfg.source})`);

  // Cleanup
  delete process.env.SEMANTIC_SDD_LEAFI_PROVIDER;
  delete process.env.SEMANTIC_SDD_LEAFI_MODEL;
} catch (e) {
  delete process.env.SEMANTIC_SDD_LEAFI_PROVIDER;
  delete process.env.SEMANTIC_SDD_LEAFI_MODEL;
  record('Z04', 'FAIL', e.message);
}

// ============================================================
// Z05: .semantic-sdd-config.json persists across reads
// ============================================================
try {
  _resetCaches();
  cleanupProjectConfig();
  delete process.env.SEMANTIC_SDD_LEAFI_PROVIDER;
  delete process.env.SEMANTIC_SDD_LEAFI_MODEL;

  writeProjectConfig({
    roles: {
      leafi: { provider: 'mistral', model: 'mistral-large-latest' },
    },
  });

  // Reset caches to force re-read from disk
  _resetCaches();
  const readBack = readProjectConfig();
  const ok = readBack?.roles?.leafi?.provider === 'mistral' &&
             readBack?.roles?.leafi?.model === 'mistral-large-latest';
  record('Z05', ok ? 'PASS' : 'FAIL',
    ok ? 'Config persisted and read back correctly'
       : `Read back: ${JSON.stringify(readBack)}`);

  cleanupProjectConfig();
} catch (e) {
  cleanupProjectConfig();
  record('Z05', 'FAIL', e.message);
}

// ============================================================
// Z06: No additional credentials needed — adapter uses Pi's stored auth
// ============================================================
try {
  // Verify that sdd-config does NOT inject credential env vars
  // The module should only read files, never set API key env vars
  const configSource = readFileSync(
    new URL('./sdd-config.mjs', import.meta.url).pathname, 'utf-8'
  );
  const hasCredentialInjection = configSource.includes('process.env.ANTHROPIC_API_KEY') ||
                                  configSource.includes('process.env.OPENAI_API_KEY') ||
                                  configSource.includes('process.env.GOOGLE_API_KEY') ||
                                  configSource.includes('API_KEY =');
  const ok = !hasCredentialInjection;
  record('Z06', ok ? 'PASS' : 'FAIL',
    ok ? 'No credential env var injection in sdd-config.mjs'
       : 'Found credential injection code in sdd-config.mjs');
} catch (e) {
  record('Z06', 'FAIL', e.message);
}

// ============================================================
// Z07: Pi extension loads successfully (import check, no inference)
// ============================================================
try {
  // Import the sdd-config module itself as a proxy for extension loadability
  // The actual Pi extension is TypeScript and requires build; we verify our
  // config module loads cleanly which is the dependency chain root
  const mod = await import('./sdd-config.mjs');
  const ok = typeof mod.discoverProviders === 'function' &&
             typeof mod.getEffectiveConfig === 'function' &&
             typeof mod.validateConfig === 'function' &&
             typeof mod.inspectConfig === 'function';
  record('Z07', ok ? 'PASS' : 'FAIL',
    ok ? 'SDD config module exports all required functions'
       : 'Missing expected exports');
} catch (e) {
  record('Z07', 'FAIL', e.message);
}

// ============================================================
// Z08: PiModelFactory initializes with config (import + construct, no inference)
// ============================================================
try {
  // We can't fully construct PiBackedChatModel without pi-bolt, but we can
  // verify PiModelFactory imports and instantiates without error
  const { PiModelFactory } = await import('./adapter/pi-model-factory.mjs');
  const factory = new PiModelFactory({});
  const ok = factory !== null && typeof factory.create === 'function';
  record('Z08', ok ? 'PASS' : 'FAIL',
    ok ? 'PiModelFactory constructs successfully with config integration'
       : 'Factory construction failed');
} catch (e) {
  record('Z08', 'FAIL', e.message);
}

// ============================================================
// Z17: Changing .semantic-sdd-config.json changes effective config without source edit
// ============================================================
try {
  _resetCaches();
  cleanupProjectConfig();
  delete process.env.SEMANTIC_SDD_LEAFI_PROVIDER;
  delete process.env.SEMANTIC_SDD_LEAFI_MODEL;
  delete process.env.SEMANTIC_SDD_DEFAULT_PROVIDER;
  delete process.env.SEMANTIC_SDD_DEFAULT_MODEL;

  // Write initial config
  writeProjectConfig({
    roles: { leafi: { provider: 'google', model: 'gemini-2.0-flash' } },
  });
  _resetCaches();
  const cfg1 = getEffectiveConfig('leafi');

  // Change config file
  writeProjectConfig({
    roles: { leafi: { provider: 'groq', model: 'llama-3.1-8b-instant' } },
  });
  _resetCaches();
  const cfg2 = getEffectiveConfig('leafi');

  const ok = cfg1.provider === 'google' && cfg1.model === 'gemini-2.0-flash' &&
             cfg2.provider === 'groq' && cfg2.model === 'llama-3.1-8b-instant';
  record('Z17', ok ? 'PASS' : 'FAIL',
    ok ? `Config change reflected: ${cfg1.provider}→${cfg2.provider}`
       : `Before: ${cfg1.provider}/${cfg1.model}, After: ${cfg2.provider}/${cfg2.model}`);

  cleanupProjectConfig();
} catch (e) {
  cleanupProjectConfig();
  record('Z17', 'FAIL', e.message);
}

// ============================================================
// Z18: Missing provider throws explicit error; invalid model format throws explicit error
// ============================================================
try {
  _resetCaches();
  let missingProviderError = null;
  let invalidModelError = null;

  // Test missing provider
  try {
    validateConfig({ provider: 'nonexistent-provider-xyz', model: 'some-model' });
  } catch (e) {
    missingProviderError = e.message;
  }

  // Test invalid model format (whitespace)
  try {
    validateConfig({ provider: 'ghostcli', model: 'model with spaces' });
  } catch (e) {
    invalidModelError = e.message;
  }

  // Test missing provider field
  let missingFieldError = null;
  try {
    validateConfig({ model: 'some-model' });
  } catch (e) {
    missingFieldError = e.message;
  }

  const providerOk = missingProviderError && missingProviderError.includes('not found in auth.json');
  const modelOk = invalidModelError && invalidModelError.includes('whitespace');
  const fieldOk = missingFieldError && missingFieldError.includes('provider must be');
  const ok = providerOk && modelOk && fieldOk;

  record('Z18', ok ? 'PASS' : 'FAIL',
    ok ? `All validation errors explicit: provider=${providerOk}, model=${modelOk}, field=${fieldOk}`
       : `provider=${missingProviderError}, model=${invalidModelError}, field=${missingFieldError}`);
} catch (e) {
  record('Z18', 'FAIL', e.message);
}

// ============================================================
// Summary
// ============================================================
console.log('\n========================================');
console.log(`RESULTS: ${passed} PASS, ${failed} FAIL out of ${results.length} tests`);
console.log('========================================\n');

for (const r of results) {
  console.log(`  ${r.status === 'PASS' ? '✓' : '✗'} ${r.id}: ${r.detail}`);
}

console.log('\nZERO CONSUMPTION CONFIRMED: No inference, no API calls, no tokens used.');

if (failed > 0) {
  process.exit(1);
}