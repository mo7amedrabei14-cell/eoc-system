"""Adapter contracts.

Each contract is a ``typing.Protocol`` with the minimum surface the core needs.
Adapters are injected, never imported by the core, so adding a host, database,
source or model provider is a new module — not a change to the engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Protocol, Sequence, runtime_checkable


# ─────────────────────────────── host ───────────────────────────────
@dataclass(frozen=True)
class Principal:
    """Normalized identity handed to the core.

    The core never sees host role names. A host adapter maps its own roles onto
    these capabilities, which keeps authorization decisions in one vocabulary.
    """

    subject: str
    display_name: str = ""
    tenant: str = "default"
    capabilities: frozenset[str] = field(default_factory=frozenset)
    host_role: str = ""

    def can(self, capability: str) -> bool:
        return capability in self.capabilities

    def to_public(self) -> dict:
        return {
            "subject": self.subject,
            "display_name": self.display_name,
            "tenant": self.tenant,
            "capabilities": sorted(self.capabilities),
            "host_role": self.host_role,
        }


# Capability vocabulary (stable across hosts).
CAP_ANALYZE = "intelligence.analyze"            # dashboard, bot, drilldown
CAP_CONFIGURE = "intelligence.configure"        # owner settings: source, mapping, metrics
CAP_SYNC = "intelligence.sync"                  # emergency refresh
CAP_AUDIT = "intelligence.audit"                # data quality and logs

ALL_CAPABILITIES = (CAP_ANALYZE, CAP_CONFIGURE, CAP_SYNC, CAP_AUDIT)


@runtime_checkable
class HostAdapter(Protocol):
    """Bridges a host application's identity, roles and config."""

    key: str

    def resolve_principal(self, host_context: Any) -> Principal: ...

    def tenant_for(self, host_context: Any) -> str: ...

    def branding(self) -> dict: ...


# ─────────────────────────────── database ───────────────────────────────
@dataclass(frozen=True)
class ColumnMeta:
    name: str
    data_type: str
    nullable: bool = True
    is_primary_key: bool = False
    ordinal: int = 0

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "data_type": self.data_type,
            "nullable": self.nullable,
            "is_primary_key": self.is_primary_key,
            "ordinal": self.ordinal,
        }


@dataclass(frozen=True)
class TableMeta:
    schema: str
    name: str
    kind: str  # table | view
    columns: tuple[ColumnMeta, ...] = ()

    def to_dict(self) -> dict:
        return {
            "schema": self.schema,
            "name": self.name,
            "kind": self.kind,
            "columns": [c.to_dict() for c in self.columns],
        }


@dataclass(frozen=True)
class ForeignKeyMeta:
    constraint: str
    schema: str
    table: str
    column: str
    ref_schema: str
    ref_table: str
    ref_column: str

    def to_dict(self) -> dict:
        return {
            "constraint": self.constraint,
            "source": f"{self.schema}.{self.table}.{self.column}",
            "target": f"{self.ref_schema}.{self.ref_table}.{self.ref_column}",
        }


@runtime_checkable
class DatabaseAdapter(Protocol):
    """A database engine the intelligence namespace and queries can run on.

    Every adapter must support the whole surface or raise ``NotImplementedError``
    from a method that is declared unsupported — never silently pretend.
    """

    dialect: str  # "postgresql" | "sqlite" | ...

    def query(self, sql: str, params: Sequence[Any] | None = None, *, timeout_ms: int | None = None) -> list[tuple]: ...

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> int: ...

    def executemany(self, sql: str, rows: Iterable[Sequence[Any]]) -> int: ...

    def script(self, statements: Sequence[str]) -> None: ...

    def list_schemas(self) -> list[str]: ...

    def list_tables(self, schema: str) -> list[TableMeta]: ...

    def list_foreign_keys(self, schema: str) -> list[ForeignKeyMeta]: ...

    def quote(self, identifier: str) -> str: ...

    def table_exists(self, schema: str, table: str) -> bool: ...

    def json_text(self, column_sql: str, key: str) -> str: ...

    def types(self) -> dict[str, str]: ...

    def transaction(self): ...


# ─────────────────────────────── data source ───────────────────────────────
@dataclass
class SourceTab:
    name: str
    headers: list[str]
    row_count: int

    def to_dict(self) -> dict:
        return {"name": self.name, "headers": self.headers, "row_count": self.row_count}


@dataclass
class SourcePayload:
    """Raw rows from a source, plus the metadata needed to validate them."""

    tab: str
    headers: list[str]
    rows: list[list[Any]]
    fetched_at: str
    source_revision: str = ""

    def to_dict(self) -> dict:
        return {
            "tab": self.tab,
            "headers": self.headers,
            "row_count": len(self.rows),
            "fetched_at": self.fetched_at,
            "source_revision": self.source_revision,
        }


@runtime_checkable
class DataSourceAdapter(Protocol):
    kind: str  # "google_sheets" | "file" | ...

    def describe(self) -> dict: ...

    def list_tabs(self) -> list[SourceTab]: ...

    def fetch(self, tab: str) -> SourcePayload: ...


# ─────────────────────────────── llm ───────────────────────────────
@dataclass
class LLMResult:
    text: str
    raw: dict = field(default_factory=dict)
    model: str = ""
    used: bool = True
    error: str | None = None

    def to_dict(self) -> dict:
        return {"text": self.text, "model": self.model, "used": self.used, "error": self.error}


@runtime_checkable
class LLMProvider(Protocol):
    """Maps language to a plan; providers never receive analytical results."""

    key: str

    def available(self) -> bool: ...

    def interpret(self, question: str, catalog: dict, history: list[dict] | None = None) -> dict: ...
