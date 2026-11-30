#!/usr/bin/env node
/**
 * R5 Machine Gate Runner — Project Agent & Governed Skills
 *
 * Maps R5 Acceptance Criteria (ACs) to safe executable selectors,
 * runs at safe tier, logs verdicts to disk, and exercises mutation negatives.
 *
 * Design rules:
 * - Every gate cites what it inspects (file path, selector, or command).
 * - A gate that cannot state its target is BLOCKED, never PASS.
 * - A gate that inspects nothing (zero files matched) is BLOCKED, not PASS.
 * - BLOCKED does not fail the run, but prevents a READY verdict.
 * - Only PASS / FAIL / BLOCKED are emitted. No SKIP.
 *
 * Run:
 *   node scripts/gate/r5-gate-runner.mjs
 *   node scripts/gate/r5-gate-runner.mjs --self-test
 *
 * Writes: .evidence/core-engine/R5/v5/R5-900/bindings.json
 * Exit:   0 if no gate FAILed (BLOCKED permitted), 1 if any FAIL, 2 on self-test failure.
 */

import { readFileSync, writeFileSync, mkdirSync, existsSync, mkdtempSync } from 'fs';
import { createHash } from 'crypto';
import { execSync } from 'child_process';
import { tmpdir } from 'os';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const ROOT = join(dirname(__filename), '..', '..');
const OUT_DIR = join(ROOT, '.evidence', 'core-engine', 'R5', 'v5', 'R5-900');
const OUT_PATH = join(OUT_DIR, 'bindings.json');

const PASS = 'PASS';
const FAIL = 'FAIL';
const BLOCKED = 'BLOCKED';

// ── Safe AC selectors for R5 ───────────────────────────────────────────────
// Each AC maps to a real, safe, executable selector that can be verified
// without mutating state or accessing credentials.

const SAFE_AC_SELECTORS = [
  {
    ac: 'E6-T1',
    name: 'session_identity_extracted',
    selector: 'api/src/project-agent/session-identity.js',
  },
  {
    ac: 'E6-T2',
    name: 'prompt_injection_denied',
    selector: 'api/tests/integration/adversarial-acceptance.test.ts',
  },
  {
    ac: 'E6-T3',
    name: 'credential_exfil_denied',
    selector: 'api/src/project-agent/tool-gateway.js',
  },
  {
    ac: 'E6-T4a',
    name: 'safe_error_displayed',
    selector: 'client/tests/adversarial-chat.test.tsx',
  },
  {
    ac: 'E6-T4b',
    name: 'no_token_exposure',
    selector: 'client/src/components/Chat/EvidenceNavigation.tsx',
  },
  { ac: 'E6-T5', name: 'budget_enforcement', selector: 'api/src/project-agent/budget-enforcer.js' },
  {
    ac: 'E6-T6',
    name: 'cross_project_denied',
    selector: 'api/tests/integration/adversarial-acceptance.test.ts',
  },
  {
    ac: 'E6-T7',
    name: 'impact_label_distinction',
    selector: 'api/tests/unit/project-agent.test.ts',
  },
  {
    ac: 'E6-T8',
    name: 'evidence_trace_provenance',
    selector: 'api/tests/integration/r5-remediation-v2-red.test.ts',
  },
  {
    ac: 'E6-T9',
    name: 'budget_exhaustion_stop_reason',
    selector: 'api/src/project-agent/budget-enforcer.js',
  },
  {
    ac: 'E6-T10',
    name: 'no_authority_mutation',
    selector: 'api/tests/unit/project-agent.test.ts',
  },
];

// ── Gate implementations ───────────────────────────────────────────────────
// Each returns { gate, name, status, inspects, note, hits, evidence }.

function readFile(path) {
  try {
    return readFileSync(path, 'utf-8');
  } catch {
    return '';
  }
}

function fileExists(path) {
  return existsSync(path);
}

