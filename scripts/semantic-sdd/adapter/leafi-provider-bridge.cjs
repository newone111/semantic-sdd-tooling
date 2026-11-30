#!/usr/bin/env node
/**
 * leafi-provider-bridge — Pi-authenticated provider bridge for Leafi.
 *
 * Reads Pi's credential store (~/.pi/agent/auth.json) and configuration
 * (~/.pi/agent/settings.json, ~/.pi/agent/models.json) to resolve API keys
 * and base URLs, then sets the standard environment variables that Leafi's
 * own readEnv() picks up naturally. No Leafi internal modules are mutated.
 *
 * USAGE (preload, from leafi-launch.sh):
 *   NODE_OPTIONS="--require /path/leafi-provider-bridge.cjs"
 *   SEMANTIC_SDD_LEAFI_PROVIDER=ghostcli   # optional override
 *
 * MAPPING (Pi provider → Leafi slot → env vars):
 *   ghostcli, commandcode, commandcode-bg, commandcode-tr → anthropic
 *   openrouter → openrouter
 *   google → google
 *   providers with api:"openai-completions" in models.json → openai
 *
 * This file uses only Node.js stdlib (fs, path, os). No npm packages.
 */

"use strict";

const fs = require("fs");
const path = require("path");
const os = require("os");

// ---------------------------------------------------------------------------
// Pi credential/config paths
// ---------------------------------------------------------------------------

const PI_AGENT_DIR = path.join(os.homedir(), ".pi", "agent");
const AUTH_FILE = path.join(PI_AGENT_DIR, "auth.json");
const SETTINGS_FILE = path.join(PI_AGENT_DIR, "settings.json");
const MODELS_FILE = path.join(PI_AGENT_DIR, "models.json");

// ---------------------------------------------------------------------------
// Provider mapping: Pi provider name → Leafi slot
// ---------------------------------------------------------------------------

/** @type {Record<string, string>} */
const STATIC_SLOT_MAP = {
	ghostcli: "openai",
	commandcode: "anthropic",
	"commandcode-bg": "anthropic",
	"commandcode-tr": "anthropic",
	openrouter: "openrouter",
	google: "google",
};

/**
 * Static base URLs for known proxy providers that are registered via Pi
 * extensions (not models.json). These take precedence over models.json
 * lookups so that proxy credentials are never sent to the upstream vendor.
 * @type {Record<string, string>}
 */
const STATIC_BASE_URLS = {
	ghostcli: "https://ghostcli.cloud/v1",
	commandcode: "https://api.commandcode.ai/provider/v1",
	"commandcode-bg": "https://api.commandcode.ai/provider/v1",
	"commandcode-tr": "https://api.commandcode.ai/provider/v1",
};

/** @type {Record<string, string>} */
const SLOT_ENV_KEY = {
	openai: "OPENAI_API_KEY",
	anthropic: "ANTHROPIC_API_KEY",
	google: "GOOGLE_API_KEY",
	openrouter: "OPENROUTER_API_KEY",
};

/** @type {Record<string, string>} */
const SLOT_BASE_URL_ENV = {
	openai: "OPENAI_BASE_URL",
	anthropic: "ANTHROPIC_BASE_URL",
	google: "GOOGLE_BASE_URL",
	openrouter: "OPENROUTER_BASE_URL",
};

// ---------------------------------------------------------------------------
// Safe JSON readers
// ---------------------------------------------------------------------------

/**
 * @param {string} filePath
 * @returns {object|null}
 */
function readJsonSafe(filePath) {
	try {
		const raw = fs.readFileSync(filePath, "utf8");
		return JSON.parse(raw);
	} catch {
		return null;
	}
}

// ---------------------------------------------------------------------------
// Resolution logic
// ---------------------------------------------------------------------------

/**
 * Determine which Pi provider to use. Priority:
 *   1. SEMANTIC_SDD_LEAFI_PROVIDER env var (explicit override)
 *   2. settings.json defaultProvider
 *
 * @returns {string|null}
 */
