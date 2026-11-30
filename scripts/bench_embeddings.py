#!/usr/bin/env python3
"""
Embedding Model Benchmark Runner for UCRA — Multi-Channel RAG Evaluation

Usage:
  python bench_embeddings.py --model <model_id> [--skip-ingest] [--search-mode MODE]

Model IDs: e5_base_q8, eg2_q8, eg2_q4, qw3_06b_q8
Search modes: vector, lexical, hybrid (default: hybrid)

Evaluation methodology per ARCHITECTURE_REVIEW.md §'RAG Retrieval Evaluation Methodology':
  - Ground truth uses relevant_chunk_ids[] per query (not single gold_chunk_text)
  - Tests vector, lexical/BM25, and hybrid channels independently
  - Relevance judgment by chunk_id match (exact)
  - Per-channel Recall@K, MRR, NDCG@K metrics
  - Score calibration recorded per model (scores are NOT cross-model comparable)

Prerequisites:
  - UCRA container running with the target model loaded
  - memory-engine container running
  - Ground truth queries in docs/planning/embedding-model-benchmark/ground_truth/draft_queries.json
  - Test PDFs accessible at /home/gotcha/repos/Arish-v5/docs/books/
"""

import argparse
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
GROUND_TRUTH_PATH = REPO_ROOT / "docs/planning/embedding-model-benchmark/ground_truth/draft_queries.json"
RESULTS_DIR = REPO_ROOT / "docs/planning/embedding-model-benchmark/results"
MEMORY_ENGINE_URL = "http://localhost:8005"
INTERNAL_API_KEY = os.environ.get("INTERNAL_API_KEY", "")

# Hebrew normalization: try importing from memory-engine, fall back to inline.
_memory_engine_path = str(REPO_ROOT / "memory-engine")
if _memory_engine_path not in sys.path:
    sys.path.insert(0, _memory_engine_path)

_BIDI_CONTROLS_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_WHITESPACE_RE = re.compile(r" +")
_NEWLINE_RE = re.compile(r"\n\s*\n")

_canonical_normalize_hebrew = None
try:
    import importlib as _importlib

    _hebrew_mod = _importlib.import_module("app.utils.hebrew_normalize")
    _canonical_normalize_hebrew = _hebrew_mod.normalize_hebrew  # type: ignore[attr-defined]
except (ImportError, ModuleNotFoundError):
    pass


def normalize_hebrew(text: str) -> str:
    """Hebrew text normalization: delegates to memory-engine canonical impl if available,
    otherwise strips BiDi controls and collapses whitespace inline."""
    if _canonical_normalize_hebrew is not None:
        return _canonical_normalize_hebrew(text)  # type: ignore[no-any-return]
    text = _BIDI_CONTROLS_RE.sub("", text)
    text = _WHITESPACE_RE.sub(" ", text)
    text = _NEWLINE_RE.sub("\n\n", text)
    lines = text.split("\n")
    lines = [line.strip() for line in lines]
    return "\n".join(lines)


MODEL_CONFIGS = {
    "e5_base_q8": {
        "collection_id": "bench_e5_base_q8",
        "embed_dim": 768,
        "model_type": "default",
        "description": "Baseline: multilingual-e5-base Q8_0",
    },
    "eg2_q8": {
        "collection_id": "bench_eg2_q8",
        "embed_dim": 768,
        "model_type": "default",
        "description": "EmbeddingGemma-2 Q8_0 (multimodal-capable)",
    },
    "eg2_q4": {
        "collection_id": "bench_eg2_q4",
        "embed_dim": 768,
        "model_type": "default",
        "description": "EmbeddingGemma-2 Q4_K_XL (smaller footprint)",
    },
    "qw3_06b_q8": {
        "collection_id": "bench_qw3_06b_q8",
        "embed_dim": 1024,
        "model_type": "qwen3",
        "description": "Qwen3-Embedding-0.6B Q8_0 (SOTA multilingual)",
    },
}

SEARCH_MODES = ("vector", "lexical", "hybrid")


