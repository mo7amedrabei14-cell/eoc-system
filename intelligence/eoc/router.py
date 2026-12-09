"""HTTP surface for the intelligence module.

Two authorization tiers, enforced server-side on every request:

* analyze (Owner, Manager, Supervisor): dashboard, bot, drill-down, catalog
* configure/sync/audit (Owner only): source, tabs, mappings, metrics, refresh,
  quality and logs

The router is a host integration, so it may import host modules (``auth``,
``dependencies``). The engine below it never does.
"""

from __future__ import annotations

import base64
import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from auth import get_current_user_id, get_user_role
from db import get_connection
from dependencies import security

from intelligence.adapters.drive import GoogleDriveAdapter
from intelligence.contracts import CAP_ANALYZE, CAP_AUDIT, CAP_CONFIGURE, CAP_SYNC, Principal
from intelligence.errors import AuthorizationError, ConfigurationError, IntelligenceError, SourceError
from intelligence.eoc.registry_factory import GOVERNED_AGGREGATIONS, field_usage
from intelligence.models import DateRange, Filter
from intelligence.nlu.normalize import compact
from intelligence.secrets import decrypt_secret, encrypt_secret
from intelligence.service import get_service

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/intelligence", tags=["intelligence"])

SPREADSHEET_ID_RE = re.compile(r"^[A-Za-z0-9_-]{20,80}$")
_METRIC_ID_RE = re.compile(r"^[a-z0-9_]{2,64}$")

# Read-only scopes only. Sheets reads cell values; Drive contributes file
# metadata so the owner can pick a spreadsheet by name. No drive.readonly, no
# drive.file, no write scope of any kind is ever requested.
GOOGLE_SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
GOOGLE_DRIVE_METADATA_SCOPE = "https://www.googleapis.com/auth/drive.metadata.readonly"
GOOGLE_SOURCE_SCOPES = (GOOGLE_SHEETS_SCOPE, GOOGLE_DRIVE_METADATA_SCOPE)


# ─────────────────────────── auth dependencies ───────────────────────────
def _display_name(user_id: int) -> str:
    try:
        connection = get_connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT full_name FROM users WHERE user_id = %s", (user_id,))
                row = cursor.fetchone()
                return row[0] if row else ""
        finally:
            connection.close()
    except Exception:  # noqa: BLE001 - cosmetic only
        return ""


def current_principal(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> Principal:
    """Resolve the host user into a normalized principal."""
    user_id = get_current_user_id(credentials.credentials)
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    role = get_user_role(user_id) or {}
    service = get_service()
    return service.host.resolve_principal(
        {
            "user_id": user_id,
            "role_name": role.get("role_name"),
            "full_name": _display_name(user_id),
            "tenant": "eoc",
        }
    )


def require(capability: str):
    def _dependency(principal: Principal = Depends(current_principal)) -> Principal:
        if not principal.can(capability):
            raise HTTPException(status_code=403, detail="You do not have permission for this action")
        return principal

    return _dependency


def require_owner():
    """Semantic-catalog governance is an Owner action, not merely "configure".

    The capability is necessary but not sufficient: the host role itself must be
    an Owner role. This is enforced on the server, so hiding a button is never
    the only thing standing between an analyst and the catalog.
    """
    from intelligence.eoc.host import OWNER_ROLES

    def _dependency(principal: Principal = Depends(current_principal)) -> Principal:
        role = str(principal.host_role or "").strip().upper()
        if not principal.can(CAP_CONFIGURE) or role not in OWNER_ROLES:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "OWNER_ONLY",
                    "message": "إدارة الحقول الدلالية متاحة للمالك فقط.",
                },
            )
        return principal

    return _dependency


def _service():
    try:
        return get_service()
    except IntelligenceError as exc:
        raise HTTPException(status_code=503, detail=exc.to_public()) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("intelligence service unavailable")
        raise HTTPException(
            status_code=503,
            detail={"code": "ENGINE_UNAVAILABLE", "message": "The intelligence engine could not start."},
        ) from exc


# ─────────────────────────── request models ───────────────────────────
class FilterModel(BaseModel):
    field: str
    op: str = "eq"
    value: Any = None


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None
    lang: str = "ar"
    filters: list[FilterModel] = Field(default_factory=list)


class DrilldownRequest(BaseModel):
    metric: str
    dimension: str | None = None
    value: str | None = None
    filters: list[FilterModel] = Field(default_factory=list)
    start: str | None = None
    end: str | None = None
    limit: int = Field(default=25, ge=1, le=200)
    lang: str = "ar"


class SourceRequest(BaseModel):
    kind: str = "google_sheets"
    spreadsheet_id: str | None = None
    tab: str | None = None
    path: str | None = None
    api_key: str | None = None
    refresh_token: str | None = None
    required_tabs: list[str] = Field(default_factory=list)
    mapping: dict | None = None


class SourceTabsRequest(BaseModel):
    """Optional body: inspect a candidate spreadsheet before it is saved."""

    spreadsheet_id: str | None = None


class MetricToggle(BaseModel):
    enabled: bool
    note: str = ""


