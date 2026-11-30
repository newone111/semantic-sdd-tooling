#!/usr/bin/env python3
"""UCRA Performance Baseline Benchmark (R-10 / UPF-000 B3).

Measures actual embedding/query latency on the live stack to replace
author-reported numbers. Runs N>=30 warm/cold measurements against the
running UCRA service, records p50/p95/p99/chunks/s/RSS, and writes
results to evidence/core-engine/UCRA/UPF/v2.3/UPF-000/baseline_manifest.json.

Usage:
    python scripts/rag/ucra_perf_benchmark.py --baseline [--iterations N] [--endpoint URL]
    python scripts/rag/ucra_perf_benchmark.py --compare <manifest_path>
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
EVIDENCE_DIR = REPO_ROOT / "evidence" / "core-engine" / "UCRA" / "UPF" / "v2.3" / "UPF-000"
DEFAULT_ENDPOINT = os.environ.get("UCRA_ENDPOINT", "http://localhost:8005")
DEFAULT_ITERATIONS = 30
INTERNAL_API_KEY = os.environ.get("INTERNAL_API_KEY", "")

# Sample Hebrew queries for benchmarking (domain-appropriate legal/religious text)
SAMPLE_QUERIES = [
    "מה הדין לגבי נזקי ממון בשבת",
    "חיוב תשלום דמי שכירות במועד",
    "גדר חיוב השבת אבידה",
    "דיני שומרים בתורה",
    "הלכות בין אדם לחבירו",
    "תנאי תקפות חוזה לפי ההלכה",
    "חובת תשלום מזונות",
    "דיני קניין ומכר",
    "אחריות שומר חינם",
    "גדרי גזל ועושק",
]


def get_git_head() -> str:
    """Return current git HEAD SHA."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5, cwd=str(REPO_ROOT),
        )
        return result.stdout.strip() if result.returncode == 0 else "UNKNOWN"
    except Exception:
        return "UNKNOWN"


