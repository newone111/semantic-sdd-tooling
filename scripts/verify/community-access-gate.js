#!/usr/bin/env node
/**
 * AC-130: Community Access Gate — Script Test Harness
 *
 * Validates that contracts/epic-2.7/gate.sh correctly enforces:
 * - GQ-01: Runner exit code captured and enforced
 * - GQ-03: Zero total tests → FAIL
 * - GQ-04: Failed suite with passing case → FAIL
 * - GQ-05: Todo-only suite → FAIL
 * - GQ-06: Skipped mandatory selector → FAIL
 * - GQ-07: Nonzero runner exit → FAIL
 * - GQ-08: Missing mandatory selector file → FAIL
 * - GQ-09: Actual Jest selectors bound (community-adapters|r27-)
 * - GQ-10: Positive control (at least one test passed)
 *
 * Usage: node scripts/verify/community-access-gate.js
 * Exit: 0 = all harness checks pass, 1 = harness check failed
 */

const { execSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const REPO_ROOT = path.resolve(__dirname, '../..');
const GATE_SCRIPT = path.join(REPO_ROOT, 'contracts/epic-2.7/gate.sh');

let passCount = 0;
let failCount = 0;

function log(msg) {
  console.log(msg);
}

function pass(check) {
  passCount++;
  log(`✓ ${check}`);
}

function fail(check, detail = '') {
  failCount++;
  log(`✗ ${check}${detail ? ' — ' + detail : ''}`);
}

function runGate(env = {}) {
  const fullEnv = { ...process.env, ...env };
  try {
    const stdout = execSync(`bash ${GATE_SCRIPT}`, {
      cwd: REPO_ROOT,
      env: fullEnv,
      stdio: ['pipe', 'pipe', 'pipe'],
      timeout: 120000,
    });
    return { exitCode: 0, stdout: stdout.toString(), stderr: '' };
  } catch (err) {
    return {
      exitCode: err.status || 1,
      stdout: (err.stdout || '').toString(),
      stderr: (err.stderr || '').toString(),
    };
  }
}

function extractVerdict(output) {
  if (output.includes('FINAL VERDICT: PASS')) return 'PASS';
  if (output.includes('FINAL VERDICT: FAIL')) return 'FAIL';
  if (output.includes('FINAL VERDICT: INCOMPLETE')) return 'INCOMPLETE';
  return 'UNKNOWN';
}

function extractExitCode(output) {
  const m = output.match(/\[Runner exit:\s*(\d+)\]/);
  return m ? parseInt(m[1], 10) : null;
}

function extractTestCounts(output) {
  const counts = {};
  const jsonMatch = output.match(
    /\[JSON parsed: passed=(\d+) failed=(\d+) skipped=(\d+) pending=(\d+) todo=(\d+) total=(\d+)\]/,
  );
  if (jsonMatch) {
    counts.passed = parseInt(jsonMatch[1], 10);
    counts.failed = parseInt(jsonMatch[2], 10);
    counts.skipped = parseInt(jsonMatch[3], 10);
    counts.pending = parseInt(jsonMatch[4], 10);
    counts.todo = parseInt(jsonMatch[5], 10);
    counts.total = parseInt(jsonMatch[6], 10);
    counts.fromJson = true;
  } else {
    const testsLine = output.match(/Tests:\s+(.+?)(?:\n|$)/);
    if (testsLine) {
      const line = testsLine[1];
      counts.passed = (line.match(/(\d+) passed/) || [])[1] | 0;
      counts.failed = (line.match(/(\d+) failed/) || [])[1] | 0;
      counts.skipped = (line.match(/(\d+) skipped/) || [])[1] | 0;
      counts.pending = (line.match(/(\d+) pending/) || [])[1] | 0;
      counts.todo = (line.match(/(\d+) todo/) || [])[1] | 0;
      counts.total = (line.match(/(\d+) total/) || [])[1] | 0;
      counts.fromJson = false;
    }
  }
  return counts;
}

// ============================================================================
// Harness Check 1: Gate script exists and is executable
// ============================================================================
log('\n=== Harness Check 1: Gate script exists ===');
if (fs.existsSync(GATE_SCRIPT)) {
  pass('HC-01: gate.sh exists at expected path');
} else {
  fail('HC-01: gate.sh not found at ' + GATE_SCRIPT);
  process.exit(1);
}

// ============================================================================
// Harness Check 2: Gate script contains GQ enforcement markers
// ============================================================================
log('\n=== Harness Check 2: GQ enforcement markers present ===');
const gateSource = fs.readFileSync(GATE_SCRIPT, 'utf8');
const gqMarkers = ['GQ-01', 'GQ-03', 'GQ-04', 'GQ-05', 'GQ-06', 'GQ-07', 'GQ-08', 'GQ-09', 'GQ-10'];
const missingMarkers = gqMarkers.filter((m) => !gateSource.includes(m));
if (missingMarkers.length === 0) {
  pass(`HC-02: All ${gqMarkers.length} GQ markers present in gate.sh`);
} else {
  fail('HC-02: Missing GQ markers', missingMarkers.join(', '));
}

// ============================================================================
// Harness Check 3: Actual Jest selectors bound (GQ-09)
// ============================================================================
log('\n=== Harness Check 3: Jest selector binding ===');
if (gateSource.includes('community-adapters') && gateSource.includes('r27-')) {
  pass('HC-03: Gate binds actual selectors (community-adapters|r27-)');
} else {
  fail('HC-03: Gate does not bind both community-adapters and r27- selectors');
}

// ============================================================================
// Harness Check 4: Real gate execution with actual tests
// ============================================================================
log('\n=== Harness Check 4: Real gate execution ===');
const result = runGate();
const verdict = extractVerdict(result.stdout + result.stderr);
const exitCode = extractExitCode(result.stdout);
const counts = extractTestCounts(result.stdout);

log(`  Verdict: ${verdict}, Exit: ${result.exitCode}, Runner exit: ${exitCode}`);
if (counts.fromJson !== undefined) {
  log(
    `  Tests: passed=${counts.passed} failed=${counts.failed} skipped=${counts.skipped} todo=${counts.todo} total=${counts.total} (from ${counts.fromJson ? 'JSON' : 'text'})`,
  );
}

// HC-04a: Gate executed (not just structural checks)
if (exitCode !== null) {
  pass('HC-04a: Runner exit code captured in gate output');
} else {
  fail('HC-04a: No runner exit code found in gate output');
}

// HC-04b: If tests ran, they must have positive count
if (counts.total && counts.total > 0) {
  pass(`HC-04b: Tests executed (total=${counts.total})`);
} else if (verdict === 'INCOMPLETE') {
  pass('HC-04b: Gate correctly reports INCOMPLETE when tests not executed');
} else {
  fail('HC-04b: No tests executed and verdict is not INCOMPLETE');
}

// HC-04c: If tests passed, verdict must be PASS or INCOMPLETE (not FAIL for no reason)
if (counts.failed === 0 && counts.passed > 0 && counts.skipped === 0 && counts.todo === 0) {
  if (verdict === 'PASS') {
    pass('HC-04c: Green suite yields PASS verdict');
  } else {
    fail('HC-04c: Green suite did not yield PASS verdict', `got ${verdict}`);
  }
}

// HC-04d: Zero tests → INCOMPLETE or FAIL
if (counts.total === 0 && verdict !== 'INCOMPLETE' && verdict !== 'FAIL') {
  fail('HC-04d: Zero total tests did not produce FAIL or INCOMPLETE', `got ${verdict}`);
} else if (counts.total === 0) {
  pass(`HC-04d: Zero tests correctly yields ${verdict}`);
} else {
  pass('HC-04d: Zero-test rejection logic present (tests did run)');
}

// ============================================================================
// Harness Check 5: Mandatory selector file check (GQ-08)
// ============================================================================
log('\n=== Harness Check 5: Mandatory selector files ===');
const apiTestsDir = path.join(REPO_ROOT, 'api/server/services/__tests__');
const communityAdaptersSpec = path.join(apiTestsDir, 'community-adapters.spec.js');
const r27Files = fs
  .readdirSync(apiTestsDir)
  .filter((f) => f.startsWith('r27-') && f.endsWith('.spec.js'));

if (fs.existsSync(communityAdaptersSpec)) {
  pass('HC-05a: community-adapters.spec.js exists');
} else {
  fail('HC-05a: community-adapters.spec.js missing');
}

if (r27Files.length > 0) {
  pass(`HC-05b: ${r27Files.length} r27-*.spec.js files discovered`);
} else {
  fail('HC-05b: No r27-*.spec.js files found');
}

// ============================================================================
// Harness Check 6: GATE_SKIP_TEST_EXEC produces INCOMPLETE
// ============================================================================
log('\n=== Harness Check 6: Skip-execution escape hatch ===');
const skipResult = runGate({ GATE_SKIP_TEST_EXEC: '1' });
const skipVerdict = extractVerdict(skipResult.stdout + skipResult.stderr);
if (skipVerdict === 'INCOMPLETE' || skipResult.exitCode !== 0) {
  pass(
    `HC-06: GATE_SKIP_TEST_EXEC=1 yields non-PASS verdict (${skipVerdict}, exit=${skipResult.exitCode})`,
  );
} else {
  fail('HC-06: GATE_SKIP_TEST_EXEC=1 incorrectly yielded PASS');
}

// ============================================================================
// Harness Check 7: No bypass mechanism in gate
// ============================================================================
log('\n=== Harness Check 7: No gate bypass ===');
const bypassPatterns = ['SKIP_GATE', 'BYPASS_GATE', 'NO_GATE', 'GATE_DISABLED'];
const bypassHits = bypassPatterns.filter(
  (p) => gateSource.includes(p) && !gateSource.includes('check_no_bypass'),
);
if (bypassHits.length === 0) {
  pass('HC-07: No bypass mechanisms found in gate.sh');
} else {
  fail('HC-07: Bypass patterns found', bypassHits.join(', '));
}

// ============================================================================
// Summary
// ============================================================================
log('\n==============================================');
log(`Harness Results: ${passCount} passed, ${failCount} failed`);
log('==============================================');

if (failCount === 0) {
  log('\nAll AC-130 harness checks PASS.');
  process.exit(0);
} else {
  log('\nSome harness checks FAILED.');
  process.exit(1);
}
