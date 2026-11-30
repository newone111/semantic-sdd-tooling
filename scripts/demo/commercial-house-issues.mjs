/**
 * Create the four Riverside demo Issue/RFI/Risk records through the SANCTIONED
 * BFF source-entities onboarding path (W3 - the same canonical upsert the OP
 * adapter uses; OpenProject exposes no RFI/Constraint work-package type, so
 * the issue stream is onboarded as source entities with BLOCKS references to
 * the real OpenProject work packages).
 *
 * Idempotent: canonical upsert with stable recordIds (re-run = no duplicates).
 */
const ARISH = 'http://localhost:3080';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36';
const { randomUUID, createHash } = await import('node:crypto');
const PROJECT = '53abe40f-9f41-461e-9662-a25da034b327';
// full scope as the OP adapter emits it: the frozen schema requires tenantId in
// EVERY references[].scope; the BFF auto-stamps only the envelope-level one.
const TENANT = 'test_55f09eee';
const SCOPE = { tenantId: TENANT, projectSourceId: 'riverside-house-commercial-demo' };

const ISSUES = [
  { code: 'RFI-DH-001', name: 'RFI-DH-001 Window opening / supplier dimension clarification', priority: 'High', status: 'Open', blocksWp: '45', text: 'Supplier frame/submittal dimensions require confirmation against model/opening before installation. (DH-A201 / DH-RFI-001 / RHD-PO-003)' },
  { code: 'ISSUE-DH-002', name: 'ISSUE-DH-002 Reinforcement delivery incomplete', priority: 'High', status: 'Open', blocksWp: '44', text: '3900 kg received vs 4500 kg BOQ requirement (RHD-BOQ-02 / RHD-PO-002 / DH-200 / DH-QA-001).' },
  { code: 'RISK-DH-003', name: 'RISK-DH-003 Envelope completion threatens interior start', priority: 'High', status: 'Open', blocksWp: '47', text: 'DH-500 depends on both envelope branches (DH-300/DH-400); window package has delayed procurement.' },
  { code: 'ISSUE-DH-004', name: 'ISSUE-DH-004 Potential excess rebar order', priority: 'Medium', status: 'Open', blocksWp: '44', text: 'Calculated SCENARIO opportunity EUR 426 (CALCULATED_ESTIMATE, not an authoritative saving; RHD-BOQ-02 / RHD-PO-002).' },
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

  for (const issue of ISSUES) {
    const entityPayload = {
      entityType: 'Issue',
      name: issue.name,
      attributes: { canonicalKey: issue.code, subject: issue.name, category: 'demo-issue', priority: issue.priority, status: issue.status, description: issue.text, seedMarker: 'ARISH_DEMO_RHD_V1' },
      references: [
        { relationshipType: 'BLOCKS', direction: 'outgoing',
          source: { system: 'openproject', instance: 'op-rhd', recordType: 'work_package', recordId: issue.blocksWp },
          scope: SCOPE },
      ],
    };
    const envelope = {
      schemaVersion: '1.0',
      eventId: randomUUID(),
      eventType: 'source.entity.upsert',
      occurredAt: now,
      source: { system: 'openproject', instance: 'op-rhd', recordType: 'issue', recordId: issue.code, updatedAt: now },
      scope: { projectSourceId: SCOPE.projectSourceId },
      entity: entityPayload,
      provenance: {
        adapter: 'commercial-house-demo',
        adapterVersion: '1.0.0',
        importedAt: now,
        contentHash: 'sha256:' + createHash('sha256').update(JSON.stringify(entityPayload, null, 0)).digest('hex'),
      },
    };
    const res = await fetch(`${ARISH}/api/twin/projects/${PROJECT}/source-entities`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'User-Agent': UA, Origin: ARISH, Referer: `${ARISH}/`, 'Content-Type': 'application/json' },
      body: JSON.stringify(envelope),
    });
    const body = await res.text();
    console.log(`${issue.code}: HTTP ${res.status} ${body.slice(0, 120)}`);
    if (res.status >= 400) process.exit(1);
  }
  console.log('done');
}

main().catch((e) => { console.error('FATAL', e.message); process.exit(1); });