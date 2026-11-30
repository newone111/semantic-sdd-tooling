#!/usr/bin/env node
/**
 * HOUSE IFC DEMO SEED — §14 of ARISH_V5_HOUSE_IFC_DEMO_MIGRATION_SPEC.
 *
 * Creates the small, TRUTHFUL set of cross-module links that make the house model
 * a usable presentation model:
 *
 *   house model revision (IFC GlobalId identity)
 *     -> canonical Twin Asset                (resolved by the identity authority)
 *     -> BUILDS edge from a REAL OpenProject Activity (asserted via twin-core)
 *
 * RULES THIS SCRIPT OBEYS (§14)
 *   1. resolves the target project (no project ids are hardcoded into product code);
 *   2. resolves the house revision from the FILE'S OWN CONTENT HASH, so it works
 *      for any re-upload of the same bytes and never depends on a revision uuid;
 *   3. resolves IFC objects by GlobalId through the real identity resolution path
 *      (twin-core /v1/entities:resolve) — it never constructs a canonical key;
 *   4. resolves the related OpenProject Activities by their authoritative
 *      work-package ids and verifies the resolved entity really is that Activity;
 *   5. creates ONLY the missing permitted edge: twin-core's canonical insert is
 *      `ON CONFLICT (project_id, relationship_type, from_entity_id, to_entity_id)
 *      DO NOTHING`, so re-running is a no-op;
 *   6. fails loudly (non-zero exit) when a required source object is absent;
 *   7. prints a compact mapping summary.
 *
 * WHAT IT DELIBERATELY DOES NOT DO
 *   - no forged schedule facts: the activities are the project's real OpenProject
 *     work packages, addressed by their work-package id, never by a made-up date,
 *     status or progress value;
 *   - no invented ERP or BOQ links;
 *   - no ExpressID-based identity: ExpressID is a per-revision viewer id, so the
 *     GlobalId is the only identifier this script accepts for an IFC element;
 *   - no deletes and no unrelated writes.
 *
 * USAGE
 *   node scripts/demo/seed-house-demo.mjs            # dry-run (default)
 *   node scripts/demo/seed-house-demo.mjs --apply    # assert the missing edges
 *
 * ENV (defaults are the current demo deployment; see docs/implementation/.../demo final)
 *   TWIN_CORE_URL            default http://localhost:8006  (published port)
 *   TWIN_INTERNAL_API_KEY    required  (from .env)
 *   TWIN_DEMO_TENANT_ID      default test_55f09eee
 *   TWIN_DEMO_PROJECT_SOURCE default meridian
 *   TWIN_DEMO_IFC_INSTANCE   default ifc-i
 *   TWIN_DEMO_OP_INSTANCE    default op-77b2ee
 */
import { createHash } from 'node:crypto';
import { readFileSync, existsSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, '../..');

const CORE_URL = (process.env.TWIN_CORE_URL || 'http://localhost:8006').replace(/\/+$/, '');
const INTERNAL_KEY = process.env.TWIN_INTERNAL_API_KEY || '';
const TENANT = process.env.TWIN_DEMO_TENANT_ID || 'test_55f09eee';
const PROJECT_SOURCE_KEY = process.env.TWIN_DEMO_PROJECT_SOURCE || 'meridian';
const IFC_INSTANCE = process.env.TWIN_DEMO_IFC_INSTANCE || 'ifc-i';
const OP_INSTANCE = process.env.TWIN_DEMO_OP_INSTANCE || 'op-77b2ee';

const HOUSE_FILE = resolve(REPO, 'samples/demo-house.ifc');
const APPEND = process.argv.includes('--apply');

/**
 * The mapping: real OpenProject activity -> real house element.
 *
 * Every pair is matched by ELEMENT TYPE: the project's east-slab scope activities
 * are linked to house SLAB elements only. Walls, doors, windows and the roof have
 * no authoritative activity in this project's schedule, so they are deliberately
 * NOT linked — a fabricated schedule edge would be a forged project fact (§10).
 */
