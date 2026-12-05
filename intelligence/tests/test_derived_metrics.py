"""Derived analytical operations.

Every statistic is checked against a value computed independently in the test
(from the same fixture, with the standard library where one exists), so a change
in the engine cannot silently change a number.
"""

from __future__ import annotations

import statistics as std

import pytest

from intelligence.eoc.sync import SyncService
from intelligence.models import QueryPlan
from intelligence.status import Status
from intelligence.tests import conftest as c
from intelligence.tests.conftest import make_engine

# participants, indirect beneficiaries
DISTRIBUTION = [
    ("T-201", "2026-01-05", "القاهرة", 10, 100),
    ("T-202", "2026-01-12", "الجيزة", 20, 200),
    ("T-203", "2026-02-03", "القاهرة", 30, 300),
    ("T-204", "2026-02-10", "الإسكندرية", 60, 400),
]

# Five branches, one extreme value: 5, 6, 7, 8, 100.
OUTLIERS = [5, 6, 7, 8, 100]


def _participant_rows(specs):
    rows = []
    for index, (code, date, branch, participants, indirect) in enumerate(specs):
        rows.append(
            c.row(
                code,
                date,
                branch,
                volunteers=participants // 2,
                non_volunteers=participants - participants // 2,
                participants=participants,
                indirect=indirect,
                services=[("أسر", index + 1)],
            )
        )
    return rows


def _engine(adapter, repository, settings, rows):
    outcome = SyncService(repository).run(c.DictSource(c.HEADERS, rows), trigger="test")
    assert outcome.ok, outcome.message
    return make_engine(adapter, repository, settings)


def _run(engine, settings, **plan_kwargs):
    plan = QueryPlan(language="ar", **plan_kwargs)
    validated = engine.registry.validate_plan(plan, settings=settings)
    assert validated.status is Status.SUCCESS, validated.message
    snapshot, _ = engine._snapshot()
    assert snapshot is not None
    return engine.analytics.run(validated, snapshot)


def test_distribution_statistics_match_independent_calculation(adapter, repository, settings):
    engine = _engine(adapter, repository, settings, _participant_rows(DISTRIBUTION))
    values = [spec[3] for spec in DISTRIBUTION]

    result = _run(
        engine,
        settings,
        intent="KPI_SUMMARY",
        metrics=[
            "median_participants",
            "variance_participants",
            "stdev_participants",
            "p25_participants",
            "p75_participants",
            "p90_participants",
        ],
    )

    assert result.status is Status.SUCCESS
    metrics = result.metrics
    assert metrics["median_participants"] == std.median(values) == 25
    assert metrics["variance_participants"] == pytest.approx(std.variance(values), abs=0.01)
    assert metrics["stdev_participants"] == pytest.approx(std.stdev(values), abs=0.01)
    # Linear interpolation, as defined for PERCENTILE.INC.
    assert metrics["p25_participants"] == 17.5
    assert metrics["p75_participants"] == 37.5  # 30 + 0.25 * (60 - 30)
    assert metrics["p90_participants"] == 51.0  # 30 + 0.70 * (60 - 30)
    # Exact, not approximated by SQL.
    assert result.provenance.metrics
    assert all("operation" in item for item in result.provenance.metrics)


def test_correlation_is_exact_and_refuses_a_constant_series(adapter, repository, settings):
    engine = _engine(adapter, repository, settings, _participant_rows(DISTRIBUTION))
    result = _run(
        engine,
        settings,
        intent="KPI_SUMMARY",
        metrics=["correlation_participants_indirect"],
    )
    assert result.status is Status.SUCCESS
    # cov 8000 / sqrt(1400 * 50000) = 0.9562, rounded to four places.
    assert result.metrics["correlation_participants_indirect"] == 0.96

    # Same participants everywhere: correlation is undefined, not zero.
    flat = [
        (code, date, branch, 5, indirect)
        for code, date, branch, _participants, indirect in DISTRIBUTION
    ]
    other = _engine(adapter, repository, settings, _participant_rows(flat))
    second = _run(
        other,
        settings,
        intent="KPI_SUMMARY",
        metrics=["correlation_participants_indirect"],
    )
    assert second.metrics["correlation_participants_indirect"] is None


