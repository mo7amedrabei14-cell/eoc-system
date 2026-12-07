"""Core data models shared by every adapter and host integration.

These are intentionally plain dataclasses over dictionaries so that (a) the
plan contract, (b) the API payloads and (c) the stored JSON are the same shape.
Every field that reaches SQL is validated against :mod:`intelligence.registry`
first; nothing here executes anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date
from typing import Any, Iterable

from intelligence.status import Status


# ─────────────────────────────── metadata ────────────────────────────────
@dataclass(frozen=True)
class DimensionDef:
    """A queryable attribute of a logical dataset."""

    id: str
    label_ar: str
    label_en: str
    dataset: str
    column: str
    kind: str = "categorical"  # categorical | date | month | numeric
    description: str = ""
    group: str = ""
    # A field discovered in the source schema rather than declared in the host
    # mapping reads its value out of a JSON object column: ``column`` names the
    # object column and ``json_key`` names the verified key inside it.
    json_key: str = ""
    origin: str = "mapping"  # mapping | source_schema

    def labels(self) -> dict:
        return {"ar": self.label_ar, "en": self.label_en}


@dataclass(frozen=True)
class MetricDef:
    """An approved way to aggregate one dataset.

    ``agg`` is one of COUNT, COUNT_DISTINCT, SUM, AVG, MIN, MAX. The registry
    rejects anything else, so a metric can never smuggle in raw SQL.
    """

    id: str
    label_ar: str
    label_en: str
    dataset: str
    agg: str
    column: str = "*"
    unit: str = "count"
    description: str = ""
    # Columns that must be present for the metric to be meaningful. Enforced as
    # an allowlisted ``IS NOT NULL`` guard, not as an interpolated value.
    requires_non_null: Iterable[str] = field(default_factory=tuple)
    # A deterministic derived operation computed by the engine, never by SQL
    # text from a model. Empty means a plain aggregation.
    operation: str = ""
    percentile: float | None = None
    # Second column for a pairwise statistic (correlation).
    pair_column: str = ""
    # Value predicate for a conditional aggregate.
    condition_column: str = ""
    condition_op: str = ""
    condition_value: Any = None
    json_key: str = ""

    def labels(self) -> dict:
        return {"ar": self.label_ar, "en": self.label_en}


@dataclass(frozen=True)
class Dataset:
    """A logical dataset mapped to a physical table in the host database."""

    id: str
    label_ar: str
    label_en: str
    table: str
    key_column: str
    # canonical column name -> physical column name (identical by default)
    columns: dict[str, str] = field(default_factory=dict)
    # "snapshot": rows materialised inside the intelligence namespace and tied to
    #             one published snapshot (reproducible, the default).
    # "live":     rows read directly from an Owner-approved operational table or
    #             view (Strategy A). Queries run in a read-only transaction and
    #             are never scoped to a snapshot, because the source is moving.
    mode: str = "snapshot"
    snapshot_column: str = "snapshot_id"

    def physical(self, canonical: str) -> str:
        return self.columns.get(canonical, canonical)

    @property
    def is_live(self) -> bool:
        return self.mode == "live"


@dataclass(frozen=True)
class Relationship:
    """An Owner-approved join. Never inferred from naming similarity."""

    id: str
    left_dataset: str
    right_dataset: str
    left_column: str
    right_column: str
    cardinality: str = "one_to_many"  # one_to_one | one_to_many | many_to_one
    join_type: str = "LEFT"
    validated: bool = True
    explanation: str = ""

    def to_row(self) -> dict:
        return asdict(self)


# ─────────────────────────────── request shapes ───────────────────────────────
FILTER_OPS = ("eq", "ne", "in", "not_in", "gte", "lte", "contains", "is_null", "not_null")

INTENTS = (
    "KPI_SUMMARY",
    "BREAKDOWN",
    "TREND",
    "COMPARISON",
    "DRILLDOWN",
    "CATALOG",
    "DATA_QUALITY",
)


@dataclass
class Filter:
    field: str
    op: str = "eq"
    value: Any = None

    def to_dict(self) -> dict:
        return {"field": self.field, "op": self.op, "value": self.value}


@dataclass
class DateRange:
    """Inclusive date window. ``preset`` is kept for display only."""

    start: str | None = None
    end: str | None = None
    preset: str | None = None
    raw: str | None = None

    def is_empty(self) -> bool:
        return not self.start and not self.end

    def to_dict(self) -> dict:
        return {"start": self.start, "end": self.end, "preset": self.preset, "raw": self.raw}


@dataclass
class Comparison:
    """Compare the active window with a previous period or calendar year."""

    mode: str = "previous_period"  # previous_period | previous_year

    def to_dict(self) -> dict:
        return {"mode": self.mode}


@dataclass
class QueryPlan:
    """The only thing the analyzer is allowed to produce.

    A plan names metric ids, dimension ids and filter fields — never SQL, never
    table names. Validation resolves every identifier against the registry.
    """

    intent: str = "KPI_SUMMARY"
    metrics: list[str] = field(default_factory=list)
    dimension: str | None = None
    group_by: list[str] = field(default_factory=list)
    top_n: int | None = None
    rank_scope: list[str] = field(default_factory=list)
    filters: list[Filter] = field(default_factory=list)
    date_range: DateRange = field(default_factory=DateRange)
    limit: int = 500
    order: str = "desc"  # asc | desc
    comparison: Comparison | None = None
    sort_metric: str | None = None
    dataset: str | None = None
    language: str = "ar"
    question: str = ""

    # ── (de)serialization ──
    def to_dict(self) -> dict:
        payload = {
            "intent": self.intent,
            "metrics": list(self.metrics),
            "dimension": self.dimension,
            "group_by": list(self.group_by or ([self.dimension] if self.dimension else [])),
            "filters": [f.to_dict() for f in self.filters],
            "date_range": self.date_range.to_dict(),
            "limit": self.limit,
            "order": self.order,
            "comparison": self.comparison.to_dict() if self.comparison else None,
            "dataset": self.dataset,
            "language": self.language,
            "question": self.question,
        }
        if self.top_n is not None:
            payload["top_n"] = self.top_n
            payload["rank_scope"] = list(self.rank_scope)
        if self.sort_metric:
            payload["sort_metric"] = self.sort_metric
        return payload

    @staticmethod
    def from_dict(payload: dict) -> "QueryPlan":
        """Tolerant parser used on LLM output — shape only, no validation.

        Validation against the registry happens in ``registry.validate_plan``.
        Unknown keys are ignored on purpose so a chattier model cannot break us.
        """
        payload = payload or {}
        filters: list[Filter] = []
        for raw in payload.get("filters") or []:
            if not isinstance(raw, dict):
                continue
            filters.append(
                Filter(
                    field=str(raw.get("field") or "").strip(),
                    op=str(raw.get("op") or "eq").strip().lower(),
                    value=raw.get("value"),
                )
            )
        dr = payload.get("date_range") or {}
        date_range = DateRange(
            start=_opt_str(dr.get("start")),
            end=_opt_str(dr.get("end")),
            preset=_opt_str(dr.get("preset")),
            raw=_opt_str(dr.get("raw")),
        )
        cmp_raw = payload.get("comparison")
        comparison = None
        if isinstance(cmp_raw, dict):
            mode = str(cmp_raw.get("mode") or "previous_period").strip()
            comparison = Comparison(mode=mode if mode in ("previous_period", "previous_year") else "previous_period")

        metrics_raw = payload.get("metrics") or []
        if isinstance(metrics_raw, str):
            metrics_raw = [metrics_raw]

        group_by_raw = payload.get("group_by")
        if isinstance(group_by_raw, str):
            group_by_raw = [group_by_raw]
        if not isinstance(group_by_raw, list):
            group_by_raw = []
        group_by = [str(value).strip() for value in group_by_raw if str(value).strip()]
        dimension = payload.get("dimension")
        if not group_by and dimension:
            group_by = [str(dimension).strip()]
        if group_by:
            dimension = group_by[-1]

        top_n_raw = payload.get("top_n")
        if top_n_raw is not None and (type(top_n_raw) is not int or not 1 <= top_n_raw <= 1000):
            raise ValueError("top_n must be an integer between 1 and 1000")
        rank_scope_raw = payload.get("rank_scope") or []
        if not isinstance(rank_scope_raw, list):
            raise ValueError("rank_scope must be a list")
        rank_scope = [str(value).strip() for value in rank_scope_raw if str(value).strip()]

        try:
            limit = int(payload.get("limit") or 500)
        except (TypeError, ValueError):
            limit = 500

        intent = str(payload.get("intent") or "KPI_SUMMARY").strip().upper()
        if intent not in INTENTS:
            intent = "KPI_SUMMARY"

        order = str(payload.get("order") or "desc").strip().lower()
        return QueryPlan(
            intent=intent,
            metrics=[str(m).strip() for m in metrics_raw if str(m).strip()],
            dimension=(str(dimension).strip() or None) if dimension else None,
            group_by=group_by,
            top_n=top_n_raw,
            rank_scope=rank_scope,
            filters=filters,
            date_range=date_range,
            limit=max(1, min(limit, 5000)),
            order="asc" if order == "asc" else "desc",
            comparison=comparison,
            sort_metric=(str(payload.get("sort_metric")).strip() or None)
            if payload.get("sort_metric")
            else None,
            dataset=(str(payload.get("dataset")).strip() or None) if payload.get("dataset") else None,
            language="en" if str(payload.get("language") or "ar").lower().startswith("en") else "ar",
            question=str(payload.get("question") or ""),
        )


def _opt_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


# ─────────────────────────────── results ───────────────────────────────
@dataclass
class Provenance:
    """Everything needed to reproduce and audit one number."""

    snapshot_id: int | None = None
    snapshot_published_at: str | None = None
    snapshot_age_hours: float | None = None
    # "snapshot" for reproducible published copies, "live" for direct reads of
    # approved operational tables (no snapshot, no staleness clock).
    source_mode: str = "snapshot"
    live_tables: list[str] = field(default_factory=list)
    consistency_note: str = ""
    datasets: list[str] = field(default_factory=list)
    metrics: list[dict] = field(default_factory=list)
    filters_applied: list[dict] = field(default_factory=list)
    date_range: dict = field(default_factory=dict)
    rows_scanned: int = 0
    sql_hash: str = ""
    executed_ms: int = 0
    generated_at: str = ""
    core_version: str = ""
    verification: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ResultEnvelope:
    """Uniform answer shape for dashboard, bot and API clients."""

    status: Status = Status.SUCCESS
    message: str = ""
    value: Any = None
    metrics: dict[str, Any] = field(default_factory=dict)
    rows: list[dict] = field(default_factory=list)
    series: list[dict] = field(default_factory=list)
    comparison: dict | None = None
    plan: dict = field(default_factory=dict)
    provenance: Provenance | None = None
    clarifications: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    visualization: str = "none"  # none | kpi | bar | line | table
    interpretation: str = ""

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "message": self.message,
            "value": self.value,
            "metrics": self.metrics,
            "rows": self.rows,
            "series": self.series,
            "comparison": self.comparison,
            "plan": self.plan,
            "provenance": self.provenance.to_dict() if self.provenance else None,
            "clarifications": list(self.clarifications),
            "warnings": list(self.warnings),
            "visualization": self.visualization,
            "interpretation": self.interpretation,
        }


@dataclass
class SnapshotSummary:
    snapshot_id: int
    status: str
    published_at: str | None
    row_counts: dict
    age_hours: float | None
    is_current: bool

    def to_dict(self) -> dict:
        return asdict(self)


def today_iso() -> str:
    return date.today().isoformat()
