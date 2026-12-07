"""The deterministic interpreter the engine calls.

This is the only component in the question path. It has no provider list, no API
key check and no network code: it normalizes, parses, validates and returns a
plan. The engine's existing execution path (registry validation, parameterized
SQL, provenance) is unchanged, so the safety properties that were already proven
still hold.

``interpret`` returns the same triple the engine used for provider chains
``(plan, key, error)``; ``key`` is always :data:`INTERPRETER_KEY`, which makes an
accidental fallback to a model impossible to express.
"""

from __future__ import annotations

import time

from intelligence.nlu.catalog import SemanticCatalog, catalog_for
from intelligence.nlu.context import apply_context, context_from_plan_dict
from intelligence.nlu.grammar import parse
from intelligence.nlu.plan import (
    CanonicalPlan,
    ClarificationRequest,
    Intent,
    PlanFilter,
    PlanOutcome,
)
from intelligence.nlu.temporal import system_today

INTERPRETER_KEY = "eoc-deterministic"


class DeterministicInterpreter:
    """Catalog-driven parser, wired to the published snapshot for entity values."""

    key = INTERPRETER_KEY
    # Kept so the engine's diagnostics code can report "no providers configured"
    # truthfully: there are none, and there never will be.
    providers: tuple = ()

    def __init__(self, *, registry, values=None, timezone: str = "Africa/Cairo", repository=None):
        self.registry = registry
        self.values = values
        self.timezone = timezone
        self.repository = repository
        self.last_diagnostics: dict = {}

    # ── protocol ──
    def available(self) -> bool:
        return True

    def diagnostics(self) -> dict:
        return {
            "engine": "deterministic-nlu",
            "provider": INTERPRETER_KEY,
            "model": None,
            # Named separately on purpose: parsing a question calls local code
            # only. Reading the snapshot is a database operation, which is not
            # an AI call and is reported as such.
            "external_ai_used": False,
            "external_model_requests": 0,
            "database_adapter_io": True,
            "offline_capable": True,
            "last_parse": dict(self.last_diagnostics),
        }

    @property
    def catalog(self) -> SemanticCatalog:
        return catalog_for(self.registry, repository=self.repository)

    # ── main entry point ──
    def interpret(self, question: str, catalog: dict, history: list[dict] | None = None):
        started = time.perf_counter()
        semantic = self.catalog
        previous = self._previous_plan(history, semantic)
        text = str(question or "")

        # A pending clarification is answered *before* general parsing: the
        # answer is a value for the field that was asked about, not a new
        # question.
        resolved = self._resolve_clarification(previous, text, semantic)
        if resolved is not None:
            plan = resolved
        else:
            plan = parse(
                text,
                semantic,
                context=previous if previous and previous.outcome is PlanOutcome.READY else None,
                values=self.values,
                today=system_today(self.timezone),
                timezone=self.timezone,
            )

        payload = plan.to_v1()
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        self.last_diagnostics = {
            "outcome": plan.outcome.value,
            "intent": plan.intent.value,
            "metrics": list(plan.metrics),
            "group_by": list(plan.group_by),
            "confidence": plan.confidence,
            "elapsed_ms": elapsed_ms,
            "catalog_version": semantic.version,
            "revision": plan.revision,
        }
        return payload, INTERPRETER_KEY, ""

    # ── context ──
    def _previous_plan(self, history, semantic: SemanticCatalog) -> CanonicalPlan | None:
        if not isinstance(history, list):
            return None
        for item in reversed(history):
            if not isinstance(item, dict) or item.get("role") != "assistant":
                continue
            candidate = item.get("current_plan") or item.get("plan") or item.get("state")
            if not isinstance(candidate, dict) or candidate.get("schema_version") != "1.0":
                continue
            return context_from_plan_dict(candidate)
        return None

    # ── clarification answers ──
    def _resolve_clarification(
        self,
        previous: CanonicalPlan | None,
        text: str,
        semantic: SemanticCatalog,
    ) -> CanonicalPlan | None:
        """Complete a pending clarification with the user's answer.

        Only the element that was missing is filled. Everything else the user
        already established — metric, grouping, period, other filters — is kept,
        and the answer is resolved against the values actually present in the
        published snapshot rather than accepted as free text.
        """
        if previous is None or previous.outcome is not PlanOutcome.CLARIFICATION_NEEDED:
            return None
        pending = next(
            (
                item
                for item in previous.clarifications
                if item.expected_type
                in ("categorical_value", "categorical_dimension_value")
            ),
            None,
        )
        if pending is None:
            return None

        dimension = pending.dimension or (
            pending.candidates[0] if len(pending.candidates) == 1 else ""
        )
        surface = _strip_affirmation(text)
        if not surface:
            return None

        # "activity classification: urgent" names the field and the value; a
        # bare "urgent" answers the field that was asked about.
        explicit_dimension, explicit_value = _split_dimension_answer(surface, semantic)
        named_field = bool(explicit_dimension)
        if explicit_dimension:
            dimension = explicit_dimension
            surface = explicit_value
        if not dimension:
            return None
        spec = semantic.field(dimension)
        if spec is None or not spec.queryable:
            return None

        plan = CanonicalPlan(
            question=previous.question,
            language=previous.language,
            intent=previous.intent,
            metrics=list(previous.metrics),
            group_by=list(previous.group_by),
            filters=[
                item for item in previous.filters if item.dimension != dimension
            ],
            date_range=dict(previous.date_range),
            date_field=previous.date_field,
            comparison=previous.comparison,
            top_n=previous.top_n,
            sort_metric=previous.sort_metric,
            order=previous.order,
            revision=previous.revision + 1,
            derived_from=previous.question[:120],
        )

        value = surface
        if self.values is not None:
            resolution = self.values.resolve(surface, spec)
            if resolution.match is not None:
                value = resolution.match.value
            elif named_field:
                # The user named the field and gave the value: run it as typed
                # and let the data answer. That is NO_DATA, not a new question.
                value = surface
            elif resolution.ambiguous:
                options = " / ".join(item.value for item in resolution.candidates[:4])
                plan.outcome = PlanOutcome.CLARIFICATION_NEEDED
                plan.clarifications = [
                    ClarificationRequest(
                        question=(
                            f"أكثر من قيمة مطابقة لـ«{surface}»: {options}. أي واحدة تقصد؟"
                            if previous.language != "en"
                            else f"More than one value matches “{surface}”: {options}. Which one?"
                        ),
                        reason_code="ambiguous_entity",
                        phrase=surface,
                        expected_type="categorical_value",
                        dimension=dimension,
                        candidates=(dimension,),
                    )
                ]
                return plan
            else:
                # The answer is not a value of that field: keep asking, with the
                # real values as examples instead of guessing a near match.
                suggestions = self.values.suggest(surface, spec, limit=5)
                plan.outcome = PlanOutcome.CLARIFICATION_NEEDED
                plan.clarifications = [
                    ClarificationRequest(
                        question=(
                            f"«{surface}» ليست قيمة في «{spec.label_ar}»."
                            + (f" القيم المتاحة: {' / '.join(suggestions)}." if suggestions else "")
                            if previous.language != "en"
                            else f"“{surface}” is not a value of “{spec.label_en}”."
                            + (f" Available: {' / '.join(suggestions)}." if suggestions else "")
                        ),
                        reason_code="undefined_business_definition",
                        phrase=surface,
                        expected_type="categorical_value",
                        dimension=dimension,
                        candidates=(dimension,),
                    )
                ]
                return plan

        plan.filters.append(
            PlanFilter(
                dimension=dimension,
                operator="in",
                values=(value,),
                matched_value=value,
            )
        )
        if not plan.metrics:
            return None
        plan.outcome = PlanOutcome.READY
        plan.confidence = 0.95
        return plan


