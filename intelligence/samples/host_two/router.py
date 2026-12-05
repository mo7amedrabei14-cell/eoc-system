"""HTTP surface for the second host.

The host supplies authentication; this module only enforces capabilities. With
no principal dependency wired, every request is rejected — there is no built-in
header-based or query-parameter "dev bypass" that could ever be enabled in
production.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from intelligence.contracts import CAP_ANALYZE, CAP_CONFIGURE, Principal
from intelligence.models import DateRange, Filter
from intelligence.samples.host_two.service import get_service

router = APIRouter(prefix="/api/ops-intel", tags=["ops-intel"])


def current_principal() -> Principal:
    """Placeholder: the host application must override this dependency."""
    raise HTTPException(
        status_code=401,
        detail={"code": "NO_HOST_AUTH", "message": "This host has no authentication wired."},
    )


def require(capability: str):
    def _dependency(principal: Principal = Depends(current_principal)) -> Principal:
        if not principal.can(capability):
            raise HTTPException(status_code=403, detail="Forbidden")
        return principal

    return _dependency


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None
    lang: str = "ar"


class DrillBody(BaseModel):
    metric: str
    dimension: str | None = None
    value: str | None = None
    limit: int = Field(default=20, ge=1, le=100)
    lang: str = "ar"


class ApprovalBody(BaseModel):
    objects: list[dict] = Field(default_factory=list)


def _filters(request: Request) -> list[Filter]:
    filters: list[Filter] = []
    for raw in request.query_params.getlist("filter"):
        field, _, value = raw.partition("=")
        if field.strip() and value.strip():
            filters.append(Filter(field=field.strip(), op="eq", value=value.strip()))
    return filters


@router.get("/status")
def status(principal: Principal = Depends(require(CAP_ANALYZE))):
    service = get_service()
    return {
        "host": service.host.branding(),
        "mode": "live",
        "approved_objects": service.repository.approved_object_names(),
        "datasets": list(service.registry.datasets),
    }


@router.get("/dashboard")
def dashboard(
    request: Request,
    lang: str = "ar",
    start: str | None = None,
    end: str | None = None,
    preset: str | None = None,
    principal: Principal = Depends(require(CAP_ANALYZE)),
):
    service = get_service()
    return service.engine.dashboard(
        filters=_filters(request),
        date_range=DateRange(start=start, end=end, preset=preset),
        language="en" if lang.lower().startswith("en") else "ar",
    )


@router.post("/ask")
def ask(body: AskBody, principal: Principal = Depends(require(CAP_ANALYZE))):
    service = get_service()
    return service.engine.ask(
        question=body.question,
        user_key=principal.subject,
        conversation_id=body.conversation_id,
        language="en" if body.lang.lower().startswith("en") else "ar",
    )


@router.post("/drilldown")
def drilldown(body: DrillBody, principal: Principal = Depends(require(CAP_ANALYZE))):
    service = get_service()
    return service.engine.drilldown(
        metric_id=body.metric,
        user_key=principal.subject,
        dimension=body.dimension,
        value=body.value,
        limit=body.limit,
        language="en" if body.lang.lower().startswith("en") else "ar",
    )


@router.get("/owner/approvals")
def approvals(principal: Principal = Depends(require(CAP_CONFIGURE))):
    service = get_service()
    return {"approved": service.repository.approved_objects()}


@router.post("/owner/approvals")
def set_approvals(body: ApprovalBody, principal: Principal = Depends(require(CAP_CONFIGURE))):
    service = get_service()
    cleaned = [
        {
            "schema": str(obj.get("schema") or "").strip()[:63],
            "name": str(obj.get("name") or "").strip()[:63],
            "kind": str(obj.get("kind") or "table")[:16],
        }
        for obj in body.objects
        if str(obj.get("schema") or "").strip() and str(obj.get("name") or "").strip()
    ]
    count = service.approve(cleaned, approved_by=principal.subject)
    return {"approved": count}
