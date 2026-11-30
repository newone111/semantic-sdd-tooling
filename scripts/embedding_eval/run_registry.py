"""URAG-430: Run registry for reproducibly startable evaluation runs.

Every evaluation run (EEL-220 retrieval, EEL-230 metrics, coverage gate) needs a
stable identity that survives the process that started it, so a later step — or a
human reading history — can address the run by id instead of guessing at a
timestamped directory. This module owns that identity:

  start_run(model_slug) -> run_id          create + persist a run record
  list_runs()          -> list[dict]       history, oldest first
  load_run(run_id)     -> dict | None      record, or None for an unknown id
  require_run(run_id)  -> dict             same, but raises RunNotFoundError

An unknown run id is NEVER reported as an empty record. `load_run` returns `None`
and `require_run` raises `RunNotFoundError`; an empty `{}` would be indistinguishable
from a legitimately started run that has produced no results yet, which is exactly
the empty-success failure mode URAG-430 exists to remove.

Records are one JSON file per run: `<results>/<run_id>.json`.
"""

import json
import os
import re
import time
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_RESULTS_DIR = REPO_ROOT / "data" / "embedding-eval" / "results"
# Overridable so tests and throwaway evaluations never write into the real history.
RESULTS_DIR_ENV = "EMBEDDING_EVAL_RESULTS_DIR"

# `<slug>_<UTC basic timestamp>_<8 hex>` — sortable by time, unique even when two
# runs start inside the same second, and checkable by shape without the registry.
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_]+_\d{8}T\d{6}Z_[0-9a-f]{8}$")


class RunNotFoundError(KeyError):
    """Raised when a run id has no persisted record."""

    def __init__(self, run_id: str):
        super().__init__(run_id)
        self.run_id = run_id

    def __str__(self) -> str:  # KeyError would otherwise quote the id
        return f"unknown evaluation run id: {self.run_id}"


def results_dir() -> Path:
    """Directory holding run records; env-overridable for tests and sandboxes."""
    override = os.getenv(RESULTS_DIR_ENV)
    return Path(override) if override else DEFAULT_RESULTS_DIR


def _slugify(model_slug: str) -> str:
    """Filesystem-safe slug component of a run id."""
    slug = re.sub(r"[^A-Za-z0-9]+", "_", model_slug).strip("_")
    if not slug:
        raise ValueError(f"model_slug must contain alphanumerics, got {model_slug!r}")
    return slug


def _record_path(run_id: str) -> Path:
    """Path of a run record. Rejects ids that could escape the results directory."""
    if not RUN_ID_RE.match(run_id):
        raise RunNotFoundError(run_id)
    return results_dir() / f"{run_id}.json"


def start_run(model_slug: str) -> str:
    """Create and persist a run record for `model_slug`; return its run id."""
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    run_id = f"{_slugify(model_slug)}_{stamp}_{uuid.uuid4().hex[:8]}"
    record = {
        "run_id": run_id,
        "model_slug": model_slug,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "status": "started",
    }
    directory = results_dir()
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{run_id}.json").write_text(json.dumps(record, indent=2) + "\n")
    return run_id


def list_runs() -> list[dict]:
    """All persisted run records, oldest first (empty list when none started yet)."""
    directory = results_dir()
    if not directory.is_dir():
        return []
    runs = []
    for path in directory.glob("*.json"):
        record = json.loads(path.read_text())
        if not isinstance(record, dict) or "run_id" not in record:
            continue
        runs.append(record)
    runs.sort(key=lambda record: (record.get("created_at", ""), record["run_id"]))
    return runs


def load_run(run_id: str) -> dict | None:
    """Load one run record; `None` when the id is unknown."""
    try:
        path = _record_path(run_id)
    except RunNotFoundError:
        return None
    if not path.is_file():
        return None
    return json.loads(path.read_text())


def require_run(run_id: str) -> dict:
    """Load one run record; raise `RunNotFoundError` when the id is unknown."""
    record = load_run(run_id)
    if record is None:
        raise RunNotFoundError(run_id)
    return record
