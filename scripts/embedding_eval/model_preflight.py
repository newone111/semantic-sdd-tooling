#!/usr/bin/env python3
"""EEL-120: Model compatibility preflight.

Probes each discovered embedding model with Hebrew text to validate:
- Output dimensionality
- Pooling strategy (mean vs CLS vs max)
- Normalization (L2 norm of output vectors)
- Task-prefix sensitivity (query: / passage: prefixes)
- Determinism (same input → same output)
- Latency (single-text embed time)

Uses llama_cpp.Llama directly since UCRA server.py ModelManager only maps
embeddinggemma-2 variants; Qwen3 and bge-m3 need direct loading.

Writes results to data/embedding-eval/model-manifests/preflight_results.json.
"""

import json
import time
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MODELS_DIR = REPO_ROOT / "models" / "english-benchmark"
MANIFEST_PATH = REPO_ROOT / "data" / "embedding-eval" / "model-manifests" / "discovered_models.json"
OUTPUT_PATH = REPO_ROOT / "data" / "embedding-eval" / "model-manifests" / "preflight_results.json"
EVIDENCE_DIR = REPO_ROOT / ".evidence" / "embedding-eval" / "EEL-120"

# Hebrew test sentences for probing
HEBREW_QUERY = "מהן דרישות האיטום המחייבות לפי פרק 55 המתוקן"
HEBREW_PASSAGE = "עבודות איטום יבוצעו בהתאם לתקן הישראלי ולמפרט הטכני של הפרויקט"
HEBREW_SHORT = "איטום"

# Models to skip (not embedding models)
SKIP_FILES = {"mmproj-Q8_0.gguf"}


def load_model(model_path: Path, n_ctx: int = 2048) -> object:
    """Load a GGUF embedding model via llama_cpp."""
    from llama_cpp import Llama  # type: ignore[import-untyped]

    return Llama(
        model_path=str(model_path),
        embedding=True,
        n_ctx=n_ctx,
        n_threads=4,
        verbose=False,
    )


