"""Storage for the second host.

Deliberately different from the EOC repository: no snapshots at all (this host
reads live), its own namespace and its own table names. It implements only the
members the engine calls, which is the point of the repository boundary.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone

from intelligence.errors import NotFoundError
from intelligence.samples.host_two import schema


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _loads(value, default):
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


class HostTwoRepository:
    def __init__(self, adapter, *, namespace: str = "ops_intel"):
        self.adapter = adapter
        self.ns = namespace

    def _t(self, name: str) -> str:
        return self.adapter.table_ref(f"{self.ns}.{name}")

    def ensure_schema(self) -> None:
        self.adapter.script(schema.namespace_ddl(self.adapter, self.ns))

    # ── the engine asks for a snapshot; this host has none by design ──
    def latest_published(self):
        return None

    def latest_any(self):
        return None

    def get_source(self):
        return None

    def finding_summary(self, snapshot_id) -> dict:
        return {"total": 0, "by_code": []}

    # ── rate limiting (shared through this host's namespace) ──
    def rate_limit_hit(self, user_key: str, limit: int, window_seconds: int = 60) -> bool:
        window = int(time.time()) // max(1, window_seconds)
        rows = self.adapter.query(
            f"INSERT INTO {self._t('rate_limits')} (user_key, window_start, hits) VALUES (%s, %s, 1) "
            f"ON CONFLICT (user_key, window_start) DO UPDATE "
            f"SET hits = {self._t('rate_limits')}.hits + 1 RETURNING hits",
            [user_key, window],
        )
        return (int(rows[0][0]) if rows else 1) <= limit

    # ── conversations ──
    def create_conversation(self, *, user_key: str, title: str, snapshot_id=None) -> str:
        conversation_id = uuid.uuid4().hex
        stamp = _now()
        self.adapter.execute(
            f"INSERT INTO {self._t('conversations')} "
            f"(conversation_id, user_key, title, created_at, updated_at) VALUES (%s, %s, %s, %s, %s)",
            [conversation_id, user_key, title[:160], stamp, stamp],
        )
        return conversation_id

    def list_conversations(self, user_key: str, limit: int = 30) -> list[dict]:
        rows = self.adapter.query(
            f"SELECT conversation_id, title, created_at, updated_at FROM {self._t('conversations')} "
            f"WHERE user_key = %s ORDER BY updated_at DESC LIMIT {int(limit)}",
            [user_key],
        )
        return [
            {"conversation_id": r[0], "title": r[1], "created_at": r[2], "updated_at": r[3], "snapshot_id": None}
            for r in rows
        ]

    def get_conversation(self, conversation_id: str, *, user_key: str) -> dict:
        rows = self.adapter.query(
            f"SELECT conversation_id, title, created_at, updated_at FROM {self._t('conversations')} "
            f"WHERE conversation_id = %s AND user_key = %s",
            [conversation_id, user_key],
        )
        if not rows:
            raise NotFoundError("Conversation not found")
        row = rows[0]
        return {
            "conversation_id": row[0],
            "title": row[1],
            "created_at": row[2],
            "updated_at": row[3],
            "snapshot_id": None,
        }

    def append_message(self, *, conversation_id, user_key, role, content, plan=None, result=None, status=None, snapshot_id=None) -> int:
        stamp = _now()
        rows = self.adapter.query(
            f"INSERT INTO {self._t('messages')} "
            f"(conversation_id, role, content, plan, result, status, user_key, created_at) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING message_id",
            [conversation_id, role, content, _json(plan) if plan else None,
             _json(result) if result else None, status, user_key, stamp],
        )
        self.adapter.execute(
            f"UPDATE {self._t('conversations')} SET updated_at = %s WHERE conversation_id = %s",
            [stamp, conversation_id],
        )
        return int(rows[0][0])

    def messages(self, conversation_id: str, *, user_key: str, limit: int = 60) -> list[dict]:
        self.get_conversation(conversation_id, user_key=user_key)
        rows = self.adapter.query(
            f"SELECT message_id, role, content, plan, result, status, created_at "
            f"FROM {self._t('messages')} WHERE conversation_id = %s ORDER BY message_id LIMIT {int(limit)}",
            [conversation_id],
        )
        return [
            {
                "message_id": r[0], "role": r[1], "content": r[2],
                "plan": _loads(r[3], None), "result": _loads(r[4], None),
                "status": r[5], "snapshot_id": None, "created_at": r[6],
            }
            for r in rows
        ]

    # ── audit ──
    def audit(self, *, action, subject, outcome, user_key="", detail=None, strict=False) -> bool:
        try:
            self.adapter.execute(
                f"INSERT INTO {self._t('audit_logs')} (user_key, action, subject, outcome, detail, at) "
                f"VALUES (%s, %s, %s, %s, %s, %s)",
                [user_key, action, subject[:200], outcome, _json(detail or {}), _now()],
            )
            return True
        except Exception:
            if strict:
                raise
            return False

    def audit_entries(self, limit: int = 100) -> list[dict]:
        rows = self.adapter.query(
            f"SELECT audit_id, user_key, action, subject, outcome, detail, at "
            f"FROM {self._t('audit_logs')} ORDER BY audit_id DESC LIMIT {int(limit)}"
        )
        return [
            {"audit_id": r[0], "user_key": r[1], "action": r[2], "subject": r[3],
             "outcome": r[4], "detail": _loads(r[5], {}), "at": r[6]}
            for r in rows
        ]

    # ── approved objects (the Strategy A gate) ──
    def replace_approved_objects(self, objects, *, approved_by: str = "") -> int:
        with self.adapter.transaction():
            self.adapter.execute(f"DELETE FROM {self._t('approved_objects')}")
            for obj in objects:
                self.adapter.execute(
                    f"INSERT INTO {self._t('approved_objects')} "
                    f"(schema_name, object_name, object_type, approved_by, approved_at) "
                    f"VALUES (%s, %s, %s, %s, %s)",
                    [obj.get("schema"), obj.get("name"), obj.get("kind", "table"), approved_by, _now()],
                )
        return len(objects)

    def approved_object_names(self) -> list[str]:
        rows = self.adapter.query(
            f"SELECT schema_name, object_name FROM {self._t('approved_objects')}"
        )
        return [f"{r[0]}.{r[1]}" for r in rows]

    def approved_objects(self) -> list[dict]:
        rows = self.adapter.query(
            f"SELECT schema_name, object_name, object_type, approved_by, approved_at "
            f"FROM {self._t('approved_objects')} ORDER BY object_name"
        )
        return [
            {"schema": r[0], "name": r[1], "kind": r[2], "columns": [],
             "approved": True, "approved_by": r[3], "approved_at": r[4]}
            for r in rows
        ]
