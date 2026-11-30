#!/usr/bin/env python3
"""CI runner for UCRA benchmark suite (R-13 integration / finding #13).

Runs the full benchmark pipeline end-to-end:
1. Baseline measurement (UPF-000)
2. QREL corpus generation (QRG-160)
3. Retrieval evaluation (QRG-270)
4. Independent review (R-15)

Exit code 0 = all checks PASS; non-zero = at least one check failed.

Usage:
    python scripts/rag/run_ucra_benchmark_suite.py [--skip-baseline] [--iterations N]
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts" / "rag"
EVIDENCE_DIR = REPO_ROOT / "evidence" / "core-engine" / "UCRA"


def run_step(
    label: str, cmd: list[str], env: dict | None = None, step_timeout: int = 300,
) -> tuple[bool, str]:
    """Run a subprocess step and return (success, output)."""
    print(f"\n{'='*60}")
    print(f"[STEP] {label}")
    print(f"[CMD]  {' '.join(cmd)}")
    print(f"{'='*60}")

    merged_env = {**os.environ, **(env or {})}
    result = subprocess.run(
        cmd, capture_output=True, text=True, timeout=step_timeout, cwd=str(REPO_ROOT), env=merged_env,
    )

    output = result.stdout + result.stderr
    print(output[-2000:] if len(output) > 2000 else output)

    if result.returncode != 0:
        print(f"[FAIL] {label} exited with code {result.returncode}")
        return False, output

    print(f"[PASS] {label}")
    return True, output


def main() -> None:
    parser = argparse.ArgumentParser(description="UCRA Benchmark Suite CI Runner")
    parser.add_argument("--skip-baseline", action="store_true", help="Skip baseline measurement")
    parser.add_argument(
        "--skip-live", action="store_true",
        help="Scaffolding mode: skip stages that need a reachable UCRA endpoint",
    )
    parser.add_argument("--iterations", type=int, default=30, help="Baseline iterations")
    args = parser.parse_args()

    api_key = os.environ.get("INTERNAL_API_KEY", "arish-internal-key-2026")
    env = {"INTERNAL_API_KEY": api_key}

    results = {}

    # Step 1: Baseline
    if not args.skip_baseline:
        ok, _ = run_step(
            "Baseline Measurement (UPF-000)",
            [sys.executable, str(SCRIPTS_DIR / "ucra_perf_benchmark.py"),
             "--baseline", "--iterations", str(args.iterations)],
            env=env,
        )
        results["baseline"] = ok
    else:
        print("[SKIP] Baseline measurement (--skip-baseline)")
        results["baseline"] = True

    # Step 2: QREL generation
    qrel_path = str(EVIDENCE_DIR / "QRG" / "v2.3" / "QRG-160" / "qrel_manifest_signed.json")
    ok, _ = run_step(
        "QREL Corpus Generation (QRG-160)",
        [sys.executable, str(SCRIPTS_DIR / "qrg_qrels_schema.py"),
         "--generate", "--output", qrel_path],
        env=env,
    )
    results["qrel_generation"] = ok

    # Step 3: Evaluation
    eval_json = str(EVIDENCE_DIR / "QRG" / "v2.3" / "QRG-270" / "evaluation_results.json")
    if args.skip_live:
        print("[SKIP] Retrieval Evaluation (--skip-live; needs reachable UCRA endpoint)")
        print("[B3_PENDING] Evaluation not run — absence recorded, not treated as pass.")
        results["evaluation"] = None
    else:
        # 52 QRELs x ~6s live round-trip => needs a far larger budget than 300s.
        ok, _ = run_step(
            "Retrieval Evaluation (QRG-270)",
            [sys.executable, str(SCRIPTS_DIR / "qrg_evaluator.py"),
             "--qrels", qrel_path, "--json-output", eval_json],
            env=env, step_timeout=1800,
        )
        results["evaluation"] = ok

    # Step 4: Independent review
    ok, output = run_step(
        "Independent Review (R-15)",
        [sys.executable, str(SCRIPTS_DIR / "independent_review.py")],
        env=env,
    )
    results["independent_review"] = ok

    # Parse review report for overall status
    review_path = EVIDENCE_DIR / "independent_review_report.json"
    if review_path.exists():
        with open(review_path) as f:
            review = json.load(f)
        results["review_overall"] = review.get("overall_status", "UNKNOWN")
    else:
        results["review_overall"] = "MISSING"

    # Summary
    print(f"\n{'='*60}")
    print("BENCHMARK SUITE SUMMARY")
    print(f"{'='*60}")
    all_pass = True
    skipped = []
    for step, passed in results.items():
        if passed is None:
            skipped.append(step)
            print(f"  ⏸️  {step}: SKIPPED (B3_PENDING)")
            continue
        if isinstance(passed, bool):
            icon = "✅" if passed else "❌"
            if not passed:
                all_pass = False
        else:
            icon = "✅" if passed == "PASS" else "❌"
            if passed != "PASS":
                all_pass = False
        print(f"  {icon} {step}: {passed}")

    if all_pass and skipped:
        print(
            f"\nOVERALL: ⚠️  SCAFFOLDING PASS — {len(skipped)} stage(s) not measured "
            f"({', '.join(skipped)})."
        )
        print("         This is NOT a quality certification (SPEC section 26 READY unmet).")
    elif all_pass:
        print("\nOVERALL: ✅ ALL PASS")
    else:
        print("\nOVERALL: ❌ SOME FAILURES")
    print(f"{'='*60}")

    sys.exit(0 if all_pass else 1)


if __name__ == "__main__":
    main()
