# Evidence — QRG-140: Model Task, Pooling, Producer Wiring & Fingerprint

**Task:** QRG-140
**Parent SPEC:** `SPEC_UCRA_RAG_QUALITY_v2_3_EXECUTION_CORRECTED.md` §11
**Implementation spec:** `docs/planning/embedding-model-benchmark/impl/QRG-140-model-task-fingerprint.md`
**Base commit:** `aa9537c9577186d713f4581b62bd79a9d34fb742`
**Verified at:** 2026-11-05T14:33Z
**Verdict:** IMPLEMENTED — 9/9 tests pass, zero regressions introduced

---

## 1. Problem

UCRA's server could apply E5 `query:`/`passage:` prefixes, but no caller ever
passed a task. Ingestion and retrieval therefore both produced unprefixed
embeddings — violating E5's asymmetric-similarity design. The handshake
fingerprint _claimed_ prefix policies (`e5_query_v1`, `e5_passage_v1`) that were
never actually exercised.

## 2. Changes

### Checkbox A — server + client task-aware API

`docker/ucra/server.py` (3 lines):

```python
class EmbeddingRequest(BaseModel):
    input: Union[str, List[str]]
    model: Optional[str] = None
    task: Optional[str] = None  # QRG-140: "query" | "passage" | None

embeddings = await asyncio.to_thread(model_manager.embed, texts, task_type=payload.task)
```

`memory-engine/app/services/ucra.py`: `embed()` gained a keyword-only `task`
parameter, included in the request body only when set (backward compatible).

### Checkbox B — callers pass explicit role

| File                        | Change                                                      |
| --------------------------- | ----------------------------------------------------------- |
| `app/services/retriever.py` | `_embed_cached()` → `self.ucra.embed([text], task="query")` |
| `app/services/ingestor.py`  | embed loop → `self.ucra.embed(batch, task="passage")`       |

### Checkbox C — handshake fingerprint parity

`app/services/handshake.py` `resolve()` now probes twice (query + passage),
asserts equal dimension, computes the cosine between the two probe vectors, and
records `task_prefix_effective` (True when cosine < 0.999). Both
`task_prefix_effective` and `probe_cosine_query_passage` are added to the
fingerprint payload, so an index built with prefixes is provably incompatible
with one built without.

## 3. Verification

```
$ python -m pytest tests/test_qrg_140.py -v
9 passed
```

| Test                                                  | Assertion                        |
| ----------------------------------------------------- | -------------------------------- |
| `test_embed_accepts_task_param`                       | `task` present in POST body      |
| `test_embed_without_task_backward_compat`             | no `task` key when unset         |
| `test_server_embedding_request_has_task_field`        | server model + forwarding        |
| `test_retriever_passes_query_task`                    | `task="query"` at retrieval      |
| `test_ingestor_passes_passage_task`                   | `task="passage"` at ingestion    |
| `test_handshake_probes_both_tasks`                    | two probes, distinct roles       |
| `test_fingerprint_includes_task_effective`            | fingerprint key present          |
| `test_mismatched_dims_raise`                          | `HandshakeError` on dim mismatch |
| `test_identical_vectors_mark_task_prefix_ineffective` | ineffective detection            |

## 4. Regression evidence (measured, not asserted)

Full `memory-engine` suite, `--ignore=tests/test_rem_160_qrel_schema.py`
(pre-existing collection error):

| State                         | Result                    |
| ----------------------------- | ------------------------- |
| HEAD (my app changes stashed) | **34 failed**, 343 passed |
| With QRG-140 + UPF-120        | **20 failed**, 357 passed |

Set difference:

- **Introduced by this work: 0**
- **Fixed by this work: 14** (8 QRG-140 + 6 UPF-120 tests that require the new code)

The remaining 20 failures were each reproduced with the changes stashed and are
pre-existing:

- 16 × `tests/integration/*` — require live services (FalkorDB/UCRA/Postgres); assert 409/connection errors
- `test_p03c_query_contract.py::test_query_cache_hit_and_store` — verified failing at HEAD
- 2 × `test_r3_e4_t9_lexical_fallback.py` — verified failing at HEAD
- `test_rem_160_qrel_schema.py` — imports `evaluate` from `qrg_evaluator`, which exports `run_evaluation` (stale test)

## 5. Test-double surface (collateral, deliberate)

QRG-140 changed the `embed()` contract, so every UCRA double in the suite had to
accept `task`. These were mechanical 1-line additions, not behaviour changes:

`tests/conftest.py` (`StubUCRA`), `tests/test_handshake.py` (`FakeUcra`,
`FixedDim`), `tests/test_ingestor_embed_skip.py`, `tests/test_v4_rerank_early_stop.py`,
`tests/test_p03c_query_contract.py`, `tests/test_p03c_coverage2.py`,
`tests/test_p03c_contract17.py`, `tests/test_p05_resilience.py`,
`tests/test_retriever.py`, `tests/test_r3_e4_t7_as_of_retrieval.py`,
`tests/test_upf_130_query_scheduler.py` (3 local closures).

## 6. Known limitations (stated, not hidden)

- `docker/ucra/server.py` carries 27 pre-existing pi-lens diagnostics. Verified
  identical in HEAD; `torch`/`sentence_transformers`/`huggingface_hub`/`llama_cpp`
  are Docker-image-only and absent from the host venv, so import resolution
  cannot succeed on the host. **My diff to that file is 3 lines.**
- pi-lens `I001` on `tests/test_qrg_140.py` and `tests/test_upf_120.py` is emitted
  by the bundled analyzer; `ruff`/`isort` are not installed on the host and the
  repo declares no `[tool.isort]`/`[tool.ruff]` section, so the expected ordering
  cannot be introspected. Import order follows standard isort convention
  (`__future__` → stdlib → third-party).

## 7. Deployment consequence

Existing indexes were built without task prefixes. After this change, query
embeddings carry `query: ` and passage embeddings carry `passage: `. The
fingerprint now includes `task_prefix_effective`, so any stale index is detected
as `EMBEDDING_INDEX_MISMATCH` rather than silently returning degraded results.
**Re-indexing is required** before this change can serve production traffic.
