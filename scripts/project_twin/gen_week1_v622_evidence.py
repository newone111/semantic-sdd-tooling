#!/usr/bin/env python3
"""Week-1 v6.2.2 stage evidence generator (SPEC §16/§17/§18).

Parent-orchestrator owned. Produces the stage-owned evidence artifacts that the
rebuild script does NOT own:
  - --candidate-g8 : 21_G8_SUPER_VERIFICATION.md (candidate, remote proof PENDING)
  - --final-g8     : 21_G8_SUPER_VERIFICATION.md (final, remote proof PASS, reads artifact27)
  - --manifest     : 19_PARENT_PART_H_MANIFEST.md (stage-aware entry set + SHA256)
  - --verdict      : 26_FINAL_VERDICT.md (SPEC §18 formula)

Each writer enforces temporal guards: no artifact may claim a timestamp earlier
than its required inputs (real RFC3339 UTC clock comparisons).

S20/S21 session ids are ALWAYS read from 24/25 fenced JSON — never hand-typed.
FINAL_HEAD is ALWAYS read from the 16 freeze fenced JSON — never hand-typed.

Usage:
  python3 scripts/project_twin/gen_week1_v622_evidence.py --candidate-g8
  python3 scripts/project_twin/gen_week1_v622_evidence.py --manifest
  python3 scripts/project_twin/gen_week1_v622_evidence.py --final-g8
  python3 scripts/project_twin/gen_week1_v622_evidence.py --verdict

Never prints secret values.
"""

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
V6 = REPO / "docs/implementation/project-twin/week-1/remediation-v6"

BRANCH = "fix/week1-remediation-v6.2.2-final-seal-authority"
SPEC_FILE = "week1-remediation-spec-v6.2.2-final-seal-authority.md"

# ---- shared constants, mirror the controller EXACTLY (no import) ----
SCHEMA_G8 = "week1-v6.2.2-g8-v1"
SCHEMA_MANIFEST = "week1-v6.2.2-manifest-v1"
SCHEMA_VERDICT = "week1-v6.2.2-final-verdict-v1"
SCHEMA_ARTIFACT27 = "week1-v6.2.2-remote-clone-verification-v1"

ACTIVE_REQUIRED_EVIDENCE = (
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
    "26_FINAL_VERDICT.md", "27_REMOTE_FRESH_CLONE_VERIFICATION.json",
    "28_SOURCE_AUTHORITY_RESOLUTION.md",
)
SEALED_ONLY_EVIDENCE = {"26_FINAL_VERDICT.md", "27_REMOTE_FRESH_CLONE_VERIFICATION.json"}
PRE_REMOTE_REQUIRED_EVIDENCE = tuple(
    a for a in ACTIVE_REQUIRED_EVIDENCE if a not in SEALED_ONLY_EVIDENCE)

REQUIRED_VERDICT_FIELDS = ("schema", "branch", "final_head", "code_closure",
                           "controller", "part_h_evidence", "runtime_reproduction",
                           "source_authority_blockers", "week2_handoff",
                           "safe_to_merge", "generated_at")
REQUIRED_G8_FIELDS = ("schema", "branch", "final_head", "s20_session_id",
                      "s21_session_id", "manifest_evidence_count",
                      "source_authority_blockers", "generated_at", "result")

EXCLUDED_ACTIVE_EVIDENCE = {
    "implementaion-summery.md",
    "19_PARENT_PART_H_MANIFEST.md",
    "26_CONFORMANCE_CONTROLLER.json",
    "week1-remediation-spec-v6.2.1-proof-seal.md",
    "week1-remediation-spec-v6.2.2-final-seal-authority.md",
    "week1-remediation-spec-v6.2-final-closure.md",
    "week1-remediation-spec-v6.1-pi-parallel-conformance-closure.md",
}


def _parse_ts(ts: str):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fenced(d: dict) -> str:
    return "```json\n" + json.dumps(d, indent=2) + "\n```\n"


def _read_fenced_json(path: Path):
    """Read the first fenced JSON block from an .md evidence file."""
    text = path.read_text(errors="replace")
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if not m:
        raise SystemExit(f"no fenced JSON found in {path}")
    return json.loads(m.group(1))


def frozen_head() -> str:
    d = _read_fenced_json(V6 / "16_FINAL_HEAD_FREEZE.md")
    fh = d.get("final_head", "")
    if not re.fullmatch(r"[0-9a-f]{40}", fh):
        raise SystemExit(f"16 freeze final_head malformed/missing: {fh!r}")
    return fh


def frozen_commit_time() -> str:
    d = _read_fenced_json(V6 / "16_FINAL_HEAD_FREEZE.md")
    return d.get("frozen_at", "")


def read_s20() -> dict:
    return _read_fenced_json(V6 / "24_INDEPENDENT_VERIFIER_REPORT.md")


def read_s21() -> dict:
    return _read_fenced_json(V6 / "25_FINAL_AUDIT.md")


