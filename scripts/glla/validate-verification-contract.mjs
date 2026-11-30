#!/usr/bin/env node
/**
 * validate-verification-contract.mjs — pre-flight a /goal verification contract
 * BEFORE submitting it, so contract-authoring defects never burn an audit round.
 *
 * WHY THIS EXISTS (measured, not theoretical) — the M3 membership-precedence goal
 * (2026-09-14) consumed three audit rounds on its own contract text while the code
 * was correct the whole time:
 *
 *   round 1  `deterministic-pre-audit` disapproved, exit 128 — the contract contained
 *            `git diff --name-only START_HEAD..HEAD`. The harness executes backticked
 *            spans as commands, and START_HEAD is a placeholder token, not a revision,
 *            so git failed and the pre-audit fast-failed with ZERO work evaluated.
 *   round 2  `shield_blocked` — the auditor emitted <approved/>, but the regression
 *            shield requires each item to be referenced in the <evidence> block by any
 *            of its top-3 longest tokens (>=5 chars). Item 8's three longest tokens were
 *            domain identifiers (find_project_constraints / get_entity_impact /
 *            run_twin_scenario, 23/17/16 chars); nothing else could outrank them and no
 *            evidence block would ever contain them. A first correction ALSO failed
 *            because stripEdgePunct keeps '.', so a path at END of item becomes
 *            "...EVIDENCE.md." and never matches.
 *   round 3  disapproved — the auditor wanted raw, inspectable output; the evidence
 *            lived in summary prose rather than a durable artifact.
 *
 * This tool runs the same logic the harness runs, locally, and reports every defect
 * with a concrete fix. It is intentionally dependency-free and mirrors the harness
 * regexes verbatim; `--check-drift` fails loudly if the installed extension moved.
 *
 * USAGE
 *   node scripts/glla/validate-verification-contract.mjs <file> [options]
 *   node scripts/glla/validate-verification-contract.mjs --check-drift
 *
 *   <file> may be a raw contract, or an objective that embeds a "Done when:" block.
 *
 * OPTIONS
 *   --no-run           do not execute declared commands (static checks only)
 *   --json             machine-readable report on stdout
 *   --strict-drift     treat an extension version mismatch as a hard failure
 *   --extension-dir DIR   override the installed extension path
 *   --check-drift      run only the mirror-drift guard and exit
 *   --quiet            suppress notes/warnings, print hard failures only
 *
 * EXIT CODES
 *   0  no hard failures (warnings may still be printed)
 *   2  hard failures — fix before submitting the contract
 *   1  usage / IO error
 */

import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';

/** Installed harness version this file mirrors. Bump deliberately. */
export const PINNED_EXTENSION_VERSION = '0.38.6';

export const DEFAULT_EXTENSION_DIR = '/home/gotcha/.pi/agent/npm/node_modules/pi-goal-list-loop-audit';

// ---------------------------------------------------------------------------
// Mirrored harness logic (pi-goal-list-loop-audit@0.38.6)
// ---------------------------------------------------------------------------

/** goal-loop-core.ts — extractVerificationContract() marker. */
export const MARKER_START = /^\s*(?:(?:done|verified)\s+when\b[^:]{0,60}:|done\b[^:]{0,60}:|verify(?:\s+when)?\s*:|verification\s*:)/i;

/** goal-loop-shield.ts — SAFE_MECHANICAL_COMMAND. */
export const SAFE_MECHANICAL_COMMAND = /^[A-Za-z0-9_./:@=+,-]+(?:[ \t]+[A-Za-z0-9_./:@=+,-]+)*$/;

/** goal-loop-shield.ts — command starter inside extractMechanicalCheckCommands(). */
export const CMD_START = /^(?:npm\s+(?:test|run\s+[\w:-]+)|bun\s+(?:test|run\s+[\w:-]+)|pnpm\s+(?:test|run\s+[\w:-]+)|yarn\s+(?:test|[\w:-]+)|tsc\b|cargo\s+(?:test|check|build)|pytest\b|python3?\s+-m\s+unittest|python3?\s+[^\s]+|go\s+test|vitest\b|jest\b|make\s+test|git\s+diff|test\s+-[a-z])/i;

