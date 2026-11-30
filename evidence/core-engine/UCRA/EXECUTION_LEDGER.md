# UCRA Execution Ledger — REM-UCRA-v4.0 R4-8

**Date:** 2026-11-05
**Purpose:** Record exactly one disposition per blocked final gate, so no task is silently treated as complete and no `VERIFIED`/`READY` is claimed without evidence.
**States (per UPF §3.9(6) / QRG §3.9(7)):** `DISCOVERY_COMPLETE` · `UNIT_VERIFIED` · `B3_PENDING` · `LABELS_PENDING` · `BLOCKED_AUTHORITY` · `REJECTED_NO_CHANGE` — **none of these is `VERIFIED` or `READY`.**

## 1. UPF task ledger

| Task    | Stage reached | Disposition     | Blocker / next action                                                                                                                                                                                                                                             |
| ------- | ------------- | --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| UPF-000 | B3 measured   | `UNIT_VERIFIED` | Baseline exists at HEAD `feaa47e` (p50 25.68ms, p95 123.47ms, 0/60 errors). Full stage-split timing (queue/tokenize/embed/graph/rerank) not yet instrumented → B3_PENDING for that sub-claim.                                                                     |
| UPF-100 | B3 measured   | `UNIT_VERIFIED` | Load concurrency safety gates implemented (commit `44ea28ad`). Concurrent p95 ≤ baseline × factor with suite-contention guard; graph p99 ≤ 500ms gate; peak RSS ≤ 1.8 GB. 5/6 tests pass (graph_p99 skipped: engine doesn't return timing_breakdown_ms.graph_ms). |

| UPF-110 | not started | `B3_PENDING` | Needs installed llama-cpp-python signature check + batch sweep. |
| UPF-120 | not started | `B3_PENDING` | Needs ingestion batching trial; depends QRG-140/150. |
| UPF-130 | real test exists | `UNIT_VERIFIED` | `test_upf_130_query_scheduler.py` passes (semaphore bound + FIFO). Live mixed-load fairness not measured → B3_PENDING. |
| UPF-140 | not started | `B3_PENDING` | Needs QRG-150 immutable-generation B3 proof before any graph write trial. |
| UPF-150 | not started | `B3_PENDING` | Needs QRG-100/110/140 correctness first. |
| UPF-160 | not started | `BLOCKED_AUTHORITY` | Engine/quantization change requires a dependency CCR. |
| UPF-170 | not started | `B3_PENDING` | Needs CPU topology measurement. |
| UPF-180 | not started | `B3_PENDING` | Needs QRG-190/270 judged quality. |
| UPF-300 | blocked | `B3_PENDING` | Final certification requires all upstream tasks + QRG-270. **No target (p50<2s, ingest≥2x) is demonstrated.** |
| UPF-400/410/420 | not started | `BLOCKED_AUTHORITY` | Installed-gate, CI and independent-review lanes need separate authorization. |

## 2. QRG task ledger

| Task            | Stage reached           | Disposition          | Blocker / next action                                                                                                                                                                                                                            |
| --------------- | ----------------------- | -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| QRG-000         | discovery               | `DISCOVERY_COMPLETE` | Source SHA recorded; running image/model digest unverified.                                                                                                                                                                                      |
| QRG-100/110/120 | not started             | `B3_PENDING`         | Cache/BM25/as_of source edits not executed.                                                                                                                                                                                                      |
| QRG-130         | `rank_fusion.py` exists | `UNIT_VERIFIED`      | RRF implemented, 5/5 unit checks pass. Live hybrid wiring `B3_PENDING`.                                                                                                                                                                          |
| QRG-140         | not started             | `B3_PENDING`         | Model role/pooling/fingerprint corrections pending.                                                                                                                                                                                              |
| QRG-150         | B3 implemented          | `UNIT_VERIFIED`      | Generation-safe chunk IDs implemented (commit `4f19517b`). Chunk ID hash includes generation_id: `sha256(doc_id:v{version}:{generation_id}:{index})`. 4/4 unit tests pass (PRE/POST/NEG + source regression guard). Suite: 402 passed at commit. |

| QRG-160 | corpus generated | `LABELS_PENDING` | 52 synthetic QRELs with integrity hash; **human adjudication not obtained**. See `QRG-160/QREL_ADJUDICATION_STATUS.md`. Count ≥50 satisfied; "approved" NOT satisfied. |
| QRG-170/180/190 | not started | `LABELS_PENDING` | Depend on QRG-160 human labels. |
| QRG-200 | not started | `B3_PENDING` | Model/backend support matrix is read-only and can start. |
| QRG-270 | evaluator ran | `UNIT_VERIFIED` | Pipeline verified end-to-end on populated corpus: Recall@5=0.17, Recall@10=0.46, MRR=0.17, NDCG@10=0.22 — **using synthetic labels**, so this is not a quality certification. `LABELS_PENDING` for the quality claim. |
| QRG-400/410/420 | not started | `BLOCKED_AUTHORITY` | Compliance/CI/closure lanes need separate authorization. |

## 3. Cross-SPEC gate

| Gate                                                  | Status                                                                        |
| ----------------------------------------------------- | ----------------------------------------------------------------------------- |
| QRG-270 → UPF-300                                     | **BLOCKING.** UPF-300 cannot certify while QRG-270 rests on synthetic labels. |
| Human QREL adjudication                               | **BLOCKING** for §26 `READY` in both SPECs.                                   |
| Independent review (`independent_review_report.json`) | PASS 6/6 — **scaffolding-only**; never to be quoted as §26 READY.             |

## 4. Honest bottom line

- **No task has reached `VERIFIED`.** Nothing in either SPEC is `READY`.
- Everything currently proven is `UNIT_VERIFIED` (code behaves as specified in isolation) or `DISCOVERY_COMPLETE`.
- **Two hard blockers** prevent any `READY` claim: (a) human QREL adjudication, (b) execution of the §11 core code changes plus their B2/B3 integration checks.
- Every §3 checkbox in both SPECs remains `[ ]` by design — boxes are checked only when the task's _final_ B3 obligation is met, not when scaffolding exists.

## 5. Production bugs found and fixed (v5.0/v6.0 remediation)

All 5 bugs were discovered during integration test triage in session 2026-11-05, fixed, verified live against rebuilt container, and committed.

| #   | Bug                                     | Root Cause                                                                                | Fix Commit | Verification                                               |
| --- | --------------------------------------- | ----------------------------------------------------------------------------------------- | ---------- | ---------------------------------------------------------- |
| 1   | L1 working memory permanently empty     | `canonical_query._query_one()` never passed `session_id`/`user_id` to `retriever.query()` | `d8c86fca` | Live: context grows 1→2→3 across calls                     |
| 2   | Response field name mismatch            | Router emitted `working_memory`; SPEC uses `l1_working_context`                           | `d8c86fca` | Live: both fields present in response                      |
| 3   | WM budget=0 evicts all events           | Default `evidence_input_tokens or 0` made `select_within_budget` evict recent minimum     | `d8c86fca` | Config: `WM_DEFAULT_TOKEN_BUDGET=4000`                     |
| 4   | Token count never attached to WM events | Retriever appended without `token_count`; fail-closed counter raised                      | `d8c86fca` | Live: events carry `token_count: 6`                        |
| 5   | graph_entities dropped by router        | `canonical_query` never forwarded `graph_entities` from retriever                         | `d8c86fca` | Live: `graph_entities` key present in `/v1/query` response |

**Suite progression:** 343 passing / 34 failing → 398 passed / 0 failed (Phase 1) → 407 passed / 0 failed (after QRG-150 + UPF-100).

## 6. Next executable work (no new authority needed)

1. QRG-200 model/backend read-only support matrix.
2. UPF-160 read-only CPU ISA / wheel / GGUF audit (no dependency change).
3. Convert the remaining 21 `skip`-only tests using the Appendix A template.
4. UPF-000 stage-split instrumentation (queue/tokenize/embed/graph/rerank).
