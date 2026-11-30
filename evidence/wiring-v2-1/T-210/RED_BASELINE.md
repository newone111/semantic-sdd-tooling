# T-210 RED Baseline Evidence

## Pre-implementation state (baseline c9b5b7cb)

POST /benchmark/run returned:
```json
{
  "run_id": "<id>",
  "model_slug": "...",
  "run_status": "not_started",
  "executed": false,
  "detail": "Run id persisted by the URAG-430 registry. No benchmark was executed..."
}
```

No durable job queue existed. No consumer claim mechanism. No lease tracking.
The handler wrote only to the file-based run_registry (scripts/embedding_eval/run_registry.py)
which has no claim/progress/failure/completion lifecycle.

## Existing infrastructure inspected

- `scripts/embedding_eval/run_registry.py`: File-based JSON records, no DB, no claiming
- `scripts/embedding_eval/per_model_pipeline.py`: Standalone script, not a service worker
- `memory-engine/app/services/outbox.py`: PostgreSQL outbox with SKIP LOCKED claiming pattern
- `memory-engine/app/services/reembed_worker.py`: Async poll loop consuming generation embed jobs
- `rag_registry.job_registry` table: Existing durable job table with status/idempotency/payload columns

## Decision

Adapt `rag_registry.job_registry` (already exists in database.py schema) as the benchmark
job store. Follow the outbox/reembed_worker claim pattern. No new tables or queues needed.