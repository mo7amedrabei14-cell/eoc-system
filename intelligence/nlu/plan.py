"""Canonical Query Plan.

The AST is the contract between understanding and execution. It is fully typed,
it names only catalog ids, and it carries the *outcome* of understanding as an
explicit value rather than as a missing field.

The six outcomes are deliberately distinct — the product must never present
"you asked something I cannot answer" as "there is no data":

``READY``               a complete plan that may execute
``CLARIFICATION_NEEDED`` one specific missing or ambiguous element
``UNSUPPORTED``         understood, but outside the approved catalog
``NO_DATA``             planned and executed, nothing matched (set by the engine)
``ACCESS_DENIED``       the plan needs a field this user may not use
``EXECUTION_ERROR``     the engine failed (set by the engine)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from intelligence.contract_ids import (
    DATE_CONTRACT_ID,
    to_contract_dimension,
    to_contract_metric,
)


class PlanOutcome(str, Enum):
    READY = "READY"
    CLARIFICATION_NEEDED = "CLARIFICATION_NEEDED"
    UNSUPPORTED = "UNSUPPORTED"
    NO_DATA = "NO_DATA"
    ACCESS_DENIED = "ACCESS_DENIED"
    EXECUTION_ERROR = "EXECUTION_ERROR"


# Outcome -> engine status. NO_DATA / EXECUTION_ERROR are produced by execution,
# never by the parser, so they only appear here for completeness.
OUTCOME_TO_STATUS = {
    PlanOutcome.READY: "SUCCESS",
    PlanOutcome.CLARIFICATION_NEEDED: "AMBIGUOUS_REQUEST",
    PlanOutcome.UNSUPPORTED: "UNSUPPORTED_METRIC",
    PlanOutcome.NO_DATA: "NO_DATA",
    PlanOutcome.ACCESS_DENIED: "UNSUPPORTED_METRIC",
    PlanOutcome.EXECUTION_ERROR: "SOURCE_UNAVAILABLE",
}


class Intent(str, Enum):
    """Analytical intents the engine can actually execute."""

    AGGREGATE = "aggregate"
    COMPARE = "compare"
    RANK = "rank"
    COMPARE_AND_RANK = "compare_and_rank"
    TREND = "trend"


@dataclass(frozen=True)
class PlanFilter:
    dimension: str
    operator: str  # in | not_in
    values: tuple[str, ...]
    # Where the value came from, for provenance and for the clarification UI.
    matched_value: str = ""
    confidence: float = 1.0

    def to_v1(self) -> dict:
        return {
            "dimension": self.dimension,
            "operator": self.operator,
            "values": list(self.values),
        }


@dataclass(frozen=True)
class ClarificationRequest:
    """One question, anchored on the exact span that caused it."""

    question: str
    reason_code: str
    phrase: str = ""
    expected_type: str = "free_text"
    candidates: tuple[str, ...] = ()
    span: tuple[int, int] | None = None
    dimension: str = ""

    def to_v1(self, analysis_ids: list[str]) -> dict:
        # The stored clarification speaks the contract vocabulary too, so the
        # fields it offers can be validated against the approved catalog.
        is_metric = self.expected_type == "metric"
        translate = to_contract_metric if is_metric else to_contract_dimension
        payload = {
            "analysis_ids": analysis_ids,
            "question": self.question,
            "concepts": (
                [{"phrase": self.phrase or self.question, "reason_code": self.reason_code}]
                if self.reason_code
                else []
            ),
            "expected_type": self.expected_type,
        }
        if self.candidates:
            payload["available_dimensions"] = [translate(item) for item in self.candidates]
        if self.dimension:
            payload["selected_dimension"] = translate(self.dimension)
        return payload


@dataclass(frozen=True)
class UnsupportedItem:
    phrase: str
    reason_code: str  # unsupported_metric | unsupported_dimension | supported_operation | ...

    def to_v1(self) -> dict:
        return {"phrase": self.phrase, "reason_code": self.reason_code}


def _contract_filter(payload: dict) -> dict:
    """Translate one registry filter into its contract id."""
    dimension = payload.get("dimension") or ""
    if payload.get("operator") == "between":
        payload["dimension"] = DATE_CONTRACT_ID
    else:
        payload["dimension"] = to_contract_dimension(dimension)
    return payload



@dataclass
class CanonicalPlan:
    """A parsed question, complete enough to execute or to explain."""

    question: str = ""
    language: str = "ar"
    outcome: PlanOutcome = PlanOutcome.CLARIFICATION_NEEDED
    intent: Intent = Intent.AGGREGATE

    metrics: list[str] = field(default_factory=list)
    group_by: list[str] = field(default_factory=list)
    filters: list[PlanFilter] = field(default_factory=list)
    date_range: dict[str, Any] = field(default_factory=dict)
    date_field: str = ""
    comparison: str | None = None
    top_n: int | None = None
    rank_scope: list[str] = field(default_factory=list)
    sort_metric: str | None = None
    order: str = "desc"

    clarifications: list[ClarificationRequest] = field(default_factory=list)
    unsupported: list[UnsupportedItem] = field(default_factory=list)

    # Diagnostics that never reach SQL.
    resolved_fields: dict[str, str] = field(default_factory=dict)
    consumed_phrases: list[str] = field(default_factory=list)
    confidence: float = 0.0
    revision: int = 1
    derived_from: str = ""

    # ── helpers ──
    @property
    def runnable(self) -> bool:
        return self.outcome is PlanOutcome.READY

    @property
    def grouping(self) -> list[str]:
        return list(self.group_by)

    def to_v1(self, *, analysis_id: str = "A1") -> dict:
        """Emit the persisted plan contract (``schema_version 1.0``)."""
        status = {
            PlanOutcome.READY: "ready",
            PlanOutcome.CLARIFICATION_NEEDED: "clarification_needed",
            PlanOutcome.UNSUPPORTED: "unsupported",
            PlanOutcome.ACCESS_DENIED: "unsupported",
            PlanOutcome.NO_DATA: "ready",
            PlanOutcome.EXECUTION_ERROR: "clarification_needed",
        }[self.outcome]

        # The stored plan speaks the contract vocabulary, the registry speaks
        # the metadata ids. One translation, at the boundary.
        analysis_filters: list[dict] = [
            _contract_filter(item.to_v1()) for item in self.filters
        ]
        if self.date_range.get("start") and self.date_range.get("end"):
            analysis_filters.append(
                {
                    "dimension": DATE_CONTRACT_ID,
                    "operator": "between",
                    "start": self.date_range["start"],
                    "end": self.date_range["end"],
                }
            )

        # The contract only ranks the intents it executes. A trend is emitted as
        # an unsupported item; classifying it as an aggregate would let the engine
        # answer a different question than the one asked.
        contract_intent = (
            self.intent.value
            if self.intent
            in (Intent.AGGREGATE, Intent.COMPARE, Intent.RANK, Intent.COMPARE_AND_RANK)
            else Intent.AGGREGATE.value
        )
        ranked = contract_intent in ("rank", "compare_and_rank")

        analysis = {
            "id": analysis_id,
            "intent": contract_intent,
            "metrics": [to_contract_metric(item) for item in self.metrics],
            "group_by": [to_contract_dimension(item) for item in self.group_by],
            "filters": analysis_filters,
            # An aggregate or a comparison executes one number per group; a sort
            # key on it would imply a ranking that was never requested.
            "sort": (
                {
                    "metric": to_contract_metric(self.sort_metric or self.metrics[0]),
                    "direction": self.order,
                }
                if ranked and self.sort_metric and self.metrics
                else None
            ),
            "include_requested_groups_without_data": False,
            "unresolved_concepts": [
                {"phrase": item.phrase or item.question, "reason_code": item.reason_code}
                for item in self.clarifications
                if item.reason_code
            ],
        }
        if self.top_n is not None:
            analysis["top_n"] = self.top_n
            analysis["rank_scope"] = [
                to_contract_dimension(item) for item in self.rank_scope
            ]
        if self.comparison:
            analysis["comparison"] = self.comparison
        if ranked and analysis["sort"] is None and self.metrics and self.top_n is not None:
            analysis["sort"] = {
                "metric": to_contract_metric(self.metrics[0]),
                "direction": self.order,
            }

        return {
            "schema_version": "1.0",
            "status": status,
            "analyses": [analysis] if analysis["metrics"] else [],
            "clarifications": (
                [item.to_v1([analysis_id]) for item in self.clarifications]
                if status == "clarification_needed"
                else []
            ),
            "unsupported_items": [item.to_v1() for item in self.unsupported],
        }

    def describe(self) -> dict:
        """Safe, human-readable summary for provenance and tests."""
        return {
            "outcome": self.outcome.value,
            "intent": self.intent.value,
            "metrics": list(self.metrics),
            "group_by": list(self.group_by),
            "filters": [item.to_v1() for item in self.filters],
            "date_range": dict(self.date_range),
            "comparison": self.comparison,
            "top_n": self.top_n,
            "order": self.order,
            "confidence": round(self.confidence, 3),
            "language": self.language,
        }


__all__ = [
    "OUTCOME_TO_STATUS",
    "CanonicalPlan",
    "ClarificationRequest",
    "Intent",
    "PlanFilter",
    "PlanOutcome",
    "UnsupportedItem",
]
