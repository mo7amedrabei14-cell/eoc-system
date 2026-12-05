"""Compositional grammar.

The parser combines four things and nothing else:

1. **Field aliases** resolved against the semantic catalog (data vocabulary).
2. **Structural markers** from :mod:`intelligence.nlu.lexicon` (grammar words).
3. **Temporal phrases** resolved by :mod:`intelligence.nlu.temporal`.
4. **Entity values** resolved against the published snapshot.

Because the two vocabularies are separate, a phrasing the author never saw still
parses: ``إجمالي المهام لكل فرع`` and ``total tasks per branch`` and
``قارن الفروع من حيث عدد المهام`` are all just ``[AGG] METRIC [GROUP] DIMENSION``
with different surface words.

The single structural rule that does the heavy lifting: **a dimension followed by
a value is a filter; a dimension on its own is a grouping.** That is what lets
"عدد المهام في فرع القاهرة" and "عدد المهام حسب الفرع" differ by one value rather
than by one hand-written pattern.
"""

from __future__ import annotations

from datetime import date

from intelligence.nlu.catalog import (
    ROLE_DIMENSION,
    SemanticCatalog,
)
from intelligence.nlu.lexicon import Chunk, ChunkKind, aggregation_hint, classify
from intelligence.nlu.normalize import fold, normalize
from intelligence.nlu.plan import (
    CanonicalPlan,
    ClarificationRequest,
    Intent,
    PlanFilter,
    PlanOutcome,
    UnsupportedItem,
)
from intelligence.nlu.temporal import parse_temporal, system_today
from intelligence.nlu.tokens import tokenize

# Value words that are numerals, used for Top-N ("أعلى خمسة فروع").
# Keys are folded so that ``خمسة`` and ``خمسه`` both match after normalization.
_NUMERALS_RAW = {
    "واحد": 1, "واحدة": 1, "اثنين": 2, "اثنان": 2, "اتنين": 2, "ثلاثة": 3, "تلاتة": 3,
    "اربعة": 4, "أربعة": 4, "خمسة": 5, "خمس": 5, "ستة": 6, "سبعة": 7, "سبع": 7,
    "ثمانية": 8, "تمانية": 8, "تسعة": 9, "عشرة": 10, "عشر": 10, "عشرين": 20,
    "ثلاثين": 30, "خمسين": 50, "مية": 100, "مئة": 100,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "twenty": 20, "thirty": 30, "fifty": 50,
    "hundred": 100,
}
_NUMERALS = {fold(word): value for word, value in _NUMERALS_RAW.items()}

_MAX_GLOBAL_LOOKUP = 6


class ParseError(Exception):
    """Raised only for programmer errors; user problems become outcomes."""


