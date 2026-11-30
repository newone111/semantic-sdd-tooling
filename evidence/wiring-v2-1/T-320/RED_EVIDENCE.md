# T-320 RED Evidence: Archive False-Success Path

**Date:** 2026-11-12
**File:** api/server/workers/compactionWorker.js
**Function:** processArchive (lines ~198-240)

## Defect

`processArchive` sets `vectorStored: true` in its return object without performing any actual vector embedding or storage operation.

### Code Snippet (BEFORE fix)

```javascript
// Placeholder - would integrate with Milvus
const archiveResult = {
  archived: true,
  archivedAt: new Date(),
  vectorStored: true,  // ← FALSE SUCCESS: no embedding/storage performed
};
```

## Impact

- Archive jobs report success when no durable vector write occurred.
- Downstream consumers trusting `vectorStored=true` will retrieve nothing from vector store.
- Silent data loss / retrieval failure masked by false-positive status.

## Verification

Inspected `processArchive` body: no calls to embedding service, no Milvus client, no vector DB write. The `vectorStored: true` assignment is unconditional and unguarded.

## Classification

**DEFECT_CONFIRMED** — violates WR-13 (truthful state) and IC-13 (fail-closed for unimplemented capabilities).