"""Shared fixtures.

Everything runs against a temporary SQLite namespace, which needs no external
service. The same code paths (sync pipeline, repository, analytics, engine) are
used as in production; only the database engine differs.
"""

from __future__ import annotations

import pytest

from intelligence.adapters import AdapterStatus
from intelligence.adapters.sqlite_adapter import SQLiteAdapter
from intelligence.contracts import SourcePayload, SourceTab
from intelligence.eoc import mapping as m
from intelligence.eoc.registry_factory import build_registry
from intelligence.eoc.repository import Repository
from intelligence.eoc.sync import SyncService
from intelligence.engine import IntelligenceEngine
from intelligence.nlu import DeterministicInterpreter, DistinctValueProvider
from intelligence.settings import EngineSettings

# The 30 headers from the source structure, including seven service pairs.
HEADERS = [
    m.H_TASK_CODE,
    m.H_DATE,
    m.H_MONTH,
    m.H_BRANCH,
    "تصنيف النشاط",
    "نوع النشاط",
    "تفاصيل النشاط",
    "النوع",
    "اسم النوع",
    "نوع الحدث",
    "اسم المهمة بالتفصيل",
    "عدد المتطوعين",
    "عدد غير المتطوعين",
    "عدد المشاركين",
] + [h for _ in range(7) for h in (m.H_SERVICE_CATEGORY, m.H_SERVICE_COUNT)] + [
    m.H_INDIRECT,
    m.H_NOTES,
]


def row(
    code: str,
    date: str,
    branch: str,
    *,
    volunteers: int = 2,
    non_volunteers: int = 3,
    participants: int | None = None,
    services: list[tuple[str | None, object]] | None = None,
    notes: str = "",
    levels: tuple[str, str, str, str, str, str] = ("صحة", "عيادة", "كشف", "خدمي", "طبي", "حملة"),
    indirect: int = 0,
) -> list:
    """Build one source row in the 30-column layout."""
    values: list = [
        code,
        date,
        date[:7],
        branch,
        levels[0],
        levels[1],
        levels[2],
        levels[3],
        levels[4],
        levels[5],
        "مهمة تجريبية",
        volunteers,
        non_volunteers,
        participants if participants is not None else volunteers + non_volunteers,
    ]
    pairs: list[tuple[str | None, object]] = list(services or [])
    while len(pairs) < 7:
        pairs.append((None, None))
    for category, count in pairs[:7]:
        values.extend([category, count])
    values.extend([indirect, notes])
    return values


class DictSource:
    """In-memory DataSourceAdapter used to drive the real sync pipeline."""

    kind = "test"

    def __init__(self, headers, rows, *, tab: str = "Final EOC", fail: Exception | None = None):
        self.headers = headers
        self.rows = rows
        self.tab = tab
        self.fail = fail

    def describe(self) -> dict:
        return {"kind": self.kind, "tab": self.tab}

    def list_tabs(self):
        return [SourceTab(name=self.tab, headers=list(self.headers), row_count=len(self.rows))]

    def fetch(self, tab: str, **kwargs) -> SourcePayload:
        if self.fail:
            raise self.fail
        return SourcePayload(
            tab=tab or self.tab,
            headers=list(self.headers),
            rows=list(self.rows),
            fetched_at="2026-01-01T00:00:00+00:00",
            source_revision=f"rows={len(self.rows)}",
        )


@pytest.fixture()
def settings(tmp_path) -> EngineSettings:
    return EngineSettings(
        fallback_sqlite_path=str(tmp_path / "intelligence.db"),
        stale_after_hours=48,
        scheduler_secret="test-scheduler-secret",
    )


@pytest.fixture()
def adapter(settings):
    instance = SQLiteAdapter(settings.fallback_sqlite_path, namespace=settings.namespace)
    yield instance
    instance.close()


@pytest.fixture()
def repository(adapter) -> Repository:
    repo = Repository(adapter, namespace="intelligence", installation_id="eoc")
    repo.ensure_schema()
    repo.register_installation(host_key="eoc", display_name="EOC System")
    return repo


@pytest.fixture()
def sample_rows():
    return [
        row("T-001", "2026-01-05", "القاهرة", services=[("أسر", 10), ("أطفال", 5)], notes="MN - 001"),
        row("T-002", "2026-01-12", "الجيزة", services=[("أسر", 7)], notes="  MN - 001 "),
        row("T-003", "2026-02-03", "القاهرة", services=[("أطفال", 3), ("أسر", 0)], notes=""),
        row("T-004", "2026-02-10", "الإسكندرية", services=[("مسنون", 4)], notes="MN - 002"),
    ]


@pytest.fixture()
def production_rows():
    rows = [
        row(
            "ROOM-001",
            "2026-01-05",
            "القاهرة",
            volunteers=0,
            non_volunteers=1,
            participants=0,
            services=[("أسر", 0), ("أطفال", None)],
            notes="  EVT  A  ",
        ),
        row("ROOM-002", "2026-01-06", "الجيزة", notes="EVT  A"),
        row("ROOM-003", "2026-01-07", "القاهرة", notes="EVT A"),
        row("ROOM-004", "2026-01-08", "الإسكندرية", notes="EVT\u00a0A"),
        row("ROOM-005", "2026-01-09", "القاهرة", notes="N/A"),
        row("ROOM-006", "2026-01-10", "القاهرة", notes=""),
    ]
    return rows


@pytest.fixture()
def seeded(repository, sample_rows):
    outcome = SyncService(repository).run(DictSource(HEADERS, sample_rows), trigger="test")
    assert outcome.ok, outcome.message
    return outcome


def make_engine(adapter, repository, settings, *, interpreter=None) -> IntelligenceEngine:
    registry = build_registry(repository)
    if interpreter is None:
        interpreter = DeterministicInterpreter(
            registry=registry,
            values=DistinctValueProvider(
                adapter=adapter, registry=registry, repository=repository
            ),
            timezone=settings.timezone,
            repository=repository,
        )
    return IntelligenceEngine(
        adapter=adapter,
        registry=registry,
        repository=repository,
        settings=settings,
        interpreter=interpreter,
        drilldown_columns={
            "tasks": list(m.TASK_FLAT_COLUMNS),
            "services": list(m.SERVICE_FLAT_COLUMNS),
        },
        adapter_status=AdapterStatus(adapter, kind="sqlite", degraded=False),
        kpi_order=m.DASHBOARD_KPIS,
        chart_specs=m.DASHBOARD_CHARTS,
        installation_id="eoc",
    )


@pytest.fixture()
def engine(adapter, repository, settings, seeded):
    return make_engine(adapter, repository, settings)
