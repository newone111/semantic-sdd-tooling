#!/usr/bin/env node
/**
 * Pi-backed Leafi MCP server entrypoint.
 *
 * Replaces the hardcoded `new ModelFactory(config)` in Leafi's buildContext()
 * with our PiModelFactory that delegates inference to pi-bolt subprocess.
 *
 * This file replicates the minimal subset of Leafi's src/mcp/main.ts needed
 * to start a stdio MCP server, swapping only the model factory. No vendor
 * source files are modified.
 */

import path from 'node:path';
import { fileURLToPath } from 'node:url';

// Resolve Leafi root from env or relative to this script
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const LEAFI_ROOT = process.env.SEMANTIC_SDD_LEAFI_ROOT
  || path.resolve(__dirname, '../../../vendor/pi-leafi');

// Dynamic imports from Leafi's compiled dist
async function loadLeafi() {
  const base = `file://${LEAFI_ROOT}/dist`;
  const [
    { FlowLibrary },
    { FlowService },
    { RunService },
    { RuntimeConfig },
    { EmailService },
    { ProviderService },
    { RunExecutor },
    { RunStore },
    { readMcpPolicy },
    { createMcpServer },
    { serveStdio },
    { RunManager },
    { createMcpResults },
    { createStderrLogger },
  ] = await Promise.all([
    import(`${base}/app/flow-library.js`),
    import(`${base}/app/flow-service.js`),
    import(`${base}/app/run-service.js`),
    import(`${base}/config/runtime-config.js`),
    import(`${base}/email/email-service.js`),
    import(`${base}/providers/provider-service.js`),
    import(`${base}/runtime/run-executor.js`),
    import(`${base}/runtime/run-store.js`),
    import(`${base}/mcp/policy.js`),
    import(`${base}/mcp/server.js`),
    import(`${base}/mcp/transports/stdio.js`),
    import(`${base}/mcp/run-manager.js`),
    import(`${base}/mcp/results.js`),
    import(`${base}/mcp/logger.js`),
  ]);

  return {
    FlowLibrary, FlowService, RunService, RuntimeConfig,
    EmailService, ProviderService, RunExecutor, RunStore,
    readMcpPolicy, createMcpServer, serveStdio, RunManager,
    createMcpResults, createStderrLogger,
  };
}

import { PiModelFactory } from './pi-model-factory.mjs';

async function main() {
  const leafi = await loadLeafi();

  // Parse minimal args: --data-dir and --no-env are the ones we care about
  const argv = process.argv.slice(2);
  let dataDir;
  let noEnv = false;
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--data-dir' && argv[i + 1]) {
      dataDir = argv[++i];
    } else if (argv[i] === '--no-env') {
      noEnv = true;
    } else if (argv[i] === '--transport') {
      i++; // skip value, we only support stdio
    }
  }

  const config = new leafi.RuntimeConfig({ dataDir });
  const logger = leafi.createStderrLogger();
  const store = new leafi.RunStore(config);
  const email = new leafi.EmailService(config);

  // *** THE KEY CHANGE: use PiModelFactory instead of ModelFactory ***
  const modelFactory = new PiModelFactory(config);

  const executor = new leafi.RunExecutor(config, store, modelFactory, email, {
    info: () => undefined,
    error: (message) => logger.error(message),
  });

  const runs = new leafi.RunService(config, store, executor, email);
  const policy = leafi.readMcpPolicy(config);

  const context = {
    config,
    flows: new leafi.FlowService(),
    library: new leafi.FlowLibrary(config),
    runs,
    runManager: new leafi.RunManager(runs, store, policy),
    store,
    providers: new leafi.ProviderService(config),
    policy,
    logger,
    results: leafi.createMcpResults(policy.maxResultBytes),
  };

  const server = leafi.createMcpServer(context);

  process.once('SIGINT', async () => {
    await context.runManager.shutdown().catch(() => {});
    await server.close().catch(() => {});
    process.exit(0);
  });
  process.once('SIGTERM', async () => {
    await context.runManager.shutdown().catch(() => {});
    await server.close().catch(() => {});
    process.exit(0);
  });

  logger.info(`[pi-backed] Starting stdio MCP server (model factory: PiModelFactory)`);
  await leafi.serveStdio(server);
}

main().catch((error) => {
  process.stderr.write(`[pi-mcp-server] fatal: ${error instanceof Error ? error.message : String(error)}\n`);
  if (error instanceof Error && error.stack) {
    process.stderr.write(`${error.stack}\n`);
  }
  process.exitCode = 1;
});