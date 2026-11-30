# T-310 Pre-Check: Workers Never Started (RED)

**Date:** 2026-11-12
**Branch:** fix/wiring-v2-1-atomic
**Task:** T-310 (Compaction worker startup/recovery, WR-12)

## Inspection

### 1. `api/server/index.js` — No import or call of `createWorkers`

Searched entire file for `createWorkers`, `compactionWorker`, `workers/`:
- **Zero imports** of `./workers/compactionWorker` or any worker module.
- **Zero calls** to `createWorkers()`.
- **Zero shutdown hooks** referencing worker close/cleanup.

The server bootstrap (`startServer`) initializes MongoDB, Redis streams, MCPs, OAuth, migrations, community schema, background sync, and stream services — but **never starts BullMQ workers**.

### 2. `api/server/workers/compactionWorker.js` — Exports exist but are unused

- Line 266: `function createWorkers()` defined.
- Line 365: `createWorkers` exported in `module.exports`.
- Grep across entire `api/server/` directory confirms `createWorkers` appears **only** in this file (definition + export). No consumer exists.

### 3. `api/server/jobs/compactionQueue.js` — Fail-closed on REDIS_URL (T-430)

- Lines 14–22: Exits with code 1 if `REDIS_URL` is unset (unless `ARISH_LOCAL_DEV_REDIS=true`).
- This is correct and must be preserved. Workers depend on `redisConnection` from this module.

## Conclusion

**RED confirmed.** Compaction, summarize, fact-extract, and archive workers are defined but never instantiated. Jobs enqueued to BullMQ queues will accumulate indefinitely with no consumer. This is the defect T-310 addresses.

## Evidence Files

- `pre-check-red.md` (this file)
- `workerBootstrap.spec.js` (test confirming RED → will flip GREEN after implementation)