class ApprovedObjectsRequest(BaseModel):
    objects: list[dict] = Field(default_factory=list)


class FieldGovernanceRequest(BaseModel):
    """One Owner decision about one discovered source field."""

    status: str
    role: str = ""
    aggregation: str = ""
    label_ar: str = ""
    label_en: str = ""
    unit: str = ""
    aliases: list[str] = Field(default_factory=list)
    review_note: str = ""


class BusinessGlossaryDefinitionRequest(BaseModel):
    entry_id: str | None = None
    source_dataset: str = Field(min_length=1, max_length=64)
    canonical_dimension: str = Field(min_length=2, max_length=64)
    canonical_value: str = Field(min_length=1, max_length=200)
    canonical_phrase: str = Field(min_length=1, max_length=200)
    aliases: list[str] = Field(default_factory=list, max_length=30)
    language: str = "ar"
    is_active: bool = True


# ─────────────────────────── helpers ───────────────────────────
def _filters(models: list[FilterModel] | None) -> list[Filter]:
    return [Filter(field=m.field, op=m.op, value=m.value) for m in (models or [])]


def _date_range(start: str | None, end: str | None, preset: str | None) -> DateRange:
    return DateRange(start=start, end=end, preset=preset)


def _query_filters(request: Request) -> list[Filter]:
    """Accept ``?filter=branch=القاهرة`` (repeatable) for GET endpoints."""
    result: list[Filter] = []
    for raw in request.query_params.getlist("filter"):
        for op_token in ("!=", ">=", "<=", "="):
            if op_token in raw:
                field, _, value = raw.partition(op_token)
                op = {"!=": "ne", ">=": "gte", "<=": "lte", "=": "eq"}[op_token]
                if field.strip() and value.strip():
                    result.append(Filter(field=field.strip(), op=op, value=value.strip()))
                break
    return result


def _lang(value: str | None) -> str:
    return "en" if (value or "").lower().startswith("en") else "ar"


def _handle(callable_):
    """Translate engine errors into public HTTP responses without leaking detail."""
    try:
        return callable_()
    except AuthorizationError:
        raise HTTPException(status_code=403, detail="Forbidden")
    except SourceError as exc:
        raise HTTPException(status_code=502, detail=exc.to_public()) from exc
    except ConfigurationError as exc:
        raise HTTPException(status_code=503, detail=exc.to_public()) from exc
    except IntelligenceError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.to_public()) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("intelligence request failed")
        raise HTTPException(
            status_code=500,
            detail={"code": "INTERNAL_ERROR", "message": "The request could not be completed."},
        ) from exc


# ─────────────────────────── analysis endpoints ───────────────────────────
@router.get("/status")
def status(principal: Principal = Depends(require(CAP_ANALYZE))):
    service = _service()
    payload = service.engine.status()
    # Engine/settings detail is owner-only; analysts get a smaller shape.
    if not principal.can(CAP_CONFIGURE):
        payload = {
            "snapshot": payload["snapshot"],
            "quality": {"total": (payload.get("quality") or {}).get("total", 0)},
            "engine": {"degraded": (payload.get("engine") or {}).get("degraded", False)},
            "checked_at": payload["checked_at"],
        }
    return payload


@router.get("/catalog")
def catalog(lang: str = "ar", principal: Principal = Depends(require(CAP_ANALYZE))):
    service = _service()
    return service.engine.catalog(_lang(lang))


@router.get("/dashboard")
def dashboard(
    request: Request,
    response: Response,
    lang: str = "ar",
    start: str | None = None,
    end: str | None = None,
    preset: str | None = None,
    principal: Principal = Depends(require(CAP_ANALYZE)),
):
    service = _service()
    language = _lang(lang)
    # Figures are scoped to one authorized user and one snapshot; a shared HTTP
    # cache must never replay them for someone else.
    response.headers["Cache-Control"] = "private, no-store"
    return _handle(
        lambda: service.engine.dashboard(
            filters=_query_filters(request),
            date_range=_date_range(start, end, preset),
            language=language,
            scope=f"user:{principal.subject}",
        )
    )


@router.post("/ask")
def ask(payload: AskRequest, principal: Principal = Depends(require(CAP_ANALYZE))):
    service = _service()
    result = _handle(
        lambda: service.engine.ask(
            question=payload.question,
            user_key=principal.subject,
            conversation_id=payload.conversation_id,
            language=_lang(payload.lang),
            filters=_filters(payload.filters),
        )
    )
    if isinstance(result, dict) and result.get("status") == "RATE_LIMITED":
        raise HTTPException(
            status_code=429,
            detail={"code": "RATE_LIMITED", "message": result.get("message")},
        )
    return result


