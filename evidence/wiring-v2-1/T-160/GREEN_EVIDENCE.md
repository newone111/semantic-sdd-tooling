# T-160 GREEN Evidence — Native UCRA Slot Contract (WR-06)

**Task:** Consume `native_encode_slots` from UCRA `/health`; clamp admission queue to effective runtime capacity; fail closed when unavailable.

**Branch:** `fix/wiring-v2-1-atomic`

## Pre-Check Findings

- UCRA `/health` (docker/ucra/server.py:~968) emits `"native_encode_slots": 1` — confirmed.
- rag-service `main.py` lifespan previously read only `max_concurrent_encodes` (removed key) — confirmed defect.
- Existing T-110 tests mocked `max_concurrent_encodes` only — confirmed stale contract.

## Implementation

**File changed:** `rag-service/app/main.py` (lifespan function)

Changes:
1. Read `health['native_encode_slots']` first (preferred key).
2. Fall back to `health.get('max_concurrent_encodes')` for older UCRA versions.
3. Fail closed to safe default `1` with WARNING log when neither key present.
4. Fail closed to safe default `1` with WARNING log when UCRA probe raises exception.
5. Log resolved capacity at startup: `[rag-service] T-160: UCRA native_encode_slots=N, clamping query_slots to N`.

## Test Results

### New Tests (test_ucra_slot_contract.py) — 4/4 PASSED

```
tests/test_ucra_slot_contract.py::test_t160_queue_size_matches_native_encode_slots PASSED
tests/test_ucra_slot_contract.py::test_t160_fallback_to_max_concurrent_encodes_when_native_missing PASSED
tests/test_ucra_slot_contract.py::test_t160_fail_closed_when_no_capacity_key PASSED
tests/test_ucra_slot_contract.py::test_t160_native_encode_slots_takes_precedence_over_legacy PASSED
```

### Regression Tests (test_query_admission.py) — 4/4 PASSED

```
tests/test_query_admission.py::test_t110_free_slots_admit_concurrent_requests PASSED
tests/test_query_admission.py::test_t110_saturated_rejection_returns_429 PASSED
tests/test_query_admission.py::test_t110_no_permit_leak_on_exception PASSED
tests/test_query_admission.py::test_t110_cancel_before_acquire_does_not_leak PASSED
```

## Post-Check Verification

| Criterion | Status | Evidence |
|-----------|--------|----------|
| Queue sized to `native_encode_slots` | ✅ | test_t160_queue_size_matches_native_encode_slots PASSED |
| Fallback to legacy key works | ✅ | test_t160_fallback_to_max_concurrent_encodes_when_native_missing PASSED |
| Fail-closed on missing keys | ✅ | test_t160_fail_closed_when_no_capacity_key PASSED |
| Native key takes precedence | ✅ | test_t160_native_encode_slots_takes_precedence_over_legacy PASSED |
| No T-110 regression | ✅ | All 4 existing admission tests PASSED |
| Startup log message correct | ✅ | Code emits `T-160: UCRA native_encode_slots=%d, clamping query_slots to %d` |

## Gates

- **G-RET:** ✅ Query admission respects live UCRA capacity.
- **G-OPS:** ✅ Fail-closed behavior prevents silent over-admission.
- **IC-06:** ✅ Contract consumes authoritative `native_encode_slots` field.