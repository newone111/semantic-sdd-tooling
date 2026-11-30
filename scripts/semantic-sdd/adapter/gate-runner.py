#!/usr/bin/env python3
"""gate-runner — persistent frozen-gate executor (perf item 3).

Replaces the per-criterion gate-manifest.sh call chain (46 process spawns per
gate: 16 bash + 5 python3) with ONE process that loads the frozen manifest
once and executes a batch of criteria concurrently (perf item 2).

Quality invariants preserved (see docs/planning/sdd-perf/PLAN.md):
- Executes ONLY the exact registered argv from the manifest (no shell interp).
- Same timeoutSeconds / expected_exit / env-allow semantics.
- Same GATE_PASS / GATE_FAIL stdout contract per criterion.
- Evidence bound through the same gate-executor.sh invocation with identical
  arguments (content byte-identical; only transport consolidated).

Usage:
  gate-runner.py --manifest <manifest.json> --sha <sha> \
      --criteria ID1,ID2,... [--workers N] [--sdd-root DIR]

Exit: 0 only if EVERY criterion passed; nonzero otherwise. A missing/unknown
 criterion yields ok=false with reason UNREGISTERED_CRITERION (same as the
 legacy path).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def now() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def execute_criterion(spec: dict, criterion: str, sha: str, sdd_root: Path) -> dict:
    """Execute one criterion exactly as gate-manifest.sh does, return result."""
    argv = spec["argv"]
    cwd = spec.get("cwd", ".")
    timeout = int(spec.get("timeoutSeconds", 600))
    expected = int((spec.get("expect") or {}).get("exit", 0))
    env = dict(os.environ)
    for k, v in (spec.get("env") or {}).items():
        env[k] = v
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd)
        code, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        code = 124
        out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = f"TIMEOUT after {timeout}s"
    except Exception as exc:
        code, out, err = 1, "", f"GATE_RUNNER_ERROR: {exc}"

    # Evidence binding: same invocation as the legacy path (gate-executor.sh
    # run "cat" --task <id> --sha <sha>), stdout piped, failures tolerated.
    try:
        subprocess.run(
            ["bash", str(sdd_root / "gate-executor.sh"), "run", "cat",
             "--task", criterion, "--sha", sha],
            input=out, capture_output=True, text=True, timeout=60,
        )
    except Exception:
        pass  # legacy path also tolerates binding failures

    return {
        "criterion": criterion,
        "ok": code == expected,
        "exit": code,
        "expected_exit": expected,
        "stdout": out[-4000:],
        "stderr": err[-4000:],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Persistent frozen-gate executor")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--sha", required=True)
    ap.add_argument("--criteria", required=True, help="comma-separated criterion ids")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--sdd-root", default=str(Path(__file__).resolve().parent.parent))
    args = ap.parse_args()

    if re.search(r"[^A-Za-z0-9,._-]", args.criteria):
        print("INVALID_CRITERION_LIST", file=sys.stderr)
        return 2
    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        print(f"MISSING_MANIFEST: '{manifest_path}'", file=sys.stderr)
        return 2
    manifest = json.loads(manifest_path.read_text())
    gates = manifest.get("gates", {})
    sdd_root = Path(args.sdd_root)
    criteria = [c for c in args.criteria.split(",") if c]

    specs: list[tuple[str, dict | None]] = []
    for c in criteria:
        specs.append((c, gates.get(c)))

    def work(item: tuple[str, dict | None]) -> dict:
        cid, spec = item
        if spec is None:
            return {"criterion": cid, "ok": False, "reason": "UNREGISTERED_CRITERION"}
        return execute_criterion(spec, cid, args.sha, sdd_root)

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        results = list(pool.map(work, specs))

    # Deterministic output ordering (AC-P2.1).
    results.sort(key=lambda r: r["criterion"])
    all_ok = all(r["ok"] for r in results)
    for r in results:
        if r["ok"]:
            print(f"GATE_PASS: {r['criterion']} exit={r['exit']}")
        else:
            reason = r.get("reason") or f"exit={r['exit']} expected={r['expected_exit']}"
            print(f"GATE_FAIL: {r['criterion']} {reason}", file=sys.stderr)
            print((r.get("stdout") or "")[-2000:], file=sys.stderr)
            print((r.get("stderr") or "")[-2000:], file=sys.stderr)
    # Machine-readable summary on stdout as final line (dag-runner parses this).
    summary = {
        "at": now(),
        "all_ok": all_ok,
        "results": [
            {"criterion": r["criterion"], "ok": r["ok"],
             "output": ((r.get("stdout") or "") + (r.get("stderr") or ""))[-600:]} for r in results
        ],
    }
    print("GATE_RUNNER_SUMMARY:" + json.dumps(summary))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
