# 2. Installation, database permissions, migrations, local development

## 2.1 Requirements

- Python 3.11+ (the project venv runs 3.14) with the existing `requirements.txt`
  packages. The module additionally uses `cryptography` (secret encryption) and
  `pytest` (tests). Both are present in this environment; `cryptography` is now
  listed in `requirements.txt`.
- PostgreSQL reachable through `DATABASE_URL` for production use, **or** the
  local SQLite namespace for development/verification.
- Node/Vite for the frontend (already used by EOC).

## 2.2 Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | yes (existing) | host database; the namespace lives here |
| `INTELLIGENCE_NAMESPACE` | no (`intelligence`) | namespace/schema name |
| `INTELLIGENCE_ENCRYPTION_KEY` | yes for Google OAuth | encrypts the stored refresh token |
| `INTELLIGENCE_SCHEDULER_SECRET` | yes for automation | authenticates the cron endpoint + signs OAuth state |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` / `GOOGLE_REDIRECT_URI` | yes for Sheets | read-only OAuth |
| `INTELLIGENCE_LLM_PROVIDER` | no | `gemini` \| `anthropic` \| `none` \| empty (auto) |
| `INTELLIGENCE_LLM_MODEL` | no | model id |
| `INTELLIGENCE_LLM_API_KEY` | no | alternative to `GEMINI_API_KEY` |
| `INTELLIGENCE_QUERY_TIMEOUT_MS` | no (8000) | per-query timeout |
| `INTELLIGENCE_MAX_ROWS` | no (500) | row cap |
| `INTELLIGENCE_STALE_AFTER_HOURS` | no (30) | staleness threshold |
| `INTELLIGENCE_TIMEZONE` | no (`Africa/Cairo`) | display/scheduling timezone |
| `INTELLIGENCE_SQLITE_PATH` | no | local namespace file |
| `INTELLIGENCE_ALLOW_SQLITE_FALLBACK` | no (`1`) | permit the local fallback |

The spreadsheet id and tab are **not** environment variables: they are source
configuration stored in the namespace (spec requirement).

## 2.3 Installing the namespace

The router/service performs an idempotent, additive bootstrap on first use
(`intelligence/eoc/schema.py`). To install deliberately:

```bash
./.venv/Scripts/python.exe -c "from intelligence.service import IntelligenceService as S; S()"
```

This creates (in PostgreSQL, inside the existing database):

```
intelligence.schema_version      intelligence.fact_tasks
intelligence.installations       intelligence.fact_services
intelligence.source_configs      intelligence.data_quality_findings
intelligence.snapshots           intelligence.conversations
intelligence.metric_overrides    intelligence.messages
intelligence.approved_objects    intelligence.audit_logs
```

Flags are integers for portability; timestamps are ISO-8601 UTC strings.
**No operational table is created, altered or indexed.**

## 2.4 Database permissions (least privilege)

Recommended production setup — three identities, created by the DBA:

```sql
-- 1) reader: approved operational tables/views only
CREATE ROLE intelligence_reader LOGIN PASSWORD '…';
GRANT USAGE ON SCHEMA public TO intelligence_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO intelligence_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO intelligence_reader;
-- explicitly no INSERT/UPDATE/DELETE/ALTER/DROP/TRUNCATE

-- 2) writer: the intelligence namespace only
CREATE ROLE intelligence_writer LOGIN PASSWORD '…';
GRANT USAGE, CREATE ON SCHEMA intelligence TO intelligence_writer;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA intelligence TO intelligence_writer;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA intelligence TO intelligence_writer;

-- 3) migrator: installation/upgrade only, never used at runtime
CREATE ROLE intelligence_migrator LOGIN PASSWORD '…';
GRANT intelligence_writer TO intelligence_migrator;
```

Verify effective permissions after granting:

```sql
SELECT has_table_privilege('intelligence_reader', 'public.users', 'SELECT') AS can_read,
       has_table_privilege('intelligence_reader', 'public.users', 'UPDATE') AS can_write;
```

Runtime uses the writer identity for the namespace. Application-level validation
(allowlists, parameter binding, single-snapshot scoping) is the primary defense;
read-only grants are the second layer, not a replacement.

## 2.5 Migrations

- Versioned by `intelligence.schema_version` and `intelligence.version.SCHEMA_VERSION`.
- Additive and idempotent (`CREATE TABLE/INDEX IF NOT EXISTS`).
- The bootstrap only inserts a new version row when the constant advances.
- Destructive changes are not implemented; a schema change is a new additive
  step plus a documented data migration.

## 2.6 Backup and rollback

| Goal | Procedure |
|---|---|
| Back up the module | `pg_dump --schema=intelligence …` (PostgreSQL) or copy `intelligence_data/intelligence.db` |
| Roll back a bad snapshot | published snapshots are additive: publish an earlier source state again (`POST /owner/sync`), or `UPDATE intelligence.snapshots SET is_published = 1 WHERE snapshot_id = <good>` after unpublishing the current one |
| Roll back a code change | git-level revert of the module directory; the namespace schema is additive, so older code keeps working |
| Delete a run's data | `DELETE FROM intelligence.fact_tasks WHERE snapshot_id = …` (and `fact_services`, `data_quality_findings`) |

Never run migrations against production without first testing on an isolated
database.

## 2.7 Local development

```bash
# 1. seed the local namespace (SQLite only, no host DB writes)
./.venv/Scripts/python.exe -m intelligence.scripts.seed_local

# 2. tests
./.venv/Scripts/python.exe -m pytest intelligence/tests -q

# 3. backend (existing command; the module is mounted by main.py)
./.venv/Scripts/python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000

# 4. frontend (existing command; port 5174, proxies /api → 8000)
cd frontend && npm run dev -- --host 127.0.0.1
```

The frontend needs a signed-in session to call the API. If the host database is
unreachable, sign-in itself cannot complete — that is an EOC login dependency,
not an intelligence-module behaviour.

To run the module against a real file export instead of the sample fixture:

```bash
./.venv/Scripts/python.exe -m intelligence.scripts.seed_local --file "path/to/Final EOC.xlsx" --tab "Final EOC"
```
