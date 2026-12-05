"""PostgreSQL adapter.

This is the primary engine for the intelligence namespace: the module lives in
a dedicated schema of the host's existing database. All access goes through
psycopg with bound parameters, and statement timeouts are enforced per query.
"""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from typing import Any, Iterable, Sequence

from intelligence.contracts import ColumnMeta, ForeignKeyMeta, TableMeta
from intelligence.errors import ConfigurationError, QueryTimeoutError


class PostgresAdapter:
    dialect = "postgresql"

    def __init__(self, *, dsn: str | None = None, namespace: str = "intelligence", connect_timeout: int = 10):
        self.namespace = namespace
        self.dsn = dsn or os.getenv("DATABASE_URL") or ""
        if not self.dsn:
            raise ConfigurationError("DATABASE_URL is not configured for the intelligence engine")
        self.connect_timeout = connect_timeout
        # One connection per thread: psycopg connections are not safe for
        # concurrent use, and FastAPI runs synchronous endpoints in a thread
        # pool. A per-thread connection keeps requests isolated without a pool
        # dependency.
        self._local = threading.local()
        self._connections: list = []
        self._lock = threading.RLock()

    # ── lifecycle ──
    @property
    def _in_tx(self) -> bool:
        """True inside an explicit ``transaction()`` block (per thread)."""
        return bool(getattr(self._local, "in_tx", False))

    @_in_tx.setter
    def _in_tx(self, value: bool) -> None:
        self._local.in_tx = bool(value)

    @property
    def connection(self):
        existing = getattr(self._local, "conn", None)
        if existing is not None and not getattr(existing, "closed", False):
            return existing
        import psycopg

        # Reuse the host's DSN cleaning rules when available so pooler
        # parameters are not sent to libpq.
        dsn = self.dsn
        kwargs: dict[str, Any] = {}
        try:  # pragma: no cover - depends on host module being importable
            from db import _clean_dsn, _pooler_kwargs

            dsn = _clean_dsn(dsn)
            kwargs = _pooler_kwargs(dsn)
        except Exception:
            pass
        connection = psycopg.connect(dsn, connect_timeout=self.connect_timeout, **kwargs)
        self._local.conn = connection
        with self._lock:
            self._connections.append(connection)
        return connection

    def use_connection(self, connection) -> None:
        """Inject an existing connection for the current thread.

        Used by tests with a stub driver, and by hosts that already hold a
        connection they want the engine to reuse. The connection is not owned:
        ``close()`` will still close it only if it was created here.
        """
        self._local.conn = connection

    def ping(self) -> bool:
        cur = self.connection.cursor()
        try:
            cur.execute("SELECT 1")
            cur.fetchone()
        finally:
            cur.close()
        return True

    def close(self) -> None:
        with self._lock:
            connections, self._connections = self._connections, []
        for connection in connections:
            try:
                if not getattr(connection, "closed", False):
                    connection.close()
            except Exception:  # noqa: BLE001 - closing is best effort
                pass
        self._local.conn = None

    # ── execution ──
    def query(self, sql: str, params: Sequence[Any] | None = None, *, timeout_ms: int | None = None) -> list[tuple]:
        import psycopg

        cur = self.connection.cursor()
        try:
            if timeout_ms:
                # Integer literal only: statement_timeout cannot be parameterized.
                cur.execute(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
            cur.execute(sql, list(params or []))
            rows = cur.fetchall()
            # A read outside an explicit transaction must not leave the session
            # INTRANS: that would block the next transaction()/DDL statement.
            if not self._in_tx:
                self.connection.commit()
            return rows
        except psycopg.errors.QueryCanceled as exc:
            self.connection.rollback()
            raise QueryTimeoutError("query exceeded the configured timeout") from exc
        except Exception:
            # Leave the connection usable for the next request.
            self.connection.rollback()
            raise
        finally:
            cur.close()

    def query_readonly(self, sql: str, params: Sequence[Any] | None = None, *, timeout_ms: int | None = None) -> list[tuple]:
        """Execute a SELECT inside an explicit read-only transaction.

        Used for Strategy A (direct reads of approved operational tables). Even
        if a future bug produced a write statement, PostgreSQL rejects it here.
        """
        import psycopg
        from psycopg.pq import TransactionStatus

        connection = self.connection
        cur = connection.cursor()
        explicit = False
        try:
            # ``SET TRANSACTION READ ONLY`` is only legal as the first statement
            # of a transaction, so start one when the connection is idle.
            if connection.info.transaction_status == TransactionStatus.IDLE:
                cur.execute("BEGIN READ ONLY")
                explicit = True
            if timeout_ms:
                cur.execute(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
            cur.execute(sql, list(params or []))
            rows = cur.fetchall()
            if explicit:
                cur.execute("COMMIT")
            return rows
        except psycopg.errors.QueryCanceled as exc:
            connection.rollback()
            raise QueryTimeoutError("query exceeded the configured timeout") from exc
        except Exception:
            connection.rollback()
            raise
        finally:
            cur.close()

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> int:
        cur = self.connection.cursor()
        try:
            cur.execute(sql, list(params or []))
            count = cur.rowcount if cur.rowcount is not None else 0
            if not self._in_tx:
                self.connection.commit()
            return count
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cur.close()

    def executemany(self, sql: str, rows: Iterable[Sequence[Any]]) -> int:
        payload = [tuple(r) for r in rows]
        if not payload:
            return 0
        import psycopg

        cur = self.connection.cursor()
        try:
            cur.executemany(sql, payload)
            count = cur.rowcount if cur.rowcount is not None else 0
            if not self._in_tx:
                self.connection.commit()
            return count
        except psycopg.Error:
            self.connection.rollback()
            raise
        finally:
            cur.close()

    def script(self, statements: Sequence[str]) -> None:
        cur = self.connection.cursor()
        try:
            for statement in statements:
                if statement.strip():
                    cur.execute(statement)
            self.connection.commit()
        finally:
            cur.close()

    @contextmanager
    def transaction(self):
        """Explicit transaction; nested use joins the outer one."""
        if self._in_tx:
            yield self
            return
        self._in_tx = True
        try:
            yield self
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        finally:
            self._in_tx = False

    # ── discovery ──
    def list_schemas(self) -> list[str]:
        rows = self.query(
            "SELECT nspname FROM pg_namespace WHERE nspname NOT LIKE 'pg_%' AND nspname <> 'information_schema' ORDER BY 1"
        )
        return [r[0] for r in rows]

    def list_tables(self, schema: str) -> list[TableMeta]:
        rows = self.query(
            """
            SELECT table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = %s
            ORDER BY table_name
            """,
            [schema],
        )
        tables: list[TableMeta] = []
        for name, table_type in rows:
            kind = "view" if str(table_type).upper().startswith("VIEW") else "table"
            tables.append(TableMeta(schema=schema, name=name, kind=kind, columns=tuple(self._columns(schema, name))))
        return tables

    def _columns(self, schema: str, table: str) -> list[ColumnMeta]:
        rows = self.query(
            """
            SELECT c.column_name, c.data_type, c.is_nullable, c.ordinal_position,
                   COALESCE(c.character_maximum_length, 0)
            FROM information_schema.columns c
            WHERE c.table_schema = %s AND c.table_name = %s
            ORDER BY c.ordinal_position
            """,
            [schema, table],
        )
        pk_rows = self.query(
            """
            SELECT kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON kcu.constraint_name = tc.constraint_name
             AND kcu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'PRIMARY KEY'
              AND tc.table_schema = %s AND tc.table_name = %s
            """,
            [schema, table],
        )
        primary_keys = {r[0] for r in pk_rows}
        return [
            ColumnMeta(
                name=row[0],
                data_type=str(row[1]),
                nullable=str(row[2]).upper() == "YES",
                is_primary_key=row[0] in primary_keys,
                ordinal=int(row[3]),
            )
            for row in rows
        ]

    def list_foreign_keys(self, schema: str) -> list[ForeignKeyMeta]:
        rows = self.query(
            """
            SELECT tc.constraint_name, kcu.table_name, kcu.column_name,
                   ccu.table_schema, ccu.table_name, ccu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON kcu.constraint_name = tc.constraint_name AND kcu.table_schema = tc.table_schema
            JOIN information_schema.constraint_column_usage ccu
              ON ccu.constraint_name = tc.constraint_name AND ccu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY' AND tc.table_schema = %s
            ORDER BY kcu.table_name, kcu.column_name
            """,
            [schema],
        )
        return [
            ForeignKeyMeta(
                constraint=row[0],
                schema=schema,
                table=row[1],
                column=row[2],
                ref_schema=row[3],
                ref_table=row[4],
                ref_column=row[5],
            )
            for row in rows
        ]

    def table_exists(self, schema: str, table: str) -> bool:
        rows = self.query(
            """
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = %s AND table_name = %s LIMIT 1
            """,
            [schema, table],
        )
        return bool(rows)

    def quote(self, identifier: str) -> str:
        if not identifier:
            raise ValueError("empty identifier")
        return '"' + identifier.replace('"', '""') + '"'

    def json_text(self, column_sql: str, key: str) -> str:
        """Read one key of a JSON object column as text.

        ``column_sql`` is already quoted/resolved by the query builder and
        ``key`` is a validated identifier, so neither is interpolated raw user
        input. A NULL column yields NULL, never an error.
        """
        return f"({column_sql}::jsonb ->> '{key}')"

    def types(self) -> dict[str, str]:
        return {
            "text": "TEXT",
            "int": "INTEGER",
            "real": "DOUBLE PRECISION",
            "timestamp": "TIMESTAMPTZ",
            "auto_pk": "BIGSERIAL PRIMARY KEY",
        }

    def namespace_prefix(self, namespace: str) -> str:
        return f"{self.quote(namespace)}."

    def table_ref(self, table: str) -> str:
        schema, _, name = table.rpartition(".")
        if not name:
            return self.quote(table)
        return f"{self.quote(schema or 'public')}.{self.quote(name)}"
