"""Golden understanding suite.

Every case in :mod:`intelligence.tests.nlu_golden_cases` is parsed with the real
catalog of this installation. Nothing here calls a model: the expected answer is
data written by hand next to the question.

The suite is one test per case so a failure names the sentence that broke, and
a summary test asserts the dataset size the project requires.
"""

from __future__ import annotations

import pytest

from intelligence.eoc.registry_factory import build_registry
from intelligence.nlu import DeterministicInterpreter, DistinctValueProvider, resolve_followup_plan
from intelligence.nlu.catalog import build_catalog
from intelligence.contract_ids import (
    to_registry_dimension,
    to_registry_metric,
)
from intelligence.tests.nlu_golden_cases import CASES, FOLLOW_UPS, READY

MINIMUM_CASES = 450


@pytest.fixture()
def catalog(repository):
    return build_catalog(build_registry(repository))


@pytest.fixture()
def interpreter(adapter, repository, seeded, settings):
    """The production analyzer, reading real values from the snapshot.

    Entity resolution is part of understanding ("الجيزة" is a branch because the
    snapshot says so), so the golden cases run against the same wiring the app
    uses: a registry, the published snapshot and a value provider.
    """
    registry = build_registry(repository)
    return DeterministicInterpreter(
        registry=registry,
        values=DistinctValueProvider(
            adapter=adapter, registry=registry, repository=repository
        ),
        timezone=settings.timezone,
        repository=repository,
    )


def _payload(interpreter, catalog, question):
    payload, key, error = interpreter.interpret(question, {})
    assert key == "eoc-deterministic"
    assert error == ""
    return payload


def _analysis(payload):
    assert payload["analyses"], payload
    return payload["analyses"][0]


@pytest.mark.parametrize(
    "question,outcome,intent,metrics,group_by,filters",
    CASES,
    ids=[case[0] for case in CASES],
)
def test_golden_case(interpreter, catalog, question, outcome, intent, metrics, group_by, filters):
    payload = _payload(interpreter, catalog, question)
    assert payload["status"] == outcome, (question, payload)

    if outcome in ("unsupported", "clarification_needed"):
        if outcome == "clarification_needed":
            assert payload["clarifications"], question
        return

    # Every ready question in this corpus asks for exactly one analysis; the
    # count is part of the expectation, so a second unrequested analysis fails.
    assert len(payload["analyses"]) == 1, (question, len(payload["analyses"]))
    analysis = payload["analyses"][0]
    assert analysis["intent"] == intent, (question, analysis)
    # The contract speaks contract ids; the cases speak registry ids.
    assert tuple(to_registry_metric(item) for item in analysis["metrics"]) == metrics, (
        question,
        analysis,
    )
    assert (
        tuple(to_registry_dimension(item) for item in analysis["group_by"]) == group_by
    ), (question, analysis)
    found = tuple(
        to_registry_dimension(item["dimension"])
        for item in analysis["filters"]
        if item.get("operator") != "between"
    )
    assert found == filters, (question, analysis)


@pytest.mark.parametrize(
    "first,follow_up,metrics,group_by,filters",
    FOLLOW_UPS,
    ids=[f"{case[0]} -> {case[1]}" for case in FOLLOW_UPS],
)
def test_golden_follow_up(interpreter, catalog, first, follow_up, metrics, group_by, filters):
    previous = _payload(interpreter, catalog, first)
    updated = resolve_followup_plan(
        follow_up, previous, interpreter.registry, values=interpreter.values
    )
    assert updated is not None, (first, follow_up)
    # A follow-up resolves to the same complete contract as a first question.
    assert updated["status"] == "ready", (first, follow_up, updated["status"])
    assert len(updated["analyses"]) == 1, (first, follow_up, updated)
    analysis = updated["analyses"][0]
    assert analysis["unresolved_concepts"] in ([], None), (first, follow_up, analysis)
    assert (
        tuple(to_registry_metric(item) for item in analysis["metrics"]) == metrics
    ), (first, follow_up, analysis)
    assert (
        tuple(to_registry_dimension(item) for item in analysis["group_by"]) == group_by
    ), (first, follow_up, analysis)
    found = tuple(
        to_registry_dimension(item["dimension"])
        for item in analysis["filters"]
        if item.get("operator") != "between"
    )
    assert found == filters, (first, follow_up, analysis)