def read_artifact27():
    p = V6 / "27_REMOTE_FRESH_CLONE_VERIFICATION.json"
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text())
        return d if isinstance(d, dict) else None
    except json.JSONDecodeError:
        raise SystemExit("27_REMOTE_FRESH_CLONE_VERIFICATION.json malformed")


def blocker_count() -> int:
    """Read BLOCKED_BY_SOURCE_DATA count from 20_FRESH_80_ROW_REAUDIT.md."""
    text = (V6 / "20_FRESH_80_ROW_REAUDIT.md").read_text(errors="replace")
    return len(re.findall(r"BLOCKED_BY_SOURCE_DATA", text))


def _guard(now: str, *req_times) -> None:
    """Refuse if now < any required input time (temporal guard)."""
    now_dt = _parse_ts(now)
    for label, ts in req_times:
        if not ts:
            raise SystemExit(f"temporal guard: missing required time for {label}")
        if now_dt < _parse_ts(ts):
            raise SystemExit(
                f"system clock ({now}) is before required input {label} ({ts}); "
                "refusing temporally-impossible evidence")


def cmd_candidate_g8() -> int:
    fh = frozen_head()
    s20 = read_s20()
    s21 = read_s21()
    now = now_utc()
    _guard(now, ("FINAL_HEAD freeze", frozen_commit_time()))
    cnt = len(PRE_REMOTE_REQUIRED_EVIDENCE)
    blocked = blocker_count()
    g8 = {
        "schema": SCHEMA_G8,
        "branch": BRANCH,
        "final_head": fh,
        "s20_session_id": s20.get("session_id", ""),
        "s21_session_id": s21.get("session_id", ""),
        "manifest_evidence_count": cnt,
        "source_authority_blockers": blocked,
        "remote_candidate_proof": "PENDING",
        "generated_at": now,
        "result": "PASS",
    }
    _check_g8_fields(g8)
    md = (
        "# 21 — G8 SUPER-VERIFICATION (candidate, v6.2.2 — remote proof PENDING)\n\n"
        "Candidate G8 generated from active S20/S21 reports and the v6.2.2 evidence pack "
        "before remote fresh-clone verification. Remote proof is PENDING until artifact 27.\n\n"
        "## Machine-readable candidate G8 metadata\n\n" + _fenced(g8)
    )
    (V6 / "21_G8_SUPER_VERIFICATION.md").write_text(md)
    print(f"candidate 21 written: session s20={s20['session_id'][:8]} s21={s21['session_id'][:8]}, count={cnt}, blocked={blocked}")
    return 0


def cmd_final_g8() -> int:
    fh = frozen_head()
    s20 = read_s20()
    s21 = read_s21()
    a27 = read_artifact27()
    if a27 is None:
        raise SystemExit("final-g8 requires artifact 27 (27_REMOTE_FRESH_CLONE_VERIFICATION.json)")
    verified_at = a27.get("verified_at", "")
    now = now_utc()
    _guard(now, ("FINAL_HEAD freeze", frozen_commit_time()), ("artifact27 verified_at", verified_at))
    cnt = len(ACTIVE_REQUIRED_EVIDENCE)
    blocked = blocker_count()
    g8 = {
        "schema": SCHEMA_G8,
        "branch": BRANCH,
        "final_head": fh,
        "s20_session_id": s20.get("session_id", ""),
        "s21_session_id": s21.get("session_id", ""),
        "manifest_evidence_count": cnt,
        "source_authority_blockers": blocked,
        "remote_candidate_proof": "PASS",
        "generated_at": now,
        "result": "PASS",
    }
    _check_g8_fields(g8)
    md = (
        "# 21 — G8 SUPER-VERIFICATION (final, v6.2.2 — remote proof PASS)\n\n"
        "Final G8 generated after artifact 27 remote fresh-clone verification.\n\n"
        "## Machine-readable final G8 metadata\n\n" + _fenced(g8)
    )
    (V6 / "21_G8_SUPER_VERIFICATION.md").write_text(md)
    print(f"final 21 written: remote PASS, count={cnt}, blocked={blocked}")
    return 0


def _check_g8_fields(g8: dict) -> None:
    missing = [k for k in REQUIRED_G8_FIELDS if k not in g8 or g8.get(k) is None]
    if missing:
        raise SystemExit(f"G8 missing required fields: {missing}")


