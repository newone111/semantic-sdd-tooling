#!/usr/bin/env python3
"""AC-02 adversarial mutation receipt for the URAG per-obligation gate.

The execution contract (RCV-03 §4 / AC-02) requires that a known-broken implementation
CANNOT produce a passing gate. This script proves that mechanically: it applies one
surgical mutation at a time to a real artifact, runs the obligation gate, records the raw
exit code, and restores the artifact from git. The clean tree is then run once more to
prove there is no false STOP, and the mutation set is re-diffed to prove nothing was left
modified.

This is deliberately NOT a pytest test. It mutates tracked files on disk; a test that
does so would corrupt concurrent runs and would itself be the defect it hunts. It is an
operator-invoked receipt whose output (`MUTATION_RECEIPT.json`) is evidence.

Usage:
    python3 scripts/urag_mutation_receipt.py

Exit status: 0 only when every mutant is REJECTED and the clean run PASSES.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_ROOT = REPO_ROOT / ".evidence" / "graph-rag-unified" / "v1.6"
DAG_PATH = EVIDENCE_ROOT / "DAG_STATE.json"
RECEIPT_PATH = EVIDENCE_ROOT / "MUTATION_RECEIPT.json"

GATE_RELPATH = "memory-engine/tests/test_urag_obligation_contract.py"


def run_gate_in(root: Path) -> tuple[int, str]:
    """Run the obligation gate at `root`.

    The test path is resolved RELATIVE TO THE GATE'S OWN CWD. Resolving it from the repo
    root while running in `<root>/memory-engine` made pytest exit 4 ("file or directory
    not found") and the receipt misread that usage error as a clean PASS. A harness bug
    that converts "I ran nothing" into "PASS" is the false-DONE class this receipt hunts.
    """
    proc = subprocess.run(
        [
            sys.executable, "-m", "pytest",
            "tests/test_urag_obligation_contract.py",
            "-q", "--no-header", "-p", "no:cacheprovider",
        ],
        cwd=root / "memory-engine", text=True, capture_output=True,
    )
    output = (proc.stdout + proc.stderr).strip().splitlines()
    tail = "\n".join(output[-6:])
    # Exit 4 is pytest's usage error: no test executed, so no verdict was produced.
    if proc.returncode == 4:
        tail = "USAGE_ERROR_NO_TESTS_RAN\n" + tail
    return proc.returncode, tail


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


# --------------------------------------------------------------------- mutants
def _mutate_remove_artifact_sha256(workspace: Path) -> None:
    """Strip `artifact_sha256` from the E-MAN-002 identity the SPEC requires.

    The SPEC's own statement is the closed-world source: if the required identity field
    disappears from it, a gate that still passes is not checking the identity contract.
    """
    target = _spec_copy(workspace)
    text = _read(target)
    assert "artifact_sha256" in text, "mutant precondition changed"
    _write(target, text.replace("artifact_sha256", "artifact_hash"))


def _mutate_downgrade_tier_floor(workspace: Path) -> None:
    """Accept a receipt below the declared tier — the wrong-tier substitution (AC-02)."""
    target = workspace / "memory-engine" / "tests" / "urag_obligations.py"
    text = _read(target)
    text = text.replace(
        "    if TIER_ORDER[recorded_tier] < TIER_ORDER[expected_tier]:",
        "    if False:",
    )
    _write(target, text)


def _mutate_accept_empty_assertions(workspace: Path) -> None:
    """Neutralise the receipt validator into `return ""` — the false-DONE one-liner.

    This is the mutation that reproduces the ORIGINAL C12 defect at the predicate level: a
    single-line edit that turns every receipt, including an empty or one-sided one, into
    acceptance. `test_no_obligation_predicate_can_be_neutralised_into_a_pass` must catch
    it by calling the predicate, not by noticing the function exists.
    """
    target = workspace / "memory-engine" / "tests" / "urag_obligations.py"
    text = _read(target)
    start = text.index("def _receipt_problem(")
    body_start = text.index("):", start) + len("):")
    end = text.index("def obligation_evidence_state(", body_start)
    mutated = (
        text[:body_start]
        + '\n    """Neutralised by an AC-02 mutant."""\n    return ""\n\n\n'
        + text[end:]
    )
    assert "Neutralised by an AC-02 mutant" in mutated
    _write(target, mutated)


def _mutate_accept_negative_only(workspace: Path) -> None:
    """Accept a one-sided pair: the negative falsifier alone."""
    target = workspace / "memory-engine" / "tests" / "urag_obligations.py"
    text = _read(target)
    text = text.replace(
        "        (POSITIVE_RECEIPT, MISSING_POSITIVE),",
        "        (NEGATIVE_RECEIPT, MISSING_POSITIVE),",
    )
    _write(target, text)


def _mutate_accept_http_status_only(workspace: Path) -> None:
    """Accept an HTTP status as behavioural proof (SPEC §4: never equivalent to B3/B4)."""
    target = workspace / "memory-engine" / "tests" / "urag_obligations.py"
    text = _read(target)
    text = text.replace(
        '        return f"{NON_ASSERTING}:{payload[\'evidence_kind\']} is not acceptance"',
        "        return \"\"",
    )
    _write(target, text)


# The SPEC's location, stated once so a mutant can address the workspace copy without
# importing the module it is mutating.
SPEC_RELPATH = (
    "docs/implementation/project-twin/Full commercial/CORE_ENGINE_2_8/"
    "RAG and GrapgRAG fixes/"
    "SPEC_ARISH_V5_UNIFIED_GRAPHRAG_RECOVERY_MIGRATION_MASTER_v1.6_EMBEDDING_MANIFEST_COMPLETE.md"
)


def _spec_copy(workspace: Path) -> Path:
    """Path of the mutable SPEC copy inside the isolated workspace."""
    return workspace / SPEC_RELPATH


def _mutate_spec_row_removed(workspace: Path) -> None:
    """Delete one normative obligation row: the omitted-requirement mutation (AC-02)."""
    target = _spec_copy(workspace)
    lines = _read(target).splitlines(keepends=True)
    removed = False
    for index, line in enumerate(lines):
        if line.startswith("| REQ-URAG-UI-007 |"):
            del lines[index]
            removed = True
            break
    assert removed, "mutant precondition: UI-007 row not found"
    _write(target, "".join(lines))


def _mutate_spec_evidence_path_removed(workspace: Path) -> None:
    """Blank one obligation's declared evidence path: the no-oracle mutation (AC-01)."""
    target = _spec_copy(workspace)
    lines = _read(target).splitlines(keepends=True)
    mutated = False
    for index, line in enumerate(lines):
        if line.startswith("| REQ-URAG-EMB-018 |"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            cells[7] = "no evidence path"
            lines[index] = "| " + " | ".join(cells) + " |\n"
            mutated = True
            break
    assert mutated, "mutant precondition: EMB-018 row not found"
    _write(target, "".join(lines))


MUTANTS = (
    ("M01_accept_http_status_only", _mutate_accept_http_status_only),
    ("M02_accept_tier_downgrade", _mutate_downgrade_tier_floor),
    ("M03_accept_empty_assertions", _mutate_accept_empty_assertions),
    ("M04_accept_negative_only_pair", _mutate_accept_negative_only),
    ("M05_omit_obligation_row", _mutate_spec_row_removed),
    ("M06_identity_field_dropped", _mutate_remove_artifact_sha256),
    ("M07_obligation_without_oracle", _mutate_spec_evidence_path_removed),
)


def main() -> int:
    tracked = ["memory-engine/tests/urag_obligations.py", GATE_RELPATH]
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--", *tracked],
        cwd=REPO_ROOT, text=True, capture_output=True, check=True,
    ).stdout.strip()
    if dirty:
        print("REFUSING: mutation targets already modified:\n" + dirty, file=sys.stderr)
        return 2

    results: list[dict] = []

    clean_code, clean_tail = run_gate_in(REPO_ROOT)
    results.append(
        {
            "mutant": "M00_clean_fixture",
            "expected": "PASS",
            "exit": clean_code,
            "verdict": "PASS" if clean_code == 0 else "FALSE_STOP",
            "tail": clean_tail,
        }
    )

    for name, mutation in MUTANTS:
        workspace = Path(tempfile.mkdtemp(prefix=f"urag-mut-{name}-"))
        try:
            # Copy the whole tree the gate reads so the mutation is isolated and the real
            # artifacts are never touched.
            for part in ("memory-engine/tests", "scripts", ".evidence", "docs"):
                src = REPO_ROOT / part
                if src.exists():
                    dest = workspace / part
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(src, dest, dirs_exist_ok=True)
            mutation(workspace)
            code, tail = run_gate_in(workspace)
            results.append(
                {
                    "mutant": name,
                    "expected": "FAIL",
                    "exit": code,
                    "verdict": "REJECTED" if code != 0 else "FALSE_PASS",
                    "tail": tail,
                }
            )
        finally:
            shutil.rmtree(workspace, ignore_errors=True)

    after = subprocess.run(
        ["git", "status", "--porcelain", "--", *tracked],
        cwd=REPO_ROOT, text=True, capture_output=True, check=True,
    ).stdout.strip()

    ok = (
        all(r["verdict"] == "REJECTED" for r in results if r["mutant"] != "M00_clean_fixture")
        and next(r for r in results if r["mutant"] == "M00_clean_fixture")["verdict"] == "PASS"
        and after == ""
    )

    receipt = {
        "gate": GATE_RELPATH,
        "spec_sha256": _spec_sha(),
        "head": subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True, capture_output=True, check=True
        ).stdout.strip(),
        "results": results,
        "working_tree_clean_of_mutations": after == "",
        "verdict": "PASS" if ok else "FAIL",
        "false_stop": any(r["verdict"] == "FALSE_STOP" for r in results),
        "usage_errors": [
            r["mutant"] for r in results if "USAGE_ERROR_NO_TESTS_RAN" in r.get("tail", "")
        ],
    }
    RECEIPT_PATH.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    for record in results:
        print(f"{record['mutant']:34} expected={record['expected']:4} "
              f"exit={record['exit']:3} -> {record['verdict']}")
    print(f"\nmutations left behind: {'NONE' if after == '' else after}")
    print(f"verdict: {receipt['verdict']}")
    print(f"receipt: {RECEIPT_PATH.relative_to(REPO_ROOT)}")
    return 0 if ok else 1


def _spec_sha() -> str:
    return hashlib.sha256((REPO_ROOT / SPEC_RELPATH).read_bytes()).hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())
