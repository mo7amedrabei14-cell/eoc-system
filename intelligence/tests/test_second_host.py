"""Functional integration of a second host (live reads, Strategy A).

Runs against a real PostgreSQL server. Point ``INTELLIGENCE_TEST_PG_DSN`` at any
disposable database; the default is the local cluster created by
``python -m intelligence.scripts.dev_pg start``.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from intelligence.models import Dataset, MetricDef, QueryPlan
from intelligence.registry import MetadataRegistry
from intelligence.samples.host_two import mapping as m
from intelligence.samples.host_two import router as router_module
from intelligence.samples.host_two.host import OpsHostAdapter
from intelligence.samples.host_two.service import HostTwoService
from intelligence.status import Status

DSN = os.getenv(
    "INTELLIGENCE_TEST_PG_DSN", "postgresql://postgres@127.0.0.1:55433/eoc_local"
)
NAMESPACE = "ops_intel_test"


def _pg_available() -> bool:
    try:
        import psycopg

        with psycopg.connect(DSN, connect_timeout=3) as connection:
            connection.execute("SELECT 1")
        return True
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(
    not _pg_available(),
    reason="no disposable PostgreSQL available (run intelligence.scripts.dev_pg start)",
)


@pytest.fixture(scope="module")
def service() -> HostTwoService:
    svc = HostTwoService(dsn=DSN, namespace=NAMESPACE)
    svc.seed_operational()
    svc.approve_live_tables()
    # The router resolves its service through this seam, exactly like a real
    # deployment wires its own; without it the module would read DATABASE_URL.
    original = router_module.get_service
    router_module.get_service = lambda: svc
    yield svc
    router_module.get_service = original
    svc.close()


# ─────────────────────────── dashboard over live data ───────────────────────────
def test_dashboard_reads_live_operational_tables(service):
    dashboard = service.engine.dashboard(language="ar")

    assert dashboard["status"] == "SUCCESS"
    kpis = {kpi["id"]: kpi["value"] for kpi in dashboard["kpis"]}
    assert kpis == {
        "engagements_total": 10,
        "attendees_total": 239,
        "contributions_total": 543,
        "partners_total": 3,
    }
    # The partner KPI reads through a VIEW, not a base table.
    charts = {chart["id"]: chart for chart in dashboard["charts"]}
    assert len(charts) == 2
    activities = {
        item["dimension"]: item["value"]
        for item in charts["engagements_by_activity"]["series"]
    }
    assert activities == {"توزيع مساعدات": 5, "تدريب مهني": 3, "دعم صحي": 2}
    items = {
        item["dimension"]: item["value"]
        for item in charts["contributions_by_item"]["series"]
    }
    assert items == {"كراتين غذائية": 290, "أغطية": 130, "أدوية": 75, "حقائب تدريب": 48}


def test_provenance_is_live_and_has_no_snapshot(service):
    dashboard = service.engine.dashboard(language="ar")
    provenance = dashboard["provenance"]
    assert provenance["source_mode"] == "live"
    assert provenance["snapshot_id"] is None
    assert provenance["snapshot_published_at"] is None
    assert sorted(provenance["live_tables"]) == [
        "ops.contributions",
        "ops.engagements",
        "ops.partner_directory",
    ]
    assert provenance["consistency_note"]


def test_live_sql_has_no_snapshot_predicate(service):
    builder = service.engine.analytics.builder
    validated = service.registry.validate_plan(
        QueryPlan(intent="BREAKDOWN", metrics=["engagements_total"], dimension="district")
    )
    dataset = service.registry.dataset("engagements")
    query = builder.build_aggregate(
        validated, dataset, validated.metrics, snapshot_id=None, dimension=validated.dimension_def
    )
    assert "snapshot" not in query.sql.lower()
    assert '"ops"."engagements"' in query.sql
    assert query.params == []


def test_snapshot_dataset_still_requires_a_snapshot(service):
    builder = service.engine.analytics.builder
    snapshot_dataset = Dataset(
        id="snap", label_ar="نسخة", label_en="Snapshot",
        table="ops_intel_test.some_facts", key_column="row_id",
    )
    validated = service.registry.validate_plan(
        QueryPlan(intent="KPI_SUMMARY", metrics=["engagements_total"])
    )
    with pytest.raises(Exception):
        builder.build_aggregate(
            validated, snapshot_dataset, validated.metrics, snapshot_id=None
        )


def test_live_reads_cannot_write(service):
    with pytest.raises(Exception):
        service.adapter.query_readonly("UPDATE ops.engagements SET headcount = 0")
    rows = service.adapter.query("SELECT COALESCE(SUM(headcount), 0) FROM ops.engagements")
    assert int(rows[0][0]) == 239, "a rejected write must not change operational data"


def test_view_is_readable_and_approved(service):
    rows = service.adapter.query("SELECT COUNT(*) FROM ops.partner_directory")
    assert int(rows[0][0]) == 3
    assert "ops.partner_directory" in service.repository.approved_object_names()


# ─────────────────────────── approval gate (Strategy A) ───────────────────────────
def test_unapproved_live_dataset_is_unavailable():
    registry = MetadataRegistry(
        datasets=list(m.DATASETS),
        dimensions=list(m.DIMENSIONS),
        metrics=list(m.METRICS),
        live_approved=[],  # nothing approved
    )
    validated = registry.validate_plan(
        QueryPlan(intent="KPI_SUMMARY", metrics=["engagements_total"])
    )
    assert validated.status is Status.UNSUPPORTED_METRIC
    assert "غير معتمدة" in validated.message


def test_partial_approval_blocks_only_that_dataset():
    registry = MetadataRegistry(
        datasets=list(m.DATASETS),
        dimensions=list(m.DIMENSIONS),
        metrics=list(m.METRICS),
        live_approved=["ops.engagements"],
    )
    ok = registry.validate_plan(QueryPlan(intent="KPI_SUMMARY", metrics=["engagements_total"]))
    assert ok.status is Status.SUCCESS
    blocked = registry.validate_plan(QueryPlan(intent="KPI_SUMMARY", metrics=["partners_total"]))
    assert blocked.status is Status.UNSUPPORTED_METRIC


def test_mixing_live_and_snapshot_is_a_conflict():
    snapshot_dataset = Dataset(
        id="legacy", label_ar="أرشيف", label_en="Archive",
        table="ops_intel_test.legacy_facts", key_column="row_id",
        columns={"value": "amount"},
    )
    legacy_metric = MetricDef(
        "legacy_total", "إجمالي الأرشيف", "Archive total", "legacy", "SUM", "value"
    )
    registry = MetadataRegistry(
        datasets=[*m.DATASETS, snapshot_dataset],
        dimensions=list(m.DIMENSIONS),
        metrics=[*m.METRICS, legacy_metric],
        live_approved=[d.table for d in m.DATASETS],
    )
    validated = registry.validate_plan(
        QueryPlan(intent="KPI_SUMMARY", metrics=["engagements_total", "legacy_total"])
    )
    assert validated.status is Status.DATA_CONFLICT


# ─────────────────────────── language, drill-down, isolation ───────────────────────────
def test_bot_uses_host_vocabulary(service):
    result = service.engine.ask(question="كم عدد الأنشطة الميدانية؟", user_key="host2:u1")
    assert result["answer"]["status"] == "SUCCESS"
    assert result["answer"]["metrics"]["engagements_total"] == 10
    assert result["answer"]["provenance"]["source_mode"] == "live"


def test_drilldown_returns_live_rows(service):
    result = service.engine.drilldown(
        metric_id="engagements_total",
        user_key="host2:u1",
        dimension="district",
        value="المنصورة",
    )
    assert result["status"] == "SUCCESS"
    assert result["metrics"]["records_total"] >= 1
    assert all(row["district"] == "المنصورة" for row in result["rows"])
    assert result["provenance"]["source_mode"] == "live"


def test_conversations_are_scoped_to_the_user(service):
    first = service.engine.ask(question="كم عدد الأنشطة الميدانية؟", user_key="host2:a")
    conversation_id = first["conversation_id"]
    assert service.repository.get_conversation(conversation_id, user_key="host2:a")
    with pytest.raises(Exception):
        service.repository.get_conversation(conversation_id, user_key="host2:b")


# ─────────────────────────── HTTP authorization ───────────────────────────
def _client(role: str | None) -> TestClient:
    app = FastAPI()
    app.include_router(router_module.router)
    if role is not None:
        principal = OpsHostAdapter().resolve_principal(
            {"user_id": f"u-{role}", "role_name": role, "full_name": role.title()}
        )
        app.dependency_overrides[router_module.current_principal] = lambda: principal
    return TestClient(app)


def test_router_rejects_unauthenticated_requests(service):
    client = _client(None)
    assert client.get("/api/ops-intel/dashboard").status_code == 401
    assert client.post("/api/ops-intel/ask", json={"question": "x"}).status_code == 401


def test_router_role_matrix(service):
    analyst = _client("ANALYST")
    coordinator = _client("COORDINATOR")
    director = _client("DIRECTOR")

    for client in (analyst, coordinator, director):
        assert client.get("/api/ops-intel/dashboard").status_code == 200
        assert client.post(
            "/api/ops-intel/ask", json={"question": "كم عدد الأنشطة الميدانية؟"}
        ).status_code == 200

    # Configuration is director-only.
    for client in (analyst, coordinator):
        assert client.get("/api/ops-intel/owner/approvals").status_code == 403
        assert client.post(
            "/api/ops-intel/owner/approvals", json={"objects": []}
        ).status_code == 403

    assert director.get("/api/ops-intel/owner/approvals").status_code == 200


# ─────────────────────────── core purity ───────────────────────────
def test_core_has_no_host_knowledge():
    core_dir = Path(__file__).resolve().parents[1]
    core_files = [
        "models.py", "contracts.py", "registry.py", "querybuilder.py",
        "analytics.py", "engine.py", "llm.py", "status.py", "secrets.py", "version.py",
    ]
    forbidden = ("eoc", "host_two", "ops_portal", "engagements", "partner_directory", "منطقة")
    for name in core_files:
        source = (core_dir / name).read_text(encoding="utf-8").lower()
        for token in forbidden:
            assert token not in source, f"{name} mentions host-specific token {token!r}"