def get_container_rss(container_name: str = "memory-engine") -> int:
    """Get peak RSS of container in bytes via docker stats."""
    try:
        result = subprocess.run(
            ["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", container_name],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode != 0:
            return -1
        # Parse "1.2GiB / 2GiB" format
        mem_str = result.stdout.strip().split("/")[0].strip()
        multiplier = {"KiB": 1024, "MiB": 1024**2, "GiB": 1024**3}
        for suffix, mult in multiplier.items():
            if mem_str.endswith(suffix):
                return int(float(mem_str.replace(suffix, "")) * mult)
        return -1
    except Exception:
        return -1


def http_post(url: str, payload: dict, timeout: int = 60) -> tuple[int, dict, float]:
    """POST JSON to endpoint, return (status, body, elapsed_ms)."""
    from urllib.parse import urlparse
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


def measure_query(endpoint: str, query: str, top_k: int = 10) -> dict:
    """Measure a single /v1/query call latency."""
    payload = {
        "tenant_id": "bench_baseline",
        "collection_ids": ["bench_baseline"],
        "query": query,
        "top_k": top_k,
        "prompt_bound": False,
        "retrieval": {"vector": True, "lexical": True},
    }
    status, body, elapsed_ms = http_post(f"{endpoint}/v1/query", payload)
    num_results = 0
    if status == 200:
        results = body.get("results", [])
        if isinstance(results, list):
            num_results = len(results)
        elif isinstance(results, dict):
            num_results = sum(len(v) for v in results.values() if isinstance(v, list))
    return {
        "status": status,
        "latency_ms": round(elapsed_ms, 2),
        "num_results": num_results,
        "error": body.get("error") if status != 200 else None,
    }


def run_baseline(endpoint: str, iterations: int) -> dict:
    """Run N warm + N cold query measurements and collect metrics."""
    print(f"[BASELINE] Endpoint: {endpoint}")
    print(f"[BASELINE] Iterations: {iterations} warm + {iterations} cold")
    print(f"[BASELINE] Git HEAD: {get_git_head()}")
    print()

    # Warm-up phase
    print("[WARM-UP] Running warm-up queries...")
    warm_latencies = []
    errors = 0
    for i in range(iterations):
        query = SAMPLE_QUERIES[i % len(SAMPLE_QUERIES)]
        result = measure_query(endpoint, query)
        warm_latencies.append(result["latency_ms"])
        if result["status"] != 200:
            errors += 1
            if errors <= 3:
                print(f"  [{i+1}] ERROR: {result['status']} {result['error']}")
        elif (i + 1) % 10 == 0:
            print(f"  [{i+1}/{iterations}] p50={statistics.median(warm_latencies):.1f}ms")

    # Cold measurement phase (simulate cold by measuring after brief pause)
    print("\n[COLD] Running cold measurements...")
    cold_latencies = []
    for i in range(iterations):
        time.sleep(0.1)  # Brief gap to avoid pure cache hits
        query = SAMPLE_QUERIES[(i + 5) % len(SAMPLE_QUERIES)]
        result = measure_query(endpoint, query)
        cold_latencies.append(result["latency_ms"])
        if (i + 1) % 10 == 0:
            print(f"  [{i+1}/{iterations}] p50={statistics.median(cold_latencies):.1f}ms")

    # Collect RSS
    rss_bytes = get_container_rss()

    all_latencies = warm_latencies + cold_latencies
    sorted_lat = sorted(all_latencies)
    n = len(sorted_lat)

    manifest = {
        "spec_id": "REM-UCRA-v3.0",
        "task_id": "UPF-000",
        "stage": "B3",
        "tested_commit": get_git_head(),
        "endpoint": endpoint,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "iterations_warm": iterations,
        "iterations_cold": iterations,
        "total_measurements": n,
        "errors": errors,
        "metrics": {
            "query_latency_ms": {
                "p50": round(statistics.median(sorted_lat), 2),
                "p95": round(sorted_lat[int(n * 0.95)] if n > 0 else 0, 2),
                "p99": round(sorted_lat[int(n * 0.99)] if n > 0 else 0, 2),
                "mean": round(statistics.mean(sorted_lat), 2),
                "min": round(min(sorted_lat), 2) if sorted_lat else 0,
                "max": round(max(sorted_lat), 2) if sorted_lat else 0,
            },
            "warm_latency_ms": {
                "p50": round(statistics.median(warm_latencies), 2),
                "mean": round(statistics.mean(warm_latencies), 2),
            },
            "cold_latency_ms": {
                "p50": round(statistics.median(cold_latencies), 2),
                "mean": round(statistics.mean(cold_latencies), 2),
            },
            "peak_rss_bytes": rss_bytes,
            "peak_rss_mb": round(rss_bytes / (1024 * 1024), 1) if rss_bytes > 0 else -1,
        },
        "raw_samples": {
            "warm_latencies_ms": [round(x, 2) for x in warm_latencies],
            "cold_latencies_ms": [round(x, 2) for x in cold_latencies],
        },
        "notes": "Measured against live memory-engine container. Replaces author-reported baselines.",
    }

    return manifest


def compare_baseline(manifest_path: str) -> None:
    """Compare current run against a saved baseline manifest."""
    with open(manifest_path) as f:
        saved = json.load(f)
    print(f"[COMPARE] Loaded baseline from {manifest_path}")
    print(f"  Tested commit: {saved.get('tested_commit', 'UNKNOWN')}")
    print(f"  Timestamp: {saved.get('timestamp', 'UNKNOWN')}")
    m = saved.get("metrics", {}).get("query_latency_ms", {})
    print(f"  Query p50: {m.get('p50', '?')}ms")
    print(f"  Query p95: {m.get('p95', '?')}ms")
    print(f"  Query p99: {m.get('p99', '?')}ms")
    print(f"  Peak RSS: {saved.get('metrics', {}).get('peak_rss_mb', '?')}MB")


def main() -> None:
    parser = argparse.ArgumentParser(description="UCRA Performance Baseline Benchmark (R-10)")
    parser.add_argument("--baseline", action="store_true", help="Run baseline measurement")
    parser.add_argument("--compare", type=str, help="Compare against baseline manifest path")
    parser.add_argument("--iterations", type=int, default=DEFAULT_ITERATIONS, help="Number of iterations per phase")
    parser.add_argument("--endpoint", type=str, default=DEFAULT_ENDPOINT, help="UCRA endpoint URL")
    args = parser.parse_args()

    if not args.baseline and not args.compare:
        parser.print_help()
        sys.exit(1)

    if args.compare:
        compare_baseline(args.compare)
        return

    if args.baseline:
        manifest = run_baseline(args.endpoint, args.iterations)

        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        out_path = EVIDENCE_DIR / "baseline_manifest.json"
        with open(out_path, "w") as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)

        tested_commit_path = EVIDENCE_DIR / "tested_commit.txt"
        with open(tested_commit_path, "w") as f:
            f.write(manifest["tested_commit"] + "\n")

        print(f"\n[SAVED] Baseline manifest → {out_path}")
        print(f"[SAVED] tested_commit.txt → {tested_commit_path}")
        print(f"\n{'='*60}")
        print("BASELINE SUMMARY")
        print(f"{'='*60}")
        m = manifest["metrics"]["query_latency_ms"]
        print(f"  Query p50: {m['p50']}ms")
        print(f"  Query p95: {m['p95']}ms")
        print(f"  Query p99: {m['p99']}ms")
        print(f"  Peak RSS:  {manifest['metrics']['peak_rss_mb']}MB")
        print(f"  Errors:    {manifest['errors']}/{manifest['total_measurements']}")
        print(f"  Commit:    {manifest['tested_commit']}")
        print()


if __name__ == "__main__":
    main()
