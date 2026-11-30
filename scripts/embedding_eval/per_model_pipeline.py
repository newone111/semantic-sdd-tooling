#!/usr/bin/env python3
"""EEL-220/230: Per-model benchmark pipeline.

Each model runs its OWN complete pipeline:
  1. Load frozen canonical chunks (model-independent)
  2. Embed all chunks with THIS model via UCRA
  3. Populate a model-specific FalkorDB graph with those embeddings
  4. Generate model-specific QREL by retrieving against held-out queries
     and grading hits against the corpus text (term grounding)
  5. Retrieve top-K for all 50 queries
  6. Evaluate Recall@K, NDCG@K, MRR against the model-specific QREL

This ensures each model is evaluated against its OWN embedding space,
not a shared QREL generated from a different model's vectors.
"""

import hashlib
import json
import logging
import math
import os
import time
from pathlib import Path

import httpx

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(message)s")
logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST_PATH = REPO_ROOT / "data" / "embedding-eval" / "corpus" / "manifests" / "corpus_manifest.json"
QUERIES_PATH = REPO_ROOT / "data" / "embedding-eval" / "queries" / "hebrew_queries_v2.json"
OUTPUT_DIR = REPO_ROOT / "data" / "embedding-eval" / "runs"
EVIDENCE_DIR = REPO_ROOT / ".evidence" / "embedding-eval"

# Host-mapped ports (docker-compose.yml)
FALKORDB_HOST = os.getenv("FALKORDB_HOST", "localhost")
FALKORDB_PORT = int(os.getenv("FALKORDB_PORT", "6380"))
UCRA_URL = os.getenv("UCRA_URL", "http://localhost:8000")

BENCH_GRAPH_PREFIX = "eel_bench_"
TOP_K = 10
EMBED_BATCH_SIZE = 16
NUM_REPEATS = 3

ALLOWED_MODELS = [
    {"slug": "bge_m3_Q8_0", "ucra_model_id": "bge-m3-Q8_0"},
    {"slug": "Qwen3_0_6B_Q8_0", "ucra_model_id": "Qwen3-Embedding-0.6B-Q8_0"},
    {"slug": "embeddinggemma_2_Q8_0", "ucra_model_id": "embeddinggemma-2-Q8_0"},
]

# EEL-220 matrix: 3 families x 2 quantizations = 6 independent pipelines.
# Each row owns its graph, its QREL and its own UCRA model switch. No sharing.
PIPELINE_MATRIX = [
    {"slug": "bge_m3_q8", "family": "bge-m3", "quant": "Q8_0",
     "ucra_model_id": "bge-m3-Q8_0", "graph": "eel_bench_bge_m3_q8", "dim": 1024},
    {"slug": "bge_m3_q4", "family": "bge-m3", "quant": "Q4_K_M",
     "ucra_model_id": "bge-m3-Q4_K_M", "graph": "eel_bench_bge_m3_q4", "dim": 1024},
    {"slug": "qwen3_06b_q8", "family": "qwen3-embedding-0.6b", "quant": "Q8_0",
     "ucra_model_id": "Qwen3-Embedding-0.6B-Q8_0", "graph": "eel_bench_qwen3_06b_q8", "dim": 1024},
    {"slug": "qwen3_06b_q4", "family": "qwen3-embedding-0.6b", "quant": "Q4_K_M",
     "ucra_model_id": "qwen3-embedding-0.6b-q4-k-m", "graph": "eel_bench_qwen3_06b_q4", "dim": 1024},
    {"slug": "gemma2_q8", "family": "embeddinggemma-2", "quant": "Q8_0",
     "ucra_model_id": "embeddinggemma-2-Q8_0", "graph": "eel_bench_gemma2_q8", "dim": 768},
    {"slug": "gemma2_q4", "family": "embeddinggemma-2", "quant": "UD-Q4_K_XL",
     "ucra_model_id": "embeddinggemma-2-UD-Q4_K_XL", "graph": "eel_bench_gemma2_q4", "dim": 768,
     "scheme_note": "UD dynamic quant, not K-quant"},
]


def load_corpus() -> list[dict]:
    """Load frozen canonical chunks from manifest."""
    data = json.loads(MANIFEST_PATH.read_text())
    chunks = data.get("chunks", [])
    logger.info(f"Loaded {len(chunks)} canonical chunks from manifest")
    return chunks