function resolveProviderName(settings) {
	const override = process.env.SEMANTIC_SDD_LEAFI_PROVIDER;
	if (override && override.trim()) {
		return override.trim();
	}
	if (settings && typeof settings.defaultProvider === "string") {
		return settings.defaultProvider;
	}
	return null;
}

/**
 * Map a Pi provider name to a Leafi slot, consulting both the static map
 * and models.json for dynamic openai-completions providers.
 *
 * @param {string} providerName
 * @param {object|null} modelsConfig
 * @returns {string|null}
 */
function resolveSlot(providerName, modelsConfig) {
	// Check static map first
	if (STATIC_SLOT_MAP[providerName]) {
		return STATIC_SLOT_MAP[providerName];
	}

	// Check models.json for custom providers with openai-completions API
	if (modelsConfig && modelsConfig.providers && modelsConfig.providers[providerName]) {
		const providerDef = modelsConfig.providers[providerName];
		if (providerDef.api === "openai-completions") {
			return "openai";
		}
		// Also check if any model within the provider uses openai-completions
		if (Array.isArray(providerDef.models)) {
			for (const model of providerDef.models) {
				if (model && model.api === "openai-completions") {
					return "openai";
				}
			}
		}
	}

	return null;
}

/**
 * Resolve the base URL for a provider. Checks STATIC_BASE_URLS first
 * (for known proxy providers registered via Pi extensions), then falls
 * back to models.json for other providers.
 *
 * @param {string} providerName
 * @param {object|null} modelsConfig
 * @returns {string|null}
 */
function resolveBaseUrl(providerName, modelsConfig) {
	// Static map takes precedence for known proxy providers
	if (STATIC_BASE_URLS[providerName]) {
		return STATIC_BASE_URLS[providerName];
	}

	// Fall back to models.json
	if (!modelsConfig || !modelsConfig.providers || !modelsConfig.providers[providerName]) {
		return null;
	}
	const providerDef = modelsConfig.providers[providerName];
	if (typeof providerDef.baseUrl === "string" && providerDef.baseUrl) {
		return providerDef.baseUrl;
	}
	return null;
}

// ---------------------------------------------------------------------------
// Main entry point
// ---------------------------------------------------------------------------

