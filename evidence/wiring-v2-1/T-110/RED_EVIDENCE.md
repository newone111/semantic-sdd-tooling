# T-110 RED Evidence — Free-Slot False Rejection

## Baseline
- Branch: `fix/wiring-v2-1-atomic`
- Commit: `c9b5b7cb6146e22c5465e0c0eaf977144b131400`
- File: `rag-service/app/routers/query.py` (lines 72-83)

## Defect
The admission pattern `await asyncio.wait_for(sem.acquire(), timeout=0.0)` falsely rejects
requests even when semaphore slots are available. The zero-timeout acquire is not atomic with
respect to event-loop scheduling: when two requests arrive concurrently against a semaphore
with 2 free slots, both can observe the semaphore as unavailable and both receive 429.

## Reproduction Test
`tests/test_query_admission.py::test_t110_free_slots_admit_concurrent_requests`

Launches 2 concurrent HTTP requests against a fresh app with `QUERY_MAX_CONCURRENCY=2`.
Both slots are free. Expected: both admitted (non-429). Actual (before fix): both rejected.

## RED Output (pre-fix)
```
E   AssertionError: T-110 FAIL: 2 of 2 requests got 429 with 2 free slots.
E   Statuses: [429, 429].
E   This indicates a false-rejection race in the admission mechanism.
```

## Root Cause
`asyncio.wait_for(sem.acquire(), timeout=0.0)` schedules the acquire coroutine but the
timeout=0.0 causes an immediate TimeoutError if the acquire cannot complete synchronously
in the current microtask. Under concurrent load, the event loop may not have processed the
semaphore's internal wakeup before the timeout fires, causing false rejection.

## Fix Applied
Replaced `asyncio.Semaphore` + `wait_for(timeout=0.0)` with `asyncio.Queue(maxsize=N)`
pre-filled with N slot tokens. Admission uses `queue.get_nowait()` which is atomic and
never falsely rejects when tokens exist. Release uses `queue.put_nowait(None)`.