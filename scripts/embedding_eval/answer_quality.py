#!/usr/bin/env python3
"""URAG-450: honest answer-quality evaluation.

Two independent concerns, deliberately kept apart:

1. **Citations are deterministic.** `deterministic_citation_check` proves that every
   chunk id an answer cites was actually retrieved for that answer's query. A cited id
   that is not in the retrieved set is fabricated, and fabrication fails the answer
   with no judge involved.

2. **Judge scoring is optional and never inferred.** `evaluate_answer` returns a typed
   `UNAVAILABLE` result when no judge is configured or the judge produces no usable
   score. An absent judge can never yield `PASS` — silence is not quality.

Empty citation sets are not a pass by default: an answer that cites nothing has not
demonstrated grounding. Pass `allow_empty_citations=True` only for the deliberate case
of an answer that is expected to require no citation at all.

Offline and deterministic: no network, no model calls. A judge is any callable passed
in by the caller, so tests inject one.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum

DEFAULT_PASS_THRESHOLD = 0.5

# A judge scores faithfulness of `answer` to the retrieved evidence for `question`.
# It receives the retrieved chunk ids so it can scope itself, and may close over the
# chunk texts. Returning None means "no usable score" — reported as UNAVAILABLE.
JudgeFn = Callable[[str, str, Sequence[str]], "float | None"]


class AnswerStatus(str, Enum):
    """Outcome of an answer evaluation. `UNAVAILABLE` is never a synonym for `PASS`."""

    PASS = "PASS"
    FAIL = "FAIL"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class CitationReport:
    """Result of the deterministic citation check."""

    ok: bool
    reason: str
    cited: tuple[str, ...]
    unsupported: tuple[str, ...]
    retrieved_count: int

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "reason": self.reason,
            "cited": list(self.cited),
            "unsupported": list(self.unsupported),
            "retrieved_count": self.retrieved_count,
        }


@dataclass(frozen=True)
class AnswerEvaluation:
    """Typed answer evaluation. `score` is None unless a judge produced one."""

    status: AnswerStatus
    reason: str
    score: float | None = None
    citation_report: CitationReport | None = None

    @property
    def passed(self) -> bool:
        return self.status is AnswerStatus.PASS

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "reason": self.reason,
            "score": self.score,
            "citation_report": (
                self.citation_report.to_dict() if self.citation_report else None
            ),
        }


def _normalize_ids(ids: Iterable[str]) -> tuple[str, ...]:
    """Strip and de-duplicate ids, preserving first-seen order."""
    seen: dict[str, None] = {}
    for raw in ids or ():
        text = "" if raw is None else str(raw).strip()
        if text and text not in seen:
            seen[text] = None
    return tuple(seen)


def deterministic_citation_check(
    answer_citations: Iterable[str],
    retrieved_chunk_ids: Iterable[str],
    *,
    allow_empty: bool = False,
) -> tuple[bool, CitationReport]:
    """Verify every cited chunk id was actually retrieved.

    Returns `(ok, report)`. Any cited id absent from `retrieved_chunk_ids` is
    unsupported (fabricated) and fails the check. An empty citation set fails unless
    `allow_empty=True`, because citing nothing is not evidence of grounding.
    """
    cited = _normalize_ids(answer_citations)
    retrieved = set(_normalize_ids(retrieved_chunk_ids))
    unsupported = tuple(cid for cid in cited if cid not in retrieved)

    if unsupported:
        return False, CitationReport(
            ok=False,
            reason="fabricated_citations",
            cited=cited,
            unsupported=unsupported,
            retrieved_count=len(retrieved),
        )
    if not cited:
        return allow_empty, CitationReport(
            ok=allow_empty,
            reason="no_citations" if not allow_empty else "no_citations_allowed",
            cited=cited,
            unsupported=(),
            retrieved_count=len(retrieved),
        )
    return True, CitationReport(
        ok=True,
        reason="all_citations_retrieved",
        cited=cited,
        unsupported=(),
        retrieved_count=len(retrieved),
    )


def evaluate_answer(
    question: str,
    answer: str,
    answer_citations: Iterable[str],
    retrieved_chunk_ids: Iterable[str],
    *,
    judge: JudgeFn | None = None,
    threshold: float = DEFAULT_PASS_THRESHOLD,
    allow_empty_citations: bool = False,
) -> AnswerEvaluation:
    """Evaluate one answer: deterministic citations first, judge score only if configured.

    Ordering is intentional. A fabricated citation fails regardless of judge, and a
    missing judge yields `UNAVAILABLE` even when citations are clean — the score is
    simply unknown, which is not the same as passing.
    """
    retrieved = _normalize_ids(retrieved_chunk_ids)
    ok, report = deterministic_citation_check(
        answer_citations, retrieved, allow_empty=allow_empty_citations
    )
    if not ok:
        return AnswerEvaluation(
            status=AnswerStatus.FAIL, reason=report.reason, citation_report=report
        )

    if judge is None:
        return AnswerEvaluation(
            status=AnswerStatus.UNAVAILABLE,
            reason="no_judge_configured",
            citation_report=report,
        )

    try:
        raw_score = judge(question, answer, retrieved)
    except Exception as exc:  # a broken judge must never read as a pass
        return AnswerEvaluation(
            status=AnswerStatus.UNAVAILABLE,
            reason=f"judge_error: {type(exc).__name__}",
            citation_report=report,
        )

    if raw_score is None:
        return AnswerEvaluation(
            status=AnswerStatus.UNAVAILABLE,
            reason="judge_returned_no_score",
            citation_report=report,
        )

    try:
        score = float(raw_score)
    except (TypeError, ValueError):
        return AnswerEvaluation(
            status=AnswerStatus.UNAVAILABLE,
            reason=f"judge_score_not_numeric: {type(raw_score).__name__}",
            citation_report=report,
        )

    passed = score >= threshold
    return AnswerEvaluation(
        status=AnswerStatus.PASS if passed else AnswerStatus.FAIL,
        reason="judge_score_recorded" if passed else "judge_score_below_threshold",
        score=score,
        citation_report=report,
    )