@router.post("/ask/stream")
async def ask_stream(payload: AskRequest, principal: Principal = Depends(require(CAP_ANALYZE))):
    service = _service()
    loop = asyncio.get_running_loop()
    updates: asyncio.Queue = asyncio.Queue()

    def report_progress(update: dict) -> None:
        loop.call_soon_threadsafe(updates.put_nowait, update)

    async def execute():
        return await asyncio.to_thread(
            _handle,
            lambda: service.engine.ask(
                question=payload.question,
                user_key=principal.subject,
                conversation_id=payload.conversation_id,
                language=_lang(payload.lang),
                filters=_filters(payload.filters),
                progress_callback=report_progress,
            ),
        )

    async def events():
        task = asyncio.create_task(execute())
        yield f"data: {json.dumps({'type': 'progress', 'stage': 'accepted'})}\n\n"
        while not task.done():
            try:
                update = await asyncio.wait_for(updates.get(), timeout=0.1)
            except asyncio.TimeoutError:
                continue
            yield f"data: {json.dumps({'type': 'progress', **update})}\n\n"

        while not updates.empty():
            update = updates.get_nowait()
            yield f"data: {json.dumps({'type': 'progress', **update})}\n\n"

        try:
            result = await task
        except HTTPException as exc:
            yield (
                "data: "
                + json.dumps(
                    {"type": "error", "status": exc.status_code, "detail": exc.detail}
                )
                + "\n\n"
            )
            return

        if isinstance(result, dict) and result.get("status") == "RATE_LIMITED":
            yield (
                "data: "
                + json.dumps(
                    {
                        "type": "error",
                        "status": 429,
                        "detail": {"code": "RATE_LIMITED", "message": result.get("message")},
                    }
                )
                + "\n\n"
            )
            return
        yield f"data: {json.dumps({'type': 'complete', 'result': result})}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ─────────────────────────── drilldown ───────────────────────────
# There is deliberately no speech route: the Intelligence Center no longer has
# any audio capability, because transcription could only be performed by a
# remote service. The interface offers text input only.
@router.post("/drilldown")
def drilldown(payload: DrilldownRequest, principal: Principal = Depends(require(CAP_ANALYZE))):
    service = _service()
    return _handle(
        lambda: service.engine.drilldown(
            metric_id=payload.metric,
            user_key=principal.subject,
            dimension=payload.dimension,
            value=payload.value,
            filters=_filters(payload.filters),
            start=payload.start,
            end=payload.end,
            limit=payload.limit,
            language=_lang(payload.lang),
        )
    )


@router.get("/conversations")
def conversations(principal: Principal = Depends(require(CAP_ANALYZE))):
    service = _service()
    return {"conversations": service.repository.list_conversations(principal.subject)}


@router.get("/conversations/{conversation_id}")
def conversation_messages(conversation_id: str, principal: Principal = Depends(require(CAP_ANALYZE))):
    service = _service()
    return _handle(
        lambda: {
            "conversation": service.repository.get_conversation(
                conversation_id, user_key=principal.subject
            ),
            "messages": service.repository.messages(
                conversation_id, user_key=principal.subject
            ),
        }
    )


# ─────────────────────────── owner endpoints ───────────────────────────
@router.get("/owner/overview")
def owner_overview(principal: Principal = Depends(require(CAP_CONFIGURE))):
    service = _service()
    engine_status = service.engine.status()
    source = engine_status.get("source")
    snapshot = engine_status.get("snapshot") or {}
    setup = []
    if not engine_status["settings"]["google_oauth_configured"] and (not source or source["kind"] == "google_sheets"):
        setup.append(
            {
                "id": "google_credentials",
                "label": "بيانات اعتماد Google OAuth غير مُهيأة",
                "detail": "اضبط GOOGLE_CLIENT_ID و GOOGLE_CLIENT_SECRET و GOOGLE_REDIRECT_URI في بيئة الخادم.",
                "done": False,
            }
        )
    if not engine_status["settings"]["secret_store_configured"]:
        setup.append(
            {
                "id": "encryption_key",
                "label": "مفتاح تشفير الأسرار غير مُهيأ",
                "detail": "اضبط INTELLIGENCE_ENCRYPTION_KEY لتخزين توكن Google مشفّرًا.",
                "done": False,
            }
        )
    setup.append({"id": "source", "label": "مصدر البيانات موصول", "done": bool(source and source["is_active"])})
    setup.append(
        {"id": "snapshot", "label": "توجد نسخة منشورة", "done": snapshot.get("status") == "SUCCESS"}
    )

    return {
        "engine": engine_status["engine"],
        "nlu": engine_status.get("nlu"),
        "settings": engine_status["settings"],
        "snapshot": snapshot,
        "last_run": engine_status.get("last_run"),
        "source": source,
        "quality": engine_status.get("quality"),
        "history": service.repository.snapshot_history(15),
        "audit": service.repository.audit_entries(50),
        "setup": setup,
        "metrics": [
            {
                "id": metric.id,
                "label_ar": metric.label_ar,
                "label_en": metric.label_en,
                "dataset": metric.dataset,
                "agg": metric.agg,
                "enabled": service.engine.registry.metric(metric.id) is not None,
            }
            for metric in _all_metrics()
        ],
        "branding": service.host.branding(),
    }


def _all_metrics():
    from intelligence.eoc import mapping as m

    return m.METRICS