def http_request(
    method: str, path: str, body: dict | None = None, timeout: int = 120
) -> tuple:
    """Make HTTP request to memory-engine."""
    url = f"{MEMORY_ENGINE_URL}{path}"
    data = json.dumps(body).encode() if body else None
    headers = {
        "Content-Type": "application/json",
        "X-Internal-Key": INTERNAL_API_KEY,
    }
    req = urllib.request.Request(url, data=data, headers=headers, method=method)  # noqa: S310
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            elapsed = time.time() - start
            return resp.status, json.loads(resp.read().decode()), elapsed
    except urllib.error.HTTPError as e:
        elapsed = time.time() - start
        body_text = e.read().decode() if e.fp else ""
        return e.code, {"error": body_text}, elapsed
    except Exception as e:
        elapsed = time.time() - start
        return 0, {"error": str(e)}, elapsed


def ingest_pdf(collection_id: str, file_path: str, document_id: str) -> dict[str, Any]:
    """Ingest a single PDF via memory-engine /ingest/upload (multipart)."""
    import mimetypes

    filename = os.path.basename(file_path)
    content_type = mimetypes.guess_type(file_path)[0] or "application/pdf"

    boundary = "----BenchEmbedBoundary" + str(int(time.time() * 1000))
    parts = []

    for field_name, field_value in [
        ("tenant_id", collection_id),
        ("doc_id", document_id),
        ("title", filename),
        ("version", "1"),
    ]:
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{field_name}"\r\n\r\n'
            f"{field_value}\r\n"
        )

    with open(file_path, "rb") as f:
        file_data = f.read()
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    )
    header_bytes = "".join(parts).encode()
    footer_bytes = f"\r\n--{boundary}--\r\n".encode()
    body_bytes = header_bytes + file_data + footer_bytes

    url = f"{MEMORY_ENGINE_URL}/ingest/upload"
    headers = {
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "X-Internal-Key": INTERNAL_API_KEY,
        "Content-Length": str(len(body_bytes)),
    }
    req = urllib.request.Request(url, data=body_bytes, headers=headers, method="POST")  # noqa: S310
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310
            elapsed = time.time() - start
            return {
                "status": resp.status,
                "body": json.loads(resp.read().decode()),
                "elapsed_sec": round(elapsed, 2),
                "file": filename,
                "document_id": document_id,
            }
    except urllib.error.HTTPError as e:
        elapsed = time.time() - start
        err_body = e.read().decode() if e.fp else ""
        return {
            "status": e.code,
            "body": {"error": err_body[:500]},
            "elapsed_sec": round(elapsed, 2),
            "file": filename,
            "document_id": document_id,
        }
    except Exception as e:
        elapsed = time.time() - start
        return {
            "status": 0,
            "body": {"error": str(e)},
            "elapsed_sec": round(elapsed, 2),
            "file": filename,
            "document_id": document_id,
        }


