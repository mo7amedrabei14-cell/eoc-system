from __future__ import annotations

from copy import deepcopy

from intelligence.eoc.sync import SyncService
from intelligence.glossary import apply_approved_definitions, match_approved_definitions
from intelligence.tests.conftest import DictSource, HEADERS, row


def _definition(**overrides):
    item = {
        "entry_id": "approved-1",
        "source_dataset": "tasks",
        "canonical_dimension": "activity_classification",
        "canonical_value": "\u0637\u0627\u0631\u0626",
        "canonical_phrase": "\u0627\u0644\u0645\u0647\u0627\u0645 \u0627\u0644\u0637\u0627\u0631\u0626\u0629",
        "aliases": ["emergency tasks"],
        "language": "ar",
        "is_active": True,
    }
    return {**item, **overrides}


def test_glossary_matches_only_explicit_active_non_negated_phrases():
    definition = _definition()
    assert match_approved_definitions("How many emergency tasks?", [definition])[0]["entry_id"] == "approved-1"
    assert match_approved_definitions("Show tasks, not emergency tasks", [definition]) == []
    assert match_approved_definitions("Show urgent work", [definition]) == []
    assert match_approved_definitions("How many emergency tasks?", [_definition(is_active=False)]) == []


def test_conflicting_approved_phrase_does_not_choose_a_definition():
    first = _definition()
    second = _definition(entry_id="approved-2", canonical_value="\u0639\u0627\u062f\u064a")
    assert match_approved_definitions("How many emergency tasks?", [first, second]) == []


def test_glossary_conflict_with_requested_category_requires_clarification(engine):
    from intelligence.glossary import apply_approved_definitions

    plan = {
        "schema_version": "1.0",
        "status": "ready",
        "analyses": [{
            "id": "A1", "metrics": ["task_count"], "filters": [
                {"dimension": "activity_classification", "operator": "in", "values": ["\u0639\u0627\u062f\u064a"]}
            ], "unresolved_concepts": [],
        }],
        "clarifications": [],
    }
    updated = apply_approved_definitions(plan, [{**_definition(), "matched_phrase": "emergency tasks"}], engine.registry)
    assert updated["status"] == "clarification_needed"
    assert updated["analyses"][0]["filters"] == plan["analyses"][0]["filters"]
    assert updated["analyses"][0]["unresolved_concepts"][0]["reason_code"] == "ambiguous_business_term"


