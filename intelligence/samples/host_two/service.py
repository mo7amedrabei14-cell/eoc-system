"""Wiring for the second host: adapter → repository → registry → engine."""

from __future__ import annotations

import os
import threading

from intelligence.adapters.postgres_adapter import PostgresAdapter
from intelligence.engine import IntelligenceEngine
from intelligence.nlu import DeterministicInterpreter, DistinctValueProvider
from intelligence.registry import MetadataRegistry
from intelligence.samples.host_two import mapping as m
from intelligence.samples.host_two import schema
from intelligence.samples.host_two.host import OpsHostAdapter
from intelligence.samples.host_two.repository import HostTwoRepository
from intelligence.settings import EngineSettings

_lock = threading.RLock()
_service: "HostTwoService | None" = None


class HostTwoService:
    """A complete deployment of the core engine for a different host."""

    def __init__(self, *, dsn: str | None = None, namespace: str | None = None, settings=None):
        dsn = dsn or os.getenv("HOST2_DSN") or os.getenv("DATABASE_URL") or ""
        self.namespace = namespace or m.NAMESPACE
        self.settings = settings or EngineSettings()
        self.host = OpsHostAdapter()
        self.adapter = PostgresAdapter(dsn=dsn, namespace=self.namespace)
        self.repository = HostTwoRepository(self.adapter, namespace=self.namespace)
        self.repository.ensure_schema()
        # No model in this host either: the deterministic interpreter reads the
        # host's own registry, so the same engine serves a second deployment.
        self.registry = self._build_registry()
        self.interpreter = DeterministicInterpreter(
            registry=self.registry,
            values=DistinctValueProvider(
                adapter=self.adapter,
                registry=self.registry,
                repository=self.repository,
                namespace=self.namespace,
            ),
            timezone=self.settings.timezone,
            repository=self.repository,
        )
        self.engine = IntelligenceEngine(
            adapter=self.adapter,
            registry=self.registry,
            repository=self.repository,
            settings=self.settings,
            interpreter=self.interpreter,
            drilldown_columns={
                "engagements": ["district", "activity", "attendees", "partner", "date"],
                "contributions": ["district", "item", "units", "date"],
                "partners": ["partner", "region"],
            },
            kpi_order=m.DASHBOARD_KPIS,
            chart_specs=m.DASHBOARD_CHARTS,
            installation_id=m.INSTALLATION_ID,
        )

    # ── metadata ──
    def _build_registry(self) -> MetadataRegistry:
        return MetadataRegistry(
            datasets=list(m.DATASETS),
            dimensions=list(m.DIMENSIONS),
            metrics=list(m.METRICS),
            terminology=dict(m.TERMINOLOGY),
            hints=dict(m.SYNONYM_HINTS),
            dimension_hints=dict(m.DIMENSION_HINTS),
            filter_aliases={k: dict(v) for k, v in m.FILTER_ALIASES.items()},
            # Strategy A gate: only objects the Director approved are readable.
            live_approved=self.repository.approved_object_names(),
        )

    def refresh_registry(self) -> None:
        self.registry = self._build_registry()
        self.engine.registry = self.registry
        self.engine.analytics.registry = self.registry
        self.engine.analytics.builder.registry = self.registry

    # ── provisioning ──
    def seed_operational(self) -> dict:
        return schema.seed_operational(self.adapter)

    def approve(self, objects: list[dict], *, approved_by: str = "director") -> int:
        count = self.repository.replace_approved_objects(objects, approved_by=approved_by)
        self.refresh_registry()
        return count

    def approve_live_tables(self) -> int:
        """Approve exactly the objects this host's mapping reads live."""
        objects = []
        for dataset in m.DATASETS:
            schema_name, _, name = dataset.table.partition(".")
            kind = "view" if name == "partner_directory" else "table"
            objects.append({"schema": schema_name, "name": name, "kind": kind})
        return self.approve(objects)

    def close(self) -> None:
        try:
            self.adapter.close()
        except Exception:  # noqa: BLE001
            pass


def get_service() -> HostTwoService:
    global _service
    with _lock:
        if _service is None:
            _service = HostTwoService()
        return _service
