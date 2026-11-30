#!/usr/bin/env python3
"""R4 local-equivalent CI evidence collector (ci_mode: LOCAL_EQUIVALENT).

SPEC basis
----------
SPEC_Core_R4_remediation_v1.md:59          ci_mode: LOCAL_EQUIVALENT
SPEC_Core_R4_remediation_v1.md:1342        Annex C lint: [x] CI_MODE set to LOCAL_EQUIVALENT
SPEC_CORE_R4_v4_5_SAFE_CLOSURE_CONTINUOUS §17   G-R4-E5 requires exact-head CI proof

Why this exists
---------------
G-R4-E5 previously printed "CI proof not collected here (R4R-950)" and no
mechanism existed to collect it. The SPEC does not specify GitHub Actions; it
specifies LOCAL_EQUIVALENT. So the CI proof for this release is a locally
executed, head-bound evidence record produced by this script.

What it does
------------
Runs every suite the release gate depends on, captures the REAL exit code and
the REAL machine-parsable counts from each command's own output, and writes one
JSON artifact bound to the current HEAD.

It never infers a pass. A suite that exits non-zero, or whose output cannot be
parsed for counts, is recorded as FAILED/UNPARSED and the overall record becomes
NOT_GREEN. The gate then refuses PASS on that record.

Usage
-----
    python3 scripts/r4_local_ci.py            # run everything, write evidence
    python3 scripts/r4_local_ci.py --check    # only validate the existing record

Exit codes
----------
    0  record written (or existing record valid) and GREEN
    1  record written but NOT_GREEN
    2  --check given and the record is missing/invalid/stale
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / ".evidence" / "core-engine" / "R4" / "v4.5" / "R4-950" / "local_ci_evidence.json"

# Sanity floor for check(): the five suites currently total 599 tests. A record
# summing to implausibly few tests is either gutted or fabricated, and must not
# certify CI. Deliberately conservative (well below the real total) so ordinary
# suite growth or trimming does not trip it, while an all-zero record does.
MIN_TOTAL_TESTS = 100

# Every suite the release gate depends on. Ordered cheapest-first so a broken
# environment surfaces fast.
SUITES: list[dict] = [
    {
        "id": "python_r4",
        "surface": "twin-core R4 decision/invariant/frontier/certificate/projection/API + inherited regression",
        "cwd": "twin-core",
        # Expanded by the collector, not the shell: subprocess without shell=True
        # passes 'tests/test_r4_*.py' through literally, and pytest then reports
        # "file or directory not found" (exit 4). Using an explicit glob here
        # keeps the suite list identical to the documented invocation.
        "glob": "tests/test_r4_*.py",
        "cmd": [
            "python", "-m", "pytest",
            "{glob}", "tests/test_r4r710_inherited_regression.py",
            "-q", "-p", "no:cacheprovider",
        ],
        "count_pattern": r"(\d+) passed",
        "fail_pattern": r"(\d+) failed",
    },
    {
        "id": "twin_context_full",
        "surface": "twin-context full suite (needs live FalkorDB + seeded Postgres; runs in compose network)",
        "cwd": None,  # uses the wrapper script
        "cmd": ["bash", "services/twin-context/run_twin_context_tests.sh"],
        "count_pattern": r"Tests:\s+(\d+) passed",
        "fail_pattern": r"(\d+) failed",
    },
    {
        "id": "client_r4_ui",
        "surface": "client mounted decision UI (DecisionsPanel + DecisionIntelligence)",
        "cwd": "client",
        "cmd": [
            "npx", "jest", "DecisionIntelligence",
            "src/components/Tools/ProjectTwin/__tests__/DecisionsPanel.test.tsx",
            "--coverage=false", "--silent",
        ],
        "count_pattern": r"Tests:\s+(\d+) passed",
        "fail_pattern": r"(\d+) failed",
    },
    {
        "id": "dispatch_checker",
        "surface": "CHECK_PARALLEL_DISPATCH mutation self-tests",
        "cwd": None,
        "cmd": ["python3", "scripts/CHECK_PARALLEL_DISPATCH.py", "--self-test"],
        "count_pattern": r'"self_test_cases":\s*(\d+)',
        "fail_pattern": r'"failures":\s*(\d+)',
    },
    {
        "id": "g1_g20",
        "surface": "R4 G1..G20 gate registry",
        "cwd": None,
        "cmd": ["python3", "scripts/gates/r4_g1_g20.py"],
        "count_pattern": r"'PASS':\s*(\d+)",
        "fail_pattern": r"'FAIL':\s*(\d+)",
    },
]


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True
    ).stdout.strip()


def _first_int(pattern: str, text: str) -> int | None:
    m = re.search(pattern, text)
    return int(m.group(1)) if m else None


def run_suite(spec: dict) -> dict:
    """Execute one suite and record what actually happened."""
    cwd = (ROOT / spec["cwd"]) if spec["cwd"] else ROOT
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Resolve any declared glob against the suite's cwd. subprocess without
    # shell=True does not expand patterns, so 'tests/test_r4_*.py' would reach
    # pytest literally and fail with exit 4 ("file or directory not found")
    # even though the suite is healthy. Expand deterministically and sorted.
    if spec.get("glob"):
        matches = sorted(str(p.relative_to(cwd)) for p in cwd.glob(spec["glob"]))
        if not matches:
            return {
                "id": spec["id"], "surface": spec["surface"],
                "command": " ".join(spec["cmd"]), "cwd": spec["cwd"] or ".",
                "exit_code": None, "status": "NO_MATCH",
                "passed": None, "failed": None, "started_at": started,
                "output_tail": f"glob {spec['glob']!r} matched no files",
            }
    else:
        matches = []
    argv: list[str] = []
    for a in spec["cmd"]:
        if a == "{glob}":
            argv.extend(matches)
        else:
            argv.append(a)

    try:
        proc = subprocess.run(
            argv, cwd=cwd, capture_output=True, text=True, timeout=1800
        )
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        code = proc.returncode
    except subprocess.TimeoutExpired:
        return {
            "id": spec["id"], "surface": spec["surface"],
            "command": " ".join(spec["cmd"]), "cwd": spec["cwd"] or ".",
            "exit_code": None, "status": "TIMEOUT",
            "passed": None, "failed": None, "started_at": started,
            "output_tail": "exceeded 1800s",
        }
    except OSError as exc:
        return {
            "id": spec["id"], "surface": spec["surface"],
            "command": " ".join(spec["cmd"]), "cwd": spec["cwd"] or ".",
            "exit_code": None, "status": "LAUNCH_FAILED",
            "passed": None, "failed": None, "started_at": started,
            "output_tail": str(exc),
        }

    passed = _first_int(spec["count_pattern"], out)
    failed = _first_int(spec["fail_pattern"], out)

    # Status is derived from evidence, never assumed. A zero exit code with
    # unparseable counts is still not a green suite: the gate must not certify
    # something whose result nobody could read.
    if code != 0:
        status = "FAILED"
    elif passed is None:
        status = "UNPARSED"
    elif failed not in (None, 0):
        status = "FAILED"
    else:
        status = "PASS"

    # Prefer diagnostic lines over trailing npm notices: a tail of "npm notice"
    # tells a reader nothing about why a suite failed. (Independent closer, F6.)
    lines = [ln.strip() for ln in out.strip().splitlines() if ln.strip()]
    diagnostic = [
        ln
        for ln in lines
        if re.search(
            r"(\d+ (passed|failed|error)|Tests:|Test Suites:|FAIL|ERROR|assert|"
            r"'PASS'|'FAIL'|self_test_cases|failures)",
            ln,
        )
    ]
    tail = (diagnostic or lines)[-3:]
    return {
        "id": spec["id"], "surface": spec["surface"],
        "command": " ".join(spec["cmd"]), "cwd": spec["cwd"] or ".",
        "exit_code": code, "status": status,
        "passed": passed, "failed": failed,
        "started_at": started,
        "output_tail": " | ".join(tail)[:400],
    }


def collect() -> dict:
    head = git("rev-parse", "HEAD")
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    dirty = [
        ln for ln in git("status", "--porcelain", "-uall").splitlines() if ln.strip()
    ]

    print(f"[r4-local-ci] head={head[:8]} branch={branch}", file=sys.stderr)
    results = []
    for spec in SUITES:
        print(f"[r4-local-ci] running {spec['id']} ...", file=sys.stderr, flush=True)
        r = run_suite(spec)
        print(
            f"[r4-local-ci]   {r['id']}: {r['status']} "
            f"(exit={r['exit_code']} passed={r['passed']} failed={r['failed']})",
            file=sys.stderr, flush=True,
        )
        results.append(r)

    not_green = [r["id"] for r in results if r["status"] != "PASS"]
    total_passed = sum(r["passed"] or 0 for r in results)

    record = {
        "schema": "LOCAL_CI_EVIDENCE/v1",
        "ci_mode": "LOCAL_EQUIVALENT",
        "spec_basis": [
            "SPEC_Core_R4_remediation_v1.md:59 ci_mode: LOCAL_EQUIVALENT",
            "SPEC_Core_R4_remediation_v1.md:1342 Annex C: CI_MODE set to LOCAL_EQUIVALENT",
            "SPEC_CORE_R4_v4_5_SAFE_CLOSURE_CONTINUOUS §17 G-R4-E5 exact-head CI proof",
        ],
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "head_sha": head,
        "branch": branch,
        "tree_dirty_at_collection": dirty,
        "tree_clean_at_collection": not dirty,
        "suites": results,
        "suite_count": len(results),
        "not_green": not_green,
        "overall": "GREEN" if not not_green else "NOT_GREEN",
        "total_tests_passed": total_passed,
        "derivation": (
            "Every status is derived from the command's real exit code and its own "
            "machine-parsable output. A non-zero exit, a non-zero failure count, or "
            "unparseable counts all prevent a PASS. Nothing here is inferred."
        ),
    }
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(record, indent=2) + "\n")
    print(f"[r4-local-ci] wrote {EVIDENCE.relative_to(ROOT)}", file=sys.stderr)
    return record


def check() -> tuple[bool, str]:
    """Validate the existing record without re-running suites (used by the gate)."""
    if not EVIDENCE.exists():
        return False, "local_ci_evidence.json absent — run scripts/r4_local_ci.py"
    try:
        rec = json.loads(EVIDENCE.read_text())
    except json.JSONDecodeError as exc:
        return False, f"local_ci_evidence.json invalid JSON: {exc}"

    head = git("rev-parse", "HEAD")
    rec_head = str(rec.get("head_sha") or "")
    if rec_head != head:
        # Exact-HEAD equality is unreachable for a committed record: committing the
        # evidence advances HEAD past the pin it carries. Unless an ancestor
        # allowance exists here, `--check` can never return 0 in practice even for a
        # pristine record -- the CLI then contradicts r4_gate.py, which already
        # accepts the same record. (Independent closer, finding 1.)
        #
        # Same rule as the gate: the recorded head must be an ancestor of HEAD AND
        # zero source may have changed since. Any real source change still fails.
        ancestor = rec_head and subprocess.run(
            ["git", "merge-base", "--is-ancestor", rec_head, "HEAD"],
            cwd=ROOT, capture_output=True, text=True,
        ).returncode == 0
        drift = ""
        if ancestor:
            drift = subprocess.run(
                ["git", "diff", "--name-only", f"{rec_head}..HEAD", "--",
                 ".", ":(exclude).evidence/**", ":(exclude)**/*.md",
                 ":(exclude)docs/**", ":(exclude).pi-lens.json"],
                cwd=ROOT, capture_output=True, text=True,
            ).stdout.strip()
        if not (ancestor and not drift):
            if ancestor and drift:
                return False, (
                    f"local CI evidence stale and source changed since "
                    f"{rec_head[:8]}: {drift.splitlines()[:3]} — re-run "
                    "scripts/r4_local_ci.py"
                )
            return False, (
                f"local CI evidence is stale: recorded {rec_head[:8] or '?'} "
                f"but HEAD is {head[:8]} — re-run scripts/r4_local_ci.py"
            )
    if rec.get("overall") != "GREEN":
        return False, f"local CI not green: {rec.get('not_green')}"

    suites = rec.get("suites") or []
    if len(suites) < len(SUITES):
        return False, f"only {len(suites)}/{len(SUITES)} suites recorded"
    bad = [s.get("id") for s in suites if s.get("status") != "PASS"]
    if bad:
        return False, f"suites not PASS: {bad}"
    no_exit = [s.get("id") for s in suites if s.get("exit_code") is None]
    if no_exit:
        return False, f"suites without a real exit code: {no_exit}"

    # --- tamper-evidence (independent closer F1/F2) -------------------------
    # Before this, a fully fabricated record -- every suite status=PASS,
    # exit_code=0, passed=0 -- certified as green with "0 tests passed". The
    # "derived from parsed counts" invariant was enforced only at collection
    # time, so check() rubber-stamped whatever it was handed.
    #
    # Per-suite floor: a suite must report a positive, non-zero test count. A
    # PASS with no measurable tests is not evidence of anything.
    no_counts = [
        s.get("id") for s in suites
        if not isinstance(s.get("passed"), int) or s.get("passed") <= 0
    ]
    if no_counts:
        return False, (
            f"suites with status=PASS but no positive parsed test count: {no_counts}"
        )
    # Failed count must be zero-or-null, never a positive number.
    nonzero_failed = [
        s.get("id") for s in suites
        if isinstance(s.get("failed"), int) and s.get("failed") > 0
    ]
    if nonzero_failed:
        return False, f"suites reporting failures but marked PASS: {nonzero_failed}"

    # Aggregate floor: the five suites cannot sum to implausibly few tests. This
    # is a sanity bound against an all-zero or gutted record, not a substitute
    # for the per-suite floor above.
    total = rec.get("total_tests_passed")
    recorded_total = sum(s.get("passed") or 0 for s in suites)
    if not isinstance(total, int) or total <= 0:
        return False, "total_tests_passed missing or non-positive"
    if total != recorded_total:
        return False, (
            f"total_tests_passed ({total}) disagrees with the sum of suite "
            f"counts ({recorded_total}) — record is internally inconsistent"
        )
    if total < MIN_TOTAL_TESTS:
        return False, (
            f"total_tests_passed ({total}) below the sanity floor "
            f"({MIN_TOTAL_TESTS}) — record is implausibly small"
        )

    return True, (
        f"LOCAL_EQUIVALENT green at {head[:8]}: "
        f"{len(suites)} suites, {total} tests passed"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="R4 local-equivalent CI evidence (LOCAL_EQUIVALENT).")
    ap.add_argument("--check", action="store_true", help="validate existing record only")
    args = ap.parse_args(argv)

    if args.check:
        ok, detail = check()
        print(detail, file=sys.stderr)
        return 0 if ok else 2

    rec = collect()
    ok, detail = check()
    print(json.dumps({
        "overall": rec["overall"],
        "head_sha": rec["head_sha"][:8],
        "suites": {s["id"]: s["status"] for s in rec["suites"]},
        "total_tests_passed": rec["total_tests_passed"],
        "check": detail,
    }, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