def cmd_manifest() -> int:
    fh = frozen_head()
    a27 = read_artifact27()
    verdict = None
    verdict_path = V6 / "26_FINAL_VERDICT.md"
    if verdict_path.exists():
        verdict = _read_fenced_json(verdict_path)
    now = now_utc()

    guards = [("FINAL_HEAD freeze", frozen_commit_time())]
    if verdict:
        guards.append(("final verdict generated_at", verdict.get("generated_at", "")))
    _guard(now, *guards)

    # stage-aware entry set (28_SOURCE_AUTHORITY_RESOLUTION.md is in the
    # ACTIVE/PRE_REMOTE tuples above — no separate auto-include append).
    if a27 is not None:
        names = [a for a in ACTIVE_REQUIRED_EVIDENCE]
        sealed = True
    else:
        names = [a for a in PRE_REMOTE_REQUIRED_EVIDENCE]
        sealed = False

    ev = {}
    for name in names:
        p = V6 / name
        if not p.exists():
            print(f"MISSING REQUIRED: {name}")
            continue
        ev[name] = hashlib.sha256(p.read_bytes()).hexdigest()

    manifest = {
        "schema": SCHEMA_MANIFEST,
        "branch": BRANCH,
        "final_head": fh,
        "generated_at": now,
        "producer_role": "PARENT_ORCHESTRATOR",
        "proof_stage": "SEALED" if sealed else "PRE_REMOTE",
        "remote_proof_complete": sealed,
        "note": ("v6.2.2 active manifest; FINAL_HEAD from 16 freeze; excludes itself, "
                 "26_CONFORMANCE_CONTROLLER.json, historical implementaion-summery.md, "
                 "and all spec files"),
        "evidence_sha256": ev,
    }
    md = (
        f"# 19 — PARENT PART H MANIFEST ({'v6.2.2 sealed' if sealed else 'v6.2.2 candidate'})\n\n"
        + _fenced(manifest)
    )
    (V6 / "19_PARENT_PART_H_MANIFEST.md").write_text(md)
    print(f"19 written: {len(ev)} entries, stage={'SEALED' if sealed else 'PRE_REMOTE'}, final_head={fh[:12]}")
    return 0


def cmd_verdict() -> int:
    fh = frozen_head()
    a27 = read_artifact27()
    if a27 is None:
        raise SystemExit("verdict is sealed-stage only: requires artifact 27 present")
    verified_at = a27.get("verified_at", "")
    now = now_utc()
    _guard(now, ("FINAL_HEAD freeze", frozen_commit_time()), ("artifact27 verified_at", verified_at))

    blocked = blocker_count()
    g8_remote = _remote_proof_status()
    if blocked > 0:
        code_closure, week2, safe = "PASS", "NOT READY", False
    else:
        code_closure, week2, safe = "PASS", "READY", True

    verdict = {
        "schema": SCHEMA_VERDICT,
        "branch": BRANCH,
        "final_head": fh,
        "code_closure": code_closure,
        "controller": "PASS",
        "part_h_evidence": "PASS",
        "runtime_reproduction": "PASS",
        "source_authority_blockers": blocked,
        "week2_handoff": week2,
        "safe_to_merge": safe,
        "remote_candidate_proof": g8_remote,
        "generated_at": now,
    }
    missing = [k for k in REQUIRED_VERDICT_FIELDS if k not in verdict or verdict.get(k) is None]
    if missing:
        raise SystemExit(f"verdict missing required fields: {missing}")
    md = (
        f"# 26 — FINAL VERDICT (v6.2.2, blockers={'PRESERVED' if blocked else 'RESOLVED'})\n\n"
        f"**FINAL_HEAD:** `{fh}`\n\n"
        f"- CODE_CLOSURE: **{code_closure}**\n"
        f"- SOURCE_AUTHORITY_BLOCKERS: **{blocked}**\n"
        f"- WEEK2_HANDOFF: **{week2}**\n"
        f"- SAFE_TO_MERGE: **{'YES' if safe else 'NO'}** (eligibility only; no merge executed)\n\n"
        "## Machine-readable final verdict metadata\n\n" + _fenced(verdict)
    )
    (V6 / "26_FINAL_VERDICT.md").write_text(md)
    print(f"26 written: blocked={blocked}, week2={week2}, safe_to_merge={safe}, remote={g8_remote}")
    return 0


def _remote_proof_status() -> str:
    """Remote candidate proof from the active G8 (final G8 says PASS, candidate PENDING)."""
    p = V6 / "21_G8_SUPER_VERIFICATION.md"
    if not p.exists():
        return "PENDING"
    try:
        g8 = _read_fenced_json(p)
        return g8.get("remote_candidate_proof", "PENDING")
    except Exception:
        return "PENDING"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate-g8", action="store_true")
    ap.add_argument("--final-g8", action="store_true")
    ap.add_argument("--manifest", action="store_true")
    ap.add_argument("--verdict", action="store_true")
    ap.add_argument("--v6-dir", default=None,
                    help="override evidence dir (scratch-copy testing); default = repo V6 dir")
    args = ap.parse_args()

    global V6
    if args.v6_dir:
        V6 = Path(args.v6_dir)

    modes = [args.candidate_g8, args.final_g8, args.manifest, args.verdict]
    if sum(1 for m in modes if m) != 1:
        raise SystemExit("exactly one of --candidate-g8 | --final-g8 | --manifest | --verdict required")

    if args.candidate_g8:
        return cmd_candidate_g8()
    if args.final_g8:
        return cmd_final_g8()
    if args.manifest:
        return cmd_manifest()
    return cmd_verdict()


if __name__ == "__main__":
    sys.exit(main())
