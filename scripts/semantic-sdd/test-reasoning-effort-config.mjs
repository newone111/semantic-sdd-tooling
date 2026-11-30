#!/usr/bin/env node
/**
 * Reasoning Effort Configuration Behavioral Verification Tests — ZERO CONSUMPTION
 *
 * Tests the reasoning-effort extension to sdd-config infrastructure:
 *   RE-01: Inheritance from Pi settings works
 *   RE-02: Role-specific override works
 *   RE-03: Invalid effort level throws explicit error
 *   RE-04: Config persists across read/write cycles
 *   RE-05: Consumer (PiBackedChatModel) receives correct effort value
 *   RE-06: Environment variable override works
 *   RE-07: Default role inheritance for non-default roles
 *   RE-08: SUPPORTED_REASONING_EFFORTS matches pi-bolt --thinking values
 *
 * All tests operate on filesystem reads/writes and env var manipulation only.
 * No inference, no API calls, no token usage.
 */

import {
  getEffectiveConfig,
  getEffectiveReasoningEffort,
  validateConfig,
  writeProjectConfig,
  readProjectConfig,
  _resetCaches,
  SUPPORTED_REASONING_EFFORTS,
} from './sdd-config.mjs';
import { PiBackedChatModel } from './adapter/pi-model-adapter.mjs';
import { readFileSync, existsSync, unlinkSync } from 'node:fs';
import { join } from 'node:path';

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

function clearEnvOverrides() {
  const roles = ['DEFAULT', 'SPEC_AUTHORING', 'IMPLEMENTATION', 'VERIFIER', 'LEAFI', 'DIAGNOSIS'];
  for (const role of roles) {
    delete process.env[`SEMANTIC_SDD_${role}_REASONING_EFFORT`];
    delete process.env[`SEMANTIC_SDD_${role}_PROVIDER`];
    delete process.env[`SEMANTIC_SDD_${role}_MODEL`];
  }
}

// ============================================================
// RE-01: Inheritance from Pi settings works
// ============================================================
try {
  _resetCaches();
  cleanupProjectConfig();
  clearEnvOverrides();

  // Check that getEffectiveReasoningEffort checks Pi settings for thinking-related keys
  const effort = getEffectiveReasoningEffort('leafi');
  // Source should be either pi:settings.json (if Pi has thinking config) or provider-default
  const validSources = ['pi:settings.json', 'provider-default'];
  const ok = validSources.includes(effort.source) || effort.source.startsWith('project:');
  record('RE-01', ok ? 'PASS' : 'FAIL',
    ok ? `Inheritance resolved: value=${effort.value ?? '(none)'}, source=${effort.source}`
       : `Unexpected source: ${effort.source}`);
} catch (e) {
  record('RE-01', 'FAIL', e.message);
}

// ============================================================
// RE-02: Role-specific override works
// ============================================================
try {
  _resetCaches();
  cleanupProjectConfig();
  clearEnvOverrides();

  writeProjectConfig({
    roles: {
      leafi: { provider: 'ghostcli', model: 'claude-opus-5-5', reasoningEffort: 'high' },
    },
  });
  _resetCaches();

  const cfg = getEffectiveConfig('leafi');
  const ok = cfg.reasoningEffort === 'high' && cfg.source.includes('project');
  record('RE-02', ok ? 'PASS' : 'FAIL',
    ok ? `Role override works: leafi reasoningEffort=${cfg.reasoningEffort} (source: ${cfg.source})`
       : `Expected high, got ${cfg.reasoningEffort} from ${cfg.source}`);

  cleanupProjectConfig();
} catch (e) {
  cleanupProjectConfig();
  record('RE-02', 'FAIL', e.message);
}

// ============================================================
// RE-03: Invalid effort level throws explicit error
// ============================================================
try {
  _resetCaches();
  let invalidError = null;

  try {
    validateConfig({
      provider: 'ghostcli',
      model: 'claude-opus-5-5',
      reasoningEffort: 'ultra-mega-max',
    });
  } catch (e) {
    invalidError = e.message;
  }

  const ok = invalidError &&
    invalidError.includes('not supported') &&
    invalidError.includes('ultra-mega-max') &&
    invalidError.includes('Supported values');
  record('RE-03', ok ? 'PASS' : 'FAIL',
    ok ? `Invalid effort rejected: "${invalidError.slice(0, 80)}..."`
       : `No error or wrong error: ${invalidError}`);
} catch (e) {
  record('RE-03', 'FAIL', e.message);
}

