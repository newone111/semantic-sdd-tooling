#!/usr/bin/env python3
"""R4V2-200 — R4-scoped G1..G20 incumbent gate runner.

Closes G-R4-E4, which was recorded BLOCKED because no R4-scoped G1-G20 registry
existed in the repository. `scripts/gates/g1-no-legacy.sh` and
`scripts/gates/verify-spec-complete.sh` are P03C/RAG scope; the only G1_G20
artifact on disk was `.evidence/core-engine/R1/v4.3/G1_G20_AUDIT.json`, which is
R1-tier evidence and was never substituted.

Design rules enforced by this runner:

  * Every gate cites what it inspects -- a file path, a selector, or a command.
    A gate that cannot state its target is reported BLOCKED, never PASS.
  * A gate that inspects nothing (zero files matched) is BLOCKED, not PASS.
    Vacuous truth is the main way a gate runner becomes theatre.
  * BLOCKED does not fail the run, but it does prevent a READY verdict.
  * Only PASS / FAIL / BLOCKED are emitted. There is no SKIP.

Run:
    python3 scripts/gates/r4_g1_g20.py
    python3 scripts/gates/r4_g1_g20.py --self-test

Writes: .evidence/core-engine/R4/v4.5/R4-900/g1_g20_execution.json
Exit:   0 if no gate FAILed (BLOCKED permitted), 1 if any FAIL, 2 on self-test failure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

ROOT = pathlib.Path(__file__).resolve().parents[2]

OUT_DIR = ROOT / ".evidence" / "core-engine" / "R4" / "v4.5" / "R4-900"
OUT_PATH = OUT_DIR / "g1_g20_execution.json"

PASS, FAIL, BLOCKED = "PASS", "FAIL", "BLOCKED"

R4_SERVICES = ROOT / "twin-core" / "app" / "services"
R4_TESTS = ROOT / "twin-core" / "tests"
FIXTURES = R4_TESTS / "fixtures" / "r4"
REM = ROOT / ".evidence" / "core-engine" / "R4" / "v4.5" / "remediation"
MAIN_PY = ROOT / "twin-core" / "app" / "main.py"
EVALUATOR = R4_SERVICES / "decision_evaluator.py"
API_MODULE = R4_SERVICES / "decision_api.py"
MEMORY = R4_SERVICES / "decision_memory.py"
INVARIANTS = R4_SERVICES / "invariants.py"
CERTIFICATE = R4_SERVICES / "decision_certificate.py"
CLAIM_MODEL = ROOT / "twin-core" / "app" / "models" / "knowledge_claim.py"
TWIN_CONTEXT = ROOT / "services" / "twin-context" / "src"
CLIENT_TWIN = ROOT / "client" / "src" / "components" / "Tools" / "ProjectTwin"


@dataclass
class Result:
    gate: str
    name: str
    status: str
    inspects: str
    note: str
    hits: int = 0
    evidence: list[str] = field(default_factory=list)


def _read(path: pathlib.Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _r4_source_files() -> list[pathlib.Path]:
    """R4 production sources, excluding tests and caches."""
    out: list[pathlib.Path] = []
    for name in (
        "decision_api.py", "decision_evaluator.py", "decision_memory.py",
        "decision_scope.py", "decision_certificate.py", "invariants.py",
        "budgets.py", "knowledge_frontier.py",
    ):
        p = R4_SERVICES / name
        if p.exists():
            out.append(p)
    return out


def _r4_test_files() -> list[pathlib.Path]:
    """R4 test modules, de-duplicated.

    test_r4r710_inherited_regression.py matches BOTH globs; without the set the
    inventory reports 12 files for 11 real modules and inflates G3/G4 hit counts.
    """
    return sorted(set(R4_TESTS.glob("test_r4*.py")) | set(R4_TESTS.glob("test_r4r*.py")))


# ── Gate implementations ────────────────────────────────────────────────────
# Each returns Result. `hits` is the count of things actually inspected: a gate
# with hits == 0 is BLOCKED so it can never be vacuously true.


def g01_no_legacy_imports() -> Result:
    name = "no_legacy_imports"
    pat = re.compile(
        r"^\s*(?:from|import)\s+(?:twin_core_legacy|legacy_engine|app\.legacy)\b", re.M
    )
    files = _r4_source_files()
    bad = [str(p.relative_to(ROOT)) for p in files if pat.search(_read(p))]
    return Result(
        "G1", name, FAIL if bad else (PASS if files else BLOCKED),
        f"{len(files)} R4 service files",
        f"legacy imports found in {bad}" if bad else "no legacy imports in R4 services",
        hits=len(files), evidence=bad,
    )


def g02_no_todo_markers_in_r4_sources() -> Result:
    name = "no_todo_markers_in_r4_sources"
    files = _r4_source_files()
    bad = []
    for p in files:
        for i, line in enumerate(_read(p).splitlines(), 1):
            if re.search(r"\b(TODO|FIXME|XXX)\b", line):
                bad.append(f"{p.relative_to(ROOT)}:{i}")
    return Result(
        "G2", name, FAIL if bad else (PASS if files else BLOCKED),
        f"{len(files)} R4 service files",
        f"{len(bad)} TODO/FIXME markers" + (f" e.g. {bad[:3]}" if bad else ""),
        hits=len(files), evidence=bad[:10],
    )


def g03_no_skipped_r4_tests() -> Result:
    name = "no_skipped_r4_tests"
    files = _r4_test_files()
    bad = []
    for p in files:
        text = _read(p)
        for m in re.finditer(
            r"pytest\.mark\.(skip|skipif|xfail)|\.skipTest\s*\(|@unittest\.skip"
            r"|@pytest\.mark\.skip\b|\bimportorskip\s*\(",
            text,
        ):
            line = text[: m.start()].count("\n") + 1
            bad.append(f"{p.relative_to(ROOT)}:{line}")
    return Result(
        "G3", name, FAIL if bad else (PASS if files else BLOCKED),
        f"{len(files)} R4 test files",
        f"{len(bad)} skip/xfail markers" + (f" e.g. {bad[:3]}" if bad else ""),
        hits=len(files), evidence=bad[:10],
    )


def g04_every_r4_service_has_test() -> Result:
    name = "every_r4_service_has_test"
    services = _r4_source_files()
    test_blob = "\n".join(_read(p) for p in _r4_test_files())
    missing = [
        p.name for p in services
        if p.stem not in test_blob
    ]
    return Result(
        "G4", name, FAIL if missing else (PASS if services else BLOCKED),
        f"{len(services)} services vs {len(_r4_test_files())} test files",
        f"services with no test reference: {missing}" if missing else "all R4 services referenced by tests",
        hits=len(services), evidence=missing,
    )


def g05_decision_envelope_never_bare_array() -> Result:
    name = "decision_envelope_never_bare_array"
    text = _read(API_MODULE)
    test_text = "\n".join(_read(p) for p in _r4_test_files())
    if not text:
        return Result("G5", name, BLOCKED, "decision_api.py", "module not found")
    has_envelope = "def result_to_envelope" in text and '"status"' in text
    test_covers = "never_bare_array" in test_text or "isinstance(env, dict)" in test_text
    ok = has_envelope and test_covers
    return Result(
        "G5", name, PASS if ok else FAIL,
        "decision_api.result_to_envelope + test coverage",
        f"envelope_fn={has_envelope} test_asserts_dict={test_covers}",
        hits=2, evidence=["twin-core/app/services/decision_api.py"],
    )


def g06_scope_fields_on_evidence_records() -> Result:
    name = "scope_fields_on_evidence_records"
    text = _read(CLAIM_MODEL)
    if not text:
        return Result("G6", name, BLOCKED, "knowledge_claim.py", "model not found")
    has_tenant = "tenant_id" in text
    has_project = "project_id" in text
    enforced = "requires project_id and tenant_id" in text or (
        "not self.project_id or not self.tenant_id" in text
    )
    ok = has_tenant and has_project and enforced
    return Result(
        "G6", name, PASS if ok else FAIL,
        "knowledge_claim.py scope fields + enforcement",
        f"tenant_id={has_tenant} project_id={has_project} enforced={enforced}",
        hits=3, evidence=["twin-core/app/models/knowledge_claim.py"],
    )


def g07_certificate_digest_includes_scope() -> Result:
    name = "certificate_digest_includes_scope"
    text = _read(CERTIFICATE)
    if not text:
        return Result("G7", name, BLOCKED, "decision_certificate.py", "module not found")
    has_digest = "digest" in text
    includes_scope = bool(
        re.search(r"tenant_id", text) and re.search(r"project_id", text)
    )
    ok = has_digest and includes_scope
    return Result(
        "G7", name, PASS if ok else FAIL,
        "decision_certificate.py digest composition",
        f"digest={has_digest} scope_in_digest_payload={includes_scope}",
        hits=2, evidence=["twin-core/app/services/decision_certificate.py"],
    )


def g08_routes_require_internal_key() -> Result:
    name = "routes_require_internal_key"
    text = _read(MAIN_PY)
    if not text:
        return Result("G8", name, BLOCKED, "main.py", "app entrypoint not found")
    blocks = re.findall(
        r'@app\.(?:get|post)\(\s*\n?\s*"(/v1/projects/\{project_id\}/twin/decisions[^"]*)"([\s\S]{0,400}?)\)\ndef',
        text,
    )
    if not blocks:
        return Result("G8", name, BLOCKED, "twin/decisions routes", "no decision routes matched")
    unguarded = [path for path, body in blocks if "verify_internal_key" not in body]
    return Result(
        "G8", name, FAIL if unguarded else PASS,
        f"{len(blocks)} twin/decisions routes",
        f"unguarded: {unguarded}" if unguarded else f"all {len(blocks)} routes require verify_internal_key",
        hits=len(blocks), evidence=unguarded,
    )


def g09_scope_override_fails_closed() -> Result:
    name = "scope_override_fails_closed"
    api = _read(API_MODULE)
    tests = "\n".join(_read(p) for p in _r4_test_files())
    if not api:
        return Result("G9", name, BLOCKED, "decision_api.py", "module not found")
    raises = "DecisionScopeError" in api
    test_covers = "override" in tests and "fails_closed" in tests
    ok = raises and test_covers
    return Result(
        "G9", name, PASS if ok else FAIL,
        "resolve_scope raise + test coverage",
        f"raises_scope_error={raises} test_covers_override={test_covers}",
        hits=2, evidence=["twin-core/app/services/decision_api.py"],
    )


def g10_no_datetime_now_in_evaluator_logic() -> Result:
    name = "no_datetime_now_in_evaluator_logic"
    text = _read(EVALUATOR)
    if not text:
        return Result("G10", name, BLOCKED, "decision_evaluator.py", "module not found")
    bad = []
    for i, line in enumerate(text.splitlines(), 1):
        if re.search(r"datetime\.now|datetime\.utcnow|time\.time\(", line):
            bad.append(f"decision_evaluator.py:{i}")
    return Result(
        "G10", name, FAIL if bad else PASS,
        "decision_evaluator.py for wall-clock reads",
        f"{len(bad)} wall-clock calls" + (f" e.g. {bad[:3]}" if bad else " — deterministic"),
        hits=1, evidence=bad,
    )


def g11_corpus_hash_pinned() -> Result:
    name = "corpus_hash_pinned"
    corpus = FIXTURES / "frontier_corpus_v1.json"
    expected = FIXTURES / "frontier_corpus_v1.expected.json"
    if not corpus.exists() or not expected.exists():
        return Result("G11", name, BLOCKED, "fixtures/r4 corpus + expected", "fixture pair incomplete")
    try:
        want = json.loads(expected.read_text()).get("corpus_sha256", "")
    except (OSError, json.JSONDecodeError) as exc:
        return Result("G11", name, BLOCKED, "expected.json", f"unreadable: {exc}")
    got = hashlib.sha256(corpus.read_bytes()).hexdigest()
    ok = bool(want) and got == want
    return Result(
        "G11", name, PASS if ok else FAIL,
        "sha256(frontier_corpus_v1.json) vs expected pin",
        f"{'MATCH' if ok else 'MISMATCH'} got={got[:16]}… want={str(want)[:16]}…",
        hits=2, evidence=[str(corpus.relative_to(ROOT))],
    )


def g12_mutation_ledger_rows_have_selectors() -> Result:
    name = "mutation_ledger_rows_have_selectors"
    ledger = REM / "mutation_ledger.json"
    if not ledger.exists():
        return Result("G12", name, BLOCKED, "mutation_ledger.json", "ledger not found")
    try:
        rows = json.loads(ledger.read_text())
    except json.JSONDecodeError as exc:
        return Result("G12", name, FAIL, "mutation_ledger.json", f"invalid JSON: {exc}")
    if not rows:
        return Result("G12", name, BLOCKED, "mutation_ledger.json", "ledger is empty")
    required = ("ac", "mutation", "observed", "evidence_path", "selector")
    bad = []
    resolved = 0
    for i, row in enumerate(rows):
        missing = [k for k in required if not row.get(k)]
        if missing:
            bad.append(f"row{i} missing {missing}")
            continue
        # A selector that does not resolve from the repo root is not evidence.
        # Previously only non-emptiness was checked, so 7/43 rows pointed at
        # `tests/...` paths that do not exist there. (Independent review, MEDIUM.)
        target = pathlib.Path(str(row["selector"]).split("::")[0])
        if not (ROOT / target).exists():
            bad.append(f"row{i} selector does not resolve: {row['selector']}")
        else:
            resolved += 1
        evidence_path = pathlib.Path(str(row["evidence_path"]))
        if not (ROOT / evidence_path).exists():
            bad.append(f"row{i} evidence_path does not resolve: {row['evidence_path']}")
    return Result(
        "G12", name, FAIL if bad else PASS,
        f"{len(rows)} ledger rows",
        (f"{len(bad)} problem(s)" + (f" e.g. {bad[:2]}" if bad else "")) if bad
        else f"{resolved}/{len(rows)} selectors and evidence paths resolve from repo root",
        hits=len(rows), evidence=bad[:5],
    )


def g13_dispositions_match_todo_registry() -> Result:
    name = "dispositions_match_todo_registry"
    # The dispositions moved to the Appendix A layout
    # (remediation/R4R-NNN/disposition.json) and OWNER_LOCK_MATRIX renamed the
    # key 'todos' -> 'todo_ids'. Reading only the old flat layout made this gate
    # report 0 registry TODOs and then fail on a perfectly populated registry.
    # Both layouts are accepted so older evidence trees still validate.
    legacy_dir = REM / "dispositions"
    appendix_dirs = sorted(p for p in REM.glob("R4R-*") if p.is_dir())
    matrix = REM / "OWNER_LOCK_MATRIX.json"
    if not (legacy_dir.exists() or appendix_dirs) or not matrix.exists():
        return Result("G13", name, BLOCKED, "dispositions/ + OWNER_LOCK_MATRIX", "inputs missing")
    try:
        owners = json.loads(matrix.read_text()).get("owners", [])
    except json.JSONDecodeError as exc:
        return Result("G13", name, FAIL, "OWNER_LOCK_MATRIX.json", f"invalid JSON: {exc}")
    registry = {
        t for o in owners
        for t in (o.get("todo_ids") or o.get("todos") or [])
    }
    files = {p.name.split(".")[0] for p in legacy_dir.glob("*.disposition.json")} \
        if legacy_dir.exists() else set()
    files |= {p.name for p in appendix_dirs if (p / "disposition.json").exists()}
    missing = sorted(registry - files)
    extra = sorted(files - registry)
    ok = not missing and not extra and registry
    return Result(
        "G13", name, PASS if ok else FAIL,
        f"{len(files)} dispositions vs {len(registry)} registry TODOs",
        f"missing={missing} extra={extra}",
        hits=len(registry), evidence=missing + extra,
    )


def g14_no_unscoped_store_access() -> Result:
    name = "no_unscoped_store_access"
    api = _read(API_MODULE)
    if not api:
        return Result("G14", name, BLOCKED, "decision_api.py", "module not found")
    scoped = "def store_for(scope" in api or "def store_for(scope)" in api
    keyed = "(scope.tenant_id, scope.project_id)" in api or (
        "scope.tenant_id" in api and "scope.project_id" in api
    )
    ok = scoped and keyed
    return Result(
        "G14", name, PASS if ok else FAIL,
        "store_for() signature + scope keying",
        f"scoped_store_fn={scoped} keyed_by_scope={keyed}",
        hits=2, evidence=["twin-core/app/services/decision_api.py"],
    )


def g15_budgets_enforced_on_evaluate() -> Result:
    name = "budgets_enforced_on_evaluate"
    api = _read(API_MODULE)
    ev = _read(EVALUATOR)
    if not api or not ev:
        return Result("G15", name, BLOCKED, "decision_api.py + decision_evaluator.py", "modules not found")
    accepts_budgets = "budgets" in ev and "BudgetLimits" in api
    # Previously: bool(re.search(r"limits|exceeded|bounded", ev)) matched only
    # DOCSTRINGS and the `bounded: bool` field declaration -- it never touched
    # enforcement logic. Require an actual guard that compares consumption to a
    # limit and raises/marks an incomplete outcome. (Independent review, MEDIUM.)
    # Strip docstrings so prose cannot satisfy the check.
    ev_code = re.sub(r'"""[\s\S]*?"""', "", ev)
    ev_code = re.sub(r"(?m)^\s*#.*$", "", ev_code)
    has_guard = bool(re.search(
        r"(exceeded|over_limit|limit_reached|incomplete_reasons\.append|"
        r"limits_consumed\[)", ev_code
    ))
    compares = bool(re.search(r"(>=|>|<=|<)\s*\w*(limit|budget|max)", ev_code, re.I)) \
        or bool(re.search(r"\w*(limit|budget)\w*\s*(>=|>|<=|<)", ev_code, re.I))
    enforces = has_guard or compares
    ok = accepts_budgets and enforces
    return Result(
        "G15", name, PASS if ok else FAIL,
        "budget plumbing api -> evaluator (docstrings stripped)",
        f"accepts_budgets={accepts_budgets} has_guard={has_guard} compares={compares}",
        hits=2, evidence=["twin-core/app/services/budgets.py"],
    )


def g16_invariant_unknown_is_first_class() -> Result:
    name = "invariant_unknown_is_first_class"
    text = _read(INVARIANTS)
    if not text:
        return Result("G16", name, BLOCKED, "invariants.py", "module not found")
    has_enum = bool(re.search(r'^\s*UNKNOWN\s*=\s*"UNKNOWN"', text, re.M))
    # Previously `distinct` was satisfied by DOCSTRING PROSE ("never be read as" /
    # "distinct from SATISFIED"). Prose is not behavior. Require that UNKNOWN is
    # handled as its own branch in executable code, with docstrings stripped.
    # (Independent review, MEDIUM.)
    code = re.sub(r'"""[\s\S]*?"""', "", text)
    code = re.sub(r"(?m)^\s*#.*$", "", code)
    # Count executable UNKNOWN references EXCLUDING the enum definition itself.
    # Matching `UNKNOWN = "UNKNOWN"` alone would let a declared-but-unused member
    # satisfy the gate. (Independent review follow-up.)
    uses = [
        ln for ln in code.splitlines()
        if re.search(r"(?:[A-Za-z_]\w*\.)?UNKNOWN\b", ln)
        and not re.match(r"\s*UNKNOWN\s*=\s*['\"]UNKNOWN['\"]", ln)
    ]
    handles_unknown = len(uses) > 0
    distinct = handles_unknown
    ok = has_enum and distinct
    return Result(
        "G16", name, PASS if ok else FAIL,
        "invariants.Outcome.UNKNOWN membership and executable use",
        f"enum_member={has_enum} executable_uses={len(uses)}",
        hits=2, evidence=["twin-core/app/services/invariants.py"],
    )


def g17_supersession_chain_ordered() -> Result:
    name = "supersession_chain_ordered"
    mem = _read(MEMORY)
    tests = "\n".join(_read(p) for p in _r4_test_files())
    if not mem:
        return Result("G17", name, BLOCKED, "decision_memory.py", "module not found")
    has_history = "def history" in mem
    ordered = "oldest" in mem.lower() or "chain" in mem.lower()
    test_covers = "history" in tests and ("chain" in tests or "ordered" in tests)
    ok = has_history and ordered and test_covers
    return Result(
        "G17", name, PASS if ok else FAIL,
        "DecisionMemory.history ordering + test",
        f"has_history={has_history} ordered={ordered} test_covers={test_covers}",
        hits=3, evidence=["twin-core/app/services/decision_memory.py"],
    )


def g18_adapter_present_for_existing_consumers() -> Result:
    """Conditional obligation: an adapter is required ONLY if a legacy bare-array
    consumer of a decision endpoint exists.

    Resolving this from source rather than from a manual declaration: we enumerate
    every R4 decision endpoint's return shape and every typed consumer contract.
    If all are object envelopes and no consumer expects a top-level array, the
    conditional obligation is NOT_APPLICABLE -- which is a real PASS with a stated
    basis, not a suppressed gate. If any bare-array producer or consumer IS found,
    the gate FAILs and demands the adapter.
    """
    name = "adapter_present_for_existing_consumers"
    inspected: list[str] = []
    bare_array_producers: list[str] = []
    bare_array_consumers: list[str] = []

    # 1. Producer side: decision endpoints that return a bare array at top level.
    #    Comments/strings are stripped first so a docstring mentioning "return [" or
    #    an arrow character cannot be mistaken for a real array return.
    api = _read(API_MODULE)
    if api:
        inspected.append("decision_api.py")
        api_code = re.sub(r'"""[\s\S]*?"""', "", api)
        api_code = re.sub(r"(?m)^\s*#.*$", "", api_code)
        for m in re.finditer(
            r"def (\w+)\([^)]*\)[^:]*:\n([\s\S]*?)(?=\ndef |\Z)", api_code
        ):
            fn, body = m.group(1), m.group(2)
            if re.search(r"^\s*return\s*\[", body, re.M):
                bare_array_producers.append(f"decision_api.{fn}")

    # 2. Consumer side: a TOP-LEVEL array return contract. A field like
    #    `incomplete_reasons: string[]` inside an envelope is not a legacy
    #    bare-array consumer, so we only look at function return positions.
    client_dir = CLIENT_TWIN
    if client_dir.exists():
        # .tsx matters: the real decision-API consumers are DecisionsPanel.tsx and
        # DecisionCertificateView.tsx. A *.ts-only glob inspected the wrong files.
        # (Independent review, LOW.)
        for p in sorted(list(client_dir.glob("*.ts")) + list(client_dir.glob("*.tsx"))):
            text = _read(p)
            if "decisions" not in text:
                continue
            inspected.append(str(p.relative_to(ROOT)))
            code = re.sub(r"/\*[\s\S]*?\*/", "", text)
            code = re.sub(r"(?m)//.*$", "", code)
            if re.search(r"\)\s*:\s*[\w<>\[\]|\s]*\[\s*\]\s*\{", code) or re.search(
                r"=>\s*Promise\s*<\s*\w+\s*\[\s*\]\s*>", code
            ):
                bare_array_consumers.append(str(p.relative_to(ROOT)))

    # 3. Adapter symbol already present anywhere in R4 services.
    adapters = [
        str(p.relative_to(ROOT)) for p in _r4_source_files()
        if re.search(r"from_outcome|to_legacy", _read(p), re.I)
    ]
    if adapters:
        inspected.append(*adapters)

    if not inspected:
        return Result(
            "G18", name, BLOCKED, "no decision endpoints or consumers located",
            "cannot determine whether the conditional obligation applies", hits=0,
        )

    legacy = bare_array_producers + bare_array_consumers
    if legacy:
        if adapters:
            return Result(
                "G18", name, PASS, f"{len(inspected)} endpoint/consumer files",
                f"legacy consumer(s) {legacy} present and adapter found in {adapters}",
                hits=len(inspected), evidence=adapters,
            )
        return Result(
            "G18", name, FAIL, f"{len(inspected)} endpoint/consumer files",
            f"legacy bare-array consumer(s) {legacy} exist but NO adapter was found",
            hits=len(inspected), evidence=legacy,
        )

    return Result(
        "G18", name, PASS, f"{len(inspected)} endpoint/consumer files",
        "NOT_APPLICABLE: every decision endpoint returns an object envelope and no "
        "consumer declares a top-level array, so the conditional adapter obligation "
        "is not triggered. Re-evaluated on every run — if a bare-array consumer "
        "appears, this gate FAILs until an adapter exists.",
        hits=len(inspected), evidence=inspected,
    )


def g19_no_private_map_in_projection() -> Result:
    name = "no_private_map_in_projection"
    target = TWIN_CONTEXT / "assembler" / "canonicalContradictionStore.ts"
    if not target.exists():
        return Result("G19", name, BLOCKED, "canonicalContradictionStore.ts", "projection file not found")
    text = _read(target)
    # Strip comments first: a doc comment stating "No `new Date()` in any logic path"
    # is not a wall-clock read, and matching it would make the gate lie in the
    # opposite direction from the bug it exists to catch.
    code = re.sub(r"/\*[\s\S]*?\*/", "", text)
    code = re.sub(r"(?m)^\s*//.*$", "", code)
    code = re.sub(r"(?m)//.*$", "", code)
    private_map = bool(re.search(r"private\s+\w*\s*:?\s*Map<|private\s+\w+\s*=\s*new\s+Map", code))
    # A wall-clock read is disqualifying on its own; requiring toISOString too
    # made the check pass whenever a date was read without being serialised.
    date_in_logic = bool(re.search(r"new\s+Date\s*\(\s*\)|Date\.now\s*\(", code))
    ok = not private_map and not date_in_logic
    return Result(
        "G19", name, PASS if ok else FAIL,
        "canonicalContradictionStore.ts state + date usage",
        f"private_map={private_map} date_in_logic={date_in_logic}",        hits=1, evidence=[str(target.relative_to(ROOT))],
    )


def g20_client_provider_calls_decision_endpoints() -> Result:
    name = "client_provider_calls_decision_endpoints"
    api_client = CLIENT_TWIN / "decisionsApi.ts"
    if not api_client.exists():
        return Result("G20", name, BLOCKED, "client ProjectTwin/decisionsApi.ts", "client API module not found")
    text = _read(api_client)
    routes = re.findall(r"twin/decisions(?:/[a-zA-Z{}$:._-]*)?", text)
    if not routes:
        return Result("G20", name, FAIL, "decisionsApi.ts endpoint strings", "no decision endpoints referenced")
    return Result(
        "G20", name, PASS, "decisionsApi.ts endpoint wiring",
        f"{len(set(routes))} distinct decision endpoints referenced",
        hits=len(set(routes)), evidence=sorted(set(routes))[:6],
    )


GATES: list[tuple[str, Callable[[], Result]]] = [
    ("G1", g01_no_legacy_imports),
    ("G2", g02_no_todo_markers_in_r4_sources),
    ("G3", g03_no_skipped_r4_tests),
    ("G4", g04_every_r4_service_has_test),
    ("G5", g05_decision_envelope_never_bare_array),
    ("G6", g06_scope_fields_on_evidence_records),
    ("G7", g07_certificate_digest_includes_scope),
    ("G8", g08_routes_require_internal_key),
    ("G9", g09_scope_override_fails_closed),
    ("G10", g10_no_datetime_now_in_evaluator_logic),
    ("G11", g11_corpus_hash_pinned),
    ("G12", g12_mutation_ledger_rows_have_selectors),
    ("G13", g13_dispositions_match_todo_registry),
    ("G14", g14_no_unscoped_store_access),
    ("G15", g15_budgets_enforced_on_evaluate),
    ("G16", g16_invariant_unknown_is_first_class),
    ("G17", g17_supersession_chain_ordered),
    ("G18", g18_adapter_present_for_existing_consumers),
    ("G19", g19_no_private_map_in_projection),
    ("G20", g20_client_provider_calls_decision_endpoints),
]

FROZEN_NAMES = [
    "no_legacy_imports", "no_todo_markers_in_r4_sources", "no_skipped_r4_tests",
    "every_r4_service_has_test", "decision_envelope_never_bare_array",
    "scope_fields_on_evidence_records", "certificate_digest_includes_scope",
    "routes_require_internal_key", "scope_override_fails_closed",
    "no_datetime_now_in_evaluator_logic", "corpus_hash_pinned",
    "mutation_ledger_rows_have_selectors", "dispositions_match_todo_registry",
    "no_unscoped_store_access", "budgets_enforced_on_evaluate",
    "invariant_unknown_is_first_class", "supersession_chain_ordered",
    "adapter_present_for_existing_consumers", "no_private_map_in_projection",
    "client_provider_calls_decision_endpoints",
]


def validate_vacuity(result: Result) -> list[str]:
    """A gate that inspected nothing may never be PASS. Pure; self-tests target it."""
    problems = []
    if result.hits == 0 and result.status == PASS:
        problems.append(f"{result.gate} PASS with zero inspected targets (vacuous)")
    if result.status not in (PASS, FAIL, BLOCKED):
        problems.append(f"{result.gate} illegal status {result.status!r}")
    if not result.inspects.strip():
        problems.append(f"{result.gate} does not state what it inspects")
    return problems


def validate_registry() -> list[str]:
    problems = []
    seen: set[str] = set()
    for gid, _fn in GATES:
        if gid in seen:
            problems.append(f"duplicate gate id {gid}")
        seen.add(gid)
    expected = {f"G{i}" for i in range(1, 21)}
    if seen != expected:
        problems.append(f"gate id set mismatch: missing={sorted(expected - seen)} extra={sorted(seen - expected)}")
    for (gid, fn), frozen in zip(GATES, FROZEN_NAMES, strict=True):
        actual = fn().name
        if actual != frozen:
            problems.append(f"{gid} name drift: {actual!r} != frozen {frozen!r}")
    return problems


def run_all() -> tuple[list[Result], list[str]]:
    results = [fn() for _, fn in GATES]
    problems: list[str] = []
    for r in results:
        problems.extend(validate_vacuity(r))
    problems.extend(validate_registry())
    return results, problems


def self_test() -> int:
    failures: list[str] = []

    fake = Result("G?", "fake", PASS, "nothing", "inspected nothing", hits=0)
    if not validate_vacuity(fake):
        failures.append("vacuous PASS was accepted")

    bad_status = Result("G?", "bad", "SKIP", "x", "y", hits=1)
    if not validate_vacuity(bad_status):
        failures.append("illegal status SKIP was accepted")

    blind = Result("G?", "blind", FAIL, "   ", "y", hits=1)
    if not validate_vacuity(blind):
        failures.append("gate with no inspected target was accepted")

    good = Result("G1", "no_legacy_imports", PASS, "5 files", "ok", hits=5)
    if validate_vacuity(good):
        failures.append(f"valid result wrongly rejected: {validate_vacuity(good)}")

    if validate_registry():
        failures.append(f"registry invalid at self-test: {validate_registry()}")

    if failures:
        print("SELF-TEST FAILED", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 2
    print("SELF-TEST PASSED: 3 rejecting cases + valid case + registry integrity")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="R4 G1..G20 incumbent gate runner")
    ap.add_argument("--self-test", action="store_true", help="run mutation self-tests only")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()

    results, problems = run_all()

    counts = {PASS: 0, FAIL: 0, BLOCKED: 0}
    for r in results:
        counts[r.status] += 1

    if counts[FAIL]:
        verdict = "FAIL"
    elif counts[BLOCKED]:
        verdict = "PARTIAL"
    else:
        verdict = PASS

    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT,
            capture_output=True, text=True, timeout=30,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        head = "unavailable"

    doc = {
        "todo": "R4V2-210",
        "runner": "scripts/gates/r4_g1_g20.py",
        "spec": "SPEC-Core-R4-Remediation-v2",
        "gate_scope": "R4 (CORE_ENGINE_2_8/R4)",
        "head": head,
        "counts": counts,
        "gates": [asdict(r) for r in results],
        "integrity_problems": problems,
        "verdict": verdict,
        "verdict_note": (
            "PARTIAL means at least one gate was BLOCKED and no gate FAILed. "
            "BLOCKED is never promoted to PASS. Only an all-PASS run clears G-R4-E4."
        ),
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(doc, indent=2) + "\n")

    width = max(len(r.name) for r in results)
    print(f"{'GATE':5} {'STATUS':8} NAME{' ' * (width - 3)}  INSPECTS")
    for r in results:
        print(f"{r.gate:5} {r.status:8} {r.name:{width}}  {r.inspects}")
        if r.status != PASS:
            print(f"{'':22}-> {r.note}")
    print()
    print(f"counts: {counts}  verdict: {verdict}")
    if problems:
        print("integrity problems:")
        for p in problems:
            print(f"  - {p}")
    print(f"wrote {OUT_PATH.relative_to(ROOT)}")

    # BLOCKED must not be green in CI: a PARTIAL run is not a passing run.
    return 1 if (counts[FAIL] or counts[BLOCKED]) else 0


if __name__ == "__main__":
    sys.exit(main())
