"""Safe matching helpers for owner-approved semantic definitions."""

from __future__ import annotations

import re
import unicodedata
from typing import Any


_NEGATION = re.compile(
    r"(?:^|\s)(?:not|without|exclude|excluding|except|no|لا|ليس|ليست|بدون|غير|ماعدا|عدا)"
    r"(?:\s+\w+){0,3}\s*$",
    re.IGNORECASE,
)


def normalize_glossary_text(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = text.replace("ـ", "")
    text = re.sub(r"[\u064b-\u065f\u0670]", "", text)
    text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def match_approved_definitions(question: str, definitions: list[dict] | None) -> list[dict]:
    """Match only explicit approved phrases/aliases; reject negated mentions."""
    normalized_question = normalize_glossary_text(question)
    if not normalized_question:
        return []

    hits: list[tuple[int, int, str, dict, str]] = []
    for definition in definitions or []:
        if not isinstance(definition, dict) or not definition.get("is_active", True):
            continue
        entry_id = str(definition.get("entry_id") or "")
        if not entry_id:
            continue
        phrases = [definition.get("canonical_phrase"), *(definition.get("aliases") or [])]
        normalized_phrases = sorted(
            {normalize_glossary_text(phrase) for phrase in phrases if normalize_glossary_text(phrase)},
            key=len,
            reverse=True,
        )
        for phrase in normalized_phrases:
            for match in re.finditer(rf"(?<!\w){re.escape(phrase)}(?!\w)", normalized_question, flags=re.UNICODE):
                prefix = normalized_question[max(0, match.start() - 48):match.start()].rstrip()
                if _NEGATION.search(prefix):
                    continue
                hits.append((match.start(), match.end(), phrase, definition, entry_id))

    # Prefer the most specific non-overlapping phrase. If that exact phrase is
    # approved for conflicting dimensions or values, it resolves nothing.
    by_span: dict[tuple[int, int], list[tuple[int, int, str, dict, str]]] = {}
    for hit in hits:
        by_span.setdefault((hit[0], hit[1]), []).append(hit)
    chosen_spans: list[tuple[int, int]] = []
    for start, end in sorted(by_span, key=lambda span: (-(span[1] - span[0]), span[0])):
        if any(start < selected[1] and selected[0] < end for selected in chosen_spans):
            continue
        chosen_spans.append((start, end))
    matches: dict[str, dict] = {}
    for span in chosen_spans:
        span_hits = by_span[span]
        targets = {
            (
                str(item[3].get("source_dataset") or ""),
                str(item[3].get("canonical_dimension") or ""),
                str(item[3].get("canonical_value") or ""),
            )
            for item in span_hits
        }
        if len(targets) != 1:
            continue
        for _, _, phrase, definition, entry_id in span_hits:
            current = matches.get(entry_id)
            if current is None or len(phrase) > len(current.get("matched_phrase", "")):
                matches[entry_id] = {**definition, "matched_phrase": phrase}
    return list(matches.values())


def apply_approved_definitions(plan: dict, matches: list[dict], registry) -> dict:
    """Apply approved categorical values without changing metrics or date filters."""
    if (
        not isinstance(plan, dict)
        or plan.get("schema_version") != "1.0"
        or plan.get("status") not in {"ready", "clarification_needed"}
        or not matches
    ):
        return plan

    from intelligence.planner import DIMENSION_TO_REGISTRY, METRIC_TO_REGISTRY

    updated = {**plan, "analyses": [dict(item) for item in plan.get("analyses", [])]}
    applied_by_analysis: dict[str, list[str]] = {}
    resolved_concepts_by_analysis: dict[str, set[str]] = {}
    conflicts_by_analysis: dict[str, list[tuple[str, str]]] = {}
    for definition in matches:
        dataset_id = str(definition.get("source_dataset") or "")
        public_dimension = str(definition.get("canonical_dimension") or "")
        registry_dimension = DIMENSION_TO_REGISTRY.get(public_dimension, public_dimension)
        dimension = registry.dimension_for(dataset_id, registry_dimension)
        value = str(definition.get("canonical_value") or "")
        alias = normalize_glossary_text(definition.get("matched_phrase"))
        if not dataset_id or not dimension or dimension.kind != "categorical" or not value:
            continue

        for analysis in updated["analyses"]:
            analysis_id = str(analysis.get("id") or "")
            metrics = analysis.get("metrics") or []
            compatible = False
            for metric_id in metrics:
                registry_metric = registry.metric(METRIC_TO_REGISTRY.get(metric_id, metric_id))
                if registry_metric and registry_metric.dataset == dataset_id:
                    compatible = True
                    break
            if not compatible:
                continue

            filters = [dict(item) for item in analysis.get("filters", [])]
            existing = next((item for item in filters if item.get("dimension") == public_dimension), None)
            if existing:
                values = [str(item) for item in existing.get("values", [])]
                if values != [value]:
                    conflicts_by_analysis.setdefault(analysis_id, []).append((alias, public_dimension))
                    continue
            else:
                filters.append({"dimension": public_dimension, "operator": "in", "values": [value]})
            analysis["filters"] = filters

            unresolved = []
            for concept in analysis.get("unresolved_concepts", []):
                phrase = normalize_glossary_text(concept.get("phrase") if isinstance(concept, dict) else concept)
                if not phrase or not (alias in phrase or phrase in alias):
                    unresolved.append(concept)
                else:
                    resolved_concepts_by_analysis.setdefault(analysis_id, set()).add(phrase)
            analysis["unresolved_concepts"] = unresolved
            applied_by_analysis.setdefault(analysis_id, []).append(alias)

    if not applied_by_analysis and not conflicts_by_analysis:
        return plan

    applied_aliases = [alias for values in applied_by_analysis.values() for alias in values]
    remaining_clarifications = []
    for clarification in updated.get("clarifications", []):
        ids = clarification.get("analysis_ids") if isinstance(clarification, dict) else None
        question = normalize_glossary_text(clarification.get("question") if isinstance(clarification, dict) else "")
        can_resolve = bool(ids) and all(
            analysis_id in applied_by_analysis
            and not next(
                (item for item in updated["analyses"] if item.get("id") == analysis_id),
                {},
            ).get("unresolved_concepts")
            for analysis_id in ids
        )
        matched = any(alias and alias in question for alias in applied_aliases)
        concepts = clarification.get("concepts") if isinstance(clarification, dict) else None
        concepts_resolved = bool(ids and concepts) and all(
            normalize_glossary_text(concept.get("phrase") if isinstance(concept, dict) else concept)
            in resolved_concepts_by_analysis.get(analysis_id, set())
            for analysis_id in ids
            for concept in concepts
        )
        if not (can_resolve and (matched or concepts_resolved)):
            remaining_clarifications.append(clarification)
    updated["clarifications"] = remaining_clarifications
    for analysis in updated["analyses"]:
        analysis_id = str(analysis.get("id") or "")
        conflicts = conflicts_by_analysis.get(analysis_id, [])
        if not conflicts:
            continue
        unresolved = list(analysis.get("unresolved_concepts", []))
        for phrase, _ in conflicts:
            conflict = {"phrase": phrase, "reason_code": "ambiguous_business_term"}
            if conflict not in unresolved:
                unresolved.append(conflict)
        analysis["unresolved_concepts"] = unresolved
        updated["status"] = "clarification_needed"
        updated["clarifications"].append(
            {
                "analysis_ids": [analysis_id],
                "question": (
                    "The approved business definition conflicts with another requested category. "
                    "Please confirm which category to use."
                ),
                "concepts": [
                    {"phrase": phrase, "reason_code": "ambiguous_business_term"}
                    for phrase, _ in conflicts
                ],
                "expected_type": "business_definition",
            }
        )
    has_unresolved = any(item.get("unresolved_concepts") for item in updated["analyses"])
    if updated.get("status") == "clarification_needed" and not has_unresolved and not remaining_clarifications:
        updated["status"] = "ready"
    return updated
