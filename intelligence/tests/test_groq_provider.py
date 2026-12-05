import json
import os
from pathlib import Path

import pytest
from pydantic import BaseModel, StrictInt

from intelligence.llm import GroqProvider, SYSTEM_PROMPT, build_interpreter
from intelligence.eoc.registry_factory import build_registry
from intelligence.planner import (
    QueryPlannerResponse,
    load_compact_system_prompt,
    load_system_prompt,
    public_catalog,
    response_to_engine_plans,
    strict_json_schema,
    validate_query_planner_response,
)
from intelligence.settings import EngineSettings


def _plan_payload():
    return {
        "schema_version": "1.0",
        "status": "ready",
        "analyses": [
            {
                "id": "A1",
                "intent": "aggregate",
                "metrics": ["task_count"],
                "group_by": [],
                "filters": [],
                "sort": None,
                "include_requested_groups_without_data": False,
                "unresolved_concepts": [],
            }
        ],
        "clarifications": [],
        "unsupported_items": [],
    }


def _assert_strict_objects(node):
    if isinstance(node, dict):
        if node.get("type") == "object" or isinstance(node.get("properties"), dict):
            properties = node.get("properties", {})
            assert set(node.get("required", [])) == set(properties)
            assert node.get("additionalProperties") is False
        for value in node.values():
            _assert_strict_objects(value)
    elif isinstance(node, list):
        for value in node:
            _assert_strict_objects(value)


def test_compact_prompt_keeps_every_rule_and_drops_only_duplicates():
    full = load_system_prompt()
    compact = load_compact_system_prompt()
    assert 0 < len(compact) < len(full)
    for rule in (
        "CURRENT_PLAN",
        "top_n",
        "rank_scope",
        "clarification_needed",
        "unsupported_items",
        "ATOMIC EXECUTION",
        "Never invent",
    ):
        assert rule in compact, rule
    for duplicate in (
        "BUILT-IN METRICS",
        "STRICT JSON OUTPUT CONTRACT",
        "FINAL INTERNAL VALIDATION",
    ):
        assert duplicate in full
        assert duplicate not in compact


