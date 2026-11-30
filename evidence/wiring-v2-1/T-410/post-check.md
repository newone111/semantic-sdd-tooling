# T-410 Post-Check: Health vs Readiness Separation (WR-14)

## Summary
Separated liveness (`/health/live`) from readiness (`/health/ready`) in rag-service.
Updated docker-compose.yml healthcheck to probe `/health/ready` instead of `/health`.

## Changes Made

### rag-service/app/routers/health.py
- Moved `import redis` to module level (was local import inside endpoint, preventing test mocking)
- Added `from fastapi.responses import JSONResponse` for explicit status code control
- `/health/ready` now returns HTTP 503 with `{"status": "unavailable", "services": {...}}` when any dependency is down
- `/health/ready` returns HTTP 200 with `{"status": "ok", "services": {...}}` only when all deps are reachable
- `/health/live` unchanged — always returns 200

### docker-compose.yml
- rag-service healthcheck test changed from `http://localhost:8007/health` to `http://localhost:8007/health/ready`
- Container will now be marked unhealthy during startup or when FalkorDB/UCRA are unreachable

### rag-service/tests/test_health_readiness.py (new)
- `test_health_live_always_200`: liveness always 200
- `test_health_ready_503_when_falkordb_down`: readiness 503 when FalkorDB ping fails
- `test_health_ready_503_when_ucra_down`: readiness 503 when UCRA /health fails
- `test_health_ready_200_when_all_deps_up`: readiness 200 when both deps healthy

## Test Results
```
tests/test_health_readiness.py::test_health_live_always_200 PASSED       [ 25%]
tests/test_health_readiness.py::test_health_ready_503_when_falkordb_down PASSED [ 50%]
tests/test_health_readiness.py::test_health_ready_503_when_ucra_down PASSED [ 75%]
tests/test_health_readiness.py::test_health_ready_200_when_all_deps_up PASSED [100%]
======================== 4 passed, 2 warnings in 0.76s =========================
```

## Contract Verification
| Condition | Expected | Actual | Status |
|-----------|----------|--------|--------|
| Process alive, FalkorDB down → /health/live | 200 | 200 | ✅ |
| Process alive, FalkorDB down → /health/ready | 503 | 503 | ✅ |
| Process alive, UCRA down → /health/ready | 503 | 503 | ✅ |
| All deps up → /health/live | 200 | 200 | ✅ |
| All deps up → /health/ready | 200 | 200 | ✅ |
| Docker healthcheck probes /health/ready | yes | yes | ✅ |

## Gate References
- G-OPS: Health/readiness separation enables correct orchestrator restart behavior
- IC-14: Docker healthcheck reflects actual service readiness, not just process liveness