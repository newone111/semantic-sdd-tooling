#!/usr/bin/env node
/**
 * SDD Configuration Module — provider/model configuration system for Semantic SDD.
 *
 * Allows operators to configure providers and models without editing source code.
 * Resolution order (highest priority first):
 *   1. Environment variables: SEMANTIC_SDD_<ROLE>_PROVIDER / SEMANTIC_SDD_<ROLE>_MODEL
 *   2. Project-level config: .semantic-sdd-config.json (in project root)
 *   3. Pi defaults: ~/.pi/agent/settings.json defaultProvider / defaultModel
 *
 * ZERO CONSUMPTION: this module performs only filesystem reads and env var lookups.
 * No inference, no API calls, no token usage.
 */

import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { homedir } from 'node:os';

// --- Constants ---

const PI_AGENT_DIR = join(homedir(), '.pi', 'agent');
const AUTH_JSON_PATH = join(PI_AGENT_DIR, 'auth.json');
const SETTINGS_JSON_PATH = join(PI_AGENT_DIR, 'settings.json');
const PROJECT_CONFIG_FILENAME = '.semantic-sdd-config.json';

const ROLES = ['default', 'spec-authoring', 'implementation', 'verifier', 'leafi', 'diagnosis'];

/**
 * Supported reasoning effort levels matching pi-bolt --thinking flag values.
 * Discovered from: pi-bolt --help → --thinking <level>: off, minimal, low, medium, high, xhigh, max
 */