def test_exact_november_emergency_query_uses_owner_approved_definition(engine, repository, sample_rows):
    emergency_value = "\u0637\u0627\u0631\u0626"
    SyncService(repository).run(
        DictSource(
            HEADERS,
            [
                *sample_rows,
                row("NOV-EMERGENCY", "2026-11-12", "\u0627\u0644\u0642\u0627\u0647\u0631\u0629", levels=(emergency_value, "\u0625\u063a\u0627\u062b\u0629", "\u0645\u0628\u0627\u0634\u0631", "\u062e\u062f\u0645\u064a", "\u0637\u0628\u064a", "\u062d\u0645\u0644\u0629")),
                row("NOV-ROUTINE", "2026-11-18", "\u0627\u0644\u062c\u064a\u0632\u0629", levels=("\u0639\u0627\u062f\u064a", "\u062a\u0648\u0639\u064a\u0629", "\u0645\u0628\u0627\u0634\u0631", "\u062e\u062f\u0645\u064a", "\u0637\u0628\u064a", "\u062d\u0645\u0644\u0629")),
            ],
        ),
        trigger="approved-glossary-test",
    )
    repository.upsert_business_glossary_definition(
        source_dataset="tasks",
        canonical_dimension="activity_classification",
        canonical_value=emergency_value,
        canonical_phrase="\u0627\u0644\u0645\u0647\u0627\u0645 \u0627\u0644\u0637\u0627\u0631\u0626\u0629",
        aliases=["emergency tasks"],
        language="ar",
        is_active=True,
        approved_by="workspace-owner",
    )

    unresolved = {"phrase": "\u0627\u0644\u0645\u0647\u0627\u0645 \u0627\u0644\u0637\u0627\u0631\u0626\u0629", "reason_code": "undefined_business_definition"}
    analysis = {
        "id": "A1", "intent": "aggregate", "metrics": ["task_count"], "group_by": [],
        "top_n": None, "rank_scope": [], "sort": None,
        "include_requested_groups_without_data": False,
        "filters": [{"dimension": "task_date", "operator": "between", "start": "2026-11-01", "end": "2026-11-30"}],
        "unresolved_concepts": [unresolved],
    }
    planner_response = {
        "schema_version": "1.0", "status": "clarification_needed", "analyses": [analysis],
        "clarifications": [{
            "analysis_ids": ["A1"], "question": "Which field and value define emergency tasks?",
            "concepts": [unresolved], "expected_type": "categorical_dimension_value",
            "available_dimensions": ["activity_classification", "activity_type"], "selected_dimension": None,
        }],
        "unsupported_items": [],
    }

    class CatalogCapturingPlanner:
        key = "test-planner"

        def __init__(self):
            self.catalog = None

        def interpret(self, question, catalog, history=None):
            self.catalog = deepcopy(catalog)
            return deepcopy(planner_response)

    planner = CatalogCapturingPlanner()
    engine.interpreter = planner
    response = engine.ask(
        question="\u0643\u0645 \u0639\u062f\u062f \u0627\u0644\u0645\u0647\u0627\u0645 \u0627\u0644\u0637\u0627\u0631\u0626\u0629 \u062e\u0644\u0627\u0644 \u0646\u0648\u0641\u0645\u0628\u0631 2026\u061f",
        user_key="glossary-integration",
    )

    answer = response["answer"]
    analysis_result = answer["analyses"][0]
    assert answer["planner_status"] == "ready"
    assert answer["planner_plan"]["clarifications"] == []
    assert answer["planner_plan"]["analyses"][0]["filters"] == [
        {"dimension": "task_date", "operator": "between", "start": "2026-11-01", "end": "2026-11-30"},
        {"dimension": "activity_classification", "operator": "in", "values": [emergency_value]},
    ]
    assert analysis_result["result"] is not None
    assert analysis_result["result"]["metrics"]["tasks_count"] == 1
    assert "business_glossary.applied" in answer["planner_diagnostics"]["trace"]
    published = planner.catalog["approved_business_glossary"]
    assert published == [{
        "source_dataset": "tasks", "canonical_dimension": "activity_classification",
        "canonical_value": emergency_value,
        "canonical_phrase": "\u0627\u0644\u0645\u0647\u0627\u0645 \u0627\u0644\u0637\u0627\u0631\u0626\u0629",
        "aliases": ["emergency tasks"], "language": "ar",
    }]


def test_unapproved_emergency_mapping_is_not_auto_promoted(engine):
    guessed = {
        "id": "A1", "intent": "aggregate", "metrics": ["task_count"], "group_by": [],
        "top_n": None, "rank_scope": [], "sort": None,
        "include_requested_groups_without_data": False,
        "filters": [{"dimension": "activity_classification", "operator": "in", "values": ["\u0637\u0627\u0631\u0626"]}],
        "unresolved_concepts": [],
    }
    engine.interpreter = type("Planner", (), {
        "key": "test-planner",
        "interpret": lambda self, question, catalog, history=None: {
            "schema_version": "1.0", "status": "ready", "analyses": [deepcopy(guessed)],
            "clarifications": [], "unsupported_items": [],
        },
    })()
    answer = engine.ask(
        question="\u0643\u0645 \u0639\u062f\u062f \u0627\u0644\u0645\u0647\u0627\u0645 \u0627\u0644\u0637\u0627\u0631\u0626\u0629 \u062e\u0644\u0627\u0644 \u0646\u0648\u0641\u0645\u0628\u0631 2026\u061f",
        user_key="glossary-unapproved",
    )["answer"]
    assert answer["planner_status"] == "clarification_needed"
    assert answer["analyses"][0]["result"] is None
    assert "local_analytics.executed" not in answer["planner_diagnostics"]["trace"]
