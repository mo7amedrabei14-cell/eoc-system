# 3. Google Sheets connection, synchronization and scheduling

## 3.1 OAuth (read-only)

Scopes (both read-only, nothing else is ever requested):

- `https://www.googleapis.com/auth/spreadsheets.readonly` — read cell values.
- `https://www.googleapis.com/auth/drive.metadata.readonly` — list spreadsheet
  files (id, name, dates) for the owner's picker. No file content, no write.

The module never requests `drive.file`, `drive`, `spreadsheets` (write) or any
other write scope, and never writes to a spreadsheet or a Drive file.

1. Create an OAuth **Web** client in Google Cloud Console.
2. Authorized redirect URI: exactly `GOOGLE_REDIRECT_URI`
   (e.g. `http://127.0.0.1:8000/api/intelligence/owner/google/callback`).
3. Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`,
   `INTELLIGENCE_ENCRYPTION_KEY`, `INTELLIGENCE_SCHEDULER_SECRET`.
4. In **Owner settings → Connect Google**, complete consent. The callback
   exchanges the code for a refresh token, encrypts it (Fernet, key derived from
   `INTELLIGENCE_ENCRYPTION_KEY` via SHA-256) and stores only the ciphertext in
   `intelligence.source_configs.secret_blob`.

Properties enforced in code:

- the refresh token never reaches the browser, the model, logs or API responses;
- OAuth `state` is HMAC-signed and expires after 15 minutes;
- if `INTELLIGENCE_ENCRYPTION_KEY` is missing, storing a secret fails loudly
  instead of writing plaintext;
- a revoked grant produces `SourceError` → `SOURCE_UNAVAILABLE` for that run.

### API-key alternative

For a spreadsheet shared as "anyone with the link", an API key works instead of
OAuth. Keys are stored in source configuration and stripped from public
payloads. This is read-only too, but it only works for link-shared sheets.

> **Live verification:** The saved, connected Google source was verified by a
> read-only fetch of the full `Final EOC` tab. No sync, import, spreadsheet
> write, or snapshot publication was performed. The OAuth credentials remain
> stored in the source configuration and are not exposed by the verification.

## 3.2 Source configuration

Stored in `intelligence.source_configs` (per installation):

```json
{
  "kind": "google_sheets",
  "config": {"spreadsheet_id": "1pWS…", "tab": "Final EOC", "required_tabs": ["Final EOC"]},
  "mapping": {},
  "is_active": 1
}
```

Owner screens list available tabs with headers and row counts so the tab is
chosen from real data rather than typed from memory.

### Choosing the source without pasting an id

`GET /api/intelligence/owner/google/spreadsheets?q=` lists spreadsheets the
connected grant can read (`drive.metadata.readonly`), newest first, paged with
`page_token`. It is Owner-only, audited by role, and returns metadata only.

`POST /api/intelligence/owner/tabs` accepts an optional
`{"spreadsheet_id": …}` so the owner can inspect a candidate file (tabs, real
headers, row counts) **before** saving it; without a body it inspects the saved
source. An older connection that granted only `spreadsheets.readonly` answers
`403 drive_scope_missing_or_denied` until the owner reconnects with both scopes.

## 3.3 The synchronization pipeline

`intelligence/eoc/sync.py`

1. **Start a snapshot** (`RUNNING`) and remember its id.
2. **Validate required tabs** — a missing tab fails the run before any staging.
3. **Fetch** the source; a source failure fails the run.
4. **Validate structure and transform** — required headers present, no
   ambiguous duplicate headers, and at least one `تصنيف المستفيدين` /
   `عدد المستفيدين` pair. The production-shaped sheet has seven pairs; the
   pair count is discovered, never assumed.
5. **Stage and check data quality** against the new snapshot id. Staged rows
   are invisible to readers because every query filters on the *published*
   snapshot id. Missing/duplicate task IDs and invalid non-empty numeric cells
   fail the check; the sync response includes row counts and finding details.
6. **Publish atomically**: in one transaction, unpublish the previous snapshot
   and mark this one `SUCCESS`/published with counts, checksum and timestamps.
7. **On any failure**: delete the staged rows and mark the run `FAILED` with a
   code. The previous published snapshot continues to serve answers, and the UI
   reports stale/failed status instead of showing partial data.

## 3.4 Transformation rules

| Rule | Implementation |
|---|---|
| Business task id is `كود الغرفة` | `task_code` is the business identifier; `task_row_id` remains the internal relationship key |
| Missing or duplicate task ids | reported with row/code details and block publication; duplicate rows are never merged |
| Wide → long services | each category/count pair becomes an independent `fact_services` row |
| Duplicates preserved | no dedupe on task+category; `service_record_id` is per record |
| Numeric values | Exact ASCII tokens `-`, `--`, `-*`, `---`, `----` and `_` map to zero after trimming; negative numbers remain negative; only an empty cell maps to `None`; other invalid non-empty values block publication |
| Service counts | zero and the six approved tokens create zero-count records; empty cells create no record |
| Participants formula | `participants = volunteers + non_volunteers` validated even when a value is zero; conflicts are recorded without correction |
| Indirect beneficiaries | separate metric, never added to service counts |
| Six-level hierarchy | six separate columns, each independently queryable; no parent requirement |
| `نوع الحدث` vs `ملاحظات` | level 6 vs event group column; never conflated |
| Event grouping | surrounding whitespace is trimmed only; internal whitespace and literal values are preserved; blank alone means no group |
| Month | `month_key` (`YYYY-MM`) is derived exclusively from the parsed date and drives all month grouping and filtering; `month_raw` is retained only for source traceability |
| Raw lineage | full row JSON stored on every task and service record |

Numbers are parsed with Arabic-Indic digit support and thousands separators;
dates accept Excel serials and `dd/mm/yyyy`. Invalid non-empty numeric values
produce findings and do not result in a published snapshot.

## 3.5 Scheduling (08:00 Africa/Cairo)

The module exposes an external-cron endpoint rather than an in-process loop:

```http
POST /api/intelligence/scheduler/run
X-Intelligence-Scheduler: <INTELLIGENCE_SCHEDULER_SECRET>
```

- Authenticated by constant-time comparison of the secret header.
- Returns the sync outcome (`ok`, `snapshot_id`, counts, error code).
- No serverless background thread, no minute polling.

Example crontab entry (runs at 08:00 Cairo time; server must use that TZ or the
equivalent UTC `05:00`/`06:00` depending on DST):

```cron
0 8 * * * curl -sS -X POST -H "X-Intelligence-Scheduler: $INTELLIGENCE_SCHEDULER_SECRET" \
  https://<host>/api/intelligence/scheduler/run
```

Owner-only emergency refresh: `POST /owner/sync` (audited).

## 3.6 Snapshot semantics

- Every answer carries `provenance.snapshot_id` and `published_at`.
- `STALE_DATA` when the published snapshot is older than
  `INTELLIGENCE_STALE_AFTER_HOURS`.
- Only one snapshot per installation is published at a time.
- `row_counts` records the structure detected (pairs, headers) alongside counts,
  so a structural change can be spotted in the sync history.
