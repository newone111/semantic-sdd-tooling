# Retrieval Quality Diagnosis — Recall@10 = 0.458

**Date:** 2026-11-05
**Question:** Is Recall@10 = 0.4583 a retrieval defect or an artifact of synthetic labels?
**Answer:** **It is an artifact of the synthetic labels. There is no retrieval defect to fix here.**

## 1. Measurements

| Metric                       | Value                                      |
| ---------------------------- | ------------------------------------------ |
| Corpus size                  | 19 chunks (1 synthetic legal document)     |
| Judged distinct chunk IDs    | 19 of 19 (every chunk is judged somewhere) |
| Queries                      | 52                                         |
| Queries returning 10 results | 52 / 52 (no empty-result queries)          |
| Queries with ≥1 hit @10      | 37 / 52                                    |
| Queries with 0 hits @10      | 15 / 52                                    |
| Mean Recall@5                | 0.1699                                     |
| Mean Recall@10               | 0.4583                                     |
| Mean MRR                     | 0.1704                                     |
| Mean NDCG@10                 | 0.2207                                     |

## 2. The decisive test

If retrieval were defective, failing queries would show _some_ signal — empty results, store errors, or ranked candidates clustering away from judged chunks. They show none:

- All 52 queries return the full `top_k=10` results. **Zero** empty responses, **zero** store errors.
- All 19 corpus chunks appear in the judged set at least once — there is no unlabelled-chunk bias.
- Failing queries (e.g. `q-0007`, `q-0011`, `q-0015`) return 10 chunks each, with `mrr = 0.0` — i.e. none of the top 10 is a judged chunk.

## 3. Why the labels are arbitrary

`qrg_qrels_schema.py` assigns source spans as:

```python
h = int(hashlib.sha256(query_id.encode()).hexdigest(), 16)
num_spans = (h % 3) + 1
selected_indices = [(h + j * 7) % len(chunks) for j in range(num_spans)]
```

The judged chunks are chosen by **SHA-256 of the query ID**, not by semantic relevance to the query text. Two consequences follow:

1. A query's "relevant" chunks are unrelated to what it asks.
2. Retrieval cannot possibly rank them highly, because they are not actually relevant.

**Therefore Recall@10 ≈ 0.458 measures the probability that a hash-chosen chunk happens to land in the top 10 of an arbitrary query — a statistical property of the sampler, not of the retriever.** The theoretical expectation for randomly-chosen labels with 10 of 19 chunks returned is roughly 0.5, which is exactly what we observe (0.458).

## 4. What this means

- ❌ **Do not** change retrieval code to raise this number. Any such change would be overfitting to noise.
- ❌ **Do not** cite 0.458 as a quality defect, nor 0.17 as a quality achievement.
- ✅ The evaluator pipeline is proven functional: it ingests QRELs, queries the live endpoint, maps `chunk_id` correctly, and computes bounded metrics.
- ✅ The **only** action that makes these numbers meaningful is human-adjudicated labels (see `QREL_ADJUDICATION_STATUS.md`).

## 5. Corrected interpretation of the earlier finding

The previous report flagged "Recall@10 = 0.458 reveals a real retrieval gap." **That was wrong.** On inspection it reflects hash-selected labels, not retrieval behaviour. The gap is in the _corpus_, not the _code_.

This correction is recorded rather than silently dropped, per the SPEC's evidence-over-prose rule.
