#!/usr/bin/env python3
"""UPF-120 Step A: Benchmark script for embed batch size sweep.

Measures ingestion throughput (chunks/s), p50/p95 embed latency, and total
ingest time at configurable batch sizes (32/64/128). Requires live Docker
services (UCRA, memory-engine, FalkorDB) with loaded models.

Usage:
    python scripts/bench_ingest_throughput.py --batch-size 32 --runs 3
    python scripts/bench_ingest_throughput.py --batch-size 64 --document fixtures/sample_legal.txt
    python scripts/bench_ingest_throughput.py --sweep  # runs 32, 64, 128 sequentially

This script is a STATIC ARTIFACT created under UPF-120 Step A authorization.
It cannot be executed without live infrastructure (B3 runtime environment).
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

try:
    import httpx
except ImportError:
    print("ERROR: httpx required. Install with: pip install httpx", file=sys.stderr)
    sys.exit(1)


MEMORY_ENGINE_URL = "http://localhost:8005"
DEFAULT_DOCUMENT = Path(__file__).parent.parent / "docs" / "planning" / "embedding-model-benchmark" / "ground_truth" / "gold_chunks.json"
DEFAULT_BATCH_SIZES = [32, 64, 128]
DEFAULT_RUNS = 3


def load_document(path: Path) -> str:
    """Load test document from file."""
    if not path.exists():
        print(f"ERROR: Document not found: {path}", file=sys.stderr)
        sys.exit(1)
    return path.read_text(encoding="utf-8")


def ingest_document(
    client: httpx.Client,
    text: str,
    tenant_id: str,
    doc_id: str,
    batch_size: int,
) -> dict[str, Any]:
    """Ingest a single document and return timing/metrics."""
    start = time.perf_counter()
    resp = client.post(
        f"{MEMORY_ENGINE_URL}/api/v1/ingest",
        json={
            "tenant_id": tenant_id,
            "doc_id": doc_id,
            "title": f"bench-batch{batch_size}",
            "raw_text": text,
            "version": 1,
            "embed_batch_size": batch_size,
        },
        timeout=300.0,
    )
    elapsed = time.perf_counter() - start
    resp.raise_for_status()
    body = resp.json()
    return {
        "elapsed_sec": elapsed,
        "chunks": body.get("chunks", 0),
        "status": resp.status_code,
        "body": body,
    }


def run_benchmark(
    text: str,
    batch_size: int,
    runs: int,
    tenant_id: str = "bench_sweep",
) -> dict[str, Any]:
    """Run N ingest iterations at a given batch size and collect metrics."""
    latencies: list[float] = []
    chunk_counts: list[int] = []

    with httpx.Client() as client:
        for i in range(runs):
            doc_id = f"bench-bs{batch_size}-run{i}"
            result = ingest_document(client, text, tenant_id, doc_id, batch_size)
            latencies.append(result["elapsed_sec"])
            chunk_counts.append(result["chunks"])
            print(
                f"  Run {i+1}/{runs}: {result['chunks']} chunks in "
                f"{result['elapsed_sec']:.2f}s "
                f"({result['chunks']/max(result['elapsed_sec'],0.001):.1f} chunks/s)"
            )

    total_chunks = sum(chunk_counts)
    avg_latency = statistics.mean(latencies)
    p50 = statistics.median(latencies)
    p95 = sorted(latencies)[int(len(latencies) * 0.95)] if len(latencies) >= 2 else latencies[0]
    chunks_per_sec = total_chunks / sum(latencies) if sum(latencies) > 0 else 0

    return {
        "batch_size": batch_size,
        "runs": runs,
        "total_chunks": total_chunks,
        "avg_latency_sec": round(avg_latency, 3),
        "p50_latency_sec": round(p50, 3),
        "p95_latency_sec": round(p95, 3),
        "chunks_per_sec": round(chunks_per_sec, 2),
        "individual_runs": [
            {"latency_sec": round(lat, 3), "chunks": cnt}
            for lat, cnt in zip(latencies, chunk_counts, strict=True)
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="UPF-120 Step A: Ingest throughput benchmark")
    parser.add_argument("--batch-size", type=int, help="Single batch size to test")
    parser.add_argument("--sweep", action="store_true", help="Run all batch sizes (32, 64, 128)")
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help="Number of runs per batch size")
    parser.add_argument("--document", type=str, default=str(DEFAULT_DOCUMENT), help="Path to test document")
    parser.add_argument("--output", type=str, help="Output JSON file for results")
    args = parser.parse_args()

    if not args.batch_size and not args.sweep:
        parser.error("Specify --batch-size N or --sweep")

    text = load_document(Path(args.document))
    batch_sizes = [args.batch_size] if args.batch_size else DEFAULT_BATCH_SIZES

    print(f"Document: {args.document} ({len(text)} chars)")
    print(f"Batch sizes: {batch_sizes}")
    print(f"Runs per size: {args.runs}")
    print()

    all_results: list[dict[str, Any]] = []
    for bs in batch_sizes:
        print(f"=== Batch size {bs} ===")
        result = run_benchmark(text, bs, args.runs)
        all_results.append(result)
        print(
            f"  Summary: {result['chunks_per_sec']} chunks/s, "
            f"p50={result['p50_latency_sec']}s, p95={result['p95_latency_sec']}s"
        )
        print()

    summary = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "document_chars": len(text),
        "runs_per_size": args.runs,
        "results": all_results,
    }

    if args.output:
        Path(args.output).write_text(json.dumps(summary, indent=2))
        print(f"Results written to {args.output}")
    else:
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
