"""Seed the second host (live, Strategy A) into a reachable PostgreSQL.

    python -m intelligence.scripts.seed_host_two --dsn postgresql://...

Creates this host's own operational schema (``ops``) plus its private namespace
(``ops_intel``), loads its fixture and approves the objects it reads live.
"""

from __future__ import annotations

import argparse
import json
import os

from intelligence.samples.host_two.service import HostTwoService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed the second host integration")
    parser.add_argument("--dsn", default=os.getenv("HOST2_DSN") or os.getenv("DATABASE_URL") or "")
    parser.add_argument("--namespace", default="ops_intel")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if not args.dsn:
        print("a PostgreSQL DSN is required (--dsn or DATABASE_URL)")
        return 2

    service = HostTwoService(dsn=args.dsn, namespace=args.namespace)
    try:
        counts = service.seed_operational()
        approved = service.approve_live_tables()
        dashboard = service.engine.dashboard(language="ar")
        answer = service.engine.ask(question="كم عدد الأنشطة الميدانية؟", user_key="seed")
        summary = {
            "counts": counts,
            "approved": approved,
            "dashboard_status": dashboard.get("status"),
            "kpis": {kpi["id"]: kpi["value"] for kpi in dashboard.get("kpis", [])},
            "source_mode": (dashboard.get("provenance") or {}).get("source_mode"),
            "bot_status": (answer.get("answer") or {}).get("status"),
        }
        if args.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        else:
            print(f"seeded: {counts}")
            print(f"approved live objects: {approved}")
            print(f"dashboard: {summary['dashboard_status']} mode={summary['source_mode']}")
            for key, value in summary["kpis"].items():
                print(f"  {key}: {value}")
            print(f"bot: {summary['bot_status']}")
        return 0 if dashboard.get("status") == "SUCCESS" else 1
    finally:
        service.close()


if __name__ == "__main__":
    raise SystemExit(main())
