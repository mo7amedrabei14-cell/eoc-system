"""Semantic field governance.

Discovery records what a source looks like. Only an Owner decision may turn one
of those columns into a dimension or a measure, and that decision must survive a
snapshot refresh. These tests drive the real repository and sync pipeline.
"""

from __future__ import annotations

from intelligence.eoc.registry_factory import build_registry
from intelligence.eoc.sync import SyncService
from intelligence.eoc.transform import field_id_for
from intelligence.tests import conftest as c

EXTRA_HEADERS = ["منطقة التنفيذ", "عدد الساعات", "رقم الهوية"]
FULL_HEADERS = [*c.HEADERS, *EXTRA_HEADERS]
REGION = field_id_for("منطقة التنفيذ")
HOURS = field_id_for("عدد الساعات")
IDENTITY = field_id_for("رقم الهوية")


def _source(region: str = "شمال", headers=None):
    rows = []
    specs = [
        ("T-201", "2026-01-05", "القاهرة", region, "3", "100200300"),
        ("T-202", "2026-01-06", "الجيزة", region, "4", "100200301"),
        ("T-203", "2026-02-03", "القاهرة", "جنوب", "5", "100200302"),
        ("T-204", "2026-02-04", "الإسكندرية", "جنوب", "6", "100200303"),
        ("T-205", "2026-02-10", "الجيزة", "شرق", "7", "100200304"),
        ("T-206", "2026-03-01", "القاهرة", "شرق", "8", "100200305"),
    ]
    for code, date, branch, area, hours, identity in specs:
        rows.append([*c.row(code, date, branch), area, hours, identity])
    return c.DictSource(headers or FULL_HEADERS, rows)


def _seed(repository, **kwargs):
    outcome = SyncService(repository).run(_source(**kwargs), trigger="test")
    assert outcome.ok, outcome.message
    return outcome


def _field(repository, field_id):
    return {item["field_id"]: item for item in repository.source_fields()}[field_id]


def test_a_newly_discovered_column_is_not_usable_metadata(repository):
    _seed(repository)
    field = _field(repository, REGION)
    assert field["status"] == "pending"
    assert field["reviewed_by"] == ""

    registry = build_registry(repository)
    assert registry.dimension(REGION) is None
    assert registry.metric(REGION) is None


def test_owner_approval_exposes_the_dimension_under_its_label(repository):
    _seed(repository)
    repository.update_source_field_governance(
        REGION,
        status="approved",
        role="dimension",
        label_ar="منطقة التنفيذ",
        label_en="Implementation area",
        aliases=["المنطقة"],
        reviewed_by="owner-1",
    )

    field = _field(repository, REGION)
    assert field["status"] == "approved"
    assert field["label_en"] == "Implementation area"
    assert field["aliases"] == ["المنطقة"]
    assert field["reviewed_by"] == "owner-1"

    registry = build_registry(repository)
    dimension = registry.dimension(REGION)
    assert dimension is not None
    assert dimension.label_en == "Implementation area"


def test_approval_survives_a_snapshot_refresh(repository):
    _seed(repository)
    repository.update_source_field_governance(
        REGION, status="approved", role="dimension", reviewed_by="owner-1"
    )

    # A second publication of the same schema must not reset the decision.
    _seed(repository)

    field = _field(repository, REGION)
    assert field["status"] == "approved"
    assert field["role"] == "dimension"
    assert field["reviewed_by"] == "owner-1"
    assert build_registry(repository).dimension(REGION) is not None


def test_rejection_is_never_auto_promoted(repository):
    _seed(repository)
    repository.update_source_field_governance(
        REGION, status="rejected", role="", review_note="not operational", reviewed_by="owner-1"
    )
    _seed(repository)

    field = _field(repository, REGION)
    assert field["status"] == "rejected"
    assert field["review_note"] == "not operational"
    assert build_registry(repository).dimension(REGION) is None


def test_a_renamed_header_is_a_new_field_that_needs_review(repository):
    """A field is identified by its header, so a rename cannot inherit approval."""

    _seed(repository)
    repository.update_source_field_governance(
        REGION, status="approved", role="dimension", reviewed_by="owner-1"
    )

    changed = [*c.HEADERS, "منطقة أخرى", "عدد الساعات", "رقم الهوية"]
    _seed(repository, headers=changed)

    stored = {item["field_id"]: item for item in repository.source_fields()}
    assert REGION not in stored  # the retired column leaves the catalog
    renamed = field_id_for("منطقة أخرى")
    assert stored[renamed]["status"] == "pending"
    assert stored[renamed]["reviewed_by"] == ""
    registry = build_registry(repository)
    assert registry.dimension(REGION) is None
    assert registry.dimension(renamed) is None


def test_statistics_refresh_while_metadata_is_preserved(repository):
    _seed(repository)
    repository.update_source_field_governance(
        REGION, status="approved", role="dimension", reviewed_by="owner-1"
    )
    before = _field(repository, REGION)

    _seed(repository)
    after = _field(repository, REGION)

    assert after["distinct_count"] == before["distinct_count"] == 3
    assert after["rows"] == before["rows"]
    assert after["reviewed_at"] == before["reviewed_at"]


def test_a_numeric_field_needs_an_explicit_aggregation_to_be_a_metric(repository):
    _seed(repository)
    field = _field(repository, HOURS)
    assert field["kind"] == "numeric"
    assert field["status"] == "not_exposed"

    # No aggregation chosen: still not a measure, even after approval.
    repository.update_source_field_governance(
        HOURS, status="approved", role="metric", aggregation="", reviewed_by="owner-1"
    )
    registry = build_registry(repository)
    assert all(metric.column != "extras" or metric.json_key != HOURS for metric in registry.metrics.values())

    repository.update_source_field_governance(
        HOURS, status="approved", role="metric", aggregation="SUM", reviewed_by="owner-1"
    )
    registry = build_registry(repository)
    metric = registry.metric(f"{HOURS}_total")
    assert metric is not None
    assert metric.agg == "SUM"


def test_a_governed_metric_respects_the_chosen_operation(repository):
    _seed(repository)
    repository.update_source_field_governance(
        HOURS, status="approved", role="metric", aggregation="AVG", reviewed_by="owner-1"
    )
    metric = build_registry(repository).metric(f"{HOURS}_total")
    assert metric is not None
    assert metric.agg == "AVG"


def test_removed_source_columns_leave_the_catalog(repository):
    _seed(repository)
    shorter = [*c.HEADERS, "منطقة التنفيذ"]
    rows = [
        [*c.row("T-301", "2026-01-05", "القاهرة"), "شمال"],
        [*c.row("T-302", "2026-01-06", "الجيزة"), "جنوب"],
        [*c.row("T-303", "2026-02-03", "القاهرة"), "شرق"],
    ]
    outcome = SyncService(repository).run(c.DictSource(shorter, rows), trigger="test")
    assert outcome.ok, outcome.message

    stored = {item["field_id"] for item in repository.source_fields()}
    assert HOURS not in stored
    assert IDENTITY not in stored
    assert REGION in stored


def test_an_identifier_is_never_promoted_to_a_measure(repository):
    _seed(repository)
    repository.update_source_field_governance(
        IDENTITY, status="approved", role="metric", aggregation="SUM", reviewed_by="owner-1"
    )
    registry = build_registry(repository)
    assert registry.metric(IDENTITY) is None
    assert registry.dimension(IDENTITY) is None
