/**
 * Create Riverside demo Evidence anchors (Evidence -[:SUPPORTS]-> Issue) through
 * the SANCTIONED BFF source-entities path, mirroring the frozen
 * adapters/evidence build_evidence_envelopes contract exactly:
 *   source: { system: "document", instance: "doc-rhd", recordType: "evidence",
 *             recordId: "{docId}|{page}|{paragraph}" }
 *   references: [{ SUPPORTS, outgoing -> openproject/op-rhd recordType "issue" }]
 * No anchor is invented: each pairs a REAL ingested document with a REAL issue.
 *
 * Idempotent: stable recordIds (canonical upsert).
 */
const { randomUUID, createHash } = await import('node:crypto');
const ARISH = 'http://localhost:3080';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36';
const PROJECT = '53abe40f-9f41-461e-9662-a25da034b327';
const TENANT = 'test_55f09eee';
const SCOPE = { tenantId: TENANT, projectSourceId: 'riverside-house-commercial-demo' };

// one anchor per (document, issue) pairing from SPEC §18 links
const ANCHORS = [
  { docId: 'DH-A201-Window-Schedule', issue: 'RFI-DH-001', page: 1, para: 4, snippet: 'Supplier frame and submittal dimensions require confirmation against model openings (see RFI-DH-001).' },
  { docId: 'DH-RFI-001-Window-Opening-Clarification', issue: 'RFI-DH-001', page: 1, para: 2, snippet: 'Confirm model opening dimensions versus supplier submittal dimensions for the aluminium window package prior to installation. Status: Open (RFI-DH-001).' },
  { docId: 'DH-S202-Upper-Slab-Reinforcement', issue: 'ISSUE-DH-002', page: 1, para: 3, snippet: 'Demo design quantity reference: 4500 kg; rebar delivery inspection reference: DH-QA-001.' },
  { docId: 'DH-QA-001-Rebar-Delivery-Inspection', issue: 'ISSUE-DH-002', page: 1, para: 2, snippet: 'Ordered: 4800 kg (RHD-PO-002); Received: 3900 kg; Outstanding: 900 kg; BOQ required: 4500 kg. Open issue: ISSUE-DH-002.' },
  { docId: 'DH-Q-ALT-001-Alternative-Window-Quote', issue: 'ISSUE-DH-004', page: 1, para: 3, snippet: 'Alternative scenario quote - NOT AWARDED. Scenario S2.' },
];

async function main() {
  // Reuse the orchestrator's session when provided: LibreChat rate-limits logins
  // (429) after a handful of them, and a full demo run invokes several scripts.
  let token = process.env.ARISH_TOKEN || '';
  if (!token) {
    const login = await fetch(`${ARISH}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'User-Agent': UA, Origin: ARISH, Referer: `${ARISH}/login` },
      body: JSON.stringify({ email: 'w2probe@arish.ai', password: 'W2probe!postreview2026' }),
    });
    if (login.status !== 200) throw new Error(`login failed ${login.status}`);
    token = (await login.json()).token;
  }
  const now = new Date().toISOString();

  for (const a of ANCHORS) {
    const evidence_key = `${a.docId}|${a.page}|${a.para}`;
    const entityPayload = {
      entityType: 'Evidence',
      name: `Evidence ${a.docId} p${a.page}`,
      attributes: {
        canonicalKey: evidence_key,
        documentId: a.docId,
        page: a.page,
        paragraph: a.para,
        snippet: a.snippet,
        seedMarker: 'ARISH_DEMO_RHD_V1',
      },
      references: [
        { relationshipType: 'SUPPORTS', direction: 'outgoing',
          source: { system: 'openproject', instance: 'op-rhd', recordType: 'issue', recordId: a.issue },
          scope: SCOPE },
      ],
    };
    const envelope = {
      schemaVersion: '1.0',
      eventId: randomUUID(),
      eventType: 'source.entity.upsert',
      occurredAt: now,
      source: { system: 'document', instance: 'doc-rhd', recordType: 'evidence', recordId: evidence_key, updatedAt: now },
      scope: { projectSourceId: SCOPE.projectSourceId },
      entity: entityPayload,
      provenance: {
        adapter: 'evidence-bridge',
        adapterVersion: '1.0.0',
        importedAt: now,
        contentHash: 'sha256:' + createHash('sha256').update(JSON.stringify(a, null, 0)).digest('hex'),
      },
    };
    const res = await fetch(`${ARISH}/api/twin/projects/${PROJECT}/source-entities`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'User-Agent': UA, Origin: ARISH, Referer: `${ARISH}/`, 'Content-Type': 'application/json' },
      body: JSON.stringify(envelope),
    });
    const body = await res.text();
    console.log(`${evidence_key}: HTTP ${res.status} ${body.slice(0, 100)}`);
    if (res.status >= 400) process.exit(1);
  }
  console.log('done');
}

main().catch((e) => { console.error('FATAL', e.message); process.exit(1); });