"""Semantic evaluation of the analyzer.

These tests do not check that a request returns HTTP 200. They check what the
analysis *means*: the metric, the grouping, the values, the period, the ranking
and the refusal path. They also assert a no-fabrication invariant on every
answer: nothing the catalog does not declare may appear in the result.

Scenarios are grouped by the failure mode they protect:

* simple aggregation and grouping;
* follow-ups that change one part of the plan and must keep the rest;
* a clarification confirmation that keeps the metric and the period;
* ambiguous and unsupported requests that must refuse instead of guessing;
* an empty result that must say "no data" rather than invent a zero.

Mapping a wrong field is visible in the data: the sample rows carry
"تصنيف النشاط" = "صحة" for all four tasks and "نوع النشاط" = the level's
second value ("عيادة"), so confirming the wrong dimension cannot pass.
"""

from __future__ import annotations

from copy import deepcopy

from intelligence.nlu import resolve_followup_plan
from intelligence.planner import validate_structured_plan
from intelligence.status import Status


def _catalog(engine) -> dict:
    return engine.registry.catalog("ar")


def _assert_no_fabrication(answer: dict, catalog: dict) -> None:
    """Nothing may appear that the approved catalog does not declare."""
    metrics = {item["id"] for item in catalog["metrics"]}
    dimensions = {item["id"] for item in catalog["dimensions"]}

    assert set(answer.get("metrics") or {}) <= metrics
    plan = answer.get("plan") or {}
    assert set(plan.get("group_by") or []) <= dimensions
    for item in plan.get("filters") or []:
        assert item["field"] in dimensions
    for row in answer.get("series") or []:
        for key in row:
            if key in {"dimension", "groups", "rank"}:
                continue
            assert key in metrics


def test_evaluation_simple_aggregation_returns_the_catalog_metric(engine):
    answer = engine.ask(question="عدد المهام", user_key="eval-simple")["answer"]

    assert answer["status"] == Status.SUCCESS.value
    assert answer["metrics"] == {"tasks_count": 4}
    assert answer["plan"]["metrics"] == ["tasks_count"]
    assert answer["plan"]["group_by"] == []
    _assert_no_fabrication(answer, _catalog(engine))


def test_evaluation_grouped_breakdown_has_one_row_per_branch(engine):
    answer = engine.ask(question="عدد المهام حسب الفرع", user_key="eval-group")["answer"]

    assert answer["status"] == Status.SUCCESS.value
    assert answer["metrics"]["tasks_count"] == 4
    assert answer["plan"]["group_by"] == ["branch"]
    assert {row["dimension"]: row["tasks_count"] for row in answer["series"]} == {
        "القاهرة": 2,
        "الجيزة": 1,
        "الإسكندرية": 1,
    }
    _assert_no_fabrication(answer, _catalog(engine))


def _grouped_plan(engine) -> dict:
    answer = engine.ask(question="عدد المهام حسب الفرع", user_key="eval-plan")["answer"]
    assert answer["planner_status"] == "ready"
    return answer["planner_plan"]


def test_evaluation_exclusion_keeps_metric_grouping_and_period(engine):
    plan = _grouped_plan(engine)
    catalog = _catalog(engine)

    updated = resolve_followup_plan(
        "استبعد الجيزة", plan, engine.registry, values=engine.interpreter.values
    )

    assert updated is not None
    analysis = updated["analyses"][0]
    assert analysis["metrics"] == plan["analyses"][0]["metrics"]
    assert analysis["group_by"] == plan["analyses"][0]["group_by"]
    assert analysis["filters"] == [
        {"dimension": "branch", "operator": "not_in", "values": ["الجيزة"]}
    ]
    assert updated["clarifications"] == []
    # A follow-up is itself validated against the catalog before it is stored.
    validate_structured_plan(updated, catalog)


def test_evaluation_ranking_keeps_the_grouping_and_the_metric(engine):
    plan = _grouped_plan(engine)

    updated = resolve_followup_plan("أعلى 2", plan, engine.registry)

    assert updated is not None
    analysis = updated["analyses"][0]
    assert analysis["intent"] == "rank"
    assert analysis["top_n"] == 2
    assert analysis["sort"] == {"metric": "task_count", "direction": "desc"}
    assert analysis["group_by"] == ["branch"]
    assert analysis["metrics"] == ["task_count"]


