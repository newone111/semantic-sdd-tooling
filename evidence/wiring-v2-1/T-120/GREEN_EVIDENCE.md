# T-120 GREEN Evidence — Retriever DTO Wiring (WR-02)

**Task:** SPEC v2.1 T-120 — Verify rag-service query handler correctly maps Retriever.query() dict payload into valid QueryResponse DTO.
**Gate:** G-RET, IC-02
**Branch:** fix/wiring-v2-1-atomic
**Date:** 2026-11-12

## Classification: DEFECT_FOUND_AND_FIXED

WIR-001 at 308a402c implemented correct dict extraction, type validation, store_error/graph_status preservation, and model provenance. However, testing revealed a **verified defect**: the broad `except Exception` handler in `query.py` was catching intentional HTTPException(502) raises from payload validation and re-wrapping them as generic HTTPException(500), violating the typed-degradation contract.

### Defect Found

- **Location:** `rag-service/app/routers/query.py`, lines 160-162
- **Symptom:** Non-dict payload → 500 instead of 502; non-list results → 500 instead of 502
- **Root cause:** `except Exception as exc` caught HTTPException (which inherits from Exception) and re-raised as `HTTPException(status_code=500, detail=str(exc))`
- **Impact:** Typed degradation contract violated — callers could not distinguish bad-payload errors from genuine server failures

### Fix Applied

Added `except HTTPException: raise` before the broad `except Exception` to let typed errors propagate with their original status code:

```python
except HTTPException:
    # T-120 / WR-02: Typed errors (429, 502) raised above must propagate
    # with their original status code. Re-wrapping as 500 would violate
    # the typed-degradation contract (never blank 200, never mask 502).
    raise
except Exception as exc:
    logger.exception("[query] Retrieval failed: %s", exc)
    raise HTTPException(status_code=500, detail=str(exc)) from exc
```

## Test Results

### New Tests (test_retriever_dto.py) — 6/6 PASSED

| Test | Status | Validates |
|------|--------|-----------|
| test_t120_valid_retriever_dict_produces_correct_dto | ✅ PASS | Valid dict → correct DTO with text/scores/metadata/model_id |
| test_t120_non_dict_payload_returns_502 | ✅ PASS | Non-dict payload → typed 502 (not 500, not blank 200) |
| test_t120_results_not_list_returns_502 | ✅ PASS | Non-list results → typed 502 (not 500, not blank 200) |
| test_t120_store_error_preserved_in_dto | ✅ PASS | Store error preserved in response, typed degradation |
| test_t120_graph_status_degraded_preserved | ✅ PASS | Graph degraded status preserved in response |
| test_t120_retriever_exception_returns_500_not_blank | ✅ PASS | Retriever exception → typed 500 with message |

### Regression Tests (test_query_admission.py) — 4/4 PASSED

| Test | Status |
|------|--------|
| test_t110_free_slots_admit_concurrent_requests | ✅ PASS |
| test_t110_saturated_rejection_returns_429 | ✅ PASS |
| test_t110_no_permit_leak_on_exception | ✅ PASS |
| test_t110_cancel_before_acquire_does_not_leak | ✅ PASS |

## POST CHECK Verification

- [x] Valid retriever dict → correct DTO with text/scores/metadata
- [x] Bad payload schema → typed 502 with descriptive detail
- [x] Model/store errors → typed degradation (store_error/graph_status preserved)
- [x] Never blank 200 on error conditions
- [x] No regression in T-110 admission controls

## Changed Files

1. `rag-service/app/routers/query.py` — Added HTTPException passthrough (3 lines)
2. `rag-service/tests/test_retriever_dto.py` — New test file (6 tests, ~230 lines)

## Conclusion

T-120 is **GREEN**. The WIR-001 implementation was structurally correct but had a latent exception-handling defect that masked typed errors. The fix is minimal (3 lines), preserves all existing behavior, and is fully tested.