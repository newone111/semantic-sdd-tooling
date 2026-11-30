/**
 * Assert the sanctioned Activity REQUIRES Material edges for the Riverside demo.
 *
 * Frozen RELATIONSHIP_CONTRACT: REQUIRES is `Activity -> Material` (inverse
 * REQUIRED_BY). This is the GOVERNED path the entity-context assembler already
 * traverses for procurement:
 *
 *   Activity -REQUIRES-> Material <-SUPPLIES- PurchaseOrderItem <-CONTAINS- PurchaseOrder
 *
 * Without it the procurement section resolves empty (the demo previously asserted
 * only COSTED_BY Activity->BOQItem, which has no BOQItem->Material continuation in
 * the frozen contract). Idempotent: canonical assert is ON CONFLICT DO NOTHING.
 */
const CORE = 'http://localhost:8006';
const KEY = process.env.TWIN_INTERNAL_API_KEY;
const TENANT = 'test_55f09eee';
const SCOPE = { tenantId: TENANT, projectSourceId: 'riverside-house-commercial-demo' };
const OP_INSTANCE = 'op-rhd';
const ERP_INSTANCE = 'erp-rhd';

// activity work-package id -> ERP item code (Material), matched to the demo POs
const MAP = [
  { wp: '81', item: 'RHD-CONC-C30' },   // DH-100 -> RHD-PO-001
  { wp: '44', item: 'RHD-REBAR-B500' }, // DH-200 -> RHD-PO-002
  { wp: '45', item: 'RHD-WIN-ALU-DG' }, // DH-300 -> RHD-PO-003
  { wp: '45', item: 'RHD-WIN-HW' },     // DH-300 -> RHD-PO-006 (window hardware, USD)
  { wp: '46', item: 'RHD-MEM-EPDM' },   // DH-400 -> RHD-PO-004
  { wp: '47', item: 'RHD-FLOOR-OAK' },  // DH-500 -> RHD-PO-005
];

async function main() {
  if (!KEY) throw new Error('TWIN_INTERNAL_API_KEY required');
  for (const { wp, item } of MAP) {
    const res = await fetch(`${CORE}/v1/relationships:assert`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Internal-Key': KEY },
      body: JSON.stringify({
        assertion: {
          relationshipType: 'REQUIRES',
          scope: SCOPE,
          from: { source: { system: 'openproject', instance: OP_INSTANCE, recordType: 'work_package', recordId: wp } },
          to: { source: { system: 'erpnext', instance: ERP_INSTANCE, recordType: 'item', recordId: item } },
          attributes: { seededBy: 'scripts/demo/commercial-house-requires.mjs', seedMarker: 'ARISH_DEMO_RHD_V1' },
        },
      }),
    });
    const body = await res.text();
    console.log(`wp ${wp} REQUIRES ${item}: HTTP ${res.status} ${body.slice(0, 90)}`);
    if (res.status >= 400) process.exit(1);
  }
  console.log('done');
}

main().catch((e) => { console.error('FATAL', e.message); process.exit(1); });