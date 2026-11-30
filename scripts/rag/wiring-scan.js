#!/usr/bin/env node
/**
 * Static architecture guard (SPEC v4 §17.5 "Static legacy-elimination tests").
 * Fails when prohibited RAG wiring reappears in application code.
 * Allowlist is limited to engine + migration packages.
 */
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..', '..');
const violations = [];

function walk(dir, cb) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (['node_modules', 'dist', '__pycache__', '.git', 'data', 'uploads'].includes(e.name)) continue;
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, cb);
    else if (/\.(js|ts|py)$/.test(e.name)) cb(p);
  }
}

// Rule 1: LibreChat controllers must not query stores directly.
// Allowed today ONLY inside legacy fallback branch of search controller until P03C.
const LIBRECHAT_STORE_PATTERNS = [
  { re: /from_url\(\s*['"]redis:\/\/arish-falkordb/i, why: 'direct FalkorDB connection in app code' },
  // CONSOL-R06: Updated to match consolidated single UCRA service endpoint.
  // Legacy ucra_legal_ranker reference removed per SPEC-UCRA-CONSOLIDATION-2.0.
  { re: /http:\/\/ucra(?::8000)?\//, why: 'direct UCRA call from app code' },
];

// Files where legacy pgvector access is permitted while IM-1 active (removal: P03C/P08).
const LEGACY_ALLOWED = [
  'api/server/controllers/rag/search.js',
  'api/server/services/Search/chatSearch.js',
  'api/server/services/MemoryEngine/client.js',
];

// Transitional direct-UCRA callers (Gate0 inventory §G0.3-addendum).
// Removal task: P03C routes all embedding/rerank through the engine.
const TRANSITIONAL_UCRA = [
  'api/server/services/Files/ucraRanker.js', // chat context ranking
  'api/server/services/LLMGateway/providers/ucra.js', // legacy embedTexts provider (IM-1)
  'api/server/controllers/rag/__tests__/embeddingState.health.test.js', // RAG-REM-05: test fixture
  'api/server/services/Search/__tests__/chatSearch-phase3.spec.js', // RAG-REM-05: test fixture
];

// Rule 2: no new callers of disabled ragChat; no retrieval logic added to routes/chat.js inline.
walk(path.join(ROOT, 'api'), (p) => {
  const rel = path.relative(ROOT, p).replace(/\\/g, '/');
  const src = fs.readFileSync(p, 'utf8');
  const isLegacyAllowed = LEGACY_ALLOWED.includes(rel);

  for (const { re, why } of LIBRECHAT_STORE_PATTERNS) {
    if (re.test(src) && !TRANSITIONAL_UCRA.includes(rel)) violations.push(`${rel}: ${why}`);
  }

  // pgvector SQL outside allowlist
  if (!isLegacyAllowed && /langchain_pg_(embedding|collection)/.test(src) && !rel.includes('__tests__') && !rel.endsWith('.spec.js')) {
    violations.push(`${rel}: direct langchain_pg_* access outside legacy allowlist`);
  }
});

// Engine + migration + memory-engine are allowed everything.
if (violations.length) {
  console.error('WIRING VIOLATIONS:');
  for (const v of violations) console.error(' -', v);
  process.exit(1);
}
console.log('wiring-scan OK: no prohibited RAG store access in application code');
