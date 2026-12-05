"""Configuration for the intelligence engine.

Nothing here knows about EOC. A host application supplies a namespace, a
database adapter and a tenant name; everything else is optional behaviour
tuning. Secrets are read from the environment and never logged.

Every env-derived default is a ``default_factory`` so constructing a fresh
``EngineSettings`` (after changing env, or in tests) sees current values instead
of the values that happened to exist when the module was imported.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name) or default)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name) or default)
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    value = _env(name).lower()
    if not value:
        return default
    return value in ("1", "true", "yes", "on")


def _default_sqlite_path() -> str:
    return _env(
        "INTELLIGENCE_SQLITE_PATH",
        str(Path(__file__).resolve().parent.parent / "intelligence_data" / "intelligence.db"),
    )


def _llm_provider() -> str:
    return _env("INTELLIGENCE_LLM_PROVIDER") or _env("AI_PROVIDER")


def groq_api_key() -> str:
    """The key that may be used for Groq-backed capabilities (LLM and voice).

    ``GROQ_API_KEY`` always wins. ``INTELLIGENCE_LLM_API_KEY`` is a *shared*
    key name: when no provider is configured it is used for Gemini, so it must
    only be treated as a Groq credential when the installation explicitly
    selects Groq (for the LLM or for voice transcription). Keeping this rule in
    one place is what makes the voice status and the voice client agree.
    """
    explicit = _env("GROQ_API_KEY")
    if explicit:
        return explicit
    provider = (_llm_provider() or "").strip().lower()
    voice_provider = _env("INTELLIGENCE_VOICE_TRANSCRIPTION_PROVIDER").strip().lower()
    if provider == "groq" or voice_provider == "groq":
        return _env("INTELLIGENCE_LLM_API_KEY")
    return ""


def _llm_model() -> str:
    explicit = _env("INTELLIGENCE_LLM_MODEL")
    if explicit:
        return explicit

    provider = _llm_provider().lower()
    if provider == "groq":
        return _env("GROQ_MODEL", "openai/gpt-oss-20b")
    if provider == "anthropic" or (
        provider in ("", "auto")
        and not (_env("GEMINI_API_KEY") or _env("INTELLIGENCE_LLM_API_KEY"))
    ):
        return _env("CLAUDE_MODEL")
    if provider in ("", "auto", "gemini"):
        return _env("GEMINI_MODEL")
    return ""


@dataclass
class EngineSettings:
    """Runtime limits. Defaults are conservative for shared/on-prem hosts."""

    namespace: str = field(default_factory=lambda: _env("INTELLIGENCE_NAMESPACE", "intelligence"))
    query_timeout_ms: int = field(default_factory=lambda: _env_int("INTELLIGENCE_QUERY_TIMEOUT_MS", 8000))
    max_rows: int = field(default_factory=lambda: _env_int("INTELLIGENCE_MAX_ROWS", 500))
    max_metrics_per_plan: int = field(default_factory=lambda: _env_int("INTELLIGENCE_MAX_METRICS", 8))
    max_filters_per_plan: int = field(default_factory=lambda: _env_int("INTELLIGENCE_MAX_FILTERS", 12))
    stale_after_hours: float = field(default_factory=lambda: _env_float("INTELLIGENCE_STALE_AFTER_HOURS", 30.0))
    timezone: str = field(default_factory=lambda: _env("INTELLIGENCE_TIMEZONE", "Africa/Cairo"))
    rate_limit_per_minute: int = field(default_factory=lambda: _env_int("INTELLIGENCE_RATE_LIMIT_PER_MINUTE", 40))
    # Question text is untrusted data; this bound keeps prompts predictable.
    max_question_chars: int = field(default_factory=lambda: _env_int("INTELLIGENCE_MAX_QUESTION_CHARS", 600))
    max_history_turns: int = field(default_factory=lambda: _env_int("INTELLIGENCE_MAX_HISTORY_TURNS", 6))

    # ── interactive performance ──
    # A chart click re-runs the composed dashboard. A short TTL absorbs repeated
    # clicks on the same filter without ever serving data across a snapshot or
    # schema change (both are part of the cache key).
    # A cached payload is a pure function of an immutable snapshot (the key
    # includes the snapshot id and the catalog version), so the TTL is only a
    # safety net against a missed invalidation, not a freshness clock.
    dashboard_cache_ttl_s: float = field(
        default_factory=lambda: _env_float("INTELLIGENCE_DASHBOARD_CACHE_TTL_S", 120.0)
    )
    # Pointer lookup is one round trip; caching it for a moment removes it from
    # the cost of a filtered click without hiding a new snapshot.
    snapshot_lookup_ttl_s: float = field(
        default_factory=lambda: _env_float("INTELLIGENCE_SNAPSHOT_LOOKUP_TTL_S", 2.0)
    )
    dashboard_cache_max_entries: int = field(
        default_factory=lambda: _env_int("INTELLIGENCE_DASHBOARD_CACHE_ENTRIES", 128)
    )

    # ── voice transcription ──
    # "groq" uses the already-configured Groq account (audio is sent only for
    # the duration of one transcription request and never stored). "disabled"
    # keeps audio on the device only, and the UI then reports that voice input is
    # unavailable instead of pretending it worked.
    voice_transcription_provider: str = field(
        default_factory=lambda: (
            _env("INTELLIGENCE_VOICE_TRANSCRIPTION_PROVIDER")
            or ("groq" if groq_api_key() else "disabled")
        ).lower()
    )
    voice_transcription_model: str = field(
        default_factory=lambda: _env(
            "INTELLIGENCE_VOICE_TRANSCRIPTION_MODEL", "whisper-large-v3"
        )
    )
    voice_max_audio_bytes: int = field(
        default_factory=lambda: _env_int("INTELLIGENCE_VOICE_MAX_BYTES", 8 * 1024 * 1024)
    )

    # ── LLM ──
    llm_provider: str = field(default_factory=_llm_provider)
    llm_model: str = field(default_factory=_llm_model)
    llm_timeout_s: float = field(default_factory=lambda: _env_float("INTELLIGENCE_LLM_TIMEOUT_S", 20.0))

    # ── source scheduling ──
    sync_hour_local: int = field(default_factory=lambda: _env_int("INTELLIGENCE_SYNC_HOUR", 8))
    scheduler_secret: str = field(default_factory=lambda: _env("INTELLIGENCE_SCHEDULER_SECRET", ""))

    # ── local fallback storage ──
    # Used only when the host database is unreachable, so the module can still be
    # demonstrated and tested offline. Never used when the host DB answers.
    fallback_sqlite_path: str = field(default_factory=_default_sqlite_path)
    allow_sqlite_fallback: bool = field(default_factory=lambda: _env_bool("INTELLIGENCE_ALLOW_SQLITE_FALLBACK", True))

    # ── source adapter selection ──
    google_client_id: str = field(default_factory=lambda: _env("GOOGLE_CLIENT_ID"))
    google_client_secret: str = field(default_factory=lambda: _env("GOOGLE_CLIENT_SECRET"))
    google_redirect_uri: str = field(default_factory=lambda: _env("GOOGLE_REDIRECT_URI"))
    encryption_key: str = field(default_factory=lambda: _env("INTELLIGENCE_ENCRYPTION_KEY"))
    # Decrypt-only key used during rotation: new secrets always use the current
    # key, while secrets written with the previous one keep working until
    # reconnected. Leave empty when not rotating.
    encryption_key_previous: str = field(default_factory=lambda: _env("INTELLIGENCE_ENCRYPTION_KEY_PREVIOUS"))

    extra: dict = field(default_factory=dict)

    def google_oauth_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret and self.google_redirect_uri)

    def secret_store_configured(self) -> bool:
        return bool(self.encryption_key)

    def to_public(self) -> dict:
        """Configuration summary for the Owner settings page — no secrets."""
        return {
            "namespace": self.namespace,
            "timezone": self.timezone,
            "stale_after_hours": self.stale_after_hours,
            "max_rows": self.max_rows,
            "query_timeout_ms": self.query_timeout_ms,
            "llm_provider": self.llm_provider or "auto",
            "llm_model": self.llm_model or "auto",
            "sync_hour_local": self.sync_hour_local,
            "google_oauth_configured": self.google_oauth_configured(),
            "secret_store_configured": self.secret_store_configured(),
            "encryption_key_fingerprint": _fingerprint(self.encryption_key),
            "encryption_key_rotation_pending": bool(self.encryption_key_previous),
            "scheduler_configured": bool(self.scheduler_secret),
            "sqlite_fallback_allowed": self.allow_sqlite_fallback,
            "voice_transcription": self.voice_transcription_status(),
        }

    def voice_transcription_status(self) -> dict:
        """Public capability summary. Never includes the provider key."""
        provider = self.voice_transcription_provider or "disabled"
        configured = provider == "groq" and bool(groq_api_key())
        return {
            "provider": provider,
            "model": self.voice_transcription_model if configured else "",
            "available": configured,
            "max_bytes": self.voice_max_audio_bytes,
            "transmits_audio_externally": provider == "groq",
            "requires_external_consent": provider == "groq",
        }


def _fingerprint(key_material: str) -> str:
    """Stable, non-reversible key identifier for diagnostics (never the key)."""
    if not key_material:
        return ""
    import hashlib

    return hashlib.sha256(key_material.encode("utf-8")).hexdigest()[:12]


_settings: EngineSettings | None = None


def get_settings(refresh: bool = False) -> EngineSettings:
    """Process-wide settings (pass ``refresh`` to re-read the environment)."""
    global _settings
    if _settings is None or refresh:
        _settings = EngineSettings()
    return _settings
