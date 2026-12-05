"""Atomic synchronization and namespace isolation."""

from __future__ import annotations

import pytest

from intelligence.errors import NotFoundError, SourceError
from intelligence.eoc import mapping as m
from intelligence.eoc.sync import SyncService
from intelligence.tests.conftest import HEADERS, DictSource, row


def test_publish_is_visible_only_after_commit(repository, sample_rows):
    outcome = SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    assert outcome.ok
    published = repository.latest_published()
    assert published is not None
    assert published.snapshot_id == outcome.snapshot_id
    assert repository.latest_any().status == "SUCCESS"


def test_failed_sync_keeps_previous_snapshot(repository, sample_rows):
    first = SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    assert first.ok

    failing = SyncService(repository).run(
        DictSource(HEADERS, sample_rows, fail=SourceError("source down")), trigger="test"
    )
    assert not failing.ok
    assert failing.error_code == "SOURCE_UNAVAILABLE"

    still = repository.latest_published()
    assert still is not None
    assert still.snapshot_id == first.snapshot_id
    assert repository.latest_any().status == "FAILED"


def test_failed_snapshot_discards_staged_rows(repository, adapter, sample_rows):
    first = SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    failing = SyncService(repository).run(
        DictSource(HEADERS, sample_rows, fail=SourceError("boom")), trigger="test"
    )
    rows = adapter.query(
        f"SELECT COUNT(*) FROM {adapter.table_ref('intelligence.fact_tasks')} WHERE snapshot_id = %s",
        [int(repository.latest_any().snapshot_id)],
    )
    assert rows[0][0] == 0
    assert first.ok
    assert failing.snapshot_id is None


def test_missing_required_tab_blocks_publish(repository, sample_rows):
    outcome = SyncService(repository).run(
        DictSource(HEADERS, sample_rows), trigger="test", tab="Final EOC", required_tabs=["Other"]
    )
    assert not outcome.ok
    assert outcome.error_code == "SOURCE_TAB_MISSING"
    assert repository.latest_published() is None


def test_structural_failure_blocks_publish(repository, sample_rows):
    broken = [h for h in HEADERS if h != m.H_TASK_CODE]
    outcome = SyncService(repository).run(DictSource(broken, sample_rows), trigger="test")
    assert not outcome.ok
    assert outcome.error_code == "SYNC_STRUCTURE_INVALID"
    assert repository.latest_published() is None


def test_changing_service_pair_count_is_supported(repository):
    headers = [
        m.H_TASK_CODE, m.H_DATE, m.H_MONTH, m.H_BRANCH,
        "تصنيف النشاط", "نوع النشاط", "تفاصيل النشاط", "النوع", "اسم النوع", "نوع الحدث",
        "اسم المهمة بالتفصيل", "عدد المتطوعين", "عدد غير المتطوعين", "عدد المشاركين",
        m.H_SERVICE_CATEGORY, m.H_SERVICE_COUNT,
        m.H_SERVICE_CATEGORY, m.H_SERVICE_COUNT,
        m.H_INDIRECT, m.H_NOTES,
    ]
    values = [
        "T-1", "2026-01-05", "2026-01", "القاهرة",
        "صحة", "عيادة", "كشف", "خدمي", "طبي", "حملة",
        "مهمة", 2, 3, 5,
        "أسر", 10,
        "أطفال", 4,
        0, "",
    ]
    outcome = SyncService(repository).run(DictSource(headers, [values]), trigger="test")
    assert outcome.ok
    assert outcome.counts["service_pairs_detected"] == 2
    assert outcome.counts["services"] == 2


def test_publishing_retires_the_previous_snapshot(repository, sample_rows):
    first = SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    second = SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    assert first.ok and second.ok
    published = repository.latest_published()
    assert published.snapshot_id == second.snapshot_id
    history = repository.snapshot_history()
    assert sum(1 for item in history if item["is_published"]) == 1


