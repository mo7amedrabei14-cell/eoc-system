# 1. Architecture, core engine and adapter contracts

## 1.1 Layers

```
┌───────────────────────────────────────────────────────────────┐
│ Host UI (EOC: frontend/src/intelligence/*)                    │
│   dashboard · bot · owner settings                            │
└───────────────▲───────────────────────────────────────────────┘
                │ HTTP  /api/intelligence/*   (FastAPI router)
┌───────────────┴───────────────────────────────────────────────┐
│ Host integration (intelligence/eoc/)                          │
│   router · host adapter · mapping · transform · sync · repo    │
└───────────────▲───────────────────────────────────────────────┘
                │ Python contracts (Protocol) — no host imports
┌───────────────┴───────────────────────────────────────────────┐
│ Core engine (intelligence/*.py)                                │
│   registry → querybuilder → analytics → engine                 │
│   nlu (deterministic interpretation) · models · status · secrets│
└───────────────▲───────────────────────────────────────────────┘
                │ DatabaseAdapter / DataSourceAdapter
┌───────────────┴───────────────────────────────────────────────┐
│ Adapters (intelligence/adapters/)                              │
│   postgres · sqlite · google sheets · file source              │
└───────────────────────────────────────────────────────────────┘
```

The dependency rule is one-way. `intelligence/registry.py`,
`querybuilder.py`, `analytics.py`, `engine.py`, `models.py` and `status.py`
import **nothing** from `intelligence/eoc/`. Verified by inspection and by the
second-host test, which reuses them with an entirely different mapping.

## 1.2 Core engine responsibilities

| Concern | Module |
|---|---|
| Structured plan shape | `models.QueryPlan` |
| Validation against approved metadata | `registry.MetadataRegistry.validate_plan` |
| Parameterized SQL construction | `querybuilder.SafeSQLBuilder` |
| Execution, verification, provenance | `analytics.AnalyticsEngine` |
| Orchestration, dashboard, bot, drill-down | `engine.IntelligenceEngine` |
| Question understanding | `nlu.*` — deterministic, offline, no external service |
| Status vocabulary | `status.Status` |

### The answer pipeline

```
question
  → sanitize (length, injection patterns; text remains data)
  → interpret → QueryPlan (metric ids, dimension ids, filters, window)
  → validate  → unknown metric ⇒ UNSUPPORTED_METRIC (no execution)
               unknown dimension/filter ⇒ AMBIGUOUS_REQUEST (no execution)
  → build SQL (allowlisted identifiers, bound parameters, one snapshot)
  → execute   (timeouts, row caps)
  → verify    (independent recomputation of additive metrics)
  → provenance (snapshot id, SQL fingerprint, rows returned, timings, checks)
  → status    (SUCCESS / NO_DATA / STALE_DATA / DATA_CONFLICT / …)
```

## 1.3 Adapter contract — database

`intelligence/contracts.py: DatabaseAdapter`

| Member | Meaning |
|---|---|
| `dialect` | `postgresql` / `sqlite` |
| `query(sql, params, timeout_ms)` | read-only SELECT returning rows |
| `execute` / `executemany` | writes to the intelligence namespace |
| `script(statements)` | idempotent DDL |
| `list_schemas()` / `list_tables(schema)` | discovery |
| `list_foreign_keys(schema)` | relationship candidates |
| `quote(id)` | identifier quoting for the dialect |
| `table_ref("schema.table")` | dialect-correct qualified name |
| `table_exists(schema, table)` | existence check |
| `transaction()` | context manager |
| `types()` | DDL type mapping incl. `auto_pk` |

Implementations: `adapters/postgres_adapter.py`, `adapters/sqlite_adapter.py`.

**PostgreSQL** is the primary engine: the namespace is created as a schema in the
host's existing database (`CREATE SCHEMA IF NOT EXISTS intelligence`), statement
timeouts via `SET LOCAL statement_timeout`, discovery through
`information_schema`, PK/FK detection included.

**SQLite** exists for two reasons: local verification without any service, and as
the reported fallback when the host database is unreachable. It implements the
whole contract (including FK discovery and interruptible timeouts) so the same
code path is exercised.

### Dataset modes (Strategy B vs Strategy A)

Every `Dataset` carries `mode` (`snapshot` by default, or `live`) and, for live
datasets, no `snapshot_column`. The builder adds `WHERE snapshot_id = :sid` only
for snapshot datasets; live statements run through `query_readonly`
(`BEGIN READ ONLY` on PostgreSQL, `PRAGMA query_only` on SQLite).

| Mode | Read from | Provenance |
|---|---|---|
| `snapshot` | `intelligence.fact_*` filtered by the published snapshot | snapshot id, publish time, age |
| `live` | the approved operational table/view, current rows | `source_mode: "live"`, `live_tables`, consistency note |

A live dataset is usable only when its object is listed in
`intelligence.approved_objects` (passed to the registry as `live_approved`).
Mixing modes inside one figure returns `DATA_CONFLICT`.

## 1.4 Adapter contract — host

`contracts.HostAdapter` normalizes identity into a `Principal` with a stable
capability vocabulary:

