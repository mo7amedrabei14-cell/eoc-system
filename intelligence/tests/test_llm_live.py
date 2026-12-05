"""One opt-in live plan check; it never creates or queries an analytics database."""

from __future__ import annotations

import json
import os
import time

import pytest

from intelligence.eoc.registry_factory import build_registry
from intelligence.llm import build_interpreter
from intelligence.models import QueryPlan
from intelligence.settings import EngineSettings


pytestmark = pytest.mark.skipif(
    os.getenv("EOC_LLM_LIVE_TESTS") != "1",
    reason="set EOC_LLM_LIVE_TESTS=1 only after authorizing provider usage",
)


def test_live_gemini_returns_a_locally_validated_plan_only():
    from dotenv import load_dotenv

    load_dotenv()
    settings = EngineSettings()
    provider_name = (settings.llm_provider or "auto").lower()
    api_key_present = bool(
        os.getenv("GEMINI_API_KEY")
        or os.getenv("INTELLIGENCE_LLM_API_KEY")
        or os.getenv("ANTHROPIC_API_KEY")
        or os.getenv("GROQ_API_KEY")
    )
    chain = build_interpreter(settings)
    if not api_key_present or not chain.providers:
        pytest.skip("Configured provider credentials are absent")
    if provider_name not in ("auto", chain.providers[0].key):
        pytest.fail("Configured AI provider and selected provider do not match")

    registry = build_registry()
    catalog = {
        "metrics": [
            {
                "id": "tasks_count",
                "label": "Task count",
                "unit": "tasks",
                "description": "Number of task rows",
                "dataset": "tasks",
            }
        ],
        "dimensions": [
            {
                "id": "branch",
                "label": "Branch",
                "kind": "categorical",
                "description": "Branch assigned to a task",
                "dataset": "tasks",
            }
        ],
        "date_presets": ["this_year", "last_year"],
        "intents": ["KPI_SUMMARY", "BREAKDOWN"],
        "permitted_filter_operators": ["eq", "in"],
    }
    question = "How many tasks were recorded?"
    started = time.perf_counter()
    plan, provider_key, error = chain.interpret(question, catalog, history=[])
    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    diagnostics = chain.diagnostics()

    if provider_key != chain.providers[0].key:
        failure_evidence = {
            "provider": chain.providers[0].key,
            "model": chain.providers[0].model,
            "request_status": "failed",
            "error_category": error or "unknown",
            "question": question,
            "catalog_metric_ids": ["tasks_count"],
            "history_entries": 0,
            "analytics_executed": False,
            "database_accessed": False,
            "duration_ms": duration_ms,
        }
        print(
            "LIVE_PLAN_EVIDENCE "
            + json.dumps(failure_evidence, ensure_ascii=True, sort_keys=True)
        )
        pytest.fail("Live provider request failed; sanitized category=" + (error or "unknown"))
    assert error == ""
    validated = registry.validate_plan(QueryPlan.from_dict(plan), settings=settings)
    assert validated.runnable
    assert diagnostics["connection_status"] == "operational"
    evidence = {
        "provider": provider_key,
        "model": chain.providers[0].model,
        "question": question,
        "catalog_metric_ids": ["tasks_count"],
        "history_entries": 0,
        "validation": "structured schema and static registry passed",
        "plan": plan,
        "analytics_executed": False,
        "database_accessed": False,
        "duration_ms": duration_ms,
    }
    print("LIVE_PLAN_EVIDENCE " + json.dumps(evidence, ensure_ascii=True, sort_keys=True))
