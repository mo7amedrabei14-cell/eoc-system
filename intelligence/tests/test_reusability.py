"""Phase 10 proof: the same core engine over a second host's own tables.

The second host has different table names, column names, metric ids and labels.
Nothing in ``intelligence.engine``, ``analytics``, ``querybuilder`` or
``registry`` changes for it.
"""

from __future__ import annotations

import pytest

from intelligence.analytics import AnalyticsEngine, SnapshotRef
from intelligence.eoc.repository import Repository
from intelligence.models import Filter, QueryPlan
from intelligence.samples import second_host
from intelligence.settings import EngineSettings
from intelligence.status import Status


@pytest.fixture()
def second_host_env(tmp_path):
    from intelligence.adapters.sqlite_adapter import SQLiteAdapter

    settings = EngineSettings(fallback_sqlite_path=str(tmp_path / "second.db"), stale_after_hours=48)
    adapter = SQLiteAdapter(settings.fallback_sqlite_path, namespace="intelligence")
    repository = Repository(adapter, namespace="intelligence", installation_id="second-host")
    repository.ensure_schema()
    snapshot_id = repository.start_snapshot(trigger="test", source_id=None)

    adapter.script(second_host.DDL)

    missions = [
        (snapshot_id, 1, "M-1", "2026-01-04", "2026-01", "OFF-A", "Health", 40, 6, "B-1"),
        (snapshot_id, 2, "M-2", "2026-01-19", "2026-01", "OFF-B", "Water", 10, 2, "B-1"),
        (snapshot_id, 3, "M-3", "2026-02-02", "2026-02", "OFF-A", "Health", 25, 5, None),
    ]
    adapter.executemany(
        f"INSERT INTO {adapter.table_ref('ops.host2_missions')} "
        "(snapshot_id, mission_id, mission_code, mission_date, period_key, office_code, theme_label, "
        "beneficiary_count, volunteer_count, batch_ref) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        missions,
    )
    activities = [
        (snapshot_id, 1, 1, "M-1", "2026-01-04", "2026-01", "OFF-A", "Clinic", 40),
        (snapshot_id, 2, 1, "M-1", "2026-01-04", "2026-01", "OFF-A", "Clinic", 15),
        (snapshot_id, 3, 2, "M-2", "2026-01-19", "2026-01", "OFF-B", "Wells", 7),
        (snapshot_id, 4, 3, "M-3", "2026-02-02", "2026-02", "OFF-A", "Clinic", 25),
    ]
    adapter.executemany(
        f"INSERT INTO {adapter.table_ref('ops.host2_activities')} "
        "(snapshot_id, activity_id, mission_id, mission_code, activity_date, period_key, office_code, "
        "activity_type, quantity) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        activities,
    )
    repository.publish_snapshot(snapshot_id, row_counts={"missions": 3, "activities": 4}, checksum="x")

    registry = second_host.build_registry()
    analytics = AnalyticsEngine(adapter, registry, settings)
    snapshot = SnapshotRef(snapshot_id=snapshot_id, published_at="2026-02-03T00:00:00+00:00", age_hours=1.0)
    yield adapter, repository, registry, analytics, snapshot
    adapter.close()


def test_missions_and_activities_computed_with_the_same_core(second_host_env):
    adapter, repository, registry, analytics, snapshot = second_host_env

    plan = registry.validate_plan(
        QueryPlan(metrics=["missions_count", "beneficiaries_total", "activity_quantity_total"])
    )
    assert plan.status is Status.SUCCESS
    envelope = analytics.run(plan, snapshot)
    assert envelope.status is Status.SUCCESS
    assert envelope.metrics["missions_count"] == 3
    assert envelope.metrics["beneficiaries_total"] == 75  # 40 + 10 + 25
    assert envelope.metrics["activity_quantity_total"] == 87  # 40 + 15 + 7 + 25


def test_second_host_breakdown_by_its_own_dimension(second_host_env):
    adapter, repository, registry, analytics, snapshot = second_host_env

    plan = registry.validate_plan(
        QueryPlan(intent="BREAKDOWN", metrics=["missions_count"], dimension="office")
    )
    envelope = analytics.run(plan, snapshot)
    series = {row["dimension"]: row["missions_count"] for row in envelope.series}
    assert series == {"OFF-A": 2, "OFF-B": 1}


def test_cross_filter_uses_the_second_host_alias(second_host_env):
    adapter, repository, registry, analytics, snapshot = second_host_env

    plan = registry.validate_plan(
        QueryPlan(
            metrics=["activity_quantity_total"],
            filters=[Filter(field="office", value="OFF-B")],
        )
    )
    envelope = analytics.run(plan, snapshot)
    assert envelope.metrics["activity_quantity_total"] == 7


def test_repeated_activity_categories_are_preserved(second_host_env):
    adapter, repository, registry, analytics, snapshot = second_host_env

    plan = registry.validate_plan(
        QueryPlan(intent="BREAKDOWN", metrics=["activity_records"], dimension="activity_type")
    )
    envelope = analytics.run(plan, snapshot)
    series = {row["dimension"]: row["activity_records"] for row in envelope.series}
    assert series["Clinic"] == 3  # two from M-1 + one from M-3, not deduplicated


def test_second_host_rejects_eoc_identifiers(second_host_env):
    adapter, repository, registry, analytics, snapshot = second_host_env

    validated = registry.validate_plan(QueryPlan(metrics=["service_counts_total"]))
    assert validated.status is Status.UNSUPPORTED_METRIC
    assert "service_counts_total" in validated.unsupported


def test_second_host_month_trend_uses_its_period_column(second_host_env):
    adapter, repository, registry, analytics, snapshot = second_host_env

    plan = registry.validate_plan(QueryPlan(intent="TREND", metrics=["missions_count"]))
    assert plan.dimension_def.id == "period"
    envelope = analytics.run(plan, snapshot)
    series = {row["dimension"]: row["missions_count"] for row in envelope.series}
    assert series == {"2026-01": 2, "2026-02": 1}
