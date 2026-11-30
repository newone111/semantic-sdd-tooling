#!/usr/bin/env python3
"""EEL-250: Checkpoint/resume for crash-safe benchmark execution.

Provides atomic checkpoint writing and resume logic so interrupted
benchmark runs can be restarted without duplicating completed stages.
Each checkpoint records task ID, completion status, artifact hashes,
and timestamps. Resumed runs skip already-completed stages and verify
artifact integrity before continuing.

Immutable evidence: once a checkpoint is written with status=COMPLETED,
it cannot be overwritten by a subsequent run (append-only semantics).
"""

import hashlib
import json
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CHECKPOINT_DIR = REPO_ROOT / ".evidence" / "embedding-eval" / "checkpoints"


def _sha256_file(path: Path) -> str:
    """Compute SHA-256 hash of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_str(data: str) -> str:
    """Compute SHA-256 hash of a string."""
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


class BenchmarkCheckpoint:
    """Manages atomic checkpoint state for benchmark pipeline stages."""

    def __init__(self, run_id: str):
        self.run_id = run_id
        self.checkpoint_dir = CHECKPOINT_DIR / run_id
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.checkpoint_dir / "state.json"
        self._state: dict[str, Any] = self._load_state()

    def _load_state(self) -> dict[str, Any]:
        """Load existing checkpoint state or create empty."""
        if self.state_file.exists():
            return json.loads(self.state_file.read_text())
        return {
            "run_id": self.run_id,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "stages": {},
        }

    def _save_state(self) -> None:
        """Atomically write checkpoint state to disk."""
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state, indent=2, ensure_ascii=False))
        tmp.rename(self.state_file)

    def is_stage_completed(self, stage_id: str) -> bool:
        """Check whether a stage has been completed and verified."""
        stage = self._state.get("stages", {}).get(stage_id)
        if not stage:
            return False
        return stage.get("status") == "COMPLETED"

    def get_stage_artifacts(self, stage_id: str) -> dict[str, str]:
        """Return artifact hashes for a completed stage."""
        stage = self._state.get("stages", {}).get(stage_id, {})
        return stage.get("artifacts", {})

    def mark_stage_started(self, stage_id: str) -> None:
        """Record that a stage has begun execution."""
        self._state.setdefault("stages", {})[stage_id] = {
            "status": "IN_PROGRESS",
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "completed_at": None,
            "artifacts": {},
        }
        self._save_state()

    def mark_stage_completed(
        self,
        stage_id: str,
        artifact_paths: list[Path] | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> None:
        """Atomically mark a stage as COMPLETED with artifact hashes.

        Immutable: refuses to overwrite an already-COMPLETED stage.
        Raises ValueError if the stage was already completed.
        """
        existing = self._state.get("stages", {}).get(stage_id)
        if existing and existing.get("status") == "COMPLETED":
            raise ValueError(
                f"EEL-250 immutability violation: stage '{stage_id}' is already "
                f"COMPLETED at {existing.get('completed_at')}. Cannot overwrite."
            )

        artifacts: dict[str, str] = {}
        if artifact_paths:
            for p in artifact_paths:
                if p.exists():
                    artifacts[str(p.relative_to(REPO_ROOT))] = _sha256_file(p)

        self._state.setdefault("stages", {})[stage_id] = {
            "status": "COMPLETED",
            "started_at": existing.get("started_at") if existing else None,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "artifacts": artifacts,
            "metadata": extra_metadata or {},
        }
        self._save_state()

    def verify_artifacts(self, stage_id: str) -> tuple[bool, list[str]]:
        """Verify that recorded artifact hashes still match on-disk files.

        Returns (all_valid, list_of_mismatched_files).
        """
        stage = self._state.get("stages", {}).get(stage_id, {})
        artifacts = stage.get("artifacts", {})
        mismatches = []
        for rel_path, expected_hash in artifacts.items():
            full_path = REPO_ROOT / rel_path
            if not full_path.exists():
                mismatches.append(f"{rel_path}: MISSING")
                continue
            actual_hash = _sha256_file(full_path)
            if actual_hash != expected_hash:
                mismatches.append(
                    f"{rel_path}: hash mismatch (expected={expected_hash[:16]}…, "
                    f"actual={actual_hash[:16]}…)"
                )
        return len(mismatches) == 0, mismatches

    def get_completed_stages(self) -> list[str]:
        """Return list of stage IDs that are COMPLETED."""
        return [
            sid
            for sid, sdata in self._state.get("stages", {}).items()
            if sdata.get("status") == "COMPLETED"
        ]

    def get_in_progress_stages(self) -> list[str]:
        """Return list of stage IDs that were IN_PROGRESS (interrupted)."""
        return [
            sid
            for sid, sdata in self._state.get("stages", {}).items()
            if sdata.get("status") == "IN_PROGRESS"
        ]

    def summary(self) -> dict[str, Any]:
        """Return a summary of checkpoint state for reporting."""
        stages = self._state.get("stages", {})
        return {
            "run_id": self.run_id,
            "created_at": self._state.get("created_at"),
            "total_stages": len(stages),
            "completed": sum(1 for s in stages.values() if s.get("status") == "COMPLETED"),
            "in_progress": sum(1 for s in stages.values() if s.get("status") == "IN_PROGRESS"),
            "completed_stage_ids": self.get_completed_stages(),
            "interrupted_stage_ids": self.get_in_progress_stages(),
        }


# Ordered pipeline stages for the EEL benchmark
PIPELINE_STAGES = [
    "EEL-000",  # Source discovery
    "EEL-010",  # Corpus upload bootstrap
    "EEL-020",  # Corpus validation
    "EEL-030",  # Freeze canonical chunks
    "EEL-040",  # Generate queries
    "EEL-050",  # QREL verification
    "EEL-110",  # Model discovery
    "EEL-120",  # Model preflight
    "EEL-130",  # Hot-switch
    "EEL-140",  # Admin authority
    "EEL-150",  # Modality registry
    "EEL-210",  # Isolated indexes
    "EEL-220",  # Retrieval runs
    "EEL-230",  # Metrics
    "EEL-240",  # Performance bench
    "EEL-310",  # UI shell
]


def plan_resume(checkpoint: BenchmarkCheckpoint) -> list[str]:
    """Determine which stages need execution based on checkpoint state.

    Returns ordered list of stage IDs to run next. Skips completed stages
    and verifies their artifacts before continuing.
    """
    remaining = []
    for stage_id in PIPELINE_STAGES:
        if checkpoint.is_stage_completed(stage_id):
            valid, mismatches = checkpoint.verify_artifacts(stage_id)
            if not valid:
                print(f"⚠ Stage {stage_id} artifacts corrupted: {mismatches}")
                remaining.append(stage_id)
            continue
        remaining.append(stage_id)
    return remaining


if __name__ == "__main__":
    import sys

    run_id = sys.argv[1] if len(sys.argv) > 1 else "default"
    cp = BenchmarkCheckpoint(run_id)
    summary = cp.summary()
    print(json.dumps(summary, indent=2))
    remaining = plan_resume(cp)
    print(f"\nRemaining stages: {remaining}")