| Capability | Grants |
|---|---|
| `intelligence.analyze` | dashboard, bot, drill-down, catalog |
| `intelligence.configure` | source, tabs, mappings, metrics |
| `intelligence.sync` | manual/emergency refresh |
| `intelligence.audit` | data quality, audit log |

`eoc/host.py` maps the **existing** EOC roles:

| EOC role | Capabilities |
|---|---|
| `OWNER` / `المالك` / global admin | all |
| `MANAGER`, `SUPERVISOR`, `ADMIN`, `JOKER` (and Arabic equivalents) | analyze only |
| youth roles | none |
| anything else | none (fail closed) |

No new roles and no changes to existing authorization behaviour.

## 1.5 Adapter contract — data source

`contracts.DataSourceAdapter`: `describe()`, `list_tabs()`, `fetch(tab)`.

- `adapters/sheets.py` — Google Sheets REST v4, `readonly` scope, refresh-token
  or API-key auth, `UNFORMATTED_VALUE` + serial dates so parsing is explicit.
- `adapters/file_source.py` — CSV/XLSX, same contract (offline verification).

## 1.6 Interpreter contract — deterministic NLU

The interpreter is the **only** question-understanding path. It implements
`interpret(question, catalog, history) -> (plan_v1, key, error)` and
`diagnostics()`, and it has no provider list, no API key and no network code.

The pipeline, in order:

```
normalize → tokens → lexicon/grammar → metrics & dimensions
          → entities (approved values only) → temporal (Africa/Cairo)
          → ranking/filters/exclusions → canonical plan → safety validation
          → context/follow-up merge → canonical plan (v1)
```

Question understanding therefore cannot be degraded by an outage, and it cannot
silently fall back to a different engine. `tests/test_nlu_offline.py` enforces
this: it scans the imports of every `intelligence.nlu` module against a denylist
of provider/HTTP packages, and asserts the diagnostics report zero external
requests.

Explanation text is derived from the validated answer object (metrics, filters,
window, snapshot), never narrated by a model.

## 1.7 Schema discovery

`GET /api/intelligence/owner/discovery` lists schemas, tables/views, columns,
types, nullability, primary keys and foreign keys using the adapter. It is
**informational only**:

- discovery never grants access,
- approvals are stored separately (`intelligence.approved_objects`),
- approval records who approved what and when.

Discovered **source columns** follow the same rule (`intelligence.source_fields`,
schema v4). Publication only *discovers*: a new column lands as `pending` and is
invisible to analysis until an Owner approves it with a semantic role and, for
numbers, an explicit aggregation. `replace_source_fields()` reconciles instead of
delete-and-insert, so Owner decisions survive every refresh; a material change to
a field reopens it as `needs_review`. See §5 of
`IMPLEMENTATION_PROGRESS.md` for the lifecycle.

## 1.8 Mapping

Logical → physical mapping lives in a `Dataset`:

```python
Dataset(
    id="missions",
    table="ops.host2_missions",
    key_column="mission_id",
    columns={"branch": "office_code", "participants": "beneficiary_count", ...},
)
```

Consequences:

- EOC maps `branch` → `branch`; the second host maps `branch` → `office_code`.
- Query building resolves every canonical name through the dataset, so a mapping
  change never requires a core change.
- A column outside the approved set raises `UnsafeIdentifierError`.

Relationships are explicit (`Relationship`), with cardinality, join type,
validation state and a business explanation. Nothing is inferred from similar
names; ambiguous joins are rejected rather than guessed.

## 1.9 Metric configuration

Metrics are declared in host mapping modules (`eoc/mapping.py`,
`samples/second_host.py`) with an allowed aggregation (`COUNT`,
`COUNT_DISTINCT`, `SUM`, `AVG`, `MIN`, `MAX`), a dataset, a column, a unit and a
description.

The Owner can enable/disable a metric from the settings page
(`POST /owner/metrics/{id}`); the registry is rebuilt from mapping + overrides.
Free-form expressions are deliberately **not** offered: an editable expression
field is indistinguishable from an injection surface.

## 1.10 Dashboard contract

Fixed, not a builder. Five KPIs in a fixed order
(`tasks_count`, `participants_total`, `volunteers_total`,
`non_volunteers_total`, `service_counts_total`) and two charts
(tasks by branch, service counts by category).

Cross-filtering is resolved **per dataset** with aliases
(`FILTER_ALIASES`): a `branch` filter reaches the services dataset as
`service_branch`. Each KPI reports which filters shaped it, so a figure is never
silently filtered by something unrelated.

## 1.11 Statuses

`SUCCESS`, `NO_DATA`, `INSUFFICIENT_DATA`, `STALE_DATA`, `AMBIGUOUS_REQUEST`,
`DATA_CONFLICT`, `UNSUPPORTED_METRIC`, `SOURCE_UNAVAILABLE`.

Only `SUCCESS`, `STALE_DATA` and `DATA_CONFLICT` carry usable numbers; the rest
are presented as limitations with wording supplied by the backend
(`status.STATUS_COPY`, Arabic + English).