def parse(
    question: str,
    catalog: SemanticCatalog,
    *,
    context: CanonicalPlan | None = None,
    values=None,
    today: date | None = None,
    timezone: str = "Africa/Cairo",
) -> CanonicalPlan:
    """Parse one question into a canonical plan."""
    normalized = normalize(question)
    tokens = tokenize(normalized)
    chunks = classify(normalized, tokens, catalog)

    plan = CanonicalPlan(
        question=str(question or ""),
        language=normalized.language if normalized.language != "mixed" else "ar",
    )
    plan.consumed_phrases = [chunk.text for chunk in chunks]

    # ── 0. capabilities that are not implemented are refused, never faked ──
    unsupported_markers = [c for c in chunks if c.kind is ChunkKind.UNSUPPORTED_OP]
    if unsupported_markers:
        plan.outcome = PlanOutcome.UNSUPPORTED
        plan.unsupported = [
            UnsupportedItem(c.payload or c.text, "unsupported_operation")
            for c in unsupported_markers
        ]
        return _finish(plan, question)

    # ── 1. fields named in the question ──
    metric_chunks = [c for c in chunks if c.kind is ChunkKind.METRIC]
    dimension_chunks = [c for c in chunks if c.kind is ChunkKind.DIMENSION]
    date_chunks = [c for c in chunks if c.kind is ChunkKind.DATE_FIELD]
    blocked = [c for c in chunks if c.kind is ChunkKind.BLOCKED]
    unreviewed = [c for c in chunks if c.kind is ChunkKind.UNREVIEWED]

    if unreviewed:
        # A discovered numeric column is not a measure until an Owner approves
        # it. Saying so is the only correct answer.
        plan.outcome = PlanOutcome.UNSUPPORTED
        plan.unsupported = [
            UnsupportedItem(c.text, "unsupported_metric") for c in unreviewed
        ]
        return _finish(plan, question)

    if blocked:
        plan.outcome = PlanOutcome.UNSUPPORTED
        plan.unsupported = [
            UnsupportedItem(c.text, "unsupported_dimension") for c in blocked
        ]
        return _finish(plan, question)

    # ── 2. aggregation cues disambiguate metric candidates ──
    aggregate_cues = [
        aggregation_hint(c.payload) or aggregation_hint(c.text)
        for c in chunks
        if c.kind is ChunkKind.AGG
    ]
    aggregate_cues = [cue for cue in aggregate_cues if cue]
    plan.metrics = _select_metrics(metric_chunks, aggregate_cues, catalog)

    # ── 3. split dimensions into groupings and filters ──
    groupings, filters, entities, clarifications = _read_dimensions(
        chunks, catalog, values
    )
    plan.group_by = groupings
    plan.filters = filters
    plan.clarifications.extend(clarifications)

    # ── 4. free-standing values (a value with no dimension beside it) ──
    if not clarifications:
        residual = _residual_words(chunks, catalog)
        if residual:
            preferred = []
            if context is not None:
                preferred = [*context.group_by, *[item.dimension for item in context.filters]]
            resolved, extra_filters, ambiguous_value = _resolve_free_values(
                residual,
                catalog,
                values,
                metric_chunks,
                preferred=preferred,
                language=plan.language,
            )
            plan.filters = _merge_filters([*plan.filters, *extra_filters])
            entities.extend(resolved)
            if ambiguous_value is not None:
                plan.clarifications.append(ambiguous_value)

    # ── 5. time ──
    temporal = parse_temporal(normalized.text, today=today or system_today(timezone))
    if temporal.ambiguous:
        plan.clarifications.append(
            ClarificationRequest(
                question=(
                    "السؤال يحتوي أكثر من فترة زمنية. أي فترة تريد: " + " / ".join(temporal.ambiguous)
                )
                if plan.language != "en"
                else "The question names more than one period (" + " / ".join(temporal.ambiguous) + "). Which one?",
                reason_code="ambiguous_time_period",
                phrase=" / ".join(temporal.ambiguous),
                expected_type="date_range",
            )
        )
    elif temporal.span is not None:
        plan.date_range = temporal.span.to_dict()
        plan.date_field = (date_chunks[0].payload if date_chunks else "") or _date_field(catalog)
    elif date_chunks:
        plan.date_field = date_chunks[0].payload
    plan.comparison = temporal.comparison

    # ── 6. intent ──
    kinds = {chunk.kind for chunk in chunks}
    has_compare = ChunkKind.COMPARE in kinds
    has_top = ChunkKind.TOP in kinds
    has_bottom = ChunkKind.BOTTOM in kinds
    has_trend = ChunkKind.TREND in kinds
    records = ChunkKind.RECORDS in kinds
    quality = ChunkKind.QUALITY in kinds

    if records or quality:
        plan.outcome = PlanOutcome.UNSUPPORTED
        plan.unsupported = [
            UnsupportedItem(
                "records" if records else "data quality", "unsupported_capability"
            )
        ]
        return _finish(plan, question)

    ranked = has_top or has_bottom
    if ranked and has_compare:
        plan.intent = Intent.COMPARE_AND_RANK
    elif ranked:
        plan.intent = Intent.RANK
    elif has_compare:
        plan.intent = Intent.COMPARE
    elif has_trend:
        # The plan contract does not execute a time series yet, so a trend is
        # refused explicitly. Answering it as an aggregate would report a total
        # where the user asked for a progression.
        plan.intent = Intent.TREND
        plan.outcome = PlanOutcome.UNSUPPORTED
        plan.unsupported = [UnsupportedItem("trend", "unsupported_operation")]
    else:
        plan.intent = Intent.AGGREGATE

    # ── 7. ranking ──
    if ranked:
        plan.top_n = _top_n(chunks)
        plan.order = "asc" if has_bottom and not has_top else "desc"
        if plan.top_n is not None and not plan.group_by:
            # A ranking needs something to rank; the named dimension is it.
            if dimension_chunks:
                plan.group_by = list(
                    dict.fromkeys([*plan.group_by, *[c.payload for c in dimension_chunks]])
                )
    if ChunkKind.ORDER_ASC in kinds and plan.order != "asc":
        plan.order = "asc"
    if ChunkKind.ORDER_DESC in kinds:
        plan.order = "desc"

    # ── 8. conversation context ──
    if context is not None and context.outcome in (PlanOutcome.READY, PlanOutcome.NO_DATA):
        from intelligence.nlu.context import apply_context

        apply_context(plan, context, chunks=chunks)

    # ── 9. validation ──
    _validate(plan, catalog, chunks, dimension_chunks)

    if entities:
        plan.resolved_fields = {surface: field for surface, field in entities}
    return _finish(plan, question)