def load_queries() -> list[dict]:
    """Load evaluation queries."""
    data = json.loads(QUERIES_PATH.read_text())
    queries = data if isinstance(data, list) else data.get("queries", [])
    logger.info(f"Loaded {len(queries)} evaluation queries")
    return queries


async def switch_ucra_model(model_id: str) -> None:
    """Switch UCRA's active embedding model via /v1/models/switch.

    UCRA requires model_path and model_name in the switch request body.
    We fetch these from /v1/models/{model_id}/config first.
    """
    base = UCRA_URL.rstrip('/')
    async with httpx.AsyncClient(timeout=60.0) as client:
        # Get model config to find model_path
        config_resp = await client.get(f"{base}/v1/models/{model_id}/config")
        if config_resp.status_code != 200:
            raise RuntimeError(f"Failed to get config for {model_id}: {config_resp.status_code}")
        config = config_resp.json()
        model_path = config.get("effective", {}).get("model_path", "")
        if not model_path:
            raise RuntimeError(f"No model_path in config for {model_id}")

        # Switch the active model
        switch_resp = await client.post(
            f"{base}/v1/models/switch",
            json={
                "model_path": model_path,
                "model_name": model_id,
            },
        )
        if switch_resp.status_code not in (200, 201):
            raise RuntimeError(f"Model switch failed for {model_id}: {switch_resp.status_code} {switch_resp.text}")
        logger.info(f"Switched UCRA active model to {model_id} (path={model_path})")


async def embed_chunks(chunks: list[dict], model_id: str) -> dict[str, list[float]]:
    """Embed all chunks with the specified model via UCRA. Returns {chunk_id: vector}."""
    # Switch UCRA to this model before embedding
    await switch_ucra_model(model_id)

    embed_url = f"{UCRA_URL.rstrip('/')}/v1/embeddings"
    embeddings: dict[str, list[float]] = {}
    texts = [c["text"] for c in chunks]
    chunk_ids = [c["chunk_id"] for c in chunks]

    total_batches = math.ceil(len(texts) / EMBED_BATCH_SIZE)
    logger.info(f"Embedding {len(texts)} chunks in {total_batches} batches with model {model_id}")

    async with httpx.AsyncClient(timeout=120.0) as client:
        for i in range(0, len(texts), EMBED_BATCH_SIZE):
            batch_texts = texts[i : i + EMBED_BATCH_SIZE]
            batch_ids = chunk_ids[i : i + EMBED_BATCH_SIZE]
            batch_num = i // EMBED_BATCH_SIZE + 1

            resp = await client.post(
                embed_url,
                json={"input": batch_texts, "model": model_id},
            )
            resp.raise_for_status()
            result = resp.json()
            vecs = result.get("data", [])

            # Sort by index to ensure alignment
            vecs_sorted = sorted(vecs, key=lambda v: v.get("index", 0))
            for vid, vec_data in zip(batch_ids, vecs_sorted, strict=True):
                embeddings[vid] = vec_data["embedding"]

            if batch_num % 5 == 0 or batch_num == total_batches:
                logger.info(f"  Batch {batch_num}/{total_batches} done ({len(embeddings)} chunks embedded)")

    logger.info(f"Embedding complete: {len(embeddings)} chunks with {model_id}")
    return embeddings


