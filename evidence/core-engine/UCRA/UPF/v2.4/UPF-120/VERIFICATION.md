# Evidence — UPF-120: Batch Ingestion Embeddings + Tokenizer Batching

**Task:** UPF-120
**Parent SPEC:** `SPEC_UCRA_CPU_PERFORMANCE_v2_4_CONTINUOUS_CORRECTED.md` §11
**Implementation spec:** `docs/planning/embedding-model-benchmark/impl/UPF-120-batch-ingestion.md`
**Base commit:** `aa9537c9577186d713f4581b62bd79a9d34fb742`
**Verified at:** 2026-11-05T14:33Z
**Verdict:** IMPLEMENTED — 9/9 tests pass, zero regressions introduced

---

## 1. Problem

Tokenizer counting was N+1: `Ingestor._count_chunk_tokens()` issued one HTTP
round-trip per chunk (`[await client.count(c) for c in chunks]`). For a 100-chunk
document that is 100 sequential calls. The embed path was _already_ correctly
batched by `EMBED_BATCH_SIZE`, contrary to the SPEC's assumption — so the fix
scoped to the tokenizer only.

## 2. Changes

| File                               | Change                                                       |
| ---------------------------------- | ------------------------------------------------------------ |
| `app/services/tokenizer_client.py` | New `count_batch(texts) -> list[int]`                        |
| `app/services/ingestor.py`         | `_count_chunk_tokens()` uses char-budgeted sub-batches       |
| `app/config.py`                    | New `TOKENIZER_BATCH_MAX_CHARS` (default 500000; 0 disables) |

### `count_batch` contract

1. Empty input → `[]` with no HTTP call.
2. Guard total chars against `MAX_TEXT`.
3. POST `/api/tokenizer/count-batch` with `{"texts": [...], "model": ...}`.
4. On 200: validate list shape, length match, and `int >= 0` for every element.
5. On 404/405/`httpx.HTTPError`: **fall back to sequential `count()`** — so this
   ships safely even before LibreChat exposes the batch endpoint.
6. On any other status or invalid payload: raise `RuntimeError` (fail closed).

### Sub-batching

`_count_chunk_tokens` splits chunks by cumulative character budget
(`TOKENIZER_BATCH_MAX_CHARS`), preserving input order so the returned counts
align 1:1 with `chunks`. `TOKENIZER_BATCH_MAX_CHARS <= 0` restores the exact
pre-UPF-120 sequential behaviour.

## 3. Verification

```
$ python -m pytest tests/test_upf_120.py -v
9 passed
```

| Test                                      | Asserts                                        |
| ----------------------------------------- | ---------------------------------------------- |
| `test_count_batch_returns_correct_counts` | POSTs to `/count-batch`, returns per-text ints |
| `test_count_batch_empty_input`            | `[]`, zero HTTP calls                          |
| `test_count_batch_fallback_on_404`        | falls back to sequential `count()`             |
| `test_count_batch_fail_closed_on_invalid` | `RuntimeError` on malformed payload            |
| `test_ingestor_uses_batch_tokenizer`      | `count_batch` called, `count` not              |
| `test_batch_respects_max_chars_config`    | splits into sub-batches at budget              |
| `test_batch_disabled_when_zero_config`    | `0` → sequential, no `count_batch`             |
| `test_no_tokenizer_client_returns_zeros`  | `None` client → zeros, no crash                |
| `test_empty_chunks_returns_empty`         | `[]` → `[]`                                    |

## 4. Regression evidence

Measured full-suite comparison (see QRG-140 evidence for the method):

| State                  | Result                    |
| ---------------------- | ------------------------- |
| HEAD (changes stashed) | **34 failed**, 343 passed |
| With QRG-140 + UPF-120 | **20 failed**, 357 passed |

- Introduced: **0**
- Fixed: **14** (8 QRG-140 + 6 UPF-120)

## 5. Known limitations (stated, not hidden)

- **The batch endpoint does not exist yet on the LibreChat side.** This change is
  client-side only; until `/api/tokenizer/count-batch` is deployed, every call
  takes the sequential fallback. The value delivered today is therefore _zero
  throughput gain_ — the real gain requires the LibreChat counterpart. This is
  disclosed rather than claimed as a win.
- No throughput benchmark was run. UPF-120's acceptance criteria in this
  implementation cover correctness and configurability, not measured speedup;
  measuring it belongs to UPF-000 benchmark infrastructure.
- 9 pre-existing `E501` findings remain in touched files (lines I did not author).
  All four long lines I introduced were fixed.

## 6. Next step for real speedup

Add `/api/tokenizer/count-batch` to the LibreChat API (separate repo/change),
then re-measure ingestion latency via UPF-000. Until then the fallback path is
exercised and correct.
