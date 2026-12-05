"""Plan validation and query construction: the security boundary."""

from __future__ import annotations

import pytest

from intelligence.errors import PlanValidationError, UnsafeIdentifierError
from intelligence.models import Dataset, DimensionDef, Filter, QueryPlan
from intelligence.querybuilder import SafeSQLBuilder
from intelligence.registry import MetadataRegistry, resolve_preset
from intelligence.status import Status
from intelligence.tests.conftest import make_engine


@pytest.fixture()
def registry(repository):
    from intelligence.eoc.registry_factory import build_registry

    return build_registry(repository)


def test_unknown_metric_is_an_unsupported_answer(registry, settings):
    validated = registry.validate_plan(QueryPlan(metrics=["employee_turnover"]), settings=settings)
    assert validated.status is Status.UNSUPPORTED_METRIC
    assert not validated.runnable
    assert "employee_turnover" in validated.unsupported


def test_unknown_dimension_asks_for_clarification(registry, settings):
    validated = registry.validate_plan(
        QueryPlan(metrics=["tasks_count"], dimension="governorate"), settings=settings
    )
    assert validated.status is Status.AMBIGUOUS_REQUEST
    assert validated.clarifications


def test_unknown_filter_field_is_rejected(registry, settings):
    validated = registry.validate_plan(
        QueryPlan(metrics=["tasks_count"], filters=[Filter(field="; DROP TABLE users", value="x")]),
        settings=settings,
    )
    assert validated.status is Status.AMBIGUOUS_REQUEST


def test_unapproved_operator_raises(registry, settings):
    with pytest.raises(PlanValidationError):
        registry.validate_plan(
            QueryPlan(metrics=["tasks_count"], filters=[Filter(field="branch", op="regex", value="x")]),
            settings=settings,
        )


def test_structured_filter_value_raises(registry, settings):
    with pytest.raises(PlanValidationError):
        registry.validate_plan(
            QueryPlan(metrics=["tasks_count"], filters=[Filter(field="branch", op="eq", value={"a": 1})]),
            settings=settings,
        )


def test_cross_dataset_breakdown_is_ambiguous(registry, settings):
    validated = registry.validate_plan(
        QueryPlan(metrics=["tasks_count", "service_counts_total"], dimension="branch"), settings=settings
    )
    assert validated.status is Status.AMBIGUOUS_REQUEST


def test_kpi_plan_can_span_datasets_without_dimension(registry, settings):
    validated = registry.validate_plan(
        QueryPlan(metrics=["tasks_count", "service_counts_total"]), settings=settings
    )
    assert validated.status is Status.SUCCESS
    assert set(validated.metric_by_dataset) == {"tasks", "services"}


def test_trend_infers_month_dimension(registry, settings):
    validated = registry.validate_plan(QueryPlan(intent="TREND", metrics=["tasks_count"]), settings=settings)
    assert validated.dimension_def is not None
    assert validated.dimension_def.kind == "month"
    assert validated.dimension_def.column == "month_key"


def test_month_filter_and_grouping_use_derived_month_key(registry, settings):
    validated = registry.validate_plan(
        QueryPlan(
            metrics=["tasks_count"],
            dimension="month",
            filters=[Filter(field="month", op="eq", value="2025-01")],
        ),
        settings=settings,
    )
    builder = SafeSQLBuilder(
        type(
            "A",
            (),
            {
                "table_ref": lambda self, table: table,
                "quote": staticmethod(lambda name: f'"{name}"'),
            },
        )(),
        registry,
    )

    query = builder.build_aggregate(
        validated,
        registry.dataset("tasks"),
        validated.metrics,
        snapshot_id=7,
        dimension=validated.dimension_def,
    )

    assert '"month_key" AS dim' in query.sql
    assert '"month_key" = %s' in query.sql
    assert 'GROUP BY "month_key"' in query.sql
    assert "month_raw" not in query.sql
    assert query.params[-1] == "2025-01"


def test_default_metrics_when_plan_names_none(registry, settings):
    validated = registry.validate_plan(QueryPlan(intent="KPI_SUMMARY"), settings=settings)
    assert validated.metrics


def test_inverted_date_window_is_ambiguous(registry, settings):
    from intelligence.models import DateRange

    validated = registry.validate_plan(
        QueryPlan(metrics=["tasks_count"], date_range=DateRange(start="2026-03-01", end="2026-01-01")),
        settings=settings,
    )
    assert validated.status is Status.AMBIGUOUS_REQUEST


def test_preset_resolution():
    from datetime import date

    assert resolve_preset("last_month", date(2026, 3, 15)) == ("2026-02-01", "2026-02-28")
    assert resolve_preset("this_year", date(2026, 3, 15)) == ("2026-01-01", "2026-03-15")
    assert resolve_preset("nonsense", date(2026, 3, 15)) == (None, None)


def test_builder_binds_values_instead_of_interpolating(registry, settings):
    validated = registry.validate_plan(
        QueryPlan(
            metrics=["tasks_count"],
            dimension="branch",
            filters=[Filter(field="branch", op="eq", value="' OR 1=1 --")],
        ),
        settings=settings,
    )
    builder = SafeSQLBuilder(type("A", (), {"table_ref": lambda self, t: t, "quote": staticmethod(lambda s: f'"{s}"')})(), registry)
    query = builder.build_aggregate(validated, registry.dataset("tasks"), validated.metrics, snapshot_id=7)
    assert "OR 1=1" not in query.sql
    assert "' OR 1=1 --" in query.params


def test_builder_always_scopes_to_one_snapshot(registry, settings):
    validated = registry.validate_plan(QueryPlan(metrics=["tasks_count"]), settings=settings)
    builder = SafeSQLBuilder(type("A", (), {"table_ref": lambda self, t: t, "quote": staticmethod(lambda s: f'"{s}"')})(), registry)
    query = builder.build_aggregate(validated, registry.dataset("tasks"), validated.metrics, snapshot_id=42)
    assert "snapshot_id" in query.sql
    assert 42 in query.params


def test_builder_rejects_non_identifier_column():
    registry = MetadataRegistry(
        datasets=[Dataset(id="x", label_ar="x", label_en="x", table="intelligence.fact",
                          key_column="id", columns={"evil": "a; DROP TABLE users"})],
        dimensions=[DimensionDef("evil_dim", "x", "x", "x", "evil")],
        metrics=[],
    )
    builder = SafeSQLBuilder(type("A", (), {"table_ref": lambda self, t: t, "quote": staticmethod(lambda s: f'"{s}"')})(), registry)
    with pytest.raises(UnsafeIdentifierError):
        builder._column(registry.dataset("x"), "evil", {"a; DROP TABLE users"})


def test_limit_is_clamped(registry, settings):
    validated = registry.validate_plan(QueryPlan(metrics=["tasks_count"], dimension="branch", limit=99999), settings=settings)
    builder = SafeSQLBuilder(type("A", (), {"table_ref": lambda self, t: t, "quote": staticmethod(lambda s: f'"{s}"')})(), registry)
    query = builder.build_aggregate(validated, registry.dataset("tasks"), validated.metrics,
                                    snapshot_id=1, dimension=validated.dimension_def, limit=99999)
    assert "LIMIT 5000" in query.sql
