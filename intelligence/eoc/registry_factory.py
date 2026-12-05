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
        if field.get("status") != "approved":
            continue
        field_id = str(field.get("field_id") or "")
        header = str(field.get("header") or "").strip()
        kind = field.get("kind")
        if not field_id or not header:
            continue
        if kind == "categorical":
            dimensions.append(
                DimensionDef(
                    id=field_id,
                    label_ar=header,
                    label_en=header,
                    dataset="tasks",
                    column="extras",
                    kind="categorical",
                    description=(
                        f"حقل مكتشف من المصدر («{header}») بعد التحقق من نوعه؛ "
                        f"قيم نصية محدودة ({field.get('distinct_count')} قيمة مختلفة)."
                    ),
                    group="حقول المصدر",
                    json_key=field_id,
                    origin="source_schema",
                )
            )
            dim_hints[field_id] = (header,)
        elif kind == "numeric":
            agg = str(field.get("aggregation") or "SUM").upper()
            if agg in ("SUM", "AVG", "MIN", "MAX", "COUNT"):
                metric_id = f"{field_id}_total" if not field_id.endswith("_total") else field_id
                metrics.append(
                    MetricDef(
                        id=metric_id,
                        label_ar=f"إجمالي {header}",
                        label_en=f"Total {header}",
                        dataset="tasks",
                        agg=agg,
                        column="extras",
                        json_key=field_id,
                        unit=field.get("unit") or "amount",
                        description=f"مقياس معتمد من المصدر («{header}») بحساب {agg}.",
                    )
                )
                metric_hints[metric_id] = (header, f"إجمالي {header}", f"مجموع {header}", f"متوسط {header}")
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
