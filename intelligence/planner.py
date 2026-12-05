"""EOC Intelligence Query Planner v1 contract and semantic ID compatibility."""

from __future__ import annotations

import re
import unicodedata
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    StringConstraints,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from intelligence.errors import PlanValidationError
from intelligence.models import Comparison, DateRange, Filter, QueryPlan

SemanticId = Annotated[
    StrictStr,
    StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,63}$"),
]
MetricId = SemanticId
CategoricalDimension = SemanticId
DimensionId = SemanticId
Intent = Literal["aggregate", "compare", "rank", "compare_and_rank"]
Status = Literal["ready", "clarification_needed", "unsupported"]

METRIC_TO_REGISTRY = {
    "task_count": "tasks_count",
    "participant_count": "participants_total",
    "volunteer_count": "volunteers_total",
    "non_volunteer_count": "non_volunteers_total",
    "service_totals": "service_counts_total",
}
DIMENSION_TO_REGISTRY = {
    "branch": "branch",
    "activity_classification": "activity_category",
    "activity_type": "activity_type",
    "activity_details": "activity_detail",
    "category": "service_category",
    "event_type": "event_type",
    "task_date": "date",
}

def _allowed_ids(context: Any, key: str, default: set[str]) -> set[str]:
    if isinstance(context, dict) and isinstance(context.get(key), (set, frozenset, list, tuple)):
        return set(context[key])
    return default


def _validation_context(catalog: dict | None) -> dict[str, set[str]]:
    if not isinstance(catalog, dict) or not catalog:
        dimensions = set(DIMENSION_TO_REGISTRY)
        return {
            "metrics": set(METRIC_TO_REGISTRY),
            "dimensions": dimensions,
            "categorical_dimensions": dimensions - {"task_date"},
            "date_dimensions": {"task_date"},
        }

    semantic_catalog = public_catalog(catalog)
    metrics = {
        item["id"]
        for item in semantic_catalog["metrics"]
        if isinstance(item.get("id"), str)
    }
    dimensions = {
        item["id"]
        for item in semantic_catalog["dimensions"]
        if isinstance(item.get("id"), str)
    }
    return {
        "metrics": metrics,
        "dimensions": dimensions,
        "categorical_dimensions": {
            item["id"]
            for item in semantic_catalog["dimensions"]
            if item.get("kind") == "categorical"
        },
        "date_dimensions": {
            item["id"]
            for item in semantic_catalog["dimensions"]
            if item.get("kind") == "date"
        },
    }


class PlannerModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Sort(PlannerModel):
    metric: MetricId
    direction: Literal["asc", "desc"]

    @field_validator("metric")
    @classmethod
    def validate_metric(cls, value: str, info: ValidationInfo) -> str:
        if value not in _allowed_ids(info.context, "metrics", set(METRIC_TO_REGISTRY)):
            raise ValueError("sort metric is not in the approved semantic catalog")
        return value


class CategoricalFilter(PlannerModel):
    dimension: CategoricalDimension
    # ``not_in`` expresses an exclusion the user stated explicitly
    # ("استبعد الجيزة") without turning the request into a clarification.
    operator: Literal["in", "not_in"]
    values: list[StrictStr] = Field(min_length=1, max_length=100)

    @field_validator("dimension")
    @classmethod
    def validate_dimension(cls, value: str, info: ValidationInfo) -> str:
        allowed = _allowed_ids(
            info.context,
            "categorical_dimensions",
            set(DIMENSION_TO_REGISTRY) - {"task_date"},
        )
        if value not in allowed:
            raise ValueError("categorical filter dimension is not in the approved catalog")
        return value


