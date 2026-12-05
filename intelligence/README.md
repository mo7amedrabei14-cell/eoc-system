# Universal Intelligence Engine

A reusable, database-integrated analytics module. It answers natural-language
questions about an existing system's business data, but every number comes from
a deterministic, parameterized query against an approved snapshot — never from a
model's imagination.

The module currently ships with two integrations:

| Integration | Purpose |
|---|---|
| `intelligence/eoc/` | EOC host: Google Sheets source → EOC analytics + dashboard/bot UI |
| `intelligence/samples/second_host.py` | A second host with its own tables, columns and vocabulary (reusability proof) |

## Status at a glance

| Area | State | Evidence |
|---|---|---|
| Core engine (plan → validate → execute → verify → provenance) | Working | `intelligence/tests/test_engine_analytics.py` |
| SQLite adapter (local namespace / offline) | Working | `test_adapters.py`, seeded run |
| PostgreSQL adapter (schema discovery, quoting, timeouts) | Implemented, **not verified against a live server** | `test_adapters.py` (stub driver) |
| EOC sheet transformation (wide→long, dynamic pairs, events) | Working | `test_transform.py` |
| Atomic snapshot sync | Working | `test_sync_repository.py` |
| Google Sheets OAuth source | Implemented, **not verified live** (no OAuth credentials in this environment) | `adapters/sheets.py` |
| Dashboard + bot + owner settings UI | Built, compiles | `npm run build` |
| Second host reusability | Working | `test_reusability.py` |

See [`IMPLEMENTATION_PROGRESS.md`](./IMPLEMENTATION_PROGRESS.md) for the honest,
item-by-item state and the external blockers.

## Quick start (local, no external services)

```bash
# from the repository root
./.venv/Scripts/python.exe -m intelligence.scripts.seed_local
./.venv/Scripts/python.exe -m pytest intelligence/tests -q
```

`seed_local` writes to `intelligence_data/intelligence.db` only — it never
touches the host database.

The API is mounted at `/api/intelligence` by `main.py`. The UI is reachable at
**مركز الذكاء التحليلي / Intelligence Center** in the dashboard sidebar (owner
and supervisors).

## Documentation

| Document | Covers |
|---|---|
| [01-architecture.md](./docs/01-architecture.md) | Product architecture, core engine, all adapter contracts, discovery, mapping, metrics |
| [02-installation.md](./docs/02-installation.md) | Installation, database permissions, migrations, backup/rollback, local development |
| [03-google-and-sync.md](./docs/03-google-and-sync.md) | Google OAuth, synchronization, scheduling, atomic publication |
| [04-security-api.md](./docs/04-security-api.md) | Security model and the full API reference |
| [05-extending.md](./docs/05-extending.md) | Adding a host, adding a database, troubleshooting |

## Non-negotiable design rules (enforced in code)

1. The model never produces SQL, table names or numbers. It produces metric ids.
2. Every identifier is resolved from the approved registry before it reaches SQL.
3. Every value is bound as a parameter.
4. Every analytical query is scoped to exactly one snapshot.
5. A failed sync never replaces a working snapshot.
6. Zero is not the same as "no data": zeros are confirmed by an independent row count.
7. Service counts are never described as unique people.
