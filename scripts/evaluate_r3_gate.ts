#!/usr/bin/env ts-node
/**
 * ARCH-GATE-001: Production caller for evaluateR3Gate().
 *
 * This script provides a runtime entry point for R3 gate evaluation outside
 * the test harness. It is intended for CI/release pipelines that need to
 * verify safe-tier AC compliance before deployment.
 *
 * Usage:
 *   ts-node scripts/evaluate_r3_gate.ts [--bindings <path>] [--spec-sha <sha>]
 *
 * The script loads bindings from a JSON file (default: .evidence/core-engine/R3/v4.5/R3-900/bindings.json)
 * and evaluates them against the current repo HEAD. Output is a structured
 * GateVerdict JSON written to stdout.
 *
 * Exit codes:
 *   0 — READY (all safe-tier ACs pass, no blockers)
 *   1 — NOT_READY (safe-tier gaps, blockers, or stale evidence)
 *   2 — Configuration error (missing bindings file, invalid JSON)
 */

import * as fs from 'fs';
import * as path from 'path';
import { execSync } from 'child_process';
import {
  evaluateR3Gate,
  type GateInput,
  type SafeAcInput,
} from '../services/twin-context/src/gate/r3GateRunner';

interface CliArgs {
  bindingsPath: string;
  specSha: string;
}

function parseArgs(argv: string[]): CliArgs {
  const args: CliArgs = {
    bindingsPath: '.evidence/core-engine/R3/v4.5/R3-900/bindings.json',
    specSha: '',
  };

  for (let i = 2; i < argv.length; i++) {
    if (argv[i] === '--bindings' && argv[i + 1]) {
      args.bindingsPath = argv[++i];
    } else if (argv[i] === '--spec-sha' && argv[i + 1]) {
      args.specSha = argv[++i];
    }
  }

  return args;
}

function getRepoHead(): string {
  try {
    return execSync('git rev-parse HEAD', { encoding: 'utf-8' }).trim();
  } catch {
    console.error('[ARCH-GATE-001] WARNING: Could not determine git HEAD');
    return 'unknown';
  }
}

function loadBindings(bindingsPath: string): Record<string, SafeAcInput> {
  const resolved = path.resolve(bindingsPath);
  if (!fs.existsSync(resolved)) {
    console.error(`[ARCH-GATE-001] ERROR: Bindings file not found: ${resolved}`);
    process.exit(2);
  }

  try {
    const raw = fs.readFileSync(resolved, 'utf-8');
    return JSON.parse(raw) as Record<string, SafeAcInput>;
  } catch (err) {
    console.error(`[ARCH-GATE-001] ERROR: Invalid JSON in bindings file: ${(err as Error).message}`);
    process.exit(2);
  }
}

function main(): void {
  const args = parseArgs(process.argv);
  const repoHead = getRepoHead();
  const specSha = args.specSha || repoHead;
  const bindings = loadBindings(args.bindingsPath);

  const input: GateInput = {
    safeAcRegistry: bindings,
    specSha256: specSha,
    repoHead,
    enforceFingerprint: true,
  };

  const verdict = evaluateR3Gate(input);

  // Structured output to stdout
  console.log(JSON.stringify(verdict, null, 2));

  // Exit code based on verdict
  if (verdict.status === 'READY') {
    process.exit(0);
  } else {
    process.exit(1);
  }
}

main();