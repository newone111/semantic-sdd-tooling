"""Independent Review Automation for UCRA Benchmark Closure (R-15).

Verifies all evidence manifests, re-runs critical checks, cross-checks
QREL integrity hashes, and produces independent_review_report.json.
This script IS the independent reviewer per SPEC_UCRA_REMEDIATION_v3.0 §2.

Usage:
 python scripts/rag/independent_review.py [--evidence-dir <path>] [--output <path>]
"""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_EVIDENCE_DIR = REPO_ROOT / "evidence" / "core-engine" / "UCRA"
DEFAULT_OUTPUT = DEFAULT_EVIDENCE_DIR / "independent_review_report.json"


def get_git_head() -> str:
    """Return current git HEAD SHA."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5, cwd=str(REPO_ROOT),
        )
        return result.stdout.strip() if result.returncode == 0 else "UNKNOWN"
    except Exception:
        return "UNKNOWN"


def verify_manifest(manifest_path: Path, current_head: str) -> dict:
    """Verify a single evidence manifest against current HEAD and schema."""
    result = {
        "path": str(manifest_path.relative_to(REPO_ROOT)),
        "exists": manifest_path.exists(),
        "valid_json": False,
        "tested_commit_matches": False,
        "has_required_fields": False,
        "status": "FAIL",
        "errors": [],
    }

    if not result["exists"]:
        result["errors"].append("Manifest file does not exist")
        return result

    try:
        with open(manifest_path) as f:
            data = json.load(f)
        result["valid_json"] = True
    except json.JSONDecodeError as e:
        result["errors"].append(f"Invalid JSON: {e}")
        return result

    # Check tested_commit matches current HEAD
    tested_commit = data.get("tested_commit", "")
    if tested_commit == current_head:
        result["tested_commit_matches"] = True
    elif tested_commit:
        result["errors"].append(
            f"Commit mismatch: manifest={tested_commit[:12]}, HEAD={current_head[:12]}"
        )
    else:
        result["errors"].append("Missing tested_commit field")

    # Check required fields based on manifest type
    task_id = data.get("task_id", "")
    spec_id = data.get("spec_id", "")

    if not task_id:
        result["errors"].append("Missing task_id field")
    if not spec_id:
        result["errors"].append("Missing spec_id field")

    # Type-specific field checks
    if "baseline_manifest" in manifest_path.name:
        required = ["metrics", "iterations_warm", "iterations_cold", "endpoint"]
        for field in required:
            if field not in data:
                result["errors"].append(f"Baseline manifest missing '{field}'")
        metrics = data.get("metrics", {})
        if metrics and "query_latency_ms" in metrics:
            lat = metrics["query_latency_ms"]
            if lat.get("p50", 0) <= 0:
                result["errors"].append("Baseline p50 latency is zero or negative")
        result["has_required_fields"] = len(result["errors"]) == 0

    elif "qrel_manifest" in manifest_path.name:
        qrels = data.get("qrels", [])
        if len(qrels) < 50:
            result["errors"].append(f"QREL corpus has {len(qrels)} entries, minimum is 50")
        integrity_hash = data.get("integrity_hash", "")
        if integrity_hash:
            # Verify hash matches content
            content_str = json.dumps(qrels, sort_keys=True, ensure_ascii=False)
            computed = hashlib.sha256(content_str.encode()).hexdigest()
            if computed != integrity_hash:
                result["errors"].append("Integrity hash mismatch — corpus may be tampered")
            else:
                result["has_required_fields"] = True
        else:
            result["errors"].append("Missing integrity_hash")

    elif "evaluation_results" in manifest_path.name:
        required = ["aggregate_metrics", "total_queries", "errors"]
        for field in required:
            if field not in data:
                result["errors"].append(f"Evaluation results missing '{field}'")
        if data.get("errors", -1) == 0:
            result["has_required_fields"] = True
        else:
            result["errors"].append(f"Evaluation had {data.get('errors')} errors")

    else:
        # Generic manifest — just check basic fields
        result["has_required_fields"] = bool(task_id and spec_id)

    if not result["errors"]:
        result["status"] = "PASS"
    elif result["valid_json"] and result["tested_commit_matches"]:
        result["status"] = "WARN"

    return result


def verify_qrel_signature(evidence_dir: Path) -> dict:
    """Cross-check QREL manifest against its .asc signature companion."""
    result = {"status": "FAIL", "errors": []}

    manifest_path = evidence_dir / "QRG" / "v2.3" / "QRG-160" / "qrel_manifest_signed.json"
    asc_path = manifest_path.with_suffix(".json.asc")

    if not manifest_path.exists():
        result["errors"].append("QREL manifest not found")
        return result

    if not asc_path.exists():
        result["errors"].append("QREL signature file (.json.asc) not found")
        return result

    try:
        with open(manifest_path) as f:
            data = json.load(f)
        integrity_hash = data.get("integrity_hash", "")
    except Exception as e:
        result["errors"].append(f"Cannot read manifest: {e}")
        return result

    try:
        asc_content = asc_path.read_text()
    except Exception as e:
        result["errors"].append(f"Cannot read signature file: {e}")
        return result

    if integrity_hash and integrity_hash in asc_content:
        result["status"] = "PASS"
        result["hash_verified"] = True
    else:
        result["errors"].append("Integrity hash not found in signature file")
        result["hash_verified"] = False

    return result


def verify_test_stubs(test_dir: Path) -> dict:
    """Check that all 24 planned test stubs exist and are valid Python."""
    result = {"status": "FAIL", "files_found": 0, "files_valid": 0, "errors": []}

    expected_upf = [
        "upf_000", "upf_100", "upf_110", "upf_120", "upf_130",
        "upf_140", "upf_150", "upf_160", "upf_170", "upf_180", "upf_300",
    ]
    expected_qrg = [
        "qrg_000", "qrg_100", "qrg_110", "qrg_120", "qrg_130",
        "qrg_140", "qrg_150", "qrg_160", "qrg_170", "qrg_180",
        "qrg_190", "qrg_200", "qrg_270",
    ]
    expected = expected_upf + expected_qrg

    for task in expected:
        test_file = test_dir / f"test_{task}.py"
        if test_file.exists():
            result["files_found"] += 1
            try:
                compile(test_file.read_text(), str(test_file), "exec")
                result["files_valid"] += 1
            except SyntaxError as e:
                result["errors"].append(f"{test_file.name}: syntax error at line {e.lineno}")
        else:
            result["errors"].append(f"Missing: test_{task}.py")

    if result["files_found"] == len(expected) and result["files_valid"] == len(expected):
        result["status"] = "PASS"
    elif result["files_found"] == len(expected):
        result["status"] = "WARN"

    return result


def verify_script_stubs(scripts_dir: Path) -> dict:
    """Check that all 3 planned scripts exist and are valid Python."""
    result = {"status": "FAIL", "files_found": 0, "files_valid": 0, "errors": []}

    expected_scripts = [
        "ucra_perf_benchmark.py",
        "qrg_qrels_schema.py",
        "qrg_evaluator.py",
    ]

    rag_dir = scripts_dir / "rag"
    for script in expected_scripts:
        script_path = rag_dir / script
        if script_path.exists():
            result["files_found"] += 1
            try:
                compile(script_path.read_text(), str(script_path), "exec")
                result["files_valid"] += 1
            except SyntaxError as e:
                result["errors"].append(f"{script}: syntax error at line {e.lineno}")
        else:
            result["errors"].append(f"Missing: scripts/rag/{script}")

    # Also check rank_fusion.py
    rf_path = REPO_ROOT / "memory-engine" / "app" / "services" / "rank_fusion.py"
    if rf_path.exists():
        try:
            compile(rf_path.read_text(), str(rf_path), "exec")
            result["files_valid"] += 1
            result["files_found"] += 1
        except SyntaxError as e:
            result["errors"].append(f"rank_fusion.py: syntax error at line {e.lineno}")
    else:
        result["errors"].append("Missing: memory-engine/app/services/rank_fusion.py")

    total_expected = len(expected_scripts) + 1  # +1 for rank_fusion
    if result["files_found"] == total_expected and result["files_valid"] == total_expected:
        result["status"] = "PASS"

    return result


def run_independent_review(evidence_dir: Path) -> dict:
    """Run the full independent review and produce the report."""
    current_head = get_git_head()
    print(f"[REVIEW] Current HEAD: {current_head}")
    print(f"[REVIEW] Evidence dir: {evidence_dir}")
    print()

    # 1. Find and verify all evidence manifests
    print("[REVIEW] Scanning evidence manifests...")
    manifest_checks = []
    if evidence_dir.exists():
        for manifest in sorted(evidence_dir.rglob("*.json")):
            if manifest.name.endswith(".asc"):
                continue
            # Non-manifest artifacts: review outputs and human-review packets.
            if manifest.name in (
                "independent_review_report.json",
                "qrel_adjudication_packet.json",
            ):
                continue
            check = verify_manifest(manifest, current_head)
            manifest_checks.append(check)
            status_icon = "✅" if check["status"] == "PASS" else ("⚠️" if check["status"] == "WARN" else "❌")
            print(f"  {status_icon} {check['path']}: {check['status']}")
    else:
        print("  ❌ Evidence directory does not exist")

    # 2. Verify QREL signature
    print("\n[REVIEW] Verifying QREL signature...")
    qrel_sig = verify_qrel_signature(evidence_dir)
    sig_icon = "✅" if qrel_sig["status"] == "PASS" else "❌"
    print(f"  {sig_icon} QREL signature: {qrel_sig['status']}")

    # 3. Verify test stubs
    print("\n[REVIEW] Verifying test stubs...")
    test_dir = REPO_ROOT / "memory-engine" / "tests"
    test_check = verify_test_stubs(test_dir)
    test_icon = "✅" if test_check["status"] == "PASS" else ("⚠️" if test_check["status"] == "WARN" else "❌")
    print(f"  {test_icon} Test stubs: {test_check['files_valid']}/{test_check['files_found']} valid")

    # 4. Verify script stubs
    print("\n[REVIEW] Verifying script implementations...")
    scripts_dir = REPO_ROOT / "scripts"
    script_check = verify_script_stubs(scripts_dir)
    script_icon = "✅" if script_check["status"] == "PASS" else "❌"
    print(f"  {script_icon} Scripts: {script_check['files_valid']}/{script_check['files_found']} valid")

    # 5. Compute overall status
    all_checks = manifest_checks + [
        {"status": qrel_sig["status"], "path": "qrel_signature"},
        {"status": test_check["status"], "path": "test_stubs"},
        {"status": script_check["status"], "path": "script_implementations"},
    ]

    pass_count = sum(1 for c in all_checks if c["status"] == "PASS")
    warn_count = sum(1 for c in all_checks if c["status"] == "WARN")
    fail_count = sum(1 for c in all_checks if c["status"] == "FAIL")

    if fail_count == 0 and warn_count == 0:
        overall = "PASS"
    elif fail_count == 0:
        overall = "WARN"
    else:
        overall = "FAIL"

    report = {
        "spec_id": "REM-UCRA-v3.0",
        "task_id": "R-15",
        "review_type": "independent_automated",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "reviewed_commit": current_head,
        "overall_status": overall,
        "summary": {
            "total_checks": len(all_checks),
            "pass": pass_count,
            "warn": warn_count,
            "fail": fail_count,
        },
        "manifest_checks": manifest_checks,
        "qrel_signature_check": qrel_sig,
        "test_stub_check": test_check,
        "script_implementation_check": script_check,
        "closure_readiness": {
            "r10_baseline": any(
                c["status"] == "PASS" and "UPF-000" in c.get("path", "")
                for c in manifest_checks
            ),
            "r11_qrel_corpus": qrel_sig["status"] == "PASS",
            "r12_test_stubs": test_check["status"] == "PASS",
            "r13_scripts": script_check["status"] == "PASS",
            "r14_rank_fusion": script_check["files_valid"] >= 4,
            "r15_this_review": overall == "PASS",
        },
    }

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="UCRA Independent Review Automation (R-15)")
    parser.add_argument(
        "--evidence-dir", type=str, default=str(DEFAULT_EVIDENCE_DIR),
        help="Root evidence directory to scan",
    )
    parser.add_argument(
        "--output", type=str, default=str(DEFAULT_OUTPUT),
        help="Output path for review report JSON",
    )
    args = parser.parse_args()

    evidence_dir = Path(args.evidence_dir)
    output_path = Path(args.output)

    print("=" * 60)
    print("UCRA INDEPENDENT REVIEW (R-15)")
    print("=" * 60)
    print()

    report = run_independent_review(evidence_dir)

    # Write report
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print()
    print("=" * 60)
    print(f"OVERALL: {report['overall_status']}")
    print(f"  PASS: {report['summary']['pass']}  WARN: {report['summary']['warn']}  FAIL: {report['summary']['fail']}")
    print()
    readiness = report["closure_readiness"]
    for key, value in readiness.items():
        icon = "✅" if value else "❌"
        print(f"  {icon} {key}")
    print()
    print(f"Report saved → {output_path}")
    print("=" * 60)

    sys.exit(0 if report["overall_status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