def test_evaluation_date_change_keeps_metric_and_grouping(engine):
    plan = deepcopy(_grouped_plan(engine))
    # A date follow-up replaces an existing window; it does not invent one on an
    # unbounded plan. Seed the plan the way a dated question would.
    plan["analyses"][0]["filters"] = [
        {"dimension": "task_date", "operator": "between", "start": "2026-01-01", "end": "2026-01-31"}
    ]

    updated = resolve_followup_plan("بدلها لشهر أكتوبر 2026", plan, engine.registry)

    assert updated is not None
    analysis = updated["analyses"][0]
    assert analysis["metrics"] == plan["analyses"][0]["metrics"]
    assert analysis["group_by"] == ["branch"]
    windows = [item for item in analysis["filters"] if item["operator"] == "between"]
    assert windows == [
        {"dimension": "task_date", "operator": "between", "start": "2026-10-01", "end": "2026-10-31"}
    ]


def test_evaluation_comparison_stays_a_single_scope(engine):
    plan = _grouped_plan(engine)

    updated = resolve_followup_plan("قارنها بالفترة السابقة", plan, engine.registry)

    # The sample plan is grouped, so a period comparison is not silently
    # invented for a partitioned result: the plan is left as it was.
    assert updated is None


def test_evaluation_unsupported_followup_is_not_fabricated(engine):
    plan = _grouped_plan(engine)

    assert resolve_followup_plan("ما هو لون السماء اليوم؟", plan, engine.registry) is None


def test_evaluation_unapproved_dimension_is_refused(engine):
    answer = engine.ask(question="عدد المهام حسب المنطقة", user_key="eval-dim")["answer"]

    # The catalog has no "المنطقة" dimension: the request is refused before
    # execution instead of silently returning a total (a different question).
    assert answer["status"] == Status.UNSUPPORTED_METRIC.value
    assert answer["rows"] == []
    assert answer["series"] == []
    assert "منطقة" not in str(answer["plan"].get("group_by") or [])
    assert any(
        item.get("reason_code") == "unsupported_dimension"
        for item in answer["unsupported_items"]
    )
    _assert_no_fabrication(answer, _catalog(engine))


def test_evaluation_definition_missing_refuses_to_count_all_tasks(engine):
    first = engine.ask(question="كم عدد المهام الطارئة؟", user_key="eval-confirm")

    answer = first["answer"]
    assert answer["planner_status"] == "clarification_needed"
    assert answer["metrics"] == {}
    details = answer["clarification_details"][0]
    # The clarification names real catalog fields; the first is the default the
    # user can accept or override by naming another field.
    assert details["selected_dimension"] in details["available_dimensions"]
    assert "activity_classification" in details["available_dimensions"]

    second = engine.ask(
        question="تصنيف النشاط: صحة",
        user_key="eval-confirm",
        conversation_id=first["conversation_id"],
    )["answer"]

    # The confirmation completes the same question: the metric is unchanged,
    # the confirmation's value is the filter, and exactly the four sample
    # tasks are counted.
    assert second["planner_status"] == "ready"
    assert second["status"] == Status.SUCCESS.value
    assert second["metrics"] == {"tasks_count": 4}
    plan = second["plan"]
    assert plan["metrics"] == ["tasks_count"]
    assert plan["filters"] == [
        {"field": "activity_category", "op": "eq", "value": "صحة"}
    ]
    _assert_no_fabrication(second, _catalog(engine))


def test_evaluation_confirmation_that_matches_nothing_reports_no_data(engine):
    first = engine.ask(question="كم عدد المهام الطارئة؟", user_key="eval-empty")

    second = engine.ask(
        question="نوع النشاط: قيمة غير موجودة",
        user_key="eval-empty",
        conversation_id=first["conversation_id"],
    )["answer"]

    assert second["planner_status"] == "ready"
    assert second["status"] == Status.NO_DATA.value
    assert not second["series"]
    assert second["metrics"].get("tasks_count") in (0, None)
    _assert_no_fabrication(second, _catalog(engine))


def test_evaluation_empty_result_after_excluding_every_branch(engine):
    first = engine.ask(question="عدد المهام حسب الفرع", user_key="eval-nodata")

    second = engine.ask(
        question="استبعد القاهرة، الجيزة، الإسكندرية",
        user_key="eval-nodata",
        conversation_id=first["conversation_id"],
    )["answer"]

    assert second["planner_status"] == "ready"
    assert second["status"] == Status.NO_DATA.value
    assert second["series"] == []
    assert second["metrics"].get("tasks_count") in (0, None)


def test_evaluation_mixed_arabic_english_keeps_the_declared_catalog(engine):
    answer = engine.ask(question="tasks by الفرع", user_key="eval-mixed")["answer"]

    # Mixed terminology may be understood or refused, but it may never invent
    # a metric, a dimension or a value outside the catalog.
    assert answer["status"] in {
        Status.SUCCESS.value,
        Status.NO_DATA.value,
        Status.AMBIGUOUS_REQUEST.value,
        Status.UNSUPPORTED_METRIC.value,
    }
    _assert_no_fabrication(answer, _catalog(engine))