def _strip_affirmation(text: str) -> str:
    import re

    value = str(text or "").strip()
    value = re.sub(
        r"^(?:yes|yeah|correct|right|i mean|نعم|اجل|أجل|ليه|اقصد|أقصد)[\s,:،;؛—-]+",
        "",
        value,
        flags=re.IGNORECASE,
    )
    return value.strip(" \t\r\n,،;؛.!?؟")


def _name_key(text: str) -> str:
    """Compare field names without the article or spacing differences."""
    from intelligence.nlu.normalize import compact, fold

    words = [compact(word) for word in fold(text).split()]
    return " ".join(word[2:] if word.startswith("ال") and len(word) > 4 else word for word in words)


def _split_dimension_answer(surface: str, semantic: SemanticCatalog) -> tuple[str, str]:
    """Read ``<dimension>: <value>`` when the user names the field explicitly."""
    import re

    for separator in (":", "=", "->", "—", "هو", "هي", "يعني", "means"):
        if separator not in surface:
            continue
        left, _, right = surface.partition(separator)
        right = right.strip(" \t\r\n,،;؛.!?؟")
        if not right:
            continue
        from intelligence.nlu.normalize import fold

        key = _name_key(left)
        for spec in semantic.dimensions():
            names = {
                _name_key(spec.id.replace("_", " ")),
                _name_key(spec.label_ar),
                _name_key(spec.label_en),
            }
            names.update(_name_key(alias) for alias in spec.aliases)
            if key in names:
                return spec.id, right
    return "", surface


__all__ = ["DeterministicInterpreter", "INTERPRETER_KEY"]
