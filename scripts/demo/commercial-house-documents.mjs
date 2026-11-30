#!/usr/bin/env node
/**
 * Deterministic synthetic demo PDFs for ARISH_DEMO_RHD_V1 (SPEC §18).
 *
 * Builds six small PDFs with hand-rolled PDF syntax (Base14 Helvetica, no
 * external deps, no logos). Each first page carries:
 *   - project display name
 *   - "Synthetic Demo Evidence"
 *   - seed marker ARISH_DEMO_RHD_V1
 *   - document number/title, revision, issue date derived from anchor date
 *   - concise structured content
 */
import { writeFileSync, mkdirSync, readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));

// ── minimal PDF writer ──────────────────────────────────────────────────────
// Escapes ()\ and non-ASCII in a PDF literal string.
function pdfEscape(text) {
  return String(text)
    .split('')
    .map((ch) => {
      const code = ch.codePointAt(0);
      if (ch === '(' || ch === '\\' || ch === ')') return `\\${ch}`;
      if (code < 32 || code > 126) return '';
      return ch;
    })
    .join('');
}

/**
 * A4 portrait, one content page. lines: array of strings; each string is
 * rendered left-aligned. A line starting with '# ' is a heading (bold 12).
 * Lines starting with '## ' are sub-headings (bold 10).
 */
function buildPdf(lines) {
  const pageHeight = 842;
  const margin = 56;
  const leading = 15;
  const content = [];
  let y = pageHeight - margin;
  for (const raw of lines) {
    let font = '/F1';
    let size = 9;
    let text = raw;
    if (raw.startsWith('## ')) {
      font = '/F2';
      size = 10;
      text = raw.slice(3);
    } else if (raw.startsWith('# ')) {
      font = '/F2';
      size = 12;
      text = raw.slice(2);
    }
    content.push(
      `BT ${font} ${size} Tf 1 0 0 1 ${margin} ${y} Tm (${pdfEscape(text)}) Tj ET`,
    );
    y -= leading;
  }
  const stream = content.join('\n');
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>',
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
  ];
  let pdf = '%PDF-1.4\n';
  const offsets = [];
  objects.forEach((body, i) => {
    offsets.push(pdf.length);
    pdf += `${i + 1} 0 obj\n${body}\nendobj\n`;
  });
  const xrefStart = pdf.length;
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const off of offsets) {
    pdf += `${String(off).padStart(10, '0')} 00000 n \n`;
  }
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefStart}\n%%EOF\n`;
  return Buffer.from(pdf, 'binary');
}

// ── document content (SPEC §18) ─────────────────────────────────────────────

function header(docCode, title, anchorDate) {
  return [
    '# Riverside House - Commercial Demo',
    'Synthetic Demo Evidence',
    'Seed marker: ARISH_DEMO_RHD_V1',
    `Document: ${docCode} - ${title}`,
    'Revision: A',
    `Issue date: ${anchorDate}`,
    '',
  ];
}

function docContent(anchor) {
  return {
    'DH-A201': [
      '# Window Schedule',
      '## Package',
      'Window units: 14',
      'Typical unit: aluminium frame, double glazing (DG)',
      'Item reference: RHD-WIN-ALU-DG',
      '## Coordination note',
      'Supplier frame and submittal dimensions require confirmation against',
      'model openings before fabrication and installation (see RFI-DH-001).',
      '## Links',
      'WINDOWS (IFC) / DH-300 / RFI-DH-001 / RHD-PO-003',
    ],
    'DH-S202': [
      '# Upper Slab Reinforcement Detail',
      '## Reinforcement',
      'Steel grade: B500',
      'Demo design quantity reference: 4500 kg',
      '## Inspection note',
      'Rebar delivery inspection reference: DH-QA-001. This is a synthetic',
      'demo document and is NOT a certified structural design.',
      '## Links',
      'Slab group (IFC) / DH-200 / RHD-BOQ-02 / RHD-PO-002',
    ],
    'DH-SPEC-033000': [
      '# Concrete Specification (03 30 00)',
      '## Requirement',
      'Demo strength class: C30/37 ready-mix concrete',
      'Quantity reference: 28 m3 (RHD-BOQ-01)',
      '## Placement / inspection notes',
      'Place, compact and cure per demo specification. Inspect each delivery',
      'before placement. Synthetic demo content.',
      '## Links',
      'DH-100 / RHD-BOQ-01 / RHD-PO-001',
    ],
    'DH-RFI-001': [
      '# RFI 001 - Window Opening Clarification',
      '## Coordination question',
      'Confirm model opening dimensions versus supplier submittal dimensions',
      'for the aluminium window package prior to installation.',
      '## Status',
      'Open (RFI-DH-001)',
      '## Links',
      'RFI-DH-001 / WINDOWS (IFC) / DH-300',
    ],
    'DH-QA-001': [
      '# QA 001 - Rebar Delivery Inspection',
      '## Delivery record',
      'Ordered: 4800 kg (RHD-PO-002)',
      'Received: 3900 kg',
      'Outstanding: 900 kg',
      'BOQ required: 4500 kg',
      `Inspection date: ${anchor}`,
      '## Observation',
      'Delivery incomplete against both PO and BOQ quantities. Open issue:',
      'ISSUE-DH-002.',
      '## Links',
      'ISSUE-DH-002 / RHD-PO-002 / RHD-BOQ-02 / DH-200',
    ],
    'DH-Q-ALT-001': [
      '# Q-ALT-001 - Alternative Window Quote',
      '## Quote',
      'Alternative supplier quote: 14 units at EUR 565/unit',
      'Total: EUR 7910',
      '## Status',
      'Alternative scenario quote - NOT AWARDED. Scenario S2.',
      '## Links',
      'Scenario S2 / WINDOWS (IFC) / DH-300',
    ],
  };
}

const DOC_REVISION = 'A';

/**
 * Generate the six demo PDFs into demo-data/commercial-house/documents/.
 * Returns the list of written file paths.
 */
export function generateDemoPdfs({ manifest, anchorDate, repoRoot }) {
  const docs = manifest.documents;
  const outDir = resolve(
    repoRoot || resolve(HERE, '../..'),
    'demo-data/commercial-house/documents',
  );
  mkdirSync(outDir, { recursive: true });
  const contents = docContent(anchorDate);
  const written = [];
  for (const doc of docs) {
    const lines = [
      ...header(doc.code, doc.title, anchorDate),
      ...(contents[doc.code] || []),
      '',
      `Links: ${doc.links.join(' / ')}`,
      '',
      'Riverside House - Commercial Demo | Synthetic Demo Evidence | ARISH_DEMO_RHD_V1',
    ];
    const pdf = buildPdf(lines);
    const outPath = resolve(outDir, doc.file);
    writeFileSync(outPath, pdf);
    written.push(outPath);
  }
  return written;
}

// CLI: node scripts/demo/commercial-house-documents.mjs --anchor-date 2026-09-17
if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const args = process.argv.slice(2);
  const anchorIdx = args.indexOf('--anchor-date');
  const anchorDate = anchorIdx !== -1 ? args[anchorIdx + 1] : '2026-09-17';
  const manifestPath = resolve(HERE, '../../demo-data/commercial-house/commercial-house-demo.v1.json');
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
  const files = generateDemoPdfs({ manifest, anchorDate, repoRoot: resolve(HERE, '../..') });
  for (const f of files) {
    console.log('wrote', f.replace(`${resolve(HERE, '../..')}/`, ''));
  }
}

function readFileSyncText(p) {
  // local import-free read to keep this module dependency-free
  // eslint-disable-next-line global-require
  return require('node:fs').readFileSync(p, 'utf8');
}