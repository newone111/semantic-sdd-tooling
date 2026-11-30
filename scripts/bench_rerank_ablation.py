#!/usr/bin/env python3
"""QRG-190: Rerank ablation experiment setup.

Runs paired retrieval queries with reranking enabled or disabled and
reports Recall/MRR/NDCG deltas. Uses the canonical QREL evaluator from
memory-engine/app/evaluation/qrel_evaluator.py.

Usage:
    python scripts/bench_rerank_ablation.py --qrels <path> \
        [--rerank true|false] [--candidate-factor N] [--top-k K]

Flags:
    --qrels            Path to QREL JSONL/JSON-array ground truth file (required).
    --rerank           Enable reranking stage (true/false, default: true).
    --candidate-factor Multiply base retrieval limit by this factor when reranking
                       is enabled (default: 3). Ignored when --rerank=false.
    --top-k            Evaluation cutoff for Recall@K / NDCG@K (default: 10).
    --retrieval-url    Base URL for the retrieval API (default: http://localhost:8005).
    --dry-run          Parse args and load QRELs without issuing HTTP requests.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
_MEMORY_ENGINE_PATH = str(REPO_ROOT / "memory-engine")
if _MEMORY_ENGINE_PATH not in sys.path:
    sys.path.insert(0, _MEMORY_ENGINE_PATH)

from app.evaluation.qrel_evaluator import (  # noqa: E402
    EvaluationMetrics,
    QrelEntry,
    evaluate_qrels,
    load_qrels,
)


def _parse_bool(value: str) -> bool:
    lowered = value.strip().lower()
    if lowered in {"true", "1", "yes", "on"}:
        return True
    if lowered in {"false", "0", "no", "off"}:
        return False
    raise argparse.ArgumentTypeError(f"--rerank must be true/false, got {value!r}")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the rerank ablation benchmark."""
    parser = argparse.ArgumentParser(
        description="Rerank ablation experiment (QRG-190)",
    )
    parser.add_argument(
        "--qrels",
        required=True,
        help="Path to QREL ground truth file (JSONL or JSON array)",
    )
    parser.add_argument(
        "--rerank",
        type=_parse_bool,
        default=True,
        help="Enable reranking stage (true/false, default: true)",
    )
    parser.add_argument(
        "--candidate-factor",
        type=int,
        default=3,
        help="Multiply base retrieval limit when reranking is enabled (default: 3)",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=10,
        help="Evaluation cutoff for Recall@K / NDCG@K (default: 10)",
    )
    parser.add_argument(
        "--retrieval-url",
        default="http://localhost:8005",
        help="Base URL for the retrieval API (default: http://localhost:8005)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse args and load QRELs without issuing HTTP requests",
    )
    return parser.parse_args(argv)


def fetch_retrieval_results(
    qrels: Sequence[QrelEntry],
    retrieval_url: str,
    rerank: bool,
    candidate_factor: int,
    top_k: int,
) -> dict[str, list[str]]:
    """Issue paired retrieval requests and return query_id -> ranked chunk IDs."""
    results: dict[str, list[str]] = {}
    limit = top_k * candidate_factor if rerank else top_k
    for entry in qrels:
        payload = {
            "query": entry.query_text,
            "limit": limit,
            "rerank": rerank,
        }
        url = f"{retrieval_url.rstrip('/')}/retrieve"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Retrieval request failed for {entry.query_id}: {exc}"
            ) from exc

        chunk_ids = body.get("chunk_ids", [])
        if not isinstance(chunk_ids, list):
            raise TypeError(
                f"Retrieval response chunk_ids must be a list for {entry.query_id}"
            )
        results[entry.query_id] = [str(cid) for cid in chunk_ids[:top_k]]
    return results


def compute_deltas(
    baseline: EvaluationMetrics,
    treatment: EvaluationMetrics,
) -> dict[str, float]:
    """Compute treatment - baseline deltas for each metric."""
    return {
        "recall_at_5_delta": round(treatment.recall_at_5 - baseline.recall_at_5, 4),
        "recall_at_10_delta": round(treatment.recall_at_10 - baseline.recall_at_10, 4),
        "mrr_delta": round(treatment.mrr - baseline.mrr, 4),
        "ndcg_at_5_delta": round(treatment.ndcg_at_5 - baseline.ndcg_at_5, 4),
        "ndcg_at_10_delta": round(treatment.ndcg_at_10 - baseline.ndcg_at_10, 4),
    }


def run_ablation(args: argparse.Namespace) -> dict[str, Any]:
    """Execute the ablation: load QRELs, optionally fetch, evaluate, and report."""
    qrels = load_qrels(args.qrels)
    summary: dict[str, Any] = {
        "qrel_path": str(args.qrels),
        "query_count": len(qrels),
        "rerank": args.rerank,
        "candidate_factor": args.candidate_factor,
        "top_k": args.top_k,
    }

    if args.dry_run:
        summary["mode"] = "dry-run"
        summary["metrics"] = None
        summary["deltas"] = None
        return summary

    results = fetch_retrieval_results(
        qrels=qrels,
        retrieval_url=args.retrieval_url,
        rerank=args.rerank,
        candidate_factor=args.candidate_factor,
        top_k=args.top_k,
    )
    metrics = evaluate_qrels(qrels, results)
    summary["mode"] = "live"
    summary["metrics"] = metrics.to_dict()
    summary["deltas"] = None  # Single-arm run; deltas require paired invocation.
    return summary


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    summary = run_ablation(args)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
