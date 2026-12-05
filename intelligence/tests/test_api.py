"""HTTP surface tests using FastAPI's TestClient.

Authentication is overridden because the host database is not required for these
tests; the router's authorization logic (capabilities) is exercised unchanged.
"""

from __future__ import annotations

import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from intelligence.eoc import router as router_module
from intelligence.eoc.host import EOCHostAdapter
from intelligence.eoc.sync import SyncService
from intelligence.service import IntelligenceService
from intelligence.tests.conftest import HEADERS, DictSource


@pytest.fixture()
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("INTELLIGENCE_SQLITE_PATH", str(tmp_path / "api.db"))
    monkeypatch.setenv("INTELLIGENCE_ALLOW_SQLITE_FALLBACK", "1")
    monkeypatch.setenv("INTELLIGENCE_ENCRYPTION_KEY", "test-encryption-key")
    monkeypatch.setenv("INTELLIGENCE_SCHEDULER_SECRET", "test-scheduler-secret")
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    for key in (
        "GEMINI_API_KEY",
        "INTELLIGENCE_LLM_API_KEY",
        "ANTHROPIC_API_KEY",
        "GROQ_API_KEY",
        "INTELLIGENCE_LLM_PROVIDER",
        "AI_PROVIDER",
    ):
        monkeypatch.delenv(key, raising=False)
    from intelligence.settings import get_settings

    get_settings(refresh=True)
    instance = IntelligenceService(adapter_preference="sqlite")
    SyncService(instance.repository).run(DictSource(HEADERS, _rows()), trigger="test")
    yield instance
    instance.adapter.close()


def _rows():
    from intelligence.tests.conftest import row

    return [
        row("T-001", "2026-01-05", "القاهرة", services=[("أسر", 10), ("أطفال", 5)], notes="MN - 001"),
        row("T-002", "2026-01-12", "الجيزة", services=[("أسر", 7)]),
        row("T-003", "2026-02-03", "القاهرة", services=[("أطفال", 3)]),
    ]


@pytest.fixture()
def owners():
    host = EOCHostAdapter()
    return {
        "owner": host.resolve_principal({"user_id": 1, "role_name": "OWNER", "full_name": "المالك"}),
        "supervisor": host.resolve_principal({"user_id": 2, "role_name": "SUPERVISOR", "full_name": "مشرف"}),
        "youth": host.resolve_principal({"user_id": 3, "role_name": "YOUTH", "full_name": "شباب"}),
    }


@pytest.fixture()
def app(service, monkeypatch):
    monkeypatch.setattr(router_module, "get_service", lambda: service)
    application = FastAPI()
    application.include_router(router_module.router)
    return application


def client_for(app, principal=None):
    if principal is not None:
        app.dependency_overrides[router_module.current_principal] = lambda: principal
    return TestClient(app)


# ─────────────────────────── auth ───────────────────────────
def test_unauthenticated_request_is_rejected(app):
    client = TestClient(app)
    response = client.get("/api/intelligence/dashboard")
    assert response.status_code in (401, 403)


def test_supervisor_can_analyze(app, owners):
    client = client_for(app, owners["supervisor"])
    assert client.get("/api/intelligence/dashboard").status_code == 200
    assert client.get("/api/intelligence/catalog").status_code == 200
    assert client.post("/api/intelligence/ask", json={"question": "كم عدد المهام؟"}).status_code == 200
    assert client.post("/api/intelligence/drilldown", json={"metric": "tasks_count"}).status_code == 200


