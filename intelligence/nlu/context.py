"""Conversation context.

A follow-up changes *one part* of the previous plan. The rule the resolver
follows is: inherit only what the new question did not mention, and never
silently drop a metric, a period or a filter the user already established.

Two follow-ups are explicit and get their own handling because they are the two
that hurt when a plan is rebuilt from scratch:

* ``استبعد الجيزة`` — an exclusion on the dimension that is already in the plan.
* ``رتبهم من الأكبر للأصغر`` — an ordering change with no metric at all.

Every plan carries ``revision`` and ``derived_from`` so the version chain inside
one conversation is traceable.
"""

from __future__ import annotations

from copy import deepcopy

from intelligence.contract_ids import to_registry_dimension, to_registry_metric
from intelligence.nlu.lexicon import ChunkKind
from intelligence.nlu.plan import (
    CanonicalPlan,
    ClarificationRequest,
    Intent,
    PlanFilter,
    PlanOutcome,
)

# Words that make a sentence a continuation rather than a new question.
_CONTINUATION_PREFIXES = (
    "و", "ثم", "طب", "طيب", "كمان", "كذلك", "also", "and", "then", "plus",
    "same", "نفس",
)
# Words that mark a sentence as continuing the previous analysis. They are
# cues, not requirements: a sentence with none of them and no analytic content of
# its own is not a follow-up, so it is never merged into the old plan.
_CONTINUATION_CUES = (
    "نفس",
    "كذلك",
    "أيضا",
    "ايضا",
    "كمان",
    "same",
    "instead",
    "بدل",
)
_MODIFIER_KINDS = frozenset(
    {
        ChunkKind.ORDER,
        ChunkKind.ORDER_ASC,
        ChunkKind.ORDER_DESC,
        ChunkKind.TOP,
        ChunkKind.BOTTOM,
        ChunkKind.NEGATION,
        ChunkKind.CONJ,
    }
)


def is_followup(plan: CanonicalPlan, previous: CanonicalPlan, chunks) -> bool:
    """True when the sentence modifies the previous analysis.

    A question that names its own metric *and* its own grouping is a new
    analysis even if it starts with "و". A sentence made only of modifiers is a
    continuation by construction.
    """
    kinds = {chunk.kind for chunk in chunks}
    names_metric = ChunkKind.METRIC in kinds
    names_dimension = ChunkKind.DIMENSION in kinds
    only_modifiers = bool(kinds) and kinds.issubset(_MODIFIER_KINDS | {ChunkKind.WORD})
    if only_modifiers and (ChunkKind.ORDER in kinds or kinds & {ChunkKind.ORDER_ASC, ChunkKind.ORDER_DESC, ChunkKind.TOP, ChunkKind.BOTTOM, ChunkKind.NEGATION}):
        return True
    has_modifier = bool(
        kinds
        & {
            ChunkKind.NEGATION,
            ChunkKind.TOP,
            ChunkKind.BOTTOM,
            ChunkKind.ORDER,
            ChunkKind.ORDER_ASC,
            ChunkKind.ORDER_DESC,
        }
    )
    # "في القاهرة" and "حسب الفرع" name no measure of their own: they refine
    # the analysis on screen. Naming a measure of its own is what makes a
    # sentence a new question, not the absence of a cue word.
    if not names_metric and (names_dimension or plan.filters):
        return bool(previous.metrics)
    if not names_metric and not names_dimension:
        text_cue = plan.question.strip().lower()
        cued = text_cue.startswith(_CONTINUATION_PREFIXES) or any(
            word in text_cue for word in _CONTINUATION_CUES
        )
        # "اعمل نفس التحليل السنة اللي فاتت" changes only the period, and it says
        # so with a cue. "ما هو لون السماء اليوم؟" also has a period but no cue and
        # no analytic element: it is a new question, not a continuation.
        return bool(previous.metrics) and (cued or has_modifier)
    text = plan.question.strip().lower()
    if text.startswith(_CONTINUATION_PREFIXES) and not (names_metric and names_dimension):
        return True
    return False


