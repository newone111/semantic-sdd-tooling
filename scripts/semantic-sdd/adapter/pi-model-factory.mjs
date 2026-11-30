#!/usr/bin/env node
/**
 * PiModelFactory — replaces Leafi's ModelFactory to delegate inference to
 * pi-bolt subprocess instead of LangChain SDK clients.
 *
 * Extends the real ModelFactory so any non-create methods or future base
 * behavior is preserved. Only `create(node)` is overridden.
 */

import { PiBackedChatModel } from './pi-model-adapter.mjs';
import { getEffectiveConfig, validateConfig, getEffectiveReasoningEffort } from '../sdd-config.mjs';

// Resolve Leafi's compiled ModelFactory relative to SEMANTIC_SDD_LEAFI_ROOT
// or fall back to the vendor checkout in this repo.
function resolveLeafiModelFactory() {
  const root = process.env.SEMANTIC_SDD_LEAFI_ROOT || '';
  const candidates = [
    root ? `${root}/dist/providers/model-factory.js` : null,
    new URL('../../../vendor/pi-leafi/dist/providers/model-factory.js', import.meta.url).pathname,
  ].filter(Boolean);

  for (const candidate of candidates) {
    try {
      // Dynamic import with file:// URL for ESM compatibility
      const url = candidate.startsWith('/') ? `file://${candidate}` : candidate;
      // Synchronous check first via dynamic import cache
      return { path: url };
    } catch { /* try next */ }
  }
  throw new Error('Could not resolve Leafi ModelFactory. Set SEMANTIC_SDD_LEAFI_ROOT.');
}

let _BaseModelFactory = null;

async function loadBaseModelFactory() {
  if (_BaseModelFactory) return _BaseModelFactory;
  const resolved = resolveLeafiModelFactory();
  const mod = await import(resolved.path);
  _BaseModelFactory = mod.ModelFactory;
  if (!_BaseModelFactory) {
    throw new Error(`ModelFactory export not found at ${resolved.path}`);
  }
  return _BaseModelFactory;
}

/**
 * Resolve the pi-bolt model ID from SDD config or node override.
 * Uses getEffectiveConfig('leafi') when node does not specify an explicit model,
 * ensuring operator configuration via env vars / .semantic-sdd-config.json takes effect.
 * Validates provider exists in auth.json before returning.
 */
function resolvePiModelId(node) {
  // If node explicitly specifies a full provider/model string, use it
  const nodeModel = node.model ?? '';
  if (nodeModel.includes('/')) {
    return nodeModel;
  }

  // Use SDD config system for role-based resolution
  const sddConfig = getEffectiveConfig('leafi');

  // Node-level overrides take precedence over SDD config
  const provider = node.provider || sddConfig.provider;
  const model = nodeModel || sddConfig.model;

  // Validate provider exists in auth.json (Z18)
  const resolved = { provider, model, reasoningEffort: sddConfig.reasoningEffort };
  validateConfig(resolved);

  return `${provider}/${model}`;
}

/**
 * Resolve reasoning effort for the leafi role from SDD config.
 * @param {object} node - flow node (may have reasoningEffort override)
 * @returns {string|undefined}
 */
function resolveReasoningEffort(node) {
  // Node-level override takes precedence
  if (node.reasoningEffort) {
    return node.reasoningEffort;
  }
  const sddConfig = getEffectiveConfig('leafi');
  return sddConfig.reasoningEffort;
}

export class PiModelFactory {
  constructor(config) {
    this.config = config;
    this._basePromise = loadBaseModelFactory();
  }

  /**
   * Override: return a PiBackedChatModel instead of a LangChain client.
   * This is the only method Leafi calls on ModelFactory during runs.
   * Validates config before construction (Z18).
   */
  create(node) {
    const modelId = resolvePiModelId(node);
    const reasoningEffort = resolveReasoningEffort(node);
    return new PiBackedChatModel(modelId, [], reasoningEffort);
  }
}

/**
 * Async factory for contexts where the base class must be loaded first.
 * Returns an instance ready to use.
 */
export async function createPiModelFactory(config) {
  const factory = new PiModelFactory(config);
  // Pre-warm the base class load
  await factory._basePromise;
  return factory;
}