function main() {
	// Read Pi config files
	const auth = readJsonSafe(AUTH_FILE);
	const settings = readJsonSafe(SETTINGS_FILE);
	const modelsConfig = readJsonSafe(MODELS_FILE);

	if (!auth) {
		console.error(`leafi-provider-bridge: cannot read ${AUTH_FILE} — no credentials available`);
		process.exit(78);
	}

	// Resolve which provider to use
	const providerName = resolveProviderName(settings);
	if (!providerName) {
		console.error("leafi-provider-bridge: no provider specified (set SEMANTIC_SDD_LEAFI_PROVIDER or configure defaultProvider in settings.json)");
		process.exit(78);
	}

	// Look up the API key in auth.json
	const credEntry = auth[providerName];
	if (!credEntry || !credEntry.key) {
		console.error(`leafi-provider-bridge: no API key found for provider "${providerName}" in ${AUTH_FILE}`);
		process.exit(78);
	}
	const apiKey = credEntry.key;

	// Map to Leafi slot
	const slot = resolveSlot(providerName, modelsConfig);
	if (!slot) {
		console.error(`leafi-provider-bridge: cannot map Pi provider "${providerName}" to a Leafi slot (supported: ${Object.keys(STATIC_SLOT_MAP).join(", ")}, or openai-completions providers in models.json)`);
		process.exit(78);
	}

	// Set the API key env var
	const envKey = SLOT_ENV_KEY[slot];
	if (!envKey) {
		console.error(`leafi-provider-bridge: no env key mapping for slot "${slot}"`);
		process.exit(78);
	}
	process.env[envKey] = apiKey;

	// Set base URL if available from models.json
	const baseUrl = resolveBaseUrl(providerName, modelsConfig);
	if (baseUrl) {
		const baseEnvKey = SLOT_BASE_URL_ENV[slot];
		if (baseEnvKey) {
			process.env[baseEnvKey] = baseUrl;
		}
	}

	// Log resolution to stderr (never stdout — Leafi uses stdio for MCP)
	const maskedKey = apiKey.length > 8
		? apiKey.slice(0, 4) + "..." + apiKey.slice(-4)
		: "***";
	console.error(
		`leafi-provider-bridge: resolved provider=${providerName} slot=${slot} envKey=${envKey} key=${maskedKey}${baseUrl ? " baseUrl=" + baseUrl : ""}`,
	);

	// ---------------------------------------------------------------------------
	// Monkey-patch: fix anthropic-version header for ghostcli.cloud proxy
	// ---------------------------------------------------------------------------
	// The Anthropic SDK hardcodes anthropic-version: 2026-10-21 but ghostcli.cloud
	// requires 2023-06-01. ChatAnthropic accepts clientOptions.defaultHeaders which
	// overrides SDK defaults, but Leafi's ModelFactory does not pass clientOptions.
	// Since this bridge runs via NODE_OPTIONS --require before Leafi loads, we
	// intercept require('@langchain/anthropic') and wrap ChatAnthropic to inject
	// the correct version header.
	if (
		process.env.ANTHROPIC_BASE_URL &&
		process.env.ANTHROPIC_BASE_URL.includes("ghostcli.cloud")
	) {
		const PROXY_VERSION_HEADER = "2023-06-01";
		const Module = require("module");
		const origRequire = Module.prototype.require;
		let patched = false;

		Module.prototype.require = function (id) {
			const result = origRequire.apply(this, arguments);
			// Match both bare specifier and resolved paths (e.g. relative requires
			// that resolve into node_modules/@langchain/anthropic/dist/...)
			const isLangchainAnthropic = id === "@langchain/anthropic" ||
				(typeof id === "string" && id.includes("@langchain/anthropic"));
			if (!patched && isLangchainAnthropic && result.ChatAnthropic) {
				patched = true;
				const OrigChatAnthropic = result.ChatAnthropic;
				// Wrap the constructor to merge defaultHeaders into clientOptions
				result.ChatAnthropic = function (...args) {
					const modelOrFields = args[0];
					const fieldsArg = args[1];
					let fields;
					if (typeof modelOrFields === "string") {
						fields = { ...(fieldsArg ?? {}), model: modelOrFields };
					} else {
						fields = modelOrFields ?? {};
					}
					// Merge our defaultHeaders into any existing clientOptions
					const existingClientOptions = fields.clientOptions ?? {};
					const existingDefaultHeaders = existingClientOptions.defaultHeaders ?? {};
					fields.clientOptions = {
						...existingClientOptions,
						defaultHeaders: {
							...existingDefaultHeaders,
							"anthropic-version": PROXY_VERSION_HEADER,
						},
					};
					return new OrigChatAnthropic(fields);
				};
				// Preserve prototype chain so instanceof checks still work
				result.ChatAnthropic.prototype = OrigChatAnthropic.prototype;
				Object.defineProperty(result.ChatAnthropic, "name", {
					value: "ChatAnthropic",
					configurable: true,
				});
				// Copy static properties/methods
				for (const key of Object.getOwnPropertyNames(OrigChatAnthropic)) {
					if (key !== "prototype" && key !== "length" && key !== "name") {
						try {
							result.ChatAnthropic[key] = OrigChatAnthropic[key];
						} catch (_) {
							// Some properties may be non-configurable; skip silently
						}
					}
				}
				console.error(
					`leafi-provider-bridge: patched ChatAnthropic with anthropic-version=${PROXY_VERSION_HEADER} for ghostcli.cloud proxy`,
				);
			}
			return result;
		};
	}
}

// Preload entry point: runs automatically under --require
try {
	main();
} catch (error) {
	console.error(`leafi-provider-bridge: ${error instanceof Error ? error.message : String(error)}`);
	process.exit(78);
}

module.exports = { resolveProviderName, resolveSlot, resolveBaseUrl, STATIC_BASE_URLS, SLOT_ENV_KEY, SLOT_BASE_URL_ENV };