# ─────────────────────────── steps ───────────────────────────
def _select_metrics(metric_chunks, cues, catalog: SemanticCatalog) -> list[str]:
    """Pick metric ids, using aggregation cues to break ties.

    Two approved metrics can match the same phrase (``participants_total`` and
    ``avg_participants_per_task`` both answer to "المشاركين"). The aggregation
    word in front of the phrase is what distinguishes them, so it is applied as
    a filter over candidates rather than as a separate guess.
    """
    ids: list[str] = []
    for chunk in metric_chunks:
        if chunk.payload not in ids:
            ids.append(chunk.payload)
    if len(ids) <= 1 or not cues:
        return ids

    wanted: list[str] = []
    for cue in cues:
        if cue == "MEDIAN":
            wanted.extend(["RAW"])
        elif cue in ("SHARE",):
            wanted.append("share")
        elif cue == "COUNT_DISTINCT":
            wanted.append("COUNT_DISTINCT")
        else:
            wanted.append(cue)

    filtered: list[str] = []
    for metric_id in ids:
        spec = catalog.field(metric_id)
        if spec is None:
            filtered.append(metric_id)
            continue
        aggregate = (spec.aggregation or "").upper()
        operation = (spec.operation or "").lower()
        if any(
            aggregate == cue
            or (cue == "RAW" and operation in ("median", "percentile"))
            or (cue == "share" and operation == "share")
            for cue in wanted
        ):
            filtered.append(metric_id)
        else:
            # "average participants" names the same column as "participants";
            # the aggregation word selects the approved measure that computes
            # exactly that statistic instead of silently summing.
            alternative = _metric_with_aggregation(
                metric_id, wanted, metric_chunks, catalog
            )
            filtered.append(alternative or metric_id)
    return filtered or ids


def _metric_with_aggregation(metric_id, wanted, metric_chunks, catalog):
    """The approved metric computing ``wanted`` for the same named quantity."""
    spec = catalog.field(metric_id)
    if spec is None:
        return None
    surfaces = {
        chunk.text for chunk in metric_chunks if chunk.payload == metric_id
    }
    if not surfaces:
        return None
    for candidate in catalog.metrics_for(spec.dataset):
        if candidate.aggregation.upper() not in wanted:
            continue
        names = [candidate.label_en, candidate.label_ar, *candidate.aliases]
        for surface in surfaces:
            key = _compact(surface)
            if not key:
                continue
            for name in names:
                if name and key in _compact(name):
                    return candidate.id
    return None


def _compact(value: str) -> str:
    from intelligence.nlu.normalize import compact

    return compact(value)