const ITEM_PREFIX = /^(?:done when|verify|verified when|verification|done)\s*:\s*/i;
const BULLET_PREFIX = /^[-*•]\s+/;

/**
 * goal-loop-core.ts — split a raw objective+contract blob. A line matching the
 * marker starts the contract; everything before it is objective text.
 */
export function splitObjectiveAndContract(raw) {
  const lines = String(raw).split('\n');
  let mode = 'objective';
  const objectiveParts = [];
  const contractParts = [];
  for (const line of lines) {
    const m = line.match(MARKER_START);
    if (m) {
      mode = 'contract';
      if (!line.slice(m[0].length).trim()) continue; // bare marker line is consumed
    }
    (mode === 'objective' ? objectiveParts : contractParts).push(line);
  }
  const objective = objectiveParts.join('\n').trim();
  let contract = contractParts.join('\n').trim();
  if (!contract) contract = String(raw).trim(); // no marker: whole input is the contract
  return { objective, contract };
}

/** goal-loop-shield.ts — contractItems(): line-based item extraction. */
export function contractItems(contract) {
  return String(contract)
    .split('\n')
    .map((l) => l.trim())
    .map((l) => l.replace(ITEM_PREFIX, ''))
    .map((l) => l.replace(BULLET_PREFIX, '').replace(/^\d+[.)]\s+/, ''))
    .filter((l) => l.length > 0)
    .filter((l) => !/^out of scope\b/i.test(l))
    .filter((l) => !l.endsWith(':'))
    .filter((l) => !/^(?:done when\s+)?(?:all of\s+)?the following\b/i.test(l));
}

/** goal-loop-shield.ts — stripEdgePunct() (NOTE: '.' is kept — see the trailing-dot check). */
export function stripEdgePunct(w) {
  return w.replace(/^[^\p{L}\p{N}]+/u, '').replace(/[^\p{L}\p{N}/_.-]+$/u, '');
}

/** goal-loop-shield.ts — tokenPresent(): substring, else compound-segment match. */
export function tokenPresent(candidate, reportLower) {
  const c = candidate.toLowerCase();
  if (reportLower.includes(c)) return true;
  if (/\p{Script=Han}/u.test(c)) return reportLower.includes(c);
  const segments = c.split(/[-/]+/).filter((s) => s.length >= 3);
  return segments.length > 1 && segments.every((s) => reportLower.includes(s));
}

/** goal-loop-shield.ts — normalizeForMatch(). */
export function normalizeForMatch(s) {
  return s.toLowerCase().replace(/^[\p{P}\p{S}]+|[\p{P}\p{S}]+$/gu, '').replace(/\s+/g, ' ');
}

/** goal-loop-shield.ts — the top-3 longest (>=5 char) tokens an item is matched by. */
export function topTokens(item, n = 3) {
  return item
    .split(/[^\p{L}\p{N}_.\-/]+/u)
    .map(stripEdgePunct)
    .filter((w) => w.length >= 5)
    .sort((a, b) => b.length - a.length)
    .slice(0, n);
}

/**
 * goal-loop-shield.ts — checkRegressionShield(), local simulation.
 * Requires each item to be reachable from an evidence corpus. The corpus is built
 * from what a diligent auditor can actually paste: the declared commands, their
 * read-only output, and the repository's tracked paths.
 */
export function checkShieldCoverage(contract, corpusLower) {
  const items = contractItems(contract);
  const missing = [];
  for (const item of items) {
    const candidates = topTokens(item, 3);
    const addressed = candidates.length > 0
      ? candidates.some((c) => tokenPresent(c, corpusLower))
      : corpusLower.includes(normalizeForMatch(item));
    if (!addressed) missing.push({ item, candidates });
  }
  return { items, missing };
}

