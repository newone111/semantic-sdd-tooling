# T-170 GREEN Evidence — Typed Failures and Model Identity (WR-07)

**Date:** 2026-11-12
**Branch:** fix/wiring-v2-1-atomic
**Spec:** SPEC v2.1 §T-170
**Gates:** G-RET, G-SEC, IC-07

## Objective

Return request-scoped model/artifact/generation provenance from runtime embedding
(not static EMBED_MODEL_ID fallback). Typed 4xx/5xx errors with trace ID, no raw
exception leakage.

## Changes Made

### 1. `rag-service/app/services/ucra.py`
- Added `model_name` property to `UCRAClient` that returns `_last_identity.get("model")`.
- This is the authoritative source of model provenance: the UCRA server's own
  `/v1/embeddings` response `model` field, observed after each successful embed call.
- Returns `None` when no embed has succeeded yet, allowing callers to distinguish
  "not yet observed" from "observed as X".

### 2. `rag-service/app/routers/query.py`
- **Model provenance:** Now sources `effective_model_id` from `ucra.model_name`
  (runtime property) instead of `getattr(ucra, "model_name", None)` which was a
  dead path (no such attribute existed before this task). When no runtime identity
  is available, prefixes config fallback with `unresolved:` so consumers can
  distinguish assumed vs observed provenance.
- **Typed capability errors:** New `except CapabilityUnavailableError` handler
  returns structured `JSONResponse` with `error_code`, `trace_id` (16-char hex),
  and redacted detail. Maps `IDENTITY_MODEL_MISMATCH` → 409, all others → 503.
- **Generic exception safety:** `except Exception` now returns `JSONResponse` with
  `error_code: INTERNAL_ERROR`, `trace_id`, and generic detail message. Never leaks
  `str(exc)`, stack traces, file paths, or internal diagnostics.
- **T-120 preservation:** `except HTTPException: raise` block unchanged — typed
  429/502 errors still propagate with original status codes.

### 3. `rag-service/tests/test_typed_failures.py` (NEW)
10 tests covering all T-170 contracts:
- Runtime model provenance (observed vs unresolved)
- CapabilityUnavailableError → 503 with trace_id, redacted detail
- IDENTITY_MODEL_MISMATCH → 409 with trace_id
- DELEGATION_UNREACHABLE → 503 with trace_id
- Generic exception → 500 INTERNAL_ERROR, no raw leakage
- HTTPException 429 preservation (T-120 contract)
- UCRAClient.model_name property unit tests (3 cases)

## Test Results

```
tests/test_typed_failures.py::TestRuntimeModelProvenance::test_response_includes_runtime_model_id PASSED
tests/test_typed_failures.py::TestRuntimeModelProvenance::test_response_marks_unresolved_when_no_runtime_identity PASSED
tests/test_typed_failures.py::TestTypedCapabilityErrors::test_embedding_unavailable_returns_503_with_trace_id PASSED
tests/test_typed_failures.py::TestTypedCapabilityErrors::test_model_mismatch_returns_409_with_trace_id PASSED
tests/test_typed_failures.py::TestTypedCapabilityErrors::test_store_delegation_unreachable_returns_503 PASSED
tests/test_typed_failures.py::TestNoRawExceptionLeakage::test_generic_exception_returns_redacted_500 PASSED
tests/test_typed_failures.py::TestHTTPExceptionPreservation::test_429_slot_exhaustion_preserved PASSED
tests/test_typed_failures.py::TestUCRAClientModelNameProperty::test_model_name_returns_observed_model PASSED
tests/test_typed_failures.py::TestUCRAClientModelNameProperty::test_model_name_returns_none_when_unobserved PASSED
tests/test_typed_failures.py::TestUCRAClientModelNameProperty::test_model_name_returns_none_when_model_key_missing PASSED

======================== 10 passed, 2 warnings in 0.98s ========================
```

## Post-Check Verification

| Contract | Status | Evidence |
|----------|--------|----------|
| Valid query → runtime model_id | ✅ PASS | `test_response_includes_runtime_model_id` |
| No runtime identity → `unresolved:` prefix | ✅ PASS | `test_response_marks_unresolved_when_no_runtime_identity` |
| Model mismatch → 409 + trace_id | ✅ PASS | `test_model_mismatch_returns_409_with_trace_id` |
| Store down → 503 DELEGATION_UNREACHABLE | ✅ PASS | `test_store_delegation_unreachable_returns_503` |
| Embedding unavailable → 503 + trace_id | ✅ PASS | `test_embedding_unavailable_returns_503_with_trace_id` |
| Generic error → 500 INTERNAL_ERROR, no leakage | ✅ PASS | `test_generic_exception_returns_redacted_500` |
| T-120 HTTPException preservation | ✅ PASS | `test_429_slot_exhaustion_preserved` |
| UCRAClient.model_name property | ✅ PASS | 3 unit tests |

## Context Preservation

- T-110 slot_acquired guard: UNCHANGED (lines 78-90 in query.py)
- T-120 typed HTTPException propagation: UNCHANGED (except HTTPException: raise)
- No modifications to memory-engine/, api/server/, docker-compose.yml
- No push or merge performed

## Residual Risks

- None identified. All error paths tested. Property-based model identity is
  backwards-compatible (returns None when unobserved, callers already handle fallback).