def apply_context(plan: CanonicalPlan, previous: CanonicalPlan, *, chunks) -> None:
    """Merge ``previous`` into ``plan`` in place, following the inherit rules."""
    if not is_followup(plan, previous, chunks):
        return

    plan.revision = previous.revision + 1
    # A stored plan may not carry its question text; the marker still records
    # that this plan was derived rather than asked from scratch.
    plan.derived_from = previous.question[:120] or "previous_analysis"

    if not plan.metrics:
        plan.metrics = list(previous.metrics)
    elif previous.metrics and any(chunk.kind is ChunkKind.CONJ for chunk in chunks):
        # "وكمان المشاركين" adds a measure to the one being viewed.
        plan.metrics = list(dict.fromkeys([*previous.metrics, *plan.metrics]))

    names_own_dimension = any(chunk.kind is ChunkKind.DIMENSION for chunk in chunks)
    if not plan.group_by and not names_own_dimension:
        plan.group_by = list(previous.group_by)

    # Filters accumulate; a follow-up that re-filters the same dimension wins.
    if previous.filters:
        touched = {item.dimension for item in plan.filters}
        inherited = [item for item in previous.filters if item.dimension not in touched]
        plan.filters = [*inherited, *plan.filters]

    if not plan.date_range.get("start") and previous.date_range.get("start"):
        plan.date_range = dict(previous.date_range)
        plan.date_field = plan.date_field or previous.date_field

    if plan.comparison is None and previous.comparison:
        plan.comparison = previous.comparison

    # An ordering-only follow-up keeps the analytic shape and changes the order.
    if plan.intent is Intent.AGGREGATE and previous.intent in (
        Intent.RANK,
        Intent.COMPARE_AND_RANK,
    ):
        if plan.group_by:
            plan.intent = previous.intent
    if plan.intent is Intent.AGGREGATE and plan.group_by and _ordering(chunks):
        plan.intent = Intent.RANK
    if plan.top_n is None and previous.top_n is not None and plan.intent is Intent.RANK:
        if plan.order == "desc":
            plan.top_n = previous.top_n


def _ordering(chunks) -> bool:
    return any(
        chunk.kind in (ChunkKind.ORDER, ChunkKind.ORDER_ASC, ChunkKind.ORDER_DESC)
        for chunk in chunks
    )


def exclusion_target(previous: CanonicalPlan) -> str | None:
    """The dimension an unqualified "exclude X" refers to, when unambiguous."""
    if len(previous.group_by) == 1:
        return previous.group_by[0]
    dimensions = {item.dimension for item in previous.filters}
    if len(dimensions) == 1:
        return next(iter(dimensions))
    return None


def context_from_plan_dict(payload: dict | None) -> CanonicalPlan | None:
    """Rebuild a minimal context plan from a persisted ``schema_version 1.0`` plan.

    Only the elements a follow-up needs are read back. A persisted plan is
    external input: anything malformed is ignored instead of raising inside a
    request.
    """
    if not isinstance(payload, dict):
        return None
    status = payload.get("status")
    if status not in ("ready", "clarification_needed"):
        return None
    analyses = payload.get("analyses")
    if not isinstance(analyses, list) or not analyses:
        return None
    analysis = analyses[0] if isinstance(analyses[0], dict) else None
    if analysis is None:
        return None

    metrics = [
        to_registry_metric(str(item))
        for item in analysis.get("metrics") or []
        if isinstance(item, str)
    ]
    group_by = [
        to_registry_dimension(str(item))
        for item in analysis.get("group_by") or []
        if isinstance(item, str)
    ]

    filters: list[PlanFilter] = []
    date_range: dict = {}
    date_field = ""
    for item in analysis.get("filters") or []:
        if not isinstance(item, dict):
            continue
        operator = str(item.get("operator") or "")
        dimension = to_registry_dimension(str(item.get("dimension") or ""))
        if not dimension:
            continue
        if operator == "between":
            date_range = {
                "start": item.get("start"),
                "end": item.get("end"),
                "preset": None,
                "raw": None,
            }
            date_field = dimension
            continue
        if operator not in ("in", "not_in"):
            continue
        values = item.get("values")
        if not isinstance(values, list):
            continue
        filters.append(
            PlanFilter(
                dimension=dimension,
                operator=operator,
                values=tuple(str(value) for value in values),
            )
        )

    intent_value = str(analysis.get("intent") or "aggregate")
    try:
        intent = Intent(intent_value)
    except ValueError:
        intent = Intent.AGGREGATE

    clarifications: list[ClarificationRequest] = []
    for item in payload.get("clarifications") or []:
        if not isinstance(item, dict) or not isinstance(item.get("question"), str):
            continue
        available = item.get("available_dimensions")
        selected = item.get("selected_dimension")
        concepts = item.get("concepts") or []
        reason = ""
        phrase = ""
        if isinstance(concepts, list) and concepts and isinstance(concepts[0], dict):
            reason = str(concepts[0].get("reason_code") or "")
            phrase = str(concepts[0].get("phrase") or "")
        clarifications.append(
            ClarificationRequest(
                question=item["question"],
                reason_code=reason,
                phrase=phrase,
                expected_type=str(item.get("expected_type") or "free_text"),
                candidates=tuple(
                    to_registry_dimension(str(value))
                    for value in available or []
                    if isinstance(value, str)
                ),
                dimension=to_registry_dimension(str(selected or "")),
            )
        )

    sort = analysis.get("sort") if isinstance(analysis.get("sort"), dict) else None
    return CanonicalPlan(
        question=str(payload.get("question") or ""),
        clarifications=clarifications,
        outcome=PlanOutcome.READY if status == "ready" else PlanOutcome.CLARIFICATION_NEEDED,
        intent=intent,
        metrics=metrics,
        group_by=group_by,
        filters=filters,
        date_range=date_range,
        date_field=date_field,
        comparison=analysis.get("comparison"),
        top_n=analysis.get("top_n") if isinstance(analysis.get("top_n"), int) else None,
        sort_metric=str(sort.get("metric")) if sort and sort.get("metric") else None,
        order=str(sort.get("direction")) if sort and sort.get("direction") in ("asc", "desc") else "desc",
        revision=int(payload.get("revision") or 1),
    )