/** goal-loop-shield.ts — extractMechanicalCheckCommands(). */
export function extractMechanicalCheckCommands(contract) {
  const commands = [];
  for (const item of contractItems(contract)) {
    const backtickMatches = [...item.matchAll(/`([^`]+)`/g)];
    if (backtickMatches.length > 0) {
      for (const m of backtickMatches) {
        for (let part of m[1].trim().split(/\s*&&\s*|\s*;\s*/)) {
          part = part.trim();
          if (part && CMD_START.test(part)) commands.push(part);
        }
      }
      continue;
    }
    let candidate = item.trim();
    candidate = candidate
      .replace(/\s+(?:passes(?:\s+cleanly|\s+with\s+zero\s+errors)?|exits\s+0|returns\s+0|cleanly|completes(?:\s+successfully)?|succeeds(?:\s+cleanly)?|successfully).*$/i, '')
      .trim();
    if (CMD_START.test(candidate)) {
      for (let part of candidate.split(/\s*&&\s*|\s*;\s*/)) {
        part = part.trim();
        if (part && CMD_START.test(part)) commands.push(part);
      }
    }
  }
  return commands;
}

export function isSafeMechanicalCommand(command) {
  return SAFE_MECHANICAL_COMMAND.test(String(command).trim());
}

// ---------------------------------------------------------------------------
// Checks (each tied to an observed failure)
// ---------------------------------------------------------------------------

/** All-caps tokens that are legitimate inside a command and must not be flagged. */
const UPPERCASE_ALLOWLIST = new Set([
  'HEAD', 'ORIG_HEAD', 'FETCH_HEAD', 'MERGE_HEAD', 'REBASE_HEAD', 'CHERRY_PICK_HEAD',
  'HEAD~1', 'HEAD^', 'NULL', 'STDIN', 'STDOUT', 'STDERR', 'JSON', 'UTF8',
]);

/**
 * CHECK 1 — placeholder tokens inside a command (the round-1 failure).
 * A backticked command is executed verbatim by the deterministic pre-audit, so any
 * placeholder NAME (START_HEAD, SHA, TIP, <sha>, $VAR) is a guaranteed exit-128.
 */
export function placeholdersInCommand(command) {
  const found = [];
  if (/[<>]/.test(command)) found.push('angle-bracket placeholder');
  if (/\$\{?[A-Za-z_][A-Za-z0-9_]*\}?/.test(command)) found.push('shell variable');
  if (/\{\{/.test(command)) found.push('template placeholder');
  // Split each argument on non-identifier characters before testing, so a token that
  // merely CONTAINS a placeholder is caught too — the real round-1 offender was the
  // git range "START_HEAD..HEAD", whose placeholder segment is not the whole token.
  for (const token of String(command).split(/[ \t]+/)) {
    for (const segment of token.split(/[^A-Za-z0-9_]+/)) {
      if (!/^[A-Z][A-Z0-9_]*$/.test(segment)) continue;
      if (segment.length < 3) continue;
      if (/^[0-9A-F]{32,}$/.test(segment)) continue; // a real hex digest is not a placeholder
      if (UPPERCASE_ALLOWLIST.has(segment)) continue;
      found.push(segment);
    }
  }
  return [...new Set(found)];
}

/**
 * CHECK 2 — a path-like item ending in '.' (the round-2 follow-up failure).
 * stripEdgePunct keeps '.', so "...EVIDENCE.md." is the token and it never matches.
 */
export function hasTrailingPathDot(item) {
  if (!String(item).trim().endsWith('.')) return false;
  const tokens = String(item).split(/[^\p{L}\p{N}_.\-/]+/u).map(stripEdgePunct).filter(Boolean);
  const last = tokens[tokens.length - 1];
  return Boolean(last) && last.endsWith('.') && last.includes('/');
}

/** Read-only programs safe to execute during validation. */
const READ_ONLY_PROGRAMS = new Set(['md5sum', 'ls', 'wc', 'cat', 'grep', 'test', 'head', 'tail']);
const GIT_READ_ONLY_SUBCOMMANDS = new Set([
  'diff', 'status', 'log', 'rev-parse', 'ls-files', 'branch', 'show', 'merge-base', 'describe', 'cat-file',
]);
const GIT_MUTATING_FLAGS = /^(?:-d|-D|-m|-M|--delete|--force|-f|--set-upstream|-u)$/;

/** A command we refuse to execute (heavy suites, mutating commands). */
export function isReadOnlyCommand(program, args) {
  if (READ_ONLY_PROGRAMS.has(program)) return true;
  if (program === 'node' && args.length === 1 && args[0] === '--version') return true;
  if (program === 'git') {
    if (!GIT_READ_ONLY_SUBCOMMANDS.has(args[0])) return false;
    return !args.some((a) => GIT_MUTATING_FLAGS.test(a));
  }
  return false;
}

/**
 * Build the evidence corpus an auditor can realistically paste: tracked repo paths,
 * each declared command line (auditors quote them), and the output of declared
 * commands that are safe to run read-only here.
 */
export function buildEvidenceCorpus({ contract, cwd, run = true, timeoutMs = 20000 }) {
  const parts = [];
  const notes = [];
  try {
    parts.push(execFileSync('git', ['ls-files'], { cwd, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 }));
  } catch {
    notes.push('note: `git ls-files` unavailable — path-token coverage is weaker');
  }
  const commands = extractMechanicalCheckCommands(contract);
  const executed = [];
  for (const cmd of commands) {
    parts.push(cmd);
    const [program, ...args] = cmd.split(/[ \t]+/);
    if (!run) { notes.push(`skipped (--no-run): ${cmd}`); continue; }
    if (!isReadOnlyCommand(program, args)) {
      notes.push(`not executed (not read-only-allowlisted, the LLM auditor must run it): ${cmd}`);
      continue;
    }
    try {
      const out = execFileSync(program, args, { cwd, encoding: 'utf8', timeout: timeoutMs, maxBuffer: 64 * 1024 * 1024 });
      parts.push(out);
      executed.push({ cmd, exitCode: 0, output: out });
    } catch (error) {
      const out = `${error.stdout ?? ''}${error.stderr ?? ''}${error.message ?? ''}`;
      parts.push(out);
      executed.push({ cmd, exitCode: error.status ?? 'error', output: out });
      notes.push(`command FAILED here — the deterministic pre-audit would fast-fail: ${cmd}`);
    }
  }
  return { corpusLower: parts.join('\n').toLowerCase(), notes, commands, executed };
}

/**
 * Validate a contract. Returns hard failures (must fix), warnings, and notes.
 */
export function validateContract(contract, { cwd = process.cwd(), run = true, timeoutMs = 20000 } = {}) {
  const hardFailures = [];
  const warnings = [];
  const items = contractItems(contract);

  if (items.length === 0) {
    hardFailures.push({
      kind: 'empty-contract',
      detail: 'the contract parses to ZERO checkable items (every line was filtered as a preamble/bullet/colon-introducer)',
      fix: 'write each check as one self-contained line; do not let every line end with ":"',
    });
  }
  if (items.length > 8) {
    warnings.push({
      kind: 'too-many-items',
      detail: `${items.length} items — each item must be evidenced by the auditor, so audit cost grows linearly`,
      fix: 'merge related checks down to 3–8 items',
    });
  }

  // CHECK 1 + 3: declared commands
  const commands = extractMechanicalCheckCommands(contract);
  for (const cmd of commands) {
    const placeholders = placeholdersInCommand(cmd);
    if (placeholders.length > 0) {
      hardFailures.push({
        kind: 'placeholder-in-command',
        detail: `\`${cmd}\` contains placeholder token(s): ${placeholders.join(', ')}`,
        fix: 'backticked spans are EXECUTED verbatim by the deterministic pre-audit — substitute the real, literal value (e.g. the actual commit SHA) or move the command out of backticks into prose',
      });
    } else if (!isSafeMechanicalCommand(cmd)) {
      hardFailures.push({
        kind: 'unsafe-command-syntax',
        detail: `\`${cmd}\` is rejected by the pre-audit (only "program literal-args" is allowed)`,
        fix: 'remove &&, ||, pipes, redirects, quotes and substitutions; one program plus literal arguments. NOTE: git range shorthands (HEAD~1, HEAD^, @{u}) contain characters the safelist rejects — use a full commit SHA instead',
      });
    }
  }

  // CHECK 2: trailing-dot path tokens
  for (const item of items) {
    if (hasTrailingPathDot(item)) {
      hardFailures.push({
        kind: 'trailing-path-dot',
        detail: `item ends with a path followed by '.' → the matcher token keeps the dot and can never match: "...${item.trim().slice(-42)}"`,
        fix: 'never end an item with a path; append a short clause after it (e.g. "... .md records every phase.")',
      });
    }
  }

  // CHECK 4 + 5: shield coverage and command executability
  const corpus = buildEvidenceCorpus({ contract, cwd, run, timeoutMs });
  for (const exec of corpus.executed) {
    if (exec.exitCode !== 0) {
      hardFailures.push({
        kind: 'command-failed',
        detail: `\`${exec.cmd}\` exited ${exec.exitCode} in this repo`,
        fix: 'the deterministic pre-audit runs this first and fast-fails the whole audit — make it exit 0 or remove it',
      });
    }
  }
  const coverage = checkShieldCoverage(contract, corpus.corpusLower);
  for (const miss of coverage.missing) {
    hardFailures.push({
      kind: 'uncovered-item',
      detail: `no evidence corpus entry can match any top-3 token [${miss.candidates.join(', ') || '<none>'}]: "${miss.item.slice(0, 96)}${miss.item.length > 96 ? '…' : ''}"`,
      fix: 'give the item a token real evidence will literally contain — a repository file path, the exact command, a 32-hex digest, or "<n> passed"',
    });
  }

  return {
    items,
    commands,
    executed: corpus.executed,
    hardFailures,
    warnings,
    notes: corpus.notes,
    ok: hardFailures.length === 0,
  };
}