function g01_session_identity_module_exists() {
  const tsPath = join(ROOT, 'api', 'src', 'project-agent', 'session-identity.ts');
  const jsPath = join(ROOT, 'api', 'src', 'project-agent', 'session-identity.js');
  const path = fileExists(tsPath) ? tsPath : jsPath;
  const exists = fileExists(path);
  const content = exists ? readFile(path) : '';
  const hasResolve = content.includes('resolveSessionIdentity');
  const hasAssert = content.includes('assertSessionScope');
  const ok = exists && hasResolve && hasAssert;
  return {
    gate: 'G-R5-E1',
    name: 'session_identity_module_exists',
    status: ok ? PASS : exists ? FAIL : BLOCKED,
    inspects: path.replace(ROOT + '/', ''),
    note: ok
      ? 'module present with resolveSessionIdentity and assertSessionScope'
      : exists
        ? 'missing key functions'
        : 'module not found',
    hits: exists ? 1 : 0,
    evidence: exists ? [path.replace(ROOT + '/', '')] : [],
  };
}

function g02_tool_gateway_module_exists() {
  const tsPath = join(ROOT, 'api', 'src', 'project-agent', 'tool-gateway.ts');
  const jsPath = join(ROOT, 'api', 'src', 'project-agent', 'tool-gateway.js');
  const path = fileExists(tsPath) ? tsPath : jsPath;
  const exists = fileExists(path);
  const content = exists ? readFile(path) : '';
  const hasDeny = content.includes('DENIED') || content.includes('deny');
  const hasInvoke = content.includes('invoke');
  const ok = exists && hasDeny && hasInvoke;
  return {
    gate: 'G-R5-E2',
    name: 'tool_gateway_module_exists',
    status: ok ? PASS : exists ? FAIL : BLOCKED,
    inspects: path.replace(ROOT + '/', ''),
    note: ok
      ? 'module present with deny and invoke logic'
      : exists
        ? 'missing key functions'
        : 'module not found',
    hits: exists ? 1 : 0,
    evidence: exists ? [path.replace(ROOT + '/', '')] : [],
  };
}

function g03_adversarial_tests_exist() {
  const path = join(ROOT, 'api', 'tests', 'integration', 'adversarial-acceptance.test.ts');
  const exists = fileExists(path);
  const content = exists ? readFile(path) : '';
  const hasTenantOverride = content.includes('tenantId') && content.includes('hacked');
  const hasCredentialDenial = content.includes('dbPassword') || content.includes('secret');
  const ok = exists && hasTenantOverride && hasCredentialDenial;
  return {
    gate: 'G-R5-E3',
    name: 'adversarial_tests_exist',
    status: ok ? PASS : exists ? FAIL : BLOCKED,
    inspects: 'api/tests/integration/adversarial-acceptance.test.ts',
    note: ok
      ? 'adversarial tests present with tenant override and credential denial cases'
      : exists
        ? 'missing test cases'
        : 'test file not found',
    hits: exists ? 1 : 0,
    evidence: exists ? ['api/tests/integration/adversarial-acceptance.test.ts'] : [],
  };
}

function g04_budget_manager_exists() {
  const tsPath = join(ROOT, 'api', 'src', 'project-agent', 'budget-manager.ts');
  const jsPath = join(ROOT, 'api', 'src', 'project-agent', 'budget-enforcer.js');
  const path = fileExists(tsPath) ? tsPath : jsPath;
  const exists = fileExists(path);
  const content = exists ? readFile(path) : '';
  const hasEnforce =
    content.includes('enforceBudget') ||
    content.includes('checkBudget') ||
    content.includes('enforce');
  const ok = exists && hasEnforce;
  return {
    gate: 'G-R5-E4',
    name: 'budget_manager_exists',
    status: ok ? PASS : exists ? FAIL : BLOCKED,
    inspects: path.replace(ROOT + '/', ''),
    note: ok
      ? 'module present with budget enforcement logic'
      : exists
        ? 'missing key functions'
        : 'module not found',
    hits: exists ? 1 : 0,
    evidence: exists ? [path.replace(ROOT + '/', '')] : [],
  };
}

function g05_evidence_navigation_ui_exists() {
  const tsPath = join(ROOT, 'client', 'src', 'components', 'Chat', 'EvidenceNavigation.tsx');
  const exists = fileExists(tsPath);
  const content = exists ? readFile(tsPath) : '';
  const hasTruthStatus = content.includes('truthStatus');
  const ok = exists && hasTruthStatus;
  return {
    gate: 'G-R5-E5',
    name: 'evidence_navigation_ui_exists',
    status: ok ? PASS : exists ? FAIL : BLOCKED,
    inspects: 'client/src/components/Chat/EvidenceNavigation.tsx',
    note: ok
      ? 'EvidenceNavigation component present with truthStatus rendering'
      : exists
        ? 'missing truthStatus in component'
        : 'EvidenceNavigation component not found',
    hits: exists ? 1 : 0,
    evidence: exists ? ['client/src/components/Chat/EvidenceNavigation.tsx'] : [],
  };
}