def test_the_dataset_is_large_enough():
    total = len(CASES) + len(FOLLOW_UPS)
    assert len(CASES) >= MINIMUM_CASES - len(FOLLOW_UPS), len(CASES)
    assert total >= MINIMUM_CASES, total



def test_the_dataset_covers_every_language_and_shape():
    questions = [case[0] for case in CASES]
    joined = "\n".join(questions)
    # Arabic, Egyptian dialect and English all appear.
    assert any("\u0643\u0627\u0645" in item or "\u0639\u0627\u064a\u0632" in item for item in questions)
    assert any(item.isascii() for item in questions)
    assert any("\u062d\u0633\u0628" in item for item in questions)
    # Filters, exclusions, ranking and periods all appear.
    assert any("\u0627\u0633\u062a\u0628\u0639\u062f" in joined or "excluding" in joined for item in [joined])
    assert any("top " in item for item in questions)
    assert any("2026" in item for item in questions)


# ── strict canonical-plan gates ──────────────────────────────────────────────
# The per-case test above checks which dimensions and metrics appear. These
# gates check the *whole* emitted plan, so a plan that names the right metric
# while dropping a filter value, a sort direction or a ranking limit fails.
from intelligence.tests.nlu_golden_cases import (  # noqa: E402
    FILTER_CASES,
    SORT_CASES,
)


def test_every_ready_plan_is_complete(interpreter, catalog):
    """No ``ready`` plan may carry an unresolved required concept."""

    for case in CASES:
        question, outcome = case[0], case[1]
        if outcome != READY:
            continue
        payload = _payload(interpreter, catalog, question)
        assert payload["status"] == "ready", question
        # Every emitted analysis must be complete, not only the first one.
        for analysis in payload["analyses"]:
            assert analysis["unresolved_concepts"] in ([], None), (question, analysis)
            assert analysis["metrics"], (question, analysis)
            for item in analysis["filters"]:
                assert item["operator"] in ("in", "not_in", "between"), (question, item)
                if item["operator"] == "between":
                    assert item["start"] and item["end"], (question, item)
                    assert item["start"] <= item["end"], (question, item)
                else:
                    assert item["values"], (question, item)
                    assert all(
                        isinstance(value, str) and value for value in item["values"]
                    ), (question, item)
            assert not analysis.get("clarifications"), (question, analysis)


def test_a_metric_never_disappears(interpreter, catalog):
    """Every metric the case names must reach the emitted plan, in order."""

    for case in CASES:
        question, outcome, _intent, metrics = case[0], case[1], case[2], case[3]
        if outcome != READY or not metrics:
            continue
        payload = _payload(interpreter, catalog, question)
        emitted = tuple(
            to_registry_metric(item) for item in _analysis(payload)["metrics"]
        )
        assert emitted == metrics, (question, emitted, metrics)


@pytest.mark.parametrize("question,direction", SORT_CASES, ids=[c[0] for c in SORT_CASES])
def test_explicit_ordering_is_preserved(interpreter, catalog, question, direction):
    payload = _payload(interpreter, catalog, question)
    analysis = _analysis(payload)
    assert analysis["sort"] is not None, (question, analysis)
    assert analysis["sort"]["direction"] == direction, (question, analysis)
    assert to_registry_metric(analysis["sort"]["metric"]) in tuple(
        to_registry_metric(item) for item in analysis["metrics"]
    ), (question, analysis)


@pytest.mark.parametrize("question,filters", FILTER_CASES, ids=[c[0] for c in FILTER_CASES])
def test_filter_operator_and_value_are_preserved(interpreter, catalog, question, filters):
    payload = _payload(interpreter, catalog, question)
    analysis = _analysis(payload)
    emitted = tuple(
        (
            to_registry_dimension(item["dimension"]),
            item["operator"],
            tuple(item.get("values") or ()),
        )
        for item in analysis["filters"]
        if item["operator"] in ("in", "not_in")
    )
    assert emitted == filters, (question, emitted, filters)


