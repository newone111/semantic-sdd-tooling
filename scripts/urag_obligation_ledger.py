#!/usr/bin/env python3
"""Render the URAG v1.6 per-obligation ledger from the approved SPEC.

Read-only over the SPEC and the evidence tree. Writes only the two rendered artifacts
(`OBLIGATION_LEDGER.json` / `.md`) when `--write` is passed; without it, prints.

Usage:
    python3 scripts/urag_obligation_ledger.py            # summary to stdout
    python3 scripts/urag_obligation_ledger.py --write     # regenerate artifacts
    python3 scripts/urag_obligation_ledger.py --owner URAG-320
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "memory-engine" / "tests"))

import urag_obligations as ob  # noqa: E402  # pyright: ignore[reportMissingImports]


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, text=True, capture_output=True, check=False
    ).stdout.strip()


def build_ledger() -> dict:
    records = ob.obligation_ledger()
    return {
        "generated_by": "scripts/urag_obligation_ledger.py",
        "spec_path": ob.SPEC_RELPATH,
        "spec_sha256": ob.spec_sha256(),
        "approved_spec_sha256": ob.APPROVED_SPEC_SHA256,
        "spec_digest_matches_approval": ob.spec_sha256() == ob.APPROVED_SPEC_SHA256,
        "branch": _git("branch", "--show-current"),
        "head": _git("rev-parse", "--short=8", "HEAD"),
        "coverage": ob.coverage(records),
        "obligations": records,
    }


def render(ledger: dict) -> str:
    coverage = ledger["coverage"]
    lines = [
        "# URAG v1.6 — Per-Obligation Acceptance Ledger",
        "",
        f"**SPEC:** `{ledger['spec_sha256']}` "
        f"({'matches' if ledger['spec_digest_matches_approval'] else 'DOES NOT MATCH'} approval)",
        f"**Branch:** `{ledger['branch']}` **HEAD:** `{ledger['head']}`",
        f"**Obligations:** {coverage['evidenced']}/{coverage['total']} evidenced, "
        f"{coverage['outstanding']} outstanding across {coverage['distinct_owners']} owner TODOs",
        "",
        "An obligation is `EVIDENCED` only when its SPEC-declared directory holds both an",
        "asserting positive and an asserting negative IC receipt at the required tier. A",
        "directory's existence, a TODO's own `STATUS.json`, an HTTP 200 or a mock is never",
        "evidence here. This ledger records contract evidence; it does not assert live",
        "runtime behaviour.",
        "",
        "## Coverage by family",
        "",
        "| Family | Total | Evidenced | Outstanding |",
        "|---|---|---|---|",
    ]
    for family, tally in coverage["by_family"].items():
        lines.append(
            f"| {family} | {tally['total']} | {tally['evidenced']} | {tally['outstanding']} |"
        )
    lines += [
        "",
        "## Coverage by owner TODO",
        "",
        "| Owner | Total | Evidenced | Outstanding |",
        "|---|---|---|---|",
    ]
    for owner, tally in coverage["by_owner"].items():
        lines.append(
            f"| {owner} | {tally['total']} | {tally['evidenced']} | {tally['outstanding']} |"
        )

    lines += [
        "",
        "## Evidence states",
        "",
        "| State | Count |",
        "|---|---|",
    ]
    for state, count in coverage["by_state"].items():
        lines.append(f"| `{state}` | {count} |")

    lines += [
        "",
        "## Obligations",
        "",
        "| Requirement | Owner | Tier | Evidence state | Statement |",
        "|---|---|---|---|---|",
    ]
    for record in ledger["obligations"]:
        statement = record["statement"].replace("|", "\\|")
        if len(statement) > 150:
            statement = statement[:147] + "…"
        tier = record["required_tier"] + ("+browser" if record["browser"] else "")
        lines.append(
            f"| `{record['req_id']}` | {record['owner']} | {tier} | "
            f"{record['evidence_state']} | {statement} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="regenerate the artifacts")
    parser.add_argument("--owner", help="filter to one owner TODO")
    parser.add_argument("--json", action="store_true", help="print the ledger JSON")
    args = parser.parse_args()

    ledger = build_ledger()
    if args.owner:
        ledger["obligations"] = [
            r for r in ledger["obligations"] if r["owner"] == args.owner
        ]
        ledger["coverage"] = ob.coverage(ledger["obligations"])

    if args.json:
        print(json.dumps(ledger, indent=2, ensure_ascii=False))
    else:
        print(render(ledger))

    if args.write:
        target = ob.EVIDENCE_ROOT
        (target / "OBLIGATION_LEDGER.json").write_text(
            json.dumps(build_ledger(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (target / "OBLIGATION_LEDGER.md").write_text(
            render(build_ledger()), encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
