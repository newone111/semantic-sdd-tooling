/**
 * Assert the sanctioned Activity COSTED_BY BOQItem edges for the Riverside demo
 * (frozen RELATIONSHIP_CONTRACT: COSTED_BY from Activity to BOQItem).
 * Idempotent: canonical assert is ON CONFLICT DO NOTHING.
 */
const CORE = 'http://localhost:8006';
const KEY = process.env.TWIN_INTERNAL_API_KEY;
const TENANT = 'test_55f09eee';
const SCOPE = { tenantId: TENANT, projectSourceId: 'riverside-house-commercial-demo' };
const OP_INSTANCE = 'op-rhd';
const BOM_INSTANCE = 'bom-rhd';

// activity work-package id -> BOQ item ids (record id = BOQ item uuid)
const MAP = [
  { wp: '81', boq: '1b07f19d-2b4e-400a-8bc5-b0114573cf0c' }, // DH-100 -> RHD-BOQ-01
  { wp: '44', boq: 'd0c0a44c-abd1-4fc6-9e36-cd36d4fb59e5' }, // DH-200 -> RHD-BOQ-02
  { wp: '45', boq: 'bb73677a-3ab5-4ea2-b4cc-534cb9235517' }, // DH-300 -> RHD-BOQ-04
  { wp: '46', boq: '71ac4ba0-2257-4c3a-8cd7-32f4b8fdce5a' }, // DH-400 -> RHD-BOQ-06
  { wp: '47', boq: 'c85a2106-e223-4df3-b9a1-5da8da10dd50' }, // DH-500 -> RHD-BOQ-07
  { wp: '44', boq: '258ac7a0-f0ce-4708-b4ac-ff7aa33e9c16' }, // DH-200 -> RHD-BOQ-03
  { wp: '45', boq: 'e997c5ef-0516-47eb-ac2c-5ca4335be62f' }, // DH-300 -> RHD-BOQ-05
  { wp: '47', boq: '22fd2f5a-fa96-457b-a7e1-c3d9128c4261' }, // DH-500 -> RHD-BOQ-08
];

async function main() {
  if (!KEY) throw new Error('TWIN_INTERNAL_API_KEY required');
  for (const { wp, boq } of MAP) {
    const res = await fetch(`${CORE}/v1/relationships:assert`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Internal-Key': KEY },
      body: JSON.stringify({
        assertion: {
          relationshipType: 'COSTED_BY',
          scope: SCOPE,
          from: { source: { system: 'openproject', instance: OP_INSTANCE, recordType: 'work_package', recordId: wp } },
          to: { source: { system: 'bom_boq', instance: BOM_INSTANCE, recordType: 'boq_item', recordId: boq } },
          attributes: { seededBy: 'scripts/demo/commercial-house-costed-by.mjs', seedMarker: 'ARISH_DEMO_RHD_V1' },
        },
      }),
    });
    const body = await res.text();
    console.log(`wp ${wp} -> boq ${boq}: HTTP ${res.status} ${body.slice(0, 90)}`);
    if (res.status >= 400) process.exit(1);
  }
  console.log('done');
}

main().catch((e) => { console.error('FATAL', e.message); process.exit(1); });