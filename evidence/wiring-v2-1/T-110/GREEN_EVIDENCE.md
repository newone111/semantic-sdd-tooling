# T-110 GREEN Evidence — Safe Query Admission

## Fix Applied
Replaced `asyncio.Semaphore` + `asyncio.wait_for(sem.acquire(), timeout=0.0)` with
`asyncio.Queue(maxsize=N)` pre-filled with N slot tokens in `rag-service/app/main.py` (lifespan)
and `rag-service/app/routers/query.py` (admission check).

### Mechanism
- **Admission**: `slots.get_nowait()` — atomic, raises `QueueEmpty` iff no tokens exist.
  Never falsely rejects when slots are free.
- **Release**: `slots.put_nowait(None)` in `finally` block, guarded by `slot_acquired` flag
  to prevent returning a token that was never taken.
- **Capacity**: Queue `maxsize` = `settings.QUERY_MAX_CONCURRENCY` (clamped to UCRA capacity).

## Test Results (all 7 pass)

```
tests/test_c2_measured_concurrency.py::test_c2_semaphore_respects_ucra_capacity PASSED
tests/test_c2_measured_concurrency.py::test_c2_429_returned_at_limit PASSED
tests/test_c2_measured_concurrency.py::test_c2_no_oversubscription PASSED
tests/test_query_admission.py::test_t110_free_slots_admit_concurrent_requests PASSED
tests/test_query_admission.py::test_t110_saturated_rejection_returns_429 PASSED
tests/test_query_admission.py::test_t110_no_permit_leak_on_exception PASSED
tests/test_query_admission.py::test_t110_cancel_before_acquire_does_not_leak PASSED
```

## Boundary Tests Verified
1. **Free-slot admission**: 2 concurrent requests with 2 free slots → both admitted (no 429).
2. **Saturated rejection**: All slots exhausted externally → next request gets 429 immediately.
3. **No permit leak on exception**: Retrieval raises RuntimeError → slot returned, subsequent request admitted.
4. **Cancel-before-acquire**: Waiting request cancelled → no permit leak after cleanup.

## Files Changed
- `rag-service/app/main.py` — lifespan creates `query_slots: asyncio.Queue` instead of `query_semaphore`
- `rag-service/app/routers/query.py` — admission uses `get_nowait()`/`put_nowait()` with `slot_acquired` guard
- `rag-service/tests/test_query_admission.py` — new T-110 test suite (4 tests)
- `rag-service/tests/test_c2_measured_concurrency.py` — updated to use `query_slots` Queue API

## Commit
Local commit on `fix/wiring-v2-1-atomic` (not pushed, not merged).