@router.post("/owner/source")
def set_source(payload: SourceRequest, principal: Principal = Depends(require(CAP_CONFIGURE))):
    service = _service()
    kind = (payload.kind or "").strip().lower()
    config: dict[str, Any] = {}
    secret_blob = None

    if kind == "google_sheets":
        spreadsheet_id = (payload.spreadsheet_id or "").strip()
        if not SPREADSHEET_ID_RE.match(spreadsheet_id):
            raise HTTPException(status_code=422, detail={"code": "INVALID_SOURCE", "message": "معرّف الجدول غير صالح."})
        config = {"spreadsheet_id": spreadsheet_id, "tab": (payload.tab or "").strip()}
        if payload.required_tabs:
            config["required_tabs"] = [t for t in payload.required_tabs if t.strip()][:10]
        if payload.api_key:
            # API keys are readable by the server only; kept out of public payloads.
            config["api_key"] = payload.api_key.strip()
        if payload.refresh_token:
            secret_blob = encrypt_secret(payload.refresh_token.strip())

    elif kind == "file":
        path = (payload.path or "").strip()
        if not path or not os.path.exists(path):
            raise HTTPException(status_code=422, detail={"code": "INVALID_SOURCE", "message": "ملف المصدر غير موجود."})
        config = {"path": path, "tab": (payload.tab or "").strip()}
    else:
        raise HTTPException(status_code=422, detail={"code": "INVALID_SOURCE", "message": "نوع مصدر غير مدعوم."})

    source_id = service.repository.upsert_source(
        kind=kind,
        label=payload.tab or kind,
        config=config,
        mapping=payload.mapping or {},
        secret_blob=secret_blob,
        connected_by=principal.subject,
    )
    service.repository.audit(
        action="owner.source.update",
        subject=str(source_id),
        outcome="SUCCESS",
        user_key=principal.subject,
        detail={"kind": kind, "tab": config.get("tab"), "secret_supplied": bool(secret_blob)},
        strict=True,
    )
    return {"source_id": source_id, "kind": kind, "tab": config.get("tab"), "has_secret": bool(secret_blob)}


@router.post("/owner/tabs")
def source_tabs(
    payload: SourceTabsRequest | None = None,
    principal: Principal = Depends(require(CAP_CONFIGURE)),
):
    """List tabs (with headers) of the saved source or a candidate spreadsheet."""
    service = _service()
    candidate = ((payload.spreadsheet_id or "") if payload else "").strip()
    if candidate and not SPREADSHEET_ID_RE.match(candidate):
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_SOURCE", "message": "معرّف الجدول غير صالح."},
        )
    return _handle(
        lambda: {
            "tabs": [
                tab.to_dict()
                for tab in service.source_adapter(spreadsheet_id=candidate or None).list_tabs()
            ]
        }
    )


@router.post("/owner/sync")
def run_sync(principal: Principal = Depends(require(CAP_CONFIGURE))):
    service = _service()
    outcome = _handle(lambda: service.sync(trigger="manual", owner=f"user:{principal.subject}"))
    service.repository.audit(
        action="owner.sync.manual",
        subject=str(outcome.snapshot_id or ""),
        outcome=outcome.status,
        user_key=principal.subject,
        detail={"code": outcome.error_code},
        strict=True,
    )
    if outcome.error_code == "SYNC_IN_PROGRESS":
        # A concurrent run owns the slot; this is a conflict, not a server error.
        raise HTTPException(
            status_code=409,
            detail={"code": "SYNC_IN_PROGRESS", "message": outcome.message},
        )
    service.refresh_registry()
    return outcome.to_dict()


@router.get("/owner/history")
def sync_history(
    limit: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(require(CAP_CONFIGURE)),
):
    service = _service()
    return {"history": service.repository.snapshot_history(limit)}


@router.get("/owner/quality")
def data_quality(principal: Principal = Depends(require(CAP_AUDIT))):
    service = _service()
    snapshot = service.repository.latest_published()
    if snapshot is None:
        return {"snapshot": None, "summary": {}, "findings": []}
    return {
        "snapshot": snapshot.to_dict(),
        "summary": service.repository.finding_summary(snapshot.snapshot_id),
        "findings": service.repository.findings(snapshot.snapshot_id),
    }


@router.get("/owner/audit")
def audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    action: str | None = None,
    principal: Principal = Depends(require(CAP_AUDIT)),
):
    service = _service()
    return {"entries": service.repository.audit_entries(limit, action)}


@router.get("/owner/metrics")
def metrics(principal: Principal = Depends(require(CAP_CONFIGURE))):
    service = _service()
    enabled = {mid for mid in service.engine.registry.metrics}
    return {
        "metrics": [
            {
                "id": metric.id,
                "label_ar": metric.label_ar,
                "label_en": metric.label_en,
                "dataset": metric.dataset,
                "aggregation": metric.agg,
                "unit": metric.unit,
                "description": metric.description,
                "enabled": metric.id in enabled,
            }
            for metric in _all_metrics()
        ]
    }


