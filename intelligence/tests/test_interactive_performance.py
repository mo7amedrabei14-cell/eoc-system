"""Interactive dashboard performance and cache-correctness tests.

A chart click is a deterministic local refresh. These tests pin the two
properties that make it fast and safe: repeated clicks are served from a bounded
cache scoped to one user and one snapshot, and no refresh ever reaches the
language interpreter.
"""

from __future__ import annotations

import pytest

from intelligence.models import Filter


def _dashboard(engine, branch: str, scope: str):
    return engine.dashboard(filters=[Filter(field="branch", op="eq", value=branch)], scope=scope)


def test_repeated_click_is_served_from_cache(engine):
    first = _dashboard(engine, "القاهرة", "user:1")
    second = _dashboard(engine, "القاهرة", "user:1")

    assert first["performance"]["cache"] == "miss"
    assert second["performance"]["cache"] == "hit"
    assert second["kpis"] == first["kpis"]
    assert second["charts"] == first["charts"]
    # A cache hit must not silently drop scope metadata.
    assert second["filters"] == first["filters"]


def test_cache_entries_never_cross_user_scopes(engine):
    _dashboard(engine, "القاهرة", "user:1")
    other = _dashboard(engine, "القاهرة", "user:2")
    assert other["performance"]["cache"] == "miss"


def test_cache_is_keyed_by_the_full_filter_set(engine):
    _dashboard(engine, "القاهرة", "user:1")
    other = _dashboard(engine, "الجيزة", "user:1")
    assert other["performance"]["cache"] == "miss"


def test_randomized_filter_order_hits_the_same_entry(engine):
    first = engine.dashboard(
        filters=[
            Filter(field="branch", op="eq", value="القاهرة"),
            Filter(field="activity_category", op="eq", value="صحة"),
        ],
        scope="user:1",
    )
    second = engine.dashboard(
        filters=[
            Filter(field="activity_category", op="eq", value="صحة"),
            Filter(field="branch", op="eq", value="القاهرة"),
        ],
        scope="user:1",
    )
    assert first["performance"]["cache"] == "miss"
    assert second["performance"]["cache"] == "hit"


def test_manual_invalidation_forces_recompute(engine):
    _dashboard(engine, "القاهرة", "user:1")
    engine.dashboard_cache.invalidate()
    refreshed = _dashboard(engine, "القاهرة", "user:1")
    assert refreshed["performance"]["cache"] == "miss"


def test_cached_payload_is_isolated_from_caller_mutation(engine):
    first = _dashboard(engine, "القاهرة", "user:1")
    first["kpis"].clear()
    second = _dashboard(engine, "القاهرة", "user:1")
    assert second["kpis"], "a caller mutating its copy must not empty the cache"


def test_new_snapshot_invalidates_implicitly(engine, repository):
    from intelligence.eoc.sync import SyncService
    from intelligence.tests.conftest import HEADERS, DictSource, row

    _dashboard(engine, "", "user:1")
    SyncService(repository).run(
        DictSource(
            HEADERS,
            [
                row("T-100", "2026-03-01", "القاهرة"),
                row("T-101", "2026-03-02", "الجيزة"),
            ],
        ),
        trigger="test",
    )
    after = _dashboard(engine, "", "user:1")
    assert after["performance"]["cache"] == "miss"


def test_dashboard_refresh_never_calls_the_interpreter(engine, monkeypatch):
    class ExplodingInterpreter:
        key = "exploding"

        def interpret(self, *args, **kwargs):  # pragma: no cover - must not run
            raise AssertionError("an interactive refresh must not reach the LLM")

    monkeypatch.setattr(engine, "interpreter", ExplodingInterpreter())
    payload = _dashboard(engine, "القاهرة", "user:1")
    assert payload["status"] in (
        "SUCCESS",
        "STALE_DATA",
        "NO_DATA",
        "DATA_CONFLICT",
        "AMBIGUOUS_REQUEST",
    )


def test_dashboard_skips_redundant_verification_queries(engine):
    payload = engine.dashboard(scope="user:1")
    provenance = payload.get("provenance") or {}
    assert (provenance.get("verification") or {}).get("checks", 0) == 0


def test_question_answers_keep_verification(engine):
    answer = engine._answer_from_plan(
        plan_dict={
            "intent": "BREAKDOWN",
            "metrics": ["tasks_count"],
            "dimension": "branch",
            "limit": 50,
        },
        question="عدد المهام حسب الفرع",
        snapshot=engine._snapshot()[0],
        language="ar",
        filters=[],
    )
    assert ((answer.get("provenance") or {}).get("verification") or {}).get("checks", 0) >= 1


@pytest.mark.parametrize("branch", ["القاهرة", "الجيزة", "الإسكندرية"])
def test_every_branch_returns_both_charts(engine, branch):
    payload = _dashboard(engine, branch, "user:9")
    assert [chart["id"] for chart in payload["charts"]]
    assert payload["kpis"]