def verify_falkordb_chunks(collection_id: str) -> dict:
    """Check FalkorDB graph for actual chunk count after ingest."""
    import subprocess

    graph_name = f"memory_{collection_id}"
    try:
        result = subprocess.run(
            [
                "docker",
                "exec",
                "arish-falkordb",
                "redis-cli",
                "GRAPH.QUERY",
                graph_name,
                "MATCH (n:DocChunk) RETURN count(n) AS chunks",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        lines = result.stdout.strip().split("\n")
        if len(lines) >= 2:
            return {"graph": graph_name, "chunks": int(lines[1]), "raw": result.stdout[:200]}
        return {"graph": graph_name, "chunks": 0, "raw": result.stdout[:200]}
    except Exception as e:
        return {"graph": graph_name, "chunks": -1, "error": str(e)}


def poll_ingest_status(collection_id: str, job_id: str, max_wait: int = 600) -> dict:
    """Poll until ingest job completes or times out."""
    start = time.time()
    while time.time() - start < max_wait:
        status, body, _ = http_request(
            "GET",
            f"/v1/collections/{collection_id}/jobs/{job_id}",
            timeout=30,
        )
        if status == 200:
            state = body.get("state", body.get("status", ""))
            if state in ("completed", "done", "ready"):
                return {
                    "state": state,
                    "body": body,
                    "waited_sec": round(time.time() - start, 2),
                }
            if state in ("failed", "error"):
                return {
                    "state": state,
                    "body": body,
                    "waited_sec": round(time.time() - start, 2),
                }
        time.sleep(3)
    return {"state": "timeout", "waited_sec": max_wait}


def query_collection(
    collection_id: str,
    query: str,
    top_k: int = 10,
    search_mode: str = "hybrid",
) -> dict:
    """Run a retrieval query against a collection with specified search mode.

    Search modes map to canonical_query.py RetrievalOptions:
      - vector:   retrieval.vector=true,  retrieval.lexical=false
      - lexical:  retrieval.vector=false, retrieval.lexical=true  (BM25 only)
      - hybrid:   retrieval.vector=true,  retrieval.lexical=true  (vector + BM25 + RRF)

    CRITICAL: tenant_id MUST match collection_id for FalkorDB graph resolution.
    """
    if search_mode == "vector":
        retrieval_opts = {"vector": True, "lexical": False}
    elif search_mode == "lexical":
        retrieval_opts = {"vector": False, "lexical": True}
    elif search_mode == "hybrid":
        retrieval_opts = {"vector": True, "lexical": True}
    else:
        raise ValueError(f"Unknown search_mode: {search_mode}")

    payload = {
        "tenant_id": collection_id,
        "collection_ids": [collection_id],
        "query": query,
        "top_k": top_k,
        "prompt_bound": False,
        "retrieval": retrieval_opts,
    }
    status, body, elapsed = http_request("POST", "/v1/query", payload, timeout=60)
    return {"status": status, "body": body, "elapsed_ms": round(elapsed * 1000, 1)}


def compute_retrieval_metrics(
    results: list,
    relevant_chunk_ids: list[str],
    k_values: tuple[int, ...] = (5, 10),
) -> dict:
    """Compute Recall@K, MRR, NDCG@K using chunk_id-based relevance judgment.

    Per ARCHITECTURE_REVIEW.md §'RAG Retrieval Evaluation Methodology':
      - Relevance is determined by exact chunk_id match against relevant_chunk_ids
      - Metrics computed per search channel independently
      - Scores are model-specific and NOT cross-model comparable

    Args:
        results: List of retrieved chunks from /v1/query response
        relevant_chunk_ids: Ground-truth relevant chunk IDs for this query
        k_values: Tuple of K values for Recall@K computation

    Returns:
        Dict with recall_at_5, recall_at_10, mrr, ndcg_at_5, ndcg_at_10,
        num_results, score_distribution stats
    """
    hits = results if isinstance(results, list) else []
    relevant_set = set(relevant_chunk_ids)

    if not relevant_set:
        return {
            "recall_at_5": 0,
            "recall_at_10": 0,
            "mrr": 0.0,
            "ndcg_at_5": 0.0,
            "ndcg_at_10": 0.0,
            "num_results": len(hits),
            "_warning": "no relevant_chunk_ids provided for this query",
        }

    # Extract chunk_ids and scores from results
    result_chunk_ids = []
    result_scores = []
    for hit in hits:
        cid = hit.get("chunk_id", hit.get("id", ""))
        score = float(hit.get("score", 0.0))
        result_chunk_ids.append(cid)
        result_scores.append(score)

    # Recall@K
    recalls = {}
    for k in k_values:
        top_k_ids = set(result_chunk_ids[:k])
        relevant_found = len(top_k_ids & relevant_set)
        recalls[f"recall_at_{k}"] = round(relevant_found / len(relevant_set), 4)

    # MRR (Mean Reciprocal Rank)
    mrr = 0.0
    for i, cid in enumerate(result_chunk_ids):
        if cid in relevant_set:
            mrr = 1.0 / (i + 1)
            break

    # NDCG@K (Normalized Discounted Cumulative Gain)
    # Binary relevance: 1 if chunk_id in relevant_set, 0 otherwise
    def _dcg_at_k(k: int) -> float:
        dcg = 0.0
        for i in range(min(k, len(result_chunk_ids))):
            rel = 1.0 if result_chunk_ids[i] in relevant_set else 0.0
            dcg += rel / math.log2(i + 2)  # i+2 because log2(1)=0
        return dcg

    def _ideal_dcg_at_k(k: int) -> float:
        # Ideal: all relevant docs ranked first
        n_relevant = min(len(relevant_set), k)
        idcg = 0.0
        for i in range(n_relevant):
            idcg += 1.0 / math.log2(i + 2)
        return idcg

    ndcgs = {}
    for k in k_values:
        dcg = _dcg_at_k(k)
        idcg = _ideal_dcg_at_k(k)
        ndcgs[f"ndcg_at_{k}"] = round(dcg / idcg, 4) if idcg > 0 else 0.0

    # Score distribution stats (for calibration across models)
    score_stats = {}
    if result_scores:
        score_stats["score_min"] = round(min(result_scores), 4)
        score_stats["score_max"] = round(max(result_scores), 4)
        score_stats["score_mean"] = round(sum(result_scores) / len(result_scores), 4)

    return {
        **recalls,
        "mrr": round(mrr, 4),
        **ndcgs,
        "num_results": len(hits),
        **score_stats,
    }


def run_benchmark(
    model_id: str,
    skip_ingest: bool = False,
    skip_query: bool = False,
    search_mode: str = "hybrid",
) -> dict:
    """Run full benchmark for one model with specified search mode."""
    config = MODEL_CONFIGS[model_id]
    collection_id = config["collection_id"]
    print(f"\n{'=' * 60}")
    print(f"BENCHMARK: {model_id} — {config['description']}")
    print(f"Collection: {collection_id}, Dim: {config['embed_dim']}")
    print(f"Search mode: {search_mode}")
    print(f"{'=' * 60}\n")

    # Load ground truth
    with open(GROUND_TRUTH_PATH) as f:
        gt = json.load(f)

    results: dict[str, Any] = {
        "model_id": model_id,
        "config": config,
        "search_mode": search_mode,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "ingest": [],
        "queries": [],
        "summary": {},
    }

    # Phase 1: Ingest
    if not skip_ingest:
        print("[INGEST] Starting ingestion of corpus files...")
        ingest_start = time.time()
        for i, file_info in enumerate(gt["corpus_files"]):
            doc_id = f"bench-{model_id}-{file_info['id']}"
            file_path = str(REPO_ROOT / "docs/books" / file_info["path"])

            if not os.path.exists(file_path):
                print(f"  [{i + 1}/{len(gt['corpus_files'])}] SKIP (not found): {file_info['path']}")
                results["ingest"].append({"file": file_info["path"], "status": "missing"})
                continue

            print(
                f"  [{i + 1}/{len(gt['corpus_files'])}] Ingesting: {os.path.basename(file_path)} ({file_info['size_kb']}KB)"
            )
            ingest_result = ingest_pdf(collection_id, file_path, doc_id)
            results["ingest"].append(ingest_result)

            if ingest_result["status"] == 202:
                job_id = ingest_result["body"].get("job_id", "")
                if job_id:
                    poll_result = poll_ingest_status(collection_id, job_id)
                    ingest_result["poll"] = poll_result
                    print(f"    → {poll_result['state']} ({poll_result.get('waited_sec', '?')}s)")
                else:
                    print(
                        f"    → FAILED: {ingest_result['status']} {ingest_result['body'].get('error', '')[:100]}"
                    )

        total_ingest = time.time() - ingest_start
        results["summary"]["ingest_total_sec"] = round(total_ingest, 1)

        # Verify FalkorDB chunk count
        falkor_check = verify_falkordb_chunks(collection_id)
        results["summary"]["falkordb_chunks"] = falkor_check.get("chunks", -1)
        print(f"\n[INGEST] Complete: {total_ingest:.1f}s total, {falkor_check.get('chunks', '?')} chunks in FalkorDB\n")
    else:
        print("[INGEST] Skipped (--skip-ingest)\n")

    # Phase 2: Retrieval evaluation
    if not skip_query:
        print(f"[QUERY] Running retrieval evaluation (mode={search_mode})...")
        query_latencies = []
        all_metrics = []

        for q in gt["queries"]:
            # Use model-specific chunk IDs if available, fall back to generic
            model_key = f"{model_id}_relevant_chunk_ids"
            relevant_ids = q.get(model_key, q.get("relevant_chunk_ids", []))
            gold_text = q.get("gold_chunk_text", "")

            # Support legacy format: if no relevant_chunk_ids but has gold_chunk_text,
            # warn but still run (metrics will be 0 since no chunk_ids to match)
            if not relevant_ids and gold_text:
                print(
                    f"  [{q['id']}] WARNING: no relevant_chunk_ids, using stub metrics. "
                    f"Ground truth needs update."
                )
            elif not relevant_ids and not gold_text:
                print(f"  [{q['id']}] SKIP (no ground truth): {q['query_he'][:50]}")
                continue

            print(f"  [{q['id']}] Query: {q['query_he'][:60]}...")
            qr = query_collection(collection_id, q["query_he"], top_k=10, search_mode=search_mode)
            query_latencies.append(qr["elapsed_ms"])

            hits = []
            if qr["status"] == 200:
                body = qr["body"]
                hits = body.get(
                    "results", body.get("results_by_collection", {}).get(collection_id, [])
                )

            metrics = compute_retrieval_metrics(hits, relevant_ids)
            metrics["query_id"] = q["id"]
            metrics["query_he"] = q["query_he"]
            metrics["latency_ms"] = qr["elapsed_ms"]
            metrics["store_error"] = qr["body"].get("store_error") if qr["status"] == 200 else qr["body"].get("error")
            all_metrics.append(metrics)

            r5 = metrics.get("recall_at_5", 0)
            mrr_val = metrics.get("mrr", 0)
            ndcg5 = metrics.get("ndcg_at_5", 0)
            print(f"    → Recall@5={r5} MRR={mrr_val} NDCG@5={ndcg5} ({qr['elapsed_ms']}ms)")

        results["queries"] = all_metrics
        if query_latencies:
            sorted_latencies = sorted(query_latencies)
            results["summary"]["avg_query_latency_ms"] = round(
                sum(query_latencies) / len(query_latencies), 1
            )
            results["summary"]["p50_query_latency_ms"] = round(
                sorted_latencies[len(sorted_latencies) // 2], 1
            )
            results["summary"]["p95_query_latency_ms"] = round(
                sorted_latencies[int(len(sorted_latencies) * 0.95)], 1
            )
        if all_metrics:
            for metric_name in ("recall_at_5", "recall_at_10", "mrr", "ndcg_at_5", "ndcg_at_10"):
                values = [m.get(metric_name, 0) for m in all_metrics]
                results["summary"][f"mean_{metric_name}"] = round(
                    sum(values) / len(values), 4
                )
            # Score distribution across all queries
            all_scores = []
            for m in all_metrics:
                if "score_min" in m:
                    all_scores.extend([m["score_min"], m["score_max"]])
            if all_scores:
                results["summary"]["score_range_min"] = round(min(all_scores), 4)
                results["summary"]["score_range_max"] = round(max(all_scores), 4)
        print(f"\n[QUERY] Complete: {len(all_metrics)} queries evaluated\n")
    else:
        print("[QUERY] Skipped (--skip-query)\n")

    # Save results
    out_dir = RESULTS_DIR / model_id / search_mode
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "metrics.json"
    with open(out_file, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"[SAVED] Results → {out_file}")

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="UCRA Embedding Model Benchmark (Multi-Channel)")
    parser.add_argument(
        "--model", required=True, choices=list(MODEL_CONFIGS.keys()), help="Model ID to benchmark"
    )
    parser.add_argument("--skip-ingest", action="store_true", help="Skip ingestion phase")
    parser.add_argument("--skip-query", action="store_true", help="Skip query/retrieval phase")
    parser.add_argument(
        "--search-mode",
        default="hybrid",
        choices=list(SEARCH_MODES),
        help="Retrieval channel to test (default: hybrid)",
    )
    args = parser.parse_args()

    if not INTERNAL_API_KEY:
        print("ERROR: INTERNAL_API_KEY environment variable not set.", file=sys.stderr)
        sys.exit(1)

    results = run_benchmark(args.model, args.skip_ingest, args.skip_query, args.search_mode)

    print("\n" + "=" * 60)
    print(f"SUMMARY ({args.search_mode})")
    print("=" * 60)
    for k, v in results["summary"].items():
        print(f"  {k}: {v}")
    print()


if __name__ == "__main__":
    main()
