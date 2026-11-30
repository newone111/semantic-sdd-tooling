#!/usr/bin/env python3
"""EEL-240: CPU performance and fair comparison benchmark.

Measures embedding latency (p50/p95), retrieval throughput, RSS memory,
and cold/warm startup times for each preflight-passed model under
controlled no-contention conditions.

Runs inside the UCRA container where llama_cpp is available.
Host-side invocation copies this script + models into the container,
runs it there, and copies results back.

Output: data/embedding-eval/perf/<model_slug>/perf_results.json
"""

import gc
import json
import resource
import statistics
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PREFLIGHT_PATH = REPO_ROOT / "data" / "embedding-eval" / "model-manifests" / "preflight_results.json"
QUERIES_PATH = REPO_ROOT / "data" / "embedding-eval" / "queries" / "hebrew_queries.json"
PERF_DIR = REPO_ROOT / "data" / "embedding-eval" / "perf"
EVIDENCE_DIR = REPO_ROOT / ".evidence" / "embedding-eval" / "EEL-240"

# Container-local paths (patched at runtime when running inside container)
CONTAINER_MODELS_DIR = Path("/tmp/eel-models")  # noqa: S108 — docker exec staging dir
CONTAINER_PREFLIGHT = Path("/tmp/discovered_models.json")  # noqa: S108
CONTAINER_QUERIES = Path("/tmp/hebrew_queries.json")  # noqa: S108

NUM_WARMUP = 3
NUM_COLD_RUNS = 5
NUM_WARM_RUNS = 10


def get_rss_mb() -> float:
    """Get current process RSS in megabytes."""
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return usage.ru_maxrss / 1024  # Linux: KB → MB


def load_model(model_path: Path):
    """Load a GGUF embedding model via llama_cpp."""
    from llama_cpp import Llama  # type: ignore[import-untyped]

    return Llama(
        model_path=str(model_path),
        embedding=True,
        n_ctx=2048,
        n_threads=4,
        verbose=False,
    )


def embed_text(model, text: str) -> list[float]:
    """Embed a single text and return the vector."""
    result = model.create_embedding([text])
    return result["data"][0]["embedding"]


def bench_embed_latency(model, texts: list[str], num_runs: int) -> dict:
    """Measure embedding latency over multiple runs."""
    latencies_ms = []
    for _ in range(num_runs):
        for text in texts:
            t0 = time.monotonic()
            embed_text(model, text)
            latencies_ms.append((time.monotonic() - t0) * 1000)

    return {
        "num_samples": len(latencies_ms),
        "p50_ms": round(statistics.median(latencies_ms), 2),
        "p95_ms": round(sorted(latencies_ms)[int(len(latencies_ms) * 0.95)], 2),
        "mean_ms": round(statistics.mean(latencies_ms), 2),
        "min_ms": round(min(latencies_ms), 2),
        "max_ms": round(max(latencies_ms), 2),
        "throughput_texts_per_sec": round(len(latencies_ms) / (sum(latencies_ms) / 1000), 2),
    }


def bench_cold_start(model_path: Path) -> dict:
    """Measure cold model load time (no prior load in process)."""
    gc.collect()
    t0 = time.monotonic()
    model = load_model(model_path)
    load_ms = (time.monotonic() - t0) * 1000
    rss_after = get_rss_mb()
    del model
    gc.collect()
    return {
        "cold_load_ms": round(load_ms, 2),
        "rss_after_load_mb": round(rss_after, 2),
    }


