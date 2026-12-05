"""Seed the local intelligence namespace from a file source.

Usage (from the repository root):

    ./.venv/Scripts/python.exe -m intelligence.scripts.seed_local
    ./.venv/Scripts/python.exe -m intelligence.scripts.seed_local --file path/to/export.csv

This always targets the local SQLite namespace (``intelligence_data/``) so it
never writes to the host database. It exists so the Intelligence Center can be
opened and verified while the host database or Google grant is unavailable.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed the local intelligence namespace from a file.")
    parser.add_argument(
        "--file",
        default=str(REPO_ROOT / "intelligence" / "fixtures" / "final_eoc_sample.csv"),
        help="CSV or XLSX source file",
    )
    parser.add_argument("--tab", default="Final EOC", help="Tab/sheet name (XLSX) or a label (CSV)")
    parser.add_argument(
        "--db",
        default=str(REPO_ROOT / "intelligence_data" / "intelligence.db"),
        help="SQLite namespace file",
    )
    parser.add_argument("--json", action="store_true", help="Print the outcome as JSON")
    parser.add_argument(
        "--dsn",
        default="",
        help="PostgreSQL DSN to seed instead of the local SQLite namespace "
        "(disposable/dev databases only)",
    )
    args = parser.parse_args(argv)

    source_path = Path(args.file)
    if not source_path.exists():
        print(f"source not found: {source_path}", file=sys.stderr)
        return 2

    # Default: the local SQLite namespace. With an explicit --dsn the caller has
    # named a database (a disposable/dev one), and the fallback is disabled so a
    # failed connection cannot silently write to SQLite instead.
    preference = "sqlite"
    if args.dsn:
        os.environ["DATABASE_URL"] = args.dsn
        os.environ["INTELLIGENCE_ALLOW_SQLITE_FALLBACK"] = "0"
        preference = "postgresql"
    else:
        os.environ["INTELLIGENCE_SQLITE_PATH"] = args.db
        os.environ["INTELLIGENCE_ALLOW_SQLITE_FALLBACK"] = "1"

    from intelligence.settings import get_settings

    get_settings(refresh=True)

    from intelligence.service import IntelligenceService

    service = IntelligenceService(adapter_preference=preference)
    service.repository.upsert_source(
        kind="file",
        label=args.tab,
        config={"path": str(source_path), "tab": args.tab},
        connected_by="seed_local",
    )
    outcome = service.sync(trigger="seed")
    service.refresh_registry()
    dashboard = service.engine.dashboard(language="ar")

    summary = {
        "outcome": outcome.to_dict(),
        "engine": service.adapter_status.to_public(),
        "db": args.dsn or args.db,
        "dashboard_status": dashboard.get("status"),
        "kpis": {kpi["id"]: kpi["value"] for kpi in dashboard.get("kpis", [])},
    }

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    else:
        print(f"sync: {outcome.status} ({outcome.error_code or 'ok'})")
        print(f"tasks: {outcome.counts.get('tasks')} | services: {outcome.counts.get('services')}")
        print(f"namespace: {summary['engine']}")
        print(f"dashboard: {summary['dashboard_status']}")
        for metric_id, value in summary["kpis"].items():
            print(f"  {metric_id}: {value}")

    return 0 if outcome.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