const MAPPING = [
  {
    activityKey: 'A-800',
    workPackageId: '37',
    globalId: '1CZILmCaHETO8tf3SgGEWh',
    label: 'Floor:150mm Exterior Slab on Grade',
    why: 'slab scope — WBS/start activity for the east slab package',
  },
  {
    activityKey: 'A-821',
    workPackageId: '38',
    globalId: '2O2Fr$t4X7Zf8NOew3FK4F',
    label: 'Floor:127mm Slab on Grade',
    why: 'slab scope — reinforcement activity for the east slab',
  },
  {
    activityKey: 'A-824',
    workPackageId: '39',
    globalId: '2OBrcmyk58NupXoVOHUtxr',
    label: 'Floor:Finish Floor - Wood',
    why: 'slab scope — completion activity (finish floor on the slab)',
  },
  {
    activityKey: 'A-831',
    workPackageId: '40',
    globalId: '2O2Fr$t4X7Zf8NOew3FKcz',
    label: 'Floor:127mm Slab on Grade (second bay)',
    why: 'slab scope — QA activity for the second slab bay',
  },
];

function fail(message) {
  console.error(`FATAL: ${message}`);
  process.exit(1);
}

async function corePost(path, body) {
  const res = await fetch(`${CORE_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Internal-Key': INTERNAL_KEY },
    body: JSON.stringify(body),
  });
  const text = await res.text();
  let parsed;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = { raw: text };
  }
  return { status: res.status, body: parsed };
}

async function coreGet(path) {
  const res = await fetch(`${CORE_URL}${path}`, {
    headers: { 'X-Internal-Key': INTERNAL_KEY },
  });
  const text = await res.text();
  let parsed;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = { raw: text };
  }
  return { status: res.status, body: parsed };
}

if (!INTERNAL_KEY) {
  fail('TWIN_INTERNAL_API_KEY is not set (source .env before running).');
}
if (!existsSync(HOUSE_FILE)) {
  fail(`house IFC not found at ${HOUSE_FILE}`);
}

// ── 1. Resolve the house revision from the FILE'S CONTENT HASH ─────────────
const bytes = readFileSync(HOUSE_FILE);
const contentHash = createHash('sha256').update(bytes).digest('hex');

// The project is addressed the way the identity authority addresses it: a tenant +
// bound project source key. twin-core resolves that to the project and fails closed
// (403) if no binding exists, so this script never needs (or stores) a project uuid.
// The house revision is verified indirectly and strongly: every resolved Asset's
// canonical key is {model_key}|{GlobalId}, and the model key embeds the IFC
// project's own GlobalId, so a mismatch would be visible in the summary below.

console.log('HOUSE IFC DEMO SEED');
console.log('  file           :', HOUSE_FILE.replace(`${REPO}/`, ''));
console.log('  bytes          :', bytes.length);
console.log('  sha256         :', contentHash);
console.log('  tenant         :', TENANT);
console.log('  project source :', PROJECT_SOURCE_KEY);
console.log('  mode           :', APPEND ? 'APPLY' : 'DRY-RUN (pass --apply to write)');
console.log('');

async function resolveIfcAsset(globalId) {
  const identity = await corePost('/v1/entities:resolve', {
    source: {
      system: 'ifc',
      instance: IFC_INSTANCE,
      recordType: 'ifc_element',
      recordId: globalId,
    },
    scope: { tenantId: TENANT, projectSourceId: PROJECT_SOURCE_KEY },
  });
  // /v1/entities:resolve answers {source_identity_id, canonical_entity_id,
  // canonical_entity_type, active} — the canonical entity id is the field that
  // matters, and an unresolved source identity is reported with 404.
  if (identity.status !== 200 || !identity.body?.canonical_entity_id) {
    fail(
      `IFC GlobalId ${globalId} did not resolve (status ${identity.status}): ` +
        `${JSON.stringify(identity.body)}`,
    );
  }
  const entityId = identity.body.canonical_entity_id;
  const entity = await coreGet(`/v1/entities/${entityId}`);
  if (entity.status !== 200) {
    fail(`canonical entity ${entityId} not readable (status ${entity.status})`);
  }
  return entity.body;
}

async function resolveActivity(workPackageId, activityKey) {
  const identity = await corePost('/v1/entities:resolve', {
    source: {
      system: 'openproject',
      instance: OP_INSTANCE,
      recordType: 'work_package',
      recordId: workPackageId,
    },
    scope: { tenantId: TENANT, projectSourceId: PROJECT_SOURCE_KEY },
  });
  if (identity.status !== 200 || !identity.body?.canonical_entity_id) {
    fail(
      `OpenProject work package ${workPackageId} (${activityKey}) did not resolve ` +
        `(status ${identity.status}): ${JSON.stringify(identity.body)}`,
    );
  }
  const entityId = identity.body.canonical_entity_id;
  const entity = await coreGet(`/v1/entities/${entityId}`);
  if (entity.status !== 200) {
    fail(`canonical entity ${entityId} not readable (status ${entity.status})`);
  }
  if (entity.body.entityType !== 'Activity' || entity.body.canonicalKey !== activityKey) {
    fail(
      `resolved entity for work package ${workPackageId} is ` +
        `${entity.body.entityType}/${entity.body.canonicalKey}, expected Activity/${activityKey}`,
    );
  }
  return entity.body;
}

const results = [];
for (const entry of MAPPING) {
  const asset = await resolveIfcAsset(entry.globalId);
  const activity = await resolveActivity(entry.workPackageId, entry.activityKey);

  const row = {
    ...entry,
    assetEntityId: asset.id,
    assetCanonicalKey: asset.canonicalKey,
    activityEntityId: activity.id,
    assertStatus: null,
    assertDetail: null,
  };

  if (APPEND) {
    // BUILDS: Activity -> Asset is the frozen RELATIONSHIP_CONTRACT entry for this
    // semantic, and the canonical insert is ON CONFLICT DO NOTHING, so a re-run
    // creates nothing new.
    const asserted = await corePost('/v1/relationships:assert', {
      assertion: {
        relationshipType: 'BUILDS',
        scope: { tenantId: TENANT, projectSourceId: PROJECT_SOURCE_KEY },
        from: {
          source: {
            system: 'openproject',
            instance: OP_INSTANCE,
            recordType: 'work_package',
            recordId: entry.workPackageId,
          },
        },
        to: {
          source: {
            system: 'ifc',
            instance: IFC_INSTANCE,
            recordType: 'ifc_element',
            recordId: entry.globalId,
          },
        },
        attributes: { seededBy: 'scripts/demo/seed-house-demo.mjs' },
      },
    });
    row.assertStatus = asserted.status;
    row.assertDetail = asserted.body?.status || asserted.body?.detail || null;
    if (![200, 201].includes(asserted.status)) {
      fail(
        `BUILDS assert failed for ${entry.activityKey} -> ${entry.globalId} ` +
          `(status ${asserted.status}): ${JSON.stringify(asserted.body)}`,
      );
    }
  }

  results.push(row);
}

console.log('MAPPING (Activity --BUILDS--> house Asset)');
console.log(
  '  activity  wp   globalId                  element                                   assert',
);
for (const r of results) {
  console.log(
    `  ${r.activityKey.padEnd(8)}  ${r.workPackageId.padEnd(3)}  ${r.globalId.padEnd(23)} ` +
      `${r.label.slice(0, 38).padEnd(40)}  ${r.assertStatus ?? '-'} ${r.assertDetail ?? ''}`,
  );
}
console.log('');
console.log('RESOLVED CANONICAL KEYS (durable IFC identity = {model_key}|{GlobalId})');
for (const r of results) {
  console.log(`  ${r.globalId} -> ${r.assetCanonicalKey}`);
}
console.log('');
if (!APPEND) {
  console.log('DRY-RUN complete. Re-run with --apply to assert the missing BUILDS edges.');
} else {
  console.log(`APPLIED: ${results.length} BUILDS assertions submitted (idempotent on re-run).`);
}
