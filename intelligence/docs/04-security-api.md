# 4. Security model and API reference

## 4.1 Threats and controls

| Threat | Control | Where |
|---|---|---|
| Model generates SQL | the plan contract has no SQL field; only ids are accepted | `models.QueryPlan`, `registry` |
| Identifier injection via mapping/filters | every identifier must match `^[A-Za-z_][A-Za-z0-9_]*$` and exist in the approved registry | `querybuilder.assert_identifier`, `_column` |
| Value injection | all values are bound parameters; no interpolation | `querybuilder._where` |
| Prompt injection | the question is bounded, treated purely as data, and never reaches a model or a SQL string; instruction-shaped text is detected and refused | `nlu.safety.looks_like_instruction`, `nlu.plan` |
| Cross-tenant/conversation reads | conversations are scoped by `installation_id` + `user_key`; foreign ids return 404 (not 403), so existence does not leak | `repository.get_conversation` |
| Unauthorized configuration | capability check per endpoint; owner-only endpoints reject supervisors/managers | `router.require` |
| Credential exposure | refresh tokens encrypted; API keys stripped from payloads; no secret in responses or logs | `secrets.py`, router |
| Runaway queries | per-query timeout, row cap, limit clamping | settings, adapters |
| Rate abuse | per-user fixed window stored in the database (`intelligence.rate_limits`), atomic upsert — shared by every worker | `repository.rate_limit_hit`, `engine.SharedRateLimiter` |
| Concurrent sync | advisory lock row (`intelligence.sync_locks`) with TTL takeover; a second run returns `409 SYNC_IN_PROGRESS` | `repository.acquire_sync_lock` |
| OAuth state replay | state is single-use, stored as a hash and consumed on callback (expires after 15 min) | `repository.remember_oauth_state` / `consume_oauth_state` |
| Snapshot races | unique partial index allows one published snapshot per installation; publish is transactional | `eoc/schema.py`, `repository.publish` |
| Weak/absent encryption key | token storage refuses to run without `INTELLIGENCE_ENCRYPTION_KEY`; rotation via `INTELLIGENCE_ENCRYPTION_KEY_PREVIOUS`; only a fingerprint is exposed | `secrets.py`, `settings.py` |
| Audit gaps | sync, bot asks, drill-downs, config changes and metric toggles are audited; **mutation** audits are strict (a failed write aborts the request), read audits stay best-effort | `repository.audit(strict=…)` |
| Data leakage to the model | catalog contains labels/ids only — no table names, no rows, no credentials | `registry.catalog` |

## 4.2 Authorization matrix

| Endpoint group | Owner | Manager/Supervisor | Other roles |
|---|---|---|---|
| `/status`, `/catalog`, `/dashboard`, `/ask`, `/drilldown`, `/conversations*` | ✓ | ✓ | ✗ (403) |
| `/owner/*` | ✓ | ✗ (403) | ✗ |
| `/scheduler/run` | secret header only (no user session) | same | same |

`/status` returns a trimmed payload to non-owners (no settings, no engine detail).

## 4.3 API reference

Base path: `/api/intelligence`. Authentication: `Authorization: Bearer <JWT>`
(the existing EOC token).

### Analysis

| Method | Path | Body / query | Returns |
|---|---|---|---|
| GET | `/status` | — | engine, snapshot, quality, settings (owner only) |
| GET | `/catalog` | `lang=ar\|en` | metrics, dimensions, presets, examples |
| GET | `/dashboard` | `lang`, `preset`, `start`, `end`, repeatable `filter=field=value` | status, kpis[5], charts[2], filters, provenance |
| POST | `/ask` | `{question, conversation_id?, lang?, filters?}` | answer envelope, conversation_id, interpreter |
| POST | `/drilldown` | `{metric, dimension?, value?, filters?, limit?, lang?}` | contributing rows + total |
| GET | `/conversations` | — | current user's conversations |
| GET | `/conversations/{id}` | — | conversation + messages (own only) |

### Owner