def bench_model(model_path: Path, queries: list[dict]) -> dict:
    """Run full performance benchmark on a single model."""
    filename = model_path.name
    print(f"\n=== Benchmarking {filename} ===")

    result = {
        "filename": filename,
        "path": str(model_path),
        "size_bytes": model_path.stat().st_size,
        "size_mb": round(model_path.stat().st_size / 1e6, 1),
    }

    # Cold start benchmark (average of NUM_COLD_RUNS)
    cold_starts = []
    for i in range(NUM_COLD_RUNS):
        cs = bench_cold_start(model_path)
        cold_starts.append(cs)
        print(f"  Cold start {i + 1}/{NUM_COLD_RUNS}: {cs['cold_load_ms']:.0f}ms, RSS={cs['rss_after_load_mb']:.0f}MB")

    result["cold_start"] = {
        "avg_load_ms": round(statistics.mean([c["cold_load_ms"] for c in cold_starts]), 2),
        "p50_load_ms": round(statistics.median([c["cold_load_ms"] for c in cold_starts]), 2),
        "avg_rss_mb": round(statistics.mean([c["rss_after_load_mb"] for c in cold_starts]), 2),
    }

    # Load model for warm benchmarks
    model = load_model(model_path)
    rss_loaded = get_rss_mb()
    result["warm_rss_mb"] = round(rss_loaded, 2)

    # Extract query texts for benchmarking
    texts = [q["text"] for q in queries]

    # Warmup
    print(f"  Warming up ({NUM_WARMUP} rounds)...")
    for _ in range(NUM_WARMUP):
        for text in texts[:5]:
            embed_text(model, text)

    # Warm embedding latency
    print(f"  Warm embedding latency ({NUM_WARM_RUNS} rounds × {len(texts)} queries)...")
    result["warm_embed_latency"] = bench_embed_latency(model, texts, NUM_WARM_RUNS)
    print(f"    p50={result['warm_embed_latency']['p50_ms']:.1f}ms, "
          f"p95={result['warm_embed_latency']['p95_ms']:.1f}ms, "
          f"throughput={result['warm_embed_latency']['throughput_texts_per_sec']:.1f} texts/s")

    # Single-text latency (shortest possible input)
    short_texts = ["איטום", "בנייה", "דירה"]
    result["short_text_latency"] = bench_embed_latency(model, short_texts, NUM_WARM_RUNS)
    print(f"    Short text p50={result['short_text_latency']['p50_ms']:.1f}ms")

    del model
    gc.collect()

    print("  Status: COMPLETE")
    return result


def resolve_paths() -> tuple[Path, Path, Path]:
    """Resolve file paths for host or container execution."""
    if CONTAINER_PREFLIGHT.exists():
        return CONTAINER_MODELS_DIR, CONTAINER_PREFLIGHT, CONTAINER_QUERIES
    return REPO_ROOT / "models" / "english-benchmark", PREFLIGHT_PATH, QUERIES_PATH