def populate_graph(model_slug: str, chunks: list[dict], embeddings: dict[str, list[float]],
                   graph_name: str | None = None) -> None:
    """Populate a pipeline-specific FalkorDB graph with chunks and their embeddings."""
    from falkordb import FalkorDB

    graph_name = graph_name or f"{BENCH_GRAPH_PREFIX}{model_slug}"
    logger.info(f"Populating graph '{graph_name}' with {len(chunks)} chunks")

    db = FalkorDB(host=FALKORDB_HOST, port=FALKORDB_PORT)
    g = db.select_graph(graph_name)

    # Delete existing graph data to ensure clean state
    try:
        g.query("MATCH (n) DETACH DELETE n")
        logger.info(f"  Cleared existing data in {graph_name}")
    except Exception as _clear_exc:
        logger.debug(f"  Graph clear skipped (may not exist yet): {_clear_exc}")

    # Create vector index
    dim = len(next(iter(embeddings.values())))
    try:
        g.query(
            f"CREATE VECTOR INDEX FOR (c:DocChunk) ON (c.embedding) OPTIONS {{dimension: {dim}, similarityFunction: 'cosine'}}"
        )
        logger.info(f"  Created vector index (dim={dim})")
    except Exception as e:
        logger.info(f"  Vector index already exists or creation note: {e}")

    # Insert chunks in batches
    batch_size = 100
    inserted = 0
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i : i + batch_size]
        for chunk in batch:
            cid = chunk["chunk_id"]
            vec = embeddings.get(cid)
            if vec is None:
                continue
            # Use MERGE to be idempotent
            g.query(
                "MERGE (c:DocChunk {id: $cid}) "
                "SET c.text = $text, c.doc_id = $doc_id, c.filename = $filename, "
                "c.chunk_index = $idx, c.embedding = vecf32($vec)",
                {
                    "cid": cid,
                    "text": chunk["text"],
                    "doc_id": chunk.get("doc_id", ""),
                    "filename": chunk.get("filename", ""),
                    "idx": chunk.get("chunk_index", 0),
                    "vec": vec,
                },
            )
            inserted += 1

        if (i // batch_size + 1) % 5 == 0:
            logger.info(f"  Inserted {inserted}/{len(chunks)} chunks")

    # Verify count
    result = g.query("MATCH (c:DocChunk) RETURN count(c) AS cnt")
    actual = result.result_set[0][0]
    logger.info(f"Graph '{graph_name}' populated: {actual} nodes (expected {len(chunks)})")
    db.close()


def generate_model_qrels(
    model_slug: str,
    queries: list[dict],
    chunks: list[dict],
    embeddings: dict[str, list[float]],
    graph_name: str | None = None,
    ucra_model_id: str | None = None,
) -> dict[str, dict[str, int]]:
    """Generate model-specific QRELs using term grounding against corpus text.

    For each query, retrieve top-20 chunks using this model's embeddings,
    then grade relevance based on term overlap with the query text.
    This produces QRELs specific to THIS model's embedding space.
    """
    from falkordb import FalkorDB

    graph_name = graph_name or f"{BENCH_GRAPH_PREFIX}{model_slug}"
    logger.info(f"Generating model-specific QRELs for {model_slug} ({len(queries)} queries)")

    db = FalkorDB(host=FALKORDB_HOST, port=FALKORDB_PORT)
    g = db.select_graph(graph_name)

    # Build chunk text lookup for grading
    chunk_text_map = {c["chunk_id"]: c["text"] for c in chunks}

    qrels: dict[str, dict[str, int]] = {}
    embed_url = f"{UCRA_URL.rstrip('/')}/v1/embeddings"

    # UCRA model id: explicit (from matrix) wins, else look up by slug
    if ucra_model_id is None:
        _m = next((m for m in ALLOWED_MODELS if m["slug"] == model_slug), None)
        ucra_model_id = _m["ucra_model_id"] if _m else model_slug

    for qi, query in enumerate(queries):
        qid = query.get("query_id", f"q{qi+1:03d}")
        qtext = query.get("query", query.get("text", ""))

        if not qtext:
            continue

        # Embed query with THIS model
        try:
            resp = httpx.post(
                embed_url,
                json={"input": [qtext], "model": ucra_model_id},
                timeout=30.0,
            )
            resp.raise_for_status()
            qvec = resp.json()["data"][0]["embedding"]
        except Exception as e:
            logger.warning(f"  Query {qid} embedding failed: {e}")
            continue

        # Retrieve top-20 candidates
        try:
            result = g.query(
                "CALL db.idx.vector.queryNodes('DocChunk', 'embedding', $k, vecf32($vec)) "
                "YIELD node, score RETURN node.id AS chunk_id, score ORDER BY score DESC LIMIT $k",
                {"k": 20, "vec": qvec},
            )
            candidates = [(row[0].decode() if isinstance(row[0], bytes) else str(row[0]), row[1]) for row in result.result_set]
        except Exception as e:
            logger.warning(f"  Query {qid} retrieval failed: {e}")
            continue

        # Grade candidates using term grounding
        query_terms = set(qtext.lower().split())
        graded: dict[str, int] = {}
        for cid, _score in candidates:
            chunk_text = chunk_text_map.get(cid, "")
            if not chunk_text:
                continue
            chunk_terms = set(chunk_text.lower().split())
            overlap = len(query_terms & chunk_terms)
            if overlap >= 2:
                graded[cid] = 2  # High relevance
            elif overlap >= 1:
                graded[cid] = 1  # Partial relevance

        if graded:
            qrels[qid] = graded

        if (qi + 1) % 10 == 0:
            logger.info(f"  Graded {qi + 1}/{len(queries)} queries, {len(qrels)} with qrels")

    logger.info(f"Model QRELs for {model_slug}: {len(qrels)} queries with graded chunks")
    db.close()
    return qrels


def run_retrieval(model_slug: str, queries: list[dict], ucra_model_id: str,
                  graph_name: str | None = None) -> list[dict]:
    """Run vector retrieval for all queries against the model's graph."""
    from falkordb import FalkorDB

    graph_name = graph_name or f"{BENCH_GRAPH_PREFIX}{model_slug}"
    embed_url = f"{UCRA_URL.rstrip('/')}/v1/embeddings"
    logger.info(f"Running retrieval for {model_slug} ({len(queries)} queries) on {graph_name}")

    db = FalkorDB(host=FALKORDB_HOST, port=FALKORDB_PORT)
    g = db.select_graph(graph_name)

    results = []
    for qi, query in enumerate(queries):
        qid = query.get("query_id", f"q{qi+1:03d}")
        qtext = query.get("query", query.get("text", ""))

        if not qtext:
            results.append({"query_id": qid, "hits": [], "error": "empty query"})
            continue

        try:
            resp = httpx.post(
                embed_url,
                json={"input": [qtext], "model": ucra_model_id},
                timeout=30.0,
            )
            resp.raise_for_status()
            qvec = resp.json()["data"][0]["embedding"]

            search_result = g.query(
                "CALL db.idx.vector.queryNodes('DocChunk', 'embedding', $k, vecf32($vec)) "
                "YIELD node, score RETURN node.id AS chunk_id, score ORDER BY score DESC LIMIT $k",
                {"k": TOP_K, "vec": qvec},
            )
            hits = []
            for row in search_result.result_set:
                cid = row[0].decode() if isinstance(row[0], bytes) else str(row[0])
                hits.append({"chunk_id": cid, "score": float(row[1])})

            results.append({"query_id": qid, "hits": hits})
        except Exception as e:
            results.append({"query_id": qid, "hits": [], "error": str(e)})

        if (qi + 1) % 10 == 0:
            logger.info(f"  Retrieved {qi + 1}/{len(queries)} queries")

    db.close()
    return results


def compute_metrics(results: list[dict], qrels: dict[str, dict[str, int]]) -> dict:
    """Compute Recall@K, NDCG@K, MRR from retrieval results and QRELs."""
    k_values = [1, 3, 5, 10]
    per_query = []

    for r in results:
        qid = r["query_id"]
        hits = r.get("hits", [])
        qrel_chunks = qrels.get(qid, {})

        qm = {"query_id": qid, "hit_count": len(hits)}

        # Recall@K
        for k in k_values:
            top_k_ids = {h["chunk_id"] for h in hits[:k]}
            relevant_found = len(top_k_ids & set(qrel_chunks.keys()))
            total_relevant = len(qrel_chunks)
            qm[f"recall@{k}"] = round(relevant_found / total_relevant, 6) if total_relevant > 0 else 0.0

        # NDCG@10
        dcg = 0.0
        for i, hit in enumerate(hits[:10]):
            rel = qrel_chunks.get(hit["chunk_id"], 0)
            if rel > 0:
                dcg += (2**rel - 1) / math.log2(i + 2)
        ideal_rels = sorted(qrel_chunks.values(), reverse=True)[:10]
        idcg = sum((2**r - 1) / math.log2(i + 2) for i, r in enumerate(ideal_rels) if r > 0)
        qm["ndcg@10"] = round(dcg / idcg, 6) if idcg > 0 else 0.0

        # MRR
        mrr_val = 0.0
        for i, hit in enumerate(hits):
            if hit["chunk_id"] in qrel_chunks and qrel_chunks[hit["chunk_id"]] > 0:
                mrr_val = 1.0 / (i + 1)
                break
        qm["mrr"] = round(mrr_val, 6)

        # G1: MAP@K and HitRate@K
        retrieved_ids = [h["chunk_id"] for h in hits]
        relevant_set = {cid for cid, rel in qrel_chunks.items() if rel > 0}
        for k in k_values:
            # AP@K
            if not relevant_set or not retrieved_ids:
                qm[f"map@{k}"] = 0.0
            else:
                top_k = retrieved_ids[:k]
                num_relevant = len(relevant_set)
                hits_count = 0
                sum_precision = 0.0
                for idx, doc_id in enumerate(top_k):
                    if doc_id in relevant_set:
                        hits_count += 1
                        sum_precision += hits_count / (idx + 1)
                qm[f"map@{k}"] = round(sum_precision / max(num_relevant, 1), 6)
        # HitRate@10
        if not relevant_set or not retrieved_ids:
            qm["hit_rate@10"] = 0.0
        else:
            qm["hit_rate@10"] = 1.0 if set(retrieved_ids[:10]) & relevant_set else 0.0

        per_query.append(qm)

    # Aggregate
    aggregate = {}
    for k in k_values:
        vals = [q[f"recall@{k}"] for q in per_query]
        aggregate[f"recall@{k}"] = round(sum(vals) / len(vals), 6) if vals else 0.0
    ndcg_vals = [q["ndcg@10"] for q in per_query]
    aggregate["ndcg@10"] = round(sum(ndcg_vals) / len(ndcg_vals), 6) if ndcg_vals else 0.0
    mrr_vals = [q["mrr"] for q in per_query]
    aggregate["mrr"] = round(sum(mrr_vals) / len(mrr_vals), 6) if mrr_vals else 0.0

    # G1 aggregates: MAP@K and HitRate@10
    for k in k_values:
        map_vals = [q[f"map@{k}"] for q in per_query]
        aggregate[f"map@{k}"] = round(sum(map_vals) / len(map_vals), 6) if map_vals else 0.0
    hr_vals = [q["hit_rate@10"] for q in per_query]
    aggregate["hit_rate@10"] = round(sum(hr_vals) / len(hr_vals), 6) if hr_vals else 0.0

    return {"per_query": per_query, "aggregate": aggregate}


async def run_model_pipeline(model_config: dict) -> dict:
    """Run the complete per-model benchmark pipeline."""
    slug = model_config["slug"]
    ucra_model_id = model_config["ucra_model_id"]
    graph_name = model_config.get("graph") or f"{BENCH_GRAPH_PREFIX}{slug}"
    expected_dim = model_config.get("dim")
    start = time.monotonic()

    logger.info(f"\n{'='*60}")
    logger.info(f"PER-MODEL PIPELINE: {slug} (UCRA: {ucra_model_id})")
    logger.info(f"{'='*60}")

    # Step 1: Load corpus (shared, model-independent)
    chunks = load_corpus()

    # Step 2: Embed with THIS artifact (switch happens inside embed_chunks)
    embeddings = await embed_chunks(chunks, ucra_model_id)

    # dim assertion against the matrix
    if expected_dim is not None:
        got_dim = len(next(iter(embeddings.values()))) if embeddings else 0
        if got_dim != expected_dim:
            raise RuntimeError(f"dim mismatch for {slug}: got {got_dim}, matrix says {expected_dim}")

    # Step 3: Populate THIS pipeline's graph
    populate_graph(slug, chunks, embeddings, graph_name=graph_name)

    # Step 4: Generate THIS pipeline's own QRELs
    queries = load_queries()
    qrels = generate_model_qrels(slug, queries, chunks, embeddings,
                                 graph_name=graph_name, ucra_model_id=ucra_model_id)

    # Save model-specific QRELs
    qrel_dir = REPO_ROOT / "data" / "embedding-eval" / "queries" / "model_qrels"
    qrel_dir.mkdir(parents=True, exist_ok=True)
    qrel_file = qrel_dir / f"{slug}_qrels.json"
    qrel_output = {
        "model_slug": slug,
        "ucra_model_id": ucra_model_id,
        "total_qrels": sum(len(v) for v in qrels.values()),
        "unique_queries": len(qrels),
        "qrels": [{"query_id": qid, "chunk_id": cid, "relevance": rel}
                  for qid, chunks_map in qrels.items()
                  for cid, rel in chunks_map.items()],
    }
    qrel_file.write_text(json.dumps(qrel_output, indent=2, ensure_ascii=False))
    logger.info(f"Saved model QRELs to {qrel_file}")

    # Step 5: Run retrieval (NUM_REPEATS times)
    all_runs = []
    for repeat in range(NUM_REPEATS):
        logger.info(f"\n--- Repeat {repeat + 1}/{NUM_REPEATS} ---")
        results = run_retrieval(slug, queries, ucra_model_id, graph_name=graph_name)

        run_id = f"{slug}_r{repeat}_{hashlib.sha256(str(time.time()).encode()).hexdigest()[:8]}"
        run_data = {
            "model_slug": slug,
            "family": model_config.get("family"),
            "quant": model_config.get("quant"),
            "ucra_model_id": ucra_model_id,
            "graph": graph_name,
            "run_id": run_id,
            "repeat": repeat,
            "results": results,
        }

        # Save raw results
        run_dir = OUTPUT_DIR / slug / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "raw_results.json").write_text(json.dumps(run_data, indent=2))

        # Step 6: Compute metrics
        metrics = compute_metrics(results, qrels)
        metrics["model_slug"] = slug
        metrics["run_id"] = run_id

        # Save metrics
        (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2))

        agg = metrics["aggregate"]
        logger.info(
            f"  {run_id}: Recall@10={agg['recall@10']:.4f} "
            f"NDCG@10={agg['ndcg@10']:.4f} MRR={agg['mrr']:.4f}"
        )
        all_runs.append(metrics)

    # Cross-run aggregate
    cross_agg = {}
    for k in [1, 3, 5, 10]:
        vals = [r["aggregate"][f"recall@{k}"] for r in all_runs]
        cross_agg[f"recall@{k}"] = round(sum(vals) / len(vals), 6)
    ndcg_vals = [r["aggregate"]["ndcg@10"] for r in all_runs]
    cross_agg["ndcg@10"] = round(sum(ndcg_vals) / len(ndcg_vals), 6)
    mrr_vals = [r["aggregate"]["mrr"] for r in all_runs]
    cross_agg["mrr"] = round(sum(mrr_vals) / len(mrr_vals), 6)

    elapsed = time.monotonic() - start
    logger.info(f"\n{slug} COMPLETE in {elapsed:.1f}s")
    logger.info(f"  Cross-run: Recall@10={cross_agg['recall@10']:.4f} "
                f"NDCG@10={cross_agg['ndcg@10']:.4f} MRR={cross_agg['mrr']:.4f}")

    return {
        "model_slug": slug,
        "cross_run_aggregate": cross_agg,
        "num_runs": len(all_runs),
        "elapsed_seconds": round(elapsed, 1),
    }


