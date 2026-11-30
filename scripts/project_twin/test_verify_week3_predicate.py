#!/usr/bin/env python3
"""
Non-vacuity harness for the W3-V3 constraint predicate in reset.py.

SPEC: ARISH-v5_WEEK3_FINAL_CLOSURE_REMEDIATION_SPEC_v1.0 §6 P3.4.

Why this exists
---------------
The previous `_verify_w3_constraints_endpoint` accepted valid-empty output, so an
always-empty-constraints regression would still have printed `PASS 5/5` from
`verify-week3`. That made the cumulative Week-3 gate structurally unable to
detect the most likely regression of the W3-B constraint engine.

The predicate that replaces it (`_W3_CONSTRAINT_PREDICATE` in reset.py) is
embedded as source text because it is executed inside the twin-core container.
That indirection means a normal import cannot test it, so this harness exec()s
the same source text on the host and asserts the predicate actually rejects the
payload shapes it must reject. Without these tests, "verify-week3 passes" would
be unfalsifiable.

Run:
    python3 -m pytest scripts/project_twin/test_verify_week3_predicate.py -v
"""
import importlib.util
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_RESET_PATH = _REPO_ROOT / "scripts" / "project_twin" / "reset.py"


def _load_predicate():
    """Load reset.py and exec its embedded predicate source, returning the ns."""
    spec = importlib.util.spec_from_file_location("_w3_reset", _RESET_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    namespace = {}
    exec(module._W3_CONSTRAINT_PREDICATE, namespace)  # noqa: S102 - the point of the test
    return namespace


def _load_memory_predicate():
    """Load reset.py and exec its embedded MEMORY predicate source (SPEC v2.0 §7 R3).

    Same indirection as the constraint predicate: the source text is executed
    inside the memory-engine container, so it is exec()'d here on the host to
    prove it actually rejects the shapes it must reject — including the exact
    409 INDEX_NOT_READY body a wiped FalkorDB graph produced.
    """
    spec = importlib.util.spec_from_file_location("_w3_reset_mem", _RESET_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    namespace = {}
    exec(module._W3_MEMORY_PREDICATE, namespace)  # noqa: S102 - the point of the test
    return namespace


@pytest.fixture(scope="module")
def check_constraints():
    return _load_predicate()["check_constraints"]


@pytest.fixture(scope="module")
def check_memory():
    return _load_memory_predicate()["check_memory"]


def _load_asof_predicate():
    """Load reset.py and exec its embedded ASOF predicate source (SPEC v2.0 §8 R7).

    Same indirection as the other two predicates: the source text runs inside the
    twin-core container, so it is exec()'d here on the host to prove it rejects the
    payload shape that an un-wired `asOf` filter produces (a NON-EMPTY historical
    constraint list). Without this, "verify-week3 passes" would again be unable to
    fail for the very regression R7 exists to catch.
    """
    spec = importlib.util.spec_from_file_location("_w3_reset_asof", _RESET_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    namespace = {}
    exec(module._W3_ASOF_PREDICATE, namespace)  # noqa: S102 - the point of the test
    return namespace


@pytest.fixture(scope="module")
def check_time_scoped():
    return _load_asof_predicate()["check_constraints_time_scoped"]


def _constraint(
    source_entity_id="67f6ce4f-c81a-46e6-9e10-2febb0125891",
    type_="LATE_PROCUREMENT",
    score=40,
    severity="MEDIUM",
):
    return {
        "id": f"w3-{type_}-{source_entity_id}",
        "projectId": "224d21f4-27cb-45a2-b661-dfd97f925f8d",
        "sourceEntityId": source_entity_id,
        "affectedEntityIds": ["341e397c-0000-4000-8000-000000000002"],
        "type": type_,
        "reason": type_,
        "severity": severity,
        "score": score,
        "evidence": [
            {
                "type": "FACT",
                "sourceType": "erpnext",
                "sourceId": source_entity_id,
                "sourceLabel": "PO-182-1",
                "text": "Delivery date 2026-09-15 is after activity planned start 2026-09-01",
            }
        ],
    }


def _payload(constraints, rules_status=None):
    """A well-formed success payload; callers override one aspect."""
    data = {"constraints": constraints, "count": len(constraints)}
    data["rulesStatus"] = (
        {"UNRESOLVED_APPROVAL": "NOT_AVAILABLE_DATA"} if rules_status is None else rules_status
    )
    return data


# ---------------------------------------------------------------------------
# The gate must ACCEPT the real seeded shape
# ---------------------------------------------------------------------------

def test_accepts_the_live_seeded_payload(check_constraints):
    """The actual live golden payload (1 LATE_PROCUREMENT, score 40) passes."""
    fails = check_constraints(200, _payload([_constraint()]))
    assert fails == [], f"live seeded shape must pass, got {fails}"


def test_accepts_multiple_correctly_ranked_constraints(check_constraints):
    """A correctly ranked multi-constraint set passes."""
    cs = [
        _constraint(source_entity_id="aaaa", type_="LATE_PROCUREMENT", score=60, severity="HIGH"),
        _constraint(source_entity_id="bbbb", type_="OPEN_BLOCKING_ISSUE", score=40),
        _constraint(source_entity_id="cccc", type_="FORECAST_SLIPPAGE", score=10, severity="LOW"),
    ]
    assert check_constraints(200, _payload(cs)) == []


def test_accepts_tie_sorted_by_source_entity_asc(check_constraints):
    """Equal scores must be ordered sourceEntityId ASC (the frozen tie-break)."""
    cs = [_constraint(source_entity_id="aaa", score=40), _constraint(source_entity_id="bbb", score=40)]
    assert check_constraints(200, _payload(cs)) == []


# ---------------------------------------------------------------------------
# The gate must REJECT — these are the non-vacuity proofs
# ---------------------------------------------------------------------------

def test_rejects_empty_constraints(check_constraints):
    """ALWAYS-EMPTY is a regression, not a valid empty state.

    This is the single most important assertion in the harness: it is exactly
    the regression the old valid-empty-allowed check could not detect.
    """
    fails = check_constraints(200, _payload([]))
    assert any("EMPTY" in f for f in fails), f"empty constraints must FAIL, got {fails}"


def test_rejects_missing_rules_status(check_constraints):
    """C3 availability must be exposed (SPEC P2.2) — absent rulesStatus fails."""
    data = {"constraints": [_constraint()], "count": 1}
    fails = check_constraints(200, data)
    assert any("rulesStatus" in f for f in fails), f"missing rulesStatus must FAIL, got {fails}"


def test_rejects_wrong_c3_status(check_constraints):
    """A rulesStatus asserting availability when the repo has none is a lie."""
    fails = check_constraints(200, _payload([_constraint()], rules_status={"UNRESOLVED_APPROVAL": "AVAILABLE"}))
    assert any("UNRESOLVED_APPROVAL" in f for f in fails), f"wrong C3 status must FAIL, got {fails}"


def test_rejects_expected_rule_not_firing(check_constraints):
    """If the seeded LATE_PROCUREMENT rule stops firing, the gate must fail."""
    cs = [_constraint(type_="FORECAST_SLIPPAGE", score=10, severity="LOW")]
    fails = check_constraints(200, _payload(cs))
    assert any("LATE_PROCUREMENT did not fire" in f for f in fails), f"got {fails}"


def test_rejects_wrong_score_order(check_constraints):
    """score DESC is mandatory; an ascending pair must fail."""
    cs = [_constraint(source_entity_id="aaa", score=10), _constraint(source_entity_id="bbb", score=60)]
    fails = check_constraints(200, _payload(cs))
    assert any("score DESC" in f for f in fails), f"got {fails}"


def test_rejects_wrong_tie_order(check_constraints):
    """Equal scores out of sourceEntityId ASC order must fail."""
    cs = [_constraint(source_entity_id="zzz", score=40), _constraint(source_entity_id="aaa", score=40)]
    fails = check_constraints(200, _payload(cs))
    assert any("sourceEntityId ASC" in f for f in fails), f"got {fails}"


def test_rejects_missing_required_constraint_field(check_constraints):
    """Every frozen constraint field must be present."""
    broken = _constraint()
    del broken["severity"]
    fails = check_constraints(200, _payload([broken]))
    assert any("missing severity" in f for f in fails), f"got {fails}"


def test_rejects_non_integer_score(check_constraints):
    """A string score would break client-side ordering assumptions."""
    fails = check_constraints(200, _payload([_constraint(score="40")]))
    assert any("not an integer" in f for f in fails), f"got {fails}"


def test_rejects_non_array_evidence(check_constraints):
    """Evidence must be a list — a scalar silently breaks the evidence contract."""
    broken = _constraint()
    broken["evidence"] = "not-a-list"
    fails = check_constraints(200, _payload([broken]))
    assert any("evidence not an array" in f for f in fails), f"got {fails}"


def test_rejects_http_error(check_constraints):
    """A non-200 is a gate failure regardless of body shape."""
    fails = check_constraints(503, {"error": "STATE_UNAVAILABLE"})
    assert any("HTTP 503" in f for f in fails), f"got {fails}"


def test_rejects_count_mismatch(check_constraints):
    """A lying `count` must be reported."""
    data = _payload([_constraint()])
    data["count"] = 99
    fails = check_constraints(200, data)
    assert any("count" in f for f in fails), f"got {fails}"


def test_rejects_non_list_constraints(check_constraints):
    """A non-array constraints field is malformed."""
    fails = check_constraints(200, {"constraints": None, "count": 0})
    assert any("not an array" in f for f in fails), f"got {fails}"


# ---------------------------------------------------------------------------
# W3-V5 memory-tenant predicate (SPEC v2.0 §7 R3)
#
# Why these exist: reset-week3 used to reseed only the PROJECT graph, so a
# FalkorDB recreate wiped graph memory_test_<tenant> while the Postgres registry
# row survived. memory-engine then answered 409 INDEX_NOT_READY and the W2 golden
# e2e failed with a misleading "No memory enrichments" message. verify-week3
# never touched memory, so the loss was silent to the gate. These tests prove the
# new check can actually detect that state.
# ---------------------------------------------------------------------------

def _mem_result(document_id="east-slab-structural-report", text="East Slab Structural Report."):
    return {
        "collection_id": "test_55f09eee",
        "document_id": document_id,
        "chunk_id": "4468d66a92268f6f",
        "generation_id": "gen-east-slab-structural-report-v1-0ae585da",
        "text": text,
        "score": 0.8969,
    }


def _mem_payload(results, code="OK"):
    data = {"code": code, "results": results}
    if code != "OK":
        data["message"] = "registry has 1 documents but canonical store is empty"
    return data


def test_memory_accepts_the_live_seeded_payload(check_memory):
    """The real live shape (code OK, 1 chunk for the demo doc) passes."""
    assert check_memory(200, _mem_payload([_mem_result()])) == []


def test_memory_rejects_index_not_ready_409(check_memory):
    """THE regression this check exists for: the wiped-graph 409 must FAIL.

    This is the exact live response observed when the FalkorDB graph was wiped
    while the registry survived:
      409 {"code":"INDEX_NOT_READY","message":"registry has 1 documents but
           canonical store is empty (migration/indexing pending)"}
    """
    fails = check_memory(409, _mem_payload([], code="INDEX_NOT_READY"))
    assert any("409" in f and "INDEX_NOT_READY" in f for f in fails), f"got {fails}"


def test_memory_rejects_empty_results(check_memory):
    """A 200 with zero results is a valid-shaped lie and must FAIL."""
    fails = check_memory(200, _mem_payload([]))
    assert any("EMPTY" in f for f in fails), f"got {fails}"


def test_memory_rejects_non_ok_code(check_memory):
    """A non-OK code must fail even when an HTTP 200 is returned."""
    fails = check_memory(200, _mem_payload([_mem_result()], code="STORE_UNAVAILABLE"))
    assert any("code=" in f for f in fails), f"got {fails}"


def test_memory_rejects_wrong_document(check_memory):
    """Retrieving some OTHER document is not the golden tenant being ready."""
    fails = check_memory(200, _mem_payload([_mem_result(document_id="some-other-doc")]))
    assert any("east-slab-structural-report" in f for f in fails), f"got {fails}"


def test_memory_rejects_result_without_text(check_memory):
    """A chunk with no text would ground nothing — that is a failure."""
    fails = check_memory(200, _mem_payload([_mem_result(text="")]))
    assert any("no text" in f for f in fails), f"got {fails}"


def test_memory_rejects_non_list_results(check_memory):
    """A non-array results field is malformed."""
    fails = check_memory(200, {"code": "OK", "results": None})
    assert any("not an array" in f for f in fails), f"got {fails}"


def test_memory_rejects_http_error(check_memory):
    """Any non-200 is a gate failure regardless of body shape."""
    fails = check_memory(503, {})
    assert any("HTTP 503" in f for f in fails), f"got {fails}"


# ---------------------------------------------------------------------------
# R7 — the live constraints TIME-SCOPING gate (SPEC v2.0 §8)
#
# The premise, verified live before these tests were written:
#   GET /constraints                               -> 200, count=1 [LATE_PROCUREMENT]
#   GET /constraints?asOf=2020-01-01T00:00:00.000Z -> 200, count=0 []
# These tests prove the predicate can distinguish a wired filter from an un-wired
# one WITHOUT the live stack, which is what makes the cumulative gate falsifiable.
# ---------------------------------------------------------------------------

def test_time_scoping_accepts_the_live_seeded_shape(check_time_scoped):
    """The real live shape (now non-empty, pre-validity empty) passes."""
    fails = check_time_scoped(200, _payload([_constraint()]), 200, _payload([]))
    assert fails == [], f"live seeded shape must pass, got {fails}"


def test_time_scoping_rejects_non_empty_historical_payload(check_time_scoped):
    """THE non-vacuity proof: an un-wired asOf filter returns the constraint at a
    pre-validity instant, and the gate MUST fail.

    This is the exact regression the R7 check exists to catch — the constraint-side
    `asOf` filter is a no-op at current time (every active relationship has
    valid_from <= now), so a historical payload is the ONLY way to observe it.
    Reverting enrichGraphEdges(projectId, flat, evaluationTime) to
    enrichGraphEdges(projectId, flat) produces precisely this payload.
    """
    fails = check_time_scoped(200, _payload([_constraint()]), 200, _payload([_constraint()]))
    assert fails, "a non-empty historical payload MUST fail the time-scoping gate"
    assert any("NOT time-scoped" in f for f in fails), f"got {fails}"


def test_time_scoping_rejects_empty_now_payload(check_time_scoped):
    """Vacuity guard: if the present-tense payload is empty, the historical
    assertion would pass trivially. The predicate must reject that.
    """
    fails = check_time_scoped(200, _payload([]), 200, _payload([]))
    assert any("EMPTY" in f and "vacuous" in f for f in fails), f"got {fails}"


def test_time_scoping_rejects_historical_http_error(check_time_scoped):
    """A pre-validity instant must be 200 + valid-empty — NOT an error.
    A 4xx/5xx there means the request shape is wrong, not that the data is empty.
    """
    fails = check_time_scoped(200, _payload([_constraint()]), 422, {})
    assert any("422" in f and "valid-empty" in f for f in fails), f"got {fails}"


def test_time_scoping_rejects_current_http_error(check_time_scoped):
    """A non-200 on the present-tense call is a hard failure."""
    fails = check_time_scoped(500, {}, 200, _payload([]))
    assert any("HTTP 500" in f for f in fails), f"got {fails}"


def test_time_scoping_rejects_non_list_constraints(check_time_scoped):
    """Malformed payload shapes are rejected on either side."""
    fails = check_time_scoped(200, {"constraints": None}, 200, _payload([]))
    assert any("not an array" in f for f in fails), f"got {fails}"
    fails2 = check_time_scoped(200, _payload([_constraint()]), 200, {"constraints": None})
    assert any("not an array" in f for f in fails2), f"got {fails2}"