| Method | Path | Body | Purpose |
|---|---|---|---|
| GET | `/owner/overview` | — | status, source, setup checklist, history, audit, metrics |
| POST | `/owner/source` | `{kind, spreadsheet_id?, tab?, path?, api_key?, refresh_token?, required_tabs?, mapping?}` | save source |
| POST | `/owner/tabs` | — | list tabs with headers/row counts |
| POST | `/owner/sync` | — | emergency refresh (audited) |
| GET | `/owner/history` | `limit` | snapshot history |
| GET | `/owner/quality` | — | findings grouped by code |
| GET | `/owner/audit` | `limit`, `action` | audit entries |
| GET | `/owner/metrics` | — | metrics with enabled state |
| POST | `/owner/metrics/{id}` | `{enabled, note?}` | enable/disable a metric |
| GET | `/owner/discovery` | `schema?` | read-only object discovery |
| POST | `/owner/approved-objects` | `{objects:[…]}` | record approvals |
| GET | `/owner/google/authorize-url` | — | consent URL (signed state) |
| GET | `/owner/google/callback` | `code`, `state` | exchanges code, stores encrypted token |

### Automation

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/scheduler/run` | `X-Intelligence-Scheduler` header | daily 08:00 Cairo sync |

### Answer envelope

```json
{
  "status": "SUCCESS",
  "message": "…",
  "metrics": {"tasks_count": 14},
  "series": [{"dimension": "القاهرة", "tasks_count": 6}],
  "rows": [],
  "plan": {"intent": "BREAKDOWN", "metrics": ["tasks_count"], "dimension": "branch"},
  "provenance": {
    "snapshot_id": 3,
    "published_at": "2026-12-01T…",
    "snapshot_age_hours": 1.2,
    "datasets": ["tasks"],
    "metrics": [{"id": "tasks_count", "agg": "COUNT", "label": {"ar": "عدد المهام", "en": "Tasks"}}],
    "filters_applied": [],
    "date_range": {"start": null, "end": null, "preset": null},
    "rows_scanned": 3,
    "sql_hash": "…",
    "executed_ms": 4,
    "core_version": "1.0.0",
    "verification": {"checks": 1, "mismatches": []}
  },
  "clarifications": [],
  "warnings": [],
  "visualization": "bar",
  "interpretation": ""
}
```

`rows_scanned` = rows returned by the executed aggregate queries (not a table
scan count); drill-down reports the matching row total instead.

## 4.4 Known limitations

- **The rate limiter needs the namespace database.** If the namespace store is
  unavailable, the limiter degrades to an in-process counter for that worker
  rather than rejecting traffic; the limit is then per process, not global.
- **Read audits are best-effort.** `bot.ask`, `dashboard.drilldown` and similar
  read paths never fail because the audit insert failed; only mutations
  (`owner.*`, `sync.*`) treat an audit failure as fatal. A broken audit table
  therefore cannot take analytics down, but a read audit can be lost.
- **`/ask` explanations are generated from the validated answer only.** Metrics,
  filters, window and snapshot come from the executed plan; no narrative, trend
  claim or insight is invented.
- **Follow-ups resolve against the previous canonical plan**, not a text summary:
  adding a metric, changing a dimension, adding/removing a filter, changing the
  window or sort, and answering a clarification are supported. A clearly
  unrelated question drops the old plan instead of inheriting it
  (`nlu.context`).
- **Owner-only semantic governance is enforced server-side.**
  `GET/PATCH /api/intelligence/owner/fields` require `CAP_CONFIGURE` *and* an
  Owner host role; a Manager with the capability is rejected. Aggregation
  eligibility, alias uniqueness and status transitions are validated in the
  backend, independently of the UI.
- **Google Sheets/OAuth is unverified in this environment.** The flow is
  implemented; without `GOOGLE_CLIENT_ID/SECRET/REDIRECT_URI` it cannot be
  exercised end-to-end (see IMPLEMENTATION_PROGRESS.md).
- **Exports are not implemented** (no PDF/Excel output); answers expose JSON,
  tables and charts only.
- **Live datasets must be approved individually.** Discovery alone does not
  enable direct reads of an operational object (see 05-extending.md §Strategy A).