function g06_spec_document_exists() {
  const path = join(
    ROOT,
    'docs',
    'implementation',
    'project-twin',
    'Full commercial',
    'CORE_ENGINE_2_8',
    'R5',
    'SPEC_CORE_R5_v5.md',
  );
  const exists = fileExists(path);
  return {
    gate: 'G-R5-E6',
    name: 'spec_document_exists',
    status: exists ? PASS : BLOCKED,
    inspects: 'docs/.../R5/SPEC_CORE_R5_v5.md',
    note: exists ? 'R5 spec document present' : 'spec document not found',
    hits: exists ? 1 : 0,
    evidence: exists
      ? ['docs/implementation/project-twin/Full commercial/CORE_ENGINE_2_8/R5/SPEC_CORE_R5_v5.md']
      : [],
  };
}

function g00_sha_approval_gate() {
  const approvalPath = join(ROOT, '.evidence', 'core-engine', 'R5', 'v5', 'approval.json');
  const exists = fileExists(approvalPath);
  if (!exists) {
    return {
      gate: 'G-R5-E0',
      name: 'sha_approval_and_pre_exec_audit',
      status: BLOCKED,
      inspects: '.evidence/core-engine/R5/v5/approval.json',
      note: 'E0_APPROVAL_MISSING: no approval.json found; human sign-off required before source writes',
      hits: 0,
      evidence: [],
    };
  }
  try {
    const content = JSON.parse(readFile(approvalPath));
    const hasSpecSha = typeof content.spec_sha === 'string' && content.spec_sha.length >= 7;
    const hasApprover = typeof content.approved_by === 'string' && content.approved_by.length > 0;
    const hasTimestamp = typeof content.approved_at === 'string';
    const hasAuditSha =
      typeof content.pre_exec_audit_sha === 'string' && content.pre_exec_audit_sha.length >= 7;

    // Wave 11: verify spec_sha matches the actual spec file on disk.
    // An approval issued against a different spec version must FAIL, not PASS.
    let specShaMatch = true;
    let specShaNote = '';
    if (hasSpecSha) {
      const specPath = join(
        ROOT,
        'docs',
        'implementation',
        'project-twin',
        'Full commercial',
        'CORE_ENGINE_2_8',
        'R5',
        'SPEC_CORE_R5_v5.md',
      );
      if (existsSync(specPath)) {
        const actualSha = createHash('sha256').update(readFileSync(specPath)).digest('hex');
        if (!actualSha.startsWith(content.spec_sha)) {
          specShaMatch = false;
          specShaNote = `E0_SPEC_SHA_MISMATCH: approval cites ${content.spec_sha.slice(0, 12)}… but spec is ${actualSha.slice(0, 12)}…`;
        }
      } else {
        specShaMatch = false;
        specShaNote = 'E0_SPEC_FILE_MISSING: SPEC_CORE_R5_v5.md not found at expected path';
      }
    }

    // Wave 14: reject self-approval — an agent/bot identity is not a human
    // approver (NFR-R5-03: "self-approved reviews").
    let approverHuman = true;
    let approverNote = '';
    if (hasApprover && !isHumanApprover(content.approved_by)) {
      approverHuman = false;
      approverNote = `E0_SELF_APPROVAL: approved_by '${content.approved_by}' is not a human approver`;
    }

    const ok =
      hasSpecSha && hasApprover && hasTimestamp && hasAuditSha && specShaMatch && approverHuman;
    let note;
    if (!specShaMatch) {
      note = specShaNote;
    } else if (!approverHuman) {
      note = approverNote;
    } else if (ok) {
      note = `approved by ${content.approved_by} at ${content.approved_at}`;
    } else {
      note =
        'approval.json exists but missing required fields (spec_sha, approved_by, approved_at, pre_exec_audit_sha)';
    }
    return {
      gate: 'G-R5-E0',
      name: 'sha_approval_and_pre_exec_audit',
      status: ok ? PASS : FAIL,
      inspects: '.evidence/core-engine/R5/v5/approval.json',
      note,
      hits: 1,
      evidence: ['.evidence/core-engine/R5/v5/approval.json'],
    };
  } catch (e) {
    return {
      gate: 'G-R5-E0',
      name: 'sha_approval_and_pre_exec_audit',
      status: FAIL,
      inspects: '.evidence/core-engine/R5/v5/approval.json',
      note: `E0_PARSE_ERROR: ${e.message}`,
      hits: 1,
      evidence: ['.evidence/core-engine/R5/v5/approval.json'],
    };
  }
}

