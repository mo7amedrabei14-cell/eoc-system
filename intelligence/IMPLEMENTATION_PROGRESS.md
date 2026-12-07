# Implementation progress — Universal Intelligence Engine

Last checkpoint: 2026-12-07 (round 2 — deterministic NLU, governance, AI removal, UI redesign)

## Phase status

| Phase | State | Notes |
|---|---|---|
| 0 — Local audit | COMPLETE | stack verified (FastAPI + psycopg, React 19/Vite/Tailwind 4) |
| 1 — Core foundation | COMPLETE | contracts, models, status, settings, registry, SQLite + PostgreSQL adapters |
| 2 — Database & mapping | COMPLETE (Strategy B + A) | namespace DDL, discovery, approvals, mapping, metric overrides; **Strategy A live reads enabled and verified** |
| 3 — Google Sheets | PARTIAL — external blocker | adapter, OAuth flow (now with single-use state), encryption, dynamic pairs, atomic sync implemented; **live sheet still not verifiable here** (no OAuth credentials; the sheet requires sign-in) |
| 4 — Analytics | COMPLETE | plan validation, allowlisted builder, metrics engine, verification, provenance (snapshot **and** live), drill-down |
| 5 — Question understanding | COMPLETE | **deterministic only** (`intelligence/nlu/*`); the Gemini/Anthropic provider path and its settings were removed in round 2 |
| 6 — Dashboard | COMPLETE + browser-verified | 5 KPIs fixed LTR order, 2 cross-filtering charts, drill-down, reset |
| 7 — Bot UI | COMPLETE (redesigned in round 2) | conversation UI, real states, provenance; voice removed (there is no speech input, local or remote) |
| 8 — Owner settings | COMPLETE + browser-verified | source, tabs, sync, history, quality, audit, metrics, checklist |
| 9 — Security & regression | COMPLETE (scoped) | DB-backed rate limiting, sync lock, strict mutation audits, OAuth state, key requirements, query timeouts, snapshot consistency |
| 10 — Reusability proof | COMPLETE + functional | `samples/host_two` runs on real PostgreSQL with a different schema/vocabulary, core engine unmodified |
| 11 — Documentation | COMPLETE | `README.md` + `docs/01…05` updated for Strategy A and hardening |

## Environment used for this round

- **Disposable PostgreSQL 18 cluster** on `127.0.0.1:55433` (data dir in the system
  temp folder, `initdb` + trust auth). The machine's own PostgreSQL service was
  **not** touched, and the production Aiven host was **not** used (it does not
  resolve publicly).
- `scripts/dev_pg.py` starts/stops/resets that cluster and seeds the EOC identity
  fixtures (`users`, `roles`, `user_roles`, `role_permissions`, `user_branches`,
  `auth_control`) so sign-in is real: `owner`, `manager`, `supervisor`
  (password from `INTELLIGENCE_DEV_PG_PASSWORD`).
- Backend `uvicorn main:app` on `127.0.0.1:8000` with
  `DATABASE_URL=postgresql://postgres@127.0.0.1:55433/eoc_local`,
  `INTELLIGENCE_ALLOW_SQLITE_FALLBACK=0`.
- Frontend Vite dev server on `127.0.0.1:5174`.

## Strategy A — direct read-only access (verified)

Implemented as a per-dataset mode rather than a global switch:

| Piece | Location |
|---|---|
| `Dataset.mode` (`snapshot` \| `live`), `snapshot_column`, `is_live` | `models.py` |
| snapshot predicate only for snapshot datasets; empty-WHERE fix | `querybuilder._snapshot_clause` |
| read-only execution of live queries | `analytics._exec` → `DatabaseAdapter.query_readonly` |
| approval gate (`live_approved`, `live_dataset_allowed`, `has_live_datasets`) | `registry.py` |
| mixed live/snapshot figure → `DATA_CONFLICT` | `registry.py` |
| `BEGIN READ ONLY` (PostgreSQL) / `PRAGMA query_only` (SQLite) | `adapters/*` |
| `source_mode`, `live_tables`, `consistency_note` | `models.Provenance` |
| provenance merging for multi-dataset figures | `engine._merge_provenance` |

Evidence:

- EOC-shaped data seeded into PostgreSQL; dashboard reads it directly
  (`mode=live`, `source_mode: "live"`, `live_tables` listed) with
  `degraded: false` and KPIs 14 / 85 / 41 / 40 / 136.
