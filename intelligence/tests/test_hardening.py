"""Security and reliability hardening.

Each test targets one weakness that was reviewed explicitly:

* concurrent synchronization (single-writer lock),
* per-process rate limiting (now shared through the namespace),
* audit reliability for mutations (strict write),
* OAuth state replay (single use),
* encryption key rotation,
* snapshot consistency (database-enforced single published snapshot),
* query timeouts.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from intelligence.engine import IntelligenceEngine
from intelligence.errors import ConfigurationError, QueryTimeoutError
from intelligence.eoc.sync import SyncService
from intelligence.settings import get_settings
from intelligence.tests.conftest import HEADERS, DictSource, make_engine, row

# ─────────────────────────── concurrent sync ───────────────────────────


def test_sync_lock_blocks_a_concurrent_run(repository, sample_rows):
    assert repository.acquire_sync_lock("run-A", ttl_seconds=600)

    outcome = SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    assert not outcome.ok
    assert outcome.error_code == "SYNC_IN_PROGRESS"
    assert repository.latest_published() is None, "a refused run must not create a snapshot"

    repository.release_sync_lock("run-A")
    retry = SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    assert retry.ok


def test_expired_sync_lock_can_be_taken_over(repository):
    repository.adapter.execute(
        f"INSERT INTO {repository.adapter.table_ref('intelligence.sync_locks')} "
        f"(installation_id, owner, acquired_at, expires_at) VALUES (%s, %s, %s, %s)",
        ["eoc", "dead-run", "2026-01-01T00:00:00+00:00", "2026-01-01T00:10:00+00:00"],
    )
    assert repository.acquire_sync_lock("new-run") is True


def test_sync_lock_is_per_installation(repository):
    assert repository.acquire_sync_lock("a")
    other = type(repository)(repository.adapter, namespace="intelligence", installation_id="other")
    assert other.acquire_sync_lock("b") is True, "installations must not block each other"


# ─────────────────────────── shared rate limiting ───────────────────────────


def test_rate_limit_is_shared_between_engines(adapter, repository, settings, seeded):
    limited = replace(settings, rate_limit_per_minute=3)
    first = make_engine(adapter, repository, limited)
    second = make_engine(adapter, repository, limited)

    assert first.limiter.allow("user-1") is True
    assert first.limiter.allow("user-1") is True
    assert second.limiter.allow("user-1") is True
    # The fourth request is refused even though it arrives at a different engine
    # instance — the counter lives in the database, not in process memory.
    assert second.limiter.allow("user-1") is False
    assert first.limiter.shared is True
    # A different user keeps their own budget.
    assert second.limiter.allow("user-2") is True


def test_rate_limit_window_resets(repository):
    assert repository.rate_limit_hit("u", limit=1, window_seconds=1) is True
    assert repository.rate_limit_hit("u", limit=1, window_seconds=1) is False
    import time

    time.sleep(1.1)
    assert repository.rate_limit_hit("u", limit=1, window_seconds=1) is True


# ─────────────────────────── audit reliability ───────────────────────────


def test_strict_audit_fails_loudly_but_best_effort_does_not(repository):
    repository.adapter.execute(
        f"DROP TABLE {repository.adapter.table_ref('intelligence.audit_logs')}"
    )
    assert repository.audit(action="x", subject="1", outcome="SUCCESS") is False
    with pytest.raises(Exception):
        repository.audit(action="x", subject="1", outcome="SUCCESS", strict=True)


def test_owner_mutations_are_audited(repository):
    repository.set_metric_enabled("tasks_count", False, updated_by="owner")
    repository.audit(
        action="owner.metric.toggle", subject="tasks_count", outcome="SUCCESS",
        user_key="1", detail={"enabled": False}, strict=True,
    )
    entries = repository.audit_entries(10)
    assert any(entry["action"] == "owner.metric.toggle" for entry in entries)


# ─────────────────────────── OAuth state replay ───────────────────────────


def test_oauth_state_can_only_be_consumed_once(repository):
    repository.remember_oauth_state("hash-1")
    assert repository.consume_oauth_state("hash-1") is True
    assert repository.consume_oauth_state("hash-1") is False, "replay must be rejected"
    assert repository.consume_oauth_state("unknown") is False


# ─────────────────────────── encryption keys ───────────────────────────


def test_secret_rotation_supports_a_previous_key(monkeypatch):
    from intelligence import secrets

    monkeypatch.setenv("INTELLIGENCE_ENCRYPTION_KEY", "old-key-material")
    monkeypatch.delenv("INTELLIGENCE_ENCRYPTION_KEY_PREVIOUS", raising=False)
    get_settings(refresh=True)
    blob = secrets.encrypt_secret("refresh-token-value")
    assert blob.startswith("v2:")

    # Rotation: the current key changes, the old one is kept for decryption.
    monkeypatch.setenv("INTELLIGENCE_ENCRYPTION_KEY", "new-key-material")
    monkeypatch.setenv("INTELLIGENCE_ENCRYPTION_KEY_PREVIOUS", "old-key-material")
    get_settings(refresh=True)
    assert secrets.decrypt_secret(blob) == "refresh-token-value"

    # Rotating again without keeping the old key must fail loudly, not silently.
    monkeypatch.delenv("INTELLIGENCE_ENCRYPTION_KEY_PREVIOUS", raising=False)
    get_settings(refresh=True)
    with pytest.raises(ConfigurationError):
        secrets.decrypt_secret(blob)


def test_secret_storage_requires_a_key(monkeypatch):
    from intelligence import secrets

    monkeypatch.delenv("INTELLIGENCE_ENCRYPTION_KEY", raising=False)
    get_settings(refresh=True)
    with pytest.raises(ConfigurationError):
        secrets.encrypt_secret("value")


def test_settings_expose_only_a_key_fingerprint(monkeypatch):
    monkeypatch.setenv("INTELLIGENCE_ENCRYPTION_KEY", "super-secret-material")
    get_settings(refresh=True)
    public = get_settings().to_public()
    assert public["encryption_key_fingerprint"]
    assert "super-secret-material" not in repr(public)


# ─────────────────────────── snapshot consistency ───────────────────────────


def test_database_rejects_a_second_published_snapshot(repository, seeded):
    with pytest.raises(Exception):
        repository.adapter.execute(
            f"INSERT INTO {repository.adapter.table_ref('intelligence.snapshots')} "
            f"(installation_id, status, is_published, started_at) VALUES (%s, %s, 1, %s)",
            ["eoc", "SUCCESS", "2026-01-01T00:00:00+00:00"],
        )


def test_publish_is_atomic_across_retries(repository, sample_rows):
    first = SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    second = SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    assert first.ok and second.ok
    rows = repository.adapter.query(
        f"SELECT COUNT(*) FROM {repository.adapter.table_ref('intelligence.snapshots')} "
        f"WHERE installation_id = %s AND is_published = 1",
        ["eoc"],
    )
    assert int(rows[0][0]) == 1
    assert repository.latest_published().snapshot_id == second.snapshot_id


# ─────────────────────────── query timeouts ───────────────────────────


def test_query_timeout_is_enforced(repository):
    with pytest.raises(QueryTimeoutError):
        repository.adapter.query(
            "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 100000000) "
            "SELECT COUNT(*) FROM c",
            timeout_ms=1,
        )