def test_groq_provider_uses_v1_contract_exact_prompt_and_structured_context(monkeypatch):
    captured = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "choices": [{"message": {"content": json.dumps(_plan_payload())}}],
                "usage": {
                    "prompt_tokens": 321,
                    "completion_tokens": 98,
                    "total_tokens": 419,
                    "completion_tokens_details": {"reasoning_tokens": 31},
                },
            }

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr("requests.post", fake_post)
    provider = GroqProvider("test-groq-key")
    result = provider.interpret(
        "How many tasks?",
        {
            "metrics": [
                {"id": "tasks_count", "label": "Tasks", "private_runtime_state": "SENTINEL"},
            ],
            "dimensions": [],
            "private_runtime_state": "SENTINEL",
        },
        history=[
            {"role": "user", "content": "How many tasks?"},
            {
                "role": "assistant",
                "current_plan": _plan_payload(),
                "result": "SENTINEL",
            },
        ],
    )

    assert result["analyses"][0]["metrics"] == ["task_count"]
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer test-groq-key"
    assert captured["json"]["model"] == "openai/gpt-oss-20b"
    # 900 leaves room for gpt-oss hidden reasoning plus the plan itself; 320
    # produced an empty body and HTTP 400 json_validate_failed.
    assert captured["json"]["max_completion_tokens"] == 900
    assert captured["json"]["reasoning_effort"] == "low"
    response_format = captured["json"]["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["strict"] is True
    assert response_format["json_schema"]["name"] == "eoc_query_planner_v1"
    _assert_strict_objects(response_format["json_schema"]["schema"])
    assert set(response_format["json_schema"]["schema"]["properties"]) == {
        "schema_version",
        "status",
        "analyses",
        "clarifications",
        "unsupported_items",
    }

    prompt = json.dumps(captured["json"]["messages"], ensure_ascii=False)
    user_message = captured["json"]["messages"][1]["content"]
    sent_catalog = json.loads(
        user_message.split("APPROVED_SEMANTIC_CATALOG:\n", 1)[1].split(
            "\n\nCURRENT_", 1
        )[0]
    )
    assert set(sent_catalog) == {
        "metrics",
        "dimensions",
        "unavailable_dimensions",
    }
    assert sent_catalog["metrics"] == [{"id": "task_count"}]
    assert sent_catalog["unavailable_dimensions"] == [{"id": "event_name"}]
    # The full prompt is ~7.4k tokens against Groq's 8k TPM cap, so the compact
    # variant is sent; the omitted passages are enforced by the strict schema
    # and by local validation instead.
    assert captured["json"]["messages"][0]["content"] == load_compact_system_prompt()
    assert SYSTEM_PROMPT == (
        Path(__file__).parents[1] / "prompts" / "query_planner_v1.txt"
    ).read_text(encoding="utf-8")
    assert "CURRENT_PLAN" in prompt
    assert "task_count" in prompt
    assert "tasks_count" not in prompt
    assert "unavailable_dimensions" in prompt
    assert "event_name" not in json.dumps(response_format["json_schema"]["schema"])
    assert "SENTINEL" not in prompt
    assert provider.last_token_usage == {
        "input_tokens": 321,
        "output_tokens": 98,
        "total_tokens": 419,
        "reasoning_tokens": 31,
    }


def test_build_interpreter_selects_groq_from_environment(monkeypatch):
    monkeypatch.setenv("INTELLIGENCE_LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    monkeypatch.delenv("INTELLIGENCE_LLM_MODEL", raising=False)

    chain = build_interpreter(EngineSettings())

    assert len(chain.providers) == 1
    assert chain.providers[0].key == "groq"
    assert chain.providers[0].model == "openai/gpt-oss-20b"


def test_v1_groq_schema_is_strict_and_numeric_compatibility_remains_transport_only():
    from intelligence.llm import _GROQ_PLAN_SCHEMA

    def assert_no_overlapping_numeric_union(node):
        if isinstance(node, dict):
            alternatives = node.get("anyOf")
            if isinstance(alternatives, list):
                primitive_types = {
                    option.get("type")
                    for option in alternatives
                    if isinstance(option, dict)
                }
                assert not {"integer", "number"}.issubset(primitive_types)
            for child in node.values():
                assert_no_overlapping_numeric_union(child)
        elif isinstance(node, list):
            for child in node:
                assert_no_overlapping_numeric_union(child)

    assert_no_overlapping_numeric_union(_GROQ_PLAN_SCHEMA)
    assert set(_GROQ_PLAN_SCHEMA["properties"]) == {
        "schema_version",
        "status",
        "analyses",
        "clarifications",
        "unsupported_items",
    }

    class NumericContract(BaseModel):
        count: StrictInt
        mixed: StrictInt | float

    transport_schema = strict_json_schema(NumericContract)
    mixed = transport_schema["properties"]["mixed"]
    assert any(item.get("type") == "number" for item in mixed["anyOf"])
    assert not any(item.get("type") == "integer" for item in mixed["anyOf"])
    with pytest.raises(ValueError):
        NumericContract.model_validate({"count": 1.5, "mixed": 1})


def test_event_name_is_not_advertised_as_an_available_runtime_dimension():
    catalog = public_catalog({})

    assert "event_name" not in {dimension["id"] for dimension in catalog["dimensions"]}
    assert catalog["unavailable_dimensions"] == [
        {
            "id": "event_name",
            "reason": (
                "No safe registry mapping is available in this EOC installation. "
                "Classify requests for event_name as unsupported."
            ),
        }
    ]


@pytest.mark.skipif(
    os.getenv("EOC_RUN_LIVE_GROQ_TEST") != "1" or not os.getenv("GROQ_API_KEY"),
    reason="set EOC_RUN_LIVE_GROQ_TEST=1 and GROQ_API_KEY to run live Groq contract check",
)
def test_live_groq_response_uses_v1_contract_without_running_analytics(monkeypatch):
    import requests

    provider = GroqProvider(os.environ["GROQ_API_KEY"])
    assert provider.key == "groq"
    catalog = build_registry().catalog("en")
    captured = {}
    real_post = requests.post

    def capture_request(url, **kwargs):
        captured["url"] = url
        captured["payload"] = kwargs.get("json")
        return real_post(url, **kwargs)

    monkeypatch.setattr("requests.post", capture_request)
    response = provider.interpret(
        "Task counts by branch and service totals by activity type.",
        catalog,
        history=[],
    )

    validated = validate_query_planner_response(response, catalog)
    request = captured["payload"]
    assert captured["url"] == provider.endpoint
    assert request["messages"][0]["content"] == load_compact_system_prompt()
    assert SYSTEM_PROMPT == load_system_prompt()
    assert SYSTEM_PROMPT == (
        Path(__file__).parents[1] / "prompts" / "query_planner_v1.txt"
    ).read_text(encoding="utf-8")
    schema_request = request["response_format"]["json_schema"]
    assert schema_request["strict"] is True
    assert schema_request["schema"] == strict_json_schema(QueryPlannerResponse, catalog)
    assert validated.schema_version == "1.0"
    assert validated.status == "ready"
    assert len(validated.analyses) == 2
    assert any(
        analysis.metrics == ["task_count"] and analysis.group_by == ["branch"]
        for analysis in validated.analyses
    )
    assert any(
        analysis.metrics == ["service_totals"] and analysis.group_by == ["activity_type"]
        for analysis in validated.analyses
    )

    prepared, unsupported = response_to_engine_plans(
        validated.model_dump(),
        build_registry(),
        EngineSettings(),
        "en",
    )
    assert not unsupported
    assert len(prepared) == len(validated.analyses)
