#!/usr/bin/env python3
"""EEL-030: Freeze canonical chunks from existing Docling/ingestor output.

Reads validated corpus files from data/embedding-eval/corpus/incoming/,
computes content-addressed canonical chunk IDs (reproducible without
re-ingestion), and writes corpus_manifest.json to
data/embedding-eval/corpus/manifests/.

Canonical chunk ID scheme (offline, generation-independent):
    sha256(doc_sha256:chunk_index:normalized_chunk_text)[:16]

This mirrors the ingestor's chunk_text() logic but decouples from
generation_id so that evaluation runs are reproducible across time.
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

# Repository root (scripts/embedding_eval/ is two levels deep)
REPO_ROOT = Path(__file__).resolve().parent.parent.parent

INCOMING_DIR = REPO_ROOT / "data" / "embedding-eval" / "corpus" / "incoming"
MANIFEST_DIR = REPO_ROOT / "data" / "embedding-eval" / "corpus" / "manifests"
EVIDENCE_DIR = REPO_ROOT / ".evidence" / "embedding-eval" / "EEL-030"

# Chunking parameters matching ingestor defaults
CHUNK_SIZE = 512
CHUNK_OVERLAP = 50

# Extraction config baked into corpus_id for reproducibility
EXTRACTION_CONFIG = {
    "chunk_size": CHUNK_SIZE,
    "chunk_overlap": CHUNK_OVERLAP,
    "normalization": "hebrew_normalize",
    "chunker": "ingestor.chunk_text",
}

CHUNK_SCHEMA_VERSION = "1.0.0"


def normalize_hebrew(text: str) -> str:
    """Lightweight Hebrew normalization mirroring app.utils.hebrew_normalize.

    We import the real function if available; otherwise fall back to a
    minimal NFC + whitespace collapse so the script remains runnable
    outside the memory-engine virtualenv.
    """
    try:
        sys.path.insert(0, str(REPO_ROOT / "memory-engine"))
        from app.utils.hebrew_normalize import normalize_hebrew as _real  # type: ignore[import-untyped]
        return _real(text)
    except Exception:
        import unicodedata
        text = unicodedata.normalize("NFC", text)
        # Collapse whitespace, strip
        return " ".join(text.split())


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE,
               chunk_overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Exact copy of ingestor.chunk_text for offline reproducibility."""
    if not text or len(text) <= chunk_size:
        return [text] if text else []

    chunks = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + chunk_size, n)
        if end < n:
            window = text[start:end]
            for sep in ["\n\n", "\n", ". ", "! ", "? ", " "]:
                idx = window.rfind(sep)
                if idx > chunk_size * 0.5:
                    end = start + idx + len(sep)
                    break
        chunks.append(text[start:end])
        start = max(end - chunk_overlap, start + (chunk_size - chunk_overlap))
    return chunks