def _read_dimensions(chunks, catalog: SemanticCatalog, values):
    """Split dimension mentions into groupings, filters and value problems."""
    groupings: list[str] = []
    filters: list[PlanFilter] = []
    entities: list[tuple[str, str]] = []
    clarifications: list[ClarificationRequest] = []

    position = 0
    total = len(chunks)
    while position < total:
        chunk = chunks[position]
        if chunk.kind is not ChunkKind.DIMENSION:
            position += 1
            continue
        spec = catalog.field(chunk.payload)
        if spec is None or not spec.queryable:
            clarifications.append(
                ClarificationRequest(
                    question=_t(
                        f"الحقل «{chunk.text}» غير معتمد للتحليل.",
                        f"The field “{chunk.text}” is not approved for analysis.",
                        catalog.language_for_question if hasattr(catalog, "language_for_question") else "ar",
                    ),
                    reason_code="ambiguous_metric",
                    phrase=chunk.text,
                )
            )
            position += 1
            continue

        # Values immediately after the dimension, ignoring linking markers.
        values_found: list[str] = []
        negation = _negation_before(chunks, position)
        cursor = position + 1
        while cursor < total:
            nxt = chunks[cursor]
            if nxt.kind in (
                ChunkKind.DIMENSION,
                ChunkKind.METRIC,
                ChunkKind.DATE_FIELD,
                ChunkKind.TIME,
                ChunkKind.RANK_BY,
                ChunkKind.COMPARE,
                ChunkKind.TOP,
                ChunkKind.BOTTOM,
            ):
                break
            if nxt.kind is ChunkKind.NEGATION:
                negation = True
                cursor += 1
                continue
            if nxt.kind is ChunkKind.WORD:
                # A word that belongs to a catalog label describes a field; it is
                # never a value to filter on.
                if not catalog.is_vocabulary(nxt.text):
                    values_found.append(nxt.text)
            cursor += 1

        # A dimension with no value names a grouping.
        if not values_found:
            if chunk.payload not in groupings:
                groupings.append(chunk.payload)
            position += 1
            continue

        surface = " ".join(values_found).strip()
        grouped = _group_before(chunks, position)
        resolved, clarification = _resolve_one(surface, spec, values)
        if clarification is not None:
            clarifications.append(clarification)
            position = cursor
            continue
        if resolved is None:
            # No value index available (offline catalogue): use the surface as
            # written. The engine will report NO_DATA if it matches nothing,
            # which is a distinct, honest answer.
            resolved = surface
        # "per branch excluding Cairo" groups by branch *and* excludes a value:
        # an explicit grouping word outranks the presence of a value.
        if grouped and chunk.payload not in groupings:
            groupings.append(chunk.payload)
        filters.append(
            PlanFilter(
                dimension=spec.id,
                operator="not_in" if negation else "in",
                values=(resolved,),
                matched_value=resolved,
                confidence=1.0 if resolved != surface else 0.6,
            )
        )
        entities.append((surface, spec.id))
        position = cursor
    return groupings, _merge_filters(filters), entities, clarifications


def _resolve_one(surface: str, spec, values):
    """Resolve one surface to one stored value, or explain the problem."""
    if values is None:
        return surface, None
    resolution = values.resolve(surface, spec)
    if resolution.match is not None:
        return resolution.match.value, None
    if resolution.ambiguous:
        options = [item.value for item in resolution.candidates[:4]]
        return None, ClarificationRequest(
            question=_t(
                f"وجدت أكثر من قيمة مطابقة لـ«{surface}» في «{spec.label_ar}»: "
                + " / ".join(options)
                + ". أي واحدة تقصد؟",
                f"More than one value matches “{surface}” in “{spec.label_en}”: "
                + " / ".join(options)
                + ". Which one?",
                "ar",
            ),
            reason_code="ambiguous_entity",
            phrase=surface,
            expected_type="categorical_value",
            dimension=spec.id,
            candidates=(spec.id,),
        )
    # Nothing matched: an unknown value is a definition question, not a guess.
    suggestions = values.suggest(surface, spec, limit=4)
    return None, ClarificationRequest(
        question=_t(
            f"لا توجد قيمة «{surface}» في «{spec.label_ar}»."
            + (f" القيم القريبة: {' / '.join(suggestions)}." if suggestions else "")
            + " حدّد القيمة المطلوبة.",
            f"No value “{surface}” exists in “{spec.label_en}”."
            + (f" Close values: {' / '.join(suggestions)}." if suggestions else "")
            + " Name the value you mean.",
            "ar",
        ),
        reason_code="undefined_business_definition",
        phrase=surface,
        expected_type="categorical_value",
        dimension=spec.id,
        candidates=(spec.id,),
    )


def is_vocabulary_word(catalog, word: str) -> bool:
    return bool(getattr(catalog, "is_vocabulary", None) and catalog.is_vocabulary(word))


def _residual_words(chunks, catalog=None) -> list[tuple[str, bool, bool]]:
    """Words not consumed as a dimension value.

    Each entry carries the preceding negation and whether a preposition
    introduced the word: "المهام **في** القاهرة" filters by place, while
    "المهام الطارئة" qualifies the measure itself.
    """
    words: list[tuple[str, bool, bool]] = []
    for index, chunk in enumerate(chunks):
        if chunk.kind is not ChunkKind.WORD:
            continue
        if _claimed_by_previous_dimension(chunks, index):
            continue
        if is_vocabulary_word(catalog, chunk.text):
            continue
        words.append(
            (
                chunk.text,
                _negation_before(chunks, index),
                _modifies_measure(chunks, index) and not _preposition_before(chunks, index),
            )
        )
    return words