@router.post("/owner/metrics/{metric_id}")
def toggle_metric(
    metric_id: str,
    payload: MetricToggle,
    principal: Principal = Depends(require(CAP_CONFIGURE)),
):
    if not _METRIC_ID_RE.match(metric_id):
        raise HTTPException(status_code=422, detail={"code": "INVALID_METRIC", "message": "معرّف مقياس غير صالح."})
    service = _service()
    known = {metric.id for metric in _all_metrics()}
    if metric_id not in known:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "المقياس غير موجود."})
    service.repository.set_metric_enabled(
        metric_id, payload.enabled, updated_by=principal.subject, note=payload.note
    )
    service.repository.audit(
        action="owner.metric.toggle",
        subject=metric_id,
        outcome="SUCCESS",
        user_key=principal.subject,
        detail={"enabled": payload.enabled},
        strict=True,
    )
    service.refresh_registry()
    return {"metric_id": metric_id, "enabled": payload.enabled}


# ─────────────────────── semantic field governance ───────────────────────
_FIELD_STATUSES = {"approved", "rejected", "pending", "needs_review", "not_exposed"}
_FIELD_ROLES = {"dimension", "metric", ""}
_FIELD_AGGS = GOVERNED_AGGREGATIONS


def _label_key(value: str) -> str:
    """One normalization for every label and alias comparison."""
    return compact(value)


def _field_label_keys(field: dict) -> set[str]:
    values = [
        field.get("header"),
        field.get("label_ar"),
        field.get("label_en"),
        *(field.get("aliases") or []),
    ]
    return {key for key in (_label_key(str(value or "")) for value in values) if key}


def _label_conflicts(field_id: str, labels: list[str], others) -> list[dict]:
    """Other approved fields whose matchable labels fold onto ``labels``.

    A clash is reported, never resolved: silently preferring one field would make
    the same phrase mean different things in different questions.
    """
    proposed = {_label_key(label) for label in labels if _label_key(label)}
    if not proposed:
        return []
    conflicts = []
    for other in others:
        if other["field_id"] == field_id:
            continue
        if str(other.get("status") or "").strip().lower() != "approved":
            continue
        shared = proposed & _field_label_keys(other)
        if shared:
            conflicts.append({"field_id": other["field_id"], "labels": sorted(shared)})
    return conflicts


def _governed_field_payload(field: dict) -> dict:
    """What the Owner UI may see about one discovered field."""
    return {
        "field_id": field["field_id"],
        "header": field["header"],
        "kind": field["kind"],
        "status": field["status"],
        "reason": field["reason"],
        "label_ar": field["label_ar"],
        "label_en": field["label_en"],
        "role": field["role"],
        "aggregation": field["aggregation"],
        "unit": field["unit"],
        "aliases": field["aliases"],
        "review_note": field["review_note"],
        "reviewed_by": field["reviewed_by"],
        "reviewed_at": field["reviewed_at"],
        "rows": field["rows"],
        "non_null": field["non_null"],
        "distinct_count": field["distinct_count"],
        "coverage": field["coverage"],
        # Discovery, approval and availability are three different things and
        # the interface must be able to show them separately.
        "discovered": bool(field["field_id"]),
        # Computed by the same rule the registry uses, so the Owner panel can
        # never claim a field is analysable when the registry skips it.
        "available_for_analysis": field_usage(field) is not None,
    }


@router.get("/owner/fields")
def owner_fields(principal: Principal = Depends(require_owner())):
    """Discovered source fields with their approval state. Owner only."""
    service = _service()
    fields = [_governed_field_payload(field) for field in service.repository.source_fields()]
    counts: dict[str, int] = {}
    for field in fields:
        counts[field["status"]] = counts.get(field["status"], 0) + 1
    return {
        "fields": fields,
        "counts": counts,
        "allowed": {
            "statuses": sorted(_FIELD_STATUSES),
            "roles": sorted(_FIELD_ROLES),
            "aggregations": sorted(_FIELD_AGGS),
        },
    }


