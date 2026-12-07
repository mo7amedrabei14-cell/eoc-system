"""End-to-end pipeline tests: question -> canonical plan -> SQL -> result.

These use the same wiring the application uses (``make_engine``), so a failure
here is a real product failure, not a unit-level nit. The seeded fixture is the
four-row snapshot from ``conftest``:

    participants 5 per task (2 volunteers + 3 non-volunteers)
    tasks = 4, participants = 20, volunteers = 8, non-volunteers = 12
    branches: القاهرة 2, الجيزة 1, الإسكندرية 1
    service counts = 10 + 5 + 7 + 3 + 4 = 29
"""

from __future__ import annotations

import datetime

from intelligence.eoc.registry_factory import build_registry
from intelligence.nlu import DeterministicInterpreter, DistinctValueProvider
from intelligence.nlu.catalog import build_catalog
from intelligence.status import Status


def _answer(payload):
    return payload["answer"]


def _value(payload, metric):
    return _answer(payload).get("metrics", {}).get(metric)


def _series(payload, metric):
    return {
        item.get("dimension"): item.get(metric)
        for item in (_answer(payload).get("series") or [])
    }


def _status(payload):
    return _answer(payload)["status"]


def test_count_tasks(engine):
    payload = engine.ask(question="كم عدد المهام؟", user_key="integration-count")
    assert _status(payload) == Status.SUCCESS.value
    assert _value(payload, "tasks_count") == 4


def test_sum_participants(engine):
    payload = engine.ask(question="إجمالي عدد المشاركين", user_key="integration-participants")
    assert _status(payload) == Status.SUCCESS.value
    assert _value(payload, "participants_total") == 20


def test_volunteers_and_non_volunteers_are_distinct(engine):
    """The confirmed silent-wrong-answer regression, end to end."""

    volunteers = engine.ask(
        question="عدد المتطوعين حسب الفرع", user_key="integration-volunteers"
    )
    non_volunteers = engine.ask(
        question="non volunteers by branch", user_key="integration-nonvol"
    )

    assert _status(volunteers) == Status.SUCCESS.value
    assert _status(non_volunteers) == Status.SUCCESS.value
    assert _value(volunteers, "volunteers_total") == 8
    assert _value(non_volunteers, "non_volunteers_total") == 12


def test_group_by_branch(engine):
    payload = engine.ask(question="عدد المهام حسب الفرع", user_key="integration-branch")
    assert _status(payload) == Status.SUCCESS.value
    assert _series(payload, "tasks_count") == {
        "القاهرة": 2,
        "الجيزة": 1,
        "الإسكندرية": 1,
    }


def test_multiple_dimensions(engine):
    payload = engine.ask(
        question="عدد المهام لكل فرع ولكل تصنيف نشاط",
        user_key="integration-multi-dim",
    )
    assert _status(payload) == Status.SUCCESS.value
    assert _answer(payload)["series"]


def test_filter_by_branch(engine):
    payload = engine.ask(question="عدد المهام في القاهرة", user_key="integration-filter")
    assert _status(payload) == Status.SUCCESS.value
    assert _value(payload, "tasks_count") == 2


def test_exclusion_filter(engine):
    payload = engine.ask(
        question="عدد المهام حسب الفرع باستثناء القاهرة", user_key="integration-exclude"
    )
    assert _status(payload) == Status.SUCCESS.value
    series = _series(payload, "tasks_count")
    assert "القاهرة" not in series
    assert series == {"الجيزة": 1, "الإسكندرية": 1}


def test_top_n_ranking(engine):
    payload = engine.ask(
        question="أعلى 2 فروع من حيث عدد المهام", user_key="integration-topn"
    )
    assert _status(payload) == Status.SUCCESS.value
    series = _answer(payload)["series"]
    assert len(series) == 2
    assert series[0]["dimension"] == "القاهرة"


def test_bottom_n_ranking(engine):
    payload = engine.ask(
        question="أقل 2 فروع من حيث عدد المهام", user_key="integration-bottomn"
    )
    assert _status(payload) == Status.SUCCESS.value
    assert len(_answer(payload)["series"]) == 2


def test_ranking_preserves_all_requested_metrics(engine):
    """أعلى 3 فروع من حيث عدد المشاركين والمتطوعين must keep both metrics."""

    payload = engine.ask(
        question="أعلى 3 فروع من حيث عدد المشاركين والمتطوعين",
        user_key="integration-rank-two-metrics",
    )
    assert _status(payload) == Status.SUCCESS.value
    metrics = _answer(payload)["metrics"]
    assert "participants_total" in metrics
    assert "volunteers_total" in metrics


def test_multiple_metrics(engine):
    payload = engine.ask(
        question="عدد المشاركين والمتطوعين حسب الفرع", user_key="integration-metrics"
    )
    assert _status(payload) == Status.SUCCESS.value
    metrics = _answer(payload)["metrics"]
    assert metrics["participants_total"] == 20
    assert metrics["volunteers_total"] == 8


