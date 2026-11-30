#!/usr/bin/env node
/**
 * W10 §15.5 — visual QA evidence: mechanical validation + manifest emission.
 *
 * SPEC §15.5 requires a recorded PASS or exact defects, and the manifest must be
 * trustworthy. This script covers the MECHANICAL half of that requirement:
 *
 *   1. every REQUIRED screenshot exists;
 *   2. the file is a real PNG (magic bytes) and decodes to a plausible size;
 *   3. the pixel dimensions match the viewport encoded in the filename;
 *   4. the file is not a degenerate/blank-sized artifact;
 *   5. it EMITS a per-screenshot manifest carrying the exact HEAD and build hash,
 *      so the manifest cannot silently drift from the artifacts it describes.
 *
 * It deliberately does NOT judge aesthetics, does not look for devtools chrome,
 * and does not scan for secrets — those need a human/vision reviewer, so they are
 * recorded as PENDING_HUMAN_REVIEW rather than asserted here.
 *
 * Usage:  node scripts/qa/validate-visual-evidence.mjs
 * Exit 0 = mechanical validation passed; exit 1 = defects found.
 */
import fs from 'node:fs';
import path from 'node:path';
import { execSync } from 'node:child_process';

/** Run a command and return its trimmed stdout, or a labelled failure string. */
function tryExec(cmd) {
  try {
    return execSync(cmd, { encoding: 'utf8' }).trim();
  } catch (err) {
    return `UNKNOWN (${String(err.message).split('\n')[0]})`;
  }
}

const REPO = tryExec('git rev-parse --show-toplevel');
if (REPO.startsWith('UNKNOWN')) {
  console.error(`Cannot locate repository root: ${REPO}`);
  process.exit(2);
}

const EVIDENCE_DIR = path.join(REPO, 'e2e', 'w10-visual-evidence');
const MANIFEST_JSON = path.join(REPO, 'docs', 'planning', 'W10_VISUAL_QA_MANIFEST.json');

/** The mechanical-gate project used by the automated capture spec. */
const PROJECT = '224d21f4-27cb-45a2-b661-dfd97f925f8d';
/** The frozen golden demo fixture (docs/demo/commercial-house/golden-demo-manifest.json). */
const GOLDEN_PROJECT = '53abe40f-9f41-461e-9662-a25da034b327';
const GOLDEN_ENTITY = '72a5d8b9-affd-4f3c-9e18-b113b92d8a9d';

const VIEWPORTS = {
  '1920x1080': { w: 1920, h: 1080 },
  '1440x900': { w: 1440, h: 900 },
  '1024x768': { w: 1024, h: 768 },
  '390x844': { w: 390, h: 844 },
};

const TWIN = `/d/project-twin/${PROJECT}`;

/** surface -> { route, state, project, required (at every size) } */
const MATRIX = {
  overview: { route: `/d/overview/${PROJECT}`, state: 'default', project: PROJECT, required: true },
  twin: { route: TWIN, state: 'default', project: PROJECT, required: true },
  plan: { route: `/d/plan/${PROJECT}`, state: 'default', project: PROJECT, required: true },
  commercial: {
    route: `/d/commercial/${PROJECT}`,
    state: 'default',
    project: PROJECT,
    required: true,
  },
  issues: { route: `/d/issues/${PROJECT}`, state: 'default', project: PROJECT, required: true },
  sources: { route: `${TWIN}?tab=sources`, state: 'default', project: PROJECT, required: true },
  'knowledge-graph': {
    route: `/d/knowledge-graph/${PROJECT}`,
    state: 'default',
    project: PROJECT,
    required: true,
  },
  'settings-members': {
    route: `${TWIN}?tab=settings`,
    state: 'default',
    project: PROJECT,
    required: true,
  },
  'setup-checklist': {
    route: `${TWIN}?tab=setup`,
    state: 'default',
    project: PROJECT,
    required: true,
  },
  documents: { route: `${TWIN}?tab=documents`, state: 'default', project: PROJECT, required: true },
  tools: { route: '/d/tools', state: 'default', project: PROJECT, required: true },
  'ask-arish-streaming-citations': {
    route: `/d/overview/${PROJECT}`,
    state: 'ask-arish-streaming+citations',
    project: PROJECT,
    required: true,
  },
  'commercial-empty': {
    route: `/d/commercial/${PROJECT}`,
    state: 'empty',
    project: PROJECT,
    required: true,
  },
  'commercial-loading': {
    route: `/d/commercial/${PROJECT}`,
    state: 'loading',
    project: PROJECT,
    required: true,
  },
  'degraded-unknown-project': {
    route: '/d/project-twin/00000000-0000-0000-0000-000000000000',
    state: 'error/degraded',
    project: PROJECT,
    required: true,
  },
  // Captured automatically at 3 of 4 sizes; the 390x844 iteration hangs in the
  // harness (pre-existing), so that one size is a documented manual capture.
  productsearch: {
    route: `/d/overview/${PROJECT}`,
    state: 'product-search-panel-open',
    project: PROJECT,
    required: false,
  },
  // Manual-only: needs an interactive viewer selection event.
  'twin-entity-drawer': {
    route: `/d/project-twin/${GOLDEN_PROJECT}?tab=overview&entity=${GOLDEN_ENTITY}`,
    state: 'selected-entity-drawer',
    project: GOLDEN_PROJECT,
    required: false,
  },
};

