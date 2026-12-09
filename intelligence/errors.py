"""Typed errors.

Errors are separated from statuses: a status is a legitimate answer shape, an
error means the engine could not produce an answer at all. The router maps these
to HTTP codes, and never leaks driver messages or SQL to clients.
"""

from __future__ import annotations


class IntelligenceError(Exception):
    """Base class. ``code`` is safe to return to clients."""

    code = "INTELLIGENCE_ERROR"
    http_status = 400

    def __init__(self, message: str = "", *, detail: str | None = None):
        super().__init__(message or self.code)
        self.message = message or self.code
        # ``detail`` is for server logs only.
        self.detail = detail

    def to_public(self) -> dict:
        return {"code": self.code, "message": self.message}


class ConfigurationError(IntelligenceError):
    code = "CONFIGURATION_ERROR"
    http_status = 500


class AuthorizationError(IntelligenceError):
    code = "FORBIDDEN"
    http_status = 403


class NotFoundError(IntelligenceError):
    code = "NOT_FOUND"
    http_status = 404


class PlanValidationError(IntelligenceError):
    """A structured plan referenced something not in the approved registry."""

    code = "INVALID_PLAN"
    http_status = 422


class UnsafeIdentifierError(IntelligenceError):
    """An identifier failed the allowlist. Never recovered from, always raised."""

    code = "UNSAFE_IDENTIFIER"
    http_status = 400


class QueryTimeoutError(IntelligenceError):
    code = "QUERY_TIMEOUT"
    http_status = 504


class SchemaMigrationError(IntelligenceError):
    """The namespace schema could not be created or upgraded.

    Raised instead of recording a version the database does not actually have.
    """

    code = "SCHEMA_MIGRATION_FAILED"
    http_status = 500


class SourceError(IntelligenceError):
    code = "SOURCE_ERROR"
    http_status = 502


class SyncError(IntelligenceError):
    """A synchronization run failed and nothing was published."""

    code = "SYNC_FAILED"
    http_status = 502
