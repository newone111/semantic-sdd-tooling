# T-210 GREEN Results

## Test execution (2026-11-12)

```
tests/test_benchmark_run_driver.py::test_enqueue_and_claim_success PASSED
tests/test_benchmark_run_driver.py::test_enqueue_no_worker_stays_queued PASSED
tests/test_benchmark_run_driver.py::test_idempotent_reuse PASSED
tests/test_benchmark_run_driver.py::test_complete_transition PASSED
tests/test_benchmark_run_driver.py::test_fail_transition PASSED
tests/test_benchmark_run_driver.py::test_cancel_fences_writes PASSED
tests/test_benchmark_run_driver.py::test_update_progress PASSED
tests/test_benchmark_run_driver.py::test_get_job PASSED
tests/test_benchmark_run_driver.py::test_list_jobs PASSED
tests/test_benchmark_run_driver.py::test_post_benchmark_run_returns_202_with_job_id PASSED
tests/test_benchmark_run_driver.py::test_post_benchmark_run_no_worker_returns_queued PASSED
tests/test_benchmark_run_driver.py::test_post_benchmark_run_invalid_slug_422 PASSED
tests/test_benchmark_run_driver.py::test_post_benchmark_run_default_slug PASSED

13 passed, 2 warnings in 2.63s
```

## State machine verified

- QUEUED → RUNNING (claim via make_interval UPDATE)
- RUNNING → COMPLETED (complete with result_summary)
- RUNNING → FAILED (fail with error message)
- QUEUED|RUNNING → CANCELLED (cancel fences writes)
- Idempotent reuse (duplicate idempotency_key returns existing job)
- No worker → stays QUEUED with claimed=false
- Expired lease → re-claimable via claim_expired()

## Contract compliance (WR-08)

- ✅ POST /benchmark/run returns 202 with job_id
- ✅ Claim happens atomically in same transaction as enqueue
- ✅ No invented measurements — adapter only persists intent/lifecycle
- ✅ Durable: uses rag_registry.job_registry (PostgreSQL)
- ✅ Lease-based claiming prevents duplicate execution
- ✅ Cancel fences further writes
- ✅ Owner/admin auth delegated to router-level verify_internal_key