@router.patch("/owner/fields/{field_id}")
def update_owner_field(
    field_id: str,
    payload: FieldGovernanceRequest,
    principal: Principal = Depends(require_owner()),
):
    """Approve, reject or relabel one discovered field. Owner only.

    Every value is validated here, independently of the interface: an approved
    metric must name an aggregation the registry can execute, an identifier may
    not become a measure, and labels/aliases are bounded.
    """
    service = _service()
    known = {field["field_id"]: field for field in service.repository.source_fields()}
    field = known.get(field_id)
    if field is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "FIELD_NOT_FOUND", "message": "الحقل غير موجود في الكتالوج."},
        )

    status = str(payload.status or "").strip().lower()
    if status not in _FIELD_STATUSES:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_STATUS", "message": "حالة اعتماد غير صالحة."},
        )
    role = str(payload.role or "").strip().lower()
    if role not in _FIELD_ROLES:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_ROLE", "message": "دور دلالي غير صالح."},
        )
    aggregation = str(payload.aggregation or "").strip().upper()
    if aggregation and aggregation not in _FIELD_AGGS:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_AGGREGATION", "message": "عملية تجميع غير معتمدة."},
        )

    label_ar = str(payload.label_ar or "").strip()[:80]
    label_en = str(payload.label_en or "").strip()[:80]
    unit = str(payload.unit or "").strip()[:24]
    review_note = str(payload.review_note or "").strip()[:240]
    aliases: list[str] = []
    for raw in payload.aliases[:12]:
        alias = str(raw or "").strip()[:60]
        if alias and alias not in aliases:
            aliases.append(alias)

    if status == "approved":
        kind = str(field["kind"] or "").strip().lower()
        if kind in ("identifier", "constant"):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "FIELD_NOT_APPROVABLE",
                    "message": "لا يمكن اعتماد حقل معرّف أو ثابت كبعد أو مقياس.",
                },
            )
        if not role:
            role = "dimension"
        if role == "metric":
            # A measure must be a number *and* name an operation: choosing an
            # aggregation on a text column does not make it a metric.
            if kind != "numeric":
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "INVALID_ROLE",
                        "message": "لا يُعتمد المقياس إلا على حقل رقمي.",
                    },
                )
            if aggregation not in _FIELD_AGGS:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "AGGREGATION_REQUIRED",
                        "message": "اعتماد مقياس رقمي يتطلب اختيار عملية تجميع صريحة.",
                    },
                )
        elif role == "dimension":
            if kind != "categorical":
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "INVALID_ROLE",
                        "message": "لا يُعتمد البعد التصنيفي إلا على حقل نصي مصنَّف.",
                    },
                )
            if aggregation:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "INVALID_ROLE",
                        "message": "البعد التصنيفي لا يقبل عملية تجميع.",
                    },
                )
        conflicts = _label_conflicts(
            field_id, [label_ar, label_en, *aliases], known.values()
        )
        if conflicts:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "ALIAS_CONFLICT",
                    "message": "هذه التسمية أو هذا الاسم البديل مستخدم بالفعل في حقل معتمد آخر.",
                    "conflicts": conflicts,
                },
            )

    service.repository.update_source_field_governance(
        field_id,
        status=status,
        role=role,
        aggregation=aggregation,
        label_ar=label_ar,
        label_en=label_en,
        unit=unit,
        aliases=aliases,
        review_note=review_note,
        reviewed_by=principal.subject,
    )
    service.repository.audit(
        action="owner.field.review",
        subject=field_id,
        outcome="SUCCESS",
        user_key=principal.subject,
        detail={"status": status, "role": role, "aggregation": aggregation},
        strict=True,
    )
    service.refresh_registry()
    from intelligence.nlu.catalog import clear_cache as clear_catalog_cache

    clear_catalog_cache()
    updated = next(
        (item for item in service.repository.source_fields() if item["field_id"] == field_id),
        None,
    )
    return {
        "field": _governed_field_payload(updated) if updated else None,
        "message": "تم حفظ قرار الاعتماد.",
    }


@router.get("/owner/discovery")
def discovery(schema: str = Query(default=""), principal: Principal = Depends(require(CAP_CONFIGURE))):
    """Read-only inspection of host database objects. Approval is separate."""
    service = _service()
    adapter = service.adapter

    def _run():
        schemas = [schema] if schema else [s for s in adapter.list_schemas() if s not in ("information_schema",)][:6]
        objects = []
        for schema_name in schemas:
            for table in adapter.list_tables(schema_name):
                objects.append(table.to_dict())
        foreign_keys = []
        for schema_name in schemas:
            try:
                foreign_keys.extend(fk.to_dict() for fk in adapter.list_foreign_keys(schema_name))
            except Exception:  # noqa: BLE001 - discovery is best effort
                continue
        approved = {(o["schema"], o["name"]) for o in service.repository.approved_objects() if o["approved"]}
        for obj in objects:
            obj["approved"] = (obj["schema"], obj["name"]) in approved
        return {
            "engine": adapter.dialect,
            "schemas": schemas,
            "objects": objects[:300],
            "foreign_keys": foreign_keys[:300],
            "note": "الاستكشاف معلوماتي فقط؛ لا يمنح أي وصول.",
        }

    return _handle(_run)


@router.post("/owner/approved-objects")
def approve_objects(payload: ApprovedObjectsRequest, principal: Principal = Depends(require(CAP_CONFIGURE))):
    service = _service()
    if len(payload.objects) > 200:
        raise HTTPException(status_code=422, detail={"code": "TOO_MANY", "message": "عدد كبير من الكائنات."})
    cleaned = []
    for obj in payload.objects:
        schema_name = str(obj.get("schema") or "").strip()
        name = str(obj.get("name") or "").strip()
        if not schema_name or not name:
            continue
        cleaned.append(
            {
                "schema": schema_name[:63],
                "name": name[:63],
                "kind": str(obj.get("kind") or "table")[:16],
                "columns": obj.get("columns") or [],
                "approved": bool(obj.get("approved", True)),
            }
        )
    count = service.repository.replace_approved_objects(cleaned, approved_by=principal.subject)
    service.repository.audit(
        action="owner.objects.approve",
        subject=str(count),
        outcome="SUCCESS",
        user_key=principal.subject,
        detail={"count": count},
        strict=True,
    )
    # Approvals gate live reads, so the registry must be rebuilt immediately.
    service.refresh_registry()
    return {"approved": count}


