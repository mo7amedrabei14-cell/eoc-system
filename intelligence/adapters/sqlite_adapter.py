"""SQLite adapter.

Used for local verification and as the reported fallback when the host database
is unreachable. It implements the full ``DatabaseAdapter`` contract, which is
also how the "second database engine" reusability claim is demonstrated without
touching the customer's production engine.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Sequence

from intelligence.contracts import ColumnMeta, ForeignKeyMeta, TableMeta
from intelligence.errors import QueryTimeoutError


class SQLiteAdapter:
    dialect = "sqlite"

    def __init__(self, path: str | os.PathLike, *, namespace: str = "intelligence"):
        self.path = str(path)
        self.namespace = namespace
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=10.0, isolation_level=None)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute("PRAGMA busy_timeout=5000")

    # ── lifecycle ──
    def ping(self) -> bool:
        with self._lock:
            self._conn.execute("SELECT 1")
        return True

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ── SQL dialect bridging ──
    def _adapt(self, sql: str, params: Sequence[Any] | None) -> tuple[str, tuple]:
        """Translate the portable ``%s`` placeholder to sqlite's ``?``.

        Only the statement text is rewritten; bound values are never touched, so
        a value containing ``%`` or ``%s`` is safe.
        """
        if params is None:
            return sql, ()
        values = tuple(params)
        if "%s" not in sql:
            return sql, values
        expected = sql.count("%s")
        if expected != len(values):
            raise ValueError(f"parameter count mismatch: {expected} placeholders, {len(values)} values")
        return sql.replace("%s", "?"), values

    def namespace_prefix(self, namespace: str) -> str:
        # SQLite has a single namespace per database file.
        return ""

    def table_ref(self, table: str) -> str:
        """Accept ``schema.table`` and drop the schema (sqlite has no schemas)."""
        _, _, name = table.rpartition(".")
        return self.quote(name or table)

    # ── execution ──
    def query(self, sql: str, params: Sequence[Any] | None = None, *, timeout_ms: int | None = None) -> list[tuple]:
        sql, values = self._adapt(sql, params)
        deadline = time.monotonic() + (timeout_ms / 1000.0) if timeout_ms else None

        def _abort() -> int:
            if deadline and time.monotonic() > deadline:
                return 1
            return 0

        with self._lock:
            if timeout_ms:
                self._conn.set_progress_handler(_abort, 2000)
            try:
                cursor = self._conn.execute(sql, values)
                rows = cursor.fetchall()
                cursor.close()
                return rows
            except sqlite3.OperationalError as exc:
                if deadline and time.monotonic() > deadline:
                    raise QueryTimeoutError("query exceeded the configured timeout") from exc
                raise
            finally:
                if timeout_ms:
                    self._conn.set_progress_handler(None, 0)

    def query_readonly(self, sql: str, params: Sequence[Any] | None = None, *, timeout_ms: int | None = None) -> list[tuple]:
        """Execute a SELECT with ``PRAGMA query_only`` on (Strategy A)."""
        with self._lock:
            self._conn.execute("PRAGMA query_only = ON")
            try:
                return self.query(sql, params, timeout_ms=timeout_ms)
            finally:
                self._conn.execute("PRAGMA query_only = OFF")

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> int:
        sql, values = self._adapt(sql, params)
        with self._lock:
            cursor = self._conn.execute(sql, values)
            count = cursor.rowcount
            cursor.close()
            return count if count is not None else 0

    def executemany(self, sql: str, rows: Iterable[Sequence[Any]]) -> int:
        payload = [tuple(r) for r in rows]
        if not payload:
            return 0
        sql, _ = self._adapt(sql, payload[0])
        with self._lock:
            cursor = self._conn.executemany(sql, payload)
            count = cursor.rowcount
            cursor.close()
            return count if count is not None else 0

    def script(self, statements: Sequence[str]) -> None:
        with self._lock:
            for statement in statements:
                if statement.strip():
                    self._conn.execute(statement)

    @contextmanager
    def transaction(self):
        """Explicit transaction. Nested use joins the outer transaction."""
        with self._lock:
            if self._conn.in_transaction:
                yield self
                return
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    # ── discovery ──
    def list_schemas(self) -> list[str]:
        return ["main"]

    def list_tables(self, schema: str) -> list[TableMeta]:
        rows = self.query(
            "SELECT name, type FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        tables: list[TableMeta] = []
        for name, kind in rows:
            columns = tuple(self._columns(name))
            tables.append(TableMeta(schema="main", name=name, kind=kind, columns=columns))
        return tables

    def _columns(self, table: str) -> list[ColumnMeta]:
        quoted = self.quote(table)
        info = self.query(f"PRAGMA table_info({quoted})")
        return [
            ColumnMeta(
                name=row[1],
                data_type=str(row[2] or ""),
                nullable=not bool(row[3]),
                is_primary_key=bool(row[5]),
                ordinal=int(row[0]),
            )
            for row in info
        ]

    def list_foreign_keys(self, schema: str) -> list[ForeignKeyMeta]:
        keys: list[ForeignKeyMeta] = []
        for (name,) in self.query(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ):
            for row in self.query(f"PRAGMA foreign_key_list({self.quote(name)})"):
                keys.append(
                    ForeignKeyMeta(
                        constraint=f"fk_{name}_{row[3]}",
                        schema="main",
                        table=name,
                        column=row[3],
                        ref_schema="main",
                        ref_table=row[2],
                        ref_column=row[4],
                    )
                )
        return keys

    def table_exists(self, schema: str, table: str) -> bool:
        rows = self.query(
            "SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name = ? LIMIT 1", [table]
        )
        return bool(rows)

    def quote(self, identifier: str) -> str:
        if not identifier:
            raise ValueError("empty identifier")
        escaped = identifier.replace('"', '""')
        return f'"{escaped}"'

    def json_text(self, column_sql: str, key: str) -> str:
        """Read one key of a JSON object column as text.

        ``column_sql`` is already quoted/resolved by the query builder and
        ``key`` is a validated identifier, so neither is interpolated raw user
        input.
        """
        return f"json_extract({column_sql}, '$.{key}')"

    def types(self) -> dict[str, str]:
        return {
            "text": "TEXT",
            "int": "INTEGER",
            "real": "REAL",
            "timestamp": "TEXT",
            "auto_pk": "INTEGER PRIMARY KEY AUTOINCREMENT",
        }