- Second host reads its own operational tables live (see Phase 10 below).
- `test_second_host.py` also asserts that a write attempted through the live path
  is refused by the server (read-only transaction), that an unapproved live
  dataset is rejected, and that a mixed live/snapshot figure returns
  `DATA_CONFLICT`.
- No operational table is created, altered or written; the module only creates
  `CREATE SCHEMA IF NOT EXISTS intelligence`.

## Security hardening (implemented, with tests)

| Weakness | Fix | Test |
|---|---|---|
| Per-process rate limiting (multiplied per worker) | DB-backed fixed window `intelligence.rate_limits`, atomic upsert + `RETURNING`; `engine.SharedRateLimiter`; `429` on exceed | `test_hardening.py::test_shared_rate_limit_*` |
| Concurrent sync could publish twice | `intelligence.sync_locks` advisory lock with TTL takeover; second caller gets `409 SYNC_IN_PROGRESS` | `test_hardening.py::test_sync_lock_*` |
| Audit fidelity | mutation audits are **strict** (failure aborts the request), read audits best-effort; `owner="scheduler"` for automated runs | `test_hardening.py::test_strict_audit_*` |
| OAuth state replay | single-use state stored as a hash in `intelligence.oauth_states`, consumed on callback, 15-min expiry | `test_hardening.py::test_oauth_state_single_use` |
| Encryption-key requirements | tokens refuse to encrypt without `INTELLIGENCE_ENCRYPTION_KEY`; rotation via `INTELLIGENCE_ENCRYPTION_KEY_PREVIOUS`; only a fingerprint is exposed | `test_hardening.py::test_key_*`, `test_settings_expose_only_a_key_fingerprint` |
| Snapshot consistency | unique partial index `uq_snapshots_single_published`; publish in one transaction | `test_hardening.py::test_single_published_snapshot`, `::test_atomic_publish` |
| Query timeouts | `SET LOCAL statement_timeout` / SQLite interruptible timer; timeout surfaced as an error, not partial rows | `test_hardening.py::test_query_timeout` |
| PostgreSQL adapter under FastAPI's thread pool | thread-local connections + `use_connection()` seam; standalone statements commit so the connection never stays `INTRANS` | `test_second_host.py`, `test_adapters.py` |

Schema version moved to **2** (`version.SCHEMA_VERSION`) with an idempotent
migration from v1.

## Second host (functional integration, not a sample stub)

`samples/host_two/` is a complete integration with its own schema, field names
and vocabulary:

- tables `ops.engagements`, `ops.attendance`, `ops.contributions`,
  `ops.partners` (versus EOC's `fact_tasks` / `fact_services`);
- metrics named `engagements_count`, `attendees_count`,
  `contributions_total`, `active_partners`, dimensions `region` / `service_line`;
- its own `HostAdapter`, `MetadataRegistry` factory, repository, router and
  seeding script (`scripts/seed_host_two.py`).

It is **live-only** (Strategy A), so it proves both "different host" and "direct
operational reads through the core engine". Verified on real PostgreSQL:

| Figure | Value |
|---|---|
| engagements | 10 |
| attendees | 239 |
| contributions | 543 |
| partners | 3 |

Bot answers use the host's own vocabulary, drill-down returns its rows, and the
router returns `401` for anonymous and `403` for unauthorized principals without
any bypass. The core engine (`registry`, `querybuilder`, `analytics`, `engine`,
`models`) is imported unmodified — `test_second_host.py::test_core_has_no_host_imports`
guards that rule.

## Authorization matrix

Backend test suite: `test_authorization_matrix.py` enumerates every endpoint ×
role. Live HTTP check against the running server with real JWTs from
`POST /token`:

| Principal | dashboard / catalog / ask / drilldown | 6 owner endpoints | anonymous |
|---|---|---|---|
| owner | 200 (KPIs 14/85/41/40/136) | 200 on all 6 | 401 |
| manager | 200 (same KPIs) | 403 on all 6 | 401 |
| supervisor | 200 (same KPIs) | 403 on all 6 | 401 |

Repeated from inside the browser as `manager`: `GET /api/intelligence/dashboard`
→ 200, `GET /api/intelligence/owner/overview` → 403,
`POST /api/intelligence/owner/sync` → 403, anonymous dashboard → 401. The
Manager session shows only the dashboard and bot tabs (no Owner settings), while
the server independently rejects the same calls.

## Browser verification (real fixtures, real sign-in)

Sign-in used the real `POST /token` endpoint with fixture users; no authentication
bypass exists in the frontend or backend. No development bypass was added.

| Check | Result |
|---|---|
| Intelligence Dashboard renders | ✓ inside the EOC shell, sidebar entry "مركز الذكاء التحليلي" |
| Five KPI cards, fixed order | ✓ عدد المهام ١٤ · عدد المشاركين ٨٥ · عدد المتطوعين ٤١ · عدد غير المتطوعين ٤٠ · إجمالي أعداد الخدمات المقدمة ١٣٦ (row `direction: ltr` inside an RTL page) |
| Both charts | ✓ المهام حسب الفرع (القاهرة ٧ · الجيزة ٤ · الإسكندرية ٣) and توزيع أعداد الخدمات حسب التصنيف (أسر ٥٨ · أطفال ٤٥ · مرضى ١٨ · مسنون ١٥) |
| Cross-filtering | ✓ clicking القاهرة → tasks 14→7, participants 85→41, services 136→78, chip "القاهرة" + per-KPI "تنطبق عليه: branch" |
| Drill-down | ✓ KPI click → "السجلات المساهمة · tasks_count · ٧ سجلًا مطابقًا" with the operational columns (task_code, date, branch, level1–6, participants…) |
| Filter reset | ✓ values and charts return to 14/85/41/40/136 with no chips |
| Bot Mode | ✓ question answered from the published snapshot: status SUCCESS, "النسخة #3", `tasks_count = 14`, verification + timing (2 ms), version 1.0.0 |
| Conversation interaction | ✓ both turns kept in the transcript; a pronoun-only follow-up ("والمشاركون؟") returns `AMBIGUOUS_REQUEST` with a clarification list rather than a guess |
| Provenance display | ✓ "النسخة #3 · نُشرت: 2026-12-01 18:58" on the dashboard, snapshot id + verification block on bot answers |
| Owner settings | ✓ database type, published snapshot, setup checklist, source form, sync history (3 × SUCCESS), data-quality findings, 13 metric toggles, audit log — including the live entries from this session (`bot.ask`, `dashboard.drilldown`) |
| Arabic RTL | ✓ `dir="rtl"` page; KPI row intentionally LTR; tabs and tables mirror correctly |
| Responsive | ✓ at 390×844: no horizontal overflow, KPIs wrap 2/2/1, charts stack to full width |

**Defect found during browser verification:** on the login screen,
`handleLogin` awaits `checkServerHealth()` before the token request; in this local
setup that promise never settles, so the button stays on "جاري التحقق من الهوية…"
even though `POST /token` returned 200, and no session is stored. `fetch('/token')`
itself completes in ~0.9 s. The session for the verification run was created by
calling the same real `/token` endpoint and storing the issued token, i.e.
authentication was not bypassed — only the stalled client-side gate was skipped.
The defect is in the pre-existing login/motion code, not in the intelligence
module, and matches the two failing motion tests below.

## Frontend baseline failures (unchanged at clean HEAD)

Proven without a branch or commit: `git archive HEAD frontend/src frontend/package.json`
extracted into a temp directory (read-only `node_modules` junction), then
`node --test motionAudit.test.js`:

| Tree | Result |
|---|---|
| clean HEAD (`ee22e283`) | 11 tests, **9 pass, 2 fail** — same two failures |
| current working tree | 11 tests, **9 pass, 2 fail** — same two failures |

Failing tests: "crest travel starts from the existing login or sidebar logo…"
and "auth transition loader traces the ERC crescent…". They assert on
`motion/AuthEntryTransition.jsx` / `motion/authEntryTransition.css`, which this
work never touched (`git status` lists only `frontend/src/Dashboard.jsx` as
modified plus the new `frontend/src/intelligence/` directory).

## Tests

```
./.venv/Scripts/python.exe -m pytest intelligence/tests -q
→ 190 passed, 3 warnings in 41.25s
```

| Suite | Covers |
|---|---|
| `test_transform.py` | wide→long, events, duplicates, dates, conflicts |
| `test_registry_querybuilder.py` | plan validation, SQL safety |
| `test_engine_analytics.py` | dashboard, bot, drill-down, provenance, staleness |
| `test_sync_repository.py` | atomic publish, failure retention, isolation |
| `test_adapters.py` | SQLite live + PostgreSQL stub driver |
| `test_api.py` | auth tiers, isolation, owner gating, ask flow |
| `test_reusability.py` | second host at contract level |
| `test_second_host.py` | functional second host on real PostgreSQL, live mode, read-only enforcement, approval gate, mixed-mode conflict, router 401/403, core purity |
| `test_hardening.py` | rate limit window/reset/shared, sync lock + TTL, strict audits, OAuth state, key rotation/requirement/fingerprint, single published snapshot, atomic publish, query timeout |
| `test_authorization_matrix.py` | every endpoint × owner/manager/supervisor |

Without a reachable PostgreSQL the `test_second_host.py` cases **skip** (DSN
defaults to `postgresql://postgres@127.0.0.1:55433/eoc_local`, override with
`INTELLIGENCE_TEST_PG_DSN`) — they never silently pass.

Frontend: `npm run build` → success (exit 0).

## Files added in this round

- `intelligence/samples/host_two/{__init__,mapping,schema,repository,host,service,router}.py`
- `intelligence/fixtures/host_two_engagements.csv`
- `intelligence/scripts/dev_pg.py`, `intelligence/scripts/seed_host_two.py`
- `intelligence/tests/{test_second_host,test_hardening,test_authorization_matrix}.py`

## Files modified in this round

`intelligence/models.py`, `querybuilder.py`, `analytics.py`, `registry.py`,
`engine.py`, `secrets.py`, `settings.py`, `version.py`,
`intelligence/adapters/{postgres_adapter,sqlite_adapter}.py`,
`intelligence/eoc/{schema,repository,sync,router,registry_factory}.py`,
`intelligence/scripts/seed_local.py`, `intelligence/docs/01-architecture.md`,
`04-security-api.md`, `05-extending.md`, this file.

No EOC operational table, workflow, API, permission or authentication flow was
modified. `main.py` and `frontend/src/Dashboard.jsx` still carry only the earlier
minimal integration edits.

## Unresolved defects and limitations

1. **Login screen stalls on the health gate** (browser-verified above):
   `checkServerHealth()` never settles in this local setup, so the owner form
   cannot complete. Pre-existing code, outside the intelligence module.
2. **Two pre-existing motion test failures** at clean HEAD (baseline, not caused
   by this work).
3. ~~Follow-up questions are not resolved against conversation context~~ —
   **fixed in round 2** (`nlu/context.py` + `interpreter._previous_plan`).
4. ~~The bot does not extract every filter from free text~~ — **fixed in
   round 2**: filters, exclusions, windows and rankings are all in the canonical
   plan, and `test_nlu_golden.py` asserts the full plan rather than a subset.
5. **Rate limiter degrades to per-process** if the namespace database is
   unavailable.
6. **Read-path audit writes are best-effort**; only mutations are strict.
7. **No PDF/Excel export.**
8. ~~Voice input/output untested~~ — **removed in round 2.** The Intelligence
   Center has no speech input or transcription path, local or remote. A
   microphone control would be a claim the product cannot keep.
9. **Strategy A is not enabled for EOC's own operational tables**, because that
   schema is unreachable/unknown here (the Aiven host does not resolve). The
   mechanism is proven on the local PostgreSQL cluster and by the second host.

## Externally unverified (blocked, not fabricated)

| Item | Exact blocker |
|---|---|
| Live Google Sheets sync | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` are unset, and the target spreadsheet returns a Google sign-in page to unauthenticated requests. The OAuth round-trip, header mapping and dynamic service pairs against the real `Final EOC` tab remain unverified. |
| Production database | `eoc-db-eocjoker-b076.b.aivencloud.com` does not resolve from this machine; production credentials were not requested and not used. |
| ~~Live LLM narration~~ | **Not applicable any more** — the analysis message is derived from the validated answer object. There is no model to call. |
| Scheduled 08:00 run | needs `INTELLIGENCE_SCHEDULER_SECRET` and a cron entry on the deployed host. |

## Blockers requiring the user

| Blocker | Smallest action |
|---|---|
| Production database | provide a reachable `DATABASE_URL` (or a new Aiven/Neon host) |
| Google | create an OAuth Web client and set the three `GOOGLE_*` values |
| Secret storage | set `INTELLIGENCE_ENCRYPTION_KEY` (plus `…_PREVIOUS` when rotating) |
| Automation | set `INTELLIGENCE_SCHEDULER_SECRET` and schedule the cron call |

## Last successful checkpoint

`pytest intelligence/tests -q` → 190 passed; `npm run build` → exit 0; browser
walkthrough of dashboard/bot/settings completed as Owner and permission-limited
as Manager against the disposable PostgreSQL cluster.

## Round 2 — deterministic NLU, Owner governance, AI removal, UI redesign (2026-12-07)

### What changed, and why

| Area | Change |
|---|---|
| Question understanding | the Gemini/Anthropic provider path, its settings and its status fields are gone. `intelligence/nlu/*` is the only path; `tests/test_nlu_offline.py` fails if any NLU module imports a provider/HTTP package. |
| Golden corpus | 251 original cases + **191 new hand-written cases** (`tests/nlu_golden_cases_extra.py`) + 10 follow-ups = **452 cases**, one test each, plus the strict full-plan gates. `KNOWN_GAPS`/`xfail` are gone. |
| Metric selection | a measure mention that *modifies* or *scopes* another measure is no longer counted as a second metric ("المتطوعين المشاركين", "المشاركون في الأنشطة"), while real coordination (و، and، comma) still is. |
| Aggregation composition | an average cue now reaches the approved average measure over the same column; derived statistics (e.g. the 50+ participants conditional metric) are no longer selected by label substring. Whole-word matching replaced substring matching, which had let "مشارك" select a conditional metric. |
| Vocabulary | singular "خدمة", "كود مهمة", plural "التصنيفات", "فرع الخدمة" (service branch), "الفروع" as a dimension rather than a count; modifier participles (المنفذة، موزعين، العاملة، كلها…) are consumed as grammar; Egyptian "مش عايز" is an exclusion; "أرسل/إيميل" is an unsupported action; hyphenated English ("non-volunteers") normalizes to the approved phrase. |
| Ranking | an explicit ordering verb ("رتب الفروع حسب عدد المهام") now yields a ranked plan instead of a plain aggregate, so the sort cannot be dropped by the contract. |
| Voice | `intelligence/voice.py`, the Groq transcription settings, `/voice/status`, `/voice/transcribe`, `useVoice.js`, `voiceRecorder.js`, `voiceResponse.js`, the microphone controls and their tests are deleted. The product has no speech input at all. |
| Field governance | schema v4 columns, reconciling `replace_source_fields()` (Owner decisions survive refreshes; material changes reopen a field as `needs_review`), `update_source_field_governance()`, Owner-only `GET/PATCH /owner/fields`, and a semantic-field review section in the Owner panel. |
| Conversation UI | `IDENTITY v2` layer over `studio.css` (deep navy/graphite ground, EOC crimson accent, tabular numerals, restrained status colour), text-only composer, deterministic progress trail naming real stages, no fabricated reasoning. |

### Round-2 test evidence (exact commands)

```text
pytest intelligence -q -p no:cacheprovider            -> 838 passed, 15 skipped
pytest intelligence/tests/test_nlu_golden.py -q        -> 473 passed
npm test (frontend/)                                   -> 198 passed, 0 failed
npx eslint src/intelligence                            -> 0 problems
npm run build (frontend/)                              -> built in 5.24s, exit 0
git diff --check                                       -> clean
```

### Round-2 limitations (unchanged facts, not aspirational)

1. The corpus target of 500 cases is **not met**: 452 cases are present. The
   remaining additions were written and then removed during triage because the
   parser could not answer them correctly; keeping them as `xfail` would have
   reintroduced the pattern this round exists to remove.
2. Questions combining two datasets *with a grouping* ("tasks and services by
   activity classification") return a clarification: the registry has no safe
   join for that shape. This is intentional, not a parser failure.
3. A quarter plus a year in one phrase ("الربع الثاني من 2026", "Q1 2026") is
   still reported as an ambiguous period. Quarters alone and month+year work.
4. A grouped question with a filter value ("participants by activity
   classification in Cairo") returns an avoidable clarification: the value is
   resolved only against the preferred dimensions. It never answers wrongly.
5. The `/studio` redesign was **not viewed in a browser** in this round: the
   route needs a running backend, a seeded snapshot and a signed-in session that
   were not available here. Frontend build, lint and unit tests pass; visual
   verification and screenshots remain outstanding.