// ---------------------------------------------------------------------------
// Mirror drift guard
// ---------------------------------------------------------------------------

/**
 * FAIL LOUDLY if the installed extension moved past the pinned version, or if the
 * mirrored constructs are no longer present in its source. Silent drift would make
 * this validator lie.
 */
export function checkDrift(extensionDir = DEFAULT_EXTENSION_DIR) {
  const result = { ok: true, version: null, missing: [], notes: [] };
  let version;
  try {
    version = JSON.parse(fs.readFileSync(path.join(extensionDir, 'package.json'), 'utf8')).version;
  } catch {
    result.ok = null;
    result.notes.push(`extension not readable at ${extensionDir} — drift guard skipped`);
    return result;
  }
  result.version = version;
  if (version !== PINNED_EXTENSION_VERSION) {
    result.ok = false;
    result.notes.push(`installed ${version} != pinned ${PINNED_EXTENSION_VERSION} — re-verify the mirrored regexes`);
  }
  const mirrors = [
    ['extensions/goal-loop-shield.ts', 'SAFE_MECHANICAL_COMMAND = /^[A-Za-z0-9_./:@=+,-]+'],
    ['extensions/goal-loop-shield.ts', '.map(stripEdgePunct)'],
    ['extensions/goal-loop-shield.ts', '.filter((w) => w.length >= 5)'],
    ['extensions/goal-loop-shield.ts', '.slice(0, 3)'],
    ['extensions/goal-loop-shield.ts', 'function stripEdgePunct(w: string): string {'],
    ['extensions/goal-loop-shield.ts', 'function tokenPresent(candidate: string, reportLower: string): boolean {'],
    ['extensions/goal-loop-shield.ts', 'export function extractMechanicalCheckCommands(contract: string): string[] {'],
    ['extensions/goal-loop-shield.ts', 'git\\s+diff|test\\s+-[a-z]'],
    ['extensions/goal-loop-core.ts', '(?:done|verified)\\s+when\\b[^:]{0,60}:'],
  ];
  for (const [rel, literal] of mirrors) {
    const file = path.join(extensionDir, rel);
    let text;
    try {
      text = fs.readFileSync(file, 'utf8');
    } catch {
      result.missing.push(`${rel} (unreadable)`);
      continue;
    }
    if (!text.includes(literal)) result.missing.push(`${rel}: ${literal}`);
  }
  if (result.missing.length > 0) result.ok = false;
  return result;
}

