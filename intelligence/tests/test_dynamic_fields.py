"""Dynamic source-schema analysis.

These tests drive the real pipeline (transform → staging → publish → catalog →
registry → SQL → result) over a controlled source whose headers include three
columns the mapping does not declare. Nothing here is mocked.
"""

from __future__ import annotations

import pytest

from intelligence.eoc.registry_factory import build_registry
from intelligence.eoc.sync import SyncService
from intelligence.eoc.transform import field_id_for, transform_rows
from intelligence.models import QueryPlan
from intelligence.status import Status
from intelligence.tests import conftest as c

EXTRA_HEADERS = ["منطقة التنفيذ", "عدد الساعات", "رقم الهوية"]
FULL_HEADERS = [*c.HEADERS, *EXTRA_HEADERS]

REGION = field_id_for("منطقة التنفيذ")
HOURS = field_id_for("عدد الساعات")
IDENTITY = field_id_for("رقم الهوية")

# region, hours, identity — hours are numeric, identity is identifier-like.
SPECS = [
    ("T-101", "2026-01-05", "القاهرة", "شمال", "3", "100200300"),
    ("T-102", "2026-01-06", "الجيزة", "شمال", "4", "100200301"),
    ("T-103", "2026-02-03", "القاهرة", "جنوب", "5", "100200302"),
    ("T-104", "2026-02-04", "الإسكندرية", "جنوب", "6", "100200303"),
    ("T-105", "2026-02-10", "الجيزة", "جنوب", "7", "100200304"),
    ("T-106", "2026-03-01", "القاهرة", "شرق", "8", "100200305"),
]


def _rows() -> list[list]:
    rows = []
    for code, date, branch, region, hours, identity in SPECS:
        rows.append([*c.row(code, date, branch), region, hours, identity])
    return rows


def _seed(repository):
    outcome = SyncService(repository).run(
        c.DictSource(FULL_HEADERS, _rows()), trigger="test"
    )
    assert outcome.ok, outcome.message
    return outcome


def test_unmapped_columns_are_detected_by_transform():
    result = transform_rows(FULL_HEADERS, _rows())
    assert result.structure["unmapped_headers"] == EXTRA_HEADERS
    fields = {f["header"]: f for f in result.custom_fields}

    assert fields["منطقة التنفيذ"]["field_id"] == REGION
    assert fields["منطقة التنفيذ"]["kind"] == "categorical"
    # Discovery is not approval: a bounded text column is proposed, not trusted.
    assert fields["منطقة التنفيذ"]["status"] == "pending"
    assert fields["منطقة التنفيذ"]["reason"] == "categorical_requires_owner_approval"
    assert fields["منطقة التنفيذ"]["distinct_count"] == 3
    assert fields["منطقة التنفيذ"]["non_null"] == 6

    # A numeric column is recorded but never promoted to a measure.
    assert fields["عدد الساعات"]["kind"] == "numeric"
    assert fields["عدد الساعات"]["status"] == "not_exposed"

    assert fields["رقم الهوية"]["kind"] == "identifier"
    assert fields["رقم الهوية"]["status"] == "rejected"


def test_discovery_survives_publication_into_the_catalog(repository):
    _seed(repository)
    stored = {field["header"]: field for field in repository.source_fields()}
    assert set(stored) == set(EXTRA_HEADERS)
    assert stored["منطقة التنفيذ"]["status"] == "pending"
    assert stored["عدد الساعات"]["status"] == "not_exposed"
    assert stored["رقم الهوية"]["status"] == "rejected"


def _approve(repository, field_id, *, role="dimension", aggregation="", **kwargs):
    """Record an Owner decision the way the governance route does."""
    repository.update_source_field_governance(
        field_id,
        status="approved",
        role=role,
        aggregation=aggregation,
        reviewed_by="owner",
        **kwargs,
    )