def test_conversations_are_isolated_per_user(repository):
    conversation = repository.create_conversation(user_key="1", title="سؤال", snapshot_id=None)
    repository.append_message(conversation_id=conversation, user_key="1", role="user", content="مرحبا")

    assert repository.get_conversation(conversation, user_key="1")["conversation_id"] == conversation
    assert repository.list_conversations("2") == []
    assert len(repository.messages(conversation, user_key="1")) == 1
    with pytest.raises(NotFoundError):
        repository.get_conversation(conversation, user_key="2")
    with pytest.raises(NotFoundError):
        repository.messages(conversation, user_key="2")


def test_conversation_message_limit_keeps_the_most_recent_context(repository):
    conversation = repository.create_conversation(
        user_key="1", title="context", snapshot_id=None
    )
    for index in range(5):
        repository.append_message(
            conversation_id=conversation,
            user_key="1",
            role="user",
            content=f"message-{index}",
        )

    messages = repository.messages(conversation, user_key="1", limit=2)

    assert [message["content"] for message in messages] == ["message-3", "message-4"]


def test_metric_override_round_trip(repository):
    assert repository.metric_overrides() == {}
    repository.set_metric_enabled("tasks_count", False, updated_by="1")
    assert repository.metric_overrides()["tasks_count"] is False
    from intelligence.eoc.registry_factory import build_registry

    registry = build_registry(repository)
    assert registry.metric("tasks_count") is None


def test_quality_findings_are_stored(repository):
    rows = [row("T-1", "2026-01-05", "القاهرة", volunteers=1, non_volunteers=1, participants=9)]
    outcome = SyncService(repository).run(DictSource(HEADERS, rows), trigger="test")
    assert outcome.ok
    summary = repository.finding_summary(outcome.snapshot_id)
    assert summary["total"] >= 1
    assert any(item["code"] == "PARTICIPANT_FORMULA_CONFLICT" for item in summary["by_code"])


@pytest.mark.parametrize("invalid_kind", ["missing", "duplicate"])
def test_invalid_task_ids_block_snapshot_and_return_quality_details(
    repository, sample_rows, invalid_kind
):
    first = SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    assert first.ok

    if invalid_kind == "missing":
        invalid_rows = sample_rows + [row("", "2026-03-01", "القاهرة")]
    else:
        invalid_rows = sample_rows + [row("T-001", "2026-03-01", "القاهرة")]

    outcome = SyncService(repository).run(DictSource(HEADERS, invalid_rows), trigger="test")

    assert not outcome.ok
    assert outcome.error_code == "SYNC_DATA_QUALITY_INVALID"
    assert outcome.counts["rows_read"] == len(invalid_rows)
    assert outcome.findings["total"] > 0
    response = outcome.to_dict()
    assert response["counts"]["rows_read"] == len(invalid_rows)
    assert response["findings"]["items"]
    assert repository.latest_published().snapshot_id == first.snapshot_id
    assert repository.latest_any().status == "FAILED"

    if invalid_kind == "missing":
        assert outcome.counts["missing_task_ids"] == 1
        assert outcome.counts["missing_task_id_rows"]
        assert any(
            item["code"] == "MISSING_TASK_ID" and item["subject"].startswith("row:")
            for item in outcome.findings["items"]
        )
    else:
        assert outcome.counts["duplicate_task_codes"] == 1
        assert outcome.counts["duplicate_task_code_values"] == ["T-001"]
        assert any(
            item["code"] == "DUPLICATE_TASK_ID" and item["subject"] == "T-001"
            for item in outcome.findings["items"]
        )


def test_nonempty_invalid_number_blocks_snapshot(repository):
    invalid_row = row("T-1", "2026-01-05", "القاهرة")
    invalid_row[11] = "غير متاح"

    outcome = SyncService(repository).run(DictSource(HEADERS, [invalid_row]), trigger="test")

    assert not outcome.ok
    assert outcome.error_code == "SYNC_DATA_QUALITY_INVALID"
    assert outcome.counts["invalid_numbers"] == 1
    assert any(item["code"] == "INVALID_NUMBER" for item in outcome.findings["items"])
    assert repository.latest_published() is None


def test_audit_entries_are_written(repository, sample_rows):
    SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    entries = repository.audit_entries()
    assert any(entry["action"] == "sync.publish" for entry in entries)