def _preposition_before(chunks, index: int) -> bool:
    previous = chunks[index - 1] if index > 0 else None
    return previous is not None and previous.kind is ChunkKind.FILTER


def _modifies_measure(chunks, index: int) -> bool:
    """True when the word is an attribute of the measured thing.

    Walking back over adjectives, ``المهام الطارئة`` is "tasks of the urgent
    kind", so the adjective is a business definition. ``سنة 2026`` follows a
    period, not the measure, and is not.
    """
    cursor = index - 1
    while cursor >= 0:
        kind = chunks[cursor].kind
        if kind is ChunkKind.METRIC:
            return True
        if kind is ChunkKind.WORD:
            cursor -= 1
            continue
        return False
    return False


def _claimed_by_previous_dimension(chunks, index: int) -> bool:
    cursor = index - 1
    while cursor >= 0:
        chunk = chunks[cursor]
        if chunk.kind is ChunkKind.WORD:
            cursor -= 1
            continue
        return chunk.kind is ChunkKind.DIMENSION
    return False


def _resolve_free_values(
    residual, catalog: SemanticCatalog, values, metric_chunks, *, preferred=(), language="ar"
):
    """Attach a value that names no dimension ("المهام في القاهرة").

    A dimension the conversation already uses is tried first, so an exclusion
    such as "استبعد الجيزة" lands on the grouping the user is looking at. After
    that, resolution is attempted against a bounded set of approved categorical
    fields, so a question costs a handful of index probes rather than a full
    catalog sweep.

    When the same surface is a real value of more than one field, the engine does
    not pick one: it asks which field the user meant, naming the actual fields.
    """
    if values is None:
        return [], [], None
    preferred_ids = [item for item in preferred if item]
    metric_datasets = {
        spec.dataset for spec in (catalog.field(chunk.payload) for chunk in metric_chunks) if spec
    }
    candidates = [spec for spec in catalog.dimensions() if spec.queryable]
    order = {field_id: index for index, field_id in enumerate(preferred_ids)}
    candidates.sort(
        key=lambda spec: (
            order.get(spec.id, len(order)),
            0 if spec.dataset in metric_datasets else 1,
        )
    )
    filters: list[PlanFilter] = []
    entities: list[tuple[str, str]] = []
    for surface, negated, qualified in residual[:_MAX_GLOBAL_LOOKUP]:
        hits: list[tuple[object, object]] = []
        for spec in candidates[:_MAX_GLOBAL_LOOKUP * 2]:
            resolution = values.resolve(surface, spec)
            if resolution.match is not None:
                hits.append((spec, resolution))
        if not hits:
            if qualified and len(surface) >= 3:
                dataset_dims = [
                    spec
                    for spec in candidates
                    if spec.dataset in metric_datasets and spec.role != "date"
                ] or [spec for spec in candidates if spec.role != "date"]
                return [], [], ClarificationRequest(
                    question=_t(
                        f"المصطلح «{surface}» غير معرّف في الكتالوج المعتمد. "
                        "أي حقل يحدده: "
                        + " / ".join(spec.label_ar for spec in dataset_dims[:6])
                        + "؟",
                        f"“{surface}” has no approved definition. Which field defines it: "
                        + " / ".join(spec.label_en for spec in dataset_dims[:6])
                        + "?",
                        language,
                    ),
                    reason_code="undefined_business_definition",
                    phrase=surface,
                    expected_type="categorical_dimension_value",
                    candidates=tuple(spec.id for spec in dataset_dims[:6]),
                    dimension=dataset_dims[0].id if dataset_dims else "",
                )
            continue
        top = max(hit[1].match.score for hit in hits)
        best_hits = [hit for hit in hits if hit[1].match.score >= top - 0.02]
        # The conversation already commits to a field ("استبعد الجيزة" after a
        # branch analysis), so that field wins over another column that happens
        # to hold the same value.
        if len(best_hits) > 1 and order.get(best_hits[0][0].id) == 0:
            best_hits = best_hits[:1]

        # Ask only when the sentence really is under-determined: the value fits
        # more than one field, or it is an attribute of the measure itself
        # ("المهام الطارئة"), which names a business definition, not a filter.
        needs_field = len(best_hits) > 1 or (qualified and order.get(best_hits[0][0].id) is None)
        if needs_field:
            first = best_hits[0][0]
            return [], [], ClarificationRequest(
                question=_t(
                    f"القيمة «{surface}» موجودة في أكثر من حقل. أي حقل تقصد: "
                    + " / ".join(spec.label_ar for spec, _ in best_hits)
                    + "؟",
                    f"“{surface}” matches more than one field. Which one: "
                    + " / ".join(spec.label_en for spec, _ in best_hits)
                    + "?",
                    language,
                ),
                reason_code="ambiguous_entity",
                phrase=surface,
                expected_type="categorical_dimension_value",
                candidates=tuple(spec.id for spec, _ in best_hits),
                dimension=first.id,
            )
        spec, resolution = best_hits[0]
        filters.append(
            PlanFilter(
                dimension=spec.id,
                operator="not_in" if negated else "in",
                values=(resolution.match.value,),
                matched_value=resolution.match.value,
                confidence=resolution.match.score,
            )
        )
        entities.append((surface, spec.id))
    return entities, _merge_filters(filters), None