class DateFilter(PlannerModel):
    dimension: DimensionId
    operator: Literal["between"]
    start: StrictStr
    end: StrictStr

    @field_validator("dimension")
    @classmethod
    def validate_dimension(cls, value: str, info: ValidationInfo) -> str:
        if value not in _allowed_ids(
            info.context,
            "date_dimensions",
            {"task_date"},
        ):
            raise ValueError("date filter dimension is not in the approved catalog")
        return value

    @model_validator(mode="after")
    def validate_window(self):
        try:
            start = datetime.strptime(self.start, "%Y-%m-%d").date()
            end = datetime.strptime(self.end, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("date filters must use valid YYYY-MM-DD dates") from exc
        if self.start != start.isoformat() or self.end != end.isoformat():
            raise ValueError("date filters must use valid YYYY-MM-DD dates")
        if start > end:
            raise ValueError("date filter start must not be after end")
        return self


class UnresolvedConcept(PlannerModel):
    phrase: StrictStr = Field(min_length=1, max_length=500)
    reason_code: Literal[
        "undefined_business_definition",
        "ambiguous_business_term",
        "ambiguous_time_period",
        "ambiguous_entity",
        "ambiguous_metric",
    ]


class Analysis(PlannerModel):
    id: StrictStr = Field(pattern=r"^A[1-9][0-9]*$")
    intent: Intent
    metrics: list[MetricId]
    group_by: list[DimensionId]
    top_n: StrictInt | None = None
    rank_scope: list[DimensionId] = Field(default_factory=list)
    filters: list[CategoricalFilter | DateFilter]
    sort: Sort | None
    comparison: Literal["previous_period", "previous_year"] | None = None
    include_requested_groups_without_data: StrictBool
    unresolved_concepts: list[UnresolvedConcept]

    @field_validator("metrics")
    @classmethod
    def validate_metrics(cls, values: list[str], info: ValidationInfo) -> list[str]:
        allowed = _allowed_ids(info.context, "metrics", set(METRIC_TO_REGISTRY))
        if any(value not in allowed for value in values):
            raise ValueError("analysis metric is not in the approved semantic catalog")
        return values

    @field_validator("group_by", "rank_scope")
    @classmethod
    def validate_dimensions(cls, values: list[str], info: ValidationInfo) -> list[str]:
        allowed = _allowed_ids(
            info.context,
            "dimensions",
            set(DIMENSION_TO_REGISTRY),
        )
        if any(value not in allowed for value in values):
            raise ValueError("analysis dimension is not in the approved semantic catalog")
        return values

    @model_validator(mode="after")
    def validate_analysis(self):
        if len(set(self.metrics)) != len(self.metrics):
            raise ValueError("analysis metrics must be unique")
        if len(set(self.group_by)) != len(self.group_by):
            raise ValueError("analysis grouping dimensions must be unique")
        filter_keys = [(item.dimension, item.operator) for item in self.filters]
        if len(set(filter_keys)) != len(filter_keys):
            raise ValueError("analysis filter dimensions must be unique per operator")
        date_dimensions = {"date", "month", "service_date", "service_month", "task_date"}
        if any(
            isinstance(item, CategoricalFilter) and item.dimension in date_dimensions
            for item in self.filters
        ):
            raise ValueError("date dimensions require a between filter")
        if self.top_n is not None:
            if not 1 <= self.top_n <= 1000:
                raise ValueError("top_n must be between 1 and 1000")
            if self.intent not in ("rank", "compare_and_rank"):
                raise ValueError("top_n requires a ranked intent")
            if not self.group_by:
                raise ValueError("top_n requires at least one grouping dimension")
            if (
                len(self.rank_scope) >= len(self.group_by)
                or self.group_by[: len(self.rank_scope)] != self.rank_scope
            ):
                raise ValueError("rank_scope must be a prefix of parent grouping dimensions")
        elif self.rank_scope:
            raise ValueError("rank_scope requires top_n")
        if self.intent in ("aggregate", "compare") and self.sort is not None:
            raise ValueError("aggregate and compare analyses require null sort")
        if self.intent in ("rank", "compare_and_rank") and self.sort is None:
            raise ValueError("ranked analyses require a sort object")
        if self.sort is not None and self.sort.metric not in self.metrics:
            raise ValueError("sort metric must be requested by the analysis")
        return self


class Clarification(PlannerModel):
    analysis_ids: list[StrictStr] = Field(max_length=100)
    question: StrictStr = Field(min_length=1, max_length=2000)
    concepts: list[UnresolvedConcept] = Field(default_factory=list)
    expected_type: Literal[
        "categorical_dimension_value",
        "categorical_value",
        "date_range",
        "metric",
        "entity",
        "business_definition",
        "free_text",
    ] = "free_text"
    available_dimensions: list[CategoricalDimension] = Field(default_factory=list)
    selected_dimension: CategoricalDimension | None = None

    @field_validator("available_dimensions")
    @classmethod
    def validate_available_dimensions(cls, values: list[str], info: ValidationInfo) -> list[str]:
        allowed = _allowed_ids(
            info.context,
            "categorical_dimensions",
            set(DIMENSION_TO_REGISTRY) - {"task_date"},
        )
        if any(value not in allowed for value in values):
            raise ValueError("clarification dimensions must be in the approved catalog")
        if len(set(values)) != len(values):
            raise ValueError("clarification dimensions must be unique")
        return values

    @field_validator("selected_dimension")
    @classmethod
    def validate_selected_dimension(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is not None and value not in _allowed_ids(
            info.context,
            "categorical_dimensions",
            set(DIMENSION_TO_REGISTRY) - {"task_date"},
        ):
            raise ValueError("selected clarification dimension is not in the approved catalog")
        return value

    @model_validator(mode="after")
    def validate_ids(self):
        if len(set(self.analysis_ids)) != len(self.analysis_ids):
            raise ValueError("clarification analysis IDs must be unique")
        if self.expected_type == "categorical_dimension_value" and not (
            self.available_dimensions or self.selected_dimension
        ):
            raise ValueError("categorical dimension clarifications require approved dimensions")
        if self.expected_type == "categorical_value" and not (
            self.selected_dimension or len(self.available_dimensions) == 1
        ):
            raise ValueError("categorical value clarifications require one selected dimension")
        return self


class UnsupportedItem(PlannerModel):
    phrase: StrictStr = Field(min_length=1, max_length=500)
    reason_code: Literal[
        "unsupported_metric",
        "unsupported_dimension",
        "unsupported_operation",
        "unsupported_capability",
    ]


class QueryPlannerResponse(PlannerModel):
    schema_version: Literal["1.0"]
    status: Status
    analyses: list[Analysis]
    clarifications: list[Clarification]
    unsupported_items: list[UnsupportedItem]

    @model_validator(mode="after")
    def validate_response(self):
        analysis_ids = [analysis.id for analysis in self.analyses]
        if len(set(analysis_ids)) != len(analysis_ids):
            raise ValueError("analysis IDs must be unique")
        known_ids = set(analysis_ids)
        for clarification in self.clarifications:
            if not set(clarification.analysis_ids).issubset(known_ids):
                raise ValueError("clarifications may reference only existing analyses")

        has_unresolved = any(analysis.unresolved_concepts for analysis in self.analyses)
        if self.unsupported_items and self.status != "unsupported":
            raise ValueError("unsupported items require unsupported status")
        if self.status == "ready":
            if self.clarifications or self.unsupported_items or has_unresolved:
                raise ValueError("ready responses cannot contain unresolved or unsupported items")
            if any(not analysis.metrics for analysis in self.analyses):
                raise ValueError("ready analyses require at least one metric")
        elif self.status == "clarification_needed":
            if not self.clarifications:
                raise ValueError("clarification_needed requires a clarification")
        elif not self.unsupported_items:
            raise ValueError("unsupported status requires an unsupported item")
        if has_unresolved and not self.clarifications:
            raise ValueError("unresolved concepts require a clarification")
        clarified_ids = {
            analysis_id
            for clarification in self.clarifications
            for analysis_id in clarification.analysis_ids
        }
        unresolved_ids = {
            analysis.id for analysis in self.analyses if analysis.unresolved_concepts
        }
        if not unresolved_ids.issubset(clarified_ids):
            raise ValueError("every unresolved analysis requires a clarification")
        return self


# Compatibility name for callers that used the former single-analysis class.
StructuredQueryPlan = QueryPlannerResponse


class StructuredPlanError(ValueError):
    pass


def load_system_prompt() -> str:
    return (Path(__file__).parent / "prompts" / "query_planner_v1.txt").read_text(encoding="utf-8")


# Sections that duplicate something already enforced outside the prompt.
# §2 enumerates the built-in catalog, which is sent in full in the user message;
# §12 states the JSON contract, which the strict provider schema enforces; §13
# restates intent/sort invariants that ``Analysis.validate_analysis`` rejects
# locally before a plan can execute.
_OMITTED_IN_COMPACT = (
    "## 2. RUNTIME SEMANTIC CAPABILITY CATALOG",
    "## 12. STRICT JSON OUTPUT CONTRACT",
    "## 13. FINAL INTERNAL VALIDATION",
)

# Groq's free tier caps a request at 8,000 tokens per minute, so the full prompt
# returns HTTP 413 before the model is ever called. This variant keeps every
# normative rule and drops the duplicated passages above.

def load_compact_system_prompt() -> str:
    full = load_system_prompt()
    kept = []
    for section in re.split(r"(?m)^(?=## )", full):
        header = section.splitlines()[0].strip() if section.strip() else ""
        if any(header.startswith(prefix) for prefix in _OMITTED_IN_COMPACT):
            continue
        kept.append(section)
    compact = "".join(kept)
    # Worked follow-up example; the normative rules it illustrates stay.
    compact = re.sub(
        r"(?ms)^Examples:\n\nPrevious plan:.*?Preserve descending direction\.\n\n",
        "",
        compact,
    )
    return compact


def system_prompt_for_token_budget(max_tokens: int, *, chars_per_token: float = 4.0) -> str:
    """Full prompt when it fits the provider's request budget, else compact."""
    full = load_system_prompt()
    if len(full) <= max_tokens * chars_per_token:
        return full
    return load_compact_system_prompt()


def validate_query_planner_response(
    payload: Any,
    catalog: dict | None = None,
) -> QueryPlannerResponse:
    try:
        return QueryPlannerResponse.model_validate(
            payload,
            context=_validation_context(catalog),
        )
    except ValidationError as exc:
        raise StructuredPlanError("invalid_model_output") from exc


def validate_structured_plan(payload: Any, catalog: dict | None = None) -> dict:
    return validate_query_planner_response(payload, catalog).model_dump()


def strict_json_schema(model: type[BaseModel], catalog: dict | None = None) -> dict:
    """Generate Groq strict schema without changing local Pydantic strictness."""
    schema = model.model_json_schema()
    context = _validation_context(catalog)
    annotations_only = {
        "title", "default", "minLength", "maxLength", "minimum", "maximum",
        "minItems", "maxItems", "format", "pattern",
    }

    def normalize(node: Any) -> None:
        if isinstance(node, dict):
            for key in annotations_only:
                node.pop(key, None)
            alternatives = node.get("anyOf")
            if isinstance(alternatives, list):
                has_number = any(
                    isinstance(option, dict) and option.get("type") == "number"
                    for option in alternatives
                )
                if has_number:
                    node["anyOf"] = [
                        option
                        for option in alternatives
                        if not (isinstance(option, dict) and option.get("type") == "integer")
                    ]
            properties = node.get("properties")
            if isinstance(properties, dict):
                node["required"] = list(properties)
                node["additionalProperties"] = False
            for child in node.values():
                normalize(child)
        elif isinstance(node, list):
            for child in node:
                normalize(child)

    normalize(schema)
    definitions = schema.get("$defs", {})
    metric_ids = sorted(context["metrics"])
    dimension_ids = sorted(context["dimensions"])
    categorical_dimension_ids = sorted(context["categorical_dimensions"])
    date_dimension_ids = sorted(context["date_dimensions"])

    def apply_enum(node: Any, values: list[str]) -> None:
        if isinstance(node, dict):
            node["enum"] = values

    analysis = definitions.get("Analysis", {}).get("properties", {})
    metrics = analysis.get("metrics", {}).get("items")
    apply_enum(metrics, metric_ids)
    for field in ("group_by", "rank_scope"):
        apply_enum(analysis.get(field, {}).get("items"), dimension_ids)
    sort_metric = definitions.get("Sort", {}).get("properties", {}).get("metric")
    apply_enum(sort_metric, metric_ids)
    categorical_dimension = (
        definitions.get("CategoricalFilter", {})
        .get("properties", {})
        .get("dimension")
    )
    apply_enum(categorical_dimension, categorical_dimension_ids)
    date_dimension = (
        definitions.get("DateFilter", {})
        .get("properties", {})
        .get("dimension")
    )
    apply_enum(date_dimension, date_dimension_ids)
    return schema


def public_catalog(catalog: dict) -> dict:
    """Expose the current approved semantic metadata, never physical details."""
    metric_aliases = {value: key for key, value in METRIC_TO_REGISTRY.items()}
    dimension_aliases = {value: key for key, value in DIMENSION_TO_REGISTRY.items()}
    source_metrics = catalog.get("metrics")
    if not isinstance(source_metrics, list):
        source_metrics = []
    source_dimensions = catalog.get("dimensions")
    if not isinstance(source_dimensions, list):
        source_dimensions = []
    metrics = [
        {
            **{
                key: metric[key]
                for key in ("label", "unit", "dataset", "description", "aggregation")
                if key in metric
            },
            "id": metric_aliases.get(metric["id"], metric["id"]),
        }
        for metric in source_metrics
        if isinstance(metric, dict) and isinstance(metric.get("id"), str)
    ]
    dimensions = [
        {
            **{
                key: dimension[key]
                for key in ("label", "kind", "dataset", "description", "group", "filter_operations")
                if key in dimension
            },
            "id": dimension_aliases.get(dimension["id"], dimension["id"]),
        }
        for dimension in source_dimensions
        if isinstance(dimension, dict) and isinstance(dimension.get("id"), str)
    ]
    available_dimensions = {item["id"] for item in dimensions}
    unavailable = [
        item
        for item in (catalog.get("unavailable_dimensions") or [])
        if isinstance(item, dict)
        and isinstance(item.get("id"), str)
        and item["id"] not in available_dimensions
    ]
    if "event_name" not in available_dimensions and not any(
        item.get("id") == "event_name" for item in unavailable
    ):
        unavailable.append(
            {
                "id": "event_name",
                "reason": (
                    "No safe registry mapping is available in this EOC installation. "
                    "Classify requests for event_name as unsupported."
                ),
            }
        )
    glossary = []
    for item in catalog.get("approved_business_glossary") or []:
        if not isinstance(item, dict):
            continue
        phrase = str(item.get("canonical_phrase") or "").strip()
        dimension = str(item.get("canonical_dimension") or "").strip()
        value = str(item.get("canonical_value") or "").strip()
        if phrase and dimension in available_dimensions and value:
            glossary.append(
                {
                    "source_dataset": str(item.get("source_dataset") or ""),
                    "canonical_dimension": dimension,
                    "canonical_value": value,
                    "canonical_phrase": phrase,
                    "aliases": [str(alias).strip() for alias in (item.get("aliases") or []) if str(alias).strip()][:30],
                    "language": "en" if item.get("language") == "en" else "ar",
                }
            )
    return {
        "catalog_version": catalog.get("catalog_version", "1.0"),
        "metrics": metrics,
        "dimensions": dimensions,
        "unavailable_dimensions": unavailable,
        "date_presets": catalog.get("date_presets", []),
        "approved_business_glossary": glossary,
    }


def latest_current_plan(history: Any, catalog: dict | None = None) -> dict | None:
    if not isinstance(history, list):
        return None
    for item in reversed(history[-12:]):
        if not isinstance(item, dict) or item.get("role") != "assistant":
            continue
        candidate = item.get("current_plan") or item.get("state") or item.get("plan")
        if not isinstance(candidate, dict) or candidate.get("schema_version") != "1.0":
            continue
        try:
            return validate_query_planner_response(candidate, catalog).model_dump(
                exclude_unset=True
            )
        except StructuredPlanError:
            return None
    return None


GROQ_PLAN_SCHEMA = strict_json_schema(QueryPlannerResponse)


def preserve_unchanged_analysis_ids(
    current_plan: dict | None,
    updated_plan: dict,
    catalog: dict | None = None,
) -> dict:
    """Keep identifiers for analyses whose complete semantic contents did not change."""
    if not isinstance(current_plan, dict):
        return updated_plan
    old = {}
    for analysis in current_plan.get("analyses", []):
        if isinstance(analysis, dict):
            old[_analysis_content_key(analysis)] = analysis.get("id")
    used = set()
    for analysis in updated_plan.get("analyses", []):
        previous_id = old.get(_analysis_content_key(analysis))
        if previous_id and previous_id not in used:
            analysis["id"] = previous_id
            used.add(previous_id)
        else:
            used.add(analysis["id"])
    return updated_plan


def _normalized_clarification_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = text.replace("_", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _dimension_answer_aliases(dimension_id: str, catalog: dict) -> list[str]:
    aliases = [dimension_id.replace("_", " ")]
    registry_id = DIMENSION_TO_REGISTRY.get(dimension_id)
    if registry_id:
        aliases.append(registry_id.replace("_", " "))
    for item in public_catalog(catalog).get("dimensions", []):
        if item.get("id") == dimension_id and isinstance(item.get("label"), str):
            aliases.append(item["label"])
            # Arabic labels commonly include the definite article while natural
            # answers omit it (for example, "activity classification: urgent").
            aliases.append(item["label"].replace("ال", ""))
            aliases.append(item["label"].replace("Ø§Ù„", ""))
    source_aliases = list(aliases)
    for alias in source_aliases:
        try:
            aliases.append(alias.encode("utf-8").decode("latin-1"))
        except (UnicodeDecodeError, UnicodeEncodeError):
            pass
        try:
            aliases.append(alias.encode("utf-8").decode("cp1252"))
        except (UnicodeDecodeError, UnicodeEncodeError):
            pass
    unique = []
    seen = set()
    for alias in aliases:
        normalized = _normalized_clarification_text(alias)
        if normalized and normalized not in seen:
            seen.add(normalized)
            unique.append(alias)
    return unique


def _explicit_dimension_value(
    answer: str,
    dimensions: list[str],
    catalog: dict,
) -> tuple[str, str] | None:
    text = str(answer or "").strip()
    matches: list[tuple[str, str, int]] = []
    for dimension in dimensions:
        for alias in _dimension_answer_aliases(dimension, catalog):
            index = _normalized_clarification_text(text).find(
                _normalized_clarification_text(alias)
            )
            if index < 0:
                continue
            # Find the raw alias for an exact substring so the supplied value is
            # returned without rewriting its spelling or case.
            raw_index = text.casefold().find(alias.casefold())
            if raw_index < 0:
                continue
            remainder = text[raw_index + len(alias) :]
            value_match = re.match(
                r"\s*(?::|：|=|->|—|-|is\b|means\b|refers\s+to\b"
                r"|هو|هي|معناه|معناها|يعني|تعني)\s*(.*?)\s*$",
                remainder,
                flags=re.IGNORECASE,
            )
            if value_match:
                value = value_match.group(1).strip(" \t\r\n,،;؛.!?؟")
                if value:
                    matches.append((dimension, value, raw_index))
    distinct = {(dimension, value) for dimension, value, _ in matches}
    if len(distinct) != 1:
        return None
    dimension, value = next(iter(distinct))
    return dimension, value


def _contextual_categorical_value(answer: str) -> str:
    value = str(answer or "").strip()
    value = re.sub(
        r"^(?:yes|yeah|correct|right|نعم|أجل|اجل|Ù†Ø¹Ù…|Ø£Ø¬Ù„)(?:[\s,،;؛:—-]+)",
        "",
        value,
        flags=re.IGNORECASE,
    )
    return value.strip(" \t\r\n,،;؛.!?؟")


def resolve_pending_categorical_clarification(
    current_plan: dict | None,
    answer: str,
    catalog: dict,
) -> dict | None:
    """Resolve a clearly structured categorical clarification without a provider.

    The resolver only acts on a persisted clarification that declares its answer
    type and approved candidate dimensions. It never guesses a business mapping
    from the original phrase alone.
    """
    if not isinstance(current_plan, dict) or current_plan.get("status") != "clarification_needed":
        return None
    try:
        plan = validate_structured_plan(current_plan, catalog)
    except StructuredPlanError:
        return None

    for clarification in plan.get("clarifications", []):
        expected_type = clarification.get("expected_type")
        if expected_type not in ("categorical_dimension_value", "categorical_value"):
            continue
        candidates = list(clarification.get("available_dimensions") or [])
        selected = clarification.get("selected_dimension")
        if selected and selected not in candidates:
            candidates.append(selected)
        if not selected and len(candidates) == 1:
            selected = candidates[0]

        explicit = _explicit_dimension_value(answer, candidates, catalog) if candidates else None
        if explicit:
            dimension, value = explicit
        elif selected:
            value = _contextual_categorical_value(answer)
            dimension = selected
        else:
            continue
        if not value or len(value) > 500:
            continue

        updated = deepcopy(plan)
        target_ids = set(clarification.get("analysis_ids") or [])
        concept_keys = {
            (item.get("phrase"), item.get("reason_code"))
            for item in clarification.get("concepts", [])
            if isinstance(item, dict)
        }
        changed = False
        for analysis in updated.get("analyses", []):
            if analysis.get("id") not in target_ids:
                continue
            unresolved = list(analysis.get("unresolved_concepts") or [])
            if concept_keys:
                resolved = [
                    item
                    for item in unresolved
                    if (item.get("phrase"), item.get("reason_code")) in concept_keys
                ]
                remaining = [
                    item
                    for item in unresolved
                    if (item.get("phrase"), item.get("reason_code")) not in concept_keys
                ]
            elif unresolved:
                resolved, remaining = unresolved[:1], unresolved[1:]
            else:
                resolved, remaining = [], []
            if not resolved:
                continue

            filter_item = next(
                (
                    item
                    for item in analysis.get("filters", [])
                    if item.get("dimension") == dimension
                    and item.get("operator") == "in"
                ),
                None,
            )
            if filter_item is None:
                analysis.setdefault("filters", []).append(
                    {"dimension": dimension, "operator": "in", "values": [value]}
                )
            elif value not in filter_item.get("values", []):
                filter_item["values"].append(value)
            analysis["unresolved_concepts"] = remaining
            changed = True

        if not changed:
            continue

        refreshed_clarifications = []
        for item in updated.get("clarifications", []):
            ids = set(item.get("analysis_ids") or [])
            still_unresolved = [
                analysis
                for analysis in updated.get("analyses", [])
                if analysis.get("id") in ids and analysis.get("unresolved_concepts")
            ]
            if not still_unresolved:
                continue
            item["concepts"] = [
                concept
                for analysis in still_unresolved
                for concept in analysis.get("unresolved_concepts", [])
            ]
            refreshed_clarifications.append(item)
        updated["clarifications"] = refreshed_clarifications
        has_unresolved = any(
            analysis.get("unresolved_concepts") for analysis in updated.get("analyses", [])
        )
        updated["status"] = "clarification_needed" if has_unresolved else "ready"
        try:
            return validate_structured_plan(updated, catalog)
        except StructuredPlanError:
            return None
    return None


def _analysis_content_key(analysis: dict) -> str:
    import json

    return json.dumps(
        {key: value for key, value in analysis.items() if key != "id"},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def response_to_engine_plans(
    response: dict,
    registry,
    settings,
    language: str,
) -> tuple[list[dict], list[dict]]:
    """Translate semantic planner IDs and validate all analyses without querying data."""
    prepared = []
    unsupported = []

    def metric_id(public_id: str) -> str:
        return METRIC_TO_REGISTRY.get(public_id, public_id)

    def dimension_id(public_id: str) -> str:
        return DIMENSION_TO_REGISTRY.get(public_id, public_id)

    mapped_registry_metrics = set(METRIC_TO_REGISTRY.values())
    allowed_metrics = set(METRIC_TO_REGISTRY) | (
        set(registry.metrics) - mapped_registry_metrics
    )
    mapped_registry_dimensions = set(DIMENSION_TO_REGISTRY.values())
    allowed_dimensions = set(DIMENSION_TO_REGISTRY) | (
        set(registry.dimensions) - mapped_registry_dimensions
    )

    for analysis in response["analyses"]:
        metric_ids = [metric_id(metric) for metric in analysis["metrics"]]
        missing_metrics = [
            public_id
            for public_id, registry_id in zip(analysis["metrics"], metric_ids)
            if public_id not in allowed_metrics or registry.metric(registry_id) is None
        ]
        if missing_metrics:
            unsupported.extend(
                {"phrase": metric, "reason_code": "unsupported_metric"}
                for metric in missing_metrics
            )
            continue

        if analysis["include_requested_groups_without_data"]:
            unsupported.append(
                {
                    "phrase": "include_requested_groups_without_data",
                    "reason_code": "unsupported_capability",
                }
            )
            continue

        dimensions = list(analysis["group_by"]) + [
            item["dimension"]
            for item in analysis["filters"]
            if item["operator"] in ("in", "not_in")
        ]
        missing_dimensions = [
            public_id
            for public_id in dimensions
            if public_id not in allowed_dimensions
            or registry.dimension(dimension_id(public_id)) is None
        ]
        if missing_dimensions:
            unsupported.extend(
                {
                    "phrase": public_id,
                    "reason_code": "unsupported_dimension",
                }
                for public_id in dict.fromkeys(missing_dimensions)
            )
            continue

        semantic_groups = list(analysis["group_by"])
        if not semantic_groups and analysis["intent"] in (
            "compare",
            "rank",
            "compare_and_rank",
        ):
            compared_filters = [
                item
                for item in analysis["filters"]
                if item["operator"] == "in" and len(item["values"]) > 1
            ]
            if not compared_filters:
                compared_filters = [
                    item
                    for item in analysis["filters"]
                    if item["operator"] == "not_in"
                ]
            if len(compared_filters) == 1:
                semantic_groups = [compared_filters[0]["dimension"]]
        group_by = [dimension_id(item) for item in semantic_groups]
        filters = []
        date_range = DateRange()
        invalid_filter = False
        for item in analysis["filters"]:
            if item["operator"] == "between":
                resolved_dimension = dimension_id(item["dimension"])
                dimension = registry.dimension(resolved_dimension)
                if (
                    item["dimension"] not in allowed_dimensions
                    or dimension is None
                    or dimension.kind != "date"
                ):
                    unsupported.append(
                        {
                            "phrase": item["dimension"],
                            "reason_code": "unsupported_dimension",
                        }
                    )
                    invalid_filter = True
                    continue
                if resolved_dimension in ("date", "service_date"):
                    date_range = DateRange(start=item["start"], end=item["end"])
                else:
                    filters.extend(
                        [
                            Filter(field=resolved_dimension, op="gte", value=item["start"]),
                            Filter(field=resolved_dimension, op="lte", value=item["end"]),
                        ]
                    )
            else:
                values = list(item["values"])
                resolved_dimension = dimension_id(item["dimension"])
                dimension = registry.dimension(resolved_dimension)
                if dimension is None or dimension.kind != "categorical":
                    unsupported.append(
                        {
                            "phrase": item["dimension"],
                            "reason_code": "unsupported_dimension",
                        }
                    )
                    invalid_filter = True
                    continue
                if item["operator"] == "not_in":
                    filters.append(
                        Filter(field=resolved_dimension, op="not_in", value=values)
                    )
                else:
                    filters.append(
                        Filter(
                            field=resolved_dimension,
                            op="eq" if len(values) == 1 else "in",
                            value=values[0] if len(values) == 1 else values,
                        )
                    )

        if invalid_filter:
            continue

        if analysis["intent"] in ("compare", "rank", "compare_and_rank") and not group_by:
            unsupported.append(
                {
                    "phrase": analysis["id"],
                    "reason_code": "unsupported_capability",
                }
            )
            continue

        sort = analysis["sort"]
        query_plan = QueryPlan(
            intent="BREAKDOWN" if group_by else "KPI_SUMMARY",
            metrics=metric_ids,
            dimension=group_by[-1] if group_by else None,
            group_by=group_by,
            top_n=analysis.get("top_n"),
            rank_scope=[
                dimension_id(item)
                for item in analysis.get("rank_scope", [])
            ],
            filters=filters,
            date_range=date_range,
            order=sort["direction"] if sort else "desc",
            sort_metric=metric_id(sort["metric"]) if sort else None,
            comparison=(
                Comparison(mode=analysis["comparison"])
                if analysis.get("comparison")
                else None
            ),
            language=language,
        )
        try:
            validated = registry.validate_plan(query_plan, settings=settings)
        except PlanValidationError:
            unsupported.append(
                {
                    "phrase": analysis["id"],
                    "reason_code": "unsupported_capability",
                }
            )
            continue
        if not validated.runnable:
            if validated.unsupported:
                unsupported.extend(
                    {
                        "phrase": metric_id,
                        "reason_code": "unsupported_metric",
                    }
                    for metric_id in validated.unsupported
                )
            else:
                unsupported.append(
                    {
                        "phrase": analysis["id"],
                        "reason_code": "unsupported_capability",
                    }
                )
            continue
        prepared.append(
            {
                "analysis": analysis,
                "query_plan": query_plan,
                "validated": validated,
            }
        )
    return prepared, unsupported


def legacy_plan_to_response(plan: dict) -> dict | None:
    """Adapt local deterministic fallback output; providers use only v1 directly."""
    if not isinstance(plan, dict) or not isinstance(plan.get("metrics"), list):
        return None
    reverse_metrics = {value: key for key, value in METRIC_TO_REGISTRY.items()}
    reverse_dimensions = {value: key for key, value in DIMENSION_TO_REGISTRY.items()}
    metrics = []
    unsupported_items = []
    for metric in plan["metrics"]:
        public_metric = reverse_metrics.get(metric, metric if isinstance(metric, str) else None)
        if public_metric is None:
            unsupported_items.append(
                {"phrase": str(metric), "reason_code": "unsupported_metric"}
            )
        elif public_metric not in metrics:
            metrics.append(public_metric)
    if not metrics and not unsupported_items:
        question = (plan.get("clarifications") or ["ما المقياس الذي تريد تحليله؟"])[0]
        return {
            "schema_version": "1.0",
            "status": "clarification_needed",
            "analyses": [],
            "clarifications": [{"analysis_ids": [], "question": str(question)}],
            "unsupported_items": [],
        }

    dimension = plan.get("dimension")
    group_by = []
    if dimension:
        if dimension in reverse_dimensions:
            group_by = [reverse_dimensions[dimension]]
        else:
            group_by = [dimension] if isinstance(dimension, str) else []
            if not group_by:
                unsupported_items.append(
                    {"phrase": str(dimension), "reason_code": "unsupported_dimension"}
                )
    intent = "aggregate"
    legacy_intent = plan.get("intent")
    if legacy_intent == "COMPARISON":
        intent = "compare"
    elif legacy_intent == "TREND":
        unsupported_items.append(
            {"phrase": "trend", "reason_code": "unsupported_operation"}
        )
    if plan.get("comparison"):
        unsupported_items.append(
            {"phrase": "period comparison", "reason_code": "unsupported_operation"}
        )

    filters = []
    for item in plan.get("filters", []):
        if not isinstance(item, dict):
            continue
        internal = item.get("field")
        public = reverse_dimensions.get(internal)
        operator = item.get("op")
        value = item.get("value")
        values = value if isinstance(value, list) else [value]
        if not public:
            unsupported_items.append(
                {"phrase": str(internal), "reason_code": "unsupported_dimension"}
            )
        elif operator not in ("eq", "in"):
            unsupported_items.append(
                {"phrase": str(internal), "reason_code": "unsupported_capability"}
            )
        elif all(isinstance(value, str) for value in values):
            filters.append({"dimension": public, "operator": "in", "values": values})
        else:
            unsupported_items.append(
                {"phrase": str(internal), "reason_code": "unsupported_capability"}
            )
    date_range = plan.get("date_range") or {}
    start, end = date_range.get("start"), date_range.get("end")
    if (not start or not end) and date_range.get("preset"):
        from intelligence.registry import resolve_preset

        start, end = resolve_preset(date_range.get("preset"))
    if start and end:
        start, end = str(start), str(end)
        if len(start) == 7:
            start += "-01"
        if len(end) == 7:
            from intelligence.registry import parse_date

            end = parse_date(end, end=True)
        filters.append(
            {
                "dimension": "task_date",
                "operator": "between",
                "start": start,
                "end": end,
            }
        )
    analysis = {
        "id": "A1",
        "intent": intent,
        "metrics": metrics,
        "group_by": group_by,
        "filters": filters,
        "sort": None,
        "include_requested_groups_without_data": False,
        "unresolved_concepts": [],
    }
    return {
        "schema_version": "1.0",
        "status": "unsupported" if unsupported_items else "ready",
        "analyses": [analysis],
        "clarifications": [],
        "unsupported_items": unsupported_items,
    }


__all__ = [
    "Analysis",
    "CategoricalFilter",
    "Clarification",
    "DateFilter",
    "GROQ_PLAN_SCHEMA",
    "QueryPlannerResponse",
    "Sort",
    "StructuredPlanError",
    "StructuredQueryPlan",
    "UnsupportedItem",
    "UnresolvedConcept",
    "DIMENSION_TO_REGISTRY",
    "METRIC_TO_REGISTRY",
    "latest_current_plan",
    "load_system_prompt",
    "public_catalog",
    "preserve_unchanged_analysis_ids",
    "response_to_engine_plans",
    "strict_json_schema",
    "legacy_plan_to_response",
    "validate_query_planner_response",
    "validate_structured_plan",
]