def test_ranking_keeps_top_n_and_scope(interpreter, catalog):
    payload = _payload(interpreter, catalog, "أعلى 3 فروع من حيث عدد المشاركين والمتطوعين")
    analysis = _analysis(payload)
    assert analysis["top_n"] == 3, analysis
    assert tuple(
        to_registry_dimension(item) for item in analysis["group_by"]
    ) == ("branch",), analysis
    assert analysis["sort"]["direction"] == "desc", analysis
    assert tuple(
        to_registry_metric(item) for item in analysis["metrics"]
    ) == ("participants_total", "volunteers_total"), analysis


def test_non_volunteers_is_never_the_volunteer_metric(interpreter, catalog):
    """The confirmed silent-wrong-answer regression, at plan level."""

    for question in (
        "non volunteers by branch",
        "total non volunteers by branch",
        "عدد غير المتطوعين حسب الفرع",
        "إجمالي غير المتطوعين لكل فرع",
    ):
        payload = _payload(interpreter, catalog, question)
        analysis = _analysis(payload)
        metrics = tuple(to_registry_metric(item) for item in analysis["metrics"])
        assert "non_volunteers_total" in metrics, (question, metrics)
        assert "volunteers_total" not in metrics, (question, metrics)


def test_services_by_category_uses_the_service_category(interpreter, catalog):
    payload = _payload(interpreter, catalog, "sum of عدد الخدمات by category")
    analysis = _analysis(payload)
    assert tuple(
        to_registry_dimension(item) for item in analysis["group_by"]
    ) == ("service_category",), analysis
    assert tuple(
        to_registry_metric(item) for item in analysis["metrics"]
    ) == ("service_counts_total",), analysis


# ── explicit calendar windows ────────────────────────────────────────────────
# The resolved boundaries, not just the presence of a date filter: a quarter
# mapped to the wrong three months is a wrong answer that looks right.
TEMPORAL_CASES = [
    ("عدد المهام في الربع الثاني من 2026", "2026-04-01", "2026-06-30"),
    ("tasks in Q1 2026", "2026-01-01", "2026-03-31"),
    ("number of tasks by branch in Q4 2026", "2026-10-01", "2026-12-31"),
    ("غير المتطوعين في الربع الرابع من 2025", "2025-10-01", "2025-12-31"),
    ("عدد المشاركين حسب الفرع في يناير 2026", "2026-01-01", "2026-01-31"),
]


@pytest.mark.parametrize(
    "question,start,end", TEMPORAL_CASES, ids=[case[0] for case in TEMPORAL_CASES]
)
def test_explicit_period_boundaries_are_exact(interpreter, catalog, question, start, end):
    payload = _payload(interpreter, catalog, question)
    assert payload["status"] == "ready", (question, payload)
    windows = [
        item
        for item in _analysis(payload)["filters"]
        if item["operator"] == "between"
    ]
    assert len(windows) == 1, (question, windows)
    assert (windows[0]["start"], windows[0]["end"]) == (start, end), (question, windows)


@pytest.mark.parametrize(
    "question",
    (
        "كام مهمة في يناير",
        "tasks in January",
        "عدد المهام في فبراير",
    ),
)
def test_a_month_without_a_year_asks_instead_of_dropping_the_date(
    interpreter, catalog, question
):
    """A ready answer to "in January" would silently answer some other January."""

    payload = _payload(interpreter, catalog, question)
    assert payload["status"] == "clarification_needed", (question, payload)
    assert payload["clarifications"], question
    assert not payload["analyses"] or all(
        not item.get("date_range") for item in payload["analyses"]
    ), (question, payload)


@pytest.mark.parametrize(
    "question",
    ("tasks and services by branch", "عدد المهام والخدمات حسب الفرع"),
)
def test_cross_dataset_questions_ask_instead_of_joining(interpreter, catalog, question):
    """Two datasets with no approved relationship must not be joined by guesswork."""

    payload = _payload(interpreter, catalog, question)
    assert payload["status"] == "clarification_needed", (question, payload)
    assert payload["clarifications"], question
    assert payload["unsupported_items"] == [], question
