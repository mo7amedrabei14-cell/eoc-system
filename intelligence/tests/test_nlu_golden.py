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
from intelligence.tests.nlu_golden_cases import CASES, FOLLOW_UPS, KNOWN_GAPS

MINIMUM_CASES = 250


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
    if question in KNOWN_GAPS:
        pytest.xfail(KNOWN_GAPS[question])
    payload = _payload(interpreter, catalog, question)
    assert payload["status"] == outcome, (question, payload)

    if outcome in ("unsupported", "clarification_needed"):
        if outcome == "clarification_needed":
            assert payload["clarifications"], question
        return

    analysis = _analysis(payload)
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
    key = f"{first} -> {follow_up}"
    if key in KNOWN_GAPS:
        pytest.xfail(KNOWN_GAPS[key])
    previous = _payload(interpreter, catalog, first)
    updated = resolve_followup_plan(
        follow_up, previous, interpreter.registry, values=interpreter.values
    )
    assert updated is not None, (first, follow_up)
    analysis = _analysis(updated)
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


def test_the_known_gaps_are_a_minority_of_the_dataset():
    """The recorded gaps must stay small and must not grow silently."""
    total = len(CASES) + len(FOLLOW_UPS)
    assert len(KNOWN_GAPS) <= total * 0.3, (len(KNOWN_GAPS), total)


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
