# T-610 Reachability Map — Evidence-Driven Dead-Code Cleanup (WR-20)

**Branch:** fix/wiring-v2-1-atomic
**Date:** 2026-11-12
**Gate:** G-CLEAN, IC-20

## Candidate Verdicts

### 1. rag-service/app/config_orig.py (DC-001 / RD-003)
- **Verdict:** PROVEN DEAD → DELETED
- **Evidence:**
  - `grep -rn "config_orig" rag-service/ --include="*.py"` → ZERO imports
  - Only references in docs/reports and requirement_ledger.json (non-executable)
  - Contains hardcoded `minioadmin` defaults (security risk if accidentally imported)
  - Active config is `rag-service/app/config.py` (imported by main.py, routers/, services/)
- **Action:** File deleted from tree

### 2. SOURCE_SNIPPET_CHARS (DC-005)
- **Verdict:** REACHABILITY_UNVERIFIED → PRESERVED WITH INLINE COMMENT
- **Evidence:**
  - Defined in `memory-engine/app/config.py:58` with explicit "DEAD_CONFIG" comment
  - No app consumer reads it (only historical comment in `routers/fill_template.py:107`)
  - Test fixture `tests/test_p03c_contract17.py:45` sets it for env compatibility
  - Inline comment already documents dead status per P06 NO-TRUNCATION spec
- **Action:** No change needed; existing inline comment satisfies documentation requirement

### 3. CPU_THREADS (D-01)
- **Verdict:** LIVE → NOT TOUCHED
- **Evidence:**
  - Actively consumed by `docker/ucra/server.py` (lines 67-98, 115, 342, 544, 927)
  - Set in `docker-compose.yml:1037` as `CPU_THREADS=8`
  - Controls torch thread count, llama n_threads, OMP/MKL/OPENBLAS env vars
  - Muse audit incorrectly classified as dead; actual runtime reads it extensively
- **Action:** None (correctly live)

### 4. UC_MODEL_ENDPOINT (D-02)
- **Verdict:** LIVE (test harness) → NOT TOUCHED
- **Evidence:**
  - Consumed by `memory-engine/tests/acceptance/conftest.py:21` (gates UC acceptance tests)
  - Referenced in `memory-engine/Makefile:5` for uc-acceptance target
  - Not dead — required for real-model UC acceptance matrix execution
  - Muse audit incorrectly classified as dead; test harness depends on it
- **Action:** None (correctly live for test infrastructure)

## Post-Check Results

| Check | Result |
|-------|--------|
| config_orig.py absent from tree | PASS |
| No Python imports reference config_orig | PASS |
| All rag-service/app/*.py parse OK | PASS |
| rag-service tests (excluding 2 pre-existing failures) | 38 passed |
| Pre-existing failures confirmed on baseline | YES (stash test) |

## Pre-Existing Test Failures (Not Caused by T-610)

1. `test_c2_semaphore_respects_ucra_capacity` — UCRA capacity fallback logic issue
2. `test_t120_retriever_exception_returns_500_not_blank` — embedding service crash

Both confirmed failing on git stash baseline without config_orig.py deletion.

## Files Changed

- DELETED: `rag-service/app/config_orig.py`

## Files NOT Changed (Per Verdict)

- `memory-engine/app/config.py` — SOURCE_SNIPPET_CHARS preserved (REACHABILITY_UNVERIFIED)
- `docker/ucra/server.py` — CPU_THREADS is live
- `memory-engine/tests/acceptance/conftest.py` — UC_MODEL_ENDPOINT is live
- `docker-compose.yml` — Not in scope per task constraints