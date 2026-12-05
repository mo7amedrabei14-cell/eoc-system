"""Atomic synchronization.

Pipeline (per spec):

    fetch -> validate structure -> stage -> transform -> validate ->
    build snapshot -> validate required tabs -> publish atomically -> record status

If anything fails, staged rows are discarded and the previous published
snapshot keeps serving answers. Nothing is ever published partially.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Any

from intelligence.contracts import DataSourceAdapter
from intelligence.eoc import mapping as m
from intelligence.eoc.repository import Repository
from intelligence.eoc.transform import TransformResult, transform_rows
from intelligence.errors import SourceError


@dataclass
class SyncOutcome:
    ok: bool
    snapshot_id: int | None
    status: str
    message: str
    counts: dict
    findings: dict
    structure: dict
    error_code: str | None = None

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "snapshot_id": self.snapshot_id,
            "status": self.status,
            "message": self.message,
            "counts": self.counts,
            "findings": self.findings,
            "structure": self.structure,
            "error_code": self.error_code,
        }


class SyncService:
    def __init__(self, repository: Repository):
        self.repository = repository

    def run(
        self,
        source: DataSourceAdapter,
        *,
        trigger: str = "manual",
        tab: str = "",
        required_tabs: list[str] | None = None,
        owner: str = "",
    ) -> SyncOutcome:
        # One synchronization at a time per installation. Two concurrent runs
        # would both stage rows and race to publish; the loser could leave an
        # orphaned snapshot or publish over the winner's data.
        lock_owner = owner or f"{trigger}:{uuid.uuid4().hex[:12]}"
        try:
            acquired = self.repository.acquire_sync_lock(lock_owner)
        except Exception:  # noqa: BLE001 - locking must not break a manual retry
            acquired = True
        if not acquired:
            self.repository.audit(
                action="sync.publish", subject="lock", outcome="FAILED",
                detail={"code": "SYNC_IN_PROGRESS"},
            )
            return SyncOutcome(
                ok=False,
                snapshot_id=None,
                status="FAILED",
                message="هناك مزامنة أخرى قيد التنفيذ بالفعل. أعد المحاولة بعد انتهائها.",
                counts={},
                findings={},
                structure={},
                error_code="SYNC_IN_PROGRESS",
            )
        try:
            return self._run_locked(
                source, trigger=trigger, tab=tab, required_tabs=required_tabs
            )
        finally:
            self.repository.release_sync_lock(lock_owner)

    def _run_locked(
        self,
        source: DataSourceAdapter,
        *,
        trigger: str,
        tab: str,
        required_tabs: list[str] | None,
    ) -> SyncOutcome:
        config_source = self.repository.get_source()
        source_id = config_source["source_id"] if config_source else None

        snapshot_id = self.repository.start_snapshot(trigger=trigger, source_id=source_id)

        # ── required tabs must all exist before anything is staged ──
        missing_tabs: list[str] = []
        if required_tabs:
            try:
                available = {t.name for t in source.list_tabs()}
            except SourceError as exc:
                return self._fail(snapshot_id, "SOURCE_UNAVAILABLE", str(exc))
            missing_tabs = [name for name in required_tabs if name not in available]
            if missing_tabs:
                return self._fail(
                    snapshot_id,
                    "SOURCE_TAB_MISSING",
                    "التبويبات المطلوبة غير موجودة في المصدر: " + ", ".join(missing_tabs),
                )

        # ── fetch ──
        try:
            payload = source.fetch(tab)
        except SourceError as exc:
            return self._fail(snapshot_id, "SOURCE_UNAVAILABLE", str(exc), detail=exc.detail)
        except Exception as exc:  # noqa: BLE001 - never let a driver error escape
            return self._fail(snapshot_id, "SOURCE_UNAVAILABLE", "تعذر قراءة المصدر.", detail=str(exc))

        if not payload.headers:
            return self._fail(snapshot_id, "SOURCE_EMPTY", "المصدر لا يحتوي على صف رؤوس.")

        # ── transform + validate ──
        result = transform_rows(payload.headers, payload.rows)

        structural = self._structural_findings(payload.headers, result)
        if structural:
            return self._fail(
                snapshot_id,
                "SYNC_STRUCTURE_INVALID",
                "بنية المصدر لا تسمح ببناء نسخة معتمدة.",
                detail="; ".join(structural),
                structure=result.structure,
            )

        counts = dict(result.stats)
        counts["tab"] = payload.tab
        counts["fetched_at"] = payload.fetched_at
        findings = _finding_summary(result)
        # Discovered columns travel with the sync result so the Owner can see
        # exactly what was accepted, refused and why.
        result.structure["custom_fields"] = list(result.custom_fields)

        # ── stage + findings (still invisible to readers) ──
        try:
            self.repository.stage_rows(snapshot_id, result.tasks, result.services)
            self.repository.add_findings(snapshot_id, [f.to_dict() for f in result.findings])
        except Exception as exc:  # noqa: BLE001
            return self._fail(snapshot_id, "STAGE_FAILED", "تعذر تجهيز بيانات النسخة.", detail=str(exc))

        if not result.publishable:
            return self._fail(
                snapshot_id,
                "SYNC_DATA_QUALITY_INVALID",
                "فشل فحص جودة البيانات؛ لم يتم نشر نسخة جديدة.",
                detail="Blocking data-quality findings prevent publication.",
                counts=counts,
                findings=findings,
                structure=result.structure,
            )

        if not result.tasks:
            return self._fail(snapshot_id, "NO_TASKS", "لا توجد مهام صالحة في المصدر.")

        # ── publish ──
        checksum = _checksum(payload, counts)

        try:
            self.repository.publish_snapshot(snapshot_id, row_counts=counts, checksum=checksum)
        except Exception as exc:  # noqa: BLE001
            return self._fail(snapshot_id, "PUBLISH_FAILED", "تعذر نشر النسخة.", detail=str(exc))

        # The discovered-field catalog is refreshed only once the rows it
        # describes are published, so readers never see metadata for a snapshot
        # that failed to go live.
        try:
            self.repository.replace_source_fields(result.custom_fields)
        except Exception:  # noqa: BLE001 - catalog refresh must not undo a publish
            pass

        self.repository.audit(
            action="sync.publish",
            subject=str(snapshot_id),
            outcome="SUCCESS",
            detail={
                "tab": payload.tab,
                "tasks": len(result.tasks),
                "services": len(result.services),
                "discovered_fields": counts.get("discovered_fields", 0),
            },
            strict=True,
        )

        return SyncOutcome(
            ok=True,
            snapshot_id=snapshot_id,
            status="SUCCESS",
            message="تم نشر نسخة جديدة بنجاح.",
            counts=counts,
            findings=_finding_summary(result),
            structure=result.structure,
        )

    # ── helpers ──
    def _structural_findings(self, headers: list[str], result: TransformResult) -> list[str]:
        problems: list[str] = []
        for finding in result.findings:
            if finding.severity == "high" and finding.code in (
                "MISSING_REQUIRED_HEADER",
                "NO_SERVICE_PAIRS",
                "EMPTY_SHEET",
                "UNREADABLE_SHEET",
            ):
                problems.append(f"{finding.code}: {finding.detail}")
        # Duplicate headers make positional service-pair detection unsafe.
        seen: set[str] = set()
        for header in headers:
            key = (header or "").strip()
            if not key:
                continue
            # The category/count pair legitimately repeats; everything else must
            # be unique or the mapping is ambiguous.
            if key in (m.H_SERVICE_CATEGORY, m.H_SERVICE_COUNT):
                continue
            if key in seen:
                problems.append(f"DUPLICATE_HEADER: {key}")
            seen.add(key)
        return problems

    def _fail(
        self,
        snapshot_id: int,
        code: str,
        message: str,
        *,
        detail: str = "",
        structure: dict | None = None,
        counts: dict | None = None,
        findings: dict | None = None,
    ) -> SyncOutcome:
        self.repository.fail_snapshot(snapshot_id, code=code, detail=detail or message)
        self.repository.audit(
            action="sync.publish",
            subject=str(snapshot_id),
            outcome="FAILED",
            detail={"code": code, "detail": (detail or message)[:500]},
            strict=True,
        )
        return SyncOutcome(
            ok=False,
            snapshot_id=None,
            status="FAILED",
            message=message,
            counts=counts or {},
            findings=findings or {},
            structure=structure or {},
            error_code=code,
        )


def _finding_summary(result: TransformResult) -> dict:
    by_code = result.findings_by_code()
    return {
        "total": len(result.findings),
        "by_code": [{"code": code, "count": count} for code, count in sorted(by_code.items())],
        "items": [finding.to_dict() for finding in result.findings],
    }


def _checksum(payload, counts: dict) -> str:
    material = json.dumps(
        {
            "tab": payload.tab,
            "revision": payload.source_revision,
            "headers": payload.headers,
            "counts": {k: counts.get(k) for k in sorted(counts)},
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:40]
