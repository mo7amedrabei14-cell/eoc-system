"""Probe real deterministic plans (temporary development aid)."""

from __future__ import annotations

import json
import os
import tempfile

from intelligence.adapters.sqlite_adapter import SQLiteAdapter
from intelligence.eoc.registry_factory import build_registry
from intelligence.eoc.repository import Repository
from intelligence.eoc.sync import SyncService
from intelligence.nlu import DeterministicInterpreter, DistinctValueProvider
from intelligence.tests import conftest as c

QUESTIONS = [
    "عداد المهام",
    "كام مهمة في يناير",
    "عدد المهام في الربع الثاني من 2026",
    "tasks in Q1 2026",
    "number of tasks by branch in Q4 2026",
    "عدد المشاركين حسب الفرع في يناير 2026",
    "عدد المهام وعدد المشاركين حسب الفرع",
    "إجمالي المتطوعين لكل فرع",
    "عايز عدد المهام حسب الفرع",
    "المشاركين في الربع الثالث من 2026",
    "tasks and services by branch",
    "عدد المهام والخدمات حسب الفرع",
    "average participants per task by branch in Q2 2026",
    "غير المتطوعين في الربع الرابع من 2025",
]


def main() -> None:
    tmp = tempfile.mkdtemp()
    adapter = SQLiteAdapter(os.path.join(tmp, "probe.db"))
    repository = Repository(adapter, namespace="intelligence", installation_id="eoc")
    repository.ensure_schema()
    rows = [
        c.row("T-001", "2026-01-05", "القاهرة", services=[("أسر", 10)]),
        c.row("T-002", "2026-05-12", "الجيزة", services=[("أسر", 7)]),
        c.row("T-003", "2026-08-19", "الإسكندرية", services=[("أطفال", 4)]),
    ]
    SyncService(repository).run(c.DictSource(c.HEADERS, rows), trigger="probe")
    registry = build_registry(repository)
    interpreter = DeterministicInterpreter(
        registry=registry,
        values=DistinctValueProvider(
            adapter=adapter, registry=registry, repository=repository
        ),
        timezone="Africa/Cairo",
        repository=repository,
    )
    out = {}
    for question in QUESTIONS:
        payload, key, error = interpreter.interpret(question, {})
        out[question] = {"key": key, "error": error, "payload": payload}
    with open("probe.json", "w", encoding="utf-8") as handle:
        handle.write(json.dumps(out, ensure_ascii=False, indent=1))
    adapter.close()


if __name__ == "__main__":
    main()