def test_distinct_count_metric(engine):
    payload = engine.ask(question="عدد الفروع", user_key="integration-distinct")
    assert _status(payload) == Status.SUCCESS.value
    assert _value(payload, "distinct_branches") == 3


def test_order_by_ascending(engine):
    payload = engine.ask(
        question="عدد المهام حسب الفرع من الأصغر للأكبر", user_key="integration-asc"
    )
    assert _status(payload) == Status.SUCCESS.value
    tasks = [item["tasks_count"] for item in _answer(payload)["series"]]
    assert tasks == sorted(tasks)


def test_explicit_date_range(engine):
    payload = engine.ask(
        question="tasks from 2026-01-01 to 2026-03-31", user_key="integration-range"
    )
    assert _status(payload) == Status.SUCCESS.value
    assert _value(payload, "tasks_count") == 4


def test_no_data_result(engine):
    """A supported question whose period contains no rows is NO_DATA, not an error."""

    payload = engine.ask(
        question="عدد المهام من 2025-01-01 إلى 2025-01-31",
        user_key="integration-nodata",
    )
    assert _status(payload) == Status.NO_DATA.value
    assert _value(payload, "tasks_count") == 0


def test_unknown_entity_asks_instead_of_reporting_no_data(engine):
    """A branch the snapshot does not contain is a question, not zero rows."""

    payload = engine.ask(
        question="عدد المهام في فرع أسوان", user_key="integration-unknown-entity"
    )
    assert _status(payload) == Status.AMBIGUOUS_REQUEST.value
    answer = _answer(payload)
    assert answer.get("clarifications") or answer.get("clarification_details")


def test_unsupported_request_is_classified(engine):
    payload = engine.ask(question="أظهر لي كل السجلات", user_key="integration-unsupported")
    assert _status(payload) == Status.UNSUPPORTED_METRIC.value


def test_english_question(engine):
    payload = engine.ask(question="how many tasks by branch?", user_key="integration-en")
    assert _status(payload) == Status.SUCCESS.value
    assert len(_answer(payload)["series"]) == 3


def test_mixed_language_question(engine):
    payload = engine.ask(question="عدد tasks حسب الفرع", user_key="integration-mixed")
    assert _status(payload) == Status.SUCCESS.value
    assert _value(payload, "tasks_count") == 4


def test_temporal_resolution_is_deterministic(adapter, repository, settings, seeded):
    """The clock is injected into the parser, so a fixed date is reproducible."""

    registry = build_registry(repository)
    interpreter = DeterministicInterpreter(
        registry=registry,
        values=DistinctValueProvider(adapter=adapter, registry=registry, repository=repository),
        timezone=settings.timezone,
        repository=repository,
    )
    catalog = build_catalog(registry)

    plan, _, _ = interpreter.interpret("عدد المهام النهاردة", catalog)
    assert plan["status"] == "ready"
    span = next(
        item for item in plan["analyses"][0]["filters"] if item.get("operator") == "between"
    )
    assert span["start"] == span["end"]  # "today" is a single day

    plan, _, _ = interpreter.interpret("عدد المهام امبارح", catalog)
    yesterday = next(
        item for item in plan["analyses"][0]["filters"] if item.get("operator") == "between"
    )
    expected = datetime.date.fromisoformat(span["start"]) - datetime.timedelta(days=1)
    assert yesterday["start"] == expected.isoformat()


class TestFollowUpConversation:
    """Context must refine, never contaminate."""

    def test_followup_exclusion(self, engine):
        first = engine.ask(question="عدد المهام حسب الفرع", user_key="integration-turn")
        second = engine.ask(
            question="استبعد الجيزة",
            user_key="integration-turn",
            conversation_id=first["conversation_id"],
        )
        assert _status(second) == Status.SUCCESS.value
        assert "الجيزة" not in _series(second, "tasks_count")

    def test_followup_adds_metric(self, engine):
        first = engine.ask(question="عدد المهام حسب الفرع", user_key="integration-add")
        second = engine.ask(
            question="وكمان المشاركين",
            user_key="integration-add",
            conversation_id=first["conversation_id"],
        )
        assert _status(second) == Status.SUCCESS.value
        metrics = _answer(second)["metrics"]
        assert "tasks_count" in metrics
        assert "participants_total" in metrics

    def test_unrelated_question_does_not_inherit_context(self, engine):
        first = engine.ask(question="عدد المهام في القاهرة", user_key="integration-reset")
        second = engine.ask(
            question="عدد المتطوعين",
            user_key="integration-reset",
            conversation_id=first["conversation_id"],
        )
        assert _status(second) == Status.SUCCESS.value
        # The branch filter belonged to the previous question only.
        assert _value(second, "volunteers_total") == 8


class TestProvenance:
    def test_provenance_names_the_snapshot_and_filters(self, engine):
        payload = engine.ask(question="عدد المهام في القاهرة", user_key="integration-prov")
        provenance = _answer(payload).get("provenance") or {}
        assert provenance.get("snapshot_id") is not None
        filters = provenance.get("filters_applied") or []
        assert any(
            item.get("field") == "branch" and "القاهرة" in str(item.get("value"))
            for item in filters
        )
