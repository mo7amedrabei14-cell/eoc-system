"""Registry construction for EOC.

The registry is rebuilt from the mapping plus Owner overrides, so an owner can
disable a metric without a code change. Disabling is the only supported
modification — expressions are never editable from the UI, because a free-form
expression field is indistinguishable from SQL injection.

Columns that appear in the source but have no declared mapping entry are added
here as dimensions only after the sync pipeline has classified them. A numeric
or identifier-like column is never promoted automatically, so a new column can
extend what can be grouped without silently creating a measurable quantity.
"""

from __future__ import annotations

from intelligence.eoc import mapping as m
from intelligence.models import DimensionDef, MetricDef
from intelligence.registry import MetadataRegistry

# ── governed-field rules ────────────────────────────────────────────────
# One definition of "a discovered column the registry may query", shared by the
# Owner API (validation and availability), the registry (what is built) and the
# parser catalog (what may be matched). One rule is what makes
# ``available_for_analysis`` mean something instead of being a second opinion.
GOVERNED_ROLES = frozenset({"dimension", "metric"})
NUMERIC_AGGREGATIONS = frozenset({"SUM", "AVG", "MIN", "MAX"})
COUNT_AGGREGATIONS = frozenset({"COUNT", "COUNT_DISTINCT"})
GOVERNED_AGGREGATIONS = NUMERIC_AGGREGATIONS | COUNT_AGGREGATIONS
GOVERNED_KINDS = frozenset({"categorical", "numeric"})


def field_usage(field: dict) -> tuple[str, str] | None:
    """``(role, aggregation)`` when the registry exposes this field, else ``None``.

    A discovery is not a decision. The column must be approved, its source type
    must be one the engine can query, and its semantics must be coherent. In
    particular a numeric column does not become a measure because an
    aggregation was chosen: an Owner must also say that it is a measure.
    """
    if str(field.get("status") or "").strip().lower() != "approved":
        return None
    kind = str(field.get("kind") or "").strip().lower()
    if kind not in GOVERNED_KINDS:
        # Identifiers, constants and unknown types never enter a catalog.
        return None
    role = str(field.get("role") or "").strip().lower()
    aggregation = str(field.get("aggregation") or "").strip().upper()
    if not role:
        # An approved classification is a dimension. A number needs an explicit
        # decision, so an un-roled numeric column stays out of the catalog.
        return ("dimension", "") if kind == "categorical" else None
    if role == "metric":
        # SUM/AVG/MIN/MAX are only meaningful on numbers, so a measure must be a
        # numeric column and must name an operation the engine can execute.
        if kind != "numeric" or aggregation not in GOVERNED_AGGREGATIONS:
            return None
        return role, aggregation
    if role == "dimension":
        if kind != "categorical":
            return None
        return role, ""
    return None


def _discovered_fields(repository) -> tuple[list[DimensionDef], list[MetricDef], dict[str, tuple[str, ...]], dict[str, tuple[str, ...]]]:
    """Verified, queryable source fields and approved custom measures from the last published sync."""
    if repository is None:
        return [], [], {}, {}
    try:
        fields = repository.source_fields()
    except Exception:  # noqa: BLE001 - a missing catalog just means no extras
        return [], [], {}, {}

    dimensions: list[DimensionDef] = []
    metrics: list[MetricDef] = []
    dim_hints: dict[str, tuple[str, ...]] = {}
    metric_hints: dict[str, tuple[str, ...]] = {}
    for field in fields:
        usage = field_usage(field)
        if usage is None:
            continue
        role, aggregation = usage
        field_id = str(field.get("field_id") or "")
        header = str(field.get("header") or "").strip()
        kind = field.get("kind")
        if not field_id or not header:
            continue
        # The Owner's labels and aliases are what the parser may match on; the raw
        # header is only a fallback for a field approved without relabelling.
        label_ar = str(field.get("label_ar") or "").strip() or header
        label_en = str(field.get("label_en") or "").strip() or header
        aliases = tuple(str(item).strip() for item in (field.get("aliases") or ()) if str(item).strip())
        # ``role`` and ``aggregation`` come from the shared rule, so the
        # registry can never expose a combination the Owner API refuses.
        if role == "metric":
            agg = aggregation
            metric_id = field_id if field_id.endswith("_total") else f"{field_id}_total"
            metrics.append(
                MetricDef(
                    id=metric_id,
                    label_ar=label_ar,
                    label_en=label_en,
                    dataset="tasks",
                    agg=agg,
                    column="extras",
                    json_key=field_id,
                    unit=str(field.get("unit") or "amount"),
                    description=f"مقياس معتمد من المصدر («{header}») بحساب {agg}.",
                )
            )
            metric_hints[metric_id] = tuple(
                dict.fromkeys([*aliases, label_ar, label_en, header])
            )
            continue

        # Anything not explicitly a measure is exposed as a dimension at most.
        dimensions.append(
            DimensionDef(
                id=field_id,
                label_ar=label_ar,
                label_en=label_en,
                dataset="tasks",
                column="extras",
                kind="categorical",
                description=(
                    f"حقل مكتشف من المصدر («{header}») اعتمده المالك كبعد تحليلي؛ "
                    f"قيم نصية محدودة ({field.get('distinct_count')} قيمة مختلفة)."
                ),
                group="حقول المصدر",
                json_key=field_id,
                origin="source_schema",
            )
        )
        dim_hints[field_id] = tuple(dict.fromkeys([*aliases, label_ar, label_en, header]))
    return dimensions, metrics, dim_hints, metric_hints


def build_registry(repository=None) -> MetadataRegistry:
    overrides: dict[str, bool] = {}
    live_approved: list[str] = []
    if repository is not None:
        try:
            overrides = repository.metric_overrides()
        except Exception:  # noqa: BLE001 - defaults must still work
            overrides = {}
        try:
            # Strategy A gate: an object must be explicitly approved by an Owner
            # before a live dataset mapped to it can be queried.
            live_approved = repository.approved_object_names()
        except Exception:  # noqa: BLE001
            live_approved = []

    discovered_dims, discovered_metrics, discovered_dim_hints, discovered_metric_hints = _discovered_fields(repository)

    metrics = [metric for metric in [*m.METRICS, *discovered_metrics] if overrides.get(metric.id, True)]
    dimensions = [*m.DIMENSIONS, *discovered_dims]
    dimension_hints = {**dict(m.DIMENSION_HINTS), **discovered_dim_hints}
    hints = {**dict(m.SYNONYM_HINTS), **discovered_metric_hints}
    return MetadataRegistry(
        datasets=list(m.DATASETS),
        dimensions=dimensions,
        metrics=metrics,
        relationships=list(m.RELATIONSHIPS),
        terminology=dict(m.TERMINOLOGY),
        hints=hints,
        dimension_hints=dimension_hints,
        filter_aliases={k: dict(v) for k, v in m.FILTER_ALIASES.items()},
        live_approved=live_approved,
    )


__all__ = ["build_registry"]
