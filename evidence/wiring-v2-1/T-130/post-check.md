# T-130 Post-Check: RAG Delegation Fail-Closed (WIR-002)

## Status: REUSE_VERIFIED ✅

The WIR-002 fix at commit `308a402c` already satisfies the fail-closed contract.
No reimplementation was required — the test suite was added to prove positive
conformance.

## Verification Contract

| Scenario | Expected | Observed | Verdict |
|----------|----------|----------|---------|
| rag-service 500 | Typed error DELEGATION_FAILED, request_id, zero local results | ✅ 500 propagated with typed envelope | PASS |
| rag-service timeout | 502 DELEGATION_UNREACHABLE, request_id, zero local results | ✅ 502 with typed envelope | PASS |
| rag-service connection refused | 502 DELEGATION_UNREACHABLE, request_id, zero local results | ✅ 502 with typed envelope | PASS |
| rag-service 200 | Pass-through upstream response | ✅ dict returned unchanged | PASS |
| Local retrieval on failure | NEVER called when RAG_SERVICE_URL set | ✅ handshake.resolve never invoked | PASS |

## Implementation Evidence

File: `memory-engine/app/routers/canonical_query.py` lines ~460-510

```python
# WIR-002 / DEC-02: delegation proxy — forward to rag-service when configured.
if _cfg.RAG_SERVICE_URL:
    ...
    try:
        async with httpx.AsyncClient(timeout=55.0) as client:
            resp = await client.post(...)
            if resp.status_code == 200:
                return resp.json()
            # WIR-002 / DEC-02: FAIL-CLOSED. Do not fall back to local retrieval.
            return JSONResponse(
                status_code=resp.status_code if 400 <= resp.status_code < 600 else 502,
                content={
                    "request_id": _request_id,
                    "code": "DELEGATION_FAILED",
                    "upstream_status": resp.status_code,
                    ...
                },
            )
    except Exception as _exc:
        # WIR-002 / DEC-02: FAIL-CLOSED on transport errors too.
        return JSONResponse(
            status_code=502,
            content={
                "request_id": _request_id,
                "code": "DELEGATION_UNREACHABLE",
                ...
            },
        )
```

The delegation block returns early with a JSONResponse on ANY failure path.
The local retrieval logic (handshake.resolve, retriever.query, etc.) only
executes when `RAG_SERVICE_URL` is empty (delegation disabled).

## Test Evidence

File: `memory-engine/tests/test_delegation_fail_closed.py`

```
tests/test_delegation_fail_closed.py::TestDelegationFailClosed::test_upstream_500_returns_delegation_failed PASSED
tests/test_delegation_fail_closed.py::TestDelegationFailClosed::test_upstream_timeout_returns_delegation_unreachable PASSED
tests/test_delegation_fail_closed.py::TestDelegationFailClosed::test_upstream_connection_refused_returns_delegation_unreachable PASSED
tests/test_delegation_fail_closed.py::TestDelegationFailClosed::test_upstream_200_passthrough PASSED
tests/test_delegation_fail_closed.py::TestDelegationFailClosed::test_no_local_retrieval_on_delegation_failure PASSED
========================= 5 passed, 1 warning in 2.54s =========================
```

## Gate Criteria

- **G-RET**: ✅ Typed error responses with request_id on delegation failure
- **IC-03**: ✅ No silent fallback to local retrieval when delegation is configured

## Classification

`REUSE_VERIFIED` — existing implementation at 308a402c is correct per SPEC v2.1 T-130.
Test suite added as durable proof; no source code modification required.