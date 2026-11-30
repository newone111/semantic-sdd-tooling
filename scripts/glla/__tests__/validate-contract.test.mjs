/**
 * Regression tests for validate-verification-contract.mjs.
 *
 * The fixtures under ./fixtures/ are the REAL contracts from the M3
 * membership-precedence goal (2026-09-14) that each cost an audit round:
 *
 *   round1-placeholder.contract.md   -> deterministic pre-audit exit 128 (START_HEAD executed literally)
 *   round2-uncovered-item.contract.md-> regression shield blocked an <approved/> (top-3 tokens were tool names)
 *   round3-trailing-dot.contract.md  -> a path at end of item keeps its '.' and never matches
 *   approved-v4.contract.md          -> the contract that finally passed all four gates
 *
 * If these tests pass, the same class of failure cannot reach the auditor unnoticed.
 *
 * Run: node --test scripts/glla/__tests__/
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

import {
  PINNED_EXTENSION_VERSION,
  checkDrift,
  contractItems,
  hasTrailingPathDot,
  placeholdersInCommand,
  splitObjectiveAndContract,
  validateContract,
} from '../validate-verification-contract.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..', '..');
const FIXTURE_DIR = path.join(HERE, 'fixtures');

const fixture = (name) => fs.readFileSync(path.join(FIXTURE_DIR, name), 'utf8');
const kinds = (report) => report.hardFailures.map((f) => f.kind);
const isTracked = (relPath) => {
  try {
    execFileSync('git', ['ls-files', '--error-unmatch', relPath], { cwd: REPO_ROOT, stdio: 'pipe' });
    return true;
  } catch {
    return false;
  }
};

// ---------------------------------------------------------------- unit checks

test('placeholdersInCommand: the real round-1 range "START_HEAD..HEAD" is caught', () => {
  const found = placeholdersInCommand('git diff --name-only START_HEAD..HEAD');
  assert.ok(found.includes('START_HEAD'), `expected START_HEAD in ${JSON.stringify(found)}`);
});

test('placeholdersInCommand: a real 40-hex sha is NOT a placeholder (no false positive)', () => {
  assert.deepEqual(placeholdersInCommand('git diff --name-only fd861dab22202b821e5e7d751ea312eedf77c8be..HEAD'), []);
});

test('placeholdersInCommand: allowed refs and flags are not flagged', () => {
  assert.deepEqual(placeholdersInCommand('git diff --name-only HEAD~1..HEAD'), []);
  assert.deepEqual(placeholdersInCommand('git status --porcelain'), []);
});

test('placeholdersInCommand: <angle>, $VAR and {{template}} forms are caught', () => {
  assert.ok(placeholdersInCommand('git diff --name-only <sha>..HEAD').length > 0);
  assert.ok(placeholdersInCommand('git diff --name-only $BASE_SHA..HEAD').length > 0);
  assert.ok(placeholdersInCommand('git diff --name-only {{base}}..HEAD').length > 0);
});

test('hasTrailingPathDot: a path at end of item is caught, ordinary prose is not', () => {
  assert.equal(hasTrailingPathDot('see docs/implementation/week-4/EVIDENCE.md.'), true);
  assert.equal(hasTrailingPathDot('the mutation was fully reverted.'), false);
  assert.equal(hasTrailingPathDot('recorded in docs/x/EVIDENCE.md records every phase.'), false);
});

test('contractItems: preambles, bullets, numbering, colon-introducers and Out of scope are handled', () => {
  const items = contractItems(
    [
      'Done when:',
      '- first check',
      '2. second check',
      'Out of scope: anything else',
      'All of the following are true:',
      'third check',
      '',
    ].join('\n'),
  );
  assert.deepEqual(items, ['first check', 'second check', 'third check']);
});

test('splitObjectiveAndContract: objective text stays out of the contract', () => {
  const { objective, contract } = splitObjectiveAndContract(
    'Do the thing.\nDone when: `git status --porcelain` exits 0.',
  );
  assert.equal(objective, 'Do the thing.');
  assert.match(contract, /git status --porcelain/);
});

// ------------------------------------------------- historical failure fixtures

test('FIXTURE round1: placeholder command is a hard failure (pre-audit exit 128)', () => {
  const report = validateContract(fixture('round1-placeholder.contract.md'), { cwd: REPO_ROOT, run: false });
  assert.ok(kinds(report).includes('placeholder-in-command'), `kinds=${kinds(report)}`);
  assert.equal(report.ok, false);
});

test('FIXTURE round2: an item whose top-3 tokens no evidence block can contain is a hard failure', () => {
  const report = validateContract(fixture('round2-uncovered-item.contract.md'), { cwd: REPO_ROOT, run: false });
  assert.ok(kinds(report).includes('uncovered-item'), `kinds=${kinds(report)}`);
  const uncovered = report.hardFailures.find((f) => f.kind === 'uncovered-item');
  assert.match(uncovered.detail, /find_project_constraints|get_entity_impact|run_twin_scenario/);
  // the real SHA in this fixture must NOT be misreported as a placeholder
  assert.ok(!kinds(report).includes('placeholder-in-command'), `kinds=${kinds(report)}`);
});

test('FIXTURE round3: a path ending an item is a hard failure (trailing dot is kept by the matcher)', () => {
  const report = validateContract(fixture('round3-trailing-dot.contract.md'), { cwd: REPO_ROOT, run: false });
  assert.ok(kinds(report).includes('trailing-path-dot'), `kinds=${kinds(report)}`);
});

test('FIXTURE empty: a contract that parses to zero items is a hard failure', () => {
  const report = validateContract(fixture('empty.contract.md'), { cwd: REPO_ROOT, run: false });
  assert.ok(kinds(report).includes('empty-contract'), `kinds=${kinds(report)}`);
});

// ------------------------------------------------------------- happy paths

test('FIXTURE approved-synthetic: a well-formed contract passes with no hard failures', () => {
  const report = validateContract(fixture('approved-synthetic.contract.md'), { cwd: REPO_ROOT, run: true });
  assert.deepEqual(report.hardFailures, []);
  assert.equal(report.ok, true);
});

test('FIXTURE approved-v4: the contract that passed all four audits still validates', (t) => {
  const evidenceDoc = 'docs/implementation/project-twin/week-4/FINAL_M3_MEMBERSHIP_PRECEDENCE_EVIDENCE.md';
  if (!isTracked(evidenceDoc)) {
    // On a branch that predates the Week-4 merge this artifact does not exist yet,
    // so coverage cannot be computed the way the auditor would see it.
    t.skip(`${evidenceDoc} is not tracked on this branch`);
    return;
  }
  const report = validateContract(fixture('approved-v4.contract.md'), { cwd: REPO_ROOT, run: true });
  assert.deepEqual(report.hardFailures, []);
  assert.equal(report.ok, true);
});

test('--no-run skips execution entirely', () => {
  const report = validateContract(fixture('approved-synthetic.contract.md'), { cwd: REPO_ROOT, run: false });
  assert.deepEqual(report.executed, []);
});

// ------------------------------------------------------------- drift guard

test('mirror drift guard: reported OK or explicitly skipped (never silently green)', () => {
  const drift = checkDrift();
  assert.notEqual(drift.ok, false, `drift=${JSON.stringify(drift)}`);
  if (drift.ok === true) assert.equal(drift.version, PINNED_EXTENSION_VERSION);
});
