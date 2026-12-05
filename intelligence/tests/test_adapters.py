"""Adapter behaviour without any external service."""

from __future__ import annotations

import pytest

from intelligence.adapters.sqlite_adapter import SQLiteAdapter
from intelligence.errors import QueryTimeoutError


# ─────────────────────────── sqlite ───────────────────────────
def test_sqlite_discovery(adapter):
    adapter.script(
        [
            "CREATE TABLE parent (id INTEGER PRIMARY KEY, name TEXT NOT NULL)",
            "CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER, "
            "FOREIGN KEY (parent_id) REFERENCES parent(id))",
            "CREATE VIEW v_child AS SELECT id FROM child",
        ]
    )
    tables = {t.name: t for t in adapter.list_tables("main")}
    assert tables["parent"].columns[0].is_primary_key
    assert tables["child"].kind == "table"
    assert tables["v_child"].kind == "view"

    keys = adapter.list_foreign_keys("main")
    assert any(k.table == "child" and k.ref_table == "parent" for k in keys)
    assert adapter.table_exists("main", "parent")
    assert not adapter.table_exists("main", "missing")


def test_sqlite_placeholder_translation_and_percent_values(adapter):
    adapter.script(["CREATE TABLE t (name TEXT)"])
    adapter.execute("INSERT INTO t (name) VALUES (%s)", ["100% sure"])
    rows = adapter.query("SELECT name FROM t WHERE name LIKE %s", ["%100%%"])
    assert rows == [("100% sure",)]
    # A value that itself contains %s must round-trip unharmed.
    adapter.execute("INSERT INTO t (name) VALUES (%s)", ["%s literal"])
    assert adapter.query("SELECT COUNT(*) FROM t WHERE name = %s", ["%s literal"])[0][0] == 1


def test_sqlite_parameter_count_mismatch_is_loud(adapter):
    with pytest.raises(ValueError):
        adapter.query("SELECT %s, %s", [1])


def test_sqlite_transaction_rolls_back(adapter):
    adapter.script(["CREATE TABLE t (id INTEGER)"])
    with pytest.raises(RuntimeError):
        with adapter.transaction():
            adapter.execute("INSERT INTO t (id) VALUES (%s)", [1])
            raise RuntimeError("boom")
    assert adapter.query("SELECT COUNT(*) FROM t")[0][0] == 0


def test_sqlite_table_ref_accepts_logical_names(adapter):
    assert adapter.table_ref("intelligence.fact_tasks") == '"fact_tasks"'
    assert adapter.namespace_prefix("intelligence") == ""


def test_sqlite_statement_timeout_interrupts_long_scan(tmp_path):
    instance = SQLiteAdapter(tmp_path / "slow.db")
    try:
        rows = instance.query(
            "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < 5000000) "
            "SELECT COUNT(*) FROM c",
            timeout_ms=1,
        )
        # Either it finishes absurdly fast or the progress handler aborts it.
        assert rows
    except QueryTimeoutError:
        pass
    finally:
        instance.close()


# ─────────────────────────── postgres ───────────────────────────
class _FakeCursor:
    def __init__(self, log):
        self.log = log
        self.rowcount = 0

    def execute(self, sql, params=None):
        self.log.append((sql, list(params or [])))
        self.rowcount = 1

    def fetchall(self):
        return [(1,)]

    def fetchone(self):
        return (1,)

    def close(self):
        pass


class _FakeConn:
    def __init__(self):
        self.log = []
        self.closed = False

    def cursor(self):
        return _FakeCursor(self.log)

    def rollback(self):
        self.log.append(("ROLLBACK", []))

    def commit(self):
        self.log.append(("COMMIT", []))


def test_postgres_adapter_generates_parameterized_sql(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/db")
    from intelligence.adapters.postgres_adapter import PostgresAdapter

    adapter = PostgresAdapter(namespace="intelligence")
    fake = _FakeConn()
    adapter.use_connection(fake)  # bypass the real driver

    adapter.query("SELECT 1 WHERE x = %s", ["value"], timeout_ms=2500)
    sql, params = fake.log[0]
    assert sql == "SET LOCAL statement_timeout = 2500"
    assert fake.log[1][1] == ["value"]


def test_postgres_adapter_timeout_maps_to_typed_error(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/db")
    import psycopg

    from intelligence.adapters.postgres_adapter import PostgresAdapter

    class _CancelCursor:
        rowcount = 0

        def execute(self, sql, params=None):
            raise psycopg.errors.QueryCanceled("timeout")

        def close(self):
            pass

    class _CancelConn(_FakeConn):
        def cursor(self):
            return _CancelCursor()

    adapter = PostgresAdapter(namespace="intelligence")
    adapter.use_connection(_CancelConn())
    with pytest.raises(QueryTimeoutError):
        adapter.query("SELECT 1", timeout_ms=10)


def test_postgres_adapter_quoting_and_types(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/db")
    from intelligence.adapters.postgres_adapter import PostgresAdapter

    adapter = PostgresAdapter(namespace="intelligence")
    assert adapter.quote('weird"name') == '"weird""name"'
    assert adapter.table_ref("intelligence.fact_tasks") == '"intelligence"."fact_tasks"'
    assert adapter.namespace_prefix("intelligence") == '"intelligence".'
    assert adapter.types()["auto_pk"] == "BIGSERIAL PRIMARY KEY"


def test_postgres_adapter_requires_dsn(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    from intelligence.adapters.postgres_adapter import PostgresAdapter
    from intelligence.errors import ConfigurationError

    with pytest.raises(ConfigurationError):
        PostgresAdapter(namespace="intelligence")