def _docling_extract(filepath: Path, mime_type: str) -> str | None:
    """Extract text via hebrew-docling container using docker exec fallback.

    The hebrew-docling container exposes port 8001 internally but has no
    host port mapping, so direct HTTP from the host fails. We first try
    localhost:8001 (in case a port mapping exists), then fall back to
    docker exec with a curl inside the container.

    Returns extracted text on success, None on failure.
    """
    import base64

    file_bytes = filepath.read_bytes()
    b64_data = base64.b64encode(file_bytes).decode("ascii")

    # Strategy 1: direct HTTP (works if host port mapping exists)
    try:
        import httpx
        resp = httpx.post(
            "http://localhost:8001/extract",
            files={"file": (filepath.name, file_bytes, mime_type)},
            data={"clean": "true", "post_process": "true", "normalize_numbers": "true"},
            timeout=120.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("markdown") or data.get("raw_text") or ""
    except Exception as e:
        print(f"  [INFO] docling direct HTTP unavailable for {filepath.name}: {e}")

    # Strategy 2: docker exec with base64-encoded file payload
    try:
        script = (
            f'echo "{b64_data}" | base64 -d > /tmp/_eel_input && '
            f'curl -s -X POST http://localhost:8001/extract '
            f'-F "file=@/tmp/_eel_input;type={mime_type}" '
            f'-F "clean=true" -F "post_process=true" -F "normalize_numbers=true" && '
            f'rm -f /tmp/_eel_input'
        )
        result = subprocess.run(
            ["docker", "exec", "hebrew-docling", "bash", "-c", script],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode == 0 and result.stdout.strip():
            data = json.loads(result.stdout)
            return data.get("markdown") or data.get("raw_text") or ""
    except Exception as e:
        print(f"  [WARN] docling docker-exec failed for {filepath.name}: {e}")

    return None


def extract_text_from_file(filepath: Path) -> tuple[str, str, str]:
    """Extract text from a corpus file. Returns (text, source_format, parse_status).

    Supports .txt and .md directly. For PDF/DOCX/XLSX we attempt docling
    extraction if the service is reachable; otherwise mark as 'skipped'.
    """
    suffix = filepath.suffix.lower()

    if suffix in (".txt", ".md"):
        try:
            text = filepath.read_text(encoding="utf-8")
            return text, suffix.lstrip("."), "ok"
        except UnicodeDecodeError:
            text = filepath.read_text(encoding="latin-1")
            return text, suffix.lstrip("."), "ok"

    if suffix == ".pdf":
        text = _docling_extract(filepath, "application/pdf")
        if text is not None:
            return text, "pdf", "ok" if text.strip() else "empty_extraction"
        return "", "pdf", "docling_unavailable"

    if suffix in (".docx", ".xlsx"):
        mime = (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            if suffix == ".docx"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        text = _docling_extract(filepath, mime)
        if text is not None:
            return text, suffix.lstrip("."), "ok" if text.strip() else "empty_extraction"
        return "", suffix.lstrip("."), "docling_unavailable"

    return "", suffix.lstrip("."), "unsupported_format"


def compute_doc_hash(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()


def compute_canonical_chunk_id(doc_sha256: str, chunk_index: int,
                                normalized_text: str) -> str:
    """Content-addressed chunk ID, independent of generation_id."""
    payload = f"{doc_sha256}:{chunk_index}:{normalized_text}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def count_pdf_pages(filepath: Path) -> int:
    """Best-effort page count for PDFs."""
    try:
        raw = filepath.read_bytes()
        # Count /Type /Page entries (rough but dependency-free)
        return raw.count(b"/Type /Page") - raw.count(b"/Type /Pages")
    except Exception:
        return 0


def main():
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

    if not INCOMING_DIR.exists():
        print(f"ERROR: incoming dir not found: {INCOMING_DIR}")
        sys.exit(1)

    # Collect validated corpus files (exclude non-document artifacts)
    SKIP_FILES = {"UPLOAD_INSTRUCTIONS.txt"}
    corpus_files = sorted([
        f for f in INCOMING_DIR.iterdir()
        if f.is_file() and f.name not in SKIP_FILES
    ])

    if not corpus_files:
        print("ERROR: no corpus files found in incoming/")
        sys.exit(1)

    print(f"EEL-030: Freezing {len(corpus_files)} corpus documents...")

    documents = []
    doc_hashes_sorted = []
    evidence_log = []

    for filepath in corpus_files:
        print(f"  Processing: {filepath.name}")
        raw_bytes = filepath.read_bytes()
        doc_sha256 = compute_doc_hash(raw_bytes)

        text, source_format, parse_status = extract_text_from_file(filepath)

        # Normalize and chunk
        normalized = normalize_hebrew(text) if text else ""
        chunks = chunk_text(normalized) if normalized else []

        # Compute canonical chunk IDs
        chunk_ids = []
        for i, chunk_txt in enumerate(chunks):
            cid = compute_canonical_chunk_id(doc_sha256, i, chunk_txt)
            chunk_ids.append(cid)

        pages = count_pdf_pages(filepath) if filepath.suffix.lower() == ".pdf" else 0

        doc_entry = {
            "doc_id": hashlib.sha256(filepath.name.encode()).hexdigest()[:16],
            "filename": filepath.name,
            "sha256": doc_sha256,
            "source_format": source_format,
            "pages": pages,
            "parse_status": parse_status,
            "canonical_chunk_count": len(chunks),
            "canonical_chunk_ids": chunk_ids,
        }
        documents.append(doc_entry)
        doc_hashes_sorted.append(doc_sha256)

        evidence_log.append(
            f"{filepath.name} | sha256={doc_sha256[:12]} | "
            f"chunks={len(chunks)} | status={parse_status}"
        )

    # Sort documents by sha256 for deterministic corpus_id
    documents.sort(key=lambda d: d["sha256"])
    doc_hashes_sorted.sort()

    # Corpus ID = sha256(sorted doc hashes + extraction config)
    corpus_id_payload = "|".join(doc_hashes_sorted) + "|" + json.dumps(
        EXTRACTION_CONFIG, sort_keys=True, separators=(",", ":")
    )
    corpus_id = hashlib.sha256(corpus_id_payload.encode()).hexdigest()

    # URAG-410: the SPEC predicate names top-level `chunks[]` and `models[]` arrays
    # alongside `documents`. They were never emitted, so the manifest could not be
    # reconciled against the real chunk set or the approved GGUF artifacts without
    # re-deriving them downstream. Chunk ids are canonical (content-addressed) and are
    # NOT recomputed here if a frozen chunks.jsonl already supplies them.
    chunk_records: list[dict] = []
    chunks_file = MANIFEST_DIR / "chunks.jsonl"
    if chunks_file.is_file():
        seen: set[str] = set()
        with chunks_file.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                cid = rec.get("chunk_id")
                if cid and cid not in seen:
                    seen.add(cid)
                    chunk_records.append(rec)
        chunk_records.sort(key=lambda r: (r.get("doc_id", ""), r.get("chunk_index", 0)))

    models: list[dict] = []
    models_file = REPO_ROOT / "data" / "embedding-eval" / "model-manifests" / "discovered_models.json"
    if models_file.is_file():
        discovered = json.loads(models_file.read_text(encoding="utf-8"))
        models = list(discovered.get("files_found") or [])

    manifest = {
        "corpus_id": corpus_id,
        "chunk_schema_version": CHUNK_SCHEMA_VERSION,
        "extraction_config": EXTRACTION_CONFIG,
        "document_count": len(documents),
        "total_chunks": sum(d["canonical_chunk_count"] for d in documents),
        "documents": documents,
        "chunks": chunk_records,
        "models": models,
    }

    manifest_path = MANIFEST_DIR / "corpus_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(f"\nManifest written: {manifest_path}")
    print(f"Corpus ID: {corpus_id}")
    print(f"Documents: {len(documents)}, Total chunks: {manifest['total_chunks']}")

    # Write evidence
    evidence_lines = [
        "# EEL-030: Freeze Canonical Chunks — Evidence Log",
        f"# Generated: {__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()}",
        f"# Corpus ID: {corpus_id}",
        f"# Documents: {len(documents)}",
        f"# Total chunks: {manifest['total_chunks']}",
        f"# Chunk schema version: {CHUNK_SCHEMA_VERSION}",
        f"# Extraction config: {json.dumps(EXTRACTION_CONFIG, sort_keys=True)}",
        "",
        "## Document Summary",
    ] + evidence_log + [
        "",
        "## Canonical Chunk ID Scheme",
        "sha256(doc_sha256:chunk_index:normalized_chunk_text)[:16]",
        "",
        "## Notes",
        "- Chunk IDs are content-addressed and generation-independent.",
        "- Mirrors ingestor.chunk_text() with default chunk_size=512, overlap=50.",
        "- Documents sorted by sha256 for deterministic corpus_id computation.",
        "- PDF page counts are best-effort (dependency-free /Type /Page counting).",
    ]

    evidence_path = EVIDENCE_DIR / "freeze_evidence.md"
    evidence_path.write_text("\n".join(evidence_lines), encoding="utf-8")
    print(f"Evidence written: {evidence_path}")


if __name__ == "__main__":
    main()