@router.get("/owner/glossary")
def owner_business_glossary(principal: Principal = Depends(require(CAP_CONFIGURE))):
    service = _service()
    return {
        "scope": "workspace",
        "definitions": service.repository.business_glossary(include_inactive=True),
    }


@router.get("/owner/glossary/{entry_id}/revisions")
def owner_business_glossary_revisions(
    entry_id: str,
    principal: Principal = Depends(require(CAP_CONFIGURE)),
):
    service = _service()
    if not any(item["entry_id"] == entry_id for item in service.repository.business_glossary()):
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "تعريف القاموس غير موجود."})
    return {"entry_id": entry_id, "revisions": service.repository.business_glossary_revisions(entry_id)}


@router.post("/owner/glossary")
def approve_business_glossary_definition(
    payload: BusinessGlossaryDefinitionRequest,
    principal: Principal = Depends(require(CAP_CONFIGURE)),
):
    service = _service()
    registry = service.engine.registry
    dataset_id = payload.source_dataset.strip()
    dimension_id = payload.canonical_dimension.strip()
    from intelligence.planner import DIMENSION_TO_REGISTRY

    public_dimensions = {value: key for key, value in DIMENSION_TO_REGISTRY.items()}
    public_dimension = public_dimensions.get(dimension_id, dimension_id)
    registry_dimension = DIMENSION_TO_REGISTRY.get(public_dimension, dimension_id)
    dataset = registry.dataset(dataset_id)
    dimension = registry.dimension_for(dataset_id, registry_dimension) if dataset else None
    if dataset is None or dimension is None or dimension.kind != "categorical":
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_SEMANTIC_MAPPING", "message": "اختر مجموعة بيانات وبُعدًا تصنيفيًا معتمدين."},
        )
    if payload.language not in {"ar", "en"}:
        raise HTTPException(status_code=422, detail={"code": "INVALID_LANGUAGE", "message": "اللغة يجب أن تكون ar أو en."})

    if payload.entry_id and not any(
        item["entry_id"] == payload.entry_id for item in service.repository.business_glossary()
    ):
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "تعريف القاموس غير موجود."})
    aliases = list(dict.fromkeys(str(alias).strip() for alias in payload.aliases if str(alias).strip()))
    definition = service.repository.upsert_business_glossary_definition(
        entry_id=payload.entry_id,
        source_dataset=dataset_id,
        canonical_dimension=public_dimension,
        canonical_value=payload.canonical_value.strip(),
        canonical_phrase=payload.canonical_phrase.strip(),
        aliases=aliases,
        language=payload.language,
        is_active=payload.is_active,
        approved_by=principal.subject,
    )
    service.repository.audit(
        action="glossary.approve",
        subject=definition["entry_id"],
        outcome="success",
        user_key=principal.subject,
        detail={
            "revision": definition["revision"],
            "source_dataset": dataset_id,
            "canonical_dimension": public_dimension,
            "is_active": definition["is_active"],
        },
    )
    return {"scope": "workspace", "definition": definition}


# ─────────────────────────── Google OAuth ───────────────────────────
def _state_secret(service) -> str:
    return service.settings.scheduler_secret or service.settings.encryption_key or ""


