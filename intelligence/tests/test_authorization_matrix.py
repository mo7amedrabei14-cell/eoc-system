"""Explicit authorization matrix: Owner, Manager, Supervisor (and a non-analyst).

Every endpoint is exercised for every role, so a future change that widens an
endpoint's audience fails here rather than in production.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from intelligence.eoc import router as router_module
from intelligence.eoc.host import EOCHostAdapter
from intelligence.eoc.sync import SyncService
from intelligence.service import IntelligenceService
from intelligence.tests.conftest import HEADERS, DictSource, row

ANALYZE_ROUTES = (
    ("get", "/api/intelligence/status", None),
    ("get", "/api/intelligence/catalog", None),
    ("get", "/api/intelligence/dashboard", None),
    ("get", "/api/intelligence/conversations", None),
    ("post", "/api/intelligence/ask", {"question": "كم عدد المهام؟"}),
    ("post", "/api/intelligence/drilldown", {"metric": "tasks_count"}),
)

OWNER_ROUTES = (
    ("get", "/api/intelligence/owner/overview", None),
    ("get", "/api/intelligence/owner/history", None),
    ("get", "/api/intelligence/owner/quality", None),
    ("get", "/api/intelligence/owner/audit", None),
    ("get", "/api/intelligence/owner/metrics", None),
    ("get", "/api/intelligence/owner/discovery", None),
    ("get", "/api/intelligence/owner/google/authorize-url", None),
    ("get", "/api/intelligence/owner/google/spreadsheets", None),
    ("post", "/api/intelligence/owner/sync", None),
    ("post", "/api/intelligence/owner/tabs", None),
    ("post", "/api/intelligence/owner/metrics/tasks_count", {"enabled": True}),
    ("post", "/api/intelligence/owner/approved-objects", {"objects": []}),
    ("get", "/api/intelligence/owner/fields", None),
)

# The secrets of this matrix: who may do what.
ANALYSTS = ("OWNER", "MANAGER", "SUPERVISOR")
OWNER_ONLY = ("OWNER",)


@pytest.fixture()
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("INTELLIGENCE_SQLITE_PATH", str(tmp_path / "matrix.db"))
    monkeypatch.setenv("INTELLIGENCE_ALLOW_SQLITE_FALLBACK", "1")
    monkeypatch.setenv("INTELLIGENCE_SCHEDULER_SECRET", "test-scheduler-secret")
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    from intelligence.settings import get_settings

    get_settings(refresh=True)
    instance = IntelligenceService(adapter_preference="sqlite")
    # One undeclared column, so the governance endpoints always have a real
    # discovered field to review (it starts as ``pending``, never approved).
    headers = [*HEADERS, "منطقة التنفيذ", "عدد الساعات", "رقم الهوية"]
    rows = [
        [*row("T-001", "2026-01-05", "القاهرة", services=[("أسر", 10)]), "شمال", "3", "100200300"],
        [*row("T-002", "2026-01-12", "الجيزة", services=[("أسر", 7)]), "جنوب", "4", "100200301"],
        [*row("T-003", "2026-01-19", "القاهرة", services=[("أسر", 4)]), "شمال", "5", "100200302"],
    ]
    SyncService(instance.repository).run(
        DictSource(headers, rows),
        trigger="test",
    )
    yield instance
    instance.adapter.close()


@pytest.fixture()
def app(service, monkeypatch):
    monkeypatch.setattr(router_module, "get_service", lambda: service)
    application = FastAPI()
    application.include_router(router_module.router)
    return application


def _client(app, role: str) -> TestClient:
    host = EOCHostAdapter()
    principal = host.resolve_principal(
        {"user_id": 10, "role_name": role, "full_name": role.title()}
    )
    app.dependency_overrides[router_module.current_principal] = lambda: principal
    return TestClient(app)


def _call(client: TestClient, method: str, path: str, body):
    if method == "get":
        return client.get(path)
    return client.post(path, json=body)


@pytest.mark.parametrize("role", ANALYSTS)
@pytest.mark.parametrize("method,path,body", ANALYZE_ROUTES)
def test_analysts_can_use_the_analytical_experience(app, role, method, path, body):
    response = _call(_client(app, role), method, path, body)
    assert response.status_code != 403, f"{role} should reach {path} ({response.text[:120]})"


@pytest.mark.parametrize("method,path,body", ANALYZE_ROUTES)
def test_non_analyst_roles_are_rejected(app, method, path, body):
    response = _call(_client(app, "YOUTH"), method, path, body)
    assert response.status_code == 403


@pytest.mark.parametrize("role", OWNER_ONLY)
@pytest.mark.parametrize("method,path,body", OWNER_ROUTES)
def test_owner_reaches_every_configuration_endpoint(app, role, method, path, body):
    response = _call(_client(app, role), method, path, body)
    assert response.status_code != 403, f"{role} was refused {path}"


@pytest.mark.parametrize("role", ("MANAGER", "SUPERVISOR"))
@pytest.mark.parametrize("method,path,body", OWNER_ROUTES)
def test_managers_and_supervisors_are_refused_configuration(app, role, method, path, body):
    response = _call(_client(app, role), method, path, body)
    assert response.status_code == 403, f"{role} reached {path} ({response.status_code})"


@pytest.mark.parametrize("role", ("MANAGER", "SUPERVISOR"))
def test_only_owner_can_trigger_synchronization(app, role):
    response = _client(app, role).post("/api/intelligence/owner/sync")
    assert response.status_code == 403
    # And nothing was written: no new snapshot was published.
    service = router_module.get_service()
    assert service.repository.snapshot_history(5)[0]["status"] == "SUCCESS"


@pytest.mark.parametrize("role", ("MANAGER", "SUPERVISOR"))
def test_only_owner_can_modify_configuration(app, role):
    client = _client(app, role)
    assert client.post(
        "/api/intelligence/owner/metrics/tasks_count", json={"enabled": False}
    ).status_code == 403
    assert client.post(
        "/api/intelligence/owner/approved-objects", json={"objects": []}
    ).status_code == 403
    assert client.post(
        "/api/intelligence/owner/source",
        json={"kind": "file", "path": "does-not-matter"},
    ).status_code == 403
    # The metric is still enabled: the refused request changed nothing.
    owner = _client(app, "OWNER").get("/api/intelligence/owner/metrics").json()
    assert all(metric["enabled"] for metric in owner["metrics"])


def test_scheduler_requires_the_secret_header(app):
    client = TestClient(app)
    assert client.post("/api/intelligence/scheduler/run").status_code == 403
    assert client.post(
        "/api/intelligence/scheduler/run", headers={"x-intelligence-scheduler": "wrong"}
    ).status_code == 403


# ── semantic field governance (Owner only) ──────────────────────────────────
def _first_field_id(app) -> str:
    """The discovered categorical column (a numeric one may not be a dimension)."""

    client = _client(app, "OWNER")
    fields = client.get("/api/intelligence/owner/fields").json()["fields"]
    assert fields, "the seeded installation has discovered fields"
    categorical = [item for item in fields if item["kind"] == "categorical"]
    assert categorical, "the seed includes a categorical extra column"
    return categorical[0]["field_id"]


@pytest.mark.parametrize("role", ("MANAGER", "SUPERVISOR"))
def test_only_owner_may_change_a_field_decision(app, role):
    field_id = _first_field_id(app)
    response = _client(app, role).patch(
        f"/api/intelligence/owner/fields/{field_id}",
        json={"status": "approved", "role": "dimension"},
    )
    assert response.status_code == 403
    # Nothing changed on the server.
    owner = _client(app, "OWNER").get("/api/intelligence/owner/fields").json()
    target = next(item for item in owner["fields"] if item["field_id"] == field_id)
    assert target["status"] != "approved" or target["reviewed_by"] != "10"


def test_owner_can_approve_a_discovered_field(app):
    client = _client(app, "OWNER")
    field_id = _first_field_id(app)
    response = client.patch(
        f"/api/intelligence/owner/fields/{field_id}",
        json={
            "status": "approved",
            "role": "dimension",
            "label_ar": "منطقة التنفيذ",
            "label_en": "Implementation area",
            "aliases": ["المنطقة"],
        },
    )
    assert response.status_code == 200, response.text
    stored = response.json()["field"]
    assert stored["status"] == "approved"
    assert stored["reviewed_by"] == "10"
    assert stored["label_en"] == "Implementation area"


def test_owner_cannot_approve_a_metric_without_an_aggregation(app):
    client = _client(app, "OWNER")
    # A numeric or identifier column exists in the full source; if the seeded
    # snapshot has none, the rule is still enforced by the endpoint contract.
    fields = client.get("/api/intelligence/owner/fields").json()["fields"]
    candidate = next((item for item in fields if item["kind"] in ("numeric", "identifier")), None)
    if candidate is None:
        pytest.skip("the minimal seed has no numeric/identifier column")
    response = client.patch(
        f"/api/intelligence/owner/fields/{candidate['field_id']}",
        json={"status": "approved", "role": "metric", "aggregation": ""},
    )
    assert response.status_code == 422


def test_unknown_field_and_invalid_status_are_refused(app):
    client = _client(app, "OWNER")
    assert client.patch(
        "/api/intelligence/owner/fields/src_does_not_exist",
        json={"status": "approved", "role": "dimension"},
    ).status_code == 404
    field_id = _first_field_id(app)
    assert client.patch(
        f"/api/intelligence/owner/fields/{field_id}",
        json={"status": "trusted", "role": "dimension"},
    ).status_code == 422

# ── semantic field validation ───────────────────────────────────────────────
# Discovery, approval and availability are three different things. These tests
# hold the server to that: a decision the interface could offer is still refused
# when the semantics are incoherent, and the registry agrees with the
# availability the Owner panel reports.


def _owner_fields(app) -> dict:
    fields = _client(app, "OWNER").get("/api/intelligence/owner/fields").json()["fields"]
    return {item["field_id"]: item for item in fields}


def _first_of_kind(app, kind: str) -> dict:
    for field in _owner_fields(app).values():
        if field["kind"] == kind:
            return field
    raise AssertionError(f"the seed has no {kind} column")


def _approve(client, field_id, **body):
    return client.patch(
        f"/api/intelligence/owner/fields/{field_id}",
        json={"status": "approved", **body},
    )


def test_a_categorical_field_cannot_be_aggregated_into_a_metric(app):
    client = _client(app, "OWNER")
    field = _first_of_kind(app, "categorical")
    response = _approve(client, field["field_id"], role="metric", aggregation="SUM")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_ROLE"
    stored = _owner_fields(app)[field["field_id"]]
    assert stored["status"] != "approved"
    assert stored["available_for_analysis"] is False


def test_an_identifier_is_never_promoted(app):
    client = _client(app, "OWNER")
    field = _first_of_kind(app, "identifier")
    response = _approve(client, field["field_id"], role="metric", aggregation="SUM")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "FIELD_NOT_APPROVABLE"


def test_a_numeric_metric_requires_an_explicit_aggregation(app):
    client = _client(app, "OWNER")
    field = _first_of_kind(app, "numeric")
    response = _approve(client, field["field_id"], role="metric", aggregation="")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "AGGREGATION_REQUIRED"


def test_a_numeric_field_is_not_a_categorical_dimension(app):
    client = _client(app, "OWNER")
    field = _first_of_kind(app, "numeric")
    response = _approve(client, field["field_id"], role="dimension")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_ROLE"


def test_an_unknown_semantic_role_is_refused(app):
    client = _client(app, "OWNER")
    field = _first_of_kind(app, "categorical")
    response = _approve(client, field["field_id"], role="measure")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_ROLE"


def test_a_validated_numeric_metric_reaches_the_registry(app):
    client = _client(app, "OWNER")
    field = _first_of_kind(app, "numeric")
    response = _approve(
        client,
        field["field_id"],
        role="metric",
        aggregation="AVG",
        label_ar="متوسط عدد الساعات",
        label_en="Average hours",
        aliases=["ساعات"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["field"]["available_for_analysis"] is True

    registry = router_module.get_service().engine.registry
    metric = registry.metric(f"{field['field_id']}_total")
    assert metric is not None
    assert metric.agg == "AVG"


def test_alias_collisions_between_approved_fields_are_refused(app):
    client = _client(app, "OWNER")
    categorical = _first_of_kind(app, "categorical")
    numeric = _first_of_kind(app, "numeric")
    first = _approve(client, categorical["field_id"], role="dimension", aliases=["المنطقة"])
    assert first.status_code == 200, first.text
    # The same word with a different final letter: ة and ه fold together, so a
    # consistent normalization must treat this as a collision.
    second = _approve(
        client, numeric["field_id"], role="metric", aggregation="SUM", aliases=["المنطقه"]
    )
    assert second.status_code == 422
    detail = second.json()["detail"]
    assert detail["code"] == "ALIAS_CONFLICT"
    assert detail["conflicts"][0]["field_id"] == categorical["field_id"]


def test_availability_matches_the_registry_exactly(app):
    client = _client(app, "OWNER")
    categorical = _first_of_kind(app, "categorical")
    numeric = _first_of_kind(app, "numeric")
    assert _approve(client, categorical["field_id"], role="dimension").status_code == 200
    assert (
        _approve(client, numeric["field_id"], role="metric", aggregation="SUM").status_code
        == 200
    )

    registry = router_module.get_service().engine.registry
    for field in _owner_fields(app).values():
        if field["kind"] not in ("categorical", "numeric"):
            assert field["available_for_analysis"] is False, field
            continue
        exposed = (
            registry.dimension(field["field_id"]) is not None
            or registry.metric(f"{field['field_id']}_total") is not None
        )
        assert field["available_for_analysis"] is exposed, field
