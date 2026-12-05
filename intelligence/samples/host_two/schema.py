"""Second host's own schemas and fixtures.

``ops``        — the "operational" schema this host owns (read live, never
                 written by the intelligence engine).
``ops_intel``  — this host's private namespace for conversations, audit,
                 approvals and rate limiting.

Both are created here so a disposable database can be provisioned end to end.
"""

from __future__ import annotations

import csv
from pathlib import Path

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "host_two_engagements.csv"

OPERATIONAL_DDL = (
    "CREATE SCHEMA IF NOT EXISTS ops",
    """
    CREATE TABLE IF NOT EXISTS ops.partners (
        partner_code TEXT PRIMARY KEY,
        partner_name TEXT NOT NULL,
        region_name TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ops.engagements (
        engagement_id BIGSERIAL PRIMARY KEY,
        area_code TEXT NOT NULL,
        activity_kind TEXT NOT NULL,
        headcount INTEGER,
        partner_code TEXT REFERENCES ops.partners(partner_code),
        held_on DATE,
        period_month TEXT,
        field_notes TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ops.contributions (
        contribution_id BIGSERIAL PRIMARY KEY,
        engagement_id BIGINT REFERENCES ops.engagements(engagement_id) ON DELETE CASCADE,
        item_group TEXT NOT NULL,
        units INTEGER NOT NULL,
        area_code TEXT,
        booked_on DATE
    )
    """,
    # A view: direct reads must work through views, not only base tables.
    "CREATE OR REPLACE VIEW ops.partner_directory AS "
    "SELECT partner_code, partner_name, region_name FROM ops.partners",
)


def namespace_ddl(adapter, namespace: str) -> list[str]:
    types = adapter.types()
    auto_pk = types["auto_pk"]
    prefix = adapter.namespace_prefix(namespace)
    ddl: list[str] = []
    if adapter.dialect == "postgresql":
        ddl.append(f"CREATE SCHEMA IF NOT EXISTS {adapter.quote(namespace)}")
    ddl.extend([
        f"""
        CREATE TABLE IF NOT EXISTS {prefix}conversations (
            conversation_id {types['text']} PRIMARY KEY,
            user_key {types['text']} NOT NULL,
            title {types['text']},
            created_at {types['text']} NOT NULL,
            updated_at {types['text']} NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {prefix}messages (
            message_id {auto_pk},
            conversation_id {types['text']} NOT NULL,
            role {types['text']} NOT NULL,
            content {types['text']},
            plan {types['text']},
            result {types['text']},
            status {types['text']},
            user_key {types['text']},
            created_at {types['text']} NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {prefix}audit_logs (
            audit_id {auto_pk},
            user_key {types['text']},
            action {types['text']} NOT NULL,
            subject {types['text']},
            outcome {types['text']},
            detail {types['text']},
            at {types['text']} NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {prefix}approved_objects (
            object_id {auto_pk},
            schema_name {types['text']} NOT NULL,
            object_name {types['text']} NOT NULL,
            object_type {types['text']} NOT NULL,
            approved_by {types['text']},
            approved_at {types['text']}
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {prefix}rate_limits (
            user_key {types['text']} NOT NULL,
            window_start {types['int']} NOT NULL,
            hits {types['int']} NOT NULL DEFAULT 0,
            PRIMARY KEY (user_key, window_start)
        )
        """,
    ])
    return ddl


def read_fixture() -> list[dict]:
    with FIXTURE.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def seed_operational(adapter) -> dict:
    """Load the fixture into this host's own operational tables (idempotent)."""
    adapter.script(OPERATIONAL_DDL)

    rows = read_fixture()
    partners: dict[str, tuple[str, str]] = {}
    for row in rows:
        code = (row.get("Partner") or "").strip()
        if not code:
            continue
        partners.setdefault(code, (row.get("Partner Name") or code, row.get("Region") or "غير محدد"))

    for code, (name, region) in partners.items():
        adapter.execute(
            "INSERT INTO ops.partners (partner_code, partner_name, region_name) VALUES (%s, %s, %s) "
            "ON CONFLICT (partner_code) DO UPDATE SET partner_name = EXCLUDED.partner_name, "
            "region_name = EXCLUDED.region_name",
            [code, name, region],
        )

    adapter.execute("DELETE FROM ops.contributions")
    adapter.execute("DELETE FROM ops.engagements")

    engagements = 0
    contributions = 0
    for row in rows:
        units_raw = (row.get("Units") or "").strip()
        units = int(units_raw) if units_raw.isdigit() else None
        held_on = (row.get("Held On") or "").strip() or None
        headcount_raw = (row.get("Headcount") or "").strip()
        engagement_id = adapter.query(
            "INSERT INTO ops.engagements "
            "(area_code, activity_kind, headcount, partner_code, held_on, period_month, field_notes) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING engagement_id",
            [
                (row.get("Area") or "").strip(),
                (row.get("Activity") or "").strip(),
                int(headcount_raw) if headcount_raw.isdigit() else None,
                (row.get("Partner") or "").strip() or None,
                held_on,
                (held_on or "")[:7] or None,
                (row.get("Notes") or "").strip() or None,
            ],
        )[0][0]
        engagements += 1
        item = (row.get("Item Group") or "").strip()
        if item and units is not None:
            adapter.execute(
                "INSERT INTO ops.contributions (engagement_id, item_group, units, area_code, booked_on) "
                "VALUES (%s, %s, %s, %s, %s)",
                [engagement_id, item, units, (row.get("Area") or "").strip(), held_on],
            )
            contributions += 1

    return {"engagements": engagements, "contributions": contributions, "partners": len(partners)}
