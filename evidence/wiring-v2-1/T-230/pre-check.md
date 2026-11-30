# T-230 Pre-Check Evidence

## GET /benchmark/summary (before change)
- Line ~148 in memory-engine/app/routers/benchmark.py: `results: list[dict] = []` — hardcoded empty list.
- No call to BenchmarkJobAdapter.list_jobs() or metrics file reading for summary population.
- `metrics_reports_found()` counts disk files but does not feed into results.

## GET /benchmark/metrics/{model_slug} (exists, unwired)
- Endpoint at line ~220 reads per-model metrics.json from EEL-230 output.
- Returns g3_metrics dict with MAP@K, HitRate@K, NDCG@K, MRR, Recall@K.
- NOT called by /benchmark/summary — summary.results stays [].

## BenchmarkJobAdapter (T-210/T-220)
- list_jobs(tenant_id, limit) returns recent benchmark jobs from rag_registry.job_registry.
- get_job(job_id) returns single job with payload including result_summary on completion.
- complete() stores result_summary in payload when worker finishes.

## Metrics on disk
- data/embedding-eval/metrics/bge_m3_Q8_0/metrics.json — present, has cross_run_aggregate
- data/embedding-eval/metrics/embeddinggemma_2_Q8_0/metrics.json — present
- data/embedding-eval/metrics/Qwen3_0_6B_Q8_0/metrics.json — present

## QREL self-grading caveat
- SPEC v2.1 §T-230: "QREL self-grading caveat preserved in output"
- Source string from SPEC_CPU_EMBEDDING...v4_1 §P-02: "Independently derived QREL-based scores are self-referential exploratory measurements; no production quality ranking from self-graded results."
- Must appear in summary metadata and export headers.

## Conclusion
DEFECT CONFIRMED: summary.results is hardcoded [] despite completed jobs and metrics existing.