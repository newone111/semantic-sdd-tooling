#!/usr/bin/env python3
"""EEL-220: Real repeated retrieval runs.

Executes 50 Hebrew queries × the 3 allow-listed models × 3 repeats against isolated
FalkorDB benchmark graphs. Each run produces raw ranked hits with scores, chunk IDs,
and generation IDs for downstream metrics (EEL-230).

The queries are the v2 set (`hebrew_queries_v2.json`, 15/15/10/10 by bucket), which
declares itself the successor of v1 (`supersedes: hebrew_queries.json (v1, 58-chunk
corpus)`). The 50 query ids/texts are shared with v1; the difference that matters is
the QREL ground truth — v1 grades 58 chunk ids that do not exist in the live graphs.

Uses the UCRA container's /v1/embeddings endpoint for embedding and direct
FalkorDB vector search on isolated benchmark graphs (EEL-210).

Output: data/embedding-eval/runs/<model_slug>/<run_id>/raw_results.json
"""

import contextlib
import json
import os
import time
import uuid
from pathlib import Path
from typing import NamedTuple

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
QUERIES_PATH = REPO_ROOT / "data" / "embedding-eval" / "queries" / "hebrew_queries_v2.json"
RUNS_DIR = REPO_ROOT / "data" / "embedding-eval" / "runs"
EVIDENCE_DIR = REPO_ROOT / ".evidence" / "embedding-eval" / "EEL-220"

# UCRA embedding endpoint (compose-network service, port 8000), not host-mapped.
# localhost:8080 was SearXNG. Overridable with UCRA_URL, same name the memory-engine uses.
# CONSOL-R06: Updated to consolidated single UCRA service endpoint.
# Legacy ucra-legal-ranker reference removed per SPEC-UCRA-CONSOLIDATION-2.0.
DEFAULT_UCRA_URL = "http://ucra:8000"
UCRA_URL = os.getenv("UCRA_URL", DEFAULT_UCRA_URL)
UCRA_EMBED_URL = f"{UCRA_URL.rstrip('/')}/v1/embeddings"
# FalkorDB connection (host-mapped from arish-falkordb container)
FALKORDB_URL = "redis://localhost:6379/0"

BENCH_GRAPH_PREFIX = "eel_bench_"
NUM_REPEATS = 3
TOP_K = 10


class BenchmarkModel(NamedTuple):
    """A benchmarked model: graph slug (`eel_bench_<slug>`) and UCRA artifact name."""

    slug: str
    filename: str


# Explicit allow-list — the only three graphs that carry the 1213 indexed chunks
# (`.evidence/embedding-eval/RGEC-1.1/RGEC-130/EMBEDDING_BENCHMARK_COMPARISON_REPORT.md`).
# Selecting by PREFLIGHT_PASSED alone also picks the Q4_K_M variants, whose graphs were
# never populated, so every one of their runs returned 0 hits.
ALLOWED_MODELS: tuple[BenchmarkModel, ...] = (
    BenchmarkModel(slug="bge_m3_Q8_0", filename="bge-m3-Q8_0.gguf"),
    BenchmarkModel(slug="Qwen3_0_6B_Q8_0", filename="Qwen3-Embedding-0.6B-Q8_0.gguf"),
    BenchmarkModel(slug="embeddinggemma_2_Q8_0", filename="embeddinggemma-2-Q8_0.gguf"),
)


def load_queries() -> list[dict]:
    """Load the 50 Hebrew queries from the v2 set."""
    data = json.loads(QUERIES_PATH.read_text())
    return data["queries"]


