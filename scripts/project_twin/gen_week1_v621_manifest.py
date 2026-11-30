#!/usr/bin/env python3
"""Generate 19_PARENT_PART_H_MANIFEST.md for v6.2.1 (S17/S20 stages).

Deterministic one-state manifest:
- FINAL_HEAD read from the 16 freeze fenced JSON (authoritative), so re-running
  after evidence-only commits never needs a script edit (no freeze invalidation).
- Active evidence = required artifact list + any auto artifact (e.g.
  27_REMOTE_FRESH_CLONE_VERIFICATION.json) when present.
- Excluded always: the manifest itself, 26_CONFORMANCE_CONTROLLER.json
  (controller-written, overwritten each run), historical implementaion-summery.md.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

V6 = Path("docs/implementation/project-twin/week-1/remediation-v6")
BRANCH = "fix/week1-remediation-v6.2.1-proof-seal"

EXCLUDE = {"19_PARENT_PART_H_MANIFEST.md", "26_CONFORMANCE_CONTROLLER.json",
           "implementaion-summery.md", "week1-remediation-spec-v6.2.1-proof-seal.md",
           "week1-remediation-spec-v6.2-final-closure.md",
           "week1-remediation-spec-v6.1-pi-parallel-conformance-closure.md"}

# Active required evidence artifacts (no spec files, no historical summary).
REQUIRED = [
    "00_EXECUTION_IDENTITY.md", "01_REVIEW_FINDINGS_BINDING.md",
    "02_BASELINE_DIFF_AUDIT.md", "03_CLOSURE_LEDGER.json",
    "04_PREMUTATION_INDEPENDENT_AUDIT.md", "05_SECURITY_REMEDIATION.md",
    "06_RECONCILE_PROOF.md", "07_RELATIONSHIP_AUTHORITY_PROOF.md",
    "08_ASSERTION_HISTORY_PROOF.md", "09_CONCURRENCY_LOCKING_PROOF.md",
    "10_SCHEMA_BOOTSTRAP_PROOF.md", "11_FRESHNESS_PROOF.md",
    "12_ERP_CURSOR_PROOF.md", "13_ARISH_CODE_AUTHORITY_PROOF.md",
    "14_IFC_RETRY_DURABILITY_PROOF.md", "15_CONTROLLER_TEST_REPORT.md",
    "16_FINAL_HEAD_FREEZE.md", "17_RUNTIME_REPRODUCTION.md",
    "18_FULL_TEST_RESULTS.md", "18_TEST_SUMMARY.json",
    "20_FRESH_80_ROW_REAUDIT.md", "21_G8_SUPER_VERIFICATION.md",
    "22_POST_V5_HIGH_RISK_TIGHTENING.md", "23_SOURCE_AUTHORITY_BLOCKERS.md",
    "24_INDEPENDENT_VERIFIER_REPORT.md", "25_FINAL_AUDIT.md",
    "26_FINAL_VERDICT.md",
]

# Auto-included once they exist (created in later stages).
AUTO = ["27_REMOTE_FRESH_CLONE_VERIFICATION.json"]


def _frozen_head() -> str:
    text = (V6 / "16_FINAL_HEAD_FREEZE.md").read_text(errors="replace")
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        d = json.loads(m.group(1))
        fh = d.get("final_head", "")
        if re.fullmatch(r"[0-9a-f]{40}", fh):
            return fh
    m = re.search(r"([0-9a-f]{40})", text)
    if m:
        return m.group(1)
    raise SystemExit("cannot read FINAL_HEAD from 16 freeze fenced JSON")


def main() -> int:
    fh = _frozen_head()
    names = list(REQUIRED)
    for a in AUTO:
        if (V6 / a).exists() and a not in names:
            names.append(a)

    ev = {}
    for name in names:
        p = V6 / name
        if not p.exists():
            print(f"MISSING REQUIRED: {name}")
            continue
        ev[name] = hashlib.sha256(p.read_bytes()).hexdigest()

    manifest = {
        "schema": "week1-v6.2.1-manifest-v1",
        "branch": BRANCH,
        "final_head": fh,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "producer_role": "PARENT_ORCHESTRATOR",
        "note": ("v6.2.1 active manifest; FINAL_HEAD from 16 freeze; excludes itself, "
                 "26_CONFORMANCE_CONTROLLER.json, and historical implementaion-summery.md"),
        "evidence_sha256": ev,
    }

    md = "# 19 — PARENT PART H MANIFEST (v6.2.1 active)\n\n```json\n" \
         + json.dumps(manifest, indent=2) + "\n```\n"
    (V6 / "19_PARENT_PART_H_MANIFEST.md").write_text(md)
    print(f"19 written: {len(ev)} entries, final_head={fh[:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