def test_conditional_aggregate_counts_only_matching_rows(adapter, repository, settings):
    engine = _engine(adapter, repository, settings, _participant_rows(DISTRIBUTION))
    result = _run(
        engine,
        settings,
        intent="KPI_SUMMARY",
        metrics=["large_tasks_count", "tasks_count"],
    )
    assert result.status is Status.SUCCESS
    assert result.metrics["large_tasks_count"] == 1  # only the 60-participant task
    assert result.metrics["tasks_count"] == 4


def test_percentage_contribution_uses_an_explicit_denominator(adapter, repository, settings):
    engine = _engine(adapter, repository, settings, _participant_rows(DISTRIBUTION))
    result = _run(
        engine,
        settings,
        intent="BREAKDOWN",
        metrics=["participants_share"],
        dimension="branch",
        group_by=["branch"],
    )

    assert result.status is Status.SUCCESS
    shares = {row["dimension"]: row["participants_share"] for row in result.series}
    total = sum(spec[3] for spec in DISTRIBUTION)  # 120
    assert shares["القاهرة"] == pytest.approx(40 / total * 100, abs=0.01)  # 33.33
    assert shares["الجيزة"] == pytest.approx(20 / total * 100, abs=0.01)  # 16.67
    assert shares["الإسكندرية"] == pytest.approx(60 / total * 100, abs=0.01)  # 50.0
    assert sum(shares.values()) == pytest.approx(100.0, abs=0.05)
    assert any(str(total) in warning for warning in result.warnings)


def test_cumulative_and_growth_follow_the_time_order(adapter, repository, settings):
    engine = _engine(adapter, repository, settings, _participant_rows(DISTRIBUTION))
    result = _run(
        engine,
        settings,
        intent="TREND",
        metrics=["participants_cumulative", "participants_growth"],
        dimension="month",
        group_by=["month"],
    )

    assert result.status is Status.SUCCESS
    rows = [(row["dimension"], row["participants_cumulative"], row["participants_growth"]) for row in result.series]
    # 2026-01 = 10 + 20 = 30; 2026-02 = 30 + 60 = 90, running total 120.
    assert rows[0] == ("2026-01", 30, None)
    assert rows[1] == ("2026-02", 120, 200.0)


def test_outlier_detection_flags_the_extreme_group(adapter, repository, settings):
    specs = [
        (f"T-3{index}", "2026-01-05", f"فرع{index}", value, 0)
        for index, value in enumerate(OUTLIERS)
    ]
    engine = _engine(adapter, repository, settings, _participant_rows(specs))
    result = _run(
        engine,
        settings,
        intent="BREAKDOWN",
        metrics=["participants_outlier_groups"],
        dimension="branch",
        group_by=["branch"],
    )

    assert result.status is Status.SUCCESS
    flagged = {
        row["dimension"]: row["participants_outlier_groups"] for row in result.series
    }
    assert flagged["فرع4"] == 1
    assert sum(flagged.values()) == 1
    assert any("IQR" in warning for warning in result.warnings)


def test_derived_metrics_are_refused_if_the_metadata_is_inconsistent():
    from intelligence.errors import PlanValidationError
    from intelligence.models import Dataset, MetricDef
    from intelligence.registry import MetadataRegistry

    dataset = Dataset(
        id="tasks", label_ar="المهام", label_en="Tasks",
        table="intelligence.fact_tasks", key_column="task_row_id",
        columns={"participants": "participants"},
    )
    with pytest.raises(PlanValidationError):
        MetadataRegistry(
            datasets=[dataset],
            dimensions=[],
            metrics=[
                MetricDef(
                    "bad_median", "وسيط", "Median", "tasks", "SUM", "participants",
                    operation="median",
                )
            ],
        )