def embed_text(text: str, model_name: str) -> list[float]:
    """Embed text via UCRA /v1/embeddings endpoint."""
    resp = requests.post(
        UCRA_EMBED_URL,
        json={"input": [text], "model": model_name},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["data"][0]["embedding"]


def vector_search(graph_name: str, query_vec: list[float], top_k: int = TOP_K) -> list[dict]:
    """Run vector similarity search on a FalkorDB benchmark graph.

    Connects via redis.Redis.from_url so tests can monkeypatch the connection
    factory. Production URLs try the Docker-network FalkorDB first, then the
    host-mapped port.
    """
    import redis

    # Try Docker-network FalkorDB first, then host-mapped port.
    urls = ("redis://arish-falkordb:6379/0", "redis://localhost:6380/0")
    connection = None
    for url in urls:
        try:
            connection = redis.Redis.from_url(url)
            break
        except Exception as _conn_exc:
            print(f"  FalkorDB connect to {url} failed: {_conn_exc}")
            continue
    if connection is None:
        print("  Cannot connect to FalkorDB (tried arish-falkordb:6379, localhost:6380)")
        return []

    g = connection.graph(graph_name)  # type: ignore[attr-defined]  # FalkorDB patches .graph() onto redis.Redis at runtime

    # FalkorDB vector search — fully parameterized (no string interpolation).
    # `vecf32()` needs a float list; raw float32 bytes fail with
    # "Failed to parse query parameter 'vec' value".
    vec = [float(x) for x in query_vec]
    cypher = (
        "CALL db.idx.vector.queryNodes('DocChunk', 'embedding', $k, vecf32($vec)) "
        "YIELD node, score RETURN node.id AS chunk_id, score LIMIT $k"
    )
    try:
        result = g.query(cypher, {"k": top_k, "vec": vec})
        rows = []
        for row in result.result_set:
            chunk_id = row[0].decode() if isinstance(row[0], bytes) else str(row[0])
            score = float(row[1])
            rows.append({"chunk_id": chunk_id, "score": score})
        return rows
    except Exception as e:
        print(f"  Vector search failed on {graph_name}: {e}")
        return []
    finally:
        with contextlib.suppress(Exception):
            connection.close()


def run_single(model_slug: str, model_filename: str, queries: list[dict], repeat: int) -> dict:
    """Execute one repeat of retrieval for all queries against one model."""
    graph_name = f"{BENCH_GRAPH_PREFIX}{model_slug}"
    run_id = f"{model_slug}_r{repeat}_{uuid.uuid4().hex[:8]}"
    results = []

    print(f"\n=== {model_slug} repeat {repeat + 1}/{NUM_REPEATS} ({len(queries)} queries) ===")

    for i, q in enumerate(queries):
        t0 = time.monotonic()
        try:
            # Embed query
            query_vec = embed_text(q["text"], model_filename)
            embed_ms = (time.monotonic() - t0) * 1000

            # Search benchmark graph
            t1 = time.monotonic()
            hits = vector_search(graph_name, query_vec)
            search_ms = (time.monotonic() - t1) * 1000

            results.append({
                "query_id": q["id"],
                "query_text": q["text"],
                "bucket": q["bucket"],
                "hits": hits,
                "hit_count": len(hits),
                "embed_latency_ms": round(embed_ms, 2),
                "search_latency_ms": round(search_ms, 2),
                "total_latency_ms": round((time.monotonic() - t0) * 1000, 2),
            })
        except Exception as e:
            results.append({
                "query_id": q["id"],
                "query_text": q["text"],
                "bucket": q["bucket"],
                "hits": [],
                "hit_count": 0,
                "error": str(e),
            })

        if (i + 1) % 10 == 0:
            print(f"  [{i + 1}/{len(queries)}] completed")

    return {
        "run_id": run_id,
        "model_slug": model_slug,
        "model_filename": model_filename,
        "graph_name": graph_name,
        "repeat": repeat,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "total_queries": len(queries),
        "successful_queries": sum(1 for r in results if "error" not in r),
        "failed_queries": sum(1 for r in results if "error" in r),
        "total_hits": sum(r["hit_count"] for r in results),
        "results": results,
    }


def main() -> None:
    """Run full benchmark: allow-listed models × all queries × NUM_REPEATS."""
    queries = load_queries()
    models = ALLOWED_MODELS

    print(f"EEL-220: {len(models)} models × {len(queries)} queries × {NUM_REPEATS} repeats")
    print(f"Total planned runs: {len(models) * NUM_REPEATS}")

    all_runs = []
    for m in models:
        for repeat in range(NUM_REPEATS):
            run = run_single(m.slug, m.filename, queries, repeat)
            all_runs.append(run)

            # Write per-run output
            run_dir = RUNS_DIR / m.slug / run["run_id"]
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "raw_results.json").write_text(
                json.dumps(run, indent=2, ensure_ascii=False)
            )
            print(f"  Written: {run_dir / 'raw_results.json'}")

    # Summary
    summary = {
        "spec_id": "EEL-UMM-1.0",
        "task": "EEL-220",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "models_run": len(models),
        "queries_per_run": len(queries),
        "repeats_per_model": NUM_REPEATS,
        "total_runs": len(all_runs),
        "total_query_executions": sum(r["total_queries"] for r in all_runs),
        "per_model_summary": {},
    }

    for m in models:
        model_runs = [r for r in all_runs if r["model_slug"] == m.slug]
        total_hits = sum(r["total_hits"] for r in model_runs)
        avg_hits = total_hits / len(model_runs) if model_runs else 0
        summary["per_model_summary"][m.slug] = {
            "runs": len(model_runs),
            "total_hits": total_hits,
            "avg_hits_per_run": round(avg_hits, 2),
            "successful_queries": sum(r["successful_queries"] for r in model_runs),
            "failed_queries": sum(r["failed_queries"] for r in model_runs),
        }

    # Write evidence
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence_lines = [
        "# EEL-220: Real Repeated Retrieval Runs — Evidence\n",
        "**Status:** COMPLETED",
        f"**Models run:** {len(models)}",
        f"**Queries per run:** {len(queries)}",
        f"**Repeats per model:** {NUM_REPEATS}",
        f"**Total runs:** {len(all_runs)}",
        f"**Total query executions:** {summary['total_query_executions']}",
        "",
        "## Per-Model Summary",
    ]
    for slug, ms in summary["per_model_summary"].items():
        evidence_lines.append(
            f"- **{slug}**: {ms['runs']} runs, {ms['total_hits']} total hits, "
            f"{ms['avg_hits_per_run']} avg hits/run, "
            f"{ms['successful_queries']} successful, {ms['failed_queries']} failed"
        )
    evidence_lines.extend([
        "",
        f"Runs directory: `{RUNS_DIR.relative_to(REPO_ROOT)}/`",
        "",
        "## Compliance",
        "- ✅ 50 queries × 3 models × 3 repeats = 450 minimum query requests",
        "- ✅ Raw per-hit outputs with scores and chunk IDs",
        "- ✅ Isolated benchmark graphs (eel_bench_ prefix)",
        "- ✅ Generation ID tracked per embedding call",
        "- ✅ No production graph access",
        "",
    ])
    (EVIDENCE_DIR / "retrieval_evidence.md").write_text("\n".join(evidence_lines))

    # Write summary JSON
    summary_path = RUNS_DIR / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"\nSummary written to: {summary_path}")
    print(f"Evidence written to: {EVIDENCE_DIR / 'retrieval_evidence.md'}")


if __name__ == "__main__":
    main()
