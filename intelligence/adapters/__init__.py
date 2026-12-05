"""Database adapters.

Adapters are the only place that knows a concrete SQL dialect. The core talks to
the ``DatabaseAdapter`` protocol, so a new engine is a new module.
"""

from __future__ import annotations

import logging

from intelligence.adapters.postgres_adapter import PostgresAdapter
from intelligence.adapters.sqlite_adapter import SQLiteAdapter
from intelligence.errors import ConfigurationError

log = logging.getLogger(__name__)

__all__ = ["PostgresAdapter", "SQLiteAdapter", "create_adapter", "AdapterStatus"]


class AdapterStatus:
    """Outcome of adapter selection, exposed to the Owner settings page."""

    def __init__(self, adapter, *, kind: str, degraded: bool, reason: str = ""):
        self.adapter = adapter
        self.kind = kind
        self.degraded = degraded
        self.reason = reason

    def to_public(self) -> dict:
        return {
            "engine": self.kind,
            "degraded": self.degraded,
            "reason": self.reason,
            "namespace": getattr(self.adapter, "namespace", "intelligence"),
        }


def create_adapter(settings, *, prefer: str | None = None) -> AdapterStatus:
    """Choose the intelligence database adapter.

    Order:
      1. The host database (PostgreSQL) when it answers — the namespace lives in
         the existing database, as required.
      2. A local SQLite namespace as an explicit, reported fallback so the module
         still runs when the host database is unreachable (offline/local demo).

    The fallback is never silent: ``degraded`` and ``reason`` are surfaced in the
    API and the Owner settings page.
    """
    prefer = (prefer or "").strip().lower()

    if prefer in ("sqlite",):
        return AdapterStatus(
            SQLiteAdapter(settings.fallback_sqlite_path, namespace=settings.namespace),
            kind="sqlite",
            degraded=True,
            reason="configured_explicitly",
        )

    try:
        adapter = PostgresAdapter(namespace=settings.namespace)
        adapter.ping()
        return AdapterStatus(adapter, kind="postgresql", degraded=False)
    except Exception as exc:  # noqa: BLE001 - any failure means "not usable now"
        reason = _short_reason(exc)
        log.warning("intelligence: host database unavailable (%s)", reason)
        if not settings.allow_sqlite_fallback:
            raise ConfigurationError(
                "Host database is unreachable and the local fallback is disabled.",
                detail=reason,
            ) from exc
        return AdapterStatus(
            SQLiteAdapter(settings.fallback_sqlite_path, namespace=settings.namespace),
            kind="sqlite",
            degraded=True,
            reason=reason,
        )


def _short_reason(exc: Exception) -> str:
    """Keep driver text out of API responses; classification only."""
    text = str(exc).lower()
    if "resolve host" in text or "getaddrinfo" in text or "name or service not known" in text:
        return "host_unresolved"
    if "connection refused" in text or "could not connect" in text:
        return "connection_refused"
    if "timeout" in text or "timed out" in text:
        return "connection_timeout"
    if "password" in text or "authentication" in text:
        return "authentication_failed"
    if "permission" in text or "denied" in text:
        return "permission_denied"
    return "host_unavailable"