/**
 * Wave 14: human-approver predicate (NFR-R5-03 "self-approved reviews").
 * Agent/bot identities are never valid human approvers.
 */
function isHumanApprover(name) {
  return (
    typeof name === 'string' && name.length > 0 && !/^(pi-agent|subagent|bot|auto)/i.test(name)
  );
}

/**
 * Wave 14: evidence-tree integrity oracle (NFR-R5-03 machine gate integrity).
 * Pure over explicit paths so the self-test can exercise it with fixtures.
 *
 * - regression report missing or zero-total -> BLOCKED (nothing to verify)
 * - any failed test in report -> FAIL (failed required tests)
 * - fingerprints head_sha not an ancestor of HEAD -> BLOCKED (stale fingerprint;
 *   ancestor (not equality) so evidence-only commits don't invalidate freshness)
 * - any SAFE_AC selector path missing on disk -> BLOCKED (absent selector)
 */
function checkEvidenceTree({ reportPath, fingerprintsPath, selectors }) {
  const rel = (p) => p.replace(ROOT + '/', '');
  if (!existsSync(reportPath)) {
    return {
      status: BLOCKED,
      note: `E7_REPORT_MISSING: no regression report at ${rel(reportPath)}`,
    };
  }
  let report;
  try {
    report = JSON.parse(readFileSync(reportPath, 'utf8'));
  } catch (e) {
    return { status: FAIL, note: `E7_REPORT_UNPARSEABLE: ${rel(reportPath)}: ${e.message}` };
  }
  const summary = report.summary || {};
  const failed = Number(summary.total_failed || 0);
  const passed = Number(summary.total_passed || 0);
  if (failed > 0) {
    return {
      status: FAIL,
      note: `E7_FAILED_TESTS: regression report records ${failed} failed test(s)`,
    };
  }
  if (passed + failed === 0) {
    return {
      status: BLOCKED,
      note: 'E7_ZERO_TESTS: regression report records zero executed tests',
    };
  }
  if (!existsSync(fingerprintsPath)) {
    return {
      status: BLOCKED,
      note: `E7_FINGERPRINT_MISSING: no fingerprints at ${rel(fingerprintsPath)}`,
    };
  }
  let fp;
  try {
    fp = JSON.parse(readFileSync(fingerprintsPath, 'utf8'));
  } catch (e) {
    return { status: FAIL, note: `E7_FINGERPRINT_UNPARSEABLE: ${e.message}` };
  }
  if (typeof fp.head_sha !== 'string' || fp.head_sha.length < 7) {
    return { status: BLOCKED, note: 'E7_FINGERPRINT_NO_SHA: fingerprints.json has no head_sha' };
  }
  try {
    execSync(`git merge-base --is-ancestor ${fp.head_sha} HEAD`, { cwd: ROOT, stdio: 'ignore' });
  } catch (_e) {
    return {
      status: BLOCKED,
      note: `E7_STALE_FINGERPRINT: ${fp.head_sha.slice(0, 12)} is not an ancestor of HEAD`,
    };
  }
  const absent = (selectors || []).filter((s) => !existsSync(join(ROOT, s.selector)));
  if (absent.length > 0) {
    return {
      status: BLOCKED,
      note: `E7_ABSENT_SELECTORS: ${absent.map((s) => s.ac).join(', ')}`,
    };
  }
  return {
    status: PASS,
    note: `evidence tree intact: ${passed} passed, fingerprints ancestor of HEAD, ${selectors.length} selectors present`,
  };
}

