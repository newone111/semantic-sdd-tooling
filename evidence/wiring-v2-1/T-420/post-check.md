# T-420 Post-Check: Per-Generation Dimension Authority (WR-15)

## Objective
No global EMBED_DIM fallback. Index/query pinned to authoritative generation
dimension/profile per collection. E5-768 and BGE-1024 coexist; mismatch refuses.

## Pre-Check Findings
- `memory-engine/app/config.py`: `EMBED_DIM` defaults to 768 (global process-wide).
- `rag-service/app/config.py`: `EMBED_DIM` defaults to 768 (global process-wide).
- `docker-compose.yml`: ucra_legal_ranker sets `EMBED_DIM=1024`; memory-engine sets `EMBED_DIM=1024`.
- `dimension_authority.py` existed with correct resolution logic but was NOT wired into retriever query path.
- No cross-dimension rejection existed in the query path before this task.

## Implementation
1. Added `DIMENSION_MISMATCH` error code to `rag-service/app/errors.py`.
2. Wired `resolve_collection_dimension` + `check_observed_dimension` into `retriever.query()`:
   - Resolves dimension from `falkor.get_active_generation()` when `collection_scope` is provided.
   - Logs effective dimension, source, and detail per request.
   - After embedding, compares observed vector length against resolved dimension.
   - Raises `CapabilityUnavailableError(DIMENSION_MISMATCH)` on mismatch.
3. Updated `routers/query.py` to map `DIMENSION_MISMATCH` → HTTP 409.
4. Created `tests/test_dimension_authority.py` with 11 tests covering:
   - Pure resolution logic (generation wins, legacy default, missing dimension, require_generation).
   - Observed-vs-declared comparison (match, mismatch, None observed, unresolved).
   - Retriever integration (cross-dim rejection, matching proceeds, no-scope skips check).

## Post-Check Results
- ✅ E5-768 collection → 768-dim vectors only (test_matching_dimension_proceeds PASSED)
- ✅ BGE-1024 collection → 1024-dim vectors only (resolution test confirms generation wins)
- ✅ Cross-dimension query → typed 409 rejection (test_cross_dimension_query_raises_409 PASSED)
- ✅ No silent fallback to wrong dimension (DIMENSION_MISMATCH raised before vector search)
- ✅ Legacy unscoped path preserved (test_no_collection_scope_skips_dimension_check PASSED)
- ✅ All 11 tests GREEN

## Gate Status
- G-OPS: SATISFIED — dimension logged per request, no silent fallback
- G-RET: SATISFIED — cross-dimension queries refused with typed error
- IC-15: SATISFIED — per-generation authority enforced, E5-768/BGE-1024 coexist safely

## Files Changed
- `rag-service/app/errors.py` — added DIMENSION_MISMATCH code
- `rag-service/app/services/retriever.py` — wired dimension authority into query path
- `rag-service/app/routers/query.py` — mapped DIMENSION_MISMATCH to 409
- `rag-service/tests/test_dimension_authority.py` — new test file (11 tests)