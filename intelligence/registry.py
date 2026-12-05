"""Approved metadata registry + plan validation.

This module is the security boundary between language and SQL. A plan may only
mention metric ids, dimension ids and filter fields that exist in the registry;
anything else is rejected with a status (never silently dropped), so an
unsupported question produces an honest answer instead of a wrong one.
"""

from __future__ import annotations

import re
import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from intelligence.errors import PlanValidationError
from intelligence.models import (
    FILTER_OPS,
    Dataset,
    DateRange,
    DimensionDef,
    Filter,
    MetricDef,
    QueryPlan,
    Relationship,
)
from intelligence.status import Status

# SQL aggregations the builder can emit. ``RAW`` is not an aggregation: it marks
# a metric whose statistic (median, variance, correlation…) is computed exactly
# by the engine over raw values, never approximated in SQL.
VALID_AGGS = frozenset({"COUNT", "COUNT_DISTINCT", "SUM", "AVG", "MIN", "MAX", "RAW"})

# Deterministic derived operations. Every one is implemented in
# ``intelligence.statistics`` or in the analytics engine; nothing here is
# advertised before it can be computed.
VALID_OPERATIONS = frozenset(
    {
        "median",
        "variance",
        "stdev",
        "percentile",
        "correlation",
        "share",
        "cumulative",
        "growth",
        "outlier",
        "conditional",
    }
)

# Operations that need the individual values, not a SQL aggregate.
VALUE_OPERATIONS = frozenset({"median", "variance", "stdev", "percentile", "correlation"})

# Operations applied to an already-grouped aggregate.
POST_OPERATIONS = frozenset({"share", "cumulative", "growth", "outlier"})

CONDITION_OPS = frozenset({"gt", "gte", "lt", "lte", "eq"})

# Presets the deterministic layer can resolve without an LLM. Keeping them here
# (not in the prompt) means the same window is used for prompt and fallback.
PRESETS = (
    "today",
    "yesterday",
    "last_7_days",
    "this_month",
    "last_month",
    "this_year",
    "last_year",
    "last_30_days",
)


@dataclass
class ValidatedPlan:
    """A plan whose identifiers are resolved, or the reason it cannot run."""

    plan: QueryPlan
    status: Status = Status.SUCCESS
    message: str = ""
    dataset: str | None = None
    metrics: list[MetricDef] = field(default_factory=list)
    dimensions: list[DimensionDef] = field(default_factory=list)
    metric_by_dataset: dict[str, list[MetricDef]] = field(default_factory=dict)
    dimension_def: DimensionDef | None = None
    group_by_defs: list[DimensionDef] = field(default_factory=list)
    filters_resolved: list[tuple[DimensionDef, str, object]] = field(default_factory=list)
    date_range: DateRange = field(default_factory=DateRange)
    unsupported: list[str] = field(default_factory=list)
    clarifications: list[str] = field(default_factory=list)

    @property
    def runnable(self) -> bool:
        return self.status in (Status.SUCCESS,) and bool(self.metric_by_dataset)


