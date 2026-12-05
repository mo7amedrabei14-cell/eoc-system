"""Follow-up operations, provider failure handling, and voice provider parity."""

from __future__ import annotations

import pytest

from intelligence.eoc.registry_factory import build_registry
from intelligence.llm import HeuristicInterpreter
from intelligence.settings import EngineSettings
from intelligence.status import Status
from intelligence.tests.conftest import make_engine
from intelligence.voice import _api_key


class UnavailableInterpreter:
    """A configured provider that fails on every request (quota / timeout)."""

    key = "groq"
    providers = ()

    def interpret(self, question, catalog, history=None):
        return None, "provider_unavailable", "quota_exceeded"


def _engine_with(adapter, repository, settings, interpreter):
    return make_engine(adapter, repository, settings, interpreter=interpreter)


def test_follow_up_changes_only_the_period(engine):
    first = engine.ask(question="عدد المهام في نوفمبر 2026 حسب الفرع", user_key="period")
    assert first["answer"]["metrics"]["tasks_count"] == 0  # fixture has no November rows

    second = engine.ask(
        question="خليها أكتوبر بدل نوفمبر",
        user_key="period",
        conversation_id=first["conversation_id"],
    )
    answer = second["answer"]
    assert second["interpreter"]["provider"] == "local_followup_resolver"
    assert answer["plan"]["metrics"] == ["tasks_count"]
    assert answer["plan"]["group_by"] == ["branch"]
    assert answer["plan"]["date_range"]["start"] == "2026-10-01"
    assert answer["plan"]["date_range"]["end"] == "2026-10-31"


def test_follow_up_adds_grouping_without_losing_the_metric(engine):
    first = engine.ask(question="عدد المهام في 2026", user_key="grouping")
    assert first["answer"]["plan"]["group_by"] == []

    second = engine.ask(
        question="قسمها حسب الفرع",
        user_key="grouping",
        conversation_id=first["conversation_id"],
    )
    answer = second["answer"]
    assert second["interpreter"]["provider"] == "local_followup_resolver"
    assert answer["plan"]["metrics"] == ["tasks_count"]
    assert answer["plan"]["group_by"] == ["branch"]
    assert answer["plan"]["date_range"]["start"] == "2026-01-01"


def test_follow_up_top_n_keeps_metric_and_grouping(engine):
    first = engine.ask(question="عدد المهام حسب الفرع", user_key="topn")

    second = engine.ask(
        question="اعرض أعلى 2 فروع",
        user_key="topn",
        conversation_id=first["conversation_id"],
    )
    answer = second["answer"]
    assert second["interpreter"]["provider"] == "local_followup_resolver"
    assert answer["plan"]["top_n"] == 2
    assert answer["plan"]["sort_metric"] == "tasks_count"
    assert answer["plan"]["order"] == "desc"
    assert len(answer["series"]) == 2


def test_provider_failure_preserves_the_previous_plan(adapter, repository, settings):
    engine = _engine_with(adapter, repository, settings, HeuristicInterpreter())
    first = engine.ask(question="عدد المهام في 2026 حسب الفرع", user_key="outage")
    previous_plan = first["answer"]["planner_plan"]

    engine.interpreter = UnavailableInterpreter()
    second = engine.ask(
        question="وكمان عدد المشاركين؟",
        user_key="outage",
        conversation_id=first["conversation_id"],
    )
    answer = second["answer"]

    assert answer["status"] == Status.PROVIDER_UNAVAILABLE.value
    assert answer["retryable"] is True
    assert answer["metrics"] == {}
    assert answer["planner_plan"] == previous_plan
    assert second["interpreter"]["provider"] == "provider_unavailable"


def test_voice_status_matches_the_key_that_would_be_used(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.delenv("INTELLIGENCE_LLM_API_KEY", raising=False)
    monkeypatch.delenv("INTELLIGENCE_VOICE_TRANSCRIPTION_PROVIDER", raising=False)
    monkeypatch.delenv("INTELLIGENCE_LLM_PROVIDER", raising=False)
    settings = EngineSettings()
    assert settings.voice_transcription_status()["available"] is True
    assert _api_key(settings) == "test-groq-key"

    monkeypatch.delenv("GROQ_API_KEY")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("INTELLIGENCE_LLM_API_KEY", "test-gemini-shared-key")
    monkeypatch.delenv("INTELLIGENCE_LLM_PROVIDER", raising=False)
    gemini_settings = EngineSettings()
    # A shared LLM key with no explicit Groq selection is not a Groq key.
    assert gemini_settings.voice_transcription_status()["available"] is False
    assert _api_key(gemini_settings) == ""

    monkeypatch.setenv("INTELLIGENCE_LLM_PROVIDER", "groq")
    monkeypatch.setenv("INTELLIGENCE_VOICE_TRANSCRIPTION_PROVIDER", "groq")
    groq_settings = EngineSettings()
    assert groq_settings.voice_transcription_status()["available"] is True
    assert _api_key(groq_settings) == "test-gemini-shared-key"