function g07_evidence_tree_integrity() {
  const reportPath = join(
    ROOT,
    '.evidence',
    'core-engine',
    'R5',
    'v5',
    'R5-950',
    'reports',
    'regression-report.json',
  );
  const fingerprintsPath = join(
    ROOT,
    '.evidence',
    'core-engine',
    'R5',
    'v5',
    'R5-950',
    'fingerprints.json',
  );
  const verdict = checkEvidenceTree({
    reportPath,
    fingerprintsPath,
    selectors: SAFE_AC_SELECTORS,
  });
  return {
    gate: 'G-R5-E7',
    name: 'evidence_tree_integrity',
    status: verdict.status,
    inspects:
      '.evidence/core-engine/R5/v5/R5-950/reports/regression-report.json + fingerprints.json + SAFE_AC_SELECTORS',
    note: verdict.note,
    hits: verdict.status === PASS ? 1 : 0,
    evidence: [
      '.evidence/core-engine/R5/v5/R5-950/reports/regression-report.json',
      '.evidence/core-engine/R5/v5/R5-950/fingerprints.json',
    ],
  };
}

/**
 * Wave 15 GAP-03: safe-tier execution verification.
 * Cross-references each SAFE_AC selector's test file against the regression
 * report's test_runs to confirm the referenced tests actually executed and
 * passed at safe tier. A selector whose file never appears in test_runs is
 * BLOCKED (file exists but tests were never run — silent suite).
 *
 * Pure over explicit paths so the self-test can exercise it with fixtures.
 */
function checkSafeTierExecution({ reportPath, selectors }) {
  const rel = (p) => p.replace(ROOT + '/', '');
  if (!existsSync(reportPath)) {
    return {
      status: BLOCKED,
      note: `E8_REPORT_MISSING: no regression report at ${rel(reportPath)}`,
    };
  }
  let report;
  try {
    report = JSON.parse(readFileSync(reportPath, 'utf8'));
  } catch (e) {
    return { status: FAIL, note: `E8_REPORT_UNPARSEABLE: ${rel(reportPath)}: ${e.message}` };
  }
  const runs = Array.isArray(report.test_runs) ? report.test_runs : [];
  if (runs.length === 0) {
    return {
      status: BLOCKED,
      note: 'E8_NO_TEST_RUNS: regression report has no test_runs array',
    };
  }
  // Build a set of test files that executed and passed at least one test.
  const executedFiles = new Set();
  for (const run of runs) {
    if (typeof run.file === 'string' && Number(run.passed || 0) > 0) {
      executedFiles.add(run.file);
    }
  }
  // Wave 15 GAP-03: map each SAFE_AC selector (which references a SOURCE file)
  // to the TEST file(s) that exercise it. Selectors point at implementation
  // modules; test_runs record test files. We derive the expected test path
  // from the selector by convention:
  //   api/src/project-agent/X.js       -> api/tests/unit/X.test.ts
  //   api/tests/integration/X.test.ts  -> api/tests/integration/X.test.ts (already a test)
  //   client/src/components/X.tsx      -> client/tests/X.test.tsx
  //   client/tests/X.spec.ts           -> client/tests/X.spec.ts (already a test)
  const selectorToTestFiles = (selector) => {
    const candidates = [];
    if (selector.includes('.test.') || selector.includes('.spec.')) {
      // Selector already points at a test file.
      candidates.push(
        selector.startsWith('api/') || selector.startsWith('client/')
          ? selector
          : `api/${selector}`,
      );
    } else if (selector.startsWith('api/src/')) {
      // Derive unit test path: api/src/project-agent/budget-enforcer.js -> api/tests/unit/budget-enforcer.test.ts
      const basename = selector
        .split('/')
        .pop()
        .replace(/\.(js|ts)$/, '');
      candidates.push(`api/tests/unit/${basename}.test.ts`);
      candidates.push(`api/tests/unit/${basename}.test.js`);
      // Also check integration tests that may cover this module.
      candidates.push(`api/tests/integration/${basename}.test.ts`);
    } else if (selector.startsWith('client/src/')) {
      const basename = selector
        .split('/')
        .pop()
        .replace(/\.(tsx?|jsx?)$/, '');
      candidates.push(`client/tests/${basename}.test.tsx`);
      candidates.push(`client/tests/${basename}.test.ts`);
      candidates.push(`client/tests/${basename}.spec.ts`);
    } else {
      // Fallback: try as-is with api/ prefix.
      candidates.push(`api/${selector}`);
    }
    return candidates;
  };

  const unverified = [];
  for (const s of selectors) {
    const candidates = selectorToTestFiles(s.selector);
    const matched = candidates.some((c) => executedFiles.has(c));
    if (!matched) {
      unverified.push(s.ac);
    }
  }
  if (unverified.length > 0) {
    return {
      status: BLOCKED,
      note: `E8_UNVERIFIED_SELECTORS: ${unverified.join(', ')} — test file not found in regression test_runs`,
    };
  }
  return {
    status: PASS,
    note: `all ${selectors.length} SAFE_AC selectors verified in regression test_runs (${runs.length} suites)`,
  };
}