def _merge_filters(filters: list[PlanFilter]) -> list[PlanFilter]:
    """Combine repeated filters on one dimension instead of overwriting."""
    merged: list[PlanFilter] = []
    index: dict[tuple[str, str], int] = {}
    for item in filters:
        key = (item.dimension, item.operator)
        if key in index:
            existing = merged[index[key]]
            combined = tuple(dict.fromkeys([*existing.values, *item.values]))
            merged[index[key]] = PlanFilter(
                dimension=existing.dimension,
                operator=existing.operator,
                values=combined,
                matched_value=existing.matched_value,
                confidence=min(existing.confidence, item.confidence),
            )
            continue
        index[key] = len(merged)
        merged.append(item)
    return merged


def _group_before(chunks, position: int) -> bool:
    cursor = position - 1
    steps = 0
    while cursor >= 0 and steps < 3:
        kind = chunks[cursor].kind
        if kind is ChunkKind.GROUP:
            return True
        if kind in (ChunkKind.DIMENSION, ChunkKind.METRIC, ChunkKind.TIME):
            return False
        cursor -= 1
        steps += 1
    return False


def _negation_before(chunks, position: int) -> bool:
    cursor = position - 1
    steps = 0
    while cursor >= 0 and steps < 3:
        kind = chunks[cursor].kind
        if kind is ChunkKind.NEGATION:
            return True
        if kind in (ChunkKind.DIMENSION, ChunkKind.METRIC, ChunkKind.TIME):
            return False
        cursor -= 1
        steps += 1
    return False


def _top_n(chunks) -> int | None:
    for index, chunk in enumerate(chunks):
        if chunk.kind is ChunkKind.NUMBER:
            try:
                value = int(chunk.payload)
            except (TypeError, ValueError):
                continue
            if 1 <= value <= 1000:
                return value
        if chunk.kind is ChunkKind.WORD:
            value = _NUMERALS.get(fold(chunk.text))
            if value and _near_rank_marker(chunks, index):
                return value
    return None


def _near_rank_marker(chunks, index: int) -> bool:
    for offset in (-1, -2, 1, 2):
        cursor = index + offset
        if 0 <= cursor < len(chunks) and chunks[cursor].kind in (
            ChunkKind.TOP,
            ChunkKind.BOTTOM,
        ):
            return True
    return False


def _date_field(catalog: SemanticCatalog) -> str:
    default = catalog.default_date_field()
    return default.id if default is not None else ""


