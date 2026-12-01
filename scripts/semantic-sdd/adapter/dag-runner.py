#!/usr/bin/env python3
"""Continuous SDD DAG execution engine (I04 / AT10–AT13, AT17).

Replaces the single-criterion `sddctl run` behaviour with the continuous loop the
SPEC requires (§4.10 T10, §8): after every material result it persists the
outcome, updates the authoritative ledger, invalidates affected evidence,
recalculates dependency eligibility, dispatches eligible work, executes the
required verification and schedules bounded remediation — repeating until no
authorized eligible work remains.

Guarantees exercised by tests:
  AT10  multi-criterion DAG runs to completion in ONE invocation.
  AT11  a failed verification automatically schedules remediation.
  AT12  successful remediation automatically triggers re-verification.
  AT13  a rejected/failed task does not terminate the program.
  AT17  a blocked task does not prevent independent eligible work.

State is the existing durable directory (no new database):
  $SEMANTIC_SDD_STATE_DIR/runs/<runId>/ledger.json
  $SEMANTIC_SDD_STATE_DIR/runs/<runId>/events.jsonl
  $SEMANTIC_SDD_STATE_DIR/runs/<runId>/attempts.json

Exit codes: 0 = all tasks DONE; 1 = non-convergent/blocked tasks remain;
2 = invalid invocation or corrupt state.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import signal
import time
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

# F43-D: bridge error taxonomy for classifying leafi-provider-bridge failures.
try:
    from bridge_errors import classify_bridge_exit, is_retryable  # type: ignore
except ImportError:
    # Allow running from any cwd; adapter/ is on sys.path when invoked via
    # the shell wrapper or with PYTHONPATH set by the harness.
    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location(
        "bridge_errors", str(Path(__file__).resolve().parent / "bridge-errors.py")
    )
    if _spec and _spec.loader:
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)  # type: ignore[attr-defined]
        classify_bridge_exit = _mod.classify_bridge_exit  # type: ignore[attr-defined]
        is_retryable = _mod.is_retryable  # type: ignore[attr-defined]
    else:
        raise SystemExit("FATAL: cannot load bridge-errors.py (F43-D)") from None

TERMINAL_OK = "DONE"
REMEDIATION = "REMEDIATION_REQUIRED"
BLOCKED = "BLOCKED"
NONCONVERGENT = "FAILED_NONCONVERGENT"
UNVERIFIED = "UNVERIFIED"

# Default state root; overridable through SEMANTIC_SDD_STATE_DIR (shared with the
# shell adapters, which use the same value). Resolved from the platform temp dir
# rather than a hard-coded literal so it follows TMPDIR.
DEFAULT_STATE_ROOT = Path(tempfile.gettempdir()) / "semantic-sdd"


def write_dispatch_request(
    state_root: Path,
    run_id: str,
    task_id: str,
    failing_criteria: list[str],
    attempt: int,
    sha: str,
    spec_path: str,
) -> Path:
    """P0 §3: Write a dispatch request file so the Pi extension can launch a
    real implementer/remediation worker. The supervisor must NOT re-run
    failing gates without a worker having been dispatched — that was the
    verification-only loop defect.

    Returns the path to the dispatch request JSON file.
    """
    dispatch_dir = state_root / "dispatch"
    dispatch_dir.mkdir(parents=True, exist_ok=True)
    # Cross-run isolation: mark pending dispatches of OTHER runs as superseded
    # so a new run never acts on (or is confused by) stale task references.
    for df in dispatch_dir.glob("*.json"):
        try:
            req = json.loads(df.read_text())
        except Exception:
            continue
        if req.get("status") == "pending" and req.get("run_id") not in (None, args.run_id):
            req["status"] = "superseded"
            req["superseded_by"] = args.run_id
            df.write_text(json.dumps(req, indent=2))
            print(f"  DISPATCH_SUPERSEDED  {df.stem}  (from {req.get('run_id')})")
    req = {
        "task_id": task_id,
        "run_id": run_id,
        "sha": sha,
        "spec": spec_path,
        "failing_criteria": failing_criteria,
        "attempt": attempt,
        "requested_at": now(),
        "status": "pending",
    }
    out = dispatch_dir / f"{task_id}.json"
    out.write_text(json.dumps(req, indent=2))
    return out

def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class RunState:
    """Durable ledger for one run. Atomic writes, append-only event journal."""

    def __init__(self, run_dir: Path):
        self.dir = run_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.dir / "ledger.json"
        self.events_path = self.dir / "events.jsonl"
        self.attempts_path = self.dir / "attempts.json"
        self.ledger: dict[str, dict] = {}
        self.attempts: dict[str, int] = {}
        self._load()

    def _load(self) -> None:
        if self.ledger_path.exists():
            try:
                self.ledger = json.loads(self.ledger_path.read_text())
            except json.JSONDecodeError as exc:
                raise SystemExit(f"CHECKPOINT_CORRUPT: {self.ledger_path}: {exc}") from exc
        if self.attempts_path.exists():
            try:
                self.attempts = json.loads(self.attempts_path.read_text())
            except json.JSONDecodeError as exc:
                raise SystemExit(f"CHECKPOINT_CORRUPT: {self.attempts_path}: {exc}") from exc

    def _atomic(self, path: Path, payload: object) -> None:
        tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True))
        tmp.replace(path)

    def event(self, kind: str, **fields: object) -> None:
        record = {"at": now(), "kind": kind, **fields}
        with self.events_path.open("a") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")

    def set_state(self, task_id: str, state: str, **fields: object) -> None:
        entry = self.ledger.setdefault(task_id, {})
        entry.update(fields)
        entry["state"] = state
        entry["updated_at"] = now()
        self._atomic(self.ledger_path, self.ledger)
        self.event("state", task=task_id, state=state, **fields)

    def bump_attempt(self, task_id: str) -> int:
        self.attempts[task_id] = self.attempts.get(task_id, 0) + 1
        self._atomic(self.attempts_path, self.attempts)
        return self.attempts[task_id]

    # ── I08: Per-criterion non-convergence tracking (§5.1.3 req 4) ───────
    # Track repair attempts per (task, criterion) pair. A changed root cause
    # (different failing criteria set or different bridge error category)
    # resets the budget for that criterion.
    _criterion_attempts_path: Path | None = None
    _criterion_attempts: dict[str, dict] = {}  # {task_id: {criterion: {"count": N, "root_cause": str}}}

    def _load_criterion_attempts(self) -> None:
        if self._criterion_attempts_path is None:
            self._criterion_attempts_path = self.dir / "criterion-attempts.json"
        if self._criterion_attempts_path.exists():
            try:
                self._criterion_attempts = json.loads(self._criterion_attempts_path.read_text())
            except json.JSONDecodeError:
                self._criterion_attempts = {}

    def get_criterion_attempt(self, task_id: str, criterion: str) -> int:
        """Return the current repair attempt count for a specific criterion."""
        self._load_criterion_attempts()
        return self._criterion_attempts.get(task_id, {}).get(criterion, {}).get("count", 0)

    def bump_criterion_attempt(self, task_id: str, criterion: str, root_cause: str) -> int:
        """Increment attempt count for a criterion; reset if root cause changed.

        Returns the new attempt count after increment.
        """
        self._load_criterion_attempts()
        task_entry = self._criterion_attempts.setdefault(task_id, {})
        crit_entry = task_entry.get(criterion, {"count": 0, "root_cause": ""})
        if crit_entry.get("root_cause") != root_cause:
            # Root cause changed → reset budget (SPEC §5.1.3 req 4).
            crit_entry = {"count": 0, "root_cause": root_cause}
        crit_entry["count"] = crit_entry.get("count", 0) + 1
        task_entry[criterion] = crit_entry
        self._criterion_attempts[task_id] = task_entry
        if self._criterion_attempts_path is None:
            self._criterion_attempts_path = self.dir / "criterion-attempts.json"
        self._atomic(self._criterion_attempts_path, self._criterion_attempts)
        return crit_entry["count"]


def run_cmd(argv: list[str], env: dict[str, str]) -> tuple[int, str]:
    proc = subprocess.run(argv, capture_output=True, text=True, env=env)
    merged = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, merged


def classify_bridge_failure(returncode: int, output: str) -> dict:
    """F43-D: map a bridge-related exit code to an SDD error category.

    Returns a dict suitable for merging into ledger state fields so the
    supervisor audit log records the classified reason alongside the task
    outcome. ``retryable`` drives whether the DAG runner should schedule
    remediation vs. terminal-fail.
    """
    category, retryable = classify_bridge_exit(returncode)
    return {
        "bridge_error_category": category,
        "bridge_exit_code": returncode,
        "bridge_retryable": retryable,
        "bridge_output_tail": (output or "").strip()[-600:],
    }


def evaluate_task(
    task: dict,
    manifest: dict,
    sdd_root: Path,
    env: dict[str, str],
    sha: str,
) -> tuple[bool, list[dict]]:
    """Execute every registered criterion for a task. All must pass."""
    results: list[dict] = []
    criteria = [c["id"] for c in task.get("checks", [])]
    unregistered = [c for c in criteria if c not in manifest.get("gates", {})]
    for c in unregistered:
        results.append({"criterion": c, "ok": False, "reason": "UNREGISTERED_CRITERION"})
    registered = [c for c in criteria if c in manifest.get("gates", {})]
    if registered:
        # Perf items 2+3: ONE gate-runner process executes the whole batch
        # concurrently (persistent manifest load, ThreadPool workers), with
        # identical GATE_PASS/GATE_FAIL semantics and evidence binding.
        code, output = run_cmd(
            [
                "python3",
                str(sdd_root / "adapter" / "gate-runner.py"),
                "--manifest",
                str(manifest["__path__"]),
                "--sha",
                sha,
                "--criteria",
                ",".join(registered),
                "--sdd-root",
                str(sdd_root),
            ],
            env,
        )
        parsed = None
        for line in output.splitlines():
            if line.startswith("GATE_RUNNER_SUMMARY:"):
                try:
                    parsed = json.loads(line[len("GATE_RUNNER_SUMMARY:"):])
                except json.JSONDecodeError:
                    parsed = None
        if parsed is not None:
            results.extend(parsed["results"])
        else:
            # Fallback (AC-P3.4): runner unusable -> legacy per-criterion path.
            for criterion in registered:
                ccode, coutput = run_cmd(
                    [
                        "bash",
                        str(sdd_root / "adapter" / "gate-manifest.sh"),
                        "execute",
                        "--manifest",
                        str(manifest["__path__"]),
                        "--criterion",
                        criterion,
                        "--sha",
                        sha,
                    ],
                    env,
                )
                results.append({"criterion": criterion, "ok": ccode == 0, "output": coutput.strip()[-600:]})
    results.sort(key=lambda r: r["criterion"])
    return all(r["ok"] for r in results), results


def eligible(tasks: list[dict], ledger: dict[str, dict]) -> list[dict]:
    """Tasks whose dependencies are all terminal-ok and which are not yet settled."""
    done = {tid for tid, e in ledger.items() if e.get("state") == TERMINAL_OK}
    out = []
    for task in tasks:
        tid = task["id"]
        state = ledger.get(tid, {}).get("state")
        # P0 §3: REMEDIATION_REQUIRED tasks are excluded from eligibility
        # until a worker clears them. Without this, the supervisor re-runs
        # failing gates every iteration (the verification-only loop defect).
        if state in (TERMINAL_OK, BLOCKED, NONCONVERGENT, REMEDIATION):
            continue
        if all(dep in done for dep in task.get("deps", [])):
            out.append(task)
    return out


# ── Mandatory runtime acceptance obligations (§5.1.3 completion predicates) ───
# These obligation IDs must have corresponding evidence in
# evidence/runtime-acceptance/INDEX.json before the DAG runner may declare
# VERIFIED_COMPLETE. This is the mechanical fix for the premature termination
# root cause: previously the runner exited when all tasks reached DONE,
# without verifying that runtime acceptance tests had been executed.
MANDATORY_OBLIGATION_IDS = ["AT01", "AT02", "I04", "F45"]


def check_mandatory_obligations(state_root: Path) -> tuple[bool, list[str], str]:
    """Check whether all mandatory runtime acceptance obligations have evidence.

    Returns (satisfied, missing_ids, reason). If satisfied is True, missing_ids
    is empty and reason is "OK". Otherwise missing_ids lists which obligations
    lack evidence and reason explains why.
    """
    index_path = state_root / "evidence" / "runtime-acceptance" / "INDEX.json"
    if not index_path.exists():
        return False, list(MANDATORY_OBLIGATION_IDS), f"Runtime acceptance INDEX not found at {index_path}"
    try:
        index = json.loads(index_path.read_text())
    except json.JSONDecodeError as exc:
        return False, list(MANDATORY_OBLIGATION_IDS), f"Runtime acceptance INDEX is malformed: {exc}"
    artifacts = index.get("artifacts", []) if isinstance(index, dict) else []
    covered: set[str] = set()
    for entry in artifacts:
        if not isinstance(entry, dict):
            continue
        name = entry.get("artifact", "") or ""
        desc = entry.get("description", "") or ""
        for oid in MANDATORY_OBLIGATION_IDS:
            if name.startswith(oid) or oid in desc:
                covered.add(oid)
    missing = [oid for oid in MANDATORY_OBLIGATION_IDS if oid not in covered]
    if missing:
        return False, missing, f"Mandatory runtime acceptance obligations lack evidence: {', '.join(missing)}"

    # Content-level verdict validation: reject artifacts whose verdict is a
    # non-passing placeholder (SATISFIED_BY_DESIGN, NOT_EXECUTED). These were
    # previously accepted because only filename/description matching was checked.
    REJECTED_VERDICTS = {"SATISFIED_BY_DESIGN", "NOT_EXECUTED"}
    rejected: list[str] = []
    for entry in artifacts:
        if not isinstance(entry, dict):
            continue
        name = entry.get("artifact", "") or ""
        desc = entry.get("description", "") or ""
        matches_mandatory = any(
            name.startswith(oid) or oid in desc for oid in MANDATORY_OBLIGATION_IDS
        )
        if not matches_mandatory:
            continue

        # Check verdict field in the artifact entry itself.
        verdict = entry.get("verdict", "") or ""
        if isinstance(verdict, str) and verdict in REJECTED_VERDICTS:
            rejected.append(f"{name or '(unnamed)'}: verdict={verdict}")
            continue

        # Check verdict inside the referenced artifact file (JSON only).
        if isinstance(name, str) and name.endswith(".json"):
            artifact_path = state_root / "evidence" / "runtime-acceptance" / name
            if artifact_path.exists():
                try:
                    content = json.loads(artifact_path.read_text())
                    file_verdict = content.get("verdict", "") if isinstance(content, dict) else ""
                    if isinstance(file_verdict, str) and file_verdict in REJECTED_VERDICTS:
                        rejected.append(f"{name}: file-verdict={file_verdict}")
                except (json.JSONDecodeError, OSError):
                    pass  # Non-parseable JSON is not a verdict failure; skip.

    if rejected:
        return False, [], f"Mandatory obligation artifacts have non-passing verdicts: {'; '.join(rejected)}"

    return True, [], "OK"


def has_valid_verification(task_id: str, state_root: Path) -> tuple[bool, str]:
    """I06 §5.1.3: Pre-transition guard — validate verification record exists before DONE.

    Returns (valid, reason). If valid is False, the reason explains why.
    """
    verification_path = state_root / "tasks" / task_id / "verification.json"
    if not verification_path.exists():
        return False, "NO_VERIFICATION_RECORD"
    try:
        record = json.loads(verification_path.read_text())
        verdict = record.get("verdict")
        if verdict != "EXPLICIT_PASS":
            return False, f"VERDICT_NOT_EXPLICIT_PASS (got {verdict})"
        # Verify assessor != implementer
        assessor = record.get("assessor_identity", "")
        implementer = record.get("implementer_identity", "")
        if assessor == implementer:
            return False, "IDENTITY_MATCH (assessor == implementer)"
        return True, "OK"
    except (json.JSONDecodeError, KeyError) as exc:
        return False, f"CORRUPT_VERIFICATION: {exc}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Continuous SDD DAG execution")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--manifest", required=True, help="Frozen gate manifest JSON")
    parser.add_argument("--dag", required=True, help="Task DAG JSON (contracts/tasks.json)")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--sdd-root", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--max-attempts", type=int, default=3)
    parser.add_argument("--max-iterations", type=int, default=200, help="Safety bound")
    parser.add_argument("--poll-seconds", type=int, default=30, help="Stay-alive dispatch poll interval")
    parser.add_argument("--max-idle-minutes", type=int, default=60, help="Stay-alive idle bound (0=unlimited)")
    args = parser.parse_args()

    state_root = Path(os.environ.get("SEMANTIC_SDD_STATE_DIR") or DEFAULT_STATE_ROOT)
    run_dir = state_root / "runs" / args.run_id
    sdd_root = Path(args.sdd_root)

    spec = Path(args.spec)
    if not spec.is_file():
        print(f"SPEC_NOT_FOUND: {spec}", file=sys.stderr)
        return 2

    dag_path = Path(args.dag)
    manifest_path = Path(args.manifest)
    if not dag_path.is_file() or not manifest_path.is_file():
        print("MISSING_INPUT: --dag and --manifest must both exist", file=sys.stderr)
        return 2

    try:
        tasks = json.loads(dag_path.read_text())
        manifest = json.loads(manifest_path.read_text())
    except json.JSONDecodeError as exc:
        print(f"INVALID_INPUT_JSON: {exc}", file=sys.stderr)
        return 2

    manifest["__path__"] = str(manifest_path)

    state = RunState(run_dir)
    env = dict(os.environ)

    # Supervisor lease (stale-supervisor prevention): exactly ONE live
    # supervisor per state dir. If a previous supervisor (possibly a
    # stay-alive poller of an OLDER run) is still alive, terminate it and
    # record supersession - otherwise it keeps acting on old task IDs and
    # races the new run (the v5-stale-tasks defect).
    lease_path = state_root / "supervisor.lease"
    old = None
    try:
        old = json.loads(lease_path.read_text())
    except Exception:
        old = None
    if old and old.get("pid") and old.get("runId") != args.run_id:
        try:
            os.kill(int(old["pid"]), 0)
            os.kill(int(old["pid"]), signal.SIGTERM)
            print(f"  SUPERVISOR_SUPERSEDED  terminated pid={old['pid']} run={old['runId']} (stale, superseded by {args.run_id})")
        except (ProcessLookupError, PermissionError, ValueError):
            pass
    lease_path.write_text(json.dumps({"runId": args.run_id, "pid": os.getpid(), "startedAt": now()}))

    print(f"SDD_RUN: runId={args.run_id} sha={args.sha} tasks={len(tasks)}")
    state.event("run_start", run_id=args.run_id, sha=args.sha, spec_sha256=hashlib.sha256(spec.read_bytes()).hexdigest())

    iterations = 0
    while True:
        iterations += 1
        if iterations > args.max_iterations:
            print(f"SAFETY_BOUND: exceeded {args.max_iterations} iterations", file=sys.stderr)
            state.event("safety_bound", iterations=iterations)
            return 1

        # F45 re-entry: a task BLOCKED solely by the pre-transition guard
        # (NO_VERIFICATION_RECORD) returns to UNVERIFIED once a valid
        # verification record exists — the guard blocked it because the record
        # did not exist YET, not because the work failed.
        for tid, entry in list(state.ledger.items()):
            if entry.get("state") == BLOCKED and str(entry.get("block_reason", "")).startswith("PRE_TRANSITION_GUARD"):
                ok_reason = has_valid_verification(tid, state_root)
                if ok_reason[0]:
                    state.set_state(tid, UNVERIFIED)
                    state.event("guard_cleared", task=tid, reason="verification_record_now_valid")
                    print(f"  GUARD_CLEARED {tid}  verification record now valid — re-verification scheduled")

        # P0 §3 re-entry: a REMEDIATION_REQUIRED task whose dispatch request
        # was marked completed by the worker returns to UNVERIFIED so the
        # supervisor re-verifies the corrected source (GREEN path).
        import json as _json
        dispatch_dir = state_root / "dispatch"
        if dispatch_dir.is_dir():
            for df in dispatch_dir.glob("*.json"):
                try:
                    req = _json.loads(df.read_text())
                except Exception:
                    continue
                tid = req.get("task_id")
                if req.get("status") == "completed" and state.ledger.get(tid, {}).get("state") == REMEDIATION:
                    state.set_state(tid, UNVERIFIED)
                    state.event("remediation_completed", task=tid, dispatch=str(df))
                    print(f"  REMEDIATION_COMPLETED {tid}  re-verification scheduled")

        ready = eligible(tasks, state.ledger)
        if not ready:
            # Visibility: when the supervisor stops because nothing is
            # eligible, say WHY on the event stream so the dashboard and
            # the operator see the wait reason instead of a silent stall
            # (blind-execution defect: pending worker dispatches looked
            # like a hung run with no updates).
            pending = []
            if dispatch_dir.is_dir():
                for df in dispatch_dir.glob("*.json"):
                    try:
                        req = _json.loads(df.read_text())
                    except Exception:
                        continue
                    if req.get("status") == "pending":
                        pending.append(req.get("task_id") or df.stem)
            if pending:
                state.event("waiting_for_worker", tasks=",".join(pending), count=len(pending))
                print(f"  WAITING_FOR_WORKER  pending dispatches: {', '.join(pending)} - stay-alive poll {args.poll_seconds}s")
            else:
                blocked = sum(1 for e in state.ledger.values() if e.get("state") == BLOCKED)
                remed = sum(1 for e in state.ledger.values() if e.get("state") == REMEDIATION)
                state.event("supervisor_idle", blocked=blocked, remediation=remed)
                print(f"  SUPERVISOR_IDLE  no eligible tasks (blocked={blocked}, remediation={remed}) - stay-alive poll {args.poll_seconds}s")
            # Perf item 4: stay-alive. Poll instead of exiting so a worker
            # marking a dispatch done (or writing a verification record) is
            # picked up within one poll interval, with NO manual resume.
            idle_started = time.time()
            while True:
                time.sleep(args.poll_seconds)
                if iterations >= args.max_iterations:
                    print(f"SAFETY_BOUND: exceeded {args.max_iterations} iterations while idle", file=sys.stderr)
                    state.event("safety_bound", iterations=iterations)
                    return 1
                # Re-check the same re-entry conditions as the main loop.
                wake = False
                if dispatch_dir.is_dir():
                    for df in dispatch_dir.glob("*.json"):
                        try:
                            req = _json.loads(df.read_text())
                        except Exception:
                            continue
                        tid = req.get("task_id")
                        if req.get("status") == "completed" and state.ledger.get(tid, {}).get("state") == REMEDIATION:
                            wake = True
                        if req.get("status") == "ack":
                            state.event("worker_ack", task=tid)
                for tid, entry in list(state.ledger.items()):
                    if entry.get("state") == BLOCKED and str(entry.get("block_reason", "")).startswith("PRE_TRANSITION_GUARD"):
                        if has_valid_verification(tid, state_root)[0]:
                            wake = True
                if wake:
                    state.event("idle_wake", after_seconds=int(time.time() - idle_started))
                    print("  IDLE_WAKE  dispatch/verification change detected - resuming loop")
                    break
                # Self-terminate if a NEWER run superseded this supervisor:
                # acting on old task IDs while a new run owns the state dir
                # is the stale-v5-tasks defect.
                try:
                    lease = json.loads(lease_path.read_text())
                    if lease.get("runId") != args.run_id:
                        state.event("supervisor_superseded", by_run=lease.get("runId"))
                        print(f"  SUPERVISOR_SUPERSEDED  lease now held by {lease.get('runId')} - exiting")
                        counts = {st: sum(1 for e in state.ledger.values() if e.get("state") == st) for st in {e.get("state") for e in state.ledger.values()}}
                        state.event("run_end", counts=counts, iterations=iterations)
                        return 0
                except Exception:
                    pass
                if args.max_idle_minutes > 0 and (time.time() - idle_started) >= args.max_idle_minutes * 60:
                    state.event("worker_timeout", after_seconds=int(time.time() - idle_started))
                    print("  WORKER_TIMEOUT  no worker pickup within max-idle-minutes - exiting cleanly")
                    counts = {st: sum(1 for e in state.ledger.values() if e.get("state") == st) for st in {e.get("state") for e in state.ledger.values()}}
                    state.event("run_end", counts=counts, iterations=iterations)
                    print(f"SDD_RUN_SUMMARY: " + " ".join(f"{k}={v}" for k, v in sorted(counts.items())))
                    print("SDD_RUN_RESULT: NON_PASS (worker timeout - unfinished tasks remain)")
                    return 1
            continue

        for task in ready:
            tid = task["id"]

            # Outcome + evidence first, then ledger, then eligibility (SPEC §8 order).
            ok, results = evaluate_task(task, manifest, sdd_root, env, args.sha)
            criteria_pass = [r["criterion"] for r in results if r["ok"]]
            criteria_fail = [r["criterion"] for r in results if not r["ok"]]

            if ok:
                # I06 §5.1.3: Pre-transition guard — validate verification before DONE
                verification_valid, verification_reason = has_valid_verification(tid, state_root)
                if not verification_valid:
                    state.set_state(
                        tid,
                        BLOCKED,
                        criteria=criteria_pass,
                        block_reason=f"PRE_TRANSITION_GUARD: {verification_reason}",
                        evidence_sha=args.sha,
                    )
                    state.event("pre_transition_guard_failed", task=tid, reason=verification_reason)
                    print(f"  BLOCKED  {tid}  guard={verification_reason}")
                else:
                    state.set_state(
                        tid,
                        TERMINAL_OK,
                        criteria=criteria_pass,
                        evidence_sha=args.sha,
                        verified_at=now(),
                    )
                    print(f"  DONE  {tid}  criteria={len(criteria_pass)}")
            else:
                # F43-D: classify bridge failures to drive retry vs terminal-fail.
                # evaluate_task returns per-criterion results; inspect failing
                # outputs for bridge exit signatures and merge classification
                # into ledger state + audit events.
                bridge_info: dict = {}
                for r in results:
                    if not r["ok"]:
                        out = r.get("output", "")
                        # Bridge errors surface as non-zero exits from gate-manifest;
                        # the output typically contains the exit code line. We scan
                        # for known bridge markers rather than parsing shell output.
                        if "leafi-provider-bridge" in out or "SDD_BRIDGE" in out:
                            # Extract exit code if present ("exit code N" or "returned N").
                            import re as _re
                            m = _re.search(r"(?:exit[_ ]code|returned)\s+(\d+)", out, _re.I)
                            if m:
                                bridge_info = classify_bridge_failure(int(m.group(1)), out)
                            break

                attempt = state.bump_attempt(tid)

                # I08 §5.1.3 req 4: per-criterion non-convergence tracking.
                # Build a root-cause signature from the sorted failing criteria
                # and any bridge error category. A change in either resets the
                # per-criterion budget.
                bridge_cat = bridge_info.get("bridge_error_category", "") if bridge_info else ""
                root_cause_sig = ",".join(sorted(criteria_fail)) + (f"|bridge:{bridge_cat}" if bridge_cat else "")

                # Check each failing criterion against its individual budget.
                all_criteria_exhausted = True
                worst_criterion_attempt = 0
                for crit in criteria_fail:
                    crit_attempt = state.bump_criterion_attempt(tid, crit, root_cause_sig)
                    worst_criterion_attempt = max(worst_criterion_attempt, crit_attempt)
                    if crit_attempt < args.max_attempts:
                        all_criteria_exhausted = False

                # Non-retryable bridge errors skip remediation and go terminal.
                if bridge_info and not bridge_info.get("bridge_retryable", True):
                    state.set_state(
                        tid,
                        NONCONVERGENT,
                        criteria=criteria_pass,
                        failing=criteria_fail,
                        attempts=attempt,
                        **bridge_info,
                    )
                    state.event("bridge_error", task=tid, **bridge_info)
                    print(f"  NONCONVERGENT {tid}  bridge={bridge_info['bridge_error_category']} attempts={attempt}")
                elif all_criteria_exhausted or worst_criterion_attempt >= args.max_attempts:
                    state.set_state(
                        tid,
                        NONCONVERGENT,
                        criteria=criteria_pass,
                        failing=criteria_fail,
                        attempts=attempt,
                        max_criterion_attempts=worst_criterion_attempt,
                        **bridge_info,
                    )
                    if bridge_info:
                        state.event("bridge_error", task=tid, **bridge_info)
                    print(f"  NONCONVERGENT {tid}  failing={criteria_fail} attempts={attempt} criterion_max={worst_criterion_attempt}")
                else:
                    state.set_state(
                        tid,
                        REMEDIATION,
                        criteria=criteria_pass,
                        failing=criteria_fail,
                        attempts=attempt,
                        max_criterion_attempts=worst_criterion_attempt,
                        **bridge_info,
                    )
                    if bridge_info:
                        state.event("bridge_error", task=tid, **bridge_info)
                    # P0 §3: Write dispatch request so a real worker is launched.
                    # Do NOT re-run failing gates without dispatch — that was the
                    # verification-only loop defect.
                    dispatch_path = write_dispatch_request(
                        state_root, args.run_id, tid, criteria_fail,
                        attempt, args.sha, str(args.spec),
                    )
                    state.event("dispatch_requested", task=tid, dispatch=str(dispatch_path), failing=criteria_fail)
                    print(f"  REMEDIATION_REQUIRED {tid}  failing={criteria_fail} attempt={attempt}/{args.max_attempts} criterion_max={worst_criterion_attempt}  dispatch={dispatch_path.name}")

        # Loop continues: after dispatch, the next iteration skips tasks in
        # REMEDIATION_REQUIRED (they are not eligible until a worker clears them).

    counts: dict[str, int] = {}
    for task in tasks:
        s = state.ledger.get(task["id"], {}).get("state", UNVERIFIED)
        counts[s] = counts.get(s, 0) + 1

    print("SDD_RUN_SUMMARY: " + " ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    state.event("run_end", counts=counts, iterations=iterations)

    # ── Mandatory obligations gate (§5.1.3 completion acceptance predicates) ──
    # Even when all tasks reach DONE, the run is NOT complete until all
    # mandatory runtime acceptance obligations have evidence. This prevents
    # the premature termination regression.
    obligations_ok, obligations_missing, obligations_reason = check_mandatory_obligations(state_root)
    if set(counts) == {TERMINAL_OK} and obligations_ok:
        print("SDD_RUN_RESULT: VERIFIED_COMPLETE")
        return 0
    if set(counts) == {TERMINAL_OK} and not obligations_ok:
        print(f"SDD_RUN_RESULT: OBLIGATIONS_PENDING ({obligations_reason})")
        state.event("obligations_pending", missing=obligations_missing, reason=obligations_reason)
        return 1
    print("SDD_RUN_RESULT: NON_PASS (unfinished tasks remain)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