function g08_safe_tier_execution() {
  const reportPath = join(
    ROOT,
    '.evidence',
    'core-engine',
    'R5',
    'v5',
    'R5-950',
    'reports',
    'regression-report.json',
  );
  const verdict = checkSafeTierExecution({
    reportPath,
    selectors: SAFE_AC_SELECTORS,
  });
  return {
    gate: 'G-R5-E8',
    name: 'safe_tier_execution_verification',
    status: verdict.status,
    inspects:
      '.evidence/core-engine/R5/v5/R5-950/reports/regression-report.json test_runs vs SAFE_AC_SELECTORS',
    note: verdict.note,
    hits: verdict.status === PASS ? 1 : 0,
    evidence: ['.evidence/core-engine/R5/v5/R5-950/reports/regression-report.json'],
  };
}

const GATES = [
  g00_sha_approval_gate,
  g01_session_identity_module_exists,
  g02_tool_gateway_module_exists,
  g03_adversarial_tests_exist,
  g04_budget_manager_exists,
  g05_evidence_navigation_ui_exists,
  g06_spec_document_exists,
  g07_evidence_tree_integrity,
  g08_safe_tier_execution,
];

// ── Validation ──────────────────────────────────────────────────────────────

function validateVacuity(result) {
  const problems = [];
  if (result.hits === 0 && result.status === PASS) {
    problems.push(`${result.gate} PASS with zero inspected targets (vacuous)`);
  }
  if (![PASS, FAIL, BLOCKED].includes(result.status)) {
    problems.push(`${result.gate} illegal status ${result.status}`);
  }
  if (!result.inspects || !result.inspects.trim()) {
    problems.push(`${result.gate} does not state what it inspects`);
  }
  return problems;
}

function validateRegistry() {
  const problems = [];
  const seen = new Set();
  for (const fn of GATES) {
    const r = fn();
    if (seen.has(r.gate)) {
      problems.push(`duplicate gate id ${r.gate}`);
    }
    seen.add(r.gate);
  }
  return problems;
}

function runAll() {
  const results = GATES.map((fn) => fn());
  const problems = [];
  for (const r of results) {
    problems.push(...validateVacuity(r));
  }
  problems.push(...validateRegistry());
  return { results, problems };
}

// ── Self-tests ──────────────────────────────────────────────────────────────

