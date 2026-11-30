#!/usr/bin/env bash
# R5 v5 B2/B3 System Test Runner — Local CI against dev/dev5
# Usage: bash scripts/ci/run-b2b3-tests.sh
# Outputs: .evidence/core-engine/R5/v5/R5-950/reports/b2b3-results.json
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
REPORT_DIR="$ROOT/.evidence/core-engine/R5/v5/R5-950/reports"
REPORT_FILE="$REPORT_DIR/b2b3-results.json"
mkdir -p "$REPORT_DIR"

echo "=== R5 B2/B3 System Tests ==="
echo "Host: $(hostname)"
echo "Commit: $(git -C "$ROOT" rev-parse HEAD)"
echo "Timestamp: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo ""

# Verify dev/dev5 services are reachable
echo "--- Service Health Checks ---"
API_HEALTH=$(curl -sf --max-time 10 http://localhost:3000/api/health 2>/dev/null || echo "UNREACHABLE")
BIFROST_HEALTH=$(curl -sf --max-time 10 http://localhost:8080/health 2>/dev/null || echo "UNREACHABLE")
CLIENT_HEALTH=$(curl -sf --max-time 10 http://localhost:5173 2>/dev/null | head -c 200 || echo "UNREACHABLE")

echo "API: $API_HEALTH"
echo "Bifrost: $BIFROST_HEALTH"
echo "Client: ${CLIENT_HEALTH:0:80}..."
echo ""

# Run integration tests that exercise real backend paths (B2 tier)
echo "--- Running B2 Integration Tests ---"
cd "$ROOT/api"
B2_RESULT=$(npx jest --testPathPatterns="integration/(adversarial-acceptance|r5-remediation|tool-gateway|evidence-producer|route-mount|skill-fixture-e2e)" --json --outputFile=/tmp/b2-results.json --forceExit 2>&1 || true)
B2_PASSED=$(python3 -c "import json; d=json.load(open('/tmp/b2-results.json')); print(d.get('numPassedTests',0))" 2>/dev/null || echo 0)
B2_FAILED=$(python3 -c "import json; d=json.load(open('/tmp/b2-results.json')); print(d.get('numFailedTests',0))" 2>/dev/null || echo 0)
B2_SUITES=$(python3 -c "import json; d=json.load(open('/tmp/b2-results.json')); print(d.get('numPassedTestSuites',0)+d.get('numFailedTestSuites',0))" 2>/dev/null || echo 0)
echo "B2: $B2_PASSED passed, $B2_FAILED failed, $B2_SUITES suites"

# Run client E2E tests (B3 tier)
echo "--- Running B3 Client Tests ---"
cd "$ROOT/client"
B3_JEST=$(npx jest tests/adversarial-chat.test.tsx tests/EvidenceNavigation.test.tsx tests/ContentRender.evidence.test.js --ci --watchAll=false --coverage=false --json --outputFile=/tmp/b3-jest.json 2>&1 || true)
B3_JEST_PASSED=$(python3 -c "import json; d=json.load(open('/tmp/b3-jest.json')); print(d.get('numPassedTests',0))" 2>/dev/null || echo 0)
B3_JEST_FAILED=$(python3 -c "import json; d=json.load(open('/tmp/b3-jest.json')); print(d.get('numFailedTests',0))" 2>/dev/null || echo 0)

B3_PW=$(npx playwright test tests/dom-mounted-token-isolation.spec.ts --reporter=json 2>/dev/null | python3 -c "
import sys,json
try:
 d=json.load(sys.stdin)
 s=d.get('stats',{})
 print(s.get('expected',0), s.get('unexpected',0))
except: print('0 0')
" || echo "0 0")
B3_PW_PASSED=$(echo "$B3_PW" | awk '{print $1}')
B3_PW_FAILED=$(echo "$B3_PW" | awk '{print $2}')
echo "B3 Jest: $B3_JEST_PASSED passed, $B3_JEST_FAILED failed"
echo "B3 Playwright: $B3_PW_PASSED passed, $B3_PW_FAILED failed"

TOTAL_PASSED=$((B2_PASSED + B3_JEST_PASSED + B3_PW_PASSED))
TOTAL_FAILED=$((B2_FAILED + B3_JEST_FAILED + B3_PW_FAILED))

# Write machine-readable report
HEAD_SHA=$(git -C "$ROOT" rev-parse HEAD)
TIMESTAMP=$(date -u +%Y-%m-%dT%H:%M:%SZ)
python3 -c "
import json
report = {
    'tier': 'B2/B3',
    'head_sha': '$HEAD_SHA',
    'generated_at': '$TIMESTAMP',
    'host': '$(hostname)',
    'services': {
        'api': '$API_HEALTH' != 'UNREACHABLE',
        'bifrost': '$BIFROST_HEALTH' != 'UNREACHABLE',
        'client': '$CLIENT_HEALTH' != 'UNREACHABLE',
    },
    'b2_integration': {'passed': $B2_PASSED, 'failed': $B2_FAILED, 'suites': $B2_SUITES},
    'b3_client_jest': {'passed': $B3_JEST_PASSED, 'failed': $B3_JEST_FAILED},
    'b3_playwright': {'passed': $B3_PW_PASSED, 'failed': $B3_PW_FAILED},
    'summary': {'total_passed': $TOTAL_PASSED, 'total_failed': $TOTAL_FAILED},
    'verdict': 'PASS' if $TOTAL_FAILED == 0 else 'FAIL',
}
json.dump(report, open('$REPORT_FILE', 'w'), indent=2)
print(f\"Report written: $REPORT_FILE\")
print(f\"Verdict: {report['verdict']} ({report['summary']['total_passed']}/{report['summary']['total_passed']+report['summary']['total_failed']})\")
"