# T-320 GREEN Evidence: Archive Fail-Closed Fence

**Date:** 2026-11-12
**Branch:** fix/wiring-v2-1-atomic
**Gate:** G-WRK, IC-13

## Implementation Summary

Replaced `processArchive` false-success path with explicit NOT_SUPPORTED rejection.
Added `ARCHIVE_STORAGE_ENABLED` feature flag (default false). Even when flag is true,
without a real vector storage implementation wired below the guard, archive jobs are
still rejected — preventing any future accidental re-introduction of silent success.

## Changes

### api/server/workers/compactionWorker.js
- Removed unconditional `vectorStored: true` assignment
- Removed DB update that set `archived: true` without actual archival
- Added `ARCHIVE_STORAGE_ENABLED` env-based feature flag (default false)
- Two-tier fail-closed guard:
  1. Flag off → NOT_SUPPORTED with reason "Vector storage not implemented"
  2. Flag on but no implementation → NOT_SUPPORTED with reason "implementation missing"
- Both paths return `{ archived: false, vectorStored: false, status: 'NOT_SUPPORTED' }`
- Warning logged in both cases for observability

### api/server/workers/__tests__/archiveProcessor.spec.js (NEW)
- 5 tests covering all fence states
- All mocks isolate processArchive from Redis/Mongo/LLM dependencies

## Test Results

```
PASS server/workers/__tests__/archiveProcessor.spec.js
  T-320: processArchive fail-closed fence
    when ARCHIVE_STORAGE_ENABLED is not set (default)
      ✓ returns NOT_SUPPORTED status with vectorStored=false
      ✓ does NOT throw — returns graceful rejection
    when ARCHIVE_STORAGE_ENABLED=false explicitly
      ✓ returns NOT_SUPPORTED status with vectorStored=false
    when ARCHIVE_STORAGE_ENABLED=true but no implementation wired
      ✓ still returns NOT_SUPPORTED — flag alone is insufficient
      ✓ never sets vectorStored=true without real storage

Test Suites: 1 passed, 1 total
Tests:       5 passed, 5 total
```

## Post-Check Verification

| Scenario | Expected | Actual | Status |
|----------|----------|--------|--------|
| No env var set | NOT_SUPPORTED, vectorStored=false | ✓ | PASS |
| ARCHIVE_STORAGE_ENABLED=false | NOT_SUPPORTED, vectorStored=false | ✓ | PASS |
| ARCHIVE_STORAGE_ENABLED=true (no impl) | NOT_SUPPORTED, vectorStored=false | ✓ | PASS |
| vectorStored=true ever returned | NEVER | ✓ Never | PASS |
| Silent success possible | NO | ✓ No | PASS |

## WR-13 / IC-13 Compliance

- **Truthful state:** `vectorStored` is only ever `false` until a real durable write is wired.
- **Fail-closed:** No code path returns success without implementation. Feature flag alone is insufficient.
- **No scope widening:** Only `processArchive` modified. No changes to rag-service/, memory-engine/, docker-compose.yml.