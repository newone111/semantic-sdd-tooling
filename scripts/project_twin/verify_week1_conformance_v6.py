"""Week-1 v6.2.1 conformance controller (V621-001..007, supersedes v6.2).

Machine-readable verification — NO substring proof, NO optimistic default counts.

Parses authoritative structured inputs:
  - docs/.../remediation-v6/03_CLOSURE_LEDGER.json       (closure state)
  - docs/.../remediation-v6/20_FRESH_80_ROW_REAUDIT.md   (fresh 80-row audit)
  - docs/.../remediation-v6/19_PARENT_PART_H_MANIFEST.md (evidence artifact manifest + SHA256)
  - docs/.../remediation-v6/16_FINAL_HEAD_FREEZE.md      (frozen FINAL_HEAD + metadata)
  - docs/.../remediation-v6/17_RUNTIME_REPRODUCTION.md   (runtime identity + metadata)
  - docs/.../remediation-v6/00_EXECUTION_IDENTITY.md     (parent session id + execution branch)
  - docs/.../remediation-v6/18_TEST_SUMMARY.json         (STRUCTURED test-result authority)
  - docs/.../remediation-v6/24_INDEPENDENT_VERIFIER_REPORT.md (S20, with fenced role metadata)
  - docs/.../remediation-v6/25_FINAL_AUDIT.md            (S21, with fenced role metadata)
  - docs/.../remediation-v6/26_FINAL_VERDICT.md          (final verdict, fenced metadata)

v6.2.1 gates (V621-001..007):
  1. exact 80-row requirement identity set (REM-R3-* canonical, no R3-* aliases)
  2. mandatory suite gate: twin-core, adapters, twin-ifc, controller-adversarial
     + mandatory check: credential-static
  3. S20/S21 branch identity: target_branch == execution_branch
  4. ledger top-level schema/spec/branch/final_head; per-entry final_head coherence
  5. proof-path existence + git-tracked (seam for temp trees) + manifest-inclusion
  6. freeze/runtime metadata: fenced JSON, branch/final_head/test_summary_sha256
  7. temporal validity: timestamps >= FINAL_HEAD commit time; S21 >= S20
  8. verdict coherence: blocker count, code_closure, week2_handoff/safe_to_merge
  9. manifest contract: self-exclusion, historical exclusion, hash validation
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
V6 = REPO / "docs/implementation/project-twin/week-1/remediation-v6"

LEDGER = V6 / "03_CLOSURE_LEDGER.json"
AUDIT = V6 / "20_FRESH_80_ROW_REAUDIT.md"
MANIFEST = V6 / "19_PARENT_PART_H_MANIFEST.md"
FREEZE = V6 / "16_FINAL_HEAD_FREEZE.md"
RUNTIME = V6 / "17_RUNTIME_REPRODUCTION.md"
IDENTITY = V6 / "00_EXECUTION_IDENTITY.md"
TEST_SUMMARY = V6 / "18_TEST_SUMMARY.json"
S20_REPORT = V6 / "24_INDEPENDENT_VERIFIER_REPORT.md"
S21_REPORT = V6 / "25_FINAL_AUDIT.md"
FINAL_VERDICT = V6 / "26_FINAL_VERDICT.md"

ALLOWED_VERDICTS = {
    "CONFORMANT", "VERIFIED", "DONE",
    "NON_CONFORMANT", "UNPROVEN", "BLOCKED",
    "BLOCKED_BY_SOURCE_DATA", "BLOCKED_BY_RUNTIME_AUTHORITY",
    "BLOCKED_BY_DESIGN_CONTRADICTION", "NOT_STARTED", "IN_PROGRESS",
    "IMPLEMENTED_UNVERIFIED",
}

REQUIRED_REQUIREMENT_IDS = (
    tuple(f"W1-R{i:03d}" for i in range(1, 29))
    + tuple(f"REM-R{i:03d}" for i in range(1, 25))
    + tuple(f"REM-R3-{i:03d}" for i in range(1, 29))
)
assert len(REQUIRED_REQUIREMENT_IDS) == 80, "identity set must be exactly 80"

NONTERMINAL_VERDICTS = {"UNPROVEN", "NOT_STARTED", "IN_PROGRESS", "IMPLEMENTED_UNVERIFIED"}
BLOCKED_VERDICTS = {
    "BLOCKED", "BLOCKED_BY_SOURCE_DATA",
    "BLOCKED_BY_RUNTIME_AUTHORITY", "BLOCKED_BY_DESIGN_CONTRADICTION",
}
CONFORMANT_VERDICTS = {"CONFORMANT", "VERIFIED", "DONE"}
PROHIBITED_VERDICTS = {"PROHIBITED", "UNKNOWN"}

REQUIRED_LEDGER_IDS = (
    ["C0.1", "C0.2"] + [f"C{i}" for i in range(1, 15)]
    + ["POST_V5_HIGH_RISK_TIGHTENING", "SOURCE_AUTHORITY_CLASSIFICATION"]
)

REQUIRED_ROOT_ARTIFACTS = (
    "00_EXECUTION_IDENTITY.md", "01_REVIEW_FINDINGS_BINDING.md",
    "02_BASELINE_DIFF_AUDIT.md", "03_CLOSURE_LEDGER.json",
    "04_PREMUTATION_INDEPENDENT_AUDIT.md", "05_SECURITY_REMEDIATION.md",
    "16_FINAL_HEAD_FREEZE.md", "17_RUNTIME_REPRODUCTION.md",
    "18_FULL_TEST_RESULTS.md", "18_TEST_SUMMARY.json",
    "19_PARENT_PART_H_MANIFEST.md", "20_FRESH_80_ROW_REAUDIT.md",
    "21_G8_SUPER_VERIFICATION.md", "22_POST_V5_HIGH_RISK_TIGHTENING.md",
    "23_SOURCE_AUTHORITY_BLOCKERS.md", "24_INDEPENDENT_VERIFIER_REPORT.md",
    "25_FINAL_AUDIT.md", "26_FINAL_VERDICT.md",
)

MANDATORY_SUITES = {"twin-core", "adapters", "twin-ifc", "controller-adversarial"}
MANDATORY_CHECKS = {"credential-static"}

HISTORICAL_SUMMARY = "implementaion-summery.md"
TRACKING_SEAM_ENV = "TWIN_TRACKED_PATHS"
TRACKING_SEAM_FILE = ".tracked_paths"
COMMIT_TIME_ENV = "TWIN_TEST_COMMIT_TIME"
ARTIFACT27_ANCESTOR_ENV = "TWIN_TEST_ARTIFACT27_ANCESTOR"

# ---- v6.2.2 constants (P622-005..009) ----
BRANCH_V622 = "fix/week1-remediation-v6.2.2-final-seal-authority"
SPEC_V622 = "week1-remediation-spec-v6.2.2-final-seal-authority.md"
LEDGER_SCHEMA_V622 = "week1-v6.2.2-closure-ledger-v1"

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
ARTIFACT27 = V6 / "27_REMOTE_FRESH_CLONE_VERIFICATION.json"
G8_FILE = V6 / "21_G8_SUPER_VERIFICATION.md"

REQUIRED_FREEZE_FIELDS = ("schema", "branch", "final_head", "frozen_at",
                          "code_config_review", "test_summary_sha256")
REQUIRED_VERDICT_FIELDS = ("schema", "branch", "final_head", "code_closure",
                           "controller", "part_h_evidence", "runtime_reproduction",
                           "source_authority_blockers", "week2_handoff",
                           "safe_to_merge", "generated_at")
REQUIRED_G8_FIELDS = ("schema", "branch", "final_head", "s20_session_id",
                      "s21_session_id", "manifest_evidence_count",
                      "source_authority_blockers", "generated_at", "result")
REQUIRED_ARTIFACT27_FIELDS = ("schema", "branch", "final_head",
                              "remote_head_verified", "verified_at", "result",
                              "working_tree_clean", "credential_static_exit",
                              "controller_exit", "manifest_mismatches")

EXCLUDED_ACTIVE_EVIDENCE = {
    HISTORICAL_SUMMARY,
    "19_PARENT_PART_H_MANIFEST.md",
    "26_CONFORMANCE_CONTROLLER.json",
    "week1-remediation-spec-v6.2.1-proof-seal.md",
    "week1-remediation-spec-v6.2.2-final-seal-authority.md",
    "week1-remediation-spec-v6.2-final-closure.md",
    "week1-remediation-spec-v6.1-pi-parallel-conformance-closure.md",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _git_head() -> str:
    try:
        out = subprocess.run(
            ["git", "log", "-1", "--format=%H", "--", ".",
             ":(exclude)docs/implementation/project-twin/week-1/remediation-v6/**"],
            capture_output=True, text=True, cwd=REPO, timeout=10,
        ).stdout.strip()
        if re.fullmatch(r"[0-9a-f]{40}", out):
            return out
        return "unknown"
    except Exception:
        return "unknown"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _final_head_from_freeze() -> str | None:
    if not FREEZE.exists():
        return None
    fj = _fenced_json(FREEZE)
    if fj and fj.get("final_head"):
        return fj["final_head"]
    for line in FREEZE.read_text(errors="replace").splitlines():
        m = re.search(r"([0-9a-f]{40})", line)
        if m:
            return m.group(1)
    return None


def _fenced_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    text = path.read_text(errors="replace")
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if not m:
        return None
    try:
        val = json.loads(m.group(1))
        return val if isinstance(val, dict) else None
    except json.JSONDecodeError:
        return None


def _parse_audit_rows() -> list[dict]:
    if not AUDIT.exists():
        return []
    text = AUDIT.read_text(errors="replace")
    rows = []
    in_table = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("|") and "row_id" in line.lower():
            in_table = True
            continue
        if line.startswith("|") and in_table:
            if set(line.replace("|", "").replace("-", "").replace(" ", "")) == set():
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 7:
                rows.append({
                    "row_id": cells[0], "requirement": cells[1], "verdict": cells[2],
                    "code_evidence": cells[3], "negative_evidence": cells[4],
                    "runtime_evidence": cells[5], "evidence_hash": cells[6],
                    "final_head": cells[7] if len(cells) > 7 else "",
                    "runtime_identity": cells[8] if len(cells) > 8 else "",
                    "role": cells[9] if len(cells) > 9 else "",
                })
    return rows


def _verify_manifest(manifest: dict) -> list[str]:
    problems = []
    for rel, digest in (manifest.get("evidence_sha256") or {}).items():
        p = V6 / rel
        if not p.exists():
            problems.append(f"manifest evidence missing: {rel}")
            continue
        if _sha256(p) != digest:
            problems.append(f"manifest hash mismatch: {rel}")
    return problems


def _is_git_tracked(path_rel: str) -> bool:
    """True iff path is tracked by git. path_rel may be a full repo-relative path
    (production ledger proof paths are bare filenames relative to V6, joined to
    repo-relative before this call) or a bare filename (temp-tree seam format).
    """
    try:
        r = subprocess.run(
            ["git", "ls-files", "--error-unmatch", path_rel],
            cwd=REPO, capture_output=True, text=True, timeout=5,
        )
        if r.returncode == 0:
            return True
        # A bare filename never matches from repo root; try the V6-relative join.
        if "/" not in path_rel:
            joined = str((V6 / path_rel).relative_to(REPO))
            r2 = subprocess.run(
                ["git", "ls-files", "--error-unmatch", joined],
                cwd=REPO, capture_output=True, text=True, timeout=5,
            )
            if r2.returncode == 0:
                return True
        if r.returncode == 1 and "not found" not in r.stderr.lower():
            return False
    except Exception:
        pass
    seam = os.environ.get(TRACKING_SEAM_ENV)
    if seam:
        names = seam.split("\n") if "\n" in seam else seam.split(",")
        if path_rel in names:
            return True
        if "/" in path_rel:
            return os.path.basename(path_rel) in names
    seam_file = REPO / TRACKING_SEAM_FILE
    if seam_file.exists():
        tracked = set(seam_file.read_text().strip().splitlines())
        if path_rel in tracked:
            return True
        if "/" in path_rel:
            return os.path.basename(path_rel) in tracked
    return False


def _get_commit_time() -> datetime | None:
    frozen = _final_head_from_freeze()
    if not frozen:
        return None
    try:
        r = subprocess.run(
            ["git", "show", "-s", "--format=%cI", frozen],
            cwd=REPO, capture_output=True, text=True, timeout=5,
        )
        ts = r.stdout.strip()
        if ts and re.match(r"\d{4}-\d{2}-\d{2}T", ts):
            return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        pass
    ts = os.environ.get(COMMIT_TIME_ENV)
    if ts:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return None


def _parse_rfc3339(ts_str: str) -> datetime | None:
    if not ts_str:
        return None
    try:
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _load_json_file(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else None
    except (json.JSONDecodeError, ValueError):
        return None


def _parse_artifact27() -> dict | None:
    return _load_json_file(ARTIFACT27)


def _has_git() -> bool:
    try:
        r = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=REPO,
                           capture_output=True, text=True, timeout=5)
        return r.returncode == 0
    except Exception:
        return False


def _git_commit_exists(sha: str) -> bool:
    try:
        r = subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"],
                           cwd=REPO, capture_output=True, text=True, timeout=10)
        return r.returncode == 0
    except Exception:
        return False


def _candidate_verified(candidate: str) -> bool:
    """Sealed gate: candidate SHA exists in git and is an ancestor of branch HEAD.
    Temp trees (no git) consult the TWIN_TEST_ARTIFACT27_ANCESTOR seam."""
    if _has_git():
        if not re.fullmatch(r"[0-9a-f]{40}", candidate):
            return False
        if not _git_commit_exists(candidate):
            return False
        try:
            head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO,
                                  capture_output=True, text=True, timeout=10).stdout.strip()
            if not re.fullmatch(r"[0-9a-f]{40}", head):
                return False
            r = subprocess.run(["git", "merge-base", "--is-ancestor", candidate, head],
                               cwd=REPO, capture_output=True, text=True, timeout=10)
            return r.returncode == 0
        except Exception:
            return False
    return os.environ.get(ARTIFACT27_ANCESTOR_ENV, "no") == "yes"


def _candidate_commit_time(candidate: str) -> datetime | None:
    if _has_git():
        try:
            r = subprocess.run(["git", "show", "-s", "--format=%cI", candidate],
                               cwd=REPO, capture_output=True, text=True, timeout=10)
            ts = r.stdout.strip()
            if re.match(r"\d{4}-\d{2}-\d{2}T", ts):
                return datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except Exception:
            pass
        return None
    ts = os.environ.get(COMMIT_TIME_ENV)
    if ts:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return None


def _parse_test_summary() -> dict:
    if not TEST_SUMMARY.exists():
        return {"missing": True}
    try:
        data = json.loads(TEST_SUMMARY.read_text())
    except json.JSONDecodeError:
        return {"invalid": True}
    if not isinstance(data, dict):
        return {"invalid": True}
    if not isinstance(data.get("suites"), list):
        return {"invalid": True}
    if not isinstance(data.get("checks"), list):
        data["checks"] = []
    return data


def _parse_role_metadata() -> tuple[dict | None, dict | None, list[str]]:
    s20 = _fenced_json(S20_REPORT)
    s21 = _fenced_json(S21_REPORT)
    problems = []

    def _check(role_label, md, path_name):
        if md is None:
            return f"{path_name} missing fenced role metadata"
        missing = [k for k in ("producer_role", "session_id", "target_branch", "final_head", "timestamp")
                   if not md.get(k)]
        if missing:
            return f"{path_name} missing metadata fields: {missing}"
        if md.get("producer_role") != role_label:
            return f"{path_name} producer_role must be {role_label}, got {md.get('producer_role')!r}"
        return None

    for label, md, name in (("INDEPENDENT_VERIFIER", s20, "24_INDEPENDENT_VERIFIER_REPORT.md"),
                            ("FINAL_AUDITOR", s21, "25_FINAL_AUDIT.md")):
        p = _check(label, md, name)
        if p:
            problems.append(p)
    return s20, s21, problems


# ---------------------------------------------------------------------------
# Main controller
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["pre-remote", "sealed"], default="pre-remote")
    args = ap.parse_args()
    sealed = args.stage == "sealed"

    # ---- V621-002: read execution_branch from 00 identity ----
    execution_branch = ""
    if IDENTITY.exists():
        fj = _fenced_json(IDENTITY)
        if fj and fj.get("execution_branch"):
            execution_branch = fj["execution_branch"]

    result = {
        "controller": "verify_week1_conformance_v6",
        "spec": "v6.2.2",
        "proof_stage": "SEALED" if sealed else "PRE_REMOTE",
        "remote_proof_complete": sealed,
        "execution_branch": execution_branch,
        "final_head": _git_head(),
        "frozen_final_head": _final_head_from_freeze(),
        "conformant": 0, "non_conformant": 0, "unproven": 0, "blocked": 0,
        "unknown": 0, "prohibited": 0, "deviations": 0,
        "hash_mismatch": 0, "stale_evidence": 0,
        "failed_tests": 0, "skipped_xfail": 0,
        "missing_suites": 0, "missing_checks": 0,
        "identity_set": "OK", "role_separation": "OK",
        "ledger_identity": "OK", "runtime_identity": "OK",
        "verdict_coherence": "OK",
        "g8_valid": "OK",
        "manifest_complete": "OK",
        "artifact27_complete": "OK",
        "timestamp_gate": "OK",
        "merge_ready": False,
        "week2_handoff": "NOT READY",
        "code_closure": "FAIL",
        "exit": 1, "reasons": [],
    }

    # ---- inputs ----
    if not LEDGER.exists():
        result["reasons"].append("03_CLOSURE_LEDGER.json missing")
        _emit(result)
        return 1
    ledger = json.loads(LEDGER.read_text())
    entries = {e["id"]: e for e in ledger.get("entries", [])}
    rows = _parse_audit_rows()

    # ==================================================================
    # V621-003: Ledger identity
    # ==================================================================
    frozen = result["frozen_final_head"]
    ledger_ok = True
    if ledger.get("schema") != LEDGER_SCHEMA_V622:
        result["ledger_identity"] = "FAIL"
        result["reasons"].append(f"ledger schema = {ledger.get('schema')!r} (expected {LEDGER_SCHEMA_V622})")
        ledger_ok = False
    if ledger.get("spec") != SPEC_V622:
        result["ledger_identity"] = "FAIL"
        result["reasons"].append(f"ledger spec mismatch: {ledger.get('spec')!r}")
        ledger_ok = False
    if ledger.get("execution_branch") != execution_branch:
        result["ledger_identity"] = "FAIL"
        result["reasons"].append(f"ledger branch mismatch: {ledger.get('execution_branch')!r}")
        ledger_ok = False
    if frozen and ledger.get("final_head") != frozen:
        result["ledger_identity"] = "FAIL"
        result["reasons"].append("ledger final_head mismatch")
        ledger_ok = False

    # ---- Gate 1: exact 80-row identity set ----
    req_ids = [r["requirement"].strip() for r in rows]
    expected = list(REQUIRED_REQUIREMENT_IDS)
    if len(rows) != 80:
        result["identity_set"] = "FAIL"
        result["reasons"].append(f"80-row audit count = {len(rows)} (expected 80)")
    missing_ids = [i for i in expected if i not in req_ids]
    if missing_ids:
        result["identity_set"] = "FAIL"
        result["reasons"].append(f"missing requirement IDs: {missing_ids[:10]}{'...' if len(missing_ids) > 10 else ''}")
    duplicates = sorted({i for i in req_ids if req_ids.count(i) > 1})
    if duplicates:
        result["identity_set"] = "FAIL"
        result["reasons"].append(f"duplicate requirement IDs: {duplicates}")
    unexpected = sorted(set(req_ids) - set(expected))
    if unexpected:
        result["identity_set"] = "FAIL"
        result["reasons"].append(f"unexpected requirement IDs: {unexpected}")
    missing_ledger = [i for i in REQUIRED_LEDGER_IDS if i not in entries]
    if missing_ledger:
        result["reasons"].append(f"ledger missing entries: {missing_ledger}")

    # ---- Gate 2: allowed verdicts ----
    for r in rows:
        v = r["verdict"].upper()
        if v not in ALLOWED_VERDICTS:
            result["reasons"].append(f"row {r['row_id']} verdict {v!r} not allowed")

    # ---- Gate 3: COMPUTE counts ----
    for r in rows:
        v = r["verdict"].upper()
        if v in CONFORMANT_VERDICTS:
            result["conformant"] += 1
        elif v == "NON_CONFORMANT":
            result["non_conformant"] += 1
        elif v in NONTERMINAL_VERDICTS:
            result["unproven"] += 1
        elif v in BLOCKED_VERDICTS:
            result["blocked"] += 1
        elif v in PROHIBITED_VERDICTS:
            result["prohibited"] += 1
        else:
            result["unknown"] += 1
    result["non_conformant"] += sum(1 for e in entries.values() if e.get("status") == "NON_CONFORMANT")
    result["unproven"] += sum(1 for e in entries.values() if e.get("status") in NONTERMINAL_VERDICTS)
    result["prohibited"] += sum(1 for e in entries.values() if e.get("status") in PROHIBITED_VERDICTS)

    # ---- Gate 4: blockers ----
    if result["blocked"]:
        result["reasons"].append(
            f"source-authority blockers present: {result['blocked']} (counted blocked, "
            f"NOT conformant; merge gate NOT READY)")

    # ---- Gate 5: VERIFIED/DONE per-entry final_head + evidence ----
    verified_missing_evidence = 0
    for e in entries.values():
        if e.get("status") in ("VERIFIED", "DONE"):
            if not e.get("direct_proof") or not e.get("negative_proof"):
                result["reasons"].append(f"{e['id']} VERIFIED but missing required evidence paths")
                verified_missing_evidence += 1
            if not e.get("final_head") or e.get("final_head") == "null":
                result["reasons"].append(f"{e['id']} VERIFIED with final_head null/empty")
                verified_missing_evidence += 1
            elif frozen and e.get("final_head") != frozen:
                result["reasons"].append(f"{e['id']} final_head != frozen FINAL_HEAD")
                result["stale_evidence"] += 1

    # ==================================================================
    # V621-003: Proof-path validation + manifest
    # ==================================================================
    manifest = {}
    if MANIFEST.exists():
        mtxt = MANIFEST.read_text()
        m = re.search(r"```json\s*(\{.*?\})\s*```", mtxt, re.DOTALL)
        if m:
            try:
                manifest = json.loads(m.group(1)) or {}
            except json.JSONDecodeError:
                result["reasons"].append("19_PARENT_PART_H_MANIFEST.md embedded JSON invalid")
        else:
            result["reasons"].append("19_PARENT_PART_H_MANIFEST.md missing ```json``` block")

    for e in entries.values():
        if e.get("status") not in ("VERIFIED", "DONE"):
            continue
        for proof_key in ("direct_proof", "negative_proof"):
            for proof_path in (e.get(proof_key) or []):
                if ".." in proof_path:
                    result["reasons"].append(f"{e['id']} proof path unsafe: {proof_path}")
                    result["stale_evidence"] += 1
                    continue
                if not (V6 / proof_path).exists():
                    result["reasons"].append(f"{e['id']} {proof_key} missing: {proof_path}")
                    result["stale_evidence"] += 1
                    continue
                if not _is_git_tracked(str((V6 / proof_path).relative_to(REPO))):
                    result["reasons"].append(f"{e['id']} proof not git-tracked: {proof_path}")
                    result["stale_evidence"] += 1
                    continue
                if proof_path not in (manifest.get("evidence_sha256") or {}):
                    result["reasons"].append(f"{e['id']} proof absent from manifest: {proof_path}")
                    result["stale_evidence"] += 1

    # ---- Gate 6: evidence hash ----
    result["hash_mismatch"] = len(_verify_manifest(manifest))
    if result["hash_mismatch"]:
        result["reasons"].append(f"evidence hash mismatches: {result['hash_mismatch']}")

    # ---- Gate 7: one-state FINAL_HEAD ----
    current = result["final_head"]
    if frozen is None:
        result["reasons"].append("16_FINAL_HEAD_FREEZE.md missing FINAL_HEAD")
    else:
        if current != "unknown" and current != frozen:
            result["reasons"].append(
                f"frozen FINAL_HEAD {frozen[:12]} != current non-evidence HEAD {current[:12]}")
            result["stale_evidence"] += 1
        for r in rows:
            fh = r["final_head"]
            if fh and fh != frozen:
                result["reasons"].append(f"row {r['row_id']} final_head {fh[:12]} != FINAL_HEAD {frozen[:12]}")
                result["stale_evidence"] += 1
        if manifest.get("final_head") and manifest["final_head"] != frozen:
            result["reasons"].append("19 manifest final_head != frozen FINAL_HEAD")
            result["stale_evidence"] += 1

    # ==================================================================
    # V621-001: Mandatory suite gate
    # ==================================================================
    tsum = _parse_test_summary()
    missing_suites_list = []
    suite_check_violations = False
    if tsum.get("missing"):
        suite_check_violations = True
        result["reasons"].append("18_TEST_SUMMARY.json missing (structured authority required)")
    elif tsum.get("invalid"):
        suite_check_violations = True
        result["reasons"].append("18_TEST_SUMMARY.json invalid (must contain suites[])")
    else:
        if frozen and tsum.get("final_head") and tsum["final_head"] != frozen:
            result["reasons"].append("18_TEST_SUMMARY.json final_head != frozen FINAL_HEAD")
            result["stale_evidence"] += 1
        # Mandatory suite checks
        suite_names = [s.get("name") for s in tsum.get("suites", [])]
        for name in MANDATORY_SUITES:
            if name not in suite_names:
                missing_suites_list.append(name)
                suite_check_violations = True
                result["reasons"].append(f"missing mandatory suite: {name}")
        # Duplicate check
        seen = set()
        for name in suite_names:
            if name in seen:
                suite_check_violations = True
                result["reasons"].append(f"duplicate mandatory suite: {name}")
            seen.add(name)
        # Per-suite numeric validation
        for suite in tsum.get("suites", []):
            name = suite.get("name", "?")
            if name not in MANDATORY_SUITES:
                continue
            cmd = suite.get("command", "")
            if not cmd:
                suite_check_violations = True
                result["reasons"].append(f"suite {name}: empty command")
            passed = int(suite.get("passed", 0) or 0)
            if passed <= 0:
                suite_check_violations = True
                result["reasons"].append(f"suite {name}: passed={passed} (must be > 0)")
            for key in ("failed", "errors", "skipped", "xfailed"):
                n = int(suite.get(key, 0) or 0)
                if n:
                    suite_check_violations = True
                    if key in ("failed", "errors"):
                        result["failed_tests"] += n
                    else:
                        result["skipped_xfail"] += n
                    result["reasons"].append(f"test suite {name}: {key}={n}")
            exit_val = int(suite.get("exit", 0) or 0)
            if exit_val != 0:
                suite_check_violations = True
                result["reasons"].append(f"test suite {name}: non-zero exit {exit_val}")

        # Mandatory checks
        check_names = [c.get("name") for c in tsum.get("checks", [])]
        for name in MANDATORY_CHECKS:
            if name not in check_names:
                missing_suites_list.append(f"check:{name}")
                suite_check_violations = True
                result["reasons"].append(f"missing mandatory check: {name}")
        seen_checks = set()
        for name in check_names:
            if name in seen_checks:
                suite_check_violations = True
                result["reasons"].append(f"duplicate mandatory check: {name}")
            seen_checks.add(name)
        for chk in tsum.get("checks", []):
            name = chk.get("name", "?")
            if name not in MANDATORY_CHECKS:
                continue
            if not chk.get("command"):
                suite_check_violations = True
                result["reasons"].append(f"check {name}: empty command")
            exit_val = int(chk.get("exit", 0) or 0)
            if exit_val != 0:
                suite_check_violations = True
                result["reasons"].append(f"check {name}: non-zero exit {exit_val}")

    result["missing_suites"] = len([x for x in missing_suites_list if not x.startswith("check:")])
    result["missing_checks"] = len([x for x in missing_suites_list if x.startswith("check:")])

    # ==================================================================
    # V621-002/004: Role separation + freeze/runtime metadata
    # ==================================================================
    s20, s21, role_problems = _parse_role_metadata()
    result["reasons"].extend(role_problems)
    role_ok = not role_problems

    freeze_md = _fenced_json(FREEZE)
    if freeze_md is None:
        result["runtime_identity"] = "FAIL"
        result["reasons"].append("16_FINAL_HEAD_FREEZE.md missing fenced metadata")
    else:
        # P622-005 freeze required-field + hash gate (fail closed)
        missing_freeze = [k for k in REQUIRED_FREEZE_FIELDS
                          if k not in freeze_md or freeze_md.get(k) is None]
        if missing_freeze:
            result["runtime_identity"] = "FAIL"
            result["reasons"].append(f"freeze missing required fields: {missing_freeze}")
        if freeze_md.get("test_summary_sha256") and TEST_SUMMARY.exists():
            expected_summary_sha = _sha256(TEST_SUMMARY)
            if freeze_md["test_summary_sha256"] != expected_summary_sha:
                result["runtime_identity"] = "FAIL"
                result["reasons"].append(
                    "freeze test_summary_sha256 != SHA256(18_TEST_SUMMARY.json)")
                result["stale_evidence"] += 1
        if freeze_md.get("branch") != execution_branch:
            result["runtime_identity"] = "FAIL"
            result["reasons"].append(f"freeze branch mismatch: {freeze_md.get('branch')!r}")
        if freeze_md.get("final_head") and frozen and freeze_md["final_head"] != frozen:
            result["runtime_identity"] = "FAIL"
            result["reasons"].append("freeze final_head != frozen FINAL_HEAD")

    runtime_md = _fenced_json(RUNTIME)
    if runtime_md is None:
        result["runtime_identity"] = "FAIL"
        result["reasons"].append("17_RUNTIME_REPRODUCTION.md missing fenced metadata")
    else:
        if runtime_md.get("branch") != execution_branch:
            result["runtime_identity"] = "FAIL"
            result["reasons"].append(f"runtime branch mismatch: {runtime_md.get('branch')!r}")
        if runtime_md.get("final_head") and frozen and runtime_md["final_head"] != frozen:
            result["runtime_identity"] = "FAIL"
            result["reasons"].append("runtime stale FINAL_HEAD")
        if runtime_md.get("test_summary_sha256") and TEST_SUMMARY.exists():
            expected_hash = _sha256(TEST_SUMMARY)
            if runtime_md["test_summary_sha256"] != expected_hash:
                result["runtime_identity"] = "FAIL"
                result["reasons"].append("runtime test_summary_sha256 mismatch")

    # ==================================================================
    # V621-002: S20/S21 branch identity
    # ==================================================================
    parent_sid = None
    if IDENTITY.exists():
        id_fj = _fenced_json(IDENTITY)
        if id_fj and id_fj.get("parent_session_id"):
            parent_sid = id_fj["parent_session_id"]
    if not parent_sid:
        parent_sid = subprocess.run(
            ["printenv", "TWIN_ORCHESTRATOR_SESSION_ID"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip() or None
    if parent_sid:
        for name, md in (("S20", s20), ("S21", s21)):
            if md and md.get("session_id") == parent_sid:
                result["reasons"].append(f"{name} session_id equals parent orchestrator session")
                role_ok = False
    else:
        result["reasons"].append("parent orchestrator session id unavailable (role separation unprovable)")
        role_ok = False

    if frozen:
        if s20 and s20.get("final_head") != frozen:
            result["reasons"].append("S20 final_head != frozen FINAL_HEAD")
            role_ok = False
        if s21 and s21.get("final_head") != frozen:
            result["reasons"].append("S21 final_head != frozen FINAL_HEAD")
            role_ok = False
        if s20 and s21 and s20.get("session_id") == s21.get("session_id"):
            result["reasons"].append("S20 and S21 session_id must be distinct")
            role_ok = False
        # V621-002: target_branch == execution_branch
        if s20 and s20.get("target_branch") != execution_branch:
            result["role_separation"] = "FAIL"
            result["reasons"].append(
                f"S20 target_branch {s20.get('target_branch')!r} != execution_branch {execution_branch!r}")
            role_ok = False
        if s21 and s21.get("target_branch") != execution_branch:
            result["role_separation"] = "FAIL"
            result["reasons"].append(
                f"S21 target_branch {s21.get('target_branch')!r} != execution_branch {execution_branch!r}")
            role_ok = False
        if s20 and s21 and s20.get("target_branch") != s21.get("target_branch"):
            result["role_separation"] = "FAIL"
            result["reasons"].append("S20 and S21 target_branch differ")
            role_ok = False

    if not (V6 / "24_INDEPENDENT_VERIFIER_REPORT.md").exists():
        result["reasons"].append("24_INDEPENDENT_VERIFIER_REPORT.md missing (S20)")
        role_ok = False
    if not (V6 / "25_FINAL_AUDIT.md").exists():
        result["reasons"].append("25_FINAL_AUDIT.md missing (S21)")
        role_ok = False

    # ==================================================================
    # V621-004/005: Temporal validity
    # ==================================================================
    commit_time = _get_commit_time()
    if commit_time:
        if freeze_md and freeze_md.get("frozen_at"):
            ft = _parse_rfc3339(freeze_md["frozen_at"])
            if ft and ft < commit_time:
                result["reasons"].append(f"freeze frozen_at {freeze_md['frozen_at']} before FINAL_HEAD commit time")
                result["stale_evidence"] += 1
        if tsum and tsum.get("generated_at"):
            st = _parse_rfc3339(tsum["generated_at"])
            if st and st < commit_time:
                result["reasons"].append(f"test summary generated_at {tsum['generated_at']} before FINAL_HEAD commit time")
                result["stale_evidence"] += 1
        if runtime_md and runtime_md.get("generated_at"):
            rt = _parse_rfc3339(runtime_md["generated_at"])
            if rt and rt < commit_time:
                result["reasons"].append(f"runtime generated_at {runtime_md['generated_at']} before FINAL_HEAD commit time")
                result["stale_evidence"] += 1
        if s20 and s20.get("timestamp"):
            st = _parse_rfc3339(s20["timestamp"])
            if st and st < commit_time:
                result["reasons"].append(f"S20 timestamp {s20['timestamp']} before FINAL_HEAD commit time")
                result["stale_evidence"] += 1
    if s20 and s21 and s20.get("timestamp") and s21.get("timestamp"):
        t20 = _parse_rfc3339(s20["timestamp"])
        t21 = _parse_rfc3339(s21["timestamp"])
        if t20 and t21 and t21 < t20:
            result["reasons"].append(f"S21 timestamp {s21['timestamp']} before S20 {s20['timestamp']}")
            result["stale_evidence"] += 1

    # ==================================================================
    # P622-006: Required RFC3339 timestamp gate (fail closed)
    # ==================================================================
    verdict_md = _fenced_json(FINAL_VERDICT) if sealed else None
    ident_fj = _fenced_json(IDENTITY)
    timestamp_items = [
        ("identity timestamp", (ident_fj or {}).get("timestamp")),
        ("ledger generated_at", ledger.get("generated_at")),
        ("freeze frozen_at", (freeze_md or {}).get("frozen_at")),
        ("test-summary generated_at",
         tsum.get("generated_at") if isinstance(tsum, dict) and not tsum.get("missing") and not tsum.get("invalid") else None),
        ("runtime generated_at", (runtime_md or {}).get("generated_at")),
        ("S20 timestamp", (s20 or {}).get("timestamp")),
        ("S21 timestamp", (s21 or {}).get("timestamp")),
        ("manifest generated_at", manifest.get("generated_at")),
    ]
    a27 = _parse_artifact27()
    if sealed:
        timestamp_items.append(("final-verdict generated_at", (verdict_md or {}).get("generated_at")))
        timestamp_items.append(("artifact27 verified_at", (a27 or {}).get("verified_at")))
    for label, val in timestamp_items:
        if val is None or str(val).strip() == "":
            result["timestamp_gate"] = "FAIL"
            result["reasons"].append(f"{label} timestamp missing")
        elif _parse_rfc3339(val) is None:
            result["timestamp_gate"] = "FAIL"
            result["reasons"].append(f"{label} timestamp malformed: {val}")

    # ==================================================================
    # V621-005/P622-007: Final verdict coherence (SEALED stage only, R2/R6)
    # ==================================================================
    if sealed:
        if verdict_md is None:
            result["verdict_coherence"] = "FAIL"
            result["reasons"].append("26_FINAL_VERDICT.md missing fenced metadata")
        else:
            missing_verd = [k for k in REQUIRED_VERDICT_FIELDS
                            if k not in verdict_md or verdict_md.get(k) is None]
            if missing_verd:
                result["verdict_coherence"] = "FAIL"
                result["reasons"].append(f"verdict missing required fields: {missing_verd}")
            if verdict_md.get("branch") != execution_branch:
                result["verdict_coherence"] = "FAIL"
                result["reasons"].append(f"verdict branch mismatch: {verdict_md.get('branch')!r}")
            if verdict_md.get("final_head") and frozen and verdict_md["final_head"] != frozen:
                result["verdict_coherence"] = "FAIL"
                result["reasons"].append("verdict stale final_head")
            if verdict_md.get("source_authority_blockers") != result["blocked"]:
                result["verdict_coherence"] = "FAIL"
                result["reasons"].append(
                    f"verdict blocker count {verdict_md.get('source_authority_blockers')} != computed {result['blocked']}")
            # blocked > 0 implies NOT READY
            if result["blocked"] > 0 and verdict_md.get("week2_handoff") != "NOT READY":
                result["verdict_coherence"] = "FAIL"
                result["reasons"].append("WEEK2 READY with blocked > 0")
            # NOT READY implies safe_to_merge == false
            if verdict_md.get("week2_handoff") == "NOT READY" and verdict_md.get("safe_to_merge") not in (False, "false"):
                result["verdict_coherence"] = "FAIL"
                result["reasons"].append("SAFE_TO_MERGE true while WEEK2 NOT READY")

    # ==================================================================
    # P622-001: G8 machine-readable gate (both stages)
    # ==================================================================
    g8_md = _fenced_json(G8_FILE)
    if g8_md is None:
        result["g8_valid"] = "FAIL"
        result["reasons"].append("21_G8_SUPER_VERIFICATION.md missing fenced metadata")
    else:
        missing_g8 = [k for k in REQUIRED_G8_FIELDS
                      if k not in g8_md or g8_md.get(k) is None]
        if missing_g8:
            result["g8_valid"] = "FAIL"
            result["reasons"].append(f"G8 missing required fields: {missing_g8}")
        if g8_md.get("branch") != execution_branch:
            result["g8_valid"] = "FAIL"
            result["reasons"].append(f"G8 branch mismatch: {g8_md.get('branch')!r}")
        if frozen and g8_md.get("final_head") != frozen:
            result["g8_valid"] = "FAIL"
            result["reasons"].append("G8 final_head != frozen FINAL_HEAD")
        if s20 and g8_md.get("s20_session_id") != s20.get("session_id"):
            result["g8_valid"] = "FAIL"
            result["reasons"].append(f"G8 s20_session_id {g8_md.get('s20_session_id')!r} != 24 session {s20.get('session_id')!r}")
        if s21 and g8_md.get("s21_session_id") != s21.get("session_id"):
            result["g8_valid"] = "FAIL"
            result["reasons"].append(f"G8 s21_session_id {g8_md.get('s21_session_id')!r} != 25 session {s21.get('session_id')!r}")
        if g8_md.get("manifest_evidence_count") != len(manifest.get("evidence_sha256") or {}):
            result["g8_valid"] = "FAIL"
            result["reasons"].append(
                f"G8 manifest_evidence_count {g8_md.get('manifest_evidence_count')} != manifest {len(manifest.get('evidence_sha256') or {})}")
        if g8_md.get("source_authority_blockers") != result["blocked"]:
            result["g8_valid"] = "FAIL"
            result["reasons"].append(
                f"G8 source_authority_blockers {g8_md.get('source_authority_blockers')} != computed {result['blocked']}")
        if _parse_rfc3339(g8_md.get("generated_at")) is None:
            result["g8_valid"] = "FAIL"
            result["reasons"].append("G8 generated_at malformed")
        if g8_md.get("result") != "PASS":
            result["g8_valid"] = "FAIL"
            result["reasons"].append("G8 result != PASS")
        if sealed and g8_md.get("remote_candidate_proof") != "PASS":
            result["g8_valid"] = "FAIL"
            result["reasons"].append("G8 remote_candidate_proof != PASS (sealed)")

    # ==================================================================
    # P622-009: Active manifest completeness (stage-aware required set)
    # ==================================================================
    manifest_evidence = manifest.get("evidence_sha256") or {}
    required_set = ACTIVE_REQUIRED_EVIDENCE if sealed else PRE_REMOTE_REQUIRED_EVIDENCE
    absent_active = [a for a in required_set if a not in manifest_evidence]
    if absent_active:
        result["manifest_complete"] = "FAIL"
        result["reasons"].append(f"required active evidence absent from manifest: {absent_active}")
    for excl in sorted(EXCLUDED_ACTIVE_EVIDENCE):
        if excl in manifest_evidence:
            result["manifest_complete"] = "FAIL"
            result["reasons"].append(f"excluded evidence present as active: {excl}")
            result["hash_mismatch"] += 1
    for rel in manifest_evidence:
        if not _is_git_tracked(rel):
            result["manifest_complete"] = "FAIL"
            result["reasons"].append(f"manifest entry not git-tracked: {rel}")
            result["stale_evidence"] += 1

    # ==================================================================
    # P622-003/004: artifact27 sealed gate
    # ==================================================================
    if sealed:
        if a27 is None:
            result["artifact27_complete"] = "FAIL"
            result["reasons"].append("27_REMOTE_FRESH_CLONE_VERIFICATION.json missing")
        else:
            missing_a27 = [k for k in REQUIRED_ARTIFACT27_FIELDS
                           if k not in a27 or a27.get(k) is None]
            if missing_a27:
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append(f"artifact27 missing required fields: {missing_a27}")
            if a27.get("schema") != "week1-v6.2.2-remote-clone-verification-v1":
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append("artifact27 schema mismatch")
            if a27.get("branch") != execution_branch:
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append(f"artifact27 branch mismatch: {a27.get('branch')!r}")
            if frozen and a27.get("final_head") != frozen:
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append("artifact27 final_head != frozen FINAL_HEAD")
            if a27.get("result") != "PASS":
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append("artifact27 result != PASS")
            if a27.get("working_tree_clean") is not True:
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append("artifact27 working_tree_clean != true")
            if a27.get("credential_static_exit") != 0:
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append("artifact27 credential_static_exit != 0")
            if a27.get("controller_exit") != 0:
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append("artifact27 controller_exit != 0")
            if a27.get("manifest_mismatches") != 0:
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append("artifact27 manifest_mismatches != 0")
            if "27_REMOTE_FRESH_CLONE_VERIFICATION.json" not in manifest_evidence:
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append("artifact27 missing from manifest")
            _va = a27.get("verified_at")
            if _parse_rfc3339(_va) is None:
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append("artifact27 verified_at malformed")
                _va = None
            _rh = a27.get("remote_head_verified") or ""
            if not re.fullmatch(r"[0-9a-f]{40}", _rh):
                result["artifact27_complete"] = "FAIL"
                result["reasons"].append("artifact27 remote_head_verified unknown/malformed")
            else:
                cand_time = _candidate_commit_time(_rh)
                if _va and cand_time and _parse_rfc3339(_va) < cand_time:
                    result["artifact27_complete"] = "FAIL"
                    result["reasons"].append("artifact27 verified_at before candidate commit time")
                if not _candidate_verified(_rh):
                    result["artifact27_complete"] = "FAIL"
                    result["reasons"].append("artifact27 remote_head_verified not an ancestor of branch HEAD")

    # ==================================================================
    # P622-002: Final verdict ordering (sealed chain)
    # ==================================================================
    if sealed:
        _a27t = _parse_rfc3339((a27 or {}).get("verified_at"))
        _t20 = _parse_rfc3339((s20 or {}).get("timestamp"))
        _t21 = _parse_rfc3339((s21 or {}).get("timestamp"))
        _vts = _parse_rfc3339((verdict_md or {}).get("generated_at"))
        _mts = _parse_rfc3339(manifest.get("generated_at"))
        if _a27t and _t21 and _a27t < _t21:
            result["reasons"].append("artifact27 verified_at before S21")
            result["stale_evidence"] += 1
        if _vts and _a27t and _vts < _a27t:
            result["reasons"].append("verdict generated_at before artifact27")
            result["stale_evidence"] += 1
        if _vts and _t21 and _vts < _t21:
            result["reasons"].append("verdict generated_at before S21")
            result["stale_evidence"] += 1
        if _mts and _vts and _mts < _vts:
            result["reasons"].append("sealed manifest generated_at before verdict")
            result["stale_evidence"] += 1

    # ==================================================================
    # V621-006: Historical summary / manifest contract
    # ==================================================================
    if HISTORICAL_SUMMARY in manifest_evidence:
        result["reasons"].append(f"historical v6.1 summary '{HISTORICAL_SUMMARY}' included as active evidence")
        result["hash_mismatch"] += 1
    if "19_PARENT_PART_H_MANIFEST.md" in manifest_evidence:
        result["reasons"].append("manifest includes itself")
        result["hash_mismatch"] += 1
    if "26_CONFORMANCE_CONTROLLER.json" in manifest_evidence:
        result["reasons"].append("manifest includes 26_CONFORMANCE_CONTROLLER.json")
        result["hash_mismatch"] += 1

    # ==================================================================
    # Gate: unknown/prohibited/deviations
    # ==================================================================
    if result["unknown"]:
        result["reasons"].append(f"unknown findings: {result['unknown']}")
    if result["prohibited"]:
        result["reasons"].append(f"prohibited findings: {result['prohibited']}")
    dev_notes = sum(1 for e in entries.values()
                    if any("deviation" in str(n).lower() for n in e.get("notes", [])))
    result["deviations"] = dev_notes
    if dev_notes:
        result["reasons"].append(f"unapproved deviations: {dev_notes}")

    # ---- required root artifacts (stage-aware R3: pre-remote excludes sealed-only 26) ----
    root_required = (REQUIRED_ROOT_ARTIFACTS if sealed
                     else tuple(a for a in REQUIRED_ROOT_ARTIFACTS if a != "26_FINAL_VERDICT.md"))
    missing_artifacts = [a for a in root_required if not (V6 / a).exists()]
    if missing_artifacts:
        result["reasons"].append(f"missing root artifacts: {missing_artifacts}")

    # ---- merge/handoff gate ----
    merge_blockers = result["blocked"] + result["non_conformant"] + result["unproven"]
    if merge_blockers:
        result["merge_ready"] = False
        result["week2_handoff"] = "NOT READY"
    else:
        result["merge_ready"] = True
        result["week2_handoff"] = "READY"

    # ==================================================================
    # CODE/PROOF conformance gate — evaluate checks with current state
    # ==================================================================
    checks = {
        "identity_set exact 80 unique": result["identity_set"] == "OK",
        "non_conformant == 0": result["non_conformant"] == 0,
        "unproven/nonterminal == 0": result["unproven"] == 0,
        "unknown/prohibited == 0": (result["unknown"] == 0 and result["prohibited"] == 0),
        "deviations == 0": result["deviations"] == 0,
        "hash_mismatch == 0": result["hash_mismatch"] == 0,
        "stale_evidence == 0": result["stale_evidence"] == 0,
        "failed_tests == 0": result["failed_tests"] == 0,
        "skipped_xfail == 0": result["skipped_xfail"] == 0,
        "verified evidence paths complete": verified_missing_evidence == 0,
        "role separation ok": role_ok,
        "root artifacts present": not missing_artifacts,
        "ledger complete": not missing_ledger,
        "missing_suites == 0": result["missing_suites"] == 0,
        "missing_checks == 0": result["missing_checks"] == 0,
        "suite_check_valid": not suite_check_violations,
        "ledger_identity ok": result["ledger_identity"] == "OK",
        "runtime_identity ok": result["runtime_identity"] == "OK",
        "timestamp_gate ok": result["timestamp_gate"] == "OK",
        "manifest_complete ok": result["manifest_complete"] == "OK",
        "g8_valid ok": result["g8_valid"] == "OK",
        "artifact27_complete ok": result["artifact27_complete"] == "OK",
        "verdict_coherence ok": result["verdict_coherence"] == "OK",
    }
    for name, ok in checks.items():
        if not ok:
            result["reasons"].append(name)

    result["code_closure"] = "PASS" if all(checks.values()) else "FAIL"

    # ---- Late verdict code_closure mismatch (sealed only, after code_closure computed) ----
    if sealed and verdict_md and verdict_md.get("code_closure") and verdict_md["code_closure"] != result["code_closure"]:
        result["verdict_coherence"] = "FAIL"
        result["reasons"].append(
            f"verdict code_closure {verdict_md['code_closure']!r} != computed {result['code_closure']!r}")
        # Re-evaluate: verdict_coherence failure makes code_closure FAIL
        result["code_closure"] = "FAIL"

    result["exit"] = 0 if result["code_closure"] == "PASS" else 1
    _emit(result)
    return result["exit"]


def _emit(result: dict) -> None:
    out = V6 / "26_CONFORMANCE_CONTROLLER.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, default=str))
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    sys.exit(main())
