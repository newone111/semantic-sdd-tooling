#!/usr/bin/env python3
"""CHECK_PARALLEL_DISPATCH.py — read-only pre-dispatch ownership-conflict checker.

Contract: SPEC_CORE_R4_v4_5_SAFE_CLOSURE_CONTINUOUS.md §0D (Mandatory parallel
ownership locks). Remediation contract: C-EVID-R4V1-02 / R4V1-110.

Purpose
-------
Given a *pair packet* describing two candidate writer dispatches, decide whether
the two writers may run concurrently. The checker is deliberately conservative:
any unknown, unbound or omitted list is treated as GLOBAL_UNKNOWN and forces
serialization.

This tool does NOT authenticate human approvals or reviewer provenance. The
supervisor must do that separately from authoritative records.

Usage
-----
    python3 scripts/CHECK_PARALLEL_DISPATCH.py --matrix PATH [--packet PATH]
    python3 scripts/CHECK_PARALLEL_DISPATCH.py --matrix PATH --self-test

Exit codes
----------
    0  DISJOINT            — two-writer dispatch permitted
    1  CONFLICT            — must serialize (overlap, unknown, or unbound field)
    2  INVALID_INPUT       — malformed matrix/packet JSON or missing required field
    3  SERIALIZED_ONLY     — matrix declares a single-writer policy; nothing to check

Machine output is one JSON object on stdout. Full reasoning goes to stderr so the
caller can still read a small, parseable verdict.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# §0D shared lock domains — a collision on any of these forces serialization.
SHARED_LOCK_DOMAINS = (
    "AUTH_SCOPE",
    "TRUTH_POLICY",
    "ONTOLOGY_SCHEMA",
    "MEMORY_INDEX",
    "API_ROUTES",
    "TWIN_UI",
    "TOOL_GATEWAY",
    "APPROVAL_STATE",
    "IMPACT_GRAPH",
    "SCENARIO_SCHEMA",
    "TEST_DB",
    "MIGRATION_FIXTURES",
    "GATE_RUNNER",
    "CI_ENV",
)

# Fields that must be present per owner entry (§0D). An omitted field is a
# conflict, never an implicit empty list.
REQUIRED_OWNER_FIELDS = (
    "lease_owner",
    "todo_ids",
    "worktree_id",
    "base_head",
    "read_paths",
    "write_paths",
    "generated_paths",
    "test_fixture_paths",
    "shared_resource_ids",
    "interface_contract_hashes",
)

# Lists where "present but empty" is only acceptable if the attestation flag is set.
ATTESTABLE_LIST_FIELDS = (
    "read_paths",
    "generated_paths",
    "test_fixture_paths",
    "shared_resource_ids",
)

EXIT_DISJOINT = 0
EXIT_CONFLICT = 1
EXIT_INVALID = 2
EXIT_SERIALIZED_ONLY = 3


def _canonical(path_value: str) -> str:
    """Normalize to a repository-relative logical path (§0D).

    Absolute paths across isolated worktrees must compare equal when they refer
    to the same logical file, so strip everything up to the repo root marker.
    """
    normalized = path_value.replace("\\", "/").strip()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    # Strip any absolute worktree prefix so the same logical file compares equal
    # across isolated worktrees. Directory forms are preserved (trailing slash
    # dropped) so ancestor/descendant overlap is still detectable.
    for marker in ("/twin-core/", "/client/", "/services/", "/api/", "/scripts/", "/docs/", "/.evidence/"):
        if marker in normalized:
            return normalized[normalized.index(marker) + 1 :].rstrip("/")
    return normalized.strip("/")


def _overlap(left: list[str], right: list[str]) -> list[str]:
    """Return canonical paths that collide between two path lists.

    A collision includes exact match and any ancestor/descendant relationship,
    because a writer touching ``a/b/`` and another touching ``a/b/c.py`` are not
    disjoint.
    """
    hits: set[str] = set()
    canonical_left = [_canonical(p) for p in left if isinstance(p, str)]
    canonical_right = [_canonical(p) for p in right if isinstance(p, str)]
    for left_path in canonical_left:
        for right_path in canonical_right:
            if not left_path or not right_path:
                continue
            if left_path == right_path:
                hits.add(left_path)
            elif left_path.startswith(right_path + "/") or right_path.startswith(left_path + "/"):
                # A directory write covers every file beneath it, so an ancestor/
                # descendant relationship is an overlap, not a disjoint pair.
                hits.add(f"{min(left_path, right_path)} <-> {max(left_path, right_path)}")
    return sorted(hits)


def _validate_owner(owner: dict[str, Any], index: int) -> list[str]:
    """Return a list of contract violations for one owner entry."""
    problems: list[str] = []
    label = owner.get("lease_owner") or f"owner[{index}]"
    for field in REQUIRED_OWNER_FIELDS:
        if field not in owner:
            problems.append(f"{label}: missing required field '{field}' (omitted != empty)")
    for field in ATTESTABLE_LIST_FIELDS:
        value = owner.get(field)
        if value == [] and not owner.get("empty_lists_attested"):
            problems.append(
                f"{label}: '{field}' is empty without empty_lists_attested=true — "
                "an unbound empty list is a conflict"
            )
    for field in ("write_paths", "interface_contract_hashes"):
        value = owner.get(field)
        if value is None:
            problems.append(f"{label}: '{field}' is unbound (GLOBAL_UNKNOWN)")
    domains = owner.get("shared_resource_ids") or []
    for domain in domains:
        if domain not in SHARED_LOCK_DOMAINS:
            problems.append(f"{label}: unknown shared_resource_id '{domain}' (GLOBAL_UNKNOWN)")
    return problems


def check(matrix: dict[str, Any], packet: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
    """Produce a verdict for the given matrix and optional pair packet."""
    mode = str(matrix.get("mode", "")).upper()
    owners = matrix.get("owners") or []
    result: dict[str, Any] = {
        "checker": "CHECK_PARALLEL_DISPATCH",
        "matrix_mode": mode or "UNSPECIFIED",
        "owner_count": len(owners),
        "verdict": "CONFLICT",
        "reasons": [],
        "conflicts": {},
    }

    if not owners:
        result["verdict"] = "INVALID_INPUT"
        result["reasons"].append("matrix has zero owners — nothing to compare")
        return EXIT_INVALID, result

    violations: list[str] = []
    for index, owner in enumerate(owners):
        violations.extend(_validate_owner(owner, index))
    if violations:
        result["verdict"] = "CONFLICT"
        result["reasons"].extend(violations)
        return EXIT_CONFLICT, result

    if mode == "SERIALIZED_ONLY":
        result["verdict"] = "SERIALIZED_ONLY"
        result["reasons"].append(
            "matrix declares SERIALIZED_ONLY; no two-writer dispatch is permitted, "
            "so no disjointness proof is required"
        )
        return EXIT_SERIALIZED_ONLY, result

    # Pair packet names the two owners to compare. Without it, compare the first
    # two owners in declared order.
    if packet:
        pair = packet.get("pair") or []
        labels = [str(item) for item in pair]
    else:
        labels = [str(owners[0].get("lease_owner")), str(owners[1].get("lease_owner"))]

    if len(labels) != 2:
        result["verdict"] = "INVALID_INPUT"
        result["reasons"].append("pair packet must name exactly two owners")
        return EXIT_INVALID, result

    by_label = {str(owner.get("lease_owner")): owner for owner in owners}
    missing = [label for label in labels if label not in by_label]
    if missing:
        result["verdict"] = "INVALID_INPUT"
        result["reasons"].append(f"pair packet references unknown owner(s): {', '.join(missing)}")
        return EXIT_INVALID, result

    left, right = (by_label[labels[0]], by_label[labels[1]])

    if left.get("worktree_id") == right.get("worktree_id"):
        result["conflicts"]["same_worktree"] = [str(left.get("worktree_id"))]

    # write-vs-write
    ww = _overlap(left.get("write_paths") or [], right.get("write_paths") or [])
    if ww:
        result["conflicts"]["write_vs_write"] = ww

    # write-vs-read on mutable inputs (both directions)
    wr = _overlap(left.get("write_paths") or [], right.get("read_paths") or [])
    rw = _overlap(right.get("write_paths") or [], left.get("read_paths") or [])
    if wr or rw:
        result["conflicts"]["write_vs_read"] = sorted(set(wr) | set(rw))

    # generated artifacts and fixtures
    gen = _overlap(left.get("generated_paths") or [], right.get("generated_paths") or [])
    if gen:
        result["conflicts"]["generated"] = gen
    fix = _overlap(left.get("test_fixture_paths") or [], right.get("test_fixture_paths") or [])
    if fix:
        result["conflicts"]["fixtures"] = fix

    # shared lock domains
    shared = sorted(set(left.get("shared_resource_ids") or []) & set(right.get("shared_resource_ids") or []))
    if shared:
        result["conflicts"]["shared_domains"] = shared

    # interface contract hashes — same interface edited by both is a conflict
    iface = sorted(
        set(left.get("interface_contract_hashes") or [])
        & set(right.get("interface_contract_hashes") or [])
    )
    if iface:
        result["conflicts"]["interface_hashes"] = iface

    if result["conflicts"]:
        result["verdict"] = "CONFLICT"
        result["reasons"].append(
            "writers are not disjoint: " + ", ".join(sorted(result["conflicts"]))
        )
        return EXIT_CONFLICT, result

    result["verdict"] = "DISJOINT"
    result["reasons"].append("no write/write, write/read, generated, fixture, domain or interface overlap")
    return EXIT_DISJOINT, result


def _self_test() -> int:
    """Mutation self-tests proving the checker rejects unsafe dispatches."""
    base_owner = {
        "lease_owner": "A",
        "todo_ids": ["T-1"],
        "worktree_id": "wt-a",
        "base_head": "abc123",
        "read_paths": ["twin-core/app/services/x.py"],
        "write_paths": ["twin-core/app/services/a.py"],
        "generated_paths": ["client/dist/index.html"],
        "test_fixture_paths": ["twin-core/tests/fixtures/r4/f1.json"],
        "shared_resource_ids": [],
        "empty_lists_attested": True,
        "interface_contract_hashes": ["sha256:aaa"],
    }
    other_owner = {
        "lease_owner": "B",
        "todo_ids": ["T-2"],
        "worktree_id": "wt-b",
        "base_head": "abc123",
        "read_paths": ["twin-core/app/services/y.py"],
        "write_paths": ["twin-core/app/services/b.py"],
        "generated_paths": ["client/dist/y.html"],
        "test_fixture_paths": ["twin-core/tests/fixtures/r4/f2.json"],
        "shared_resource_ids": ["API_ROUTES"],
        "empty_lists_attested": True,
        "interface_contract_hashes": ["sha256:bbb"],
    }

    cases: list[tuple[str, dict[str, Any], dict[str, Any] | None, int]] = [
        ("disjoint pair passes", {"mode": "PARALLEL_ALLOWED", "owners": [base_owner, other_owner]}, None, EXIT_DISJOINT),
        (
            "overlapping write paths rejected",
            {"mode": "PARALLEL_ALLOWED", "owners": [base_owner, {**other_owner, "write_paths": ["twin-core/app/services/a.py"]}]},
            None,
            EXIT_CONFLICT,
        ),
        (
            "write-vs-read rejected",
            {"mode": "PARALLEL_ALLOWED", "owners": [base_owner, {**other_owner, "read_paths": ["twin-core/app/services/a.py"]}]},
            None,
            EXIT_CONFLICT,
        ),
        (
            "shared lock domain rejected",
            {"mode": "PARALLEL_ALLOWED", "owners": [base_owner, {**other_owner, "shared_resource_ids": ["API_ROUTES"], "write_paths": ["x/y.py"]}, {**other_owner, "lease_owner": "C", "shared_resource_ids": ["API_ROUTES"], "write_paths": ["x/z.py"]}]},
            {"pair": ["B", "C"]},
            EXIT_CONFLICT,
        ),
        (
            "same worktree rejected",
            {"mode": "PARALLEL_ALLOWED", "owners": [base_owner, {**other_owner, "worktree_id": "wt-a"}]},
            None,
            EXIT_CONFLICT,
        ),
        (
            "omitted required field rejected",
            {"mode": "PARALLEL_ALLOWED", "owners": [base_owner, {k: v for k, v in other_owner.items() if k != "read_paths"}]},
            None,
            EXIT_CONFLICT,
        ),
        (
            "unattested empty list rejected",
            {"mode": "PARALLEL_ALLOWED", "owners": [base_owner, {**other_owner, "generated_paths": [], "empty_lists_attested": False}]},
            None,
            EXIT_CONFLICT,
        ),
        (
            "unknown shared domain rejected",
            {"mode": "PARALLEL_ALLOWED", "owners": [base_owner, {**other_owner, "shared_resource_ids": ["NOT_A_DOMAIN"]}]},
            None,
            EXIT_CONFLICT,
        ),
        (
            "ancestor path overlap rejected",
            {"mode": "PARALLEL_ALLOWED", "owners": [base_owner, {**other_owner, "write_paths": ["twin-core/app/services/"]}]},
            None,
            EXIT_CONFLICT,
        ),
        ("serialized_only short-circuits", {"mode": "SERIALIZED_ONLY", "owners": [base_owner]}, None, EXIT_SERIALIZED_ONLY),
        ("zero owners invalid", {"mode": "PARALLEL_ALLOWED", "owners": []}, None, EXIT_INVALID),
    ]

    failures = 0
    for name, matrix, packet, expected in cases:
        actual, result = check(matrix, packet)
        ok = actual == expected
        if not ok:
            failures += 1
        print(
            json.dumps(
                {
                    "case": name,
                    "expected_exit": expected,
                    "actual_exit": actual,
                    "verdict": result["verdict"],
                    "status": "PASS" if ok else "FAIL",
                },
                sort_keys=True,
            )
        )
    summary = {"self_test_cases": len(cases), "failures": failures, "status": "PASS" if failures == 0 else "FAIL"}
    print(json.dumps(summary, sort_keys=True))
    return 0 if failures == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only ownership-conflict checker for parallel writer dispatch (§0D)."
    )
    parser.add_argument("--matrix", required=False, help="Path to OWNER_LOCK_MATRIX.json")
    parser.add_argument("--packet", required=False, help="Path to a pair packet naming two lease_owners")
    parser.add_argument("--self-test", action="store_true", help="Run mutation self-tests and exit")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    if not args.matrix:
        print(json.dumps({"verdict": "INVALID_INPUT", "reasons": ["--matrix is required"]}))
        return EXIT_INVALID

    try:
        matrix = json.loads(Path(args.matrix).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"verdict": "INVALID_INPUT", "reasons": [f"cannot read matrix: {exc}"]}))
        return EXIT_INVALID

    packet = None
    if args.packet:
        try:
            packet = json.loads(Path(args.packet).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(json.dumps({"verdict": "INVALID_INPUT", "reasons": [f"cannot read packet: {exc}"]}))
            return EXIT_INVALID

    code, result = check(matrix, packet)
    for reason in result["reasons"]:
        print(f"[check-parallel-dispatch] {reason}", file=sys.stderr)
    print(json.dumps(result, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