def clone(plan: CanonicalPlan) -> CanonicalPlan:
    return deepcopy(plan)


__all__ = [
    "apply_context",
    "clone",
    "context_from_plan_dict",
    "exclusion_target",
    "is_followup",
]


def sanitize_history(
    history: list[dict] | None,
    catalog: object | None = None,
    limit: int = 6,
) -> list[dict]:
    """Keep only the plan context the resolver may read.

    A turn contributes context exclusively through its stored plan. Question
    text, answers and row content never enter the conversation context, so this
    drops anything else rather than trying to clean it.
    """
    cleaned: list[dict] = []
    for item in history or []:
        if not isinstance(item, dict):
            continue
        plan = item.get("current_plan")
        if not isinstance(plan, dict):
            continue
        cleaned.append({"role": "assistant", "current_plan": plan})
    if limit and len(cleaned) > limit:
        cleaned = cleaned[-limit:]
    return cleaned


def resolve_followup_plan(
    question: str,
    plan_payload: dict | None,
    registry,
    *,
    values=None,
    timezone: str = "Africa/Cairo",
    today=None,
) -> dict | None:
    """Apply one follow-up to a stored plan and return the updated plan.

    Returns ``None`` when the sentence is not a follow-up of that plan, so the
    caller can treat it as a new question instead of guessing a relationship.
    """
    previous = context_from_plan_dict(plan_payload)
    if previous is None:
        return None
    from intelligence.nlu.catalog import catalog_for
    from intelligence.nlu.grammar import parse
    from intelligence.nlu.temporal import system_today

    semantic = catalog_for(registry) if registry is not None else None
    if semantic is None:
        return None
    plan = parse(
        question,
        semantic,
        context=previous,
        values=values,
        today=today or system_today(timezone),
        timezone=timezone,
    )
    # ``derived_from`` is set only when the previous analysis was actually
    # merged. Without it there was nothing to continue.
    if not plan.derived_from:
        return None
    # Merging is only right when the sentence actually speaks about the analysis:
    # a modifier, a grouping, or a continuation cue. Otherwise the words were
    # simply not understood, and answering the old question again would be a
    # fabricated analysis.
    from intelligence.nlu.lexicon import classify
    from intelligence.nlu.normalize import normalize
    from intelligence.nlu.tokens import tokenize

    normalized = normalize(question)
    chunks = classify(normalized, tokenize(normalized), catalog_for(registry))
    # A ranking, an ordering or a grouping always speaks about the analysis. A
    # negation only does when it actually adds an exclusion, which is checked
    # below: an interrogative particle is not an exclusion.
    analytic = {
        ChunkKind.TOP,
        ChunkKind.BOTTOM,
        ChunkKind.ORDER,
        ChunkKind.ORDER_ASC,
        ChunkKind.ORDER_DESC,
        ChunkKind.GROUP,
    }
    text_cue = question.strip().lower()
    cued = text_cue.startswith(_CONTINUATION_PREFIXES) or any(
        word in text_cue for word in _CONTINUATION_CUES
    )
    filters_changed = [item.to_v1() for item in plan.filters] != [
        item.to_v1() for item in previous.filters
    ]
    if not cued and not filters_changed and not any(
        chunk.kind in analytic for chunk in chunks
    ):
        return None
    # A continuation keeps the analysis it continues. Adding a measure
    # ("وكمان المشاركين") extends it; naming a different one instead of it
    # replaces the analysis and is therefore a new question.
    if plan.metrics and previous.metrics and not set(previous.metrics) <= set(plan.metrics):
        return None
    # A period comparison needs a period to compare against; inventing one would
    # answer a different question.
    if plan.comparison and not plan.date_range.get("start"):
        return None
    # Inheriting everything and adding nothing means the sentence was not a
    # continuation of this analysis; the caller treats it as a new question.
    if not cued and not filters_changed and _ordering(chunks) and not plan.group_by:
        return None
    unchanged = (
        _ordering(chunks)
        and plan.order == previous.order
        and plan.intent == previous.intent
    ) or (
        plan.metrics == previous.metrics
        and plan.group_by == previous.group_by
        and [item.to_v1() for item in plan.filters]
        == [item.to_v1() for item in previous.filters]
        and plan.date_range == previous.date_range
        and plan.top_n == previous.top_n
        and plan.order == previous.order
        and plan.comparison == previous.comparison
        and plan.intent == previous.intent
        and not _ordering(chunks)
    )
    if unchanged:
        return None
    return plan.to_v1()
