"""Process wiring.

One lazily-built service per process holds the adapter, repository, registry and
engine. Construction is deferred so importing the module never opens a database
connection (important for serverless cold starts and for tests).
"""

from __future__ import annotations

import threading

from intelligence.adapters import create_adapter
from intelligence.adapters.file_source import FileSourceAdapter
from intelligence.adapters.sheets import GoogleSheetsAdapter
from intelligence.engine import IntelligenceEngine
from intelligence.errors import ConfigurationError
from intelligence.eoc import mapping as m
from intelligence.eoc.host import EOCHostAdapter
from intelligence.eoc.registry_factory import build_registry
from intelligence.eoc.repository import Repository
from intelligence.eoc.sync import SyncOutcome, SyncService
from intelligence.nlu import DeterministicInterpreter, DistinctValueProvider
from intelligence.secrets import decrypt_secret
from intelligence.settings import get_settings

_lock = threading.RLock()
_service: "IntelligenceService | None" = None


class IntelligenceService:
    def __init__(self, *, adapter_preference: str | None = None):
        self.settings = get_settings(refresh=True)
        self.host = EOCHostAdapter()
        self.adapter_status = create_adapter(self.settings, prefer=adapter_preference)
        self.adapter = self.adapter_status.adapter
        self.repository = Repository(
            self.adapter, namespace=self.settings.namespace, installation_id="eoc"
        )
        self.schema_version = self.repository.ensure_schema()
        self.repository.register_installation(
            host_key=self.host.key,
            display_name="EOC System",
            settings={"namespace": self.settings.namespace, "timezone": self.settings.timezone},
        )
        self.sync_service = SyncService(self.repository)
        # The analyzer is deterministic: it is built together with the registry
        # it reads, so its semantic catalog always matches the approved metadata.
        self.interpreter = None
        self._engine: IntelligenceEngine | None = None

    # ── engine ──
    @property
    def engine(self) -> IntelligenceEngine:
        if self._engine is None:
            self._engine = self._build_engine()
        return self._engine

    def _build_engine(self) -> IntelligenceEngine:
        registry = build_registry(self.repository)
        values = DistinctValueProvider(
            adapter=self.adapter,
            registry=registry,
            repository=self.repository,
            namespace=self.settings.namespace,
        )
        self.interpreter = DeterministicInterpreter(
            registry=registry,
            values=values,
            timezone=self.settings.timezone,
            repository=self.repository,
        )
        return IntelligenceEngine(
            adapter=self.adapter,
            registry=registry,
            repository=self.repository,
            settings=self.settings,
            interpreter=self.interpreter,
            drilldown_columns={
                "tasks": list(m.TASK_FLAT_COLUMNS),
                "services": list(m.SERVICE_FLAT_COLUMNS),
            },
            adapter_status=self.adapter_status,
            kpi_order=m.DASHBOARD_KPIS,
            chart_specs=m.DASHBOARD_CHARTS,
            installation_id="eoc",
        )

    def refresh_registry(self) -> None:
        self._engine = self._build_engine()

    # ── source ──
    def source_adapter(self, *, kind: str | None = None, spreadsheet_id: str | None = None):
        """Build the configured source adapter.

        ``spreadsheet_id`` inspects a candidate spreadsheet with the already
        connected credentials (owner picker: read tabs before saving). It never
        changes the stored source.
        """
        source = self.repository.get_source(kind)
        if not source or not source.get("is_active"):
            raise ConfigurationError(
                "لا يوجد مصدر بيانات مُفعّل. يحتاج المالك إلى توصيل المصدر أولًا."
            )
        config = dict(source.get("config") or {})
        if spreadsheet_id:
            config["spreadsheet_id"] = spreadsheet_id
        kind = source["kind"]

        if kind == "google_sheets":
            refresh_token = None
            if source.get("secret_blob"):
                try:
                    refresh_token = decrypt_secret(source["secret_blob"])
                except ConfigurationError:
                    # Stored but unreadable (key rotated/lost): report, don't guess.
                    raise ConfigurationError(
                        "التوكن المشفّر لمصدر Google غير قابل للقراءة بالمفتاح الحالي."
                    )
            api_key = config.get("api_key") or ""
            return GoogleSheetsAdapter(
                spreadsheet_id=config.get("spreadsheet_id") or "",
                tab=config.get("tab") or "",
                refresh_token=refresh_token,
                api_key=api_key or None,
                timeout_s=self.settings.source_http_timeout_s,
            )

        if kind == "file":
            return FileSourceAdapter(path=config.get("path") or "", tab=config.get("tab") or "")

        raise ConfigurationError(f"Unknown source kind '{kind}'.")

    def sync(self, *, trigger: str = "manual", tab: str = "", owner: str = "") -> SyncOutcome:
        source = self.source_adapter()
        source_config = self.repository.get_source() or {}
        config = source_config.get("config") or {}
        target_tab = tab or config.get("tab") or ""
        required = config.get("required_tabs") or ([target_tab] if target_tab else [])
        return self.sync_service.run(
            source, trigger=trigger, tab=target_tab, required_tabs=required, owner=owner
        )

    # ── OAuth helper ──
    def oauth_redirect_uri(self) -> str:
        return self.settings.google_redirect_uri


def get_service() -> IntelligenceService:
    global _service
    with _lock:
        if _service is None:
            _service = IntelligenceService()
        return _service


def reset_service(adapter_preference: str | None = None) -> IntelligenceService:
    """Rebuild the service (used by tests and after configuration changes)."""
    global _service
    with _lock:
        if _service is not None:
            try:
                _service.adapter.close()
            except Exception:  # noqa: BLE001
                pass
        _service = None
        _service = IntelligenceService(adapter_preference=adapter_preference)
        return _service