/** Read PNG dimensions from the IHDR chunk. */
function readPngSize(file) {
  let buf;
  try {
    buf = fs.readFileSync(file);
  } catch (err) {
    return { isPng: false, reason: `unreadable: ${String(err.message).split('\n')[0]}` };
  }
  const isPng =
    buf.length > 24 && buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4e && buf[3] === 0x47;
  if (!isPng) return { isPng: false, reason: 'bad PNG magic bytes' };
  return {
    isPng: true,
    width: buf.readUInt32BE(16),
    height: buf.readUInt32BE(20),
    bytes: buf.length,
  };
}

const head = tryExec('git rev-parse HEAD');
// The commit that last touched client/src — the REAL identity of the rendered
// artifacts. Documentation/script commits after this do not change the bundle,
// so screenshots stay valid for any HEAD sharing this client-source head.
const clientSourceHead = tryExec('git log -1 --format=%H -- client/src');
const built = path.join(REPO, 'client', 'dist', 'index.html');
const buildMd5 = fs.existsSync(built)
  ? tryExec(`md5sum ${JSON.stringify(built)}`).split(/\s+/)[0]
  : 'MISSING';

// Load existing manifest to preserve human/vision reviewer verdicts.
// Idempotency contract: entries with reviewer+reviewedAt keep their verdict;
// new or unreviewed entries default to PENDING_HUMAN_REVIEW.
let existingMap = new Map();
if (fs.existsSync(MANIFEST_JSON)) {
  try {
    const existing = JSON.parse(fs.readFileSync(MANIFEST_JSON, 'utf8'));
    if (Array.isArray(existing.screenshots)) {
      for (const e of existing.screenshots) {
        existingMap.set(e.filename, e);
      }
    }
  } catch (_) {
    /* corrupt manifest — treat as fresh */
  }
}
const MECH_EVIDENCE =
  'e2e/specs/w10-visual-acceptance.spec.ts: product-shell rendered, body >=20 chars, horizontalOverflow<=8px, PNG valid, dimensions == declared viewport';

const errors = [];
const entries = [];

for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
  for (const [surface, meta] of Object.entries(MATRIX)) {
    const filename = `${vpName}--${surface}.png`;
    const file = path.join(EVIDENCE_DIR, filename);
    const base = {
      filename,
      viewport: vpName,
      route: meta.route,
      project: meta.project,
      surface,
      state: meta.state,
      headAtCapture: head,
      clientSourceHead,
      buildMd5,
      // Mechanical verdict is AUTOMATED and separate from the human aesthetic
      // verdict in `pass`. Set per-branch below once the file checks resolve.
      mechanicalVerdict: 'NOT_CAPTURED',
      mechanicalEvidence: '',
    };

    if (!fs.existsSync(file)) {
      if (meta.required) {
        errors.push(`MISSING required capture: ${filename}`);
        entries.push({
          ...base,
          mechanicalVerdict: 'NOT_CAPTURED',
          mechanicalEvidence: '',
          pass: 'MISSING',
          defect: 'required capture absent',
        });
      } else {
        // Preserve waived/manual-capture verdict if previously recorded
        const prevMC = existingMap.get(filename);
        if (prevMC && prevMC.reviewer && prevMC.reviewedAt) {
          entries.push({
            ...base,
            pass: prevMC.pass,
            defect: prevMC.defect || '',
            reviewer: prevMC.reviewer,
            reviewedAt: prevMC.reviewedAt,
            waiverNote: prevMC.waiverNote,
          });
        } else {
          entries.push({
            ...base,
            pass: 'PENDING_MANUAL_CAPTURE',
            defect: '',
            note: 'see docs/planning/W10_VISUAL_MANUAL_CAPTURE.md',
          });
        }
      }
      continue;
    }

    const info = readPngSize(file);
    if (!info.isPng) {
      errors.push(`NOT A PNG: ${filename} (${info.reason})`);
      entries.push({ ...base, pass: 'FAIL', defect: info.reason });
      continue;
    }
    if (info.width !== vp.w || info.height !== vp.h) {
      const defect = `dimensions ${info.width}x${info.height}, expected ${vp.w}x${vp.h}`;
      errors.push(`WRONG DIMENSIONS: ${filename} — ${defect}`);
      entries.push({ ...base, pass: 'FAIL', defect });
      continue;
    }
    if (info.bytes < 3000) {
      const defect = `suspiciously small file (${info.bytes} bytes)`;
      errors.push(`SUSPICIOUSLY SMALL: ${filename} — ${defect}`);
      entries.push({ ...base, pass: 'FAIL', defect });
      continue;
    }

    // Mechanical check passed — preserve existing reviewed verdict if present
    const prev = existingMap.get(filename);
    if (
      prev &&
      prev.reviewer &&
      prev.reviewedAt &&
      (prev.pass === 'PASS' || prev.pass === 'FAIL' || prev.pass === 'DEFECT')
    ) {
      entries.push({
        ...base,
        mechanicalVerdict: 'PASS',
        mechanicalEvidence: MECH_EVIDENCE,
        pass: prev.pass,
        defect: prev.defect || '',
        reviewer: prev.reviewer,
        reviewedAt: prev.reviewedAt,
        waiverNote: prev.waiverNote,
      });
    } else {
      entries.push({
        ...base,
        mechanicalVerdict: 'PASS',
        mechanicalEvidence: MECH_EVIDENCE,
        pass: 'PENDING_HUMAN_REVIEW',
        defect: '',
      });
    }
  }
}

