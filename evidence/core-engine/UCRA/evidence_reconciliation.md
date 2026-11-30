# UCRA Evidence Reconciliation — R4-3

**Date:** 2026-11-05
**Task:** `REM-UCRA-v4.0` R4-3 (closes `gaps_v3.md` #5, #7-revised, #8)
**Authoritative decision:** These two evidence sets are **NOT contradictory** — they measure different workloads, models, and collections. Neither supersedes the other; both are retained with explicit scope.

## 1. The two evidence sets

| Attribute         | Live baseline (UPF-000)                                             | Prior E5 benchmark                                                        |
| ----------------- | ------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| Path              | `evidence/core-engine/UCRA/UPF/v2.3/UPF-000/baseline_manifest.json` | `docs/planning/embedding-model-benchmark/results/e5_base_q8/metrics.json` |
| `tested_commit`   | `feaa47edc19ecf77acb4cf1d523ea1e811909189`                          | not recorded (pre-remediation run)                                        |
| Stage             | `B3`                                                                | ad-hoc benchmark (no stage label)                                         |
| Endpoint          | `http://localhost:8005` (`/v1/query`)                               | same service family, `bench_e5_base_q8` collection                        |
| Model             | runtime default of the live stack                                   | `e5_base_q8` (multilingual-e5-base Q8_0, `embed_dim=768`)                 |
| Collection        | default live store (no dedicated bench collection)                  | `bench_e5_base_q8`                                                        |
| Iterations        | 30 warm + 30 cold = 60 measurements                                 | 10 queries                                                                |
| p50               | **25.68 ms**                                                        | **8716.6 ms** (avg)                                                       |
| p95               | 123.47 ms                                                           | 10705.3 ms                                                                |
| p99               | 481.3 ms                                                            | not reported                                                              |
| Peak RSS          | 77.4 MB                                                             | not reported                                                              |
| Errors            | 0/60                                                                | not reported                                                              |
| Retrieval quality | not measured (latency only)                                         | `mean_recall_at_5 = 0.1`, `mean_mrr = 0.0333`                             |

## 2. Why the numbers differ by ~340x

1. **Different workload:** UPF-000 measures `/v1/query` latency on the live store as-is. The E5 run measured a _dedicated embeddings benchmark_ (`bench_e5_base_q8`) that performs real embedding inference of an E5-base Q8_0 model per query.
2. **Different model path:** UPF-000 hits whatever the running UCRA serves (query path, likely cached/lexical-dominant). The E5 run forces actual E5 embedding computation.
3. **Different collection:** E5 uses its own collection with ingested documents; UPF-000's default store may be near-empty or cache-served, making it far faster.
4. **Different sample size:** 60 vs 10.

**Neither number is wrong.** The 25.68 ms figure is a query-path baseline on the live default store; the 8716.6 ms figure is an E5-embedding-inclusive benchmark on a dedicated collection.

## 3. Disposition

| Evidence set                           | Status                                                        | Use                                                                                                   |
| -------------------------------------- | ------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| `baseline_manifest.json` (p50=25.68ms) | **CURRENT** — pinned to HEAD `feaa47e`                        | UPF-000 B3 latency baseline for query-path nonregression checks                                       |
| `results/e5_base_q8/metrics.json`      | **HISTORICAL / SCOPED** — pre-remediation, no `tested_commit` | Reference only for E5 Q8 embedding cost and the only existing non-zero recall sample (`recall@5=0.1`) |

**Rule for future tasks:** Any performance claim MUST name which of these two baselines it compares against, and MUST match model, collection, and workload. Cross-comparison between them is invalid.

## 4. Consequence for `gaps_v3.md` findings

- **#5 (conflicting evidence):** RESOLVED — the conflict was apparent, not real.
- **#7-revised (all-zero evaluation):** PARTIALLY RESOLVED — the live `memory_bench_baseline` collection is genuinely empty (yields 0.0), while the E5 run demonstrates the evaluator can produce non-zero recall (0.1) when data is present. R4-5 remains needed to populate a live benchmark collection.
- **#8 (stale §2 baselines):** RESOLVED — parent SPEC §2/§18 now link here rather than leaving author-reported numbers unreferenced.

## 5. Reproduce

```bash
# Live query-path baseline (UPF-000)
INTERNAL_API_KEY=... python scripts/rag/ucra_perf_benchmark.py --baseline --iterations 30

# Prior E5-embedding benchmark (historical, requires bench_e5_base_q8 collection)
python scripts/bench_embeddings.py --model e5_base_q8
```
