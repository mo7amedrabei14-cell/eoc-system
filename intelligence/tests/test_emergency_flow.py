"""End-to-end emergency-task scenario through ``engine.ask``.

The question "عدد المهام الطارئة لشهر نوفمبر سنة 2026" has no approved business
definition, so the engine must ask one specific clarification, execute nothing,
and then resolve the answer against the correct dimension while keeping the
metric and the November 2026 window.

Rows are chosen so a wrong mapping is visible:

* classification "طارئ" in November: EM-1, EM-2, EM-5 -> 3 tasks.
* activity_type "طارئ" but classification "عادي": EM-6 -> would count 1 if the
  filter reached the wrong field.
* classification "طارئ" outside November: EM-4 -> must not be counted.
"""

from __future__ import annotations

from intelligence.eoc.sync import SyncService
from intelligence.llm import HeuristicInterpreter
from intelligence.status import Status
from intelligence.tests.conftest import DictSource, HEADERS, make_engine, row

EMERGENCY = ("طارئ", "إسعاف", "نقل", "إغاثي", "طبي", "قافلة")
NORMAL = ("عادي", "توزيع", "شنط غذائية", "إغاثي", "غذائي", "قافلة")
EMERGENCY_TYPE_ONLY = ("عادي", "طارئ", "نقل", "إغاثي", "طبي", "قافلة")


def _rows():
    return [
        row("EM-1", "2026-11-05", "القاهرة", levels=EMERGENCY),
        row("EM-2", "2026-11-20", "الجيزة", levels=EMERGENCY),
        row("EM-5", "2026-11-10", "الإسكندرية", levels=EMERGENCY),
        row("EM-3", "2026-11-25", "القاهرة", levels=NORMAL),
        row("EM-6", "2026-11-12", "القاهرة", levels=EMERGENCY_TYPE_ONLY),
        row("EM-4", "2026-10-31", "القاهرة", levels=EMERGENCY),
    ]


def _engine(adapter, repository, settings):
    assert SyncService(repository).run(
        DictSource(HEADERS, _rows()), trigger="test-emergency"
    ).ok
    return make_engine(
        adapter, repository, settings, interpreter=HeuristicInterpreter()
    )


def _danger_answer(engine, user_key: str, conversation_id: str | None = None):
    return engine.ask(
        question="عدد المهام الطارئة لشهر نوفمبر سنة 2026",
        user_key=user_key,
        conversation_id=conversation_id,
    )


def test_emergency_question_asks_one_clarification_and_executes_nothing(
    adapter, repository, settings
):
    engine = _engine(adapter, repository, settings)

    result = _danger_answer(engine, "em-clarify")
    answer = result["answer"]

    assert answer["planner_status"] == "clarification_needed"
    assert answer["metrics"] == {}
    assert answer["analyses"][0]["result"] is None
    assert answer["status"] == Status.AMBIGUOUS_REQUEST.value

    plan = answer["planner_plan"]
    analysis = plan["analyses"][0]
    assert analysis["metrics"] == ["task_count"]
    window = next(item for item in analysis["filters"] if item["operator"] == "between")
    assert window["start"] == "2026-11-01"
    assert window["end"] == "2026-11-30"

    details = answer["clarification_details"]
    assert len(details) == 1
    assert details[0]["selected_dimension"] == "activity_classification"
    assert details[0]["expected_type"] == "categorical_dimension_value"
    assert "activity_classification" in details[0]["available_dimensions"]


def test_emergency_answer_resolves_on_activity_classification(
    adapter, repository, settings
):
    engine = _engine(adapter, repository, settings)
    first = _danger_answer(engine, "em-full")

    second = engine.ask(
        question="تصنيف نشاط: طارئ",
        user_key="em-full",
        conversation_id=first["conversation_id"],
    )
    answer = second["answer"]

    assert answer["planner_status"] == "ready"
    assert second["interpreter"]["context_used"] is True
    assert answer["metrics"]["tasks_count"] == 3
    assert answer["plan"]["filters"] == [
        {"field": "activity_category", "op": "eq", "value": "طارئ"}
    ]
    assert answer["plan"]["date_range"]["start"] == "2026-11-01"
    assert answer["plan"]["date_range"]["end"] == "2026-11-30"


def test_bare_value_answer_uses_the_selected_dimension(adapter, repository, settings):
    engine = _engine(adapter, repository, settings)
    first = _danger_answer(engine, "em-bare")

    second = engine.ask(
        question="طارئ",
        user_key="em-bare",
        conversation_id=first["conversation_id"],
    )

    answer = second["answer"]
    assert answer["planner_status"] == "ready"
    assert answer["metrics"]["tasks_count"] == 3
    assert answer["plan"]["filters"] == [
        {"field": "activity_category", "op": "eq", "value": "طارئ"}
    ]


def test_emergency_answer_with_unknown_value_reports_no_data(
    adapter, repository, settings
):
    engine = _engine(adapter, repository, settings)
    first = _danger_answer(engine, "em-empty")

    second = engine.ask(
        question="تصنيف نشاط: قيمة غير موجودة",
        user_key="em-empty",
        conversation_id=first["conversation_id"],
    )
    answer = second["answer"]

    assert answer["planner_status"] == "ready"
    assert answer["status"] == Status.NO_DATA.value
    assert answer["metrics"]["tasks_count"] in (0, None)


def test_pending_clarification_survives_reload_and_a_new_engine(
    adapter, repository, settings
):
    engine = _engine(adapter, repository, settings)
    first = _danger_answer(engine, "em-reload")

    stored = repository.messages(first["conversation_id"], user_key="em-reload")
    assistant = [item for item in stored if item.get("role") == "assistant"][-1]
    assert assistant["plan"]["status"] == "clarification_needed"
    assert assistant["plan"]["clarifications"][0]["selected_dimension"] == (
        "activity_classification"
    )

    reloaded = _engine(adapter, repository, settings)
    second = reloaded.ask(
        question="طارئ",
        user_key="em-reload",
        conversation_id=first["conversation_id"],
    )
    answer = second["answer"]
    assert answer["planner_status"] == "ready"
    assert answer["metrics"]["tasks_count"] == 3