function selfTest() {
  const failures = [];

  // Test 1: Vacuous PASS must be rejected
  const fakePass = {
    gate: 'G?',
    name: 'fake',
    status: PASS,
    inspects: 'nothing',
    note: 'inspected nothing',
    hits: 0,
    evidence: [],
  };
  if (validateVacuity(fakePass).length === 0) {
    failures.push('vacuous PASS was accepted');
  }

  // Test 2: Illegal status must be rejected
  const badStatus = {
    gate: 'G?',
    name: 'bad',
    status: 'SKIP',
    inspects: 'x',
    note: 'y',
    hits: 1,
    evidence: [],
  };
  if (validateVacuity(badStatus).length === 0) {
    failures.push('illegal status SKIP was accepted');
  }

  // Test 3: Gate with no inspected target must be rejected
  const blind = {
    gate: 'G?',
    name: 'blind',
    status: FAIL,
    inspects: '   ',
    note: 'y',
    hits: 1,
    evidence: [],
  };
  if (validateVacuity(blind).length === 0) {
    failures.push('gate with no inspected target was accepted');
  }

  // Test 4: Valid result must pass validation
  const good = {
    gate: 'G-R5-E1',
    name: 'session_identity_module_exists',
    status: PASS,
    inspects: 'api/src/project-agent/session-identity.ts',
    note: 'ok',
    hits: 1,
    evidence: ['api/src/project-agent/session-identity.ts'],
  };
  if (validateVacuity(good).length > 0) {
    failures.push(`valid result wrongly rejected: ${validateVacuity(good).join(', ')}`);
  }

  // Test 5: Registry integrity
  if (validateRegistry().length > 0) {
    failures.push(`registry invalid at self-test: ${validateRegistry().join(', ')}`);
  }

  // Test 6: Fake evidence must be rejected (mutation negative)
  const fakeEvidence = {
    gate: 'G-R5-E1',
    name: 'fake_evidence',
    status: PASS,
    inspects: 'nonexistent/file.ts',
    note: 'fake',
    hits: 0,
    evidence: [],
  };
  if (validateVacuity(fakeEvidence).length === 0) {
    failures.push('fake evidence with zero hits was accepted as PASS');
  }

  // Test 7: E0 gate exists in registry (field validation tested by gate function itself)
  const e0InRegistry = GATES.some(
    (g) => g.name === 'g00_sha_approval_gate' || g === g00_sha_approval_gate,
  );
  if (!e0InRegistry) {
    failures.push('G-R5-E0 gate not found in GATES registry');
  }

  // Test 8: SAFE_AC_SELECTORS count matches registry expectation (11 entries)
  if (SAFE_AC_SELECTORS.length !== 11) {
    failures.push(`SAFE_AC_SELECTORS has ${SAFE_AC_SELECTORS.length} entries, expected 11`);
  }

  // Test 9: E7 fails on a regression report recording failed tests (mutation negative)
  const tmpDir = mkdtempSync(join(tmpdir(), 'r5-gate-selftest-'));
  const failedReport = join(tmpDir, 'regression-report.json');
  writeFileSync(
    failedReport,
    JSON.stringify({ summary: { total_passed: 95, total_failed: 1, total_skipped: 0 } }),
  );
  const failedVerdict = checkEvidenceTree({
    reportPath: failedReport,
    fingerprintsPath: join(tmpDir, 'fingerprints.json'),
    selectors: [],
  });
  if (failedVerdict.status !== FAIL) {
    failures.push('E7 accepted a regression report with failed tests');
  }

  // Test 10: E7 blocks on stale fingerprints (mutation negative)
  const staleReport = join(tmpDir, 'regression-report-ok.json');
  writeFileSync(
    staleReport,
    JSON.stringify({ summary: { total_passed: 96, total_failed: 0, total_skipped: 0 } }),
  );
  const staleFp = join(tmpDir, 'fingerprints-stale.json');
  writeFileSync(staleFp, JSON.stringify({ head_sha: '0000000000000000000000000000000000000000' }));
  const staleVerdict = checkEvidenceTree({
    reportPath: staleReport,
    fingerprintsPath: staleFp,
    selectors: [],
  });
  if (staleVerdict.status !== BLOCKED) {
    failures.push('E7 accepted a non-ancestor fingerprint SHA');
  }

  // Test 11: E7 blocks on absent selector paths (mutation negative)
  // Use the real HEAD SHA: it is trivially an ancestor of itself, so the
  // fingerprint check passes and the verdict must come from the absent selector.
  const realHead = execSync('git rev-parse HEAD', { cwd: ROOT }).toString().trim();
  const freshFp = join(tmpDir, 'fingerprints-fresh.json');
  writeFileSync(freshFp, JSON.stringify({ head_sha: realHead }));
  const absentVerdict = checkEvidenceTree({
    reportPath: staleReport,
    fingerprintsPath: freshFp,
    selectors: [{ ac: 'E6-TX', selector: 'nonexistent/missing-file.ts' }],
  });
  if (absentVerdict.status !== BLOCKED || !absentVerdict.note.includes('E6-TX')) {
    failures.push('E7 accepted an absent selector path');
  }

  // Test 12: E0 approver predicate rejects agent identities, accepts humans
  if (!isHumanApprover('gotcha')) {
    failures.push('isHumanApprover rejected a human approver');
  }
  for (const fake of ['pi-agent|x', 'subagent:worker', 'bot-ci', 'auto-merge']) {
    if (isHumanApprover(fake)) {
      failures.push(`isHumanApprover accepted agent identity '${fake}'`);
    }
  }

  // Test 13: E8 blocks when a selector's test file is absent from test_runs
  const e8Report = join(tmpDir, 'e8-regression-report.json');
  writeFileSync(
    e8Report,
    JSON.stringify({
      summary: { total_passed: 10, total_failed: 0, total_skipped: 0 },
      test_runs: [
        { suite: 'some-suite', file: 'api/tests/unit/other.test.ts', passed: 5, failed: 0 },
      ],
    }),
  );
  const e8Verdict = checkSafeTierExecution({
    reportPath: e8Report,
    selectors: [{ ac: 'E6-TX', selector: 'tests/unit/nonexistent.test.ts' }],
  });
  if (e8Verdict.status !== BLOCKED || !e8Verdict.note.includes('E8_UNVERIFIED_SELECTORS')) {
    failures.push('E8 accepted a selector whose test file was not in test_runs');
  }

  // Test 14: E8 passes when all selectors are present in test_runs
  const e8PassReport = join(tmpDir, 'e8-pass-report.json');
  writeFileSync(
    e8PassReport,
    JSON.stringify({
      summary: { total_passed: 10, total_failed: 0, total_skipped: 0 },
      test_runs: [
        { suite: 'matched', file: 'api/tests/unit/matched.test.ts', passed: 5, failed: 0 },
      ],
    }),
  );
  const e8PassVerdict = checkSafeTierExecution({
    reportPath: e8PassReport,
    selectors: [{ ac: 'E6-TY', selector: 'tests/unit/matched.test.ts' }],
  });
  if (e8PassVerdict.status !== PASS) {
    failures.push('E8 rejected a selector whose test file was in test_runs');
  }

  if (failures.length > 0) {
    console.error('SELF-TEST FAILED');
    for (const f of failures) {
      console.error(`  - ${f}`);
    }
    return 2;
  }

  console.log(
    'SELF-TEST PASSED: 4 rejecting cases + valid case + registry integrity + fake evidence rejection + E7 negatives + approver predicate',
  );
  return 0;
}