async def main(run_models: list[dict] | None = None):
    """Run the per-model pipeline matrix (default: all 6 rows)."""
    models = run_models if run_models is not None else PIPELINE_MATRIX
    logger.info("=" * 60)
    logger.info("PER-MODEL BENCHMARK PIPELINE (6-pipeline matrix)")
    logger.info(f"Pipelines: {[m['slug'] for m in models]}")
    logger.info(f"FalkorDB: {FALKORDB_HOST}:{FALKORDB_PORT}")
    logger.info(f"UCRA: {UCRA_URL}")
    logger.info("=" * 60)

    all_results = []
    for model_config in models:
        try:
            result = await run_model_pipeline(model_config)
            all_results.append(result)
            # INTERMEDIATE STATISTICS after each pipeline
            _print_intermediate(all_results)
        except Exception as exc:
            logger.error(f"PIPELINE FAILED [{model_config.get('slug')}]: {exc}")
            all_results.append({
                "slug": model_config.get("slug"),
                "family": model_config.get("family"),
                "quant": model_config.get("quant"),
                "ucra_model_id": model_config.get("ucra_model_id"),
                "status": "BLOCKED_TECHNICAL",
                "error": str(exc),
                "cross_run_aggregate": {},
                "num_runs": 0,
                "elapsed_seconds": 0.0,
            })
            _print_intermediate(all_results)

    # Summary
    summary = {
        "pipeline": "per-model",
        "models": all_results,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    summary_file = OUTPUT_DIR / "per_model_summary.json"
    summary_file.write_text(json.dumps(summary, indent=2))

    # Evidence report
    evidence_dir = EVIDENCE_DIR / "EEL-220"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# EEL-220: Per-Model Benchmark Pipeline Results\n",
        f"**Timestamp:** {summary['timestamp']}\n",
        "**Pipeline:** per-model (each model has its own embed → graph → QREL → eval)\n",
        "",
        "## Results\n",
        "| # | Pipeline | Family | Quant | Recall@10 | NDCG@10 | MRR | Runs | Time | Status |",
        "|---|----------|--------|-------|-----------|---------|-----|------|------|--------|",
    ]
    for i, r in enumerate(all_results, 1):
        agg = r.get("cross_run_aggregate", {})
        if r.get("status") == "BLOCKED_TECHNICAL":
            lines.append(f"| {i} | {r['slug']} | {r.get('family','')} | {r.get('quant','')} | "
                         f"— | — | — | 0 | 0s | BLOCKED_TECHNICAL |")
        else:
            lines.append(
                f"| {i} | {r['model_slug']} | {r.get('family','')} | {r.get('quant','')} | "
                f"{agg['recall@10']:.4f} | {agg['ndcg@10']:.4f} | {agg['mrr']:.4f} | "
                f"{r['num_runs']} | {r['elapsed_seconds']}s | MEASURED |"
            )
    lines.append("")
    (evidence_dir / "per_model_evidence.md").write_text("\n".join(lines))

    logger.info(f"\nSummary written to: {summary_file}")
    logger.info(f"Evidence written to: {evidence_dir / 'per_model_evidence.md'}")

    # Print final comparison
    print("\n" + "=" * 60)
    print("FINAL COMPARISON (per-model pipeline)")
    print("=" * 60)
    for r in all_results:
        if r.get("status") == "BLOCKED_TECHNICAL":
            print(f"  {r['slug']:16s} BLOCKED_TECHNICAL — {r.get('error','')[:60]}")
            continue
        agg = r["cross_run_aggregate"]
        print(f"  {r['model_slug']:16s} Recall@10={agg['recall@10']:.4f}  NDCG@10={agg['ndcg@10']:.4f}  MRR={agg['mrr']:.4f}")
    print("=" * 60)