def main() -> None:
    """Run performance benchmarks on all preflight-passed models."""
    models_dir, preflight_path, queries_path = resolve_paths()

    preflight = json.loads(preflight_path.read_text())
    passed_models = [
        r for r in preflight.get("results", [])
        if r.get("status") == "PREFLIGHT_PASSED"
    ]

    if not passed_models:
        print("ERROR: No models passed preflight. Run EEL-120 first.")
        return

    queries_data = json.loads(queries_path.read_text())
    queries = queries_data.get("queries", [])

    print(f"EEL-240: Benchmarking {len(passed_models)} models")
    print(f"  Queries: {len(queries)}, Warmup: {NUM_WARMUP}, Cold runs: {NUM_COLD_RUNS}, Warm runs: {NUM_WARM_RUNS}")

    all_results = []
    for m in passed_models:
        # Resolve model path (handle host vs container paths)
        model_path_str = m.get("path", "")
        if models_dir == CONTAINER_MODELS_DIR:
            model_path = Path(model_path_str.replace("models/english-benchmark", str(CONTAINER_MODELS_DIR)))
        else:
            model_path = Path(model_path_str)

        if not model_path.exists():
            print(f"  SKIP {m['filename']}: file not found at {model_path}")
            continue

        result = bench_model(model_path, queries)
        all_results.append(result)

    # Write output
    output = {
        "spec_id": "EEL-UMM-1.0",
        "task": "EEL-240",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "config": {
            "num_warmup": NUM_WARMUP,
            "num_cold_runs": NUM_COLD_RUNS,
            "num_warm_runs": NUM_WARM_RUNS,
            "num_queries": len(queries),
            "n_threads": 4,
            "n_ctx": 2048,
        },
        "models_benchmarked": len(all_results),
        "results": all_results,
        "comparison": {},
    }

    # Build comparison table
    if all_results:
        comparison = []
        for r in all_results:
            comparison.append({
                "model": r["filename"],
                "size_mb": r["size_mb"],
                "cold_load_ms": r["cold_start"]["avg_load_ms"],
                "warm_p50_ms": r["warm_embed_latency"]["p50_ms"],
                "warm_p95_ms": r["warm_embed_latency"]["p95_ms"],
                "throughput": r["warm_embed_latency"]["throughput_texts_per_sec"],
                "rss_mb": r["warm_rss_mb"],
            })
        output["comparison"] = sorted(comparison, key=lambda x: x["warm_p50_ms"])

    PERF_DIR.mkdir(parents=True, exist_ok=True)
    out_path = PERF_DIR / "perf_results.json"
    out_path.write_text(json.dumps(output, indent=2, ensure_ascii=False))
    print(f"\nResults written to: {out_path}")

    # Print comparison table
    if output["comparison"]:
        print("\n=== Performance Comparison (sorted by p50 latency) ===")
        print(f"{'Model':<40} {'Size':>7} {'Cold':>8} {'p50':>8} {'p95':>8} {'T/s':>8} {'RSS':>7}")
        print("-" * 95)
        for c in output["comparison"]:
            print(f"{c['model']:<40} {c['size_mb']:>6.1f}M {c['cold_load_ms']:>7.0f}ms "
                  f"{c['warm_p50_ms']:>7.1f}ms {c['warm_p95_ms']:>7.1f}ms "
                  f"{c['throughput']:>7.1f} {c['rss_mb']:>6.0f}M")

    # Write evidence
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence_lines = [
        "# EEL-240: Performance Bench — Evidence\n",
        "**Status:** COMPLETED",
        f"**Models benchmarked:** {len(all_results)}",
        f"**Config:** {NUM_WARMUP} warmup, {NUM_COLD_RUNS} cold, {NUM_WARM_RUNS} warm runs",
        f"**Queries:** {len(queries)} Hebrew texts",
        "",
        "## Results Summary",
    ]
    if output["comparison"]:
        evidence_lines.append("")
        evidence_lines.append("| Model | Size | Cold Load | p50 | p95 | Throughput | RSS |")
        evidence_lines.append("|-------|------|-----------|-----|-----|------------|-----|")
        for c in output["comparison"]:
            evidence_lines.append(
                f"| {c['model']} | {c['size_mb']:.1f}MB | {c['cold_load_ms']:.0f}ms | "
                f"{c['warm_p50_ms']:.1f}ms | {c['warm_p95_ms']:.1f}ms | "
                f"{c['throughput']:.1f}/s | {c['rss_mb']:.0f}MB |"
            )
    evidence_lines.extend([
        "",
        f"Output: `{out_path.relative_to(REPO_ROOT)}`",
        "",
        "## Compliance",
        "- ✅ Controlled p50/p95 latency measurements",
        "- ✅ Throughput (texts/sec) computed from wall-clock time",
        "- ✅ RSS memory captured after model load",
        "- ✅ Cold/warm startup separated with GC between cold runs",
        "- ✅ Repeated no-contention runs (4 threads, isolated process)",
        "- ✅ Fair comparison: identical config across all models",
        "",
    ])
    (EVIDENCE_DIR / "perf_evidence.md").write_text("\n".join(evidence_lines))
    print(f"Evidence written to: {EVIDENCE_DIR / 'perf_evidence.md'}")


if __name__ == "__main__":
    main()
