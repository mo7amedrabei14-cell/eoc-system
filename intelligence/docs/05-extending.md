# 5. Extending the engine

The core is host-independent. Extending means adding a module, not editing
`registry`, `querybuilder`, `analytics` or `engine`.

## 5.1 Adding a new host

1. **Mapping** (`intelligence/<host>/mapping.py`): define `Dataset`s (logical →
   physical tables/columns), `DimensionDef`s, `MetricDef`s, `Relationship`s,
   `TERMINOLOGY`, Arabic/English `HINTS`, `DIMENSION_HINTS`, `FILTER_ALIASES`,
   plus the dashboard KPI order and chart specs.
2. **Host adapter** (`intelligence/<host>/host.py`): map the host's roles onto
   capabilities (`intelligence.analyze|configure|sync|audit`). Fail closed for
   unknown roles.
3. **Router** (`intelligence/<host>/router.py`): reuse the same endpoints; the
   EOC router is a copyable reference.
4. **UI**: any client can talk to the API; the EOC frontend is one
   implementation.

Worked example: `intelligence/samples/second_host.py` (different tables,
columns and vocabulary) — exercised by `intelligence/tests/test_reusability.py`.

## 5.2 Adding a new database engine

1. Implement `contracts.DatabaseAdapter`. Do not skip discovery: a connection is
   not support.
2. Provide the DDL mapping (`types()` with `auto_pk`) and `table_ref` so the
   namespace DDL runs unchanged.
3. Use a parameter style the core already emits (`%s`); adapt inside the adapter
   (as the SQLite adapter does) rather than leaking dialect into the core.
4. Add adapter tests with a stub driver (see `test_adapters.py` for PostgreSQL)
   and, where possible, a live-container test.
5. Declare the engine honestly in documentation: "implemented and unit-tested"
   is not the same as "verified against a live server".

Status of the shipped engines:

| Engine | Discovery | Namespace DDL | Query timeout | Live verification |
|---|---|---|---|---|
| PostgreSQL | ✓ information_schema | ✓ schema | ✓ `SET LOCAL` | ✗ (host unreachable here) |
| SQLite | ✓ pragma | ✓ file | ✓ progress handler | ✓ local runs |

## 5.3 Data access strategies

**Strategy B (external source → namespace) — enabled.** EOC's analytical source
is the `Final EOC` sheet; rows are transformed into `fact_tasks` /
`fact_services` inside the intelligence namespace and published atomically.

**Strategy A (read approved operational tables/views directly) — enabled and
verified.** A dataset declares `mode`:

| `Dataset.mode` | SQL behaviour | Provenance |
|---|---|---|
| `snapshot` (default) | `WHERE snapshot_id = :sid` on every table | `source_mode: "snapshot"` + snapshot id/age |
| `live` | reads the operational table/view directly, **no** snapshot predicate | `source_mode: "live"` + `live_tables` + `consistency_note` |

Rules that keep Strategy A honest:

- **Approval gate.** A live dataset is only usable when its fully qualified name
  is present in `intelligence.approved_objects` (the registry receives that list
  as `live_approved`; `MetadataRegistry.live_dataset_allowed` enforces it).
  Enabling the mode in code is not enough — the owner must approve the object.
- **Read-only execution.** Live statements go through
  `DatabaseAdapter.query_readonly`, which opens `BEGIN READ ONLY` on PostgreSQL
  (and `PRAGMA query_only` on SQLite). A write inside a live read fails at the
  server, not in application logic.
- **No mixed modes.** A figure that combines a live dataset with a snapshot
  dataset returns `DATA_CONFLICT` instead of silently joining incomparable
  sources.
- **Provenance is explicit.** Live answers never claim a snapshot id; the
  `live_tables` list and a consistency note are returned with the answer, and
  `provenance.source_mode` distinguishes the two.
- Operational tables are never written to: the module creates only its own
  namespace (`CREATE SCHEMA IF NOT EXISTS intelligence`).

Verified end-to-end against a disposable local PostgreSQL 18 cluster, both for
EOC-shaped data and for the second host (`samples/host_two`, live-only).

**Pattern for a new host:** declare the datasets against the operational
schema, list the approved objects in `intelligence.approved_objects`, and let
the core engine read them. The mapping, plan validation and provenance code is
unchanged — that is what the second-host test proves.

## 5.4 Adding a data source

Implement `DataSourceAdapter` (`describe`, `list_tabs`, `fetch`) returning
`SourcePayload(tab, headers, rows, fetched_at, source_revision)`. The sync
pipeline and transformer then work unchanged.

## 5.5 Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| Dashboard shows `SOURCE_UNAVAILABLE` | no published snapshot | Owner → connect source → sync |
| Banner "مساحة عمل محلية" / `degraded: true` | host database unreachable, SQLite fallback active | fix `DATABASE_URL` / DNS; check `/owner/overview` reason |
| `GOOGLE_NOT_CONFIGURED` | missing OAuth env vars | set the three `GOOGLE_*` values, restart |
| Callback page: "طلب غير صالح" | state expired (>15 min) or secret changed | re-run connect from settings |
| "توكن مشفّر غير قابل للقراءة" | encryption key rotated/lost | reconnect Google (new token) |
| `SYNC_STRUCTURE_INVALID` | headers changed (renamed/duplicated/missing) | inspect `structure` in the sync response; fix the sheet or mapping |
| `SOURCE_TAB_MISSING` | tab renamed | pick the tab from `/owner/tabs` |
| `UNSUPPORTED_METRIC` from the bot | question used a metric not in the catalog | use catalog terminology or enable the metric |
| `AMBIGUOUS_REQUEST` | unknown dimension/filter or vague wording | use the clarification list |
| `NO_DATA` | filters matched no rows (confirmed by row count) | clear filters |
| Numbers look stale | published snapshot older than the threshold | run a sync; status says `STALE_DATA` |
| Conversation 404 | it belongs to another user | expected isolation behaviour |
| `429`/rate-limited | per-minute ask limit | wait a minute |

## 5.6 Test layout

```
intelligence/tests/
  test_transform.py             wide→long, events, duplicates, dates, conflicts
  test_registry_querybuilder.py validation + SQL safety
  test_engine_analytics.py      dashboard, bot, drill-down, provenance, staleness
  test_sync_repository.py       atomic publish, failure retention, isolation
  test_adapters.py              SQLite live + PostgreSQL stub driver
  test_api.py                   auth tiers, isolation, owner gating, ask flow
  test_reusability.py           in-process second host (contract level)
  test_second_host.py           functional second host on real PostgreSQL
  test_hardening.py             rate limit, sync lock, audit, OAuth state, keys
  test_authorization_matrix.py  endpoint × role matrix (owner/manager/supervisor)
```

`test_second_host.py` needs a PostgreSQL DSN defaulting to
`postgresql://postgres@127.0.0.1:55433/eoc_local`; override with
`INTELLIGENCE_TEST_PG_DSN`. Without a reachable server those tests skip instead
of pretending to pass. `scripts/dev_pg.py` starts that disposable cluster.

Run: `./.venv/Scripts/python.exe -m pytest intelligence/tests -q`