def _print_intermediate(done: list[dict]) -> None:
    """Print cumulative statistics after each completed pipeline."""
    print("\n" + "-" * 92)
    print(f"INTERMEDIATE RESULTS — {len(done)} pipeline(s) completed")
    print("-" * 92)
    print(f"  {'#':<3}{'Pipeline':<16}{'Quant':<12}{'R@10':>8}{'NDCG@10':>10}{'MRR':>8}{'Runs':>6}  Status")
    for i, r in enumerate(done, 1):
        if r.get("status") == "BLOCKED_TECHNICAL":
            print(f"  {i:<3}{r['slug']:<16}{ (r.get('quant') or ''):<12}{'—':>8}{'—':>10}{'—':>8}{0:>6}  BLOCKED_TECHNICAL")
            continue
        a = r["cross_run_aggregate"]
        print(f"  {i:<3}{r['model_slug']:<16}{ (r.get('quant') or ''):<12}"
              f"{a['recall@10']:>8.4f}{a['ndcg@10']:>10.4f}{a['mrr']:>8.4f}{r['num_runs']:>6}  MEASURED")
    print("-" * 92)
    remaining = len(PIPELINE_MATRIX) - len(done)
    if remaining > 0:
        print(f"  {remaining} pipeline(s) remaining")
    # detached runs (setsid) buffer stdout; flush so each block lands live
    import sys as _sys
    _sys.stdout.flush()


if __name__ == "__main__":
    import argparse
    import asyncio

    ap = argparse.ArgumentParser(description="EEL-220 per-model/per-quantization benchmark")
    ap.add_argument("--matrix", action="store_true", help="run all 6 pipelines (default)")
    ap.add_argument("--only", action="append", default=[], metavar="SLUG",
                    help="run only the given slug (repeatable)")
    args = ap.parse_args()

    if args.only:
        chosen = [m for m in PIPELINE_MATRIX if m["slug"] in set(args.only)]
        unknown = set(args.only) - {m["slug"] for m in chosen}
        if unknown:
            raise SystemExit(f"unknown slug(s): {sorted(unknown)}; "
                             f"valid: {[m['slug'] for m in PIPELINE_MATRIX]}")
        asyncio.run(main(chosen))
    else:
        asyncio.run(main())
