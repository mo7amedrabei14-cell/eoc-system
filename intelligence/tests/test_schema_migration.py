"""Schema migration reliability.

A namespace created before the current schema version must gain its columns,
keep every row it already had, and only then record the new version. Repeating
the start-up migration must be a no-op, and a migration that did not actually
happen must never be recorded as success.
"""

from __future__ import annotations

import os

import pytest

from intelligence import version
from intelligence.adapters.sqlite_adapter import SQLiteAdapter
from intelligence.eoc.repository import Repository
from intelligence.errors import SchemaMigrationError

# The source-field catalog as it existed at schema version 3: everything except
# the Owner-governed semantic metadata added in version 4.
PRE_V4_SOURCE_FIELDS = """
CREATE TABLE source_fields (
    installation_id TEXT NOT NULL,
    field_id TEXT NOT NULL,
    header_raw TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT,
    rows_seen INTEGER NOT NULL DEFAULT 0,
    non_null INTEGER NOT NULL DEFAULT 0,
    distinct_count INTEGER NOT NULL DEFAULT 0,
    coverage REAL,
    discovered_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (installation_id, field_id)
)
"""

V4_COLUMNS = {
    "label_ar",
    "label_en",
    "role",
    "aggregation",
    "unit",
    "aliases",
    "review_note",
    "reviewed_by",
    "reviewed_at",
}


def _pre_v4_repository(path: str) -> Repository:
    adapter = SQLiteAdapter(path, namespace="intelligence")
    adapter.execute(
        "CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    adapter.execute(PRE_V4_SOURCE_FIELDS)
    adapter.execute(
        "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
        [3, "2026-01-01T00:00:00+00:00"],
    )
    # A real decision recorded by the previous version: it must survive.
    adapter.execute(
        "INSERT INTO source_fields (installation_id, field_id, header_raw, kind, status, reason, "
        "rows_seen, non_null, distinct_count, coverage, discovered_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            "eoc",
            "region",
            "منطقة التنفيذ",
            "categorical",
            "approved",
            None,
            6,
            6,
            3,
            1.0,
            "2026-01-01T00:00:00+00:00",
            "2026-01-02T00:00:00+00:00",
        ],
    )
    return Repository(adapter, namespace="intelligence", installation_id="eoc")


def test_a_pre_v4_namespace_is_migrated_without_losing_rows(tmp_path):
    repository = _pre_v4_repository(str(tmp_path / "migrate.db"))
    try:
        assert repository.schema_version() == 3
        assert not (V4_COLUMNS & repository._column_names("source_fields"))

        assert repository.ensure_schema() == version.SCHEMA_VERSION

        assert V4_COLUMNS <= repository._column_names("source_fields")
        assert {"extras"} <= repository._column_names("fact_tasks")

        stored = repository.source_fields()
        assert len(stored) == 1
        field = stored[0]
        # Discovery statistics and the earlier approval are untouched.
        assert field["field_id"] == "region"
        assert field["header"] == "منطقة التنفيذ"
        assert field["status"] == "approved"
        assert field["distinct_count"] == 3
        # The new metadata columns have safe defaults.
        assert field["label_ar"] == ""
        assert field["role"] == ""
        assert field["aggregation"] == ""
        assert field["aliases"] == []
        assert field["reviewed_by"] == ""
        assert field["reviewed_at"] == ""
    finally:
        repository.adapter.close()


def test_repeating_the_migration_is_idempotent(tmp_path):
    repository = _pre_v4_repository(str(tmp_path / "repeat.db"))
    try:
        assert repository.ensure_schema() == version.SCHEMA_VERSION
        first = repository.source_fields()
        assert repository.ensure_schema() == version.SCHEMA_VERSION
        assert repository.ensure_schema() == version.SCHEMA_VERSION
        assert repository.source_fields() == first
        versions = repository.adapter.query(
            f"SELECT version FROM {repository._t('schema_version')} ORDER BY version"
        )
        assert [row[0] for row in versions] == [3, version.SCHEMA_VERSION]
    finally:
        repository.adapter.close()


def test_a_failed_column_migration_is_not_recorded(tmp_path, monkeypatch):
    """A real migration error must surface, not be swallowed into a version bump."""

    repository = _pre_v4_repository(str(tmp_path / "failed.db"))
    original_execute = repository.adapter.execute

    def deny_alter(sql, params=None):
        if "ALTER TABLE" in sql:
            raise RuntimeError("permission denied for table source_fields")
        return original_execute(sql, params)

    monkeypatch.setattr(repository.adapter, "execute", deny_alter)
    try:
        with pytest.raises(SchemaMigrationError):
            repository.ensure_schema()
    finally:
        monkeypatch.undo()
    try:
        assert repository.schema_version() == 3
        assert not (V4_COLUMNS & repository._column_names("source_fields"))
    finally:
        repository.adapter.close()


# ── PostgreSQL ─────────────────────────────────────────────────────────────
# Uses the disposable cluster documented in docs/05-extending.md. Skipped (with
# the reason) when no server answers, so this never silently passes.
PG_DSN = os.getenv(
    "INTELLIGENCE_TEST_PG_DSN", "postgresql://postgres@127.0.0.1:55433/eoc_local"
)
PG_NAMESPACE = "intel_migration_test"


def _pg_available() -> bool:
    try:
        import psycopg

        with psycopg.connect(PG_DSN, connect_timeout=3) as connection:
            connection.execute("SELECT 1")
        return True
    except Exception:  # noqa: BLE001 - absence is the expected case locally
        return False


@pytest.mark.skipif(
    not _pg_available(),
    reason="no disposable PostgreSQL available (intelligence.scripts.dev_pg start)",
)
def test_the_same_migration_runs_on_postgresql():
    from intelligence.adapters.postgres_adapter import PostgresAdapter

    adapter = PostgresAdapter(dsn=PG_DSN, namespace=PG_NAMESPACE)
    try:
        adapter.execute(f"DROP SCHEMA IF EXISTS {adapter.quote(PG_NAMESPACE)} CASCADE")
        repository = Repository(
            adapter, namespace=PG_NAMESPACE, installation_id="eoc"
        )
        assert repository.ensure_schema() == version.SCHEMA_VERSION

        # Rewind to the pre-v4 shape: drop the nine metadata columns and retract
        # the recorded version, keeping the row.
        adapter.execute(
            f"INSERT INTO {repository._t('source_fields')} "
            f"(installation_id, field_id, header_raw, kind, status, rows_seen, non_null, "
            f"distinct_count, coverage, discovered_at, updated_at) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            ["eoc", "region", "منطقة التنفيذ", "categorical", "approved", 6, 6, 3, 1.0, "now", "now"],
        )
        for column in sorted(V4_COLUMNS):
            adapter.execute(
                f"ALTER TABLE {repository._t('source_fields')} DROP COLUMN {adapter.quote(column)}"
            )
        adapter.execute(
            f"DELETE FROM {repository._t('schema_version')} WHERE version = %s",
            [version.SCHEMA_VERSION],
        )
        assert repository.schema_version() == 0

        assert repository.ensure_schema() == version.SCHEMA_VERSION
        assert V4_COLUMNS <= repository._column_names("source_fields")
        stored = repository.source_fields()
        assert len(stored) == 1 and stored[0]["status"] == "approved"
        assert repository.ensure_schema() == version.SCHEMA_VERSION
        assert len(repository.source_fields()) == 1
    finally:
        adapter.execute(f"DROP SCHEMA IF EXISTS {adapter.quote(PG_NAMESPACE)} CASCADE")
        adapter.close()