class MetadataRegistry:
    """Immutable snapshot of what the Owner has approved for this installation."""

    def __init__(
        self,
        *,
        datasets: list[Dataset],
        dimensions: list[DimensionDef],
        metrics: list[MetricDef],
        relationships: list[Relationship] | None = None,
        terminology: dict[str, str] | None = None,
        hints: dict[str, tuple[str, ...]] | None = None,
        dimension_hints: dict[str, tuple[str, ...]] | None = None,
        filter_aliases: dict[str, dict[str, str]] | None = None,
        live_approved: list[str] | None = None,
    ):
        self.datasets = {d.id: d for d in datasets}
        self.dimensions = {d.id: d for d in dimensions}
        self.metrics = {m.id: m for m in metrics}
        self.relationships = list(relationships or [])
        self.terminology = dict(terminology or {})
        # Arabic synonym hints used by the deterministic fallback interpreter.
        self.hints = {k: tuple(v) for k, v in (hints or {}).items()}
        self.dimension_hints = {k: tuple(v) for k, v in (dimension_hints or {}).items()}
        # Cross-dataset filter concepts: concept dimension id -> {dataset: dimension id}.
        # A dashboard filter on "branch" must reach the services dataset through its
        # own branch dimension instead of silently filtering on a missing column.
        self.filter_aliases = {k: dict(v) for k, v in (filter_aliases or {}).items()}
        # ``schema.table`` names the Owner has approved for direct live reads.
        # A live dataset that is not listed here is treated as unavailable, so a
        # mapping edit alone can never open access to an operational table.
        self.live_approved = set(live_approved or ())
        self._validate_metadata()
        catalog_material = json.dumps(
            {
                "datasets": [
                    (item.id, item.table, sorted(item.columns.items()))
                    for item in self.datasets.values()
                ],
                "metrics": [
                    (item.id, item.dataset, item.agg, item.column)
                    for item in self.metrics.values()
                ],
                "dimensions": [
                    (item.id, item.dataset, item.column, item.kind)
                    for item in self.dimensions.values()
                ],
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        self.catalog_version = hashlib.sha256(catalog_material.encode("utf-8")).hexdigest()[:16]

    # ── integrity of the metadata itself ──
    def _validate_metadata(self) -> None:
        for metric in self.metrics.values():
            if metric.agg.upper() not in VALID_AGGS:
                raise PlanValidationError(f"metric '{metric.id}' uses an unapproved aggregation")
            if metric.dataset not in self.datasets:
                raise PlanValidationError(f"metric '{metric.id}' targets unknown dataset '{metric.dataset}'")
            if metric.agg.upper() != "COUNT" and not metric.column:
                raise PlanValidationError(f"metric '{metric.id}' needs a column")
            if metric.operation:
                if metric.operation not in VALID_OPERATIONS:
                    raise PlanValidationError(f"metric '{metric.id}' uses an unapproved operation")
                if metric.operation in VALUE_OPERATIONS and metric.agg.upper() != "RAW":
                    raise PlanValidationError(f"metric '{metric.id}' must use RAW for {metric.operation}")
                if metric.operation in POST_OPERATIONS and not metric.column:
                    raise PlanValidationError(f"metric '{metric.id}' needs a column for {metric.operation}")
                if metric.operation == "percentile" and metric.percentile is None:
                    raise PlanValidationError(f"metric '{metric.id}' needs a percentile")
                if metric.operation == "correlation" and not metric.pair_column:
                    raise PlanValidationError(f"metric '{metric.id}' needs a pair column")
                if metric.operation == "conditional":
                    if metric.condition_op not in CONDITION_OPS or not metric.condition_column:
                        raise PlanValidationError(
                            f"metric '{metric.id}' needs a valid condition for a conditional aggregate"
                        )
            elif metric.agg.upper() == "RAW":
                raise PlanValidationError(f"metric '{metric.id}' uses RAW without an operation")
        for dim in self.dimensions.values():
            if dim.dataset not in self.datasets:
                raise PlanValidationError(f"dimension '{dim.id}' targets unknown dataset '{dim.dataset}'")
            dataset = self.datasets[dim.dataset]
            if dim.column not in dataset.columns and dim.column not in set(dataset.columns.values()):
                raise PlanValidationError(
                    f"dimension '{dim.id}' reads unknown column '{dim.column}'"
                )
            if dim.json_key and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", dim.json_key):
                raise PlanValidationError(f"dimension '{dim.id}' has an unsafe field key")
        for metric in self.metrics.values():
            if metric.json_key and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", metric.json_key):
                raise PlanValidationError(f"metric '{metric.id}' has an unsafe field key")
        for rel in self.relationships:
            if rel.left_dataset not in self.datasets or rel.right_dataset not in self.datasets:
                raise PlanValidationError(f"relationship '{rel.id}' references an unknown dataset")

    # ── lookups ──
    def dataset(self, dataset_id: str) -> Dataset | None:
        return self.datasets.get(dataset_id)

    def metric(self, metric_id: str) -> MetricDef | None:
        return self.metrics.get(metric_id)

    def dimension(self, dimension_id: str) -> DimensionDef | None:
        return self.dimensions.get(dimension_id)

    def dimensions_for(self, dataset_id: str) -> list[DimensionDef]:
        return [d for d in self.dimensions.values() if d.dataset == dataset_id]

    def metrics_for(self, dataset_id: str) -> list[MetricDef]:
        return [m for m in self.metrics.values() if m.dataset == dataset_id]

    def has_live_datasets(self) -> bool:
        return any(dataset.is_live for dataset in self.datasets.values())

    def live_dataset_allowed(self, dataset: Dataset) -> bool:
        """Strategy A gate: only explicitly approved objects may be read live."""
        return dataset.is_live and dataset.table in self.live_approved

    def dimension_for(self, dataset_id: str | None, dimension_id: str) -> DimensionDef | None:
        """Resolve a dimension for a specific dataset, following filter aliases."""
        base = self.dimensions.get(dimension_id)
        if base is None:
            return None
        if dataset_id is None or base.dataset == dataset_id:
            return base
        alias_id = (self.filter_aliases.get(dimension_id) or {}).get(dataset_id)
        return self.dimensions.get(alias_id) if alias_id else None

    def default_metrics(self) -> list[str]:
        """Metrics shown when a plan names none (dashboard order is host-defined)."""
        return [m.id for m in self.metrics.values()][:5]

    # ── LLM-facing catalog ──
    def catalog(self, language: str = "ar") -> dict:
        """Descriptive metadata only — no table names, no credentials, no SQL."""
        label = "ar" if language != "en" else "en"
        return {
            "catalog_version": self.catalog_version,
            "metrics": [
                {
                    "id": m.id,
                    "label": m.label_ar if label == "ar" else m.label_en,
                    "unit": m.unit,
                    "dataset": m.dataset,
                    "mode": self.datasets[m.dataset].mode,
                    "description": m.description,
                    "aggregation": m.agg,
                    "operation": m.operation,
                    "queryable": True,
                }
                for m in self.metrics.values()
            ],
            "dimensions": [
                {
                    "id": d.id,
                    "label": d.label_ar if label == "ar" else d.label_en,
                    "kind": d.kind,
                    "dataset": d.dataset,
                    "description": d.description,
                    "group": d.group,
                    "origin": d.origin,
                    "filter_operations": (
                        ["in"] if d.kind == "categorical"
                        else ["between"] if d.kind == "date"
                        else []
                    ),
                }
                for d in self.dimensions.values()
            ],
            "date_presets": list(PRESETS),
            "terminology": self.terminology,
            "synonym_hints": {k: list(v) for k, v in self.hints.items()},
            "dimension_hints": {k: list(v) for k, v in self.dimension_hints.items()},
            "intents": ["KPI_SUMMARY", "BREAKDOWN", "TREND", "COMPARISON", "DRILLDOWN", "DATA_QUALITY"],
            "examples": [
                "How many tasks were conducted last month?",
                "قارن الفروع بعدد الأنشطة",
                "ما توزيع أعداد الخدمات حسب التصنيف؟",
                "أظهر التطور الشهري لعدد المهام",
                "كم مستفيدًا غير مباشرًا هذا العام؟",
            ],
        }

    # ── plan validation ──
    def validate_plan(self, plan: QueryPlan, *, settings=None) -> ValidatedPlan:
        max_metrics = getattr(settings, "max_metrics_per_plan", 8)
        max_filters = getattr(settings, "max_filters_per_plan", 12)

        result = ValidatedPlan(plan=plan)

        if len(plan.metrics) > max_metrics:
            raise PlanValidationError("too many metrics requested")
        if len(plan.filters) > max_filters:
            raise PlanValidationError("too many filters requested")
        group_ids = plan.group_by or ([plan.dimension] if plan.dimension else [])
        if len(group_ids) > 8 or len(set(group_ids)) != len(group_ids):
            raise PlanValidationError("grouping dimensions must be unique and bounded")
        if plan.dimension and group_ids and plan.dimension != group_ids[-1]:
            raise PlanValidationError("dimension must match the final grouping level")
        if plan.top_n is not None:
            if type(plan.top_n) is not int or not 1 <= plan.top_n <= 1000:
                raise PlanValidationError("top_n must be between 1 and 1000")
            if not group_ids:
                raise PlanValidationError("top_n requires at least one grouping dimension")
            if (
                len(plan.rank_scope) >= len(group_ids)
                or group_ids[: len(plan.rank_scope)] != plan.rank_scope
            ):
                raise PlanValidationError("rank_scope must be a prefix of parent grouping dimensions")
        elif plan.rank_scope:
            raise PlanValidationError("rank_scope requires top_n")
        if plan.sort_metric and plan.sort_metric not in plan.metrics:
            raise PlanValidationError("sort metric must be included in the requested metrics")
        if plan.intent not in ("KPI_SUMMARY", "BREAKDOWN", "TREND", "COMPARISON", "DRILLDOWN", "CATALOG", "DATA_QUALITY"):
            raise PlanValidationError("unknown intent")

        # 1. metrics
        requested = list(plan.metrics) or ([] if plan.intent in ("CATALOG", "DATA_QUALITY") else self.default_metrics())
        resolved: list[MetricDef] = []
        for metric_id in requested:
            metric = self.metrics.get(metric_id)
            if metric is None:
                result.unsupported.append(metric_id)
            else:
                resolved.append(metric)

        if result.unsupported:
            result.status = Status.UNSUPPORTED_METRIC
            known = ", ".join(sorted(self.metrics)[:12])
            result.message = (
                f"المقياس غير معتمد: {', '.join(result.unsupported)}. المقاييس المتاحة: {known}"
                if plan.language != "en"
                else f"Unsupported metric: {', '.join(result.unsupported)}. Available: {known}"
            )
            return result

        if not resolved and plan.intent not in ("CATALOG", "DATA_QUALITY"):
            result.status = Status.INSUFFICIENT_DATA
            result.message = "لا توجد مقاييس معتمدة لحساب هذا الطلب." if plan.language != "en" else "No approved metrics for this request."
            return result

        result.metrics = resolved
        by_dataset: dict[str, list[MetricDef]] = {}
        for metric in resolved:
            by_dataset.setdefault(metric.dataset, []).append(metric)
        result.metric_by_dataset = by_dataset

        # 1b. live vs snapshot — never combined into one figure.
        # A live operational table and an immutable snapshot are different points
        # in time; adding them would produce a number that cannot be reproduced.
        modes = {self.datasets[metric.dataset].mode for metric in resolved}
        if len(modes) > 1:
            result.status = Status.DATA_CONFLICT
            result.message = (
                "لا يمكن الجمع بين بيانات تشغيلية حيّة ونسخة بيانات منشورة في رقم واحد؛ اطلب كل مصدر على حدة."
                if plan.language != "en"
                else "Live operational data and a published snapshot cannot be combined in one figure; ask for one source at a time."
            )
            return result
        if "live" in modes:
            blocked = sorted(
                m.dataset for m in resolved if not self.live_dataset_allowed(self.datasets[m.dataset])
            )
            if blocked:
                result.status = Status.UNSUPPORTED_METRIC
                result.message = (
                    "القراءة المباشرة غير معتمدة لهذا المصدر: " + ", ".join(blocked)
                    if plan.language != "en"
                    else "Direct reads are not approved for: " + ", ".join(blocked)
                )
                return result

        # 2. dataset constraint (explicit or implied)
        if len(by_dataset) > 1 and plan.dimension:
            result.status = Status.AMBIGUOUS_REQUEST
            result.message = (
                "لا يمكن تجميع مقاييس من أكثر من مصدر بيانات في نفس التقسيم؛ حدد المصدر."
                if plan.language != "en"
                else "Metrics from multiple datasets cannot share one breakdown; specify a dataset."
            )
            return result

        if plan.dataset:
            if plan.dataset not in self.datasets:
                raise PlanValidationError("unknown dataset")
            if plan.dataset not in by_dataset:
                result.status = Status.INSUFFICIENT_DATA
                result.message = (
                    "المقاييس المطلوبة لا تنتمي لمصدر البيانات المحدد."
                    if plan.language != "en"
                    else "The requested metrics do not belong to the selected dataset."
                )
                return result
            result.dataset = plan.dataset
        else:
            # Deterministic choice: the dataset of the first resolved metric.
            result.dataset = resolved[0].dataset if resolved else None

        # 3. grouping levels
        if plan.intent == "TREND" and not group_ids:
            inferred = self._infer_month_dimension(result.dataset)
            group_ids = [inferred] if inferred else []
        resolved_groups: list[DimensionDef] = []
        for dimension_id in group_ids:
            dim = self.dimensions.get(dimension_id)
            if dim is None:
                result.status = Status.AMBIGUOUS_REQUEST
                valid = ", ".join(sorted(self.dimensions)[:12])
                result.message = (
                    f"التقسيم المطلوب غير معروف: {dimension_id}. التقسيمات المتاحة: {valid}"
                    if plan.language != "en"
                    else f"Unknown breakdown '{dimension_id}'. Available: {valid}"
                )
                result.clarifications.append(result.message)
                return result
            if result.dataset and not self._can_join_dimension(result.dataset, dim.dataset):
                result.status = Status.AMBIGUOUS_REQUEST
                result.message = (
                    "التقسيم المطلوب لا ينتمي لنفس مصدر البيانات الخاص بالمقاييس."
                    if plan.language != "en"
                    else "The breakdown dimension does not belong to the metrics' dataset."
                )
                return result
            resolved_groups.append(dim)
        result.group_by_defs = resolved_groups
        result.dimensions = resolved_groups
        result.dimension_def = resolved_groups[-1] if resolved_groups else None

        # 4. filters
        for raw_filter in plan.filters:
            dim = self.dimensions.get(raw_filter.field)
            if dim is None:
                result.status = Status.AMBIGUOUS_REQUEST
                result.message = (
                    f"حقل التصفية غير معروف: {raw_filter.field}"
                    if plan.language != "en"
                    else f"Unknown filter field: {raw_filter.field}"
                )
                result.clarifications.append(result.message)
                return result
            if result.dataset and self.dimension_for(result.dataset, dim.id) is None:
                if not self._can_join_dimension(result.dataset, dim.dataset):
                    result.status = Status.AMBIGUOUS_REQUEST
                    result.message = (
                        f"حقل التصفية {raw_filter.field} لا ينتمي لمصدر البيانات المطلوب."
                        if plan.language != "en"
                        else f"Filter field {raw_filter.field} does not belong to the requested dataset."
                    )
                    return result
            op = (raw_filter.op or "eq").lower()
            if op not in FILTER_OPS:
                raise PlanValidationError("unsupported filter operator")
            value = _clean_filter_value(raw_filter.value, op)
            # Keep the requested dimension; the builder remaps per dataset.
            result.filters_resolved.append((dim, op, value))

        # 5. date window
        result.date_range = resolve_date_range(plan.date_range, timezone_name=getattr(settings, "timezone", "Africa/Cairo"))
        if result.date_range.start and result.date_range.end:
            if result.date_range.start > result.date_range.end:
                result.status = Status.AMBIGUOUS_REQUEST
                result.message = (
                    "بداية الفترة بعد نهايتها؛ حدد الفترة بشكل صحيح."
                    if plan.language != "en"
                    else "The date window starts after it ends."
                )
                return result

        result.status = Status.SUCCESS
        return result

    def _infer_month_dimension(self, dataset_id: str | None) -> str | None:
        for dim in self.dimensions.values():
            if dim.dataset == dataset_id and dim.kind == "month":
                return dim.id
        for dim in self.dimensions.values():
            if dim.dataset == dataset_id and dim.kind == "date":
                return dim.id
        return None

    def _can_join_dimension(self, source_dataset: str, target_dataset: str) -> bool:
        if source_dataset == target_dataset:
            return True
        return any(
            relationship.left_dataset == source_dataset
            and relationship.right_dataset == target_dataset
            and relationship.cardinality in ("many_to_one", "one_to_one")
            and relationship.join_type in ("INNER", "LEFT")
            for relationship in self.relationships
        )


def _clean_filter_value(value, op: str):
    """Bounds + type hygiene for values that will be bound as parameters."""
    if op in ("is_null", "not_null"):
        return None
    if op in ("in", "not_in"):
        if not isinstance(value, (list, tuple, set)):
            value = [value]
        cleaned = []
        for item in list(value)[:200]:
            if item is None:
                continue
            text = str(item).strip()
            if len(text) > 200:
                raise PlanValidationError("filter value too long")
            cleaned.append(text)
        if not cleaned:
            raise PlanValidationError("empty list filter")
        return cleaned
    if isinstance(value, (list, tuple, dict)):
        raise PlanValidationError("scalar operator received a structured value")
    if value is None:
        raise PlanValidationError("filter value is required")
    text = str(value).strip()
    if len(text) > 200:
        raise PlanValidationError("filter value too long")
    return text


# ─────────────────────────────── dates ───────────────────────────────
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
_YEAR_RE = re.compile(r"^\d{4}$")


def parse_date(value: str | None, *, end: bool = False) -> str | None:
    """Accept ISO date, YYYY-MM or YYYY and normalize to an inclusive ISO date."""
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if _DATE_RE.match(text):
        try:
            datetime.strptime(text, "%Y-%m-%d")
        except ValueError:
            raise PlanValidationError("invalid calendar date")
        return text
    if _MONTH_RE.match(text):
        year, month = int(text[:4]), int(text[5:7])
        if not 1 <= month <= 12:
            raise PlanValidationError("invalid month")
        if end:
            day = 31
            while day > 28:
                try:
                    return date(year, month, day).isoformat()
                except ValueError:
                    day -= 1
            return None
        return date(year, month, 1).isoformat()
    if _YEAR_RE.match(text):
        year = int(text)
        if not 1900 <= year <= 2200:
            raise PlanValidationError("invalid year")
        return date(year, 12, 31).isoformat() if end else date(year, 1, 1).isoformat()
    raise PlanValidationError("unparseable date")


def resolve_preset(preset: str | None, today: date | None = None) -> tuple[str | None, str | None]:
    if not preset:
        return (None, None)
    today = today or date.today()
    key = preset.strip().lower()
    if key == "today":
        return (today.isoformat(), today.isoformat())
    if key == "yesterday":
        y = today - timedelta(days=1)
        return (y.isoformat(), y.isoformat())
    if key in ("last_7_days",):
        return ((today - timedelta(days=6)).isoformat(), today.isoformat())
    if key in ("last_30_days",):
        return ((today - timedelta(days=29)).isoformat(), today.isoformat())
    if key == "this_month":
        return (date(today.year, today.month, 1).isoformat(), today.isoformat())
    if key == "last_month":
        first_this = date(today.year, today.month, 1)
        last_prev = first_this - timedelta(days=1)
        return (date(last_prev.year, last_prev.month, 1).isoformat(), last_prev.isoformat())
    if key == "this_year":
        return (date(today.year, 1, 1).isoformat(), today.isoformat())
    if key == "last_year":
        return (date(today.year - 1, 1, 1).isoformat(), date(today.year - 1, 12, 31).isoformat())
    return (None, None)


def resolve_date_range(date_range: DateRange, *, timezone_name: str = "Africa/Cairo") -> DateRange:
    start = parse_date(date_range.start, end=False)
    end = parse_date(date_range.end, end=True)
    if (start is None or end is None) and date_range.preset:
        p_start, p_end = resolve_preset(date_range.preset)
        start = start or p_start
        end = end or p_end
    return DateRange(start=start, end=end, preset=date_range.preset, raw=date_range.raw)