export const SUPPORTED_REASONING_EFFORTS = ['off', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'];

/**
 * Static model registry per provider.
 * Pi does not expose model listing without inference, so we maintain a curated list.
 * This is intentionally conservative; operators can add models via config overrides.
 */
const MODEL_REGISTRY = {
  ghostcli: [
    'claude-opus-5-5',
    'claude-sonnet-4-5',
    'claude-haiku-3-5',
  ],
  openrouter: [
    'anthropic/claude-opus-4',
    'anthropic/claude-sonnet-4',
    'openai/gpt-4o',
    'google/gemini-pro-1.5',
  ],
  google: [
    'gemini-2.0-flash',
    'gemini-1.5-pro',
    'gemini-1.5-flash',
  ],
  nvidia: [
    'meta/llama-3.1-70b-instruct',
    'nvidia/llama-3.1-nemotron-70b-instruct',
  ],
  groq: [
    'llama-3.3-70b-versatile',
    'llama-3.1-8b-instant',
    'mixtral-8x7b-32768',
  ],
  mistral: [
    'mistral-large-latest',
    'mistral-medium-latest',
    'codestral-latest',
  ],
  opencode: [
    'claude-opus-5-5',
    'claude-sonnet-4-5',
  ],
  'opencode-go': [
    'claude-opus-5-5',
    'claude-sonnet-4-5',
  ],
  commandcode: [
    'claude-opus-5-5',
    'claude-sonnet-4-5',
  ],
  'commandcode-bg': [
    'claude-opus-5-5',
    'claude-sonnet-4-5',
  ],
  'commandcode-tr': [
    'claude-opus-5-5',
    'claude-sonnet-4-5',
  ],
  tokenrouter: [
    'claude-opus-5-5',
    'claude-sonnet-4-5',
  ],
};

// --- Internal helpers ---

let _authCache = null;
let _settingsCache = null;

function readJsonSafe(filePath) {
  try {
    if (!existsSync(filePath)) return null;
    const raw = readFileSync(filePath, 'utf-8');
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function getProjectRoot() {
  // Walk up from CWD or use SEMANTIC_SDD_PROJECT_ROOT
  const explicit = process.env.SEMANTIC_SDD_PROJECT_ROOT;
  if (explicit) return resolve(explicit);
  // Default: CWD
  return process.cwd();
}

function getProjectConfigPath() {
  return join(getProjectRoot(), PROJECT_CONFIG_FILENAME);
}

function loadAuth() {
  if (_authCache) return _authCache;
  _authCache = readJsonSafe(AUTH_JSON_PATH) || {};
  return _authCache;
}

function loadPiSettings() {
  if (_settingsCache) return _settingsCache;
  _settingsCache = readJsonSafe(SETTINGS_JSON_PATH) || {};
  return _settingsCache;
}

function loadProjectConfig() {
  return readJsonSafe(getProjectConfigPath()) || {};
}

function roleEnvVar(role, suffix) {
  const upper = role.toUpperCase().replace(/-/g, '_');
  return `SEMANTIC_SDD_${upper}_${suffix}`;
}

// --- Public API ---

/**
 * Discover configured provider IDs from Pi's auth.json.
 * @returns {string[]} Array of provider IDs that have credentials stored.
 */
export function discoverProviders() {
  const auth = loadAuth();
  return Object.keys(auth);
}

/**
 * Return known models for a given provider ID.
 * Uses static registry; returns empty array for unknown providers.
 * @param {string} providerId
 * @returns {string[]}
 */
export function discoverModels(providerId) {
  return MODEL_REGISTRY[providerId] || [];
}

/**
 * Resolve effective reasoning effort for a given role.
 * Priority: role env var > role project config > default env var > default project config > Pi settings > undefined (provider default).
 * @param {string} role
 * @param {object} [projectConfig] - pre-loaded project config to avoid re-read
 * @returns {{ value: string|undefined, source: string }}
 */
export function getEffectiveReasoningEffort(role, projectConfig) {
  // 1. Role-specific env var
  const envEffort = process.env[roleEnvVar(role, 'REASONING_EFFORT')];
  if (envEffort) {
    return { value: envEffort, source: `env:${roleEnvVar(role, 'REASONING_EFFORT')}` };
  }

  // 2. Role-specific project config
  const pc = projectConfig ?? loadProjectConfig();
  const roleEffort = pc.roles?.[role]?.reasoningEffort;
  if (roleEffort) {
    return { value: roleEffort, source: `project:${PROJECT_CONFIG_FILENAME}[${role}]` };
  }

  // 3. Default role env var (for non-default roles)
  if (role !== 'default') {
    const defaultEnvEffort = process.env.SEMANTIC_SDD_DEFAULT_REASONING_EFFORT;
    if (defaultEnvEffort) {
      return { value: defaultEnvEffort, source: 'env:SEMANTIC_SDD_DEFAULT_REASONING_EFFORT' };
    }
    const defaultRoleEffort = pc.roles?.default?.reasoningEffort;
    if (defaultRoleEffort) {
      return { value: defaultRoleEffort, source: `project:${PROJECT_CONFIG_FILENAME}[default]` };
    }
  }

  // 4. Pi settings.json (check for thinking/reasoning keys)
  const settings = loadPiSettings();
  const piEffort = settings.defaultThinking || settings.reasoningEffort || settings.thinking;
  if (piEffort) {
    return { value: piEffort, source: 'pi:settings.json' };
  }

  // 5. Provider default (undefined — pi-bolt will use its own default)
  return { value: undefined, source: 'provider-default' };
}

/**
 * Resolve effective configuration for a given role.
 * Priority: env vars > project config > Pi settings defaults.
 * @param {string} role - One of: default, spec-authoring, implementation, verifier, leafi, diagnosis
 * @returns {{ provider: string, model: string, reasoningEffort: string|undefined, source: string }}
 */
export function getEffectiveConfig(role) {
  if (!ROLES.includes(role)) {
    throw new Error(`Invalid SDD role "${role}". Valid roles: ${ROLES.join(', ')}`);
  }

  const projectConfig = loadProjectConfig();
  const effortResult = getEffectiveReasoningEffort(role, projectConfig);

  // 1. Environment variable override (highest priority)
  const envProvider = process.env[roleEnvVar(role, 'PROVIDER')];
  const envModel = process.env[roleEnvVar(role, 'MODEL')];
  if (envProvider) {
    return {
      provider: envProvider,
      model: envModel || getFallbackModel(role),
      reasoningEffort: effortResult.value,
      source: `env:${roleEnvVar(role, 'PROVIDER')}`,
    };
  }

  // 2. Project-level config file
  const roleConfig = projectConfig.roles?.[role];
  if (roleConfig?.provider) {
    return {
      provider: roleConfig.provider,
      model: roleConfig.model || getFallbackModel(role, projectConfig),
      reasoningEffort: effortResult.value,
      source: `project:${PROJECT_CONFIG_FILENAME}`,
    };
  }

  // 3. Fall back to "default" role in project config
  if (role !== 'default') {
    const defaultRoleConfig = projectConfig.roles?.default;
    if (defaultRoleConfig?.provider) {
      return {
        provider: defaultRoleConfig.provider,
        model: defaultRoleConfig.model || getFallbackModel('default', projectConfig),
        reasoningEffort: effortResult.value,
        source: `project:${PROJECT_CONFIG_FILENAME}[default]`,
      };
    }
  }

  // 4. Env var fallback for DEFAULT
  const defaultEnvProvider = process.env.SEMANTIC_SDD_DEFAULT_PROVIDER;
  if (defaultEnvProvider && role !== 'default') {
    return {
      provider: defaultEnvProvider,
      model: process.env.SEMANTIC_SDD_DEFAULT_MODEL || getFallbackModel('default'),
      reasoningEffort: effortResult.value,
      source: 'env:SEMANTIC_SDD_DEFAULT_PROVIDER',
    };
  }

  // 5. Pi settings.json defaults
  const settings = loadPiSettings();
  return {
    provider: settings.defaultProvider || 'ghostcli',
    model: settings.defaultModel || 'claude-opus-5-5',
    reasoningEffort: effortResult.value,
    source: 'pi:settings.json',
  };
}

/**
 * Get fallback model for a role, checking project config then Pi settings.
 */
function getFallbackModel(role, projectConfig) {
  if (projectConfig) {
    const rc = projectConfig.roles?.[role];
    if (rc?.model) return rc.model;
    const dc = projectConfig.roles?.default;
    if (dc?.model) return dc.model;
  }
  // Check env default model
  const envDefaultModel = process.env.SEMANTIC_SDD_DEFAULT_MODEL;
  if (envDefaultModel) return envDefaultModel;
  // Pi settings
  const settings = loadPiSettings();
  return settings.defaultModel || 'claude-opus-5-5';
}

/**
 * Validate a resolved config object.
 * Throws explicit error if provider not in auth.json or model format invalid.
 * @param {{ provider: string, model: string }} config
 * @throws {Error} On validation failure
 */
export function validateConfig(config) {
  if (!config || typeof config !== 'object') {
    throw new Error('SDD config validation failed: config must be an object with provider and model.');
  }
  if (!config.provider || typeof config.provider !== 'string') {
    throw new Error('SDD config validation failed: provider must be a non-empty string.');
  }
  if (!config.model || typeof config.model !== 'string') {
    throw new Error('SDD config validation failed: model must be a non-empty string.');
  }
  // Model format: must not contain whitespace, must be non-empty after trim
  if (config.model.trim() !== config.model || /\s/.test(config.model)) {
    throw new Error(`SDD config validation failed: model "${config.model}" contains whitespace.`);
  }

  // Validate reasoning effort if present
  if (config.reasoningEffort !== undefined && config.reasoningEffort !== null) {
    if (typeof config.reasoningEffort !== 'string') {
      throw new Error('SDD config validation failed: reasoningEffort must be a string.');
    }
    if (!SUPPORTED_REASONING_EFFORTS.includes(config.reasoningEffort)) {
      throw new Error(
        `SDD config validation failed: reasoningEffort "${config.reasoningEffort}" is not supported. ` +
        `Supported values: ${SUPPORTED_REASONING_EFFORTS.join(', ')}`
      );
    }
  }

  const auth = loadAuth();
  if (!auth[config.provider]) {
    const available = Object.keys(auth).join(', ');
    throw new Error(
      `SDD config validation failed: provider "${config.provider}" not found in auth.json. ` +
      `Available providers: ${available}`
    );
  }
}

/**
 * Print effective resolved configuration for all roles to stdout.
 */
export function inspectConfig() {
  console.log('=== Semantic SDD Effective Configuration ===\n');
  for (const role of ROLES) {
    try {
      const cfg = getEffectiveConfig(role);
      const effortDisplay = cfg.reasoningEffort ?? '(provider-default)';
      console.log(`[${role}]`);
      console.log(`  provider:        ${cfg.provider}`);
      console.log(`  model:           ${cfg.model}`);
      console.log(`  reasoningEffort: ${effortDisplay}`);
      console.log(`  source:          ${cfg.source}`);
      try {
        validateConfig(cfg);
        console.log(`  valid:           YES`);
      } catch (e) {
        console.log(`  valid:           NO — ${e.message}`);
      }
      console.log('');
    } catch (e) {
      console.log(`[${role}] ERROR: ${e.message}\n`);
    }
  }
}

/**
 * Write project-level config to .semantic-sdd-config.json.
 * Merges with existing config if present.
 * @param {object} updates - Partial config to merge (e.g., { roles: { leafi: { provider: 'x', model: 'y' } } })
 */
export function writeProjectConfig(updates) {
  const existing = loadProjectConfig();
  const merged = deepMerge(existing, updates);
  const configPath = getProjectConfigPath();
  writeFileSync(configPath, JSON.stringify(merged, null, 2) + '\n', 'utf-8');
  return configPath;
}

/**
 * Read the current project config (for testing/persistence verification).
 */
export function readProjectConfig() {
  return loadProjectConfig();
}

/**
 * Clear internal caches (for testing).
 */
export function _resetCaches() {
  _authCache = null;
  _settingsCache = null;
}

// --- Utilities ---

function deepMerge(target, source) {
  const result = { ...target };
  for (const key of Object.keys(source)) {
    if (source[key] && typeof source[key] === 'object' && !Array.isArray(source[key])) {
      result[key] = deepMerge(result[key] || {}, source[key]);
    } else {
      result[key] = source[key];
    }
  }
  return result;
}

// CLI entry point when run directly
if (process.argv[1] && resolve(process.argv[1]) === resolve(new URL(import.meta.url).pathname)) {
  inspectConfig();
}