#!/usr/bin/env node
'use strict';

/**
 * NO_CONTEXT_DESTRUCTIVE_MUTATION — CI guardrail (SPEC §20).
 *
 * Scans prompt/context code for prohibited destructive patterns. Scope is
 * LIMITED to context assembly, prompt construction, tool-output formatting,
 * evidence packing, provider adapters, and memory prompt selection. This is
 * NOT a repository-wide `.slice()` ban (SPEC §20 explicitly forbids that).
 *
 * The guard flags `.slice(0, N)` / `.substring(0, N)` only when the receiver
 * is an EVIDENCE/CONTEXT/PROMPT variable (evidence, context, prompt, tool
 * output, chunk, memory, content being packed). Non-evidence uses (hash
 * truncation, error-log preview, query-word extraction, message-name protocol
 * limits, date parsing) are NOT violations — they never touch authoritative
 * selected evidence.
 *
 * Omission-marker generation and deleted-truncator invocation are flagged
 * unconditionally. Allowlisted uses SHALL carry an inline comment containing
 * `allowlist`.
 *
 * Usage:
 *   node scripts/ci/no-truncation-guardrail.js [--verbose]
 * Exit 0 = clean, exit 1 = violation.
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..', '..');

const SCOPED_PATHS = [
  'api/app/clients',
  'api/server/services/Context',
  'api/server/services/Files',
  'api/server/services/Search',
  'api/server/services/LLMGateway/providers',
  'api/server/controllers/agents',
  'memory-engine/app',
];

// Receiver variable names that identify authoritative evidence/context content.
const EVIDENCE_RECEIVER = /\b(evidence|context|prompt|toolOutput|tool_output|chunk|memoryContext|searchContext|fileContext|augmentedPrompt|selectedContent|packed)\b/i;

const RULES = [
  {
    name: 'OMISSION_MARKER',
    re: /\[TOOL OUTPUT OMITTED|\[CONTENT TRUNCATED|\[OUTPUT OMITTED/g,
    allowComment: '// allowlist: literal source content, not generated',
  },
  {
    name: 'TRUNCATE_TOOL_CALL_OUTPUTS',
    re: /truncateToolCallOutputs\s*\(/g,
    allowComment: '// allowlist: name-only reference, function deleted',
  },
  {
    name: 'TRUNCATE_MEMORY_ZONE',
    re: /truncateMemoryZone\s*\(/g,
    allowComment: '// allowlist: name-only reference, function deleted',
  },
  {
    name: 'SMART_TRUNCATE_TEXT',
    re: /smartTruncateText\s*\(/g,
    // The helper is sanctioned ONLY for error display in abortMiddleware;
    // its own definition and tests are exempt. Any other call is a violation.
    allowedPaths: [
      'api/server/middleware/abortMiddleware.js',
      'api/app/clients/prompts/truncate.js',
      'api/app/clients/__tests__/truncate.spec.js',
    ],
    allowComment: '// allowlist: error-display only (abortMiddleware)',
  },
  // Evidence-scoped substring/slice: only flagged when the receiver is an
  // evidence/context/prompt variable (INV-07 selected content immutability).
  {
    name: 'SUBSTRING_ON_EVIDENCE',
    re: /\.substring\s*\(\s*0/g,
    receiverRequired: true,
    allowComment: '// allowlist: non-evidence string op (e.g. key parsing)',
  },
  {
    name: 'SLICE_ON_EVIDENCE',
    re: /\.slice\s*\(\s*0\s*,\s*\d/g,
    receiverRequired: true,
    allowComment: '// allowlist: non-evidence candidate selection',
  },
];

function walk(dir, files = []) {
  if (!fs.existsSync(dir)) return files;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === 'node_modules' || entry.name === '.venv' || entry.name === 'dist') {
        continue;
      }
      walk(full, files);
    } else if (/\.(js|mjs|cjs|ts|py)$/.test(entry.name)) {
      files.push(full);
    }
  }
  return files;
}

function receiverIsEvidence(line) {
  // Match the full receiver path (e.g. evidence.content, chunk.text,
  // packed.evidence) before .slice(/.substring( — any segment matching an
  // evidence/context identifier marks the operation as evidence-scoped.
  const m = line.match(/([A-Za-z_$][\w$]*(?:\s*\[\s*[^\]]+\s*\])?(?:\.[A-Za-z_$][\w$]*)*)\s*\.(?:slice|substring)\s*\(/);
  if (!m) return false;
  const receiver = m[1];
  if (EVIDENCE_RECEIVER.test(receiver)) return true;
  // Also check each dotted segment individually (evidence.content, ctx.prompt).
  return receiver.split('.').some((seg) => EVIDENCE_RECEIVER.test(seg.replace(/\[.*\]/g, '')));
}

const verbose = process.argv.includes('--verbose');

let violations = 0;

for (const scope of SCOPED_PATHS) {
  const scopeDir = path.join(ROOT, scope);
  for (const file of walk(scopeDir)) {
    const rel = path.relative(ROOT, file);
    const lines = fs.readFileSync(file, 'utf8').split('\n');
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      for (const rule of RULES) {
        rule.re.lastIndex = 0;
        let m;
        while ((m = rule.re.exec(line)) !== null) {
          if (line.includes('allowlist')) {
            if (verbose) console.log(`ALLOWLIST ${rule.name}: ${rel}:${i + 1}`);
            continue;
          }
          if (
            rule.allowedPaths &&
            rule.allowedPaths.some((p) => rel === p || rel.endsWith(`/${p}`))
          ) {
            if (verbose) console.log(`ALLOWLIST(path) ${rule.name}: ${rel}:${i + 1}`);
            continue;
          }
          if (rule.receiverRequired && !receiverIsEvidence(line)) {
            if (verbose) {
              console.log(`SKIP(non-evidence) ${rule.name}: ${rel}:${i + 1} — ${m[0]}`);
            }
            continue;
          }
          violations += 1;
          console.error(
            `VIOLATION ${rule.name}: ${rel}:${i + 1} — ${m[0]}\n` +
              `  Add an allowlist comment: ${rule.allowComment}`,
          );
        }
      }
    }
  }
}

if (violations > 0) {
  console.error(`\nNO_CONTEXT_DESTRUCTIVE_MUTATION: ${violations} violation(s) found.`);
  process.exit(1);
}

console.log('NO_CONTEXT_DESTRUCTIVE_MUTATION: PASS (no un-allowlisted destructive patterns)');
process.exit(0);
