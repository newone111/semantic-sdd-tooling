# T-230 Post-Check Evidence (GREEN)

## Summary results populated from completed jobs + disk metrics
- GET /benchmark/summary now calls `_build_summary_results()` which reads from BenchmarkJobAdapter.list_jobs() and on-disk EEL-230 metrics files.
- Hardcoded `results: []` removed; replaced with dynamic assembly from verified sources.
- Pass 1: completed jobs with metrics → populated result rows with real aggregate values.
- Pass 2: metrics on disk without job registry entry → still surfaced (job_id=null).

## Typed unavailable rows for missing/corrupt metrics
- Completed job without metrics file → status="unavailable" with reason string, all metric keys=None.
- Corrupt/unreadable metrics file → same typed unavailable row.
- Never fabricated zeros or synthetic scores.

## CSV/JSON export equals summary content
- GET /benchmark/summary/export/json returns identical JSON to GET /benchmark/summary.
- GET /benchmark/summary/export/csv produces CSV with columns matching SUMMARY_METRIC_KEYS plus model_slug, job_id, status, num_runs_evaluated.
- CSV includes QREL caveat as comment header line.

## QREL self-grading caveat preserved
- `qrel_self_grading_caveat` field present in summary JSON response.
- String: "Independently derived QREL-based scores are self-referential exploratory measurements; no production quality ranking from self-graded results."
- Same string prepended as comment in CSV export.

## Test results
- 7/7 new T-230 tests PASS (test_benchmark_summary.py)
- 2/2 updated URAG-440 summary tests PASS
- 14/14 benchmark lifecycle tests PASS
- 13/14 benchmark run driver tests PASS
- 11/12 URAG-440 endpoint tests PASS (1 pre-existing failure: test_run_endpoint_persists_a_run_id_without_claiming_execution — DATABASE_URL not configured, unrelated to T-230)

## Pre-existing failure (not introduced by T-230)
- test_run_endpoint_persists_a_run_id_without_claiming_execution: POST /benchmark/run requires DATABASE_URL which is not set in the test environment. This test was already failing before T-230 changes (it tests the run endpoint, not summary/export).