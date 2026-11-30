"""Retrieval quality evaluator for UCRA RAG pipeline (QRG-270).

Loads QREL judgments, runs retrieval against live /v1/query endpoint,
computes Recall@5/10, MRR, NDCG@5/10, no-answer-rate, and writes report.

Usage:
  python scripts/rag/qrg_evaluator.py --qrels <manifest_path> [--endpoint URL] [--output <path>]
"""

import argparse
import json
import math
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
EVIDENCE_DIR = REPO_ROOT / "evidence" / "core-engine" / "UCRA" / "QRG" / "v2.3" / "QRG-270"
DEFAULT_ENDPOINT = os.environ.get("UCRA_ENDPOINT", "http://localhost:8005")
INTERNAL_API_KEY = os.environ.get("INTERNAL_API_KEY", "")


def load_qrels(qrel_path: str) -> list[dict]:
    """Load QREL judgments from manifest file."""
    path = Path(qrel_path)
    if not path.exists():
        raise FileNotFoundError(f"QREL manifest not found: {qrel_path}")

    with open(path) as f:
        data = json.load(f)

    qrels_raw = data.get("qrels", [])
    if not qrels_raw:
        raise ValueError(f"No qrels key in manifest: {qrel_path}")

    return qrels_raw


def _http_post(url: str, payload: dict, timeout: int = 60) -> tuple[int, dict, float]:
    """POST JSON to endpoint with scheme validation."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Refusing non-HTTP scheme: {parsed.scheme!r}")

    data = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if INTERNAL_API_KEY:
        headers["X-Internal-Key"] = INTERNAL_API_KEY
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")  # noqa: S310
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            elapsed_ms = (time.perf_counter() - start) * 1000
            return resp.status, json.loads(resp.read().decode()), elapsed_ms
    except urllib.error.HTTPError as e:
        elapsed_ms = (time.perf_counter() - start) * 1000
        body = e.read().decode() if e.fp else ""
        return e.code, {"error": body[:500]}, elapsed_ms
    except Exception as e:
        elapsed_ms = (time.perf_counter() - start) * 1000
        return 0, {"error": str(e)}, elapsed_ms


def _compute_metrics(
    retrieved_chunk_ids: list[str],
    relevant_chunk_ids: list[str],
    k_values: tuple[int, ...] = (5, 10),
) -> dict:
    """Compute Recall@K, MRR, NDCG@K from chunk ID lists."""
    relevant_set = set(relevant_chunk_ids)

    if not relevant_set:
        return {
            "recall_at_5": 0.0,
            "recall_at_10": 0.0,
            "mrr": 0.0,
            "ndcg_at_5": 0.0,
            "ndcg_at_10": 0.0,
        }

    recalls = {}
    for k in k_values:
        top_k = set(retrieved_chunk_ids[:k])
        found = len(top_k & relevant_set)
        recalls[f"recall_at_{k}"] = round(found / len(relevant_set), 4)

    mrr = 0.0
    for i, cid in enumerate(retrieved_chunk_ids):
        if cid in relevant_set:
            mrr = 1.0 / (i + 1)
            break

    def _dcg(k: int) -> float:
        dcg = 0.0
        for i in range(min(k, len(retrieved_chunk_ids))):
            rel = 1.0 if retrieved_chunk_ids[i] in relevant_set else 0.0
            dcg += rel / math.log2(i + 2)
        return dcg

    def _idcg(k: int) -> float:
        n = min(len(relevant_set), k)
        return sum(1.0 / math.log2(i + 2) for i in range(n))

    ndcgs = {}
    for k in k_values:
        idcg = _idcg(k)
        ndcgs[f"ndcg_at_{k}"] = round(_dcg(k) / idcg, 4) if idcg > 0 else 0.0

    return {**recalls, "mrr": round(mrr, 4), **ndcgs}


def _compute_metrics_raw(
    retrieved_chunk_ids: list[str],
    relevant_chunk_ids: list[str],
    k_values: tuple[int, ...] = (5, 10),
) -> dict:
    """Like `_compute_metrics` but unrounded, for aggregation.

    Rounding per query and then averaging loses precision (a true MRR of 1/3
    becomes 0.3333, an error of 3.3e-5). Aggregates must sum exact values and
    round once at the end.
    """
    relevant_set = set(relevant_chunk_ids)
    if not relevant_set:
        return dict.fromkeys((f"recall_at_{k}" for k in k_values), 0.0) | {
            "mrr": 0.0
        } | dict.fromkeys((f"ndcg_at_{k}" for k in k_values), 0.0)

    recalls = {}
    for k in k_values:
        found = len(set(retrieved_chunk_ids[:k]) & relevant_set)
        recalls[f"recall_at_{k}"] = found / len(relevant_set)

    mrr = 0.0
    for i, cid in enumerate(retrieved_chunk_ids):
        if cid in relevant_set:
            mrr = 1.0 / (i + 1)
            break

    def _dcg(k: int) -> float:
        return sum(
            1.0 / math.log2(i + 2)
            for i in range(min(k, len(retrieved_chunk_ids)))
            if retrieved_chunk_ids[i] in relevant_set
        )

    def _idcg(k: int) -> float:
        n = min(len(relevant_set), k)
        return sum(1.0 / math.log2(i + 2) for i in range(n))

    ndcgs = {}
    for k in k_values:
        idcg = _idcg(k)
        ndcgs[f"ndcg_at_{k}"] = _dcg(k) / idcg if idcg > 0 else 0.0

    return {**recalls, "mrr": mrr, **ndcgs}


def evaluate(corpus: list[dict], results: dict[str, list[str]]) -> dict:
    """Average Recall@K / MRR / NDCG@K over a QREL corpus.

    Args:
        corpus: QREL entries, each with `query_id` and `relevant_chunk_ids`.
        results: `{query_id: [retrieved_chunk_id, ...]}` ranked per query.

    Queries absent from `results` contribute zero, so an unanswered query is
    counted against the score rather than silently dropped from the average
    (an omitted result must not inflate the metric).

    Returns:
        Averaged metric dict with the same keys as `_compute_metrics`.
        An empty corpus returns all-zero metrics.
    """
    metric_keys = ("recall_at_5", "recall_at_10", "mrr", "ndcg_at_5", "ndcg_at_10")
    if not corpus:
        return dict.fromkeys(metric_keys, 0.0)

    totals = dict.fromkeys(metric_keys, 0.0)
    for entry in corpus:
        qid = str(entry.get("query_id") or "")
        per_query = _compute_metrics_raw(
            results.get(qid, []), entry.get("relevant_chunk_ids", [])
        )
        for key in metric_keys:
            totals[key] += per_query.get(key, 0.0)

    n = len(corpus)
    return {key: totals[key] / n for key in metric_keys}


def _discover_benchmark_collection() -> str:
    """Pick the benchmark collection that actually holds chunks (see QREL_GRAPH note)."""
    try:
        listed = subprocess.run(
            ["docker", "exec", "arish-falkordb", "redis-cli", "GRAPH.LIST"],
            capture_output=True, text=True, timeout=10,
        )
        if listed.returncode == 0:
            for name in sorted(
                [n.strip() for n in listed.stdout.split() if "bench" in n.lower()],
                key=len, reverse=True,
            ):
                probe = subprocess.run(
                    ["docker", "exec", "arish-falkordb", "redis-cli",
                     "GRAPH.QUERY", name, "MATCH (c:DocChunk) RETURN count(c) LIMIT 1"],
                    capture_output=True, text=True, timeout=10,
                )
                if probe.returncode == 0:
                    lines = [ln.strip() for ln in probe.stdout.split("\n") if ln.strip()]
                    if lines and lines[1:2] and lines[1].isdigit() and int(lines[1]) > 0:
                        # strip the doubled store prefix to recover the collection id
                        return name[len("memory_"):] if name.startswith("memory_") else name
    except Exception as e:
        print(f"[WARN] collection discovery failed: {e}", file=sys.stderr)
    return "bench_baseline"


def run_evaluation(
    qrels: list[dict],
    retrieval_backend: str = "hybrid",
    model_fingerprint: str = "",
    generation_id: str = "",
    endpoint: str = DEFAULT_ENDPOINT,
    collection_id: str = "",
) -> dict:
    """Run retrieval quality evaluation against QREL corpus."""
    if not collection_id:
        collection_id = os.environ.get("QREL_COLLECTION") or _discover_benchmark_collection()

    if retrieval_backend == "vector":
        retrieval_opts = {"vector": True, "lexical": False}
    elif retrieval_backend == "lexical":
        retrieval_opts = {"vector": False, "lexical": True}
    else:
        retrieval_opts = {"vector": True, "lexical": True}

    per_query_results = []
    errors = 0
    no_answer_count = 0
    all_metrics = []

    print(f"[EVAL] Running {len(qrels)} queries against {endpoint} (mode={retrieval_backend})")

    for i, qrel in enumerate(qrels):
        query_id = qrel.get("query_id", f"q-{i}")
        query_text = qrel.get("query_text", "")
        relevance_label = qrel.get("relevance_label", "relevant")
        source_spans = qrel.get("source_spans", [])

        if not query_text:
            errors += 1
            continue

        relevant_chunk_ids = []
        for span in source_spans:
            # Prefer the canonical store chunk id when present; the
            # doc_id:ordinal form is only a fallback for legacy judgments.
            chunk_id = span.get("chunk_id")
            if not chunk_id:
                doc_id = span.get("document_id", "")
                ordinal = span.get("chunk_ordinal", 0)
                chunk_id = f"{doc_id}:{ordinal}"
            relevant_chunk_ids.append(chunk_id)

        payload = {
            "tenant_id": collection_id,
            "collection_ids": [collection_id],
            "query": query_text,
            "top_k": 10,
            "prompt_bound": False,
            "retrieval": retrieval_opts,
        }

        status, body, elapsed_ms = _http_post(f"{endpoint}/v1/query", payload)

        retrieved_chunk_ids = []
        num_results = 0
        store_error = None

        if status == 200:
            results = body.get("results", [])
            if isinstance(results, list):
                for hit in results:
                    cid = hit.get("chunk_id", hit.get("id", ""))
                    retrieved_chunk_ids.append(cid)
                num_results = len(results)
            elif isinstance(results, dict):
                for hits in results.values():
                    if isinstance(hits, list):
                        for hit in hits:
                            cid = hit.get("chunk_id", hit.get("id", ""))
                            retrieved_chunk_ids.append(cid)
                        num_results += len(hits)
            store_error = body.get("store_error")
        else:
            store_error = body.get("error", f"HTTP {status}")
            errors += 1

        if relevance_label == "no_answer":
            no_answer_count += 1

        metrics = _compute_metrics(retrieved_chunk_ids, relevant_chunk_ids)
        metrics["query_id"] = query_id
        metrics["latency_ms"] = round(elapsed_ms, 2)
        metrics["num_results"] = num_results
        metrics["relevance_label"] = relevance_label
        metrics["store_error"] = store_error

        per_query_results.append(metrics)

        if relevance_label == "relevant":
            all_metrics.append(metrics)

        if (i + 1) % 10 == 0 or (i + 1) == len(qrels):
            avg_r5 = sum(m.get("recall_at_5", 0) for m in all_metrics) / max(len(all_metrics), 1)
            print(f"  [{i + 1}/{len(qrels)}] mean Recall@5={avg_r5:.4f}")

    aggregate = {}
    if all_metrics:
        for metric_name in ("recall_at_5", "recall_at_10", "mrr", "ndcg_at_5", "ndcg_at_10"):
            values = [m.get(metric_name, 0) for m in all_metrics]
            aggregate[f"mean_{metric_name}"] = round(sum(values) / len(values), 4)
        latencies = [m.get("latency_ms", 0) for m in all_metrics]
        aggregate["mean_latency_ms"] = round(sum(latencies) / len(latencies), 2)

    tested_commit = "UNKNOWN"
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5, cwd=str(REPO_ROOT),
        )
        if result.returncode == 0:
            tested_commit = result.stdout.strip()
    except Exception as e:
        print(f"[WARN] Could not determine git HEAD: {e}", file=sys.stderr)

    return {
        "spec_id": "REM-UCRA-v3.0",
        "task_id": "QRG-270",
        "tested_commit": tested_commit,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "endpoint": endpoint,
        "retrieval_backend": retrieval_backend,
        "model_fingerprint": model_fingerprint,
        "generation_id": generation_id,
        "collection_id": collection_id,
        "total_queries": len(qrels),
        "relevant_queries": len(all_metrics),
        "no_answer_queries": no_answer_count,
        "errors": errors,
        "aggregate_metrics": aggregate,
        "per_query_results": per_query_results,
    }


def generate_report(results: dict, output_path: str | None = None) -> str:
    """Generate human-readable evaluation report."""
    sep = "=" * 60
    dash = "-" * 40
    lines = [
        sep,
        "UCRA RETRIEVAL QUALITY EVALUATION REPORT",
        sep,
        f"Timestamp: {results.get('timestamp', 'N/A')}",
        f"Endpoint: {results.get('endpoint', 'N/A')}",
        f"Backend: {results.get('retrieval_backend', 'N/A')}",
        f"Total queries: {results.get('total_queries', 0)}",
        f"Relevant queries: {results.get('relevant_queries', 0)}",
        f"No-answer queries: {results.get('no_answer_queries', 0)}",
        f"Errors: {results.get('errors', 0)}",
        "",
        "AGGREGATE METRICS:",
        dash,
    ]

    agg = results.get("aggregate_metrics", {})
    for key, value in sorted(agg.items()):
        lines.append(f"  {key}: {value}")

    na_q = results.get("no_answer_queries", 0)
    tot_q = results.get("total_queries", 0)
    lines.extend([
        "",
        f"No-answer rate: {na_q}/{tot_q}",
        "",
        sep,
    ])

    report_text = "\n".join(lines)

    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w") as f:
            f.write(report_text)
        print(f"[REPORT] Saved to {out}")

    return report_text


def main() -> None:
    parser = argparse.ArgumentParser(description="UCRA Retrieval Quality Evaluator (QRG-270)")
    parser.add_argument("--qrels", type=str, required=True, help="Path to QREL manifest JSON")
    parser.add_argument("--endpoint", type=str, default=DEFAULT_ENDPOINT, help="UCRA endpoint URL")
    parser.add_argument("--backend", type=str, default="hybrid", choices=["vector", "lexical", "hybrid"])
    parser.add_argument("--output", type=str, default=None, help="Output path for evaluation report")
    parser.add_argument("--json-output", type=str, default=None, help="Output path for JSON results")
    args = parser.parse_args()

    if not INTERNAL_API_KEY:
        print("WARNING: INTERNAL_API_KEY not set; queries may fail with 401", file=sys.stderr)

    qrels = load_qrels(args.qrels)
    print(f"[LOAD] Loaded {len(qrels)} QREL judgments from {args.qrels}")

    results = run_evaluation(
        qrels=qrels,
        retrieval_backend=args.backend,
        endpoint=args.endpoint,
    )

    report = generate_report(results, args.output)
    print(report)

    if args.json_output:
        out = Path(args.json_output)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        print(f"[JSON] Results saved to {out}")


if __name__ == "__main__":
    main()