// ---------------------------------------------------------------------------
// CLI
// ---------------------------------------------------------------------------

function parseArgs(argv) {
  const opts = { file: null, run: true, json: false, strictDrift: false, checkDrift: false, quiet: false, extensionDir: DEFAULT_EXTENSION_DIR };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--no-run') opts.run = false;
    else if (a === '--json') opts.json = true;
    else if (a === '--strict-drift') opts.strictDrift = true;
    else if (a === '--check-drift') opts.checkDrift = true;
    else if (a === '--quiet') opts.quiet = true;
    else if (a === '--extension-dir') opts.extensionDir = argv[++i];
    else if (a === '--help' || a === '-h') opts.help = true;
    else if (a.startsWith('-')) throw new Error(`unknown option: ${a}`);
    else opts.file = a;
  }
  return opts;
}

const HELP = `validate-verification-contract.mjs — pre-flight a /goal verification contract

usage: node scripts/glla/validate-verification-contract.mjs <file> [--no-run|--json|--quiet]
       node scripts/glla/validate-verification-contract.mjs --check-drift [--strict-drift]

exit: 0 acceptable · 2 hard failures · 1 usage error
`;

function main(argv) {
  let opts;
  try {
    opts = parseArgs(argv);
  } catch (error) {
    process.stderr.write(`${error.message}\n${HELP}`);
    return 1;
  }
  if (opts.help) { process.stdout.write(HELP); return 0; }

  const drift = checkDrift(opts.extensionDir);
  if (opts.checkDrift) {
    if (opts.json) process.stdout.write(`${JSON.stringify(drift, null, 2)}\n`);
    else {
      process.stdout.write(`mirror drift check: ${drift.ok === null ? 'SKIPPED' : drift.ok ? 'OK' : 'FAILED'}\n`);
      if (drift.version) process.stdout.write(`  installed: ${drift.version} (pinned ${PINNED_EXTENSION_VERSION})\n`);
      for (const n of drift.notes) process.stdout.write(`  note: ${n}\n`);
      for (const m of drift.missing) process.stdout.write(`  missing mirror: ${m}\n`);
    }
    return drift.ok === false ? 2 : 0;
  }

  if (!opts.file) { process.stderr.write(`missing <file>\n${HELP}`); return 1; }
  let raw;
  try {
    raw = fs.readFileSync(opts.file, 'utf8');
  } catch (error) {
    process.stderr.write(`cannot read ${opts.file}: ${error.message}\n`);
    return 1;
  }

  const { contract } = splitObjectiveAndContract(raw);
  const report = validateContract(contract, { cwd: process.cwd(), run: opts.run });
  if (drift.ok === false && opts.strictDrift) {
    report.hardFailures.push({ kind: 'mirror-drift', detail: drift.notes.join('; '), fix: 're-verify the mirrored regexes against the installed extension' });
    report.ok = false;
  }

  if (opts.json) {
    process.stdout.write(`${JSON.stringify({ ...report, drift }, null, 2)}\n`);
    return report.ok ? 0 : 2;
  }

  printText(report, drift, opts);
  return report.ok ? 0 : 2;
}

function printText(report, drift, opts) {
  const out = [];
  out.push(`items: ${report.items.length}   declared commands: ${report.commands.length}   mirror: ${drift.version ?? 'n/a'}${drift.ok === false ? ' (DRIFT)' : ''}`);
  if (!opts.quiet) {
    for (const note of report.notes) out.push(`  ${note}`);
    for (const w of report.warnings) out.push(`  WARN ${w.kind}: ${w.detail}\n       fix: ${w.fix}`);
  }
  if (report.hardFailures.length === 0) {
    out.push('RESULT: OK — no hard failures; the deterministic pre-audit and regression shield can both be satisfied.');
  } else {
    out.push(`RESULT: ${report.hardFailures.length} HARD FAILURE(S) — fix before submitting:`);
    report.hardFailures.forEach((f, i) => {
      out.push(`  ${i + 1}. [${f.kind}] ${f.detail}`);
      out.push(`     fix: ${f.fix}`);
    });
  }
  process.stdout.write(`${out.join('\n')}\n`);
}

const invokedDirectly = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname);
if (invokedDirectly) process.exit(main(process.argv.slice(2)));