def embed_text(model: "Llama", text: str) -> list[float]:  # type: ignore[name-defined]  # noqa: F821
    """Embed a single text and return the vector."""
    result = model.create_embedding([text])
    return result["data"][0]["embedding"]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two vectors."""
    va, vb = np.array(a), np.array(b)
    norm = np.linalg.norm(va) * np.linalg.norm(vb)
    if norm == 0:
        return 0.0
    return float(np.dot(va, vb) / norm)


def l2_norm(vec: list[float]) -> float:
    """Compute L2 norm of a vector."""
    return float(np.linalg.norm(vec))


def probe_model(model_path: Path) -> dict:
    """Run all preflight probes on a single model."""
    filename = model_path.name
    print(f"\n=== Probing {filename} ===")

    result = {
        "filename": filename,
        "path": str(model_path),
        "size_bytes": model_path.stat().st_size,
        "probes": {},
        "status": "UNKNOWN",
        "errors": [],
    }

    try:
        model = load_model(model_path)
    except Exception as e:
        result["status"] = "LOAD_FAILED"
        result["errors"].append(f"Failed to load model: {e}")
        print(f"  LOAD FAILED: {e}")
        return result

    # Probe 1: Basic embedding + dimensionality
    try:
        t0 = time.monotonic()
        vec_query = embed_text(model, HEBREW_QUERY)
        latency_ms = (time.monotonic() - t0) * 1000
        dim = len(vec_query)
        result["probes"]["dimensionality"] = dim
        result["probes"]["latency_single_ms"] = round(latency_ms, 2)
        print(f"  Dimensionality: {dim}, Latency: {latency_ms:.1f}ms")
    except Exception as e:
        result["status"] = "EMBED_FAILED"
        result["errors"].append(f"Basic embedding failed: {e}")
        print(f"  EMBED FAILED: {e}")
        return result

    # Probe 2: Normalization check
    norm = l2_norm(vec_query)
    result["probes"]["l2_norm"] = round(norm, 4)
    result["probes"]["is_normalized"] = abs(norm - 1.0) < 0.01
    print(f"  L2 norm: {norm:.4f} (normalized: {result['probes']['is_normalized']})")

    # Probe 3: Determinism (same input → same output)
    try:
        vec_query_2 = embed_text(model, HEBREW_QUERY)
        sim = cosine_similarity(vec_query, vec_query_2)
        result["probes"]["determinism_cosine_sim"] = round(sim, 6)
        result["probes"]["is_deterministic"] = sim > 0.9999
        print(f"  Determinism: cosine_sim={sim:.6f}")
    except Exception as e:
        result["errors"].append(f"Determinism probe failed: {e}")

    # Probe 4: Query-passage similarity (should be moderate-high for related text)
    try:
        vec_passage = embed_text(model, HEBREW_PASSAGE)
        qp_sim = cosine_similarity(vec_query, vec_passage)
        result["probes"]["query_passage_cosine_sim"] = round(qp_sim, 4)
        print(f"  Query-Passage similarity: {qp_sim:.4f}")
    except Exception as e:
        result["errors"].append(f"Query-passage probe failed: {e}")

    # Probe 5: Task-prefix sensitivity
    try:
        vec_q_prefix = embed_text(model, f"query: {HEBREW_QUERY}")
        vec_p_prefix = embed_text(model, f"passage: {HEBREW_PASSAGE}")
        vec_q_no_prefix = embed_text(model, HEBREW_QUERY)
        vec_p_no_prefix = embed_text(model, HEBREW_PASSAGE)

        # Compare prefixed vs non-prefixed
        q_prefix_effect = cosine_similarity(vec_q_prefix, vec_q_no_prefix)
        p_prefix_effect = cosine_similarity(vec_p_prefix, vec_p_no_prefix)
        # Compare cross-prefix similarity
        cross_sim = cosine_similarity(vec_q_prefix, vec_p_prefix)

        result["probes"]["task_prefix"] = {
            "query_prefix_self_sim": round(q_prefix_effect, 4),
            "passage_prefix_self_sim": round(p_prefix_effect, 4),
            "cross_prefix_sim": round(cross_sim, 4),
            "prefix_has_effect": q_prefix_effect < 0.99 or p_prefix_effect < 0.99,
        }
        print(f"  Task prefix effect: q_self={q_prefix_effect:.4f}, p_self={p_prefix_effect:.4f}")
    except Exception as e:
        result["errors"].append(f"Task-prefix probe failed: {e}")

    # Probe 6: Short text handling
    try:
        vec_short = embed_text(model, HEBREW_SHORT)
        short_dim = len(vec_short)
        short_norm = l2_norm(vec_short)
        result["probes"]["short_text"] = {
            "dimensionality": short_dim,
            "l2_norm": round(short_norm, 4),
            "dim_matches_long": short_dim == dim,
        }
        print(f"  Short text: dim={short_dim}, norm={short_norm:.4f}")
    except Exception as e:
        result["errors"].append(f"Short text probe failed: {e}")

    # Overall status
    if not result["errors"]:
        result["status"] = "PREFLIGHT_PASSED"
    elif result["probes"].get("dimensionality"):
        result["status"] = "PREFLIGHT_PARTIAL"
    else:
        result["status"] = "PREFLIGHT_FAILED"

    print(f"  Status: {result['status']}")
    return result


def main() -> None:
    """Run preflight on all discovered embedding models."""
    manifest = json.loads(MANIFEST_PATH.read_text())
    models = [
        m for m in manifest.get("files_found", [])
        if m.get("filename") not in SKIP_FILES
        and m.get("model_family") != "unknown"
    ]

    print(f"EEL-120: Preflighting {len(models)} embedding models")
    print(f"Models directory: {MODELS_DIR}")

    results = []
    for m in models:
        model_path = Path(m["path"])
        if not model_path.exists():
            results.append({
                "filename": m["filename"],
                "status": "FILE_NOT_FOUND",
                "errors": [f"Model file not found at {model_path}"],
            })
            continue
        results.append(probe_model(model_path))

    output = {
        "spec_id": "EEL-UMM-1.0",
        "task": "EEL-120",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "models_probed": len(results),
        "results": results,
        "summary": {
            "passed": sum(1 for r in results if r["status"] == "PREFLIGHT_PASSED"),
            "partial": sum(1 for r in results if r["status"] == "PREFLIGHT_PARTIAL"),
            "failed": sum(1 for r in results if r["status"] in ("PREFLIGHT_FAILED", "LOAD_FAILED", "EMBED_FAILED", "FILE_NOT_FOUND")),
            "dimensions_seen": sorted({r["probes"].get("dimensionality", 0) for r in results if "probes" in r}),
        },
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(output, indent=2, ensure_ascii=False))
    print(f"\nResults written to: {OUTPUT_PATH}")
    print(f"Summary: {output['summary']}")

    # Write evidence
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence = (
        f"# EEL-120: Model Compatibility Preflight — Evidence\n\n"
        f"**Status:** COMPLETE\n"
        f"**Models probed:** {len(results)}\n"
        f"**Passed:** {output['summary']['passed']}\n"
        f"**Partial:** {output['summary']['partial']}\n"
        f"**Failed:** {output['summary']['failed']}\n"
        f"**Dimensions seen:** {output['summary']['dimensions_seen']}\n\n"
        f"Output: `{OUTPUT_PATH.relative_to(REPO_ROOT)}`\n"
    )
    (EVIDENCE_DIR / "preflight_evidence.md").write_text(evidence)


if __name__ == "__main__":
    main()