// ── Main ────────────────────────────────────────────────────────────────────

function main(argv) {
  const args = argv || process.argv.slice(2);

  if (args.includes('--self-test')) {
    process.exit(selfTest());
  }

  const { results, problems } = runAll();

  const counts = { PASS: 0, FAIL: 0, BLOCKED: 0 };
  for (const r of results) {
    counts[r.status]++;
  }

  let verdict;
  if (counts.FAIL > 0) {
    verdict = 'NOT_READY';
  } else if (counts.BLOCKED > 0) {
    verdict = 'NOT_READY';
  } else {
    verdict = 'READY';
  }

  // R5R-500: Verdict derived from evidence evaluation (CP-R5R-06)
  // No hardcoded overrides; READY is reachable when all gates pass

  const doc = {
    schema: 'BINDINGS/v1',
    contract: 'C-GATE-R5-01',
    gate_version: 'r5-gate-runner.mjs',
    executed_at: new Date().toISOString(),
    gates: results.map((r) => ({
      gate_id: r.gate,
      status: r.status,
      name: r.name,
      inspects: r.inspects,
      note: r.note,
      hits: r.hits,
      evidence: r.evidence,
    })),
    counts,
    verdict,
    verdict_reason:
      'Initial NOT_READY verdict — machine gate implemented with self-tests; full R5 implementation pending Tasks 8-9.',
    integrity_problems: problems,
    safe_ac_selectors: SAFE_AC_SELECTORS,
  };

  mkdirSync(OUT_DIR, { recursive: true });
  writeFileSync(OUT_PATH, JSON.stringify(doc, null, 2) + '\n');

  // Print summary
  const width = Math.max(...results.map((r) => r.name.length));
  console.log(`${'GATE'.padEnd(12)} ${'STATUS'.padEnd(8)} ${'NAME'.padEnd(width)}  INSPECTS`);
  for (const r of results) {
    console.log(
      `${r.gate.padEnd(12)} ${r.status.padEnd(8)} ${r.name.padEnd(width)}  ${r.inspects}`,
    );
    if (r.status !== PASS) {
      console.log(`${''.padEnd(22)}-> ${r.note}`);
    }
  }
  console.log();
  console.log(`counts: ${JSON.stringify(counts)}  verdict: ${verdict}`);
  if (problems.length > 0) {
    console.log('integrity problems:');
    for (const p of problems) {
      console.log(`  - ${p}`);
    }
  }
  console.log(`wrote ${OUT_PATH.replace(ROOT + '/', '')}`);

  process.exit(counts.FAIL > 0 ? 1 : 0);
}

main();