def test_ask_stream_reports_progress_without_exposing_partial_results(app, owners):
    client = client_for(app, owners["supervisor"])
    response = client.post(
        "/api/intelligence/ask/stream",
        json={"question": "كم عدد المهام؟"},
    )

    assert response.status_code == 200
    events = [
        json.loads(line.removeprefix("data: ").strip())
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    progress = [event for event in events if event["type"] == "progress"]
    completed = [event for event in events if event["type"] == "complete"]

    assert [event["stage"] for event in progress][:3] == [
        "accepted",
        "planning",
        "validating",
    ]
    assert any(event["stage"] == "analysis_completed" for event in progress)
    assert all("result" not in event for event in progress)
    assert len(completed) == 1
    assert completed[0]["result"]["answer"]["planner_status"] == "ready"


def test_supervisor_cannot_configure(app, owners):
    client = client_for(app, owners["supervisor"])
    assert client.get("/api/intelligence/owner/overview").status_code == 403
    assert client.get("/api/intelligence/owner/history").status_code == 403
    assert client.post("/api/intelligence/owner/sync").status_code == 403
    assert client.get("/api/intelligence/owner/audit").status_code == 403
    assert client.get("/api/intelligence/owner/discovery").status_code == 403
    assert client.post("/api/intelligence/owner/metrics/tasks_count", json={"enabled": False}).status_code == 403
    assert client.get("/api/intelligence/owner/glossary").status_code == 403
    assert client.post("/api/intelligence/owner/glossary", json={
        "source_dataset": "tasks",
        "canonical_dimension": "activity_classification",
        "canonical_value": "طارئ",
        "canonical_phrase": "المهام الطارئة",
    }).status_code == 403


def test_role_without_capabilities_is_rejected(app, owners):
    client = client_for(app, owners["youth"])
    assert client.get("/api/intelligence/dashboard").status_code == 403


def test_owner_can_reach_configuration(app, owners):
    client = client_for(app, owners["owner"])
    overview = client.get("/api/intelligence/owner/overview")
    assert overview.status_code == 200
    nlu = overview.json()["nlu"]
    # There is no provider to configure: the analyzer is local and offline.
    assert nlu["network_used"] is False
    assert nlu["offline_capable"] is True
    assert nlu["model"] is None
    assert client.get("/api/intelligence/owner/history").status_code == 200
    assert client.get("/api/intelligence/owner/quality").status_code == 200
    assert client.get("/api/intelligence/owner/metrics").status_code == 200
    assert client.get("/api/intelligence/owner/discovery").status_code == 200


def test_owner_approves_scoped_glossary_entry_and_reads_revision_history(app, owners):
    client = client_for(app, owners["owner"])
    created = client.post("/api/intelligence/owner/glossary", json={
        "source_dataset": "tasks",
        "canonical_dimension": "activity_classification",
        "canonical_value": "طارئ",
        "canonical_phrase": "المهام الطارئة",
        "aliases": ["emergency tasks", "مهام طارئة"],
        "language": "ar",
        "is_active": True,
    })
    assert created.status_code == 200
    body = created.json()
    definition = body["definition"]
    assert body["scope"] == "workspace"
    assert definition["revision"] == 1
    assert definition["approved_by"] == owners["owner"].subject

    revised = client.post("/api/intelligence/owner/glossary", json={
        "entry_id": definition["entry_id"],
        "source_dataset": "tasks",
        "canonical_dimension": "activity_classification",
        "canonical_value": "طارئ",
        "canonical_phrase": "المهام الطارئة",
        "aliases": ["emergency tasks"],
        "language": "ar",
        "is_active": False,
    })
    assert revised.status_code == 200
    assert revised.json()["definition"]["revision"] == 2
    listed = client.get("/api/intelligence/owner/glossary").json()["definitions"]
    assert listed[0]["is_active"] is False
    history = client.get(f"/api/intelligence/owner/glossary/{definition['entry_id']}/revisions")
    assert history.status_code == 200
    assert [item["revision"] for item in history.json()["revisions"]] == [2, 1]


def test_owner_glossary_rejects_unapproved_or_non_categorical_mappings(app, owners):
    client = client_for(app, owners["owner"])
    response = client.post("/api/intelligence/owner/glossary", json={
        "source_dataset": "tasks",
        "canonical_dimension": "task_date",
        "canonical_value": "2026-11-01",
        "canonical_phrase": "November emergency tasks",
    })
    assert response.status_code == 422


# ─────────────────────────── analysis ───────────────────────────
def test_dashboard_payload_shape(app, owners):
    client = client_for(app, owners["supervisor"])
    payload = client.get("/api/intelligence/dashboard").json()
    assert payload["status"] == "SUCCESS"
    assert len(payload["kpis"]) == 5
    assert {kpi["id"] for kpi in payload["kpis"]} == {
        "tasks_count", "participants_total", "volunteers_total",
        "non_volunteers_total", "service_counts_total",
    }
    values = {kpi["id"]: kpi["value"] for kpi in payload["kpis"]}
    assert values["tasks_count"] == 3
    assert values["service_counts_total"] == 25  # 10 + 5 + 7 + 3


def test_dashboard_query_filters(app, owners):
    client = client_for(app, owners["supervisor"])
    payload = client.get("/api/intelligence/dashboard?filter=branch=القاهرة").json()
    values = {kpi["id"]: kpi["value"] for kpi in payload["kpis"]}
    assert values["tasks_count"] == 2
    assert values["service_counts_total"] == 18


def test_ask_persists_conversation(app, owners):
    client = client_for(app, owners["supervisor"])
    first = client.post("/api/intelligence/ask", json={"question": "كم عدد المهام؟"}).json()
    conversation_id = first["conversation_id"]
    assert first["answer"]["metrics"]["tasks_count"] == 3

    second = client.post(
        "/api/intelligence/ask",
        json={"question": "والمشاركين؟", "conversation_id": conversation_id},
    ).json()
    assert second["conversation_id"] == conversation_id

    messages = client.get(f"/api/intelligence/conversations/{conversation_id}").json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant"]


def test_ask_api_returns_multiple_planner_analyses(app, service, owners):
    class MultiAnalysisPlanner:
        key = "test-multi-planner"

        def interpret(self, question, catalog, history=None):
            return {
                "schema_version": "1.0",
                "status": "ready",
                "analyses": [
                    {
                        "id": "A1",
                        "intent": "aggregate",
                        "metrics": ["task_count"],
                        "group_by": ["branch"],
                        "filters": [],
                        "sort": None,
                        "include_requested_groups_without_data": False,
                        "unresolved_concepts": [],
                    },
                    {
                        "id": "A2",
                        "intent": "aggregate",
                        "metrics": ["service_totals"],
                        "group_by": ["category"],
                        "filters": [],
                        "sort": None,
                        "include_requested_groups_without_data": False,
                        "unresolved_concepts": [],
                    },
                ],
                "clarifications": [],
                "unsupported_items": [],
            }

    service.engine.interpreter = MultiAnalysisPlanner()
    client = client_for(app, owners["supervisor"])

    response = client.post(
        "/api/intelligence/ask",
        json={"question": "Tasks by branch and services by category"},
    )

    assert response.status_code == 200
    answer = response.json()["answer"]
    assert [analysis["id"] for analysis in answer["analyses"]] == ["A1", "A2"]
    assert answer["analyses"][0]["result"]["series"]
    assert answer["analyses"][1]["result"]["series"]


def test_conversations_are_not_readable_across_users(app, owners):
    from intelligence.eoc.host import EOCHostAdapter

    owner_client = client_for(app, owners["supervisor"])
    conversation_id = owner_client.post(
        "/api/intelligence/ask", json={"question": "كم عدد المهام؟"}
    ).json()["conversation_id"]

    other = EOCHostAdapter().resolve_principal({"user_id": 99, "role_name": "MANAGER"})
    other_client = client_for(app, other)
    assert other_client.get(f"/api/intelligence/conversations/{conversation_id}").status_code == 404
    cross_user_ask = other_client.post(
        "/api/intelligence/ask",
        json={"question": "والمشاركين؟", "conversation_id": conversation_id},
    )
    assert cross_user_ask.status_code == 404
    owner_client = client_for(app, owners["supervisor"])
    owner_messages = owner_client.get(f"/api/intelligence/conversations/{conversation_id}")
    assert owner_messages.status_code == 200, owner_messages.text
    assert len(owner_messages.json()["messages"]) == 2


# ─────────────────────────── owner configuration ───────────────────────────
def test_owner_can_toggle_metric_and_it_affects_answers(app, owners):
    client = client_for(app, owners["owner"])
    payload = client.get("/api/intelligence/catalog").json()
    assert any(metric["id"] == "indirect_beneficiaries_total" for metric in payload["metrics"])

    assert client.post(
        "/api/intelligence/owner/metrics/indirect_beneficiaries_total",
        json={"enabled": False},
    ).status_code == 200

    payload = client.get("/api/intelligence/catalog").json()
    assert not any(metric["id"] == "indirect_beneficiaries_total" for metric in payload["metrics"])

    answer = client.post(
        "/api/intelligence/ask", json={"question": "كم المستفيدين غير المباشرين؟"}
    ).json()["answer"]
    assert answer["status"] in ("UNSUPPORTED_METRIC", "AMBIGUOUS_REQUEST")


def test_invalid_spreadsheet_id_is_rejected(app, owners):
    client = client_for(app, owners["owner"])
    response = client.post(
        "/api/intelligence/owner/source",
        json={"kind": "google_sheets", "spreadsheet_id": "bad id!", "tab": "Final EOC"},
    )
    assert response.status_code == 422


def test_source_with_missing_file_is_rejected(app, owners):
    client = client_for(app, owners["owner"])
    response = client.post(
        "/api/intelligence/owner/source",
        json={"kind": "file", "path": "does/not/exist.csv"},
    )
    assert response.status_code == 422


def test_google_oauth_url_requires_credentials(app, owners):
    client = client_for(app, owners["owner"])
    response = client.get("/api/intelligence/owner/google/authorize-url")
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "GOOGLE_NOT_CONFIGURED"


def test_scheduler_requires_secret(app):
    client = TestClient(app)
    assert client.post("/api/intelligence/scheduler/run").status_code == 403
    assert client.post(
        "/api/intelligence/scheduler/run", headers={"x-intelligence-scheduler": "wrong"}
    ).status_code == 403


def test_scheduler_sync_without_source_reports_configuration_error(app):
    client = TestClient(app)
    response = client.post(
        "/api/intelligence/scheduler/run", headers={"x-intelligence-scheduler": "test-scheduler-secret"}
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "CONFIGURATION_ERROR"


def test_dashboard_reports_its_own_latency_and_cache_state(app, owners):
    client = client_for(app, owners["supervisor"])
    first = client.get("/api/intelligence/dashboard")
    second = client.get("/api/intelligence/dashboard")
    assert first.status_code == 200 and second.status_code == 200
    assert first.headers.get("cache-control", "").startswith("private")
    assert first.json()["performance"]["cache"] == "miss"
    assert second.json()["performance"]["cache"] == "hit"
    assert second.json()["performance"]["total_ms"] >= 0


def test_voice_status_requires_analyze_capability(app, owners):
    assert TestClient(app).get("/api/intelligence/voice/status").status_code in (401, 403)
    payload = client_for(app, owners["supervisor"]).get("/api/intelligence/voice/status").json()
    assert "provider" in payload and "available" in payload
    assert "transmits_audio_externally" in payload
    assert "requires_external_consent" in payload
    assert "api_key" not in json.dumps(payload).lower()


def test_voice_transcription_reports_unavailable_provider(app, owners):
    client = client_for(app, owners["supervisor"])
    response = client.post(
        "/api/intelligence/voice/transcribe",
        content=b"fake-audio",
        headers={"Content-Type": "audio/webm"},
    )
    # The test environment has no transcription provider configured; the request
    # must say so rather than return an invented transcript.
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "VOICE_TRANSCRIPTION_UNAVAILABLE"


def test_external_voice_transcription_requires_consent_before_provider_call(
    app, service, owners, monkeypatch
):
    monkeypatch.setattr(
        service.settings,
        "voice_transcription_status",
        lambda: {
            "provider": "groq",
            "available": True,
            "transmits_audio_externally": True,
            "requires_external_consent": True,
        },
    )
    calls = []

    def transcribe(*args, **kwargs):
        calls.append((args, kwargs))
        return {"text": "not expected"}

    monkeypatch.setattr("intelligence.voice.transcribe", transcribe)
    response = client_for(app, owners["supervisor"]).post(
        "/api/intelligence/voice/transcribe",
        content=b"recorded audio",
        headers={"Content-Type": "audio/webm"},
    )

    assert response.status_code == 428
    assert response.json()["detail"]["code"] == "VOICE_EXTERNAL_CONSENT_REQUIRED"
    assert calls == []


def test_external_voice_transcription_runs_after_explicit_consent(
    app, service, owners, monkeypatch
):
    monkeypatch.setattr(
        service.settings,
        "voice_transcription_status",
        lambda: {
            "provider": "groq",
            "available": True,
            "transmits_audio_externally": True,
            "requires_external_consent": True,
        },
    )
    calls = []

    def transcribe(_settings, **kwargs):
        calls.append(kwargs)
        return {"text": "count tasks"}

    monkeypatch.setattr("intelligence.voice.transcribe", transcribe)
    response = client_for(app, owners["supervisor"]).post(
        "/api/intelligence/voice/transcribe",
        content=b"recorded audio",
        headers={
            "Content-Type": "audio/webm",
            "X-Voice-External-Consent": "true",
        },
    )

    assert response.status_code == 200
    assert response.json()["text"] == "count tasks"
    assert len(calls) == 1
    assert calls[0]["data"] == b"recorded audio"


def test_voice_endpoint_rejects_non_audio(app, owners):
    client = client_for(app, owners["supervisor"])
    response = client.post(
        "/api/intelligence/voice/transcribe",
        content=b"not audio",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422


def test_status_hides_owner_details_from_supervisor(app, owners):
    supervisor = client_for(app, owners["supervisor"])
    payload = supervisor.get("/api/intelligence/status").json()
    assert "settings" not in payload

    owner = client_for(app, owners["owner"])
    payload = owner.get("/api/intelligence/status").json()
    assert "settings" in payload