const counted = {
  total: entries.length,
  pass: entries.filter((e) => e.pass === 'PASS').length,
  pendingHumanReview: entries.filter((e) => e.pass === 'PENDING_HUMAN_REVIEW').length,
  pendingManualCapture: entries.filter((e) => e.pass === 'PENDING_MANUAL_CAPTURE').length,
  failed: entries.filter((e) => e.pass === 'FAIL' || e.pass === 'MISSING').length,
};

const manifest = {
  spec: 'SPEC_1 §15.5 visual acceptance',
  generatedBy: 'scripts/qa/validate-visual-evidence.mjs',
  headAtCapture: head,
  clientSourceHead,
  buildMd5,
  branch: tryExec('git rev-parse --abbrev-ref HEAD'),
  evidenceDir: 'e2e/w10-visual-evidence',
  manualCaptureDoc: 'docs/planning/W10_VISUAL_MANUAL_CAPTURE.md',
  counts: counted,
  reviewContract: {
    passField: 'PENDING_HUMAN_REVIEW',
    defectField: '',
    instruction:
      'A human/vision reviewer sets pass to PASS or FAIL and records exact defects. ' +
      'SPEC §15.5 permits no "looks okay" closure.',
    artifactIdentity:
      'Screenshots are identified by buildMd5 (the served bundle) and clientSourceHead — ' +
      'not by headAtCapture, which merely records when the capture ran. A later ' +
      'documentation-only commit does not invalidate them; any commit changing ' +
      'client/src does.',
  },
  screenshots: entries,
};

fs.mkdirSync(path.dirname(MANIFEST_JSON), { recursive: true });
fs.writeFileSync(MANIFEST_JSON, `${JSON.stringify(manifest, null, 2)}\n`, 'utf8');

console.log('=== W10 §15.5 MECHANICAL VALIDATION ===');
console.log(`HEAD at capture:         ${head}`);
console.log(`client/src head:         ${clientSourceHead}`);
console.log(`Branch:                  ${manifest.branch}`);
console.log(`Build (md5):             ${buildMd5}`);
console.log(`Screenshots in manifest: ${counted.total}`);
console.log(`  PENDING_HUMAN_REVIEW:  ${counted.pendingHumanReview}`);
console.log(`  PENDING_MANUAL_CAPTURE:${counted.pendingManualCapture}`);
console.log(`  FAILED/MISSING:        ${counted.failed}`);
console.log(`Manifest written:        docs/planning/W10_VISUAL_QA_MANIFEST.json`);
console.log('');

if (counted.pendingManualCapture) {
  console.log('--- DOCUMENTED MANUAL CAPTURES ---');
  for (const e of entries.filter((x) => x.pass === 'PENDING_MANUAL_CAPTURE')) {
    console.log(`  ${e.filename}`);
  }
  console.log('');
}

if (errors.length) {
  console.log('--- DEFECTS ---');
  for (const e of errors) console.log(`  ${e}`);
  console.log('');
  console.log('MECHANICAL VALIDATION: FAIL');
  process.exit(1);
}

console.log('MECHANICAL VALIDATION: PASS');
console.log('Every REQUIRED capture exists, is a valid PNG, and matches its declared');
console.log('viewport. Aesthetic / devtools / secret review is NOT claimed here and');
console.log('remains PENDING_HUMAN_REVIEW.');
