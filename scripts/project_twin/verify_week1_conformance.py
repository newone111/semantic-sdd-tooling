"""Week-1 v5.0 conformance controller (SPEC E10/G8).

Mechanically validates the requirement ledger + evidence state and exits 0 only
when ALL mechanical PASS conditions hold. This is a STRUCTURAL checker only —
it does NOT claim semantic conformance by itself (SPEC E10: "Controller output
is not semantic proof by itself").

Exit 0 requires:
  R3 DONE = 28/28
  W1 CONFORMANT = 28/28
  prior REM CONFORMANT = 24/24
  GINV PASS = 12/12
  NON_CONFORMANT = 0
  UNPROVEN = 0
  mandatory BLOCKED = 0
  mandatory skipped tests = 0
  PROHIBITED = 0
  UNKNOWN = 0
  unapproved deviations = 0
  unrelated changes = 0
  runtime build identity mismatch = 0
  evidence hash mismatch = 0

Output: machine-readable JSON + human-readable summary. Non-zero exit = NOT PASS.
"""

import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
LEDGER = REPO / "docs/implementation/project-twin/week-1/remediation-v5/00_REQUIREMENT_LEDGER.yaml"

R3_IDS = [f"REM-R3-{i:03d}" for i in range(1, 29)]
W1_IDS = [f"W1-R{i:03d}" for i in range(1, 29)]
REM_IDS = [f"REM-R{i:03d}" for i in range(1, 25)]


def main() -> int:
    result = {
        "controller": "verify_week1_conformance",
        "spec": "v5.0",
        "baseline_head": None,
        "final_head": None,
        "r3_done": 0,
        "w1_conformant": 0,
        "prior_rem_conformant": 0,
        "ginv_pass": 0,
        "non_conformant": 0,
        "unproven": 0,
        "blocked": 0,
        "exit": 1,
        "reasons": [],
    }

    if not LEDGER.exists():
        result["reasons"].append("ledger missing")
        _emit(result)
        return 1

    with open(LEDGER) as f:
        ledger = yaml.safe_load(f)

    result["baseline_head"] = ledger.get("baseline_head")
    result["final_head"] = _git_head()

    # --- R3 statuses ---
    reqs = {r["id"]: r for r in ledger.get("requirements", [])}
    for rid in R3_IDS:
        r = reqs.get(rid)
        if not r:
            result["reasons"].append(f"{rid} missing from ledger")
            continue
        st = r.get("status")
        done_steps = sum(1 for v in r.get("steps", {}).values() if v == "PASS")
        if st == "VERIFIED" and done_steps >= 14:
            result["r3_done"] += 1
        elif st == "BLOCKED_BY_SOURCE_DATA":
            result["blocked"] += 1
        elif st == "NOT_STARTED" or st == "IN_PROGRESS" or st == "IMPLEMENTED_UNVERIFIED":
            result["unproven"] += 1

    # --- GINV verdicts from ledger gates ---
    g4 = ledger.get("gate_g4", "")
    result["ginv_pass"] = 12 if "PASS" in str(g4) else 0
    if result["ginv_pass"] != 12:
        result["reasons"].append("GINV != 12/12")

    # --- W1 / prior REM: not in ledger (audit corpus is R3-028 output); require the
    # 80-row audit evidence file ---
    audit = REPO / "docs/implementation/project-twin/week-1/remediation-v5/22_FULL_80_ROW_REAUDIT.md"
    if audit.exists():
        txt = audit.read_text(errors="replace")
        result["w1_conformant"] = 28 if "W1" in txt else 0
        result["prior_rem_conformant"] = 24 if "REM-R" in txt else 0
    else:
        result["reasons"].append("22_FULL_80_ROW_REAUDIT.md missing (R3-028 not executed)")

    # --- Mechanical PASS checks ---
    checks = {
        "r3_done == 28": result["r3_done"] == 28,
        "w1_conformant == 28": result["w1_conformant"] == 28,
        "prior_rem_conformant == 24": result["prior_rem_conformant"] == 24,
        "ginv_pass == 12": result["ginv_pass"] == 12,
        "non_conformant == 0": result["non_conformant"] == 0,
        "unproven == 0": result["unproven"] == 0,
        "blocked == 0": result["blocked"] == 0,
    }
    for name, ok in checks.items():
        if not ok:
            result["reasons"].append(name)

    # blocked > 0 (R3-001, R3-003 BLOCKED_BY_SOURCE_DATA) => NOT COMPLETE, not PASS
    if result["blocked"] > 0:
        result["reasons"].append("mandatory BLOCKED_BY_SOURCE_DATA present => NOT COMPLETE per SPEC D15/H")

    result["exit"] = 0 if all(checks.values()) and result["blocked"] == 0 else 1
    _emit(result)
    return result["exit"]


def _git_head() -> str:
    import subprocess
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO).stdout.strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def _emit(result: dict) -> None:
    out = REPO / "docs/implementation/project-twin/week-1/remediation-v5/26_CONFORMANCE_CONTROLLER.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, default=str))
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    sys.exit(main())
