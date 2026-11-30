# T-220 GREEN Evidence — Lab Cancel/Resume/Review Lifecycle (WR-09)

**Date:** 2026-11-12
**Branch:** fix/wiring-v2-1-atomic
**Spec:** SPEC v2.1 WR-09
**Gates:** G-LAB, G-SEC, IC-09

## Implementation Summary

Added three POST endpoints to `memory-engine/app/routers/benchmark.py`:

- `POST /v1/benchmark/runs/{job_id}/cancel` — transitions QUEUED|RUNNING → CANCELLED, fences writes
- `POST /v1/benchmark/runs/{job_id}/resume` — re-queues CANCELLED|FAILED → QUEUED; idempotent for active jobs; 409 for COMPLETED
- `POST /v1/benchmark/runs/{job_id}/review` — validates QREL file exists/readable; marks reviewed in payload; 400 if QREL missing; 409 if not COMPLETED

Extended `BenchmarkJobAdapter` in `memory-engine/app/services/benchmark_job_adapter.py`:

- `resume(job_id)` — idempotent state transition with previous_status tracking
- `validate_qrel_access(qrels_path, actor_id, is_admin)` — static validation helper

Permission model: X-Actor-Id + X-Is-Admin headers; owner or admin required (403 otherwise).

## Test Results

```
tests/test_benchmark_lifecycle.py::test_cancel_running_job_returns_cancelled PASSED
tests/test_benchmark_lifecycle.py::test_cancel_unauthorized_actor_returns_403 PASSED
tests/test_benchmark_lifecycle.py::test_cancel_admin_bypasses_owner_check PASSED
tests/test_benchmark_lifecycle.py::test_cancel_nonexistent_job_returns_404 PASSED
tests/test_benchmark_lifecycle.py::test_resume_cancelled_job_requeues PASSED
tests/test_benchmark_lifecycle.py::test_resume_already_queued_is_idempotent PASSED
tests/test_benchmark_lifecycle.py::test_resume_completed_job_returns_409 PASSED
tests/test_benchmark_lifecycle.py::test_review_completed_job_with_qrels_succeeds PASSED
tests/test_benchmark_lifecycle.py::test_review_without_qrels_returns_400 PASSED
tests/test_benchmark_lifecycle.py::test_review_non_completed_job_returns_409 PASSED
tests/test_benchmark_lifecycle.py::test_review_unauthorized_actor_returns_403 PASSED
tests/test_benchmark_run_driver.py (13 tests) ALL PASSED

======================== 24 passed, 2 warnings in 2.83s ========================
```

## Post-Check Verification

| Requirement | Status | Evidence |
|---|---|---|
| Cancel running job → CANCELLED | ✅ | test_cancel_running_job_returns_cancelled |
| Resume cancelled → re-queued | ✅ | test_resume_cancelled_job_requeues |
| Review without QREL → 400 | ✅ | test_review_without_qrels_returns_400 |
| Unauthorized actor → 403 | ✅ | test_cancel_unauthorized_actor_returns_403, test_review_unauthorized_actor_returns_403 |
| Idempotent resume → no duplicate | ✅ | test_resume_already_queued_is_idempotent |
| Admin bypasses owner check | ✅ | test_cancel_admin_bypasses_owner_check |
| Non-existent job → 404 | ✅ | test_cancel_nonexistent_job_returns_404 |
| Resume COMPLETED → 409 | ✅ | test_resume_completed_job_returns_409 |
| Review non-COMPLETED → 409 | ✅ | test_review_non_completed_job_returns_409 |
| Existing T-210 tests unbroken | ✅ | All 13 test_benchmark_run_driver tests pass |

## Files Changed

- `memory-engine/app/routers/benchmark.py` — 3 new routes + permission helper
- `memory-engine/app/services/benchmark_job_adapter.py` — resume() + validate_qrel_access()
- `memory-engine/tests/test_benchmark_lifecycle.py` — 11 new tests (created)

## Scope Compliance

- ✅ No rag-service/ modifications
- ✅ No api/server/ modifications
- ✅ No docker-compose.yml modifications
- ✅ No push or merge performed
- ✅ Built on T-210 adapter without rewriting it