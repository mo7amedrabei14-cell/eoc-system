from copy import deepcopy

import pytest
from pydantic import ValidationError

from intelligence.planner import (
    Analysis,
    QueryPlannerResponse,
    preserve_unchanged_analysis_ids,
    response_to_engine_plans,
    strict_json_schema,
    validate_query_planner_response,
)
from intelligence.eoc.sync import SyncService
from intelligence.tests.conftest import DictSource, HEADERS, make_engine, row


def _analysis(
    *,
    identifier="A1",
    intent="aggregate",
    metrics=None,
    group_by=None,
    top_n=None,
    rank_scope=None,
    filters=None,
    sort=None,
    unresolved=None,
    include_empty=False,
):
    return {
        "id": identifier,
        "intent": intent,
        "metrics": metrics or ["task_count"],
        "group_by": group_by or [],
        "top_n": top_n,
        "rank_scope": rank_scope or [],
        "filters": filters or [],
        "sort": sort,
        "include_requested_groups_without_data": include_empty,
        "unresolved_concepts": unresolved or [],
    }


def _response(analyses=None, *, status="ready", clarifications=None, unsupported=None):
    return {
        "schema_version": "1.0",
        "status": status,
        "analyses": analyses or [_analysis()],
        "clarifications": clarifications or [],
        "unsupported_items": unsupported or [],
    }


@pytest.mark.parametrize(
    ("intent", "sort"),
    [
        ("aggregate", None),
        ("compare", None),
        ("rank", {"metric": "task_count", "direction": "desc"}),
        ("compare_and_rank", {"metric": "participant_count", "direction": "asc"}),
    ],
)
def test_all_intents_accept_only_consistent_sorting(intent, sort):
    metrics = ["task_count", "participant_count"] if intent == "compare_and_rank" else ["task_count"]
    response = _response(
        [
            _analysis(
                intent=intent,
                metrics=metrics,
                group_by=["branch"],
                sort=sort,
            )
        ]
    )
    assert validate_query_planner_response(response).analyses[0].intent == intent


@pytest.mark.parametrize(
    ("intent", "sort"),
    [
        ("aggregate", {"metric": "task_count", "direction": "desc"}),
        ("compare", {"metric": "task_count", "direction": "asc"}),
        ("rank", None),
        ("compare_and_rank", None),
        ("rank", {"metric": "participant_count", "direction": "desc"}),
    ],
)
def test_invalid_intent_sort_combinations_are_rejected(intent, sort):
    with pytest.raises(ValidationError):
        QueryPlannerResponse.model_validate(
            _response([_analysis(intent=intent, sort=sort)])
        )


@pytest.mark.parametrize(
    "categorical_filter",
    [
        {"dimension": "branch", "operator": "in", "values": ["القاهرة"]},
        {"dimension": "category", "operator": "in", "values": ["Family A", "تصنيف ب"]},
    ],
)
def test_categorical_filter_values_are_preserved(categorical_filter):
    response = _response([_analysis(filters=[categorical_filter])])
    parsed = QueryPlannerResponse.model_validate(response)
    assert parsed.analyses[0].filters[0].values == categorical_filter["values"]


@pytest.mark.parametrize(
    "invalid_filter",
    [
        {"dimension": "branch", "operator": "equals", "values": ["القاهرة"]},
        {"dimension": "branch", "operator": "eq", "value": "القاهرة"},
        {"dimension": "branch", "operator": "in", "value": ["القاهرة"]},
        {"dimension": "task_date", "operator": "in", "values": ["2025"]},
        {"dimension": "event_name", "operator": "in", "values": ["Community Event"]},
        {"dimension": "event_name", "operator": "in", "values": []},
        {"dimension": "branch", "operator": "in", "values": ["A"], "value": "A"},
    ],
)
def test_categorical_filter_rejects_noncontract_shapes(invalid_filter):
    with pytest.raises(ValidationError):
        QueryPlannerResponse.model_validate(_response([_analysis(filters=[invalid_filter])]))


@pytest.mark.parametrize(
    "date_filter",
    [
        {
            "dimension": "task_date",
            "operator": "between",
            "start": "2025-01-01",
            "end": "2025-12-31",
        },
        {
            "dimension": "task_date",
            "operator": "between",
            "start": "2025-02-01",
            "end": "2025-02-28",
        },
    ],
)
def test_date_filter_accepts_only_valid_inclusive_between_ranges(date_filter):
    parsed = QueryPlannerResponse.model_validate(
        _response([_analysis(filters=[date_filter])])
    )
    assert parsed.analyses[0].filters[0].start == date_filter["start"]
    assert parsed.analyses[0].filters[0].end == date_filter["end"]


@pytest.mark.parametrize(
    "date_filter",
    [
        {
            "dimension": "task_date",
            "operator": "in",
            "values": ["2025"],
        },
        {
            "dimension": "date",
            "operator": "between",
            "start": "2025-01-01",
            "end": "2025-12-31",
        },
        {
            "dimension": "task_date",
            "operator": "between",
            "start": "2025-02-30",
            "end": "2025-12-31",
        },
        {
            "dimension": "task_date",
            "operator": "between",
            "start": "2025-12-31",
            "end": "2025-01-01",
        },
        {
            "dimension": "task_date",
            "operator": "between",
            "start": "2025-01-01",
        },
    ],
)
def test_date_filter_rejects_invalid_shapes_and_ranges(date_filter):
    with pytest.raises(ValidationError):
        QueryPlannerResponse.model_validate(_response([_analysis(filters=[date_filter])]))


def test_schema_and_strict_types_reject_unexpected_fields_and_coercion():
    extra = _response()
    extra["sql"] = "SELECT 1"
    with pytest.raises(ValidationError):
        QueryPlannerResponse.model_validate(extra)

    bad_type = _response([_analysis(include_empty=1)])
    with pytest.raises(ValidationError):
        QueryPlannerResponse.model_validate(bad_type)

    with pytest.raises(ValidationError):
        QueryPlannerResponse.model_validate(_response([_analysis(metrics=["tasks_count"])]))

    with pytest.raises(ValidationError):
        QueryPlannerResponse.model_validate(_response([_analysis(identifier="A0")]))


def test_semantic_ids_follow_runtime_catalog_then_require_local_registry_validation(engine):
    catalog = engine.registry.catalog("en")
    catalog["metrics"].append(
        {
            "id": "custom_measure",
            "label": "Custom measure",
            "unit": "count",
            "dataset": "tasks",
            "description": "Unregistered test metric",
            "aggregation": ["sum"],
        }
    )
    catalog["dimensions"].extend(
        [
            {
                "id": "custom_area",
                "label": "Custom area",
                "kind": "categorical",
                "dataset": "tasks",
                "filter_operations": ["in"],
            },
            {
                "id": "custom_day",
                "label": "Custom day",
                "kind": "date",
                "dataset": "tasks",
                "filter_operations": ["between"],
            },
        ]
    )
    response = _response(
        [
            _analysis(
                metrics=["custom_measure"],
                group_by=["custom_area"],
                filters=[
                    {
                        "dimension": "custom_day",
                        "operator": "between",
                        "start": "2025-01-01",
                        "end": "2025-12-31",
                    },
                    {
                        "dimension": "custom_area",
                        "operator": "in",
                        "values": ["North"],
                    },
                ],
            )
        ]
    )

    parsed = validate_query_planner_response(response, catalog)
    assert parsed.analyses[0].metrics == ["custom_measure"]
    with pytest.raises(ValidationError):
        QueryPlannerResponse.model_validate(response)

    schema = strict_json_schema(QueryPlannerResponse, catalog)
    definitions = schema["$defs"]
    assert "custom_measure" in definitions["Analysis"]["properties"]["metrics"]["items"]["enum"]
    assert "custom_area" in definitions["CategoricalFilter"]["properties"]["dimension"]["enum"]
    assert "custom_day" in definitions["DateFilter"]["properties"]["dimension"]["enum"]

    prepared, unsupported = response_to_engine_plans(
        response,
        engine.registry,
        engine.settings,
        "en",
    )
    assert not prepared
    assert unsupported == [
        {"phrase": "custom_measure", "reason_code": "unsupported_metric"}
    ]


def test_status_consistency_handles_ambiguity_unsupported_and_mixed_requests():
    unresolved = {
        "phrase": "المهام الطارئة",
        "reason_code": "undefined_business_definition",
    }
    clarification = {
        "analysis_ids": ["A1"],
        "question": "ما التعريف التشغيلي المعتمد؟",
    }
    clarified = _response(
        [
            _analysis(
                filters=[
                    {
                        "dimension": "task_date",
                        "operator": "between",
                        "start": "2025-01-01",
                        "end": "2025-12-31",
                    }
                ],
                unresolved=[unresolved],
            )
        ],
        status="clarification_needed",
        clarifications=[clarification],
    )
    assert validate_query_planner_response(clarified).status == "clarification_needed"

    mixed = _response(
        [_analysis(identifier="A1", unresolved=[unresolved])],
        status="unsupported",
        clarifications=[clarification],
        unsupported=[{"phrase": "forecast donations", "reason_code": "unsupported_operation"}],
    )
    assert validate_query_planner_response(mixed).unsupported_items[0].phrase == "forecast donations"

    invalid = deepcopy(clarified)
    invalid["status"] = "ready"
    with pytest.raises(ValidationError):
        QueryPlannerResponse.model_validate(invalid)
    invalid = deepcopy(mixed)
    invalid["status"] = "clarification_needed"
    with pytest.raises(ValidationError):
        QueryPlannerResponse.model_validate(invalid)


def test_registry_mapping_is_explicit_and_never_guesses_event_name(engine):
    analysis = _analysis(
        metrics=[
            "task_count",
            "participant_count",
            "volunteer_count",
            "non_volunteer_count",
        ],
        group_by=["activity_classification"],
        filters=[
            {
                "dimension": "branch",
                "operator": "in",
                "values": ["القاهرة", "North Branch", "قسم-A"],
            },
            {
                "dimension": "task_date",
                "operator": "between",
                "start": "2025-01-01",
                "end": "2025-12-31",
            },
        ],
    )
    response = _response([analysis])
    prepared, unsupported = response_to_engine_plans(
        response, engine.registry, engine.settings, "ar"
    )

    assert not unsupported
    query_plan = prepared[0]["query_plan"]
    assert query_plan.metrics == [
        "tasks_count",
        "participants_total",
        "volunteers_total",
        "non_volunteers_total",
    ]
    assert query_plan.dimension == "activity_category"
    assert query_plan.filters[0].value == ["القاهرة", "North Branch", "قسم-A"]
    assert query_plan.date_range.start == "2025-01-01"
    assert query_plan.date_range.end == "2025-12-31"

    internal_date, date_unsupported = response_to_engine_plans(
        _response(
            [
                _analysis(
                    filters=[
                        {
                            "dimension": "date",
                            "operator": "between",
                            "start": "2025-01-01",
                            "end": "2025-12-31",
                        }
                    ]
                )
            ]
        ),
        engine.registry,
        engine.settings,
        "ar",
    )
    assert not internal_date
    assert date_unsupported == [
        {"phrase": "date", "reason_code": "unsupported_dimension"}
    ]

    services, service_unsupported = response_to_engine_plans(
        _response(
            [
                _analysis(
                    metrics=["service_totals"],
                    group_by=["category"],
                )
            ]
        ),
        engine.registry,
        engine.settings,
        "ar",
    )
    assert not service_unsupported
    assert services[0]["query_plan"].metrics == ["service_counts_total"]

    event_name, unsupported = response_to_engine_plans(
        _response([_analysis(group_by=["event_name"])]),
        engine.registry,
        engine.settings,
        "ar",
    )
    assert not event_name
    assert unsupported == [
        {"phrase": "event_name", "reason_code": "unsupported_dimension"}
    ]


@pytest.mark.parametrize(
    ("semantic_id", "registry_id", "metric"),
    [
        ("branch", "branch", "task_count"),
        ("activity_classification", "activity_category", "task_count"),
        ("activity_type", "activity_type", "task_count"),
        ("activity_details", "activity_detail", "task_count"),
        ("category", "service_category", "service_totals"),
        ("event_type", "event_type", "task_count"),
    ],
)
def test_approved_dimension_mappings_target_real_registry_ids(
    engine, semantic_id, registry_id, metric
):
    prepared, unsupported = response_to_engine_plans(
        _response([_analysis(metrics=[metric], group_by=[semantic_id])]),
        engine.registry,
        engine.settings,
        "en",
    )

    assert not unsupported
    assert prepared[0]["query_plan"].dimension == registry_id


def test_rank_uses_the_user_selected_sort_metric(engine):
    prepared, unsupported = response_to_engine_plans(
        _response(
            [
                _analysis(
                    intent="rank",
                    metrics=["task_count", "participant_count"],
                    group_by=["branch"],
                    sort={"metric": "participant_count", "direction": "asc"},
                )
            ]
        ),
        engine.registry,
        engine.settings,
        "en",
    )

    assert not unsupported
    item = prepared[0]
    query = engine.analytics.builder.build_aggregate(
        item["validated"],
        engine.registry.dataset("tasks"),
        item["validated"].metric_by_dataset["tasks"],
        snapshot_id=1,
        dimension=item["validated"].dimension_def,
        limit=500,
        order="asc",
    )
    sort_alias = next(
        alias
        for alias, metric_id in query.metric_aliases.items()
        if metric_id == "participants_total"
    )
    assert item["query_plan"].sort_metric == "participants_total"
    assert f"ORDER BY {sort_alias} ASC" in query.sql


def test_top_n_is_ranked_per_parent_by_each_selected_metric(engine):
    rows = []
    code = 1
    inputs = {
        "Cairo": [
            ("Alpha", 4, 1, 1),
            ("Beta", 3, 2, 2),
            ("Gamma", 2, 10, 3),
            ("Delta", 1, 30, 10),
        ],
        "Giza": [
            ("Alpha", 1, 40, 10),
            ("Beta", 2, 5, 4),
            ("Gamma", 3, 2, 1),
            ("Delta", 4, 1, 1),
        ],
    }
    for branch, categories in inputs.items():
        for category, task_total, participants_each, services_each in categories:
            for _ in range(task_total):
                rows.append(
                    row(
                        f"T-{code:03}",
                        "2026-01-05",
                        branch,
                        volunteers=0,
                        non_volunteers=participants_each,
                        participants=participants_each,
                        services=[("Family", services_each)],
                        levels=(category, "Type", "Detail", "Kind", "Name", "Event"),
                    )
                )
                code += 1

    synced = SyncService(engine.repository).run(
        DictSource(HEADERS, rows),
        trigger="top-n-test",
    )
    assert synced.ok, synced.message

    engine.interpreter = FixedPlanner(
        _response(
            [
                _analysis(
                    identifier="A1",
                    intent="rank",
                    metrics=["task_count", "participant_count"],
                    group_by=["branch", "activity_classification"],
                    top_n=2,
                    rank_scope=["branch"],
                    sort={"metric": "participant_count", "direction": "desc"},
                ),
                _analysis(
                    identifier="A2",
                    intent="rank",
                    metrics=["service_totals"],
                    group_by=["branch", "activity_classification"],
                    top_n=2,
                    rank_scope=["branch"],
                    sort={"metric": "service_totals", "direction": "desc"},
                ),
            ]
        )
    )
    answer = engine.ask(
        question="Top two activity categories by branch using participants and services",
        user_key="top-n-per-parent",
    )["answer"]

    assert answer["planner_status"] == "ready"
    task_rows = answer["analyses"][0]["result"]["series"]
    service_rows = answer["analyses"][1]["result"]["series"]

    def ranked_categories(series, metric):
        return {
            branch: [
                (item["groups"]["activity_category"], item[metric], item["rank"])
                for item in series
                if item["groups"]["branch"] == branch
            ]
            for branch in ("Cairo", "Giza")
        }

    assert ranked_categories(task_rows, "participants_total") == {
        "Cairo": [("Delta", 30, 1), ("Gamma", 20, 2)],
        "Giza": [("Alpha", 40, 1), ("Beta", 10, 2)],
    }
    assert ranked_categories(service_rows, "service_counts_total") == {
        "Cairo": [("Delta", 10, 1), ("Beta", 6, 2)],
        "Giza": [("Alpha", 10, 1), ("Beta", 8, 2)],
    }
    assert all(len(items) == 2 for items in ranked_categories(task_rows, "participants_total").values())
    assert all(len(items) == 2 for items in ranked_categories(service_rows, "service_counts_total").values())


def test_new_conversation_can_be_created_before_a_snapshot_exists(repository):
    conversation_id = repository.create_conversation(
        user_key="planner-no-snapshot",
        title="question",
        snapshot_id=None,
    )
    assert repository.get_conversation(
        conversation_id,
        user_key="planner-no-snapshot",
    )["conversation_id"] == conversation_id


class FixedPlanner:
    key = "test-planner"

    def __init__(self, response):
        self.response = response
        self.histories = []

    def interpret(self, question, catalog, history=None):
        self.histories.append(deepcopy(history or []))
        return deepcopy(self.response)


def _pending_categorical_response(analysis, *, question="Which approved field and value should define this term?", dimension=None):
    concept = analysis["unresolved_concepts"][0]
    clarification = {
        "analysis_ids": [analysis["id"]],
        "question": question,
        "concepts": [concept],
        "expected_type": "categorical_dimension_value" if dimension is None else "categorical_value",
        "available_dimensions": ["activity_classification", "activity_type"] if dimension is None else [dimension],
        "selected_dimension": dimension,
    }
    return _response([analysis], status="clarification_needed", clarifications=[clarification])


EXACT_EMERGENCY_REQUEST = (
    "\u0639\u062f\u062f \u0627\u0644\u0645\u0647\u0627\u0645 \u0627\u0644\u0637\u0627\u0631\u0626\u0629 "
    "\u062e\u0644\u0627\u0644 2025 \u062d\u0633\u0628 \u0627\u0644\u0641\u0631\u0639."
)
EXPLICIT_CLASSIFICATION = "\u062a\u0635\u0646\u064a\u0641 \u0646\u0634\u0627\u0637: \u0637\u0627\u0631\u0626"
SHORT_CLASSIFICATION_CONFIRMATION = "\u0646\u0639\u0645\u060c \u0637\u0627\u0631\u0626."
EXACT_EMERGENCY_REQUEST_MOJIBAKE = EXACT_EMERGENCY_REQUEST.encode("utf-8").decode("latin-1")


def test_multiple_analyses_execute_together_and_join_only_for_approved_dimensions(engine):
    response = _response(
        [
            _analysis(identifier="A1", group_by=["branch"]),
            _analysis(
                identifier="A2",
                metrics=["service_totals"],
                group_by=["activity_type"],
                filters=[
                    {
                        "dimension": "task_date",
                        "operator": "between",
                        "start": "2026-01-01",
                        "end": "2026-12-31",
                    }
                ],
            ),
        ]
    )
    engine.interpreter = FixedPlanner(response)

    result = engine.ask(question="tasks by branch and service totals by activity type", user_key="multi")
    answer = result["answer"]

    assert answer["planner_status"] == "ready"
    assert [item["id"] for item in answer["analyses"]] == ["A1", "A2"]
    assert {row["dimension"]: row["tasks_count"] for row in answer["analyses"][0]["result"]["series"]} == {
        "القاهرة": 2,
        "الجيزة": 1,
        "الإسكندرية": 1,
    }
    assert answer["analyses"][1]["result"]["series"] == [
        {"dimension": "عيادة", "service_counts_total": 29}
    ]


@pytest.mark.parametrize("status", ["clarification_needed", "unsupported"])
def test_nonready_plans_execute_no_analytics_queries(engine, monkeypatch, status):
    clarification = {
        "analysis_ids": ["A1"],
        "question": "ما التعريف المعتمد؟",
    }
    unsupported = (
        [{"phrase": "forecast", "reason_code": "unsupported_operation"}]
        if status == "unsupported"
        else []
    )
    engine.interpreter = FixedPlanner(
        _response(
            [_analysis()],
            status=status,
            clarifications=[clarification],
            unsupported=unsupported,
        )
    )
    calls = []
    monkeypatch.setattr(engine.analytics, "run", lambda *args, **kwargs: calls.append("run"))

    answer = engine.ask(question="please clarify or unsupported", user_key=f"atomic-{status}")["answer"]

    assert answer["planner_status"] == status
    assert answer["analyses"][0]["result"] is None
    assert calls == []


def test_ready_plan_with_one_invalid_analysis_executes_none(engine, monkeypatch):
    engine.interpreter = FixedPlanner(
        _response(
            [
                _analysis(identifier="A1"),
                _analysis(identifier="A2", group_by=["event_name"]),
            ]
        )
    )
    calls = []
    monkeypatch.setattr(engine.analytics, "run", lambda *args, **kwargs: calls.append("run"))

    answer = engine.ask(question="two analyses, one unsupported group", user_key="atomic-invalid")["answer"]

    assert answer["planner_status"] == "unsupported"
    assert answer["unsupported_items"] == [
        {"phrase": "event_name", "reason_code": "unsupported_dimension"}
    ]
    assert calls == []


def test_current_plan_is_structured_isolated_and_unaffected_analysis_ids_are_preserved(engine):
    initial = _response(
        [
            _analysis(identifier="A1", group_by=["branch"]),
            _analysis(
                identifier="A2",
                metrics=["service_totals"],
                group_by=["category"],
            ),
        ]
    )
    updated = _response(
        [
            _analysis(
                identifier="A1",
                intent="rank",
                group_by=["branch"],
                sort={"metric": "task_count", "direction": "desc"},
            ),
            _analysis(
                identifier="A88",
                metrics=["service_totals"],
                group_by=["category"],
            ),
        ]
    )
    planner = FixedPlanner(initial)
    engine.interpreter = planner
    first = engine.ask(question="tasks by branch, services by category", user_key="isolated")
    planner.response = updated
    second = engine.ask(
        question="rank the first; keep the second",
        user_key="isolated",
        conversation_id=first["conversation_id"],
    )

    assert planner.histories[0] == []
    assert planner.histories[1][0]["current_plan"]["analyses"][1]["id"] == "A2"
    assert planner.histories[1][0]["current_plan"]["analyses"][1].get("result") is None
    assert [item["id"] for item in second["answer"]["analyses"]] == ["A1", "A2"]
    assert (
        second["answer"]["planner_plan"]["analyses"][1]
        == first["answer"]["planner_plan"]["analyses"][1]
    )

    separate = engine.ask(question="new question", user_key="isolated")
    assert planner.histories[2] == []


def test_current_conversation_definition_resolves_an_unresolved_concept(engine):
    unresolved = {
        "phrase": "المهام الطارئة",
        "reason_code": "undefined_business_definition",
    }
    planner = FixedPlanner(
        _response(
            [_analysis(unresolved=[unresolved])],
            status="clarification_needed",
            clarifications=[
                {"analysis_ids": ["A1"], "question": "ما التعريف المعتمد؟"}
            ],
        )
    )
    engine.interpreter = planner
    first = engine.ask(question="كم عدد المهام الطارئة؟", user_key="definition")
    planner.response = _response(
        [
            _analysis(
                filters=[
                    {
                        "dimension": "activity_classification",
                        "operator": "in",
                        "values": ["طارئ"],
                    }
                ]
            )
        ]
    )

    second = engine.ask(
        question="المهام الطارئة معناها تصنيف النشاط هو طارئ",
        user_key="definition",
        conversation_id=first["conversation_id"],
    )

    assert second["answer"]["planner_status"] == "ready"
    assert second["answer"]["analyses"][0]["plan"]["filters"] == [
        {"field": "activity_category", "op": "eq", "value": "طارئ"}
    ]
    assert second["answer"]["analyses"][0]["result"] is not None


def test_unchanged_analysis_ids_are_preserved_without_reordering():
    old = _response(
        [
            _analysis(identifier="A1", group_by=["branch"]),
            _analysis(identifier="A2", metrics=["service_totals"], group_by=["category"]),
        ]
    )
    updated = _response(
        [
            _analysis(identifier="A12", metrics=["service_totals"], group_by=["category"]),
            _analysis(identifier="A11", group_by=["branch"]),
        ]
    )
    result = preserve_unchanged_analysis_ids(old, updated)
    assert [item["id"] for item in result["analyses"]] == ["A2", "A1"]