def _sign_state(service) -> str:
    secret = _state_secret(service)
    if not secret:
        raise ConfigurationError(
            "Cannot start Google OAuth: INTELLIGENCE_SCHEDULER_SECRET or INTELLIGENCE_ENCRYPTION_KEY is required."
        )
    stamp = str(int(time.time()))
    signature = hmac.new(secret.encode("utf-8"), stamp.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    return base64.urlsafe_b64encode(f"{stamp}.{signature}".encode("utf-8")).decode("ascii")


def _state_hash(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def _verify_state(service, state: str) -> bool:
    secret = _state_secret(service)
    if not secret or not state:
        return False
    try:
        decoded = base64.urlsafe_b64decode(state.encode("ascii")).decode("utf-8")
        stamp, _, signature = decoded.partition(".")
        if abs(time.time() - int(stamp)) > 900:
            return False
        expected = hmac.new(secret.encode("utf-8"), stamp.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
        return hmac.compare_digest(expected, signature)
    except Exception:  # noqa: BLE001
        return False


@router.get("/owner/google/authorize-url")
def google_authorize_url(principal: Principal = Depends(require(CAP_CONFIGURE))):
    service = _service()
    settings = service.settings
    if not settings.google_oauth_configured():
        raise HTTPException(
            status_code=503,
            detail={
                "code": "GOOGLE_NOT_CONFIGURED",
                "message": "اضبط GOOGLE_CLIENT_ID و GOOGLE_CLIENT_SECRET و GOOGLE_REDIRECT_URI أولًا.",
            },
        )
    state = _sign_state(service)
    # Recorded so the callback can consume it exactly once (replay protection).
    service.repository.remember_oauth_state(_state_hash(state))
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(GOOGLE_SOURCE_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    from urllib.parse import urlencode

    return {
        "url": "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params),
        "scope": params["scope"],
        "scopes": list(GOOGLE_SOURCE_SCOPES),
        "read_only": True,
        "expires_in": 900,
    }


@router.get("/owner/google/spreadsheets")
def google_spreadsheets(
    q: str = Query(default="", max_length=100),
    page_token: str = Query(default="", max_length=400),
    principal: Principal = Depends(require(CAP_CONFIGURE)),
):
    """Owner-only spreadsheet picker: lists files with Drive read-only metadata."""
    service = _service()
    settings = service.settings
    if not settings.google_oauth_configured():
        raise HTTPException(
            status_code=503,
            detail={
                "code": "GOOGLE_NOT_CONFIGURED",
                "message": "اضبط GOOGLE_CLIENT_ID و GOOGLE_CLIENT_SECRET و GOOGLE_REDIRECT_URI أولًا.",
            },
        )
    source = service.repository.get_source("google_sheets")
    if not source or not source.get("secret_blob"):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "GOOGLE_NOT_CONNECTED",
                "message": "اربط حساب Google أولًا لعرض الجداول المتاحة.",
            },
        )
    try:
        refresh_token = decrypt_secret(source["secret_blob"])
    except ConfigurationError as exc:
        raise HTTPException(status_code=503, detail=exc.to_public()) from exc

    adapter = GoogleDriveAdapter(
        refresh_token=refresh_token, timeout_s=settings.source_http_timeout_s
    )
    return _handle(lambda: adapter.list_spreadsheets(name_contains=q, page_token=page_token))


@router.get("/owner/google/callback")
def google_callback(code: str = "", state: str = "", error: str = ""):
    """OAuth redirect target. Exchanges the code for a refresh token, encrypted."""
    service = _service()
    if error:
        return HTMLResponse(
            "<html dir='rtl'><body style='font-family:system-ui;padding:40px'>"
            "<h2>لم يتم منح الصلاحية</h2><p>يمكنك إغلاق هذه الصفحة والعودة إلى النظام.</p>"
            "</body></html>",
            status_code=400,
        )
    if not _verify_state(service, state) or not service.repository.consume_oauth_state(
        _state_hash(state)
    ):
        return HTMLResponse(
            "<html dir='rtl'><body style='font-family:system-ui;padding:40px'>"
            "<h2>طلب غير صالح</h2><p>انتهت صلاحية رابط التفويض أو أنه غير موثوق.</p>"
            "</body></html>",
            status_code=400,
        )
    if not code:
        return HTMLResponse("<h2>Missing code</h2>", status_code=400)

    settings = service.settings
    try:
        import requests

        response = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": settings.google_redirect_uri,
            },
            timeout=20,
        )
        if response.status_code != 200:
            raise ConfigurationError("Google rejected the authorization code.")
        tokens = response.json()
        refresh_token = tokens.get("refresh_token")
        if not refresh_token:
            raise ConfigurationError(
                "Google did not return a refresh token; re-run the consent flow with offline access."
            )
        existing = service.repository.get_source("google_sheets") or {}
        config = existing.get("config") or {}
        service.repository.upsert_source(
            kind="google_sheets",
            label=config.get("tab") or "google_sheets",
            config=config,
            mapping=existing.get("mapping") or {},
            secret_blob=encrypt_secret(refresh_token),
            connected_by="oauth",
        )
        service.repository.audit(
            action="owner.google.connect",
            subject="google_sheets",
            outcome="SUCCESS",
            detail={},
            strict=True,
        )
    except IntelligenceError as exc:
        log.warning("google oauth callback failed: %s", exc.code)
        return HTMLResponse(
            "<html dir='rtl'><body style='font-family:system-ui;padding:40px'>"
            f"<h2>تعذر إكمال الربط</h2><p>{exc.message}</p></body></html>",
            status_code=502,
        )

    return HTMLResponse(
        "<html dir='rtl'><body style='font-family:system-ui;padding:40px'>"
        "<h2>تم ربط Google بنجاح</h2>"
        "<p>التوكن محفوظ مشفّرًا على الخادم. يمكنك إغلاق هذه الصفحة والعودة إلى إعدادات مركز الذكاء.</p>"
        "</body></html>"
    )


# ─────────────────────────── scheduler ───────────────────────────
@router.post("/scheduler/run")
def scheduler_run(request: Request):
    """External cron target (08:00 Africa/Cairo). Not user-authenticated."""
    service = _service()
    secret = service.settings.scheduler_secret
    if not secret:
        raise HTTPException(
            status_code=503,
            detail={"code": "SCHEDULER_NOT_CONFIGURED", "message": "INTELLIGENCE_SCHEDULER_SECRET is not set."},
        )
    supplied = request.headers.get("x-intelligence-scheduler", "")
    if not hmac.compare_digest(supplied, secret):
        raise HTTPException(status_code=403, detail="Forbidden")
    outcome = _handle(lambda: service.sync(trigger="scheduled", owner="scheduler"))
    service.refresh_registry()
    return outcome.to_dict()