def _validate(plan: CanonicalPlan, catalog: SemanticCatalog, chunks, dimension_chunks) -> None:
    """Turn a parsed plan into a definitive outcome."""
    if plan.outcome is PlanOutcome.UNSUPPORTED:
        return
    if plan.clarifications:
        plan.outcome = PlanOutcome.CLARIFICATION_NEEDED
        return

    # An explicit grouping request naming a field the catalog does not have must
    # not silently become an ungrouped total.
    unknown_group = _unknown_grouping(chunks, catalog)
    if unknown_group:
        plan.outcome = PlanOutcome.UNSUPPORTED
        plan.unsupported = [UnsupportedItem(unknown_group, "unsupported_dimension")]
        return

    if not plan.metrics:
        plan.outcome = PlanOutcome.CLARIFICATION_NEEDED
        options = [spec.id for spec in catalog.metrics()[:6]]
        # A phrase that names no approved metric is an undefined business
        # concept, not a missing number: the clarification says which terms are
        # defined instead of guessing a meaning.
        unknown = [chunk.text for chunk in chunks if chunk.kind is ChunkKind.WORD]
        plan.clarifications.append(
            ClarificationRequest(
                question=_t(
                    (f"المصطلح «{unknown[0]}» غير معرّف في الكتالوج المعتمد. " if unknown else "")
                    + "أي مقياس تريد تحليله؟ "
                    + (" / ".join(spec.label_ar for spec in catalog.metrics()[:6]))
                    + ".",
                    (f"“{unknown[0]}” has no approved definition. " if unknown else "")
                    + "Which metric do you want? "
                    + (" / ".join(spec.label_en for spec in catalog.metrics()[:6]))
                    + ".",
                    plan.language,
                ),
                reason_code="undefined_business_definition" if unknown else "ambiguous_metric",
                phrase=unknown[0] if unknown else plan.question[:120],
                expected_type="metric",
                candidates=tuple(options),
            )
        )
        return

    # A grouping the metrics' dataset cannot express would be dropped by the
    # registry; refuse it here with a precise reason instead.
    metrics = [catalog.field(metric_id) for metric_id in plan.metrics]
    datasets = {spec.dataset for spec in metrics if spec is not None}
    if len(datasets) > 1 and plan.group_by:
        plan.outcome = PlanOutcome.CLARIFICATION_NEEDED
        plan.clarifications.append(
            ClarificationRequest(
                question=_t(
                    "المقاييس المطلوبة من أكثر من مصدر بيانات؛ حدّد مصدرًا واحدًا.",
                    "The requested metrics come from more than one dataset; pick one.",
                    plan.language,
                ),
                reason_code="ambiguous_metric",
                expected_type="metric",
            )
        )
        return

    # `rank` requires a sort target; without a grouping there is nothing to rank.
    if plan.intent in (Intent.RANK, Intent.COMPARE_AND_RANK) and not plan.group_by:
        plan.outcome = PlanOutcome.CLARIFICATION_NEEDED
        plan.clarifications.append(
            ClarificationRequest(
                question=_t(
                    "الترتيب يحتاج بُعدًا للتجميع (مثل الفرع أو التصنيف). حسب أي بُعد؟",
                    "Ranking needs a grouping dimension (such as branch or category). Group by which?",
                    plan.language,
                ),
                reason_code="ambiguous_business_term",
                expected_type="categorical_dimension_value",
                candidates=tuple(
                    spec.id for spec in catalog.dimensions()[:5]
                ),
            )
        )
        return

    if plan.sort_metric is None and plan.metrics:
        plan.sort_metric = plan.metrics[0]

    plan.confidence = _confidence(plan, chunks)
    plan.outcome = PlanOutcome.READY


def _unknown_grouping(chunks, catalog: SemanticCatalog) -> str:
    """A GROUP marker followed by words that name no approved dimension."""
    for index, chunk in enumerate(chunks):
        if chunk.kind is not ChunkKind.GROUP:
            continue
        cursor = index + 1
        words: list[str] = []
        while cursor < len(chunks) and chunks[cursor].kind is ChunkKind.WORD:
            words.append(chunks[cursor].text)
            cursor += 1
        if words and cursor < len(chunks) and chunks[cursor].kind is not ChunkKind.DIMENSION:
            return " ".join(words)
        if words and cursor >= len(chunks):
            return " ".join(words)
    return ""


def _confidence(plan: CanonicalPlan, chunks) -> float:
    score = 0.55
    if plan.metrics:
        score += 0.2
    if plan.group_by:
        score += 0.08
    if plan.date_range.get("start"):
        score += 0.08
    if all(chunk.kind is not ChunkKind.WORD for chunk in chunks):
        score += 0.05
    if plan.filters:
        score += 0.02
    return min(0.99, round(score, 3))


def _finish(plan: CanonicalPlan, question: str) -> CanonicalPlan:
    plan.question = str(question or "")
    if plan.outcome is PlanOutcome.READY and not plan.metrics:
        plan.outcome = PlanOutcome.CLARIFICATION_NEEDED
    return plan


def _t(arabic: str, english: str, language: str) -> str:
    return english if language == "en" else arabic


__all__ = ["ParseError", "parse"]
