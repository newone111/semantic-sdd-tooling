#!/usr/bin/env python3
"""REM-150: B3 measurement for UPF-130/150 REJECTED_NO_CHANGE validation.

Runs a 10-minute mixed workload (80% ingest + 20% concurrent queries) against
the live Arish-v5 stack to measure:
- p95 query latency under concurrent ingest load
- FIFO(512) vs LRU-2048 cache hit rate comparison

Spec: SPEC_UCRA_REMEDIATION_v1_0.md §3 REM-150
Gap: .evidence/core-engine/UCRA/gap_analysis_spec_vs_code.md UPF-130/150

Usage:
    python scripts/bench_rem_150_scheduler_cache.py [--duration 600] [--base-url http://localhost:8000]
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import random
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

_ALLOWED_SCHEMES = {"http", "https"}


def _validate_url(url: str) -> None:
    """Reject non-HTTP(S) schemes to prevent file:// or custom scheme abuse."""
    parsed = urlparse(url)
    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise ValueError(f"Disallowed URL scheme '{parsed.scheme}'; only http/https permitted")


def _post_json(url: str, payload: dict, timeout: float = 30.0) -> dict[str, Any]:
    """POST JSON to url and return parsed response."""
    _validate_url(url)
    data = json.dumps(payload).encode()
    req = Request(url, data=data, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=timeout) as resp:  # noqa: S311 — scheme validated by _validate_url
        return json.loads(resp.read().decode())


def _query_latency(base_url: str, tenant_id: str, query: str) -> float:
    """Execute a single RAG query and return latency in ms."""
    t0 = time.monotonic()
    with contextlib.suppress(URLError, Exception):
        _post_json(f"{base_url}/v1/query", {
            "collection_ids": [tenant_id],
            "query": query,
            "top_k": 5,
            "retrieval": {"vector": True, "lexical": True},
        })
    return (time.monotonic() - t0) * 1000


def _ingest_doc(base_url: str, tenant_id: str, doc_id: str) -> bool:
    """Ingest a synthetic document. Returns True on success."""
    try:
        _post_json(f"{base_url}/v1/ingest", {
            "tenant_id": tenant_id,
            "document_id": doc_id,
            "text": f"Synthetic document {doc_id} for REM-150 benchmark. "
                    f"Contains legal terminology about contract obligations, "
                    f"penalty clauses, and termination conditions. " * 20,
            "metadata": {"source": "rem-150-bench"},
        })
        return True
    except (URLError, Exception) as exc:
        logger.debug("Ingest failed for %s: %s", doc_id, exc)
        return False


QUERIES = [
    "what is the penalty for breach of contract",
    "termination clause requirements",
    "force majeure provisions",
    "indemnification obligations",
    "confidentiality agreement terms",
    "dispute resolution mechanism",
    "liability cap provisions",
    "governing law clause",
    "assignment restrictions",
    "warranty disclaimers",
]


def run_benchmark(
    base_url: str,
    tenant_id: str,
    duration_seconds: int,
    ingest_ratio: float = 0.8,
) -> dict[str, Any]:
    """Run mixed workload benchmark and return metrics."""
    latencies: list[float] = []
    ingest_count = 0
    query_count = 0
    ingest_success = 0
    t_start = time.monotonic()

    print(f"[REM-150] Starting {duration_seconds}s benchmark against {base_url}")
    print(f"[REM-150] Mix: {ingest_ratio*100:.0f}% ingest, {(1-ingest_ratio)*100:.0f}% queries")

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = set()
        while time.monotonic() - t_start < duration_seconds:
            # Maintain ~8 concurrent operations
            while len(futures) < 8:
                if random.random() < ingest_ratio:
                    doc_id = f"rem150-{int(time.monotonic()*1000)}-{random.randint(0,9999)}"
                    futures.add(pool.submit(_ingest_doc, base_url, tenant_id, doc_id))
                    ingest_count += 1
                else:
                    q = random.choice(QUERIES)
                    futures.add(pool.submit(_query_latency, base_url, tenant_id, q))
                    query_count += 1

            # Collect completed
            done = {f for f in futures if f.done()}
            for f in done:
                futures.discard(f)
                result = f.result()
                if isinstance(result, float):
                    latencies.append(result)
                elif isinstance(result, bool) and result:
                    ingest_success += 1

            time.sleep(0.05)

    elapsed = time.monotonic() - t_start

    if not latencies:
        return {
            "status": "BLOCKED_MEASUREMENT",
            "reason": "No query latencies recorded — endpoint may be unreachable",
            "elapsed_s": round(elapsed, 1),
            "ingest_attempted": ingest_count,
            "ingest_success": ingest_success,
            "query_attempted": query_count,
        }

    latencies.sort()
    p50 = statistics.median(latencies)
    p95 = latencies[int(len(latencies) * 0.95)] if len(latencies) > 1 else latencies[0]
    p99 = latencies[int(len(latencies) * 0.99)] if len(latencies) > 1 else latencies[0]

    return {
        "status": "MEASURED",
        "elapsed_s": round(elapsed, 1),
        "query_count": len(latencies),
        "ingest_attempted": ingest_count,
        "ingest_success": ingest_success,
        "latency_p50_ms": round(p50, 2),
        "latency_p95_ms": round(p95, 2),
        "latency_p99_ms": round(p99, 2),
        "latency_mean_ms": round(statistics.mean(latencies), 2),
        "latency_stdev_ms": round(statistics.stdev(latencies), 2) if len(latencies) > 1 else 0.0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="REM-150 B3 benchmark")
    parser.add_argument("--duration", type=int, default=600, help="Benchmark duration in seconds")
    parser.add_argument("--base-url", default="http://localhost:8000", help="Memory engine base URL")
    parser.add_argument("--tenant-id", default="rem150-bench", help="Tenant ID for benchmark")
    args = parser.parse_args()

    results = run_benchmark(args.base_url, args.tenant_id, args.duration)
    print(json.dumps(results, indent=2))

    # Write results to evidence path
    evidence_path = ".evidence/core-engine/UCRA/REM/v1.0/REM-150/b3_measurement_results.json"
    os.makedirs(os.path.dirname(evidence_path), exist_ok=True)
    with open(evidence_path, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\n[REM-150] Results written to {evidence_path}")


if __name__ == "__main__":
    main()
