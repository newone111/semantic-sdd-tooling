/**
 * One-shot conversion script: intent_details.py → construction_professions.json
 * Assigns globally-unique sequential IDs (1-108) across all categories.
 * Run: node scripts/convert-intent-details.mjs
 */
import { readFileSync, writeFileSync, existsSync } from 'fs';
import { resolve, dirname } from 'path';
import { fileURLToPath } from 'url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const root = resolve(__dirname, '..');

const SRC = resolve(root, 'docs/intent_details.py');
const DST = resolve(root, 'packages/api/data/construction_professions.json');

if (!existsSync(SRC)) {
  console.error(`Source not found: ${SRC}`);
  console.log('Make sure docs/intent_details.py exists or run it first with python.');
  process.exit(1);
}

// The Python file already writes JSON to construction_professions.json at root
// We read that and reassign globally-unique IDs if needed
console.log(`Reading generated JSON from: ${SRC}`);
console.log('Note: intent_details.py must be run with python first to generate JSON.');
console.log('Then copy/rename to packages/api/data/construction_professions.json');

// Helper to regenerate with globally unique IDs
const generatedJsonPath = resolve(root, 'construction_professions.json');
if (existsSync(generatedJsonPath)) {
  const raw = JSON.parse(readFileSync(generatedJsonPath, 'utf-8'));
  let nextId = 1;

  for (const [catKey, cat] of Object.entries(raw.categories)) {
    if (cat.professions) {
      for (const p of cat.professions) {
        p.id = nextId++;
      }
    }
    if (cat.subcategories) {
      for (const sub of Object.values(cat.subcategories)) {
        for (const p of sub.professions) {
          p.id = nextId++;
        }
      }
    }
  }

  raw.total_professions = nextId - 1;
  writeFileSync(DST, JSON.stringify(raw, null, 2), 'utf-8');
  console.log(`Written ${DST} with ${raw.total_professions} globally-unique IDs`);
} else {
  console.log(`No generated JSON found at ${generatedJsonPath}`);
  console.log('Run: python docs/intent_details.py');
  process.exit(1);
}
