"""Storage for the intelligence namespace.

All persistence goes through a ``DatabaseAdapter``; there are no engine-specific
queries here. Publication is a single transaction: staged rows become visible
only when the snapshot row flips to published, so a failed run can never erase
the previous good answer.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Sequence

from intelligence import version
from intelligence.eoc.schema import FACT_COLUMNS, statements as schema_statements
from intelligence.errors import NotFoundError, SchemaMigrationError


# Incremented whenever a snapshot is published or retired in this process. The
# engine uses it to drop a cached snapshot pointer immediately instead of
# waiting for the pointer's short TTL, so a new publication is visible at once.
_PUBLICATION_EPOCH = 0


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _loads(value: Any, default):
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


@dataclass
class SnapshotRecord:
    snapshot_id: int
    status: str
    is_published: bool
    started_at: str
    completed_at: str | None
    published_at: str | None
    row_counts: dict
    error_code: str | None
    source_revision: str | None

    def to_dict(self) -> dict:
        return {
            "snapshot_id": self.snapshot_id,
            "status": self.status,
            "is_published": self.is_published,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "published_at": self.published_at,
            "row_counts": self.row_counts,
            "error_code": self.error_code,
            "source_revision": self.source_revision,
        }


class Repository:
    def __init__(self, adapter, *, namespace: str = "intelligence", installation_id: str = "default"):
        self.adapter = adapter
        self.ns = namespace
        self.installation_id = installation_id

    # ── helpers ──
    def _t(self, name: str) -> str:
        # The adapter decides whether a namespace prefix applies (PostgreSQL
        # schema) or not (SQLite file).
        return self.adapter.table_ref(f"{self.ns}.{name}")

    # ── schema ──
    # Columns a namespace created before the current schema version may lack.
    # Checked, added, then re-checked before the version is recorded.
    _REQUIRED_COLUMNS: dict[str, tuple[tuple[str, str], ...]] = {
        "fact_tasks": (("extras", "text"),),
        "source_fields": (
            ("label_ar", "text"),
            ("label_en", "text"),
            ("role", "text"),
            ("aggregation", "text"),
            ("unit", "text"),
            ("aliases", "text"),
            ("review_note", "text"),
            ("reviewed_by", "text"),
            ("reviewed_at", "text"),
        ),
    }

    def ensure_schema(self) -> int:
        """Create or upgrade the namespace, then record the version.

        The version is written only after every required column has been
        verified, so a half-applied migration can never advertise a schema the
        database does not have. Repeating the call is a no-op; existing rows are
        never rewritten (new columns are added as NULL).
        """
        self.adapter.script(schema_statements(self.adapter, self.ns))
        for table, columns in self._REQUIRED_COLUMNS.items():
            present = self._column_names(table)
            for column, type_key in columns:
                if column in present:
                    continue
                self._add_column(table, column, self.adapter.types()[type_key])
        missing = {
            table: [column for column, _ in columns if column not in self._column_names(table)]
            for table, columns in self._REQUIRED_COLUMNS.items()
        }
        missing = {table: columns for table, columns in missing.items() if columns}
        if missing:
            raise SchemaMigrationError(
                "schema migration did not complete",
                detail=", ".join(
                    f"{table}:{','.join(columns)}" for table, columns in missing.items()
                ),
            )
        current = self.schema_version()
        if current < version.SCHEMA_VERSION:
            if self.adapter.dialect == "postgresql":
                self.adapter.execute(
                    f"INSERT INTO {self._t('schema_version')} (version, applied_at) "
                    f"VALUES (%s, %s) ON CONFLICT (version) DO NOTHING",
                    [version.SCHEMA_VERSION, now_iso()],
                )
            else:
                self.adapter.execute(
                    f"INSERT OR IGNORE INTO {self._t('schema_version')} (version, applied_at) "
                    f"VALUES (?, ?)",
                    [version.SCHEMA_VERSION, now_iso()],
                )
            current = version.SCHEMA_VERSION
        return current

    def _column_names(self, table: str) -> set[str]:
        """Columns the engine actually reports for one namespace table."""
        schema = "main" if self.adapter.dialect == "sqlite" else self.ns
        try:
            tables = self.adapter.list_tables(schema)
        except Exception as exc:  # noqa: BLE001 - inspection must fail loudly
            raise SchemaMigrationError(
                "schema inspection failed", detail=str(exc)
            ) from exc
        for meta in tables:
            if meta.name == table:
                return {column.name for column in meta.columns}
        return set()

    def _add_column(self, table: str, column: str, column_type: str) -> None:
        """Add one column; only "already exists" is tolerated.

        A real failure (permissions, a lock, an engine that cannot ALTER) is
        raised, never swallowed: ``ensure_schema`` must not record a version on
        top of a migration that did not happen.
        """
        sql = (
            f"ALTER TABLE {self._t(table)} ADD COLUMN "
            f"{self.adapter.quote(column)} {column_type}"
        )
        try:
            self.adapter.execute(sql)
        except Exception as exc:  # noqa: BLE001 - narrow re-raise below
            message = str(exc).lower()
            if "duplicate column" in message or "already exists" in message:
                return
            raise SchemaMigrationError(
                f"could not add column {table}.{column}", detail=str(exc)
            ) from exc

    def schema_version(self) -> int:
        rows = self.adapter.query(
            f"SELECT version FROM {self._t('schema_version')} ORDER BY version DESC LIMIT 1"
        )
        return int(rows[0][0]) if rows else 0

    # ── installation ──
    def register_installation(self, *, host_key: str, display_name: str, settings: dict | None = None) -> None:
        exists = self.adapter.query(
            f"SELECT 1 FROM {self._t('installations')} WHERE installation_id = %s",
            [self.installation_id],
        )
        if exists:
            self.adapter.execute(
                f"UPDATE {self._t('installations')} SET host_key = %s, display_name = %s, settings = %s, core_version = %s "
                f"WHERE installation_id = %s",
                [host_key, display_name, _json(settings or {}), version.__version__, self.installation_id],
            )
        else:
            self.adapter.execute(
                f"INSERT INTO {self._t('installations')} "
                f"(installation_id, host_key, display_name, settings, core_version, created_at) "
                f"VALUES (%s, %s, %s, %s, %s, %s)",
                [self.installation_id, host_key, display_name, _json(settings or {}), version.__version__, now_iso()],
            )

    # ── source configuration ──
    def upsert_source(
        self,
        *,
        kind: str,
        label: str,
        config: dict,
        mapping: dict | None = None,
        secret_blob: str | None = None,
        connected_by: str = "",
        is_active: bool = True,
    ) -> int:
        rows = self.adapter.query(
            f"SELECT source_id FROM {self._t('source_configs')} "
            f"WHERE installation_id = %s AND kind = %s ORDER BY source_id DESC LIMIT 1",
            [self.installation_id, kind],
        )
        stamp = now_iso()
        if rows:
            source_id = int(rows[0][0])
            if secret_blob is None:
                self.adapter.execute(
                    f"UPDATE {self._t('source_configs')} SET label = %s, config = %s, mapping = %s, "
                    f"is_active = %s, updated_at = %s WHERE source_id = %s",
                    [label, _json(config), _json(mapping or {}), 1 if is_active else 0, stamp, source_id],
                )
            else:
                self.adapter.execute(
                    f"UPDATE {self._t('source_configs')} SET label = %s, config = %s, mapping = %s, "
                    f"secret_blob = %s, is_active = %s, updated_at = %s WHERE source_id = %s",
                    [label, _json(config), _json(mapping or {}), secret_blob, 1 if is_active else 0, stamp, source_id],
                )
            return source_id

        created = self.adapter.query(
            f"INSERT INTO {self._t('source_configs')} "
            f"(installation_id, kind, label, config, secret_blob, mapping, is_active, connected_by, created_at, updated_at) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING source_id",
            [
                self.installation_id, kind, label, _json(config), secret_blob, _json(mapping or {}),
                1 if is_active else 0, connected_by, stamp, stamp,
            ],
        )
        return int(created[0][0])

    def get_source(self, kind: str | None = None) -> dict | None:
        sql = f"SELECT source_id, kind, label, config, secret_blob, mapping, is_active, updated_at " \
              f"FROM {self._t('source_configs')} WHERE installation_id = %s"
        params: list[Any] = [self.installation_id]
        if kind:
            sql += " AND kind = %s"
            params.append(kind)
        sql += " ORDER BY source_id DESC LIMIT 1"
        rows = self.adapter.query(sql, params)
        if not rows:
            return None
        row = rows[0]
        return {
            "source_id": int(row[0]),
            "kind": row[1],
            "label": row[2],
            "config": _loads(row[3], {}),
            "has_secret": bool(row[4]),
            "secret_blob": row[4],
            "mapping": _loads(row[5], {}),
            "is_active": bool(row[6]),
            "updated_at": row[7],
        }

    # ── discovered source fields ──
    # The catalog is *governed* metadata, not a mirror of the source header row.
    # A refresh updates what was discovered (statistics, and a header that has
    # materially changed) but a human decision about what a field means is never
    # thrown away by a routine snapshot publication.
    _REVIEWED_STATUSES = ("approved", "rejected", "needs_review")

    def replace_source_fields(self, fields: Sequence[dict]) -> int:
        """Reconcile the discovered-field catalog after a published snapshot.

        Preserved across refreshes: status, semantic role, aggregation, labels,
        aliases, unit, reviewer, review note and the review timestamp — for every
        field whose identity (``field_id``), header and discovered kind are
        unchanged.

        Re-opened for review: a field whose header changed (the source column now
        means something else) or whose kind changed (a text column became
        numeric). Those keep their history but return to ``needs_review`` so an
        Owner re-confirms the meaning before it is used again.

        Removed: only fields that no longer appear in the published source, and
        only inside this transaction, so a failed write leaves the previous
        catalog intact.
        """
        stamp = now_iso()
        incoming = {str(field.get("field_id")): field for field in fields if field.get("field_id")}
        existing = {row["field_id"]: row for row in self.source_fields()}

        with self.adapter.transaction():
            for field_id, field in incoming.items():
                current = existing.get(field_id)
                header = str(field.get("header") or "")
                kind = str(field.get("kind") or "unknown")
                if current is None:
                    # A newly discovered column is never trusted by default.
                    self.adapter.execute(
                        f"INSERT INTO {self._t('source_fields')} "
                        f"(installation_id, field_id, header_raw, kind, status, reason, rows_seen, "
                        f"non_null, distinct_count, coverage, discovered_at, updated_at) "
                        f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                        [
                            self.installation_id,
                            field_id,
                            header,
                            kind,
                            field.get("status"),
                            field.get("reason"),
                            int(field.get("rows") or 0),
                            int(field.get("non_null") or 0),
                            int(field.get("distinct_count") or 0),
                            float(field.get("coverage") or 0.0),
                            stamp,
                            stamp,
                        ],
                    )
                    continue

                materially_changed = (
                    str(current.get("header") or "") != header
                    or str(current.get("kind") or "") != kind
                )
                reviewed = str(current.get("status") or "") in self._REVIEWED_STATUSES
                if reviewed and materially_changed:
                    status = "needs_review"
                    reason = "source_field_changed"
                else:
                    status = current.get("status")
                    reason = current.get("reason")

                self.adapter.execute(
                    f"UPDATE {self._t('source_fields')} SET header_raw = %s, kind = %s, "
                    f"status = %s, reason = %s, rows_seen = %s, non_null = %s, "
                    f"distinct_count = %s, coverage = %s, updated_at = %s "
                    f"WHERE installation_id = %s AND field_id = %s",
                    [
                        header,
                        kind,
                        status,
                        reason,
                        int(field.get("rows") or 0),
                        int(field.get("non_null") or 0),
                        int(field.get("distinct_count") or 0),
                        float(field.get("coverage") or 0.0),
                        stamp,
                        self.installation_id,
                        field_id,
                    ],
                )

            stale = [field_id for field_id in existing if field_id not in incoming]
            for field_id in stale:
                self.adapter.execute(
                    f"DELETE FROM {self._t('source_fields')} "
                    f"WHERE installation_id = %s AND field_id = %s",
                    [self.installation_id, field_id],
                )
        return len(incoming)

    _FIELD_COLUMNS = (
        "field_id", "header_raw", "kind", "status", "reason", "rows_seen",
        "non_null", "distinct_count", "coverage", "label_ar", "label_en",
        "role", "aggregation", "unit", "aliases", "review_note",
        "reviewed_by", "reviewed_at",
    )

    def source_fields(self) -> list[dict]:
        rows = self.adapter.query(
            f"SELECT {', '.join(self._FIELD_COLUMNS)} FROM {self._t('source_fields')} "
            f"WHERE installation_id = %s ORDER BY field_id",
            [self.installation_id],
        )
        records: list[dict] = []
        for row in rows:
            records.append(
                {
                    "field_id": row[0],
                    "header": row[1],
                    "kind": row[2],
                    "status": row[3],
                    "reason": row[4],
                    "rows": int(row[5] or 0),
                    "non_null": int(row[6] or 0),
                    "distinct_count": int(row[7] or 0),
                    "coverage": float(row[8] or 0.0),
                    "label_ar": row[9] or "",
                    "label_en": row[10] or "",
                    "role": row[11] or "",
                    "aggregation": (row[12] or "").upper(),
                    "unit": row[13] or "",
                    "aliases": list(_loads(row[14], []) or []),
                    "review_note": row[15] or "",
                    "reviewed_by": row[16] or "",
                    "reviewed_at": row[17] or "",
                }
            )
        return records

    def update_source_field_status(
        self,
        field_id: str,
        *,
        status: str,
        kind: str | None = None,
        reason: str | None = None,
    ) -> None:
        """Allow workspace owners to approve discovered fields as measures or dimensions."""
        stamp = now_iso()
        fields_to_update = ["status = %s", "updated_at = %s"]
        params: list = [status, stamp]
        if kind is not None:
            fields_to_update.append("kind = %s")
            params.append(kind)
        if reason is not None:
            fields_to_update.append("reason = %s")
            params.append(reason)
        params.extend([self.installation_id, field_id])
        sql = f"UPDATE {self._t('source_fields')} SET {', '.join(fields_to_update)} WHERE installation_id = %s AND field_id = %s"
        self.adapter.execute(sql, params)

    def update_source_field_governance(
        self,
        field_id: str,
        *,
        status: str,
        role: str,
        aggregation: str = "",
        label_ar: str = "",
        label_en: str = "",
        unit: str = "",
        aliases: Sequence[str] = (),
        review_note: str = "",
        reviewed_by: str = "",
    ) -> None:
        """Persist one Owner decision about a discovered field.

        Identity-like parameters are a fixed allowlist of column names; every
        value is a bound parameter. Stored in one statement so a failed write
        cannot leave a field half-approved.
        """
        stamp = now_iso()
        self.adapter.execute(
            f"UPDATE {self._t('source_fields')} SET status = %s, role = %s, "
            f"aggregation = %s, label_ar = %s, label_en = %s, unit = %s, "
            f"aliases = %s, review_note = %s, reviewed_by = %s, reviewed_at = %s, "
            f"updated_at = %s WHERE installation_id = %s AND field_id = %s",
            [
                status,
                role,
                aggregation.upper() if aggregation else "",
                label_ar,
                label_en,
                unit,
                _json([str(item) for item in aliases if str(item).strip()]),
                review_note,
                reviewed_by,
                stamp,
                stamp,
                self.installation_id,
                field_id,
            ],
        )

    # ── snapshots ──
    def start_snapshot(self, *, trigger: str, source_id: int | None, source_revision: str = "") -> int:
        rows = self.adapter.query(
            f"INSERT INTO {self._t('snapshots')} "
            f"(installation_id, source_id, status, is_published, started_at, trigger_kind, source_revision, core_version) "
            f"VALUES (%s, %s, %s, 0, %s, %s, %s, %s) RETURNING snapshot_id",
            [self.installation_id, source_id, "RUNNING", now_iso(), trigger, source_revision, version.__version__],
        )
        return int(rows[0][0])

    def stage_rows(self, snapshot_id: int, tasks: Sequence[dict], services: Sequence[dict]) -> None:
        for table, rows in (("fact_tasks", tasks), ("fact_services", services)):
            if not rows:
                continue
            columns = FACT_COLUMNS[table]
            placeholders = ", ".join(["%s"] * len(columns))
            sql = (
                f"INSERT INTO {self._t(table)} ({', '.join(columns)}) VALUES ({placeholders})"
            )
            # Every staged row is stamped with the snapshot it belongs to; this is
            # what keeps unpublished rows invisible to readers.
            payload = [
                tuple(snapshot_id if col == "snapshot_id" else row.get(col) for col in columns)
                for row in rows
            ]
            self.adapter.executemany(sql, payload)

    def add_findings(self, snapshot_id: int, findings: Iterable[dict]) -> None:
        payload = [
            (snapshot_id, f.get("code"), f.get("severity"), f.get("subject"), f.get("detail"), now_iso())
            for f in findings
        ]
        if not payload:
            return
        self.adapter.executemany(
            f"INSERT INTO {self._t('data_quality_findings')} "
            f"(snapshot_id, code, severity, subject, detail, first_seen_at) VALUES (%s, %s, %s, %s, %s, %s)",
            payload,
        )

    def publication_epoch(self) -> int:
        """Monotonic counter of publications seen by this process."""
        return _PUBLICATION_EPOCH

    def publish_snapshot(self, snapshot_id: int, *, row_counts: dict, checksum: str) -> None:
        """Flip a fully staged snapshot to published, retiring the previous one."""
        global _PUBLICATION_EPOCH
        stamp = now_iso()
        with self.adapter.transaction():
            self.adapter.execute(
                f"UPDATE {self._t('snapshots')} SET is_published = 0 WHERE installation_id = %s AND is_published = 1",
                [self.installation_id],
            )
            self.adapter.execute(
                f"UPDATE {self._t('snapshots')} SET status = %s, is_published = 1, completed_at = %s, "
                f"published_at = %s, row_counts = %s, checksum = %s, error_code = NULL, error_detail = NULL "
                f"WHERE snapshot_id = %s",
                ["SUCCESS", stamp, stamp, _json(row_counts), checksum, snapshot_id],
            )
        _PUBLICATION_EPOCH += 1

    def fail_snapshot(self, snapshot_id: int, *, code: str, detail: str) -> None:
        """Mark a run failed and discard its staged rows (previous snapshot stays)."""
        with self.adapter.transaction():
            for table in ("fact_tasks", "fact_services", "data_quality_findings"):
                self.adapter.execute(
                    f"DELETE FROM {self._t(table)} WHERE snapshot_id = %s", [snapshot_id]
                )
            self.adapter.execute(
                f"UPDATE {self._t('snapshots')} SET status = %s, completed_at = %s, error_code = %s, "
                f"error_detail = %s WHERE snapshot_id = %s",
                ["FAILED", now_iso(), code, detail[:2000], snapshot_id],
            )

    def latest_published(self) -> SnapshotRecord | None:
        rows = self.adapter.query(
            f"SELECT snapshot_id, status, is_published, started_at, completed_at, published_at, row_counts, "
            f"error_code, source_revision FROM {self._t('snapshots')} "
            f"WHERE installation_id = %s AND is_published = 1 ORDER BY published_at DESC LIMIT 1",
            [self.installation_id],
        )
        return _snapshot(rows[0]) if rows else None

    def latest_any(self) -> SnapshotRecord | None:
        rows = self.adapter.query(
            f"SELECT snapshot_id, status, is_published, started_at, completed_at, published_at, row_counts, "
            f"error_code, source_revision FROM {self._t('snapshots')} "
            f"WHERE installation_id = %s ORDER BY snapshot_id DESC LIMIT 1",
            [self.installation_id],
        )
        return _snapshot(rows[0]) if rows else None

    def snapshot_history(self, limit: int = 20) -> list[dict]:
        rows = self.adapter.query(
            f"SELECT snapshot_id, status, is_published, started_at, completed_at, published_at, row_counts, "
            f"error_code, source_revision FROM {self._t('snapshots')} "
            f"WHERE installation_id = %s ORDER BY snapshot_id DESC LIMIT {int(limit)}",
            [self.installation_id],
        )
        return [_snapshot(r).to_dict() for r in rows]

    def findings(self, snapshot_id: int, limit: int = 200) -> list[dict]:
        rows = self.adapter.query(
            f"SELECT code, severity, subject, detail, first_seen_at FROM {self._t('data_quality_findings')} "
            f"WHERE snapshot_id = %s ORDER BY finding_id LIMIT {int(limit)}",
            [snapshot_id],
        )
        return [
            {"code": r[0], "severity": r[1], "subject": r[2], "detail": r[3], "first_seen_at": r[4]}
            for r in rows
        ]

    def finding_summary(self, snapshot_id: int) -> dict:
        rows = self.adapter.query(
            f"SELECT code, severity, COUNT(*) FROM {self._t('data_quality_findings')} "
            f"WHERE snapshot_id = %s GROUP BY code, severity",
            [snapshot_id],
        )
        return {
            "total": sum(int(r[2]) for r in rows),
            "by_code": [
                {"code": r[0], "severity": r[1], "count": int(r[2])} for r in rows
            ],
        }

    # ── conversations ──
    def create_conversation(self, *, user_key: str, title: str, snapshot_id: int | None) -> str:
        conversation_id = uuid.uuid4().hex
        stamp = now_iso()
        self.adapter.execute(
            f"INSERT INTO {self._t('conversations')} "
            f"(conversation_id, installation_id, user_key, title, created_at, updated_at, snapshot_id) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s)",
            [conversation_id, self.installation_id, user_key, title[:160], stamp, stamp, snapshot_id],
        )
        return conversation_id

    def list_conversations(self, user_key: str, limit: int = 30) -> list[dict]:
        rows = self.adapter.query(
            f"SELECT conversation_id, title, created_at, updated_at, snapshot_id FROM {self._t('conversations')} "
            f"WHERE installation_id = %s AND user_key = %s ORDER BY updated_at DESC LIMIT {int(limit)}",
            [self.installation_id, user_key],
        )
        return [
            {"conversation_id": r[0], "title": r[1], "created_at": r[2], "updated_at": r[3], "snapshot_id": r[4]}
            for r in rows
        ]

    def get_conversation(self, conversation_id: str, *, user_key: str) -> dict:
        rows = self.adapter.query(
            f"SELECT conversation_id, title, created_at, updated_at, snapshot_id FROM {self._t('conversations')} "
            f"WHERE conversation_id = %s AND installation_id = %s AND user_key = %s",
            [conversation_id, self.installation_id, user_key],
        )
        if not rows:
            # Same response for missing and foreign conversations: no existence leak.
            raise NotFoundError("Conversation not found")
        row = rows[0]
        return {
            "conversation_id": row[0],
            "title": row[1],
            "created_at": row[2],
            "updated_at": row[3],
            "snapshot_id": row[4],
        }

    def append_message(
        self,
        *,
        conversation_id: str,
        user_key: str,
        role: str,
        content: str,
        plan: dict | None = None,
        result: dict | None = None,
        status: str | None = None,
        snapshot_id: int | None = None,
    ) -> int:
        stamp = now_iso()
        rows = self.adapter.query(
            f"INSERT INTO {self._t('messages')} "
            f"(conversation_id, role, content, plan, result, status, snapshot_id, user_key, created_at) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING message_id",
            [conversation_id, role, content, _json(plan) if plan else None,
             _json(result) if result else None, status, snapshot_id, user_key, stamp],
        )
        self.adapter.execute(
            f"UPDATE {self._t('conversations')} SET updated_at = %s, snapshot_id = COALESCE(%s, snapshot_id) "
            f"WHERE conversation_id = %s",
            [stamp, snapshot_id, conversation_id],
        )
        return int(rows[0][0])

    def messages(self, conversation_id: str, *, user_key: str, limit: int = 60) -> list[dict]:
        # Ownership check first: a foreign conversation is simply not found.
        self.get_conversation(conversation_id, user_key=user_key)
        rows = self.adapter.query(
            f"SELECT message_id, role, content, plan, result, status, snapshot_id, created_at "
            f"FROM (SELECT message_id, role, content, plan, result, status, snapshot_id, created_at "
            f"FROM {self._t('messages')} WHERE conversation_id = %s "
            f"ORDER BY message_id DESC LIMIT %s) AS recent ORDER BY message_id ASC",
            [conversation_id, max(1, int(limit))],
        )
        return [
            {
                "message_id": r[0],
                "role": r[1],
                "content": r[2],
                "plan": _loads(r[3], None),
                "result": _loads(r[4], None),
                "status": r[5],
                "snapshot_id": r[6],
                "created_at": r[7],
            }
            for r in rows
        ]

    # ── audit ──
    def audit(
        self,
        *,
        action: str,
        subject: str,
        outcome: str,
        user_key: str = "",
        detail: dict | None = None,
        strict: bool = False,
    ) -> bool:
        """Write an audit entry.

        Analytical reads are best-effort (an audit-table problem must not take
        down the dashboard), but every configuration or sync mutation passes
        ``strict=True``: if the entry cannot be written the mutation fails
        rather than happening silently unrecorded.
        """
        try:
            self.adapter.execute(
                f"INSERT INTO {self._t('audit_logs')} "
                f"(installation_id, user_key, action, subject, outcome, detail, core_version, at) "
                f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                [self.installation_id, user_key, action, subject[:200], outcome,
                 _json(detail or {}), version.__version__, now_iso()],
            )
            return True
        except Exception:
            if strict:
                raise
            return False

    # ── rate limiting (shared across processes) ──
    def rate_limit_hit(self, user_key: str, limit: int, window_seconds: int = 60) -> bool:
        """Increment and read a fixed window counter atomically.

        Stored in the namespace so several workers share one budget; the whole
        statement is a single upsert, so concurrent requests cannot both see a
        count below the limit.
        """
        window = int(time.time()) // max(1, window_seconds)
        rows = self.adapter.query(
            f"INSERT INTO {self._t('rate_limits')} (installation_id, user_key, window_start, hits) "
            f"VALUES (%s, %s, %s, 1) "
            f"ON CONFLICT (installation_id, user_key, window_start) "
            f"DO UPDATE SET hits = {self._t('rate_limits')}.hits + 1 "
            f"RETURNING hits",
            [self.installation_id, user_key, window],
        )
        hits = int(rows[0][0]) if rows else 1
        if window % 30 == 0:  # cheap periodic pruning (~once a minute)
            try:
                self.adapter.execute(
                    f"DELETE FROM {self._t('rate_limits')} WHERE installation_id = %s AND window_start < %s",
                    [self.installation_id, window - 10],
                )
            except Exception:
                pass
        return hits <= limit

    # ── synchronization lock ──
    def acquire_sync_lock(self, owner: str, ttl_seconds: int = 900) -> bool:
        """Take the single sync slot, or refuse if a live lock exists.

        A crashed process leaves a lock behind, so locks expire: after the TTL a
        new run may take over instead of the installation being stuck forever.
        """
        now = datetime.now(timezone.utc)
        stamp = now.isoformat(timespec="seconds")
        expires = (now + timedelta(seconds=max(30, ttl_seconds))).isoformat(timespec="seconds")
        inserted = self.adapter.query(
            f"INSERT INTO {self._t('sync_locks')} (installation_id, owner, acquired_at, expires_at) "
            f"VALUES (%s, %s, %s, %s) "
            f"ON CONFLICT (installation_id) DO NOTHING "
            f"RETURNING owner",
            [self.installation_id, owner, stamp, expires],
        )
        if inserted:
            return True
        taken = self.adapter.query(
            f"UPDATE {self._t('sync_locks')} SET owner = %s, acquired_at = %s, expires_at = %s "
            f"WHERE installation_id = %s AND expires_at < %s RETURNING owner",
            [owner, stamp, expires, self.installation_id, stamp],
        )
        return bool(taken)

    def release_sync_lock(self, owner: str) -> None:
        try:
            self.adapter.execute(
                f"DELETE FROM {self._t('sync_locks')} WHERE installation_id = %s AND owner = %s",
                [self.installation_id, owner],
            )
        except Exception:
            pass

    # ── OAuth state (single use) ──
    def remember_oauth_state(self, state_hash: str) -> None:
        self.adapter.execute(
            f"INSERT INTO {self._t('oauth_states')} (state_hash, installation_id, created_at, used_at) "
            f"VALUES (%s, %s, %s, NULL)",
            [state_hash, self.installation_id, now_iso()],
        )
        try:
            self.adapter.execute(
                f"DELETE FROM {self._t('oauth_states')} WHERE installation_id = %s AND created_at < %s",
                [self.installation_id, (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")],
            )
        except Exception:
            pass

    def consume_oauth_state(self, state_hash: str) -> bool:
        """Atomically mark a state as used; a replay finds nothing to consume."""
        rows = self.adapter.query(
            f"UPDATE {self._t('oauth_states')} SET used_at = %s "
            f"WHERE state_hash = %s AND installation_id = %s AND used_at IS NULL "
            f"RETURNING state_hash",
            [now_iso(), state_hash, self.installation_id],
        )
        return bool(rows)

    def audit_entries(self, limit: int = 100, action: str | None = None) -> list[dict]:
        sql = (
            f"SELECT audit_id, user_key, action, subject, outcome, detail, at FROM {self._t('audit_logs')} "
            f"WHERE installation_id = %s"
        )
        params: list[Any] = [self.installation_id]
        if action:
            sql += " AND action = %s"
            params.append(action)
        sql += f" ORDER BY audit_id DESC LIMIT {int(limit)}"
        rows = self.adapter.query(sql, params)
        return [
            {"audit_id": r[0], "user_key": r[1], "action": r[2], "subject": r[3],
             "outcome": r[4], "detail": _loads(r[5], {}), "at": r[6]}
            for r in rows
        ]

    # ── metric overrides ──
    def metric_overrides(self) -> dict[str, bool]:
        rows = self.adapter.query(
            f"SELECT metric_id, is_enabled FROM {self._t('metric_overrides')} WHERE installation_id = %s",
            [self.installation_id],
        )
        return {r[0]: bool(r[1]) for r in rows}

    def set_metric_enabled(self, metric_id: str, enabled: bool, *, updated_by: str, note: str = "") -> None:
        stamp = now_iso()
        existing = self.adapter.query(
            f"SELECT 1 FROM {self._t('metric_overrides')} WHERE installation_id = %s AND metric_id = %s",
            [self.installation_id, metric_id],
        )
        if existing:
            self.adapter.execute(
                f"UPDATE {self._t('metric_overrides')} SET is_enabled = %s, note = %s, updated_by = %s, "
                f"updated_at = %s WHERE installation_id = %s AND metric_id = %s",
                [1 if enabled else 0, note, updated_by, stamp, self.installation_id, metric_id],
            )
        else:
            self.adapter.execute(
                f"INSERT INTO {self._t('metric_overrides')} "
                f"(installation_id, metric_id, is_enabled, note, updated_by, updated_at) "
                f"VALUES (%s, %s, %s, %s, %s, %s)",
                [self.installation_id, metric_id, 1 if enabled else 0, note, updated_by, stamp],
            )

    # ── approved database objects ──
    def replace_approved_objects(self, objects: Sequence[dict], *, approved_by: str) -> int:
        with self.adapter.transaction():
            self.adapter.execute(
                f"DELETE FROM {self._t('approved_objects')} WHERE installation_id = %s",
                [self.installation_id],
            )
            stamp = now_iso()
            payload = []
            for obj in objects:
                payload.append(
                    (
                        self.installation_id,
                        obj.get("schema"),
                        obj.get("name"),
                        obj.get("kind", "table"),
                        _json(obj.get("columns", [])),
                        1 if obj.get("approved", True) else 0,
                        approved_by,
                        stamp,
                    )
                )
            if payload:
                self.adapter.executemany(
                    f"INSERT INTO {self._t('approved_objects')} "
                    f"(installation_id, schema_name, object_name, object_type, columns, is_approved, approved_by, approved_at) "
                    f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    payload,
                )
        return len(objects)

    def approved_object_names(self) -> list[str]:
        """``schema.object`` names approved for direct (Strategy A) reads."""
        rows = self.adapter.query(
            f"SELECT schema_name, object_name FROM {self._t('approved_objects')} "
            f"WHERE installation_id = %s AND is_approved = 1",
            [self.installation_id],
        )
        return [f"{r[0]}.{r[1]}" for r in rows]

    # ── owner-approved business glossary ──
    def business_glossary(self, *, include_inactive: bool = True, source_dataset: str | None = None) -> list[dict]:
        sql = (
            f"SELECT entry_id, source_dataset, canonical_dimension, canonical_value, canonical_phrase, aliases, "
            f"language, is_active, created_by, created_at, modified_by, modified_at, approved_by, approved_at, revision "
            f"FROM {self._t('business_glossary')} WHERE installation_id = %s"
        )
        params: list[Any] = [self.installation_id]
        if not include_inactive:
            sql += " AND is_active = 1"
        if source_dataset:
            sql += " AND source_dataset = %s"
            params.append(source_dataset)
        sql += " ORDER BY canonical_phrase, entry_id"
        rows = self.adapter.query(sql, params)
        return [
            {
                "entry_id": r[0],
                "source_dataset": r[1],
                "canonical_dimension": r[2],
                "canonical_value": r[3],
                "canonical_phrase": r[4],
                "aliases": _loads(r[5], []),
                "language": r[6],
                "is_active": bool(r[7]),
                "created_by": r[8],
                "created_at": r[9],
                "modified_by": r[10],
                "modified_at": r[11],
                "approved_by": r[12],
                "approved_at": r[13],
                "revision": int(r[14] or 1),
            }
            for r in rows
        ]

    def upsert_business_glossary_definition(
        self,
        *,
        source_dataset: str,
        canonical_dimension: str,
        canonical_value: str,
        canonical_phrase: str,
        aliases: Sequence[str],
        language: str,
        is_active: bool,
        approved_by: str,
        entry_id: str | None = None,
    ) -> dict:
        """Create or revise a workspace definition; every approval is retained."""
        stamp = now_iso()
        entry_id = entry_id or uuid.uuid4().hex
        with self.adapter.transaction():
            existing = self.adapter.query(
                f"SELECT created_by, created_at, revision FROM {self._t('business_glossary')} "
                f"WHERE entry_id = %s AND installation_id = %s",
                [entry_id, self.installation_id],
            )
            if existing:
                created_by, created_at, prior_revision = existing[0]
                revision = int(prior_revision or 0) + 1
                self.adapter.execute(
                    f"UPDATE {self._t('business_glossary')} SET source_dataset = %s, canonical_dimension = %s, "
                    f"canonical_value = %s, canonical_phrase = %s, aliases = %s, language = %s, is_active = %s, "
                    f"modified_by = %s, modified_at = %s, approved_by = %s, approved_at = %s, revision = %s "
                    f"WHERE entry_id = %s AND installation_id = %s",
                    [source_dataset, canonical_dimension, canonical_value, canonical_phrase, _json(list(aliases),),
                     language, 1 if is_active else 0, approved_by, stamp, approved_by, stamp, revision,
                     entry_id, self.installation_id],
                )
            else:
                created_by = approved_by
                created_at = stamp
                revision = 1
                self.adapter.execute(
                    f"INSERT INTO {self._t('business_glossary')} "
                    f"(entry_id, installation_id, source_dataset, canonical_dimension, canonical_value, canonical_phrase, "
                    f"aliases, language, is_active, created_by, created_at, modified_by, modified_at, approved_by, approved_at, revision) "
                    f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    [entry_id, self.installation_id, source_dataset, canonical_dimension, canonical_value,
                     canonical_phrase, _json(list(aliases)), language, 1 if is_active else 0, created_by,
                     created_at, approved_by, stamp, approved_by, stamp, revision],
                )

            definition = {
                "entry_id": entry_id,
                "source_dataset": source_dataset,
                "canonical_dimension": canonical_dimension,
                "canonical_value": canonical_value,
                "canonical_phrase": canonical_phrase,
                "aliases": list(aliases),
                "language": language,
                "is_active": bool(is_active),
                "created_by": created_by,
                "created_at": created_at,
                "modified_by": approved_by,
                "modified_at": stamp,
                "approved_by": approved_by,
                "approved_at": stamp,
                "revision": revision,
            }
            self.adapter.execute(
                f"INSERT INTO {self._t('business_glossary_revisions')} "
                f"(installation_id, entry_id, revision, payload, modified_by, approved_by, created_at) "
                f"VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [self.installation_id, entry_id, revision, _json(definition), approved_by, approved_by, stamp],
            )
        return definition

    def business_glossary_revisions(self, entry_id: str) -> list[dict]:
        rows = self.adapter.query(
            f"SELECT revision, payload, modified_by, approved_by, created_at "
            f"FROM {self._t('business_glossary_revisions')} "
            f"WHERE installation_id = %s AND entry_id = %s ORDER BY revision DESC",
            [self.installation_id, entry_id],
        )
        return [
            {
                "revision": int(r[0]),
                "definition": _loads(r[1], {}),
                "modified_by": r[2],
                "approved_by": r[3],
                "created_at": r[4],
            }
            for r in rows
        ]

    def approved_objects(self) -> list[dict]:
        rows = self.adapter.query(
            f"SELECT schema_name, object_name, object_type, columns, is_approved, approved_by, approved_at "
            f"FROM {self._t('approved_objects')} WHERE installation_id = %s ORDER BY schema_name, object_name",
            [self.installation_id],
        )
        return [
            {
                "schema": r[0],
                "name": r[1],
                "kind": r[2],
                "columns": _loads(r[3], []),
                "approved": bool(r[4]),
                "approved_by": r[5],
                "approved_at": r[6],
            }
            for r in rows
        ]


def _snapshot(row: Sequence[Any]) -> SnapshotRecord:
    return SnapshotRecord(
        snapshot_id=int(row[0]),
        status=row[1],
        is_published=bool(row[2]),
        started_at=row[3],
        completed_at=row[4],
        published_at=row[5],
        row_counts=_loads(row[6], {}),
        error_code=row[7],
        source_revision=row[8],
    )