def test_verified_semantic_id_is_queryable_and_other_columns_are_not(repository):
    _seed(repository)
    _approve(repository, REGION, label_ar="منطقة التنفيذ")
    registry = build_registry(repository)
    dimension = registry.dimension(REGION)

    assert dimension is not None
    assert dimension.label_ar == "منطقة التنفيذ"
    assert dimension.dataset == "tasks"
    assert dimension.origin == "source_schema"

    # Neither the numeric column nor the identifier is a metric, so they can
    # never be summed by a plan.
    assert registry.metric(HOURS) is None
    assert registry.metric(IDENTITY) is None
    assert all(
        metric.column not in (HOURS, IDENTITY) for metric in registry.metrics.values()
    )
    # Nor are they silent grouping dimensions.
    assert registry.dimension(HOURS) is None
    assert registry.dimension(IDENTITY) is None

    catalog_ids = {item["id"] for item in registry.catalog()["dimensions"]}
    assert REGION in catalog_ids
    assert HOURS not in catalog_ids and IDENTITY not in catalog_ids


def test_grouping_by_discovered_field_matches_an_independent_count(
    adapter, repository, settings
):
    from intelligence.tests.conftest import make_engine

    _seed(repository)
    _approve(repository, REGION)
    engine = make_engine(adapter, repository, settings)
    snapshot, _ = engine._snapshot()
    assert snapshot is not None

    plan = QueryPlan(
        intent="BREAKDOWN",
        metrics=["tasks_count"],
        dimension=REGION,
        group_by=[REGION],
        language="ar",
    )
    validated = engine.registry.validate_plan(plan, settings=settings)
    assert validated.status is Status.SUCCESS, validated.message

    result = engine.analytics.run(validated, snapshot)

    assert result.status in (Status.SUCCESS, Status.STALE_DATA)
    counts = {row["dimension"]: row["tasks_count"] for row in result.series}
    # Independently counted from SPECS above.
    assert counts == {"شمال": 2, "جنوب": 3, "شرق": 1}
    assert sum(counts.values()) == len(SPECS)


def test_identifier_and_numeric_columns_cannot_be_aggregated(
    adapter, repository, settings
):
    from intelligence.tests.conftest import make_engine

    _seed(repository)
    engine = make_engine(adapter, repository, settings)
    snapshot, _ = engine._snapshot()

    # Asking for the identifier as a measure is refused, not silently answered.
    plan = QueryPlan(intent="KPI_SUMMARY", metrics=[IDENTITY], language="ar")
    validated = engine.registry.validate_plan(plan, settings=settings)
    assert validated.status is Status.UNSUPPORTED_METRIC
    assert IDENTITY in (validated.message or "")

    result = engine.analytics.run(validated, snapshot)
    assert result.status is Status.UNSUPPORTED_METRIC
    assert result.metrics == {}

    # Grouping by it is refused too.
    grouping = QueryPlan(
        intent="BREAKDOWN",
        metrics=["tasks_count"],
        dimension=IDENTITY,
        group_by=[IDENTITY],
        language="ar",
    )
    refused = engine.registry.validate_plan(grouping, settings=settings)
    assert refused.status is Status.AMBIGUOUS_REQUEST


def test_new_field_values_keep_record_grain_and_original_text(
    adapter, repository, settings
):
    from intelligence.tests.conftest import make_engine

    _seed(repository)
    _approve(repository, REGION)
    engine = make_engine(adapter, repository, settings)
    snapshot, _ = engine._snapshot()

    plan = QueryPlan(
        intent="BREAKDOWN",
        metrics=["tasks_count", "participants_total"],
        dimension=REGION,
        group_by=[REGION],
        language="ar",
    )
    validated = engine.registry.validate_plan(plan, settings=settings)
    result = engine.analytics.run(validated, snapshot)
    assert result.status in (Status.SUCCESS, Status.STALE_DATA)

    # Six tasks, five participants each (2 volunteers + 3 non-volunteers).
    assert sum(row["tasks_count"] for row in result.series) == 6
    assert sum(row["participants_total"] for row in result.series) == 30


@pytest.mark.parametrize("field_id", [HOURS, IDENTITY])
def test_raw_field_ids_are_not_sql_identifiers(field_id):
    # Field ids are generated, never taken from the header text.
    assert field_id.startswith("src_")
    assert field_id.isascii() and field_id.replace("_", "").isalnum()