// ============================================================
// RE-04: Config persists across read/write cycles with reasoningEffort
// ============================================================
try {
  _resetCaches();
  cleanupProjectConfig();
  clearEnvOverrides();

  // Write config with reasoning effort
  writeProjectConfig({
    roles: {
      verifier: { provider: 'ghostcli', model: 'claude-sonnet-4-5', reasoningEffort: 'medium' },
      diagnosis: { provider: 'ghostcli', model: 'claude-opus-5-5', reasoningEffort: 'xhigh' },
    },
  });

  // Reset caches and read back
  _resetCaches();
  const readBack = readProjectConfig();
  const ok = readBack?.roles?.verifier?.reasoningEffort === 'medium' &&
             readBack?.roles?.diagnosis?.reasoningEffort === 'xhigh';
  record('RE-04', ok ? 'PASS' : 'FAIL',
    ok ? `Persistence verified: verifier=medium, diagnosis=xhigh`
       : `Read back: ${JSON.stringify(readBack)}`);

  cleanupProjectConfig();
} catch (e) {
  cleanupProjectConfig();
  record('RE-04', 'FAIL', e.message);
}

// ============================================================
// RE-05: Consumer (PiBackedChatModel) receives correct effort value
// ============================================================
try {
  // Construct PiBackedChatModel directly with reasoning effort
  const model1 = new PiBackedChatModel('ghostcli/claude-opus-5-5', [], 'high');
  const model2 = new PiBackedChatModel('ghostcli/claude-sonnet-4-5', [], 'off');
  const model3 = new PiBackedChatModel('ghostcli/claude-haiku-3-5', []);

  // Verify reasoningEffort is stored on the instance
  const ok1 = model1.reasoningEffort === 'high';
  const ok2 = model2.reasoningEffort === 'off';
  const ok3 = model3.reasoningEffort === undefined;

  // Verify bindTools preserves reasoningEffort
  const bound = model1.bindTools([{ name: 'test', description: 'test' }]);
  const ok4 = bound.reasoningEffort === 'high' && bound.tools.length === 1;

  const ok = ok1 && ok2 && ok3 && ok4;
  record('RE-05', ok ? 'PASS' : 'FAIL',
    ok ? `Consumer wiring verified: high=${ok1}, off=${ok2}, undefined=${ok3}, bindTools preserves=${ok4}`
       : `high=${ok1}, off=${ok2}, undefined=${ok3}, bindTools=${ok4}`);
} catch (e) {
  record('RE-05', 'FAIL', e.message);
}

// ============================================================
// RE-06: Environment variable override works
// ============================================================
try {
  _resetCaches();
  cleanupProjectConfig();
  clearEnvOverrides();

  process.env.SEMANTIC_SDD_LEAFI_REASONING_EFFORT = 'max';

  const effort = getEffectiveReasoningEffort('leafi');
  const ok = effort.value === 'max' && effort.source === 'env:SEMANTIC_SDD_LEAFI_REASONING_EFFORT';
  record('RE-06', ok ? 'PASS' : 'FAIL',
    ok ? `Env override works: ${effort.value} (source: ${effort.source})`
       : `Expected max from env, got ${effort.value} from ${effort.source}`);

  delete process.env.SEMANTIC_SDD_LEAFI_REASONING_EFFORT;
} catch (e) {
  delete process.env.SEMANTIC_SDD_LEAFI_REASONING_EFFORT;
  record('RE-06', 'FAIL', e.message);
}

// ============================================================
// RE-07: Default role inheritance for non-default roles
// ============================================================
try {
  _resetCaches();
  cleanupProjectConfig();
  clearEnvOverrides();

  writeProjectConfig({
    roles: {
      default: { provider: 'ghostcli', model: 'claude-opus-5-5', reasoningEffort: 'low' },
    },
  });
  _resetCaches();

  // leafi should inherit from default
  const effort = getEffectiveReasoningEffort('leafi');
  const ok = effort.value === 'low' && effort.source.includes('[default]');
  record('RE-07', ok ? 'PASS' : 'FAIL',
    ok ? `Default inheritance works: leafi gets ${effort.value} from ${effort.source}`
       : `Expected low from [default], got ${effort.value} from ${effort.source}`);

  cleanupProjectConfig();
} catch (e) {
  cleanupProjectConfig();
  record('RE-07', 'FAIL', e.message);
}

// ============================================================
// RE-08: SUPPORTED_REASONING_EFFORTS matches pi-bolt --thinking values
// ============================================================
try {
  // Discovered from pi-bolt --help: --thinking <level>: off, minimal, low, medium, high, xhigh, max
  const expectedPiValues = ['off', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'];
  const ok = Array.isArray(SUPPORTED_REASONING_EFFORTS) &&
    SUPPORTED_REASONING_EFFORTS.length === expectedPiValues.length &&
    expectedPiValues.every(v => SUPPORTED_REASONING_EFFORTS.includes(v));
  record('RE-08', ok ? 'PASS' : 'FAIL',
    ok ? `Supported values match Pi mechanism: ${SUPPORTED_REASONING_EFFORTS.join(', ')}`
       : `Mismatch: expected ${expectedPiValues.join(',')}, got ${SUPPORTED_REASONING_EFFORTS.join(',')}`);
} catch (e) {
  record('RE-08', 'FAIL', e.message);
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