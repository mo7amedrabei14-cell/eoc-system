import json

import pytest

from intelligence.llm import (
    GeminiProvider,
    HeuristicInterpreter,
    InterpreterChain,
    StructuredPlanError,
    requires_classification_clarification,
    sanitize_conversation_history,
    validate_structured_plan,
)
from intelligence.models import QueryPlan
from intelligence.settings import EngineSettings


def _synthetic_google_api_key() -> str:
    """A fake key assembled at runtime: redaction tests need the shape, not a secret."""
    return "AIza" + "Sy" + "Fake" + "Credential" + "0" * 24


class StubProvider:
    key = "test-provider"
    model = "test-model"

    def __init__(self, *, failure=None):
        self.failure = failure

    def available(self):
        return True

    def interpret(self, question, catalog, history=None):
        if self.failure:
            raise self.failure
        return _planner_response()


def _planner_response(
    *,
    metrics=None,
    group_by=None,
    filters=None,
    date_filter=None,
    intent="aggregate",
    sort=None,
):
    analysis_filters = list(filters or [])
    if date_filter:
        analysis_filters.append(date_filter)
    return {
        "schema_version": "1.0",
        "status": "ready",
        "analyses": [
            {
                "id": "A1",
                "intent": intent,
                "metrics": list(["task_count"] if metrics is None else metrics),
                "group_by": list(group_by or []),
                "filters": analysis_filters,
                "sort": sort,
                "include_requested_groups_without_data": False,
                "unresolved_concepts": [],
            }
        ],
        "clarifications": [],
        "unsupported_items": [],
    }


def _history_plan(**kwargs):
    return {
        "role": "assistant",
        "current_plan": _planner_response(**kwargs),
    }

class HistoryProvider(StubProvider):
    def __init__(self):
        super().__init__()
        self.calls = []

    def interpret(self, question, catalog, history=None):
        self.calls.append(
            {
                "question": question,
                "catalog": catalog,
                "history": list(history or []),
            }
        )
        return _planner_response()


def test_heuristic_resolves_follow_up_against_previous_plan(engine):
    interpreter = HeuristicInterpreter()
    catalog = engine.registry.catalog("ar")
    history = [
        {
            "role": "assistant",
            **_history_plan(
                filters=[
                    {"dimension": "branch", "operator": "in", "values": ["القاهرة"]},
                    {
                        "dimension": "task_date",
                        "operator": "between",
                        "start": "2026-01-01",
                        "end": "2026-01-31",
                    },
                ]
            ),
        }
    ]

    plan = interpreter.interpret("والمشاركين؟", catalog, history)

    assert plan["metrics"] == ["participants_total"]
    assert plan["filters"] == [{"field": "branch", "op": "eq", "value": "القاهرة"}]
    assert plan["date_range"]["start"] == "2026-01-01"


def test_heuristic_breakdown_follow_up_inherits_previous_metric(engine):
    interpreter = HeuristicInterpreter()
    history = [
        {
            "role": "assistant",
            **_history_plan(),
        }
    ]

    plan = interpreter.interpret("طب في أي فرع؟", engine.registry.catalog("ar"), history)

    assert plan["intent"] == "BREAKDOWN"
    assert plan["metrics"] == ["tasks_count"]
    assert plan["dimension"] == "branch"


def test_heuristic_comparison_follow_up_inherits_metric_and_resolves_last_month(engine):
    interpreter = HeuristicInterpreter()
    history = [
        {
            "role": "assistant",
            **_history_plan(),
        }
    ]

    plan = interpreter.interpret(
        "طب قارنها بالشهر اللي قبله", engine.registry.catalog("ar"), history
    )

    assert plan["intent"] == "COMPARISON"
    assert plan["metrics"] == ["tasks_count"]
    assert plan["date_range"]["preset"] == "last_month"
    assert plan["comparison"] == {"mode": "previous_period"}


def test_local_heuristic_comparison_without_period_does_not_create_invalid_window(engine):
    plan = HeuristicInterpreter().interpret(
        "قارن الفروع من حيث عدد المهام", engine.registry.catalog("ar"), []
    )

    assert plan["comparison"] is None


def test_local_heuristic_resolves_explicit_year_for_previous_year_comparison(engine):
    plan = HeuristicInterpreter().interpret(
        "قارن عدد المهام في 2025 بالسنة السابقة",
        engine.registry.catalog("ar"),
        [],
    )

    assert plan["date_range"] == {
        "start": "2025-01-01",
        "end": "2025-12-31",
        "preset": None,
    }
    assert plan["comparison"] == {"mode": "previous_year"}


def test_local_structured_plan_rejects_empty_metrics_and_arbitrary_sql():
    with pytest.raises(StructuredPlanError):
        validate_structured_plan(_planner_response(metrics=[]))

    with pytest.raises(StructuredPlanError):
        invalid = _planner_response()
        invalid["sql"] = "SELECT 1"
        validate_structured_plan(invalid)


def test_local_structured_plan_accepts_zero_filter_and_requires_explicit_comparison_period():
    valid = validate_structured_plan(
        _planner_response(
            metrics=["volunteer_count"],
            filters=[{"dimension": "branch", "operator": "in", "values": ["0"]}],
        )
    )
    assert valid["analyses"][0]["filters"][0]["values"] == ["0"]

    with pytest.raises(StructuredPlanError):
        validate_structured_plan(
            _planner_response(
                filters=[{"dimension": "branch", "operator": "equals", "values": ["0"]}]
            )
        )


def test_local_provider_environment_selects_its_configured_model(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_MODEL", "configured-test-model")
    monkeypatch.delenv("INTELLIGENCE_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("INTELLIGENCE_LLM_MODEL", raising=False)

    settings = EngineSettings()

    assert settings.llm_provider == "gemini"
    assert settings.llm_model == "configured-test-model"


def test_local_engine_rejects_invalid_provider_plan_without_defaulting_metrics(engine):
    class InvalidProvider:
        key = "invalid-test-provider"

        def interpret(self, question, catalog, history=None):
            return {"intent": "KPI_SUMMARY", "metrics": []}

    engine.interpreter = InvalidProvider()
    result = engine.ask(question="كم عدد المهام؟", user_key="invalid-plan")

    assert result["answer"]["status"] == "AMBIGUOUS_REQUEST"
    assert result["answer"]["metrics"] == {}
    assert result["answer"]["planner_status"] == "clarification_needed"
    assert result["answer"]["planner_plan"]["schema_version"] == "1.0"
    assert result["answer"]["analyses"] == []
    assert result["interpreter"]["error"] == "invalid_model_output"


def test_local_engine_history_is_ordered_current_message_not_duplicated_and_user_scoped(engine):
    provider = HistoryProvider()
    engine.interpreter = InterpreterChain([provider])

    first = engine.ask(question="كم عدد المهام؟", user_key="history-user-a")
    engine.ask(
        question="في فرع القاهرة؟",
        user_key="history-user-a",
        conversation_id=first["conversation_id"],
    )
    engine.ask(question="كم عدد المهام؟", user_key="history-user-b")

    assert provider.calls[0]["history"] == []
    second_history = provider.calls[1]["history"]
    assert [item["role"] for item in second_history] == ["assistant"]
    assert second_history[0]["current_plan"]["analyses"][0]["metrics"] == ["task_count"]
    assert provider.calls[2]["history"] == []


def test_local_provider_context_excludes_assistant_results_and_record_content(engine):
    provider = HistoryProvider()
    chain = InterpreterChain([provider])
    engine.interpreter = chain

    first = engine.ask(question="كم عدد المهام؟", user_key="privacy-boundary")
    engine.repository.append_message(
        conversation_id=first["conversation_id"],
        user_key="privacy-boundary",
        role="assistant",
        content="tasks_count = 4; CUSTOMER_RECORD_SENTINEL",
        plan=first["answer"]["planner_plan"],
        result={
            "metrics": {"tasks_count": 4},
            "record": "CUSTOMER_RECORD_SENTINEL",
        },
        status="SUCCESS",
    )
    explanation_payloads = []
    chain.explain = lambda payload: explanation_payloads.append(payload) or "not used"

    second = engine.ask(
        question="في فرع القاهرة؟",
        user_key="privacy-boundary",
        conversation_id=first["conversation_id"],
    )

    encoded_request = json.dumps(provider.calls[1], ensure_ascii=False)
    assistant_entries = [
        item for item in provider.calls[1]["history"] if item["role"] == "assistant"
    ]
    assert len(provider.calls) == 2
    assert "CUSTOMER_RECORD_SENTINEL" not in encoded_request
    assert "tasks_count = 4" not in encoded_request
    assert '"result"' not in encoded_request
    assert all("content" not in item and "current_plan" in item for item in assistant_entries)
    assert "examples" not in provider.calls[1]["catalog"]
    assert "mode" not in json.dumps(provider.calls[1]["catalog"])
    assert explanation_payloads == []
    assert second["answer"]["metrics"]["tasks_count"] == 4
    assert not hasattr(GeminiProvider, "explain")
    assert not hasattr(InterpreterChain, "explain")


def test_local_history_keeps_only_the_latest_structured_plan():
    current_plan = _planner_response(
        filters=[
            {"dimension": "branch", "operator": "in", "values": ["Cairo"]},
            {
                "dimension": "task_date",
                "operator": "between",
                "start": "2025-01-01",
                "end": "2025-12-31",
            },
        ]
    )
    history = sanitize_conversation_history(
        [
            {"role": "user", "content": "OLD_CUSTOMER_TEXT_SENTINEL"},
            {
                "role": "assistant",
                "current_plan": _planner_response(),
                "result": {"metrics": {"tasks_count": 91}},
            },
            {"role": "user", "content": "How many tasks in 2025?"},
            {
                "role": "assistant",
                "current_plan": current_plan,
                "content": "tasks_count = 91",
                "result": {"customer_record": "OLD_CUSTOMER_TEXT_SENTINEL"},
            },
        ]
    )

    encoded = json.dumps(history)
    assert [item["role"] for item in history] == ["assistant"]
    assert history[0]["current_plan"] == current_plan
    assert "OLD_CUSTOMER_TEXT_SENTINEL" not in encoded
    assert "91" not in encoded


def test_local_registry_rejects_unapproved_filter_field_before_query(engine):
    class UnsupportedFilterProvider:
        key = "test-provider"

        def interpret(self, question, catalog, history=None):
            return {
                "intent": "KPI_SUMMARY",
                "metrics": ["tasks_count"],
                "filters": [
                    {"field": "customer_record", "op": "eq", "value": "invented"}
                ],
            }

    engine.interpreter = UnsupportedFilterProvider()
    result = engine.ask(question="Count tasks", user_key="invalid-filter")

    assert result["answer"]["status"] == "AMBIGUOUS_REQUEST"
    assert result["answer"]["metrics"] == {}
    assert result["answer"]["provenance"] is None


def test_mock_gemini_prompt_strips_result_and_unapproved_catalog_fields(monkeypatch):
    provider = GeminiProvider("unit-test-provider-key", "unit-test-model")
    assert set(vars(provider)) == {
        "api_key",
        "model",
        "timeout_s",
        "last_token_usage",
    }
    captured = {}
    response = {
        **_planner_response(),
    }

    def fake_generate(prompt, *, json_mode):
        captured["prompt"] = prompt
        captured["json_mode"] = json_mode
        return json.dumps(response)

    monkeypatch.setattr(provider, "_generate", fake_generate)
    plan = provider.interpret(
        "How many tasks were recorded?",
        {
            "metrics": [
                {
                    "id": "tasks_count",
                    "label": "Tasks",
                    "unit": "tasks",
                    "description": "Count task rows",
                    "dataset": "tasks",
                    "customer_record": "CUSTOMER_RECORD_SENTINEL",
                }
            ],
            "dimensions": [],
            "examples": ["CUSTOMER_RECORD_SENTINEL"],
            "private_runtime_state": "CUSTOMER_RECORD_SENTINEL",
        },
        [
            {"role": "user", "content": "Count the tasks"},
            {
                "role": "assistant",
                "content": "tasks_count = 999 CUSTOMER_RECORD_SENTINEL",
                "result": {"metrics": {"tasks_count": 999}},
                "state": {
                    "metrics": ["tasks_count"],
                    "date_range": {"start": None, "end": None, "raw": "CUSTOMER_RECORD_SENTINEL"},
                },
            },
        ],
    )

    assert captured["json_mode"] is True
    assert "CUSTOMER_RECORD_SENTINEL" not in captured["prompt"]
    assert "tasks_count = 999" not in captured["prompt"]
    assert "private_runtime_state" not in captured["prompt"]
    assert "unit-test-provider-key" not in captured["prompt"]
    assert validate_structured_plan(plan)["analyses"][0]["metrics"] == ["task_count"]


def test_local_analytics_runs_without_any_interpreter(engine):
    engine.interpreter = None
    snapshot, _ = engine._snapshot()
    validated = engine.registry.validate_plan(
        QueryPlan(metrics=["tasks_count"]), settings=engine.settings
    )

    result = engine.analytics.run(validated, snapshot)

    assert result.metrics["tasks_count"] == 4
    assert result.provenance.sql_hash


def test_emergency_classification_is_not_inferred():
    assert requires_classification_clarification("كم عدد المهام الطارئة؟")
    assert requires_classification_clarification("How many emergency tasks?")
    assert not requires_classification_clarification("كم عدد المهام؟")


def test_interpreter_diagnostics_distinguish_configured_from_operational():
    chain = InterpreterChain([StubProvider()])
    before = chain.diagnostics()
    assert before["connection_status"] == "not_tested"
    assert before["configured_providers"] == [
        {"provider": "test-provider", "model": "test-model"}
    ]

    plan, provider, _ = chain.interpret("كم عدد المهام؟", {})
    after = chain.diagnostics()

    assert plan["analyses"][0]["metrics"] == ["task_count"]
    assert provider == "test-provider"
    assert after["connection_status"] == "operational"
    assert after["provider"] == "test-provider"
    assert after["model"] == "test-model"
    assert after["last_success_at"]
    assert after["last_latency_ms"] is not None
    assert after["token_usage"] is None


def test_interpreter_diagnostics_show_fallback_after_provider_failure():
    chain = InterpreterChain([StubProvider(failure=TimeoutError())])

    _, provider, error = chain.interpret("كم عدد المهام؟", {})
    diagnostics = chain.diagnostics()

    assert provider == "heuristic"
    assert error == "provider_timeout"
    assert diagnostics["connection_status"] == "fallback"
    assert diagnostics["fallback_active"] is True
    assert diagnostics["last_error_code"] == "provider_timeout"


def test_provider_failure_diagnostics_preserve_sanitized_http_metadata():
    class FakeResponse:
        status_code = 503
        headers = {
            "x-goog-request-id": "req-123",
            "Retry-After": "30",
        }
        url = "https://generativelanguage.googleapis.com/v1beta/models/model:generateContent"

    synthetic_key = _synthetic_google_api_key()

    class FakeGoogleAPIError(Exception):
        code = 503
        status = "UNAVAILABLE"
        message = f"Backend unavailable; x-goog-api-key={synthetic_key}"
        details = {
            "error": {
                "code": 503,
                "status": "UNAVAILABLE",
                "message": message,
            }
        }
        response = FakeResponse()

    chain = InterpreterChain([StubProvider(failure=FakeGoogleAPIError())])
    _, provider, error = chain.interpret("synthetic question", {})
    diagnostics = chain.diagnostics()
    details = diagnostics["last_provider_error"]

    assert provider == "heuristic"
    assert error == "provider_unavailable"
    assert details["exception_class"].endswith(".FakeGoogleAPIError")
    assert details["http_status"] == 503
    assert details["provider_status"] == "UNAVAILABLE"
    assert details["provider_code"] == "503"
    assert details["request_id"] == "req-123"
    assert details["retry_after"] == "30"
    assert details["request_reached_network"] is True
    assert details["response_origin"] == "google"
    assert details["duration_ms"] >= 0
    assert "REDACTED" in details["provider_message"]
    assert synthetic_key not in json.dumps(diagnostics)


@pytest.mark.parametrize(
    ("status_code", "expected_category"),
    [
        (401, "credentials_rejected"),
        (403, "credentials_rejected"),
        (400, "provider_rejected"),
        (404, "model_not_found"),
        (429, "provider_quota_exceeded"),
        (503, "provider_unavailable"),
        (ConnectionError, "network_failure"),
    ],
)
def test_mock_provider_failures_are_distinguished(status_code, expected_category):
    class HTTPStatusError(RuntimeError):
        def __init__(self, status):
            super().__init__("sanitized test failure")
            self.status_code = status

    failure = (
        status_code("network unavailable")
        if isinstance(status_code, type) and issubclass(status_code, Exception)
        else HTTPStatusError(status_code)
    )
    chain = InterpreterChain([StubProvider(failure=failure)])
    _, provider, error = chain.interpret("كم عدد المهام؟", {})

    assert provider == "heuristic"
    assert error == expected_category
    assert chain.diagnostics()["connection_status"] == "fallback"
