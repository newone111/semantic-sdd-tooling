#!/usr/bin/env python3
"""SDD code review — deterministic conformance & gap detection (SPEC §3.1).

Checks R1–R7 against a run's persisted state + git diff at the tested SHA.
Zero-token: reads files and runs git only.

Exit codes: 0 = no CRITICAL/HIGH findings; 1 = findings exist; 2 = invalid invocation.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from typing import Any
from datetime import datetime, timezone
from pathlib import Path

SEV_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]

STUB_PATTERNS = [
    ("TODO", re.compile(r"\bTODO\b")),
    ("FIXME", re.compile(r"\bFIXME\b")),
    ("XXX", re.compile(r"\bXXX\b")),
    ("HACK", re.compile(r"\bHACK\b")),
    ("placeholder", re.compile(r"\bplaceholder\b", re.I)),
    ("not-implemented", re.compile(r"NotImplemented|not implemented|not_implemented", re.I)),
]

MOCK_IN_PROD_PATTERNS = [
    ("test-import-in-prod", re.compile(r"from ['\"](vitest|jest|@vue/test-utils|@testing-library|chai|sinon|mocha)['\"]|require\(['\"](vitest|jest|chai|sinon|mocha)")),
    ("mock-return", re.compile(r"\bjest\.mock\b|\bvi\.mock\b|\bsinon\.stub\b")),
]


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def git(args: list[str], cwd: str) -> tuple[int, str]:
    try:
        r = subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, timeout=60)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def parse_spec_criteria(spec_path: str) -> list[str]:
    """Extract acceptance criterion IDs from SPEC headings/bullets (AC-xxx patterns)."""
    if not spec_path or not os.path.isfile(spec_path):
        return []
    text = open(spec_path, encoding="utf-8", errors="replace").read()
    ids: list[str] = []
    for m in re.finditer(r"\b((?:AC|GR|REM)[-A-Za-z0-9_]*\d[-A-Za-z0-9_]*)\b", text):
        cid = m.group(1)
        if cid not in ids:
            ids.append(cid)
    return ids


def load_json(path: str) -> Any | None:
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return None


def review_run(run_dir: str, state_dir: str, spec_path: str, base_sha: str | None,
               project_root: str) -> tuple[list[dict], dict]:
    findings: list[dict] = []

    def add(sev: str, kind: str, location: str, evidence: str, suggestion: str = "") -> None:
        findings.append({
            "id": f"R{len(findings) + 1}",
            "severity": sev,
            "kind": kind,
            "location": location,
            "evidence": evidence[:400],
            "suggestion": suggestion,
        })

    ledger: dict = load_json(os.path.join(run_dir, "ledger.json")) or {}
    # Task DAG may live in the run dir (copied) or next to the SPEC (the
    # normal layout: <spec-dir>/tasks.json / <spec-stem>.tasks.json).
    tasks: list = load_json(os.path.join(run_dir, "tasks.json")) or []
    if not tasks and spec_path:
        d = os.path.dirname(spec_path)
        stem = os.path.splitext(spec_path)[0]
        for c in (os.path.join(d, "tasks.json"), stem + ".tasks.json"):
            tasks = load_json(c) or []
            if tasks:
                break
    if isinstance(tasks, dict):
        tasks = tasks.get("tasks", [])
    events_lines = []
    events_path = os.path.join(run_dir, "events.jsonl")
    if os.path.isfile(events_path):
        events_lines = [l for l in open(events_path, encoding="utf-8", errors="replace").read().splitlines() if l.strip()]
    events = []
    for l in events_lines:
        try:
            events.append(json.loads(l))
        except Exception:
            pass

    tested_sha = ""
    for e in events:
        if e.get("kind") == "run_start" and e.get("sha"):
            tested_sha = e["sha"]
    if not tested_sha:
        for entry in ledger.values():
            if entry.get("tested_sha") or entry.get("evidence_sha"):
                tested_sha = entry.get("tested_sha") or entry.get("evidence_sha")
                break

    states = {tid: (entry or {}).get("state", "UNKNOWN") for tid, entry in ledger.items()}
    counts = Counter(states.values())

    # ── R1: AC coverage gap ────────────────────────────────────────────────
    spec_ids = parse_spec_criteria(spec_path)
    manifest: dict = load_json(_find_manifest(spec_path) or "") or {}
    gate_ids = set((manifest.get("gates") or {}).keys())
    task_check_ids: set[str] = set()
    for t in tasks:
        for c in (t or {}).get("checks", []):
            cid = c.get("id") if isinstance(c, dict) else str(c)
            if cid:
                task_check_ids.add(cid)
    done_ids = {tid for tid, st in states.items() if st == "DONE"}
    for cid in sorted(gate_ids | task_check_ids):
        # A criterion is covered when a DONE task exists whose id or
        # registered criteria reference the criterion's task prefix
        # (e.g. IC-GR-110-01 / NEG-GR-110-01 belong to task GR-110).
        def _covered(cid: str) -> bool:
            if cid in done_ids:
                return True
            m = re.search(r"(?:PRE|POST|NEG|IC)-(GR|REM)-([A-Za-z0-9_-]+?)-\d+$", cid)
            if m:
                owner = f"{m.group(1)}-{m.group(2)}"
                if owner in done_ids:
                    return True
            return any(
                cid in ((ledger.get(tid) or {}).get("criteria") or [])
                for tid in done_ids
            )
        if not _covered(cid):
            sev = "CRITICAL" if cid in gate_ids else "MEDIUM"
            add(sev, "ac-coverage-gap", cid,
                f"criterion registered but no DONE task covers it (gate={cid in gate_ids})",
                "implement a task covering this criterion or obtain an approved waiver")

    # ── R2: task completeness ──────────────────────────────────────────────
    dispatch_dir = os.path.join(state_dir, "dispatch")
    dispatch_status: dict[str, str] = {}
    if os.path.isdir(dispatch_dir):
        for f in os.listdir(dispatch_dir):
            if f.endswith(".json"):
                r = load_json(os.path.join(dispatch_dir, f)) or {}
                if r.get("task_id"):
                    dispatch_status[r["task_id"]] = r.get("status", "?")
    for tid, st in sorted(states.items()):
        if st != "DONE":
            entry = ledger.get(tid) or {}
            sev = "HIGH" if st in ("REMEDIATION_REQUIRED", "FAILED_NONCONVERGENT") else "MEDIUM"
            if st == "BLOCKED":
                sev = "LOW"
            add(sev, "task-incomplete", tid,
                f"state={st} attempts={entry.get('attempts', '?')} "
                f"failing={entry.get('failing', [])} dispatch={dispatch_status.get(tid, 'none')}")

    # ── R3: F45 record integrity ───────────────────────────────────────────
    tasks_root = os.path.join(state_dir, "tasks")
    for tid in sorted(done_ids):
        vpath = os.path.join(tasks_root, tid, "verification.json")
        rec = load_json(vpath)
        if rec is None:
            add("CRITICAL", "f45-missing", tid,
                f"task DONE but no verification record at {vpath}",
                "independent acceptance required before DONE (F45)")
            continue
        assessor = rec.get("assessor_identity", "")
        implementer = rec.get("implementer_identity", "")
        if assessor and implementer and assessor == implementer:
            add("CRITICAL", "f45-self-verified", tid,
                f"assessor == implementer ({assessor})", "independent assessor required")
        if rec.get("verdict") not in ("EXPLICIT_PASS", None):
            add("HIGH", "f45-verdict", tid, f"verdict={rec.get('verdict')}")

    # ── R4/R5/R7: diff-based checks ────────────────────────────────────────
    diff = ""
    changed_files: list[str] = []
    if base_sha and tested_sha:
        rc, out = git(["diff", "--name-only", f"{base_sha}..{tested_sha}"], project_root)
        if rc == 0:
            changed_files = [l for l in out.splitlines() if l.strip()]
            rc2, out2 = git(["diff", f"{base_sha}..{tested_sha}", "-U0"], project_root)
            if rc2 == 0:
                diff = out2
        else:
            add("LOW", "diff-unavailable", "git",
                f"cannot diff {base_sha}..{tested_sha}: {out[:200]}")

    task_scopes: list[str] = []
    for t in tasks:
        task_scopes.extend((t or {}).get("files", []) or [])

    current_file = None
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
            continue
        if line.startswith("---") or line.startswith("+++") or line.startswith("@@"):
            continue
        if not line.startswith("+") or current_file is None:
            continue
        content = line[1:]
        for name, pat in STUB_PATTERNS:
            if pat.search(content):
                add("HIGH", "stub-placeholder", f"{current_file}: {name}",
                    content.strip()[:200],
                    "remove the stub or convert to an authorized remediation task")
                break
        is_test_file = bool(re.search(r"(test|spec|__tests__|\.test\.|\.spec\.)", current_file, re.I))
        if not is_test_file:
            for name, pat in MOCK_IN_PROD_PATTERNS:
                if pat.search(content):
                    add("HIGH", "mock-in-gate-path", f"{current_file}: {name}",
                        content.strip()[:200],
                        "test framework/mock imported into production path")
                    break

    # R5: file-ownership drift (skip only when NO scope info exists at all;
    # with scopes declared, any changed file outside them is drift)
    if changed_files and task_scopes:
        norm_scopes = {s.rstrip("/") for s in task_scopes}
        for f in changed_files:
            owned = any(f == s or f.startswith(s + "/") or s in f for s in norm_scopes)
            if not owned:
                add("MEDIUM", "file-ownership-drift", f,
                    "changed file not covered by any task's declared scope",
                    "map to an authorized task or record as approved change")

    # ── R6: suspicious convergence ─────────────────────────────────────────
    state_events = [e for e in events if e.get("kind") == "state"]
    per_task: dict[str, list[dict]] = {}
    for e in state_events:
        per_task.setdefault(e.get("task", ""), []).append(e)
    for tid, evs in per_task.items():
        done_evs = [e for e in evs if e.get("state") == "DONE"]
        if done_evs:
            pre = [e for e in evs if e["at"] < done_evs[0]["at"] and e.get("state") != "DONE"]
            if len(pre) >= 2:
                add("LOW", "suspicious-convergence", tid,
                    f"DONE reached after {len(pre)} non-DONE transitions "
                    f"(last failing={evs[len(pre)-1].get('failing', [])})")

    summary = {
        "run_dir": run_dir,
        "tested_sha": tested_sha,
        "generated_at": now(),
        "total_tasks": len(states),
        "state_counts": dict(counts),
        "findings_total": len(findings),
        "findings_by_severity": dict(Counter(f["severity"] for f in findings)),
        "findings_by_kind": dict(Counter(f["kind"] for f in findings)),
    }
    return findings, summary


def _find_manifest(spec_path: str) -> str | None:
    if not spec_path:
        return None
    d = os.path.dirname(spec_path)
    stem = os.path.splitext(spec_path)[0]
    for c in (os.path.join(d, "manifest.json"), stem + ".manifest.json"):
        if os.path.isfile(c):
            return c
    return None


def render_markdown(findings: list[dict], summary: dict) -> str:
    lines = [
        f"# SDD Code Review — {os.path.basename(summary['run_dir'])}",
        "",
        f"- Generated: {summary['generated_at']}",
        f"- Tested SHA: `{summary['tested_sha'] or 'unknown'}`",
        f"- Tasks: {summary['total_tasks']}  States: {summary['state_counts']}",
        f"- Findings: **{summary['findings_total']}**  "
        + " ".join(f"{k}={v}" for k, v in sorted(summary["findings_by_severity"].items())),
        "",
    ]
    sev_rank = {s: i for i, s in enumerate(SEV_ORDER)}
    ordered = sorted(findings, key=lambda f: (sev_rank.get(f["severity"], 9), f["kind"], f["location"]))
    cur_sev = None
    for f in ordered:
        if f["severity"] != cur_sev:
            cur_sev = f["severity"]
            lines.append(f"## {cur_sev}")
            lines.append("")
        lines.append(f"- **[{f['id']}] {f['kind']}** — `{f['location']}`")
        lines.append(f"  - evidence: {f['evidence']}")
        if f.get("suggestion"):
            lines.append(f"  - suggestion: {f['suggestion']}")
    if not ordered:
        lines.append("## Result")
        lines.append("")
        lines.append("No CRITICAL/HIGH findings. All checks passed or only advisory notes.")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="SDD deterministic code review (R1–R7)")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--state-dir", default=os.environ.get("SEMANTIC_SDD_STATE_DIR") or "")
    ap.add_argument("--spec", default="")
    ap.add_argument("--base-sha", default="")
    ap.add_argument("--project-root", default=os.getcwd())
    ap.add_argument("--json", action="store_true", help="print findings JSON to stdout")
    args = ap.parse_args()
    if not args.state_dir:
        print("FATAL: --state-dir or SEMANTIC_SDD_STATE_DIR required", file=sys.stderr)
        return 2
    run_dir = os.path.join(args.state_dir, "runs", args.run_id)
    if not os.path.isdir(run_dir):
        print(f"FATAL: run directory not found: {run_dir}", file=sys.stderr)
        return 2

    findings, summary = review_run(run_dir, args.state_dir, args.spec,
                                   args.base_sha or None, args.project_root)

    out_dir = os.path.join(args.state_dir, "evidence", "review", args.run_id)
    os.makedirs(out_dir, exist_ok=True)
    json.dump({"summary": summary, "findings": findings},
              open(os.path.join(out_dir, "findings.json"), "w"), indent=2)
    open(os.path.join(out_dir, "REVIEW.md"), "w").write(render_markdown(findings, summary))

    if args.json:
        print(json.dumps({"summary": summary, "findings": findings}, indent=2))
    else:
        print(f"SDD_REVIEW: run={args.run_id} findings={summary['findings_total']} "
              f"by_severity={summary['findings_by_severity']}")
        print(f"report: {os.path.join(out_dir, 'REVIEW.md')}")

    bad = any(f["severity"] in ("CRITICAL", "HIGH") for f in findings)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
