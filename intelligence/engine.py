"""Engine facade.

The single entry point hosts call. It wires an adapter, an approved-metadata
registry, a repository and a language interpreter into:

* a fixed dashboard payload (5 KPIs + 2 charts, cross-filterable),
* a natural-language question path (plan -> validate -> execute -> verify),
* row-level drill-down behind any figure,
* status/provenance for every answer.
"""

from __future__ import annotations

import copy
import threading
import time
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from typing import Any, Callable

from intelligence.analytics import AnalyticsEngine, SnapshotRef
from intelligence.errors import PlanValidationError
from intelligence.models import DateRange, Filter, QueryPlan, ResultEnvelope
from intelligence.registry import MetadataRegistry
from intelligence.settings import EngineSettings
from intelligence.status import Status, copy_for


class RateLimiter:
    """Per-user sliding window, process-local (fallback only)."""

    def __init__(self, per_minute: int):
        self.per_minute = max(1, per_minute)
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and now - bucket[0] > 60:
                bucket.popleft()
            if len(bucket) >= self.per_minute:
                return False
            bucket.append(now)
            return True


class SharedRateLimiter:
    """Per-user limit shared through the namespace database.

    Counting in the database makes the budget meaningful with several workers or
    hosts, which a process-local window cannot do. If the namespace write fails
    the limiter degrades to the in-memory window instead of blocking analytics.
    """

    def __init__(self, repository, per_minute: int):
        self.repository = repository
        self.per_minute = max(1, per_minute)
        self.fallback = RateLimiter(per_minute)
        self.shared = False

    def allow(self, key: str) -> bool:
        try:
            allowed = self.repository.rate_limit_hit(key, self.per_minute)
            self.shared = True
            return allowed
        except Exception:  # noqa: BLE001 - never fail closed on infra trouble
            self.shared = False
            return self.fallback.allow(key)


STATUS_PRECEDENCE = {
    Status.SOURCE_UNAVAILABLE: 100,
    Status.UNSUPPORTED_METRIC: 90,
    Status.DATA_CONFLICT: 80,
    Status.AMBIGUOUS_REQUEST: 70,
    Status.INSUFFICIENT_DATA: 60,
    Status.NO_DATA: 50,
    Status.STALE_DATA: 40,
    Status.SUCCESS: 10,
}


def _worst(statuses: list[Status]) -> Status:
    if not statuses:
        return Status.SUCCESS
    return max(statuses, key=lambda s: STATUS_PRECEDENCE.get(s, 0))


def _merge_provenance(items: list):
    """Combine per-dataset provenance into one record for the dashboard."""
    if not items:
        return None
    base = items[0]
    datasets: list[str] = []
    metrics: list[dict] = []
    filters_applied: list[dict] = []
    for item in items:
        for dataset in item.datasets:
            if dataset not in datasets:
                datasets.append(dataset)
        metrics.extend(item.metrics)
        for applied in item.filters_applied:
            if applied not in filters_applied:
                filters_applied.append(applied)
    live_tables: list[str] = []
    consistency_notes: list[str] = []
    for item in items:
        for table in item.live_tables:
            if table not in live_tables:
                live_tables.append(table)
        if item.consistency_note and item.consistency_note not in consistency_notes:
            consistency_notes.append(item.consistency_note)
    base.datasets = datasets
    base.metrics = metrics
    base.filters_applied = filters_applied
    base.live_tables = live_tables
    base.source_mode = "live" if live_tables else base.source_mode
    base.consistency_note = " ".join(consistency_notes)
    base.rows_scanned = sum(item.rows_scanned for item in items)
    base.executed_ms = sum(item.executed_ms for item in items)
    base.sql_hash = "+".join(item.sql_hash for item in items if item.sql_hash)[:64]
    base.verification = {
        "checks": sum((item.verification or {}).get("checks", 0) for item in items),
        "mismatches": [m for item in items for m in (item.verification or {}).get("mismatches", [])],
    }
    return base


def _phrase_variants(values: tuple[str, ...]) -> set[str]:
    variants = {value.casefold() for value in values}
    for value in values:
        variants.add(value.encode("utf-8").decode("latin-1").casefold())
    return variants


def _current_plan_defines_emergency(plan: dict | None) -> bool:
    if not isinstance(plan, dict):
        return False
    values = _phrase_variants(("\u0637\u0627\u0631\u0626", "\u0637\u0627\u0631\u0626\u0629"))
    for analysis in plan.get("analyses", []):
        for item in analysis.get("filters", []):
            if (
                item.get("dimension") == "activity_classification"
                and any(str(value).casefold() in values for value in item.get("values", []))
            ):
                return True
    return False


def _question_defines_emergency(question: str) -> bool:
    import re

    text = (question or "").casefold()
    emergency_terms = _phrase_variants((
        "\u0637\u0627\u0631\u0626",
        "\u0637\u0627\u0631\u0626\u0629",
        "\u0637\u0648\u0627\u0631\u0626",
    ))
    classification_terms = _phrase_variants((
        "\u062a\u0635\u0646\u064a\u0641 \u0627\u0644\u0646\u0634\u0627\u0637",
        "\u062a\u0635\u0646\u064a\u0641 \u0646\u0634\u0627\u0637",
    ))
    definition_terms = _phrase_variants((
        "\u064a\u0639\u0646\u064a",
        "\u062a\u0639\u0646\u064a",
        "\u0647\u0648",
        "\u0647\u064a",
        "\u0627\u0644\u0645\u0642\u0635\u0648\u062f",
        "\u062a\u0639\u0631\u064a\u0641",
    ))
    has_emergency = bool(re.search(r"\b(?:emergency|emergencies)\b", text)) or any(
        term in text for term in emergency_terms
    )
    has_classification = bool(re.search(r"activity[\s_]+classification", text)) or any(
        term in text for term in classification_terms
    )
    has_definition = bool(re.search(r"\b(?:means|defined\s+as|refers\s+to|is|are)\b", text)) or any(
        term in text for term in definition_terms
    )
    has_value = has_emergency or bool(re.search(r"\burgent\b", text))
    return has_emergency and has_classification and has_definition and has_value


def _append_api_filters(plan: dict, filters: list[Filter] | None) -> list[dict]:
    if not filters:
        return []
    from intelligence.planner import DIMENSION_TO_REGISTRY

    registry_to_semantic = {
        registry_id: public_id
        for public_id, registry_id in DIMENSION_TO_REGISTRY.items()
    }
    unsupported = []
    for request_filter in filters:
        semantic = registry_to_semantic.get(request_filter.field)
        if semantic == "task_date" or request_filter.op not in ("eq", "in"):
            unsupported.append(
                {
                    "phrase": request_filter.field,
                    "reason_code": "unsupported_capability",
                }
            )
            continue
        if not semantic:
            unsupported.append(
                {
                    "phrase": request_filter.field,
                    "reason_code": "unsupported_dimension",
                }
            )
            continue
        raw_values = (
            request_filter.value
            if request_filter.op == "in" and isinstance(request_filter.value, list)
            else [request_filter.value]
        )
        values = [str(value) for value in raw_values if value is not None]
        if not values:
            unsupported.append(
                {
                    "phrase": request_filter.field,
                    "reason_code": "unsupported_capability",
                }
            )
            continue
        for analysis in plan["analyses"]:
            analysis["filters"].append(
                {"dimension": semantic, "operator": "in", "values": values}
            )
    return unsupported


def _mark_emergency_unresolved(plan: dict, question: str, language: str, catalog: dict) -> dict:
    updated = dict(plan)
    analyses = [dict(analysis) for analysis in plan.get("analyses", [])]
    phrase_candidates = _phrase_variants(("\u0627\u0644\u0645\u0647\u0627\u0645 \u0627\u0644\u0637\u0627\u0631\u0626\u0629", "emergency task"))
    phrase_term = next((term for term in phrase_candidates if term in question.casefold()), None)
    if phrase_term:
        start = question.casefold().find(phrase_term)
        phrase = question[start : start + len(phrase_term)]
    else:
        phrase = "emergency task" if language == "en" else "\u0627\u0644\u0645\u0647\u0627\u0645 \u0627\u0644\u0637\u0627\u0631\u0626\u0629"
    affected = []
    for analysis in analyses:
        if "task_count" not in analysis.get("metrics", []):
            continue
        analysis["unresolved_concepts"] = list(analysis.get("unresolved_concepts", []))
        concept = {
            "phrase": phrase,
            "reason_code": "undefined_business_definition",
        }
        if concept not in analysis["unresolved_concepts"]:
            analysis["unresolved_concepts"].append(concept)
        affected.append(analysis["id"])
    updated["analyses"] = analyses
    updated["status"] = "unsupported" if plan.get("unsupported_items") else "clarification_needed"
    updated["clarifications"] = list(plan.get("clarifications", []))
    # One specific question, anchored on the most likely dimension. The
    # clarification records that dimension so a short answer ("طارئ") is enough;
    # a different field can still be named explicitly.
    question_text = (
        "Should activity classification equal \u201cemergency\u201d? Reply "\
        "\u201cactivity classification: emergency\u201d, or name another field and value."
        if language == "en"
        else "\u0647\u0644 \u062a\u0642\u0635\u062f \u0623\u0646 \u062a\u0635\u0646\u064a\u0641 \u0627\u0644\u0646\u0634\u0627\u0637 = \u00ab\u0637\u0627\u0631\u0626\u00bb\u061f \u0627\u0643\u062a\u0628 \u00ab\u062a\u0635\u0646\u064a\u0641 \u0646\u0634\u0627\u0637: \u0637\u0627\u0631\u0626\u00bb\u060c \u0623\u0648 \u062d\u062f\u0651\u062f \u062d\u0642\u0644\u064b\u0627 \u0648\u0642\u064a\u0645\u0629 \u0623\u062e\u0631\u0649 (\u0645\u062b\u0644 \u00ab\u0646\u0648\u0639 \u0627\u0644\u0646\u0634\u0627\u0637: \u0637\u0627\u0631\u0626\u00bb)."
    )
    available_dimensions = [
        item
        for item in ("activity_type", "activity_classification")
        if any(
            isinstance(dimension, dict)
            and dimension.get("id") in (item, {"activity_classification": "activity_category"}.get(item))
            for dimension in catalog.get("dimensions", [])
        )
    ]
    emergency_concept = {"phrase": phrase, "reason_code": "undefined_business_definition"}
    replaced = False
    for clarification in updated["clarifications"]:
        if not (set(clarification.get("analysis_ids", [])) & set(affected)):
            continue
        concepts = clarification.get("concepts") or []
        if not concepts or any(
            concept.get("phrase") == phrase
            or concept.get("reason_code") == "undefined_business_definition"
            for concept in concepts
        ):
            clarification.update(
                {
                    "question": question_text,
                    "concepts": [emergency_concept],
                    "expected_type": "categorical_dimension_value",
                    "available_dimensions": available_dimensions,
                    "selected_dimension": (
                        "activity_classification"
                        if "activity_classification" in available_dimensions
                        else (available_dimensions[0] if available_dimensions else None)
                    ),
                }
            )
            replaced = True
            break
    if not replaced:
        updated["clarifications"].append(
            {
                "analysis_ids": affected,
                "question": question_text,
                "concepts": [emergency_concept],
                "expected_type": "categorical_dimension_value",
                "available_dimensions": available_dimensions,
                "selected_dimension": (
                    "activity_classification"
                    if "activity_classification" in available_dimensions
                    else (available_dimensions[0] if available_dimensions else None)
                ),
            }
        )
    return updated


def _planner_nonexecution_answer(plan: dict, language: str) -> dict:
    clarifications = plan["clarifications"]
    unsupported_items = plan["unsupported_items"]
    if plan["status"] == "unsupported":
        status = Status.UNSUPPORTED_METRIC.value
        unknown_dimension = next(
            (
                item.get("phrase")
                for item in unsupported_items
                if isinstance(item, dict) and item.get("reason_code") == "unsupported_dimension"
            ),
            None,
        )
        if unknown_dimension:
            message = (
                "لا يوجد بُعد معتمد باسم «" + str(unknown_dimension) + "»؛ لم يُنفّذ أي تحليل. "
                "جرّب الفرع أو تصنيف النشاط أو نوع النشاط أو التصنيف الخدمي."
                if language != "en"
                else "There is no approved dimension named \u201c" + str(unknown_dimension) + "\u201d; no analyses were executed. "
                "Try branch, activity classification, activity type or service category."
            )
        else:
            message = (
                "الطلب يتضمن عنصرًا غير مدعوم؛ لم يُنفّذ أي تحليل."
                if language != "en"
                else "The request includes an unsupported item; no analyses were executed."
            )
    else:
        status = Status.AMBIGUOUS_REQUEST.value
        message = (
            clarifications[0]["question"]
            if clarifications
            else ("حدّد السؤال التحليلي المطلوب." if language != "en" else "Specify the analysis you want.")
        )
    return {
        "status": status,
        "planner_status": plan["status"],
        "message": message,
        "metrics": {},
        "rows": [],
        "series": [],
        "comparison": None,
        "plan": plan,
        "planner_plan": plan,
        "analyses": [
            {
                "id": item["id"],
                "intent": item["intent"],
                "plan": item,
                "result": None,
            }
            for item in plan["analyses"]
        ],
        "clarifications": [item["question"] for item in clarifications],
        "clarification_details": clarifications,
        "unsupported_items": unsupported_items,
        "provenance": None,
        "warnings": [],
        "visualization": "none",
        "interpretation": "",
    }


def _provider_unavailable_answer(plan: dict, language: str) -> dict:
    message = (
        "خدمة التخطيط غير متاحة الآن. احتُفظ بالخطة والسياق كما هما؛ أعد المحاولة للمتابعة."
        if language != "en"
        else "The planning service is unavailable. Your plan and context were preserved; retry to continue."
    )
    return {
        "status": Status.PROVIDER_UNAVAILABLE.value,
        "planner_status": plan.get("status"),
        "message": message,
        "retryable": True,
        "metrics": {},
        "rows": [],
        "series": [],
        "comparison": None,
        "plan": plan,
        "planner_plan": plan,
        "analyses": [
            {
                "id": item["id"],
                "intent": item["intent"],
                "plan": item,
                "result": None,
            }
            for item in plan.get("analyses", [])
        ],
        "clarifications": [item["question"] for item in plan.get("clarifications", [])],
        "clarification_details": plan.get("clarifications", []),
        "unsupported_items": plan.get("unsupported_items", []),
        "provenance": None,
        "warnings": [],
        "visualization": "none",
        "interpretation": "",
    }


def _planner_execution_answer(plan: dict, analyses: list[dict], language: str) -> dict:
    statuses = [
        Status(item["result"]["status"])
        for item in analyses
        if item.get("result") and item["result"].get("status") in Status._value2member_map_
    ]
    overall_status = _worst(statuses).value if statuses else Status.SUCCESS.value
    if len(analyses) == 1:
        answer = dict(analyses[0]["result"])
        answer.update(
            {
                "planner_status": "ready",
                "planner_plan": plan,
                "analyses": analyses,
                "clarifications": [],
                "clarification_details": [],
                "unsupported_items": [],
            }
        )
        return answer

    failed = next(
        (
            item["result"]
            for item in analyses
            if item.get("result")
            and item["result"].get("status") not in (Status.SUCCESS.value, Status.STALE_DATA.value)
        ),
        None,
    )
    return {
        "status": overall_status,
        "planner_status": "ready",
        "message": (
            failed.get("message")
            if failed
            else (
                f"تم تنفيذ {len(analyses)} تحليلات."
                if language != "en"
                else f"Executed {len(analyses)} analyses."
            )
        ),
        "metrics": {},
        "rows": [],
        "series": [],
        "comparison": None,
        "plan": plan,
        "planner_plan": plan,
        "analyses": analyses,
        "clarifications": [],
        "clarification_details": [],
        "unsupported_items": [],
        "provenance": None,
        "warnings": [
            warning
            for item in analyses
            for warning in (item.get("result") or {}).get("warnings", [])
        ],
        "visualization": "none",
        "interpretation": "",
    }


class DashboardCache:
    """Bounded TTL cache for composed dashboard payloads.

    A chart click re-runs the same composed query for every user interaction, so
    the second and later clicks in one window would repeat identical SQL. The
    key includes the authorized scope, the registry version and the snapshot id,
    so a cache entry can never cross users, survive a schema change, or outlive
    the published data it was computed from.
    """

    def __init__(self, ttl_seconds: float = 20.0, max_entries: int = 128):
        self.ttl = max(0.0, float(ttl_seconds))
        self.max_entries = max(1, int(max_entries))
        self._items: "OrderedDict[tuple, tuple[float, dict]]" = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: tuple) -> dict | None:
        if self.ttl <= 0:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                self.misses += 1
                return None
            stored_at, payload = entry
            if now - stored_at > self.ttl:
                self._items.pop(key, None)
                self.misses += 1
                return None
            self._items.move_to_end(key)
            self.hits += 1
            return payload

    def set(self, key: tuple, payload: dict) -> None:
        if self.ttl <= 0:
            return
        with self._lock:
            self._items[key] = (time.monotonic(), payload)
            self._items.move_to_end(key)
            while len(self._items) > self.max_entries:
                self._items.popitem(last=False)

    def invalidate(self) -> None:
        with self._lock:
            self._items.clear()

    def stats(self) -> dict:
        with self._lock:
            return {
                "entries": len(self._items),
                "hits": self.hits,
                "misses": self.misses,
                "ttl_seconds": self.ttl,
            }


class IntelligenceEngine:
    def __init__(
        self,
        *,
        adapter,
        registry: MetadataRegistry,
        repository,
        settings: EngineSettings,
        interpreter=None,
        drilldown_columns: dict[str, list[str]] | None = None,
        adapter_status=None,
        kpi_order: tuple[str, ...] | None = None,
        chart_specs: tuple[dict, ...] | None = None,
        installation_id: str = "default",
    ):
        self.adapter = adapter
        self.registry = registry
        self.repository = repository
        self.settings = settings
        self.interpreter = interpreter
        self.analytics = AnalyticsEngine(adapter, registry, settings)
        self.drilldown_columns = drilldown_columns or {}
        self.adapter_status = adapter_status
        self.kpi_order = tuple(kpi_order or registry.default_metrics())
        self.chart_specs = tuple(chart_specs or ())
        self.installation_id = installation_id
        self.limiter = SharedRateLimiter(repository, settings.rate_limit_per_minute)
        self.dashboard_cache = DashboardCache(
            ttl_seconds=getattr(settings, "dashboard_cache_ttl_s", 120.0),
            max_entries=getattr(settings, "dashboard_cache_max_entries", 128),
        )
        # A query to the host database can cost hundreds of milliseconds per
        # round trip, so the four independent aggregates behind one dashboard
        # compose are issued concurrently. Worker threads are persistent, which
        # also keeps their database connections warm between requests.
        self._executor_lock = threading.Lock()
        self._dash_executor: ThreadPoolExecutor | None = None
        self._snapshot_lock = threading.Lock()
        self._snapshot_cached_value: tuple[int, float, tuple[Any, dict]] | None = None

    def _executor(self) -> ThreadPoolExecutor:
        with self._executor_lock:
            if self._dash_executor is None:
                self._dash_executor = ThreadPoolExecutor(
                    max_workers=4, thread_name_prefix="intel-dashboard"
                )
            return self._dash_executor

    def _snapshot_cached(self) -> tuple[SnapshotRef | None, dict]:
        """Published snapshot pointer, cached for a very short window.

        The pointer changes only when a sync publishes, which is rare relative to
        dashboard requests, but the lookup is a full round trip. The tiny TTL
        keeps a filtered click from paying for it while never hiding a newly
        published snapshot for long.
        """
        ttl = float(getattr(self.settings, "snapshot_lookup_ttl_s", 2.0))
        now = time.monotonic()
        epoch_getter = getattr(self.repository, "publication_epoch", None)
        epoch = epoch_getter() if callable(epoch_getter) else 0
        with self._snapshot_lock:
            cached = self._snapshot_cached_value
            if (
                cached is not None
                and cached[0] == epoch
                and now - cached[1] <= ttl
            ):
                ref, info = cached[2]
                return ref, copy.deepcopy(info)
        value = self._snapshot()
        with self._snapshot_lock:
            self._snapshot_cached_value = (epoch, now, (value[0], copy.deepcopy(value[1])))
        return value

    # ─────────────────────────── snapshot ───────────────────────────
    def _snapshot(self) -> tuple[SnapshotRef | None, dict]:
        record = self.repository.latest_published()
        if record is None:
            last = self.repository.latest_any()
            return None, {
                "status": "MISSING",
                "last_attempt": last.to_dict() if last else None,
            }
        age_hours = None
        if record.published_at:
            try:
                published = datetime.fromisoformat(str(record.published_at))
                if published.tzinfo is None:
                    published = published.replace(tzinfo=timezone.utc)
                age_hours = round(
                    (datetime.now(timezone.utc) - published).total_seconds() / 3600.0, 2
                )
            except (TypeError, ValueError):
                age_hours = None
        ref = SnapshotRef(
            snapshot_id=record.snapshot_id,
            published_at=record.published_at,
            age_hours=age_hours,
        )
        return ref, {
            "status": record.status,
            "snapshot_id": record.snapshot_id,
            "published_at": record.published_at,
            "row_counts": record.row_counts,
            "age_hours": age_hours,
            "is_stale": ref.stale(self.settings.stale_after_hours),
        }

    def _no_snapshot(self, language: str, intent: str = "") -> dict:
        return {
            "status": Status.SOURCE_UNAVAILABLE.value,
            "message": (
                "لا توجد نسخة بيانات منشورة بعد. يحتاج المالك إلى توصيل المصدر وتشغيل مزامنة."
                if language != "en"
                else "No published snapshot yet. The owner needs to connect the source and run a sync."
            ),
            "snapshot": self._snapshot()[1],
            "intent": intent,
        }

    # ─────────────────────────── catalog / status ───────────────────────────
    def catalog(self, language: str = "ar") -> dict:
        return {
            "installation": self.installation_id,
            "metrics": self.registry.catalog(language)["metrics"],
            "dimensions": self.registry.catalog(language)["dimensions"],
            "kpis": list(self.kpi_order),
            "charts": list(self.chart_specs),
            "date_presets": self.registry.catalog(language)["date_presets"],
        }

    def status(self) -> dict:
        snapshot, snapshot_info = self._snapshot()
        last = self.repository.latest_any()
        source = self.repository.get_source()
        quality = {}
        if snapshot:
            quality = self.repository.finding_summary(snapshot.snapshot_id)
        if self.interpreter is not None and hasattr(self.interpreter, "diagnostics"):
            llm_status = self.interpreter.diagnostics()
        else:
            configured_providers = [
                {"provider": provider.key, "model": getattr(provider, "model", None)}
                for provider in getattr(self.interpreter, "providers", [])
            ]
            llm_status = {
                "configured": bool(configured_providers),
                "configured_providers": configured_providers,
                "provider": getattr(self.interpreter, "key", "not_tested"),
                "model": None,
                "connection_status": "not_tested" if configured_providers else "unconfigured",
                "fallback_active": not bool(configured_providers),
            }
        return {
            "engine": self.adapter_status.to_public() if self.adapter_status else {"engine": self.adapter.dialect},
            "settings": self.settings.to_public(),
            "snapshot": snapshot_info,
            "last_run": last.to_dict() if last else None,
            "source": (
                {
                    "kind": source["kind"],
                    "label": source["label"],
                    "config": {k: v for k, v in source["config"].items() if k not in ("api_key",)},
                    "has_secret": source["has_secret"],
                    "is_active": source["is_active"],
                    "updated_at": source["updated_at"],
                    "mapping": source["mapping"],
                }
                if source
                else None
            ),
            "quality": quality,
            "registry": {
                "metrics": len(self.registry.metrics),
                "dimensions": len(self.registry.dimensions),
                "datasets": list(self.registry.datasets),
            },
            "llm": llm_status,
            "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    # ─────────────────────────── dashboard ───────────────────────────
    def dashboard(
        self,
        *,
        filters: list[Filter] | None = None,
        date_range: DateRange | None = None,
        language: str = "ar",
        scope: str = "shared",
        use_cache: bool = True,
    ) -> dict:
        started = time.monotonic()
        filters = list(filters or [])
        date_range = date_range or DateRange()
        snapshot, snapshot_info = self._snapshot_cached()
        cache_key = self._dashboard_cache_key(
            filters, date_range, language, scope, snapshot_info
        )
        if use_cache:
            cached = self.dashboard_cache.get(cache_key)
            if cached is not None:
                payload = copy.deepcopy(cached)
                payload["performance"] = {
                    "total_ms": int((time.monotonic() - started) * 1000),
                    "cache": "hit",
                }
                return payload
        # A dashboard made only of live datasets has no snapshot to wait for.
        required_datasets = [
            self.registry.metric(metric_id).dataset
            for metric_id in self.kpi_order
            if self.registry.metric(metric_id) is not None
        ] + [spec["dataset"] for spec in self.chart_specs]
        needs_snapshot = any(
            self.registry.dataset(dataset_id) is not None
            and not self.registry.dataset(dataset_id).is_live
            for dataset_id in required_datasets
        )
        if snapshot is None and needs_snapshot:
            return self._no_snapshot(language, intent="DASHBOARD")

        statuses: list[Status] = []

        # Cross-filtering is resolved per dataset: a filter only reaches a dataset
        # that has an equivalent dimension. Each figure therefore reports exactly
        # which filters shaped it instead of silently ignoring unrelated ones.
        def applicable(dataset_id: str, items: list[Filter]) -> list[Filter]:
            return [f for f in items if self.registry.dimension_for(dataset_id, f.field) is not None]

        metric_datasets: dict[str, list[str]] = {}
        for metric_id in self.kpi_order:
            metric = self.registry.metric(metric_id)
            if metric is not None:
                metric_datasets.setdefault(metric.dataset, []).append(metric_id)

        kpi_values: dict[str, Any] = {}
        kpi_statuses: dict[str, Status] = {}
        kpi_scope: dict[str, list[str]] = {}
        group_envelopes = []

        def run_kpi_group(dataset_id: str, metric_ids: list[str]):
            dataset_filters = applicable(dataset_id, filters)
            group_plan = QueryPlan(
                intent="KPI_SUMMARY",
                metrics=metric_ids,
                dataset=dataset_id,
                filters=dataset_filters,
                date_range=date_range,
                language=language,
            )
            validated = self.registry.validate_plan(group_plan, settings=self.settings)
            envelope = self.analytics.run(
                validated, snapshot, language=language, verify=False
            )
            return dataset_filters, envelope

        executor = self._executor()
        kpi_futures = [
            (metric_ids, executor.submit(run_kpi_group, dataset_id, metric_ids))
            for dataset_id, metric_ids in metric_datasets.items()
        ]

        def run_chart(spec: dict):
            chart_filters = applicable(spec["dataset"], filters)
            chart_plan = QueryPlan(
                intent="BREAKDOWN",
                metrics=[spec["metric"]],
                dimension=spec["dimension"],
                dataset=spec["dataset"],
                filters=chart_filters,
                date_range=date_range,
                limit=self.settings.max_rows,
                language=language,
            )
            validated = self.registry.validate_plan(chart_plan, settings=self.settings)
            return self.analytics.run(
                validated, snapshot, language=language, verify=False
            )

        chart_futures = [executor.submit(run_chart, spec) for spec in self.chart_specs]

        for metric_ids, future in kpi_futures:
            dataset_filters, envelope = future.result()
            statuses.append(envelope.status)
            group_envelopes.append(envelope)
            for metric_id in metric_ids:
                kpi_values[metric_id] = envelope.metrics.get(metric_id)
                kpi_statuses[metric_id] = envelope.status
                kpi_scope[metric_id] = [f.field for f in dataset_filters]

        provenance = _merge_provenance([env.provenance for env in group_envelopes if env.provenance])

        kpis = []
        for metric_id in self.kpi_order:
            metric = self.registry.metric(metric_id)
            if metric is None:
                continue
            kpis.append(
                {
                    "id": metric_id,
                    "label": metric.label_ar if language != "en" else metric.label_en,
                    "value": kpi_values.get(metric_id),
                    "unit": metric.unit,
                    "description": metric.description,
                    "status": kpi_statuses.get(metric_id, Status.SUCCESS).value,
                    "dataset": metric.dataset,
                    "applied_filters": kpi_scope.get(metric_id, []),
                }
            )

        charts = []
        for spec, future in zip(self.chart_specs, chart_futures):
            envelope = future.result()
            statuses.append(envelope.status)
            series = [
                {
                    "dimension": row.get("dimension"),
                    "value": row.get(spec["metric"]),
                }
                for row in envelope.series
            ]
            charts.append(
                {
                    "id": spec["id"],
                    "title": spec.get("title_ar" if language != "en" else "title_en") or spec["id"],
                    "metric": spec["metric"],
                    "dimension": spec["dimension"],
                    "chart": spec.get("chart", "bar"),
                    "series": series,
                    "total": envelope.metrics.get(spec["metric"]),
                    "status": envelope.status.value,
                }
            )

        overall = _worst(statuses)
        payload = {
            "status": overall.value,
            "message": copy_for(overall, language),
            "snapshot": snapshot_info,
            "kpis": kpis,
            "charts": charts,
            "filters": [f.to_dict() for f in filters],
            "date_range": date_range.to_dict(),
            "provenance": provenance.to_dict() if provenance else None,
            "engine": self.adapter_status.to_public() if self.adapter_status else {"engine": self.adapter.dialect},
        }
        # An unavailable source is the one answer worth re-asking every time: it
        # can become available without any input to this request changing.
        if use_cache and overall != Status.SOURCE_UNAVAILABLE:
            self.dashboard_cache.set(cache_key, copy.deepcopy(payload))
        payload["performance"] = {
            "total_ms": int((time.monotonic() - started) * 1000),
            "cache": "miss",
        }
        return payload

    def _dashboard_cache_key(
        self,
        filters: list[Filter],
        date_range: DateRange,
        language: str,
        scope: str,
        snapshot_info: dict,
    ) -> tuple:
        return (
            self.installation_id,
            self.registry.catalog_version,
            scope,
            language,
            snapshot_info.get("snapshot_id"),
            tuple(
                sorted(
                    (str(f.field), str(f.op), repr(f.value)) for f in filters
                )
            ),
            date_range.start,
            date_range.end,
            date_range.preset,
        )

    # ─────────────────────────── ask ───────────────────────────
    def ask(
        self,
        *,
        question: str,
        user_key: str,
        conversation_id: str | None = None,
        language: str = "ar",
        filters: list[Filter] | None = None,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict:
        from intelligence.llm import (
            StructuredPlanError,
            requires_classification_clarification,
            sanitize_question,
            sanitize_conversation_history,
            validate_structured_plan,
        )
        from intelligence.planner import (
            legacy_plan_to_response,
            preserve_unchanged_analysis_ids,
            resolve_pending_categorical_clarification,
            response_to_engine_plans,
        )
        from intelligence.followup import resolve_followup, unapproved_grouping_dimension
        from intelligence.glossary import apply_approved_definitions, match_approved_definitions

        def report_progress(stage: str, **details) -> None:
            if progress_callback is not None:
                progress_callback({"stage": stage, **details})

        if not self.limiter.allow(user_key):
            return {
                "status": "RATE_LIMITED",
                "message": "عدد الطلبات كبير جدًا. انتظر دقيقة ثم أعد المحاولة.",
                "answer": None,
            }

        text, suspicious = sanitize_question(question, self.settings)
        planner_diagnostics = {
            "trace": ["input.normalized"],
            "validation_error": None,
            "glossary": "not_checked",
        }
        if not text:
            return {
                "answer": {
                    "status": Status.AMBIGUOUS_REQUEST.value,
                    "message": "اكتب سؤالًا عن البيانات.",
                },
                "conversation_id": conversation_id,
            }

        if conversation_id is None:
            conversation_id = self.repository.create_conversation(
                user_key=user_key,
                title=text[:80],
                snapshot_id=None,
            )

        catalog = dict(self.registry.catalog(language))
        planner_diagnostics["trace"].append("conversation.loaded")
        try:
            glossary_reader = getattr(self.repository, "business_glossary", None)
            glossary_definitions = glossary_reader(include_inactive=False) if callable(glossary_reader) else []
            glossary_matches = match_approved_definitions(text, glossary_definitions)
            planner_diagnostics["glossary"] = "matched" if glossary_matches else "no_approved_match"
        except Exception as exc:  # noqa: BLE001 - an unavailable glossary must never invent a mapping
            glossary_matches = []
            planner_diagnostics["glossary"] = "unavailable"
            planner_diagnostics["validation_error"] = {
                "stage": "business_glossary_lookup",
                "code": "GLOSSARY_UNAVAILABLE",
                "detail": str(exc)[:320],
            }
        catalog["approved_business_glossary"] = [
            {
                key: definition[key]
                for key in (
                    "source_dataset",
                    "canonical_dimension",
                    "canonical_value",
                    "canonical_phrase",
                    "aliases",
                    "language",
                )
                if key in definition
            }
            for definition in glossary_matches
        ]
        planner_diagnostics["trace"].append("semantic_catalog.built")
        report_progress("planning")
        history = []
        history_limit = max(2, min(60, self.settings.max_history_turns * 2))
        conversation_messages = self.repository.messages(
            conversation_id, user_key=user_key, limit=history_limit
        )
        for message in conversation_messages:
            if (
                message.get("role") == "assistant"
                and isinstance(message.get("plan"), dict)
                and message["plan"].get("schema_version") == "1.0"
            ):
                history.append(
                    {
                        "role": "assistant",
                        "current_plan": message["plan"],
                    }
                )
        history = sanitize_conversation_history(history, catalog)
        current_plan = (
            history[-1].get("current_plan")
            if history
            else None
        )
        retrying_unavailable_turn = bool(
            len(conversation_messages) >= 2
            and conversation_messages[-1].get("role") == "assistant"
            and (conversation_messages[-1].get("result") or {}).get("retryable") is True
            and conversation_messages[-2].get("role") == "user"
            and conversation_messages[-2].get("content") == text
        )

        outcome = None
        locally_resolved_plan = resolve_pending_categorical_clarification(
            current_plan,
            text,
            catalog,
        )
        locally_followed_plan = (
            resolve_followup(text, current_plan, catalog)
            if locally_resolved_plan is None
            else None
        )
        if locally_resolved_plan is not None:
            plan_dict = locally_resolved_plan
            provider_key = "local_clarification_resolver"
            provider_error = ""
            planner_diagnostics["trace"].append("conversation_clarification.resolved_locally")
        elif locally_followed_plan is not None:
            # An explicit follow-up ("استبعد الجيزة", "قسمها حسب الفرع") updates
            # only the named part of the previous plan. It is resolved locally so
            # a provider outage can never reinterpret — and lose — a valid plan.
            plan_dict = locally_followed_plan
            provider_key = "local_followup_resolver"
            provider_error = ""
            planner_diagnostics["trace"].append("conversation_followup.resolved_locally")
        elif self.interpreter is None:
            plan_dict, provider_key, provider_error = {}, "none", "no interpreter"
        else:
            outcome = self.interpreter.interpret(text, catalog, history)
            if isinstance(outcome, tuple) and len(outcome) == 3:
                plan_dict, provider_key, provider_error = outcome
            else:
                plan_dict = outcome or {}
                provider_key = getattr(self.interpreter, "key", "custom")
                provider_error = ""
            planner_diagnostics["trace"].append("planner.provider.completed")

        try:
            if not isinstance(plan_dict, dict) or plan_dict.get("schema_version") != "1.0":
                if provider_key == "heuristic":
                    plan_dict = legacy_plan_to_response(plan_dict)
            if provider_key == "provider_unavailable":
                plan_dict = current_plan
            plan_dict = validate_structured_plan(plan_dict, catalog)
            plan_dict = preserve_unchanged_analysis_ids(
                current_plan,
                plan_dict,
                catalog,
            )
            plan_dict = validate_structured_plan(plan_dict, catalog)
            before_glossary = plan_dict
            plan_dict = apply_approved_definitions(plan_dict, glossary_matches, self.registry)
            if plan_dict != before_glossary:
                planner_diagnostics["trace"].append("business_glossary.applied")
                plan_dict = validate_structured_plan(plan_dict, catalog)
            planner_diagnostics["trace"].append("structured_plan.validated")
        except (StructuredPlanError, TypeError, AttributeError) as exc:
            planner_diagnostics["validation_error"] = {
                "stage": "structured_plan_validation",
                "code": "INVALID_MODEL_OUTPUT" if provider_key not in {"heuristic", "local_clarification_resolver", "local_followup_resolver"} else "INVALID_LOCAL_PLAN",
                "detail": str(exc)[:320],
            }
            provider_error = "invalid_model_output"
            semantic_unsupported = []
            if (
                isinstance(plan_dict, dict)
                and plan_dict.get("schema_version") == "1.0"
                and isinstance(plan_dict.get("analyses"), list)
            ):
                try:
                    _, semantic_unsupported = response_to_engine_plans(
                        plan_dict,
                        self.registry,
                        self.settings,
                        language,
                    )
                except (KeyError, TypeError, AttributeError, ValueError):
                    semantic_unsupported = []
            if semantic_unsupported:
                plan_dict = {
                    "schema_version": "1.0",
                    "status": "unsupported",
                    "analyses": [],
                    "clarifications": [],
                    "unsupported_items": semantic_unsupported,
                }
            else:
                plan_dict = {
                    "schema_version": "1.0",
                    "status": "clarification_needed",
                    "analyses": [],
                    "clarifications": [
                        {
                            "analysis_ids": [],
                            "question": (
                                "تعذّر التحقق من خطة التحليل. أعد صياغة السؤال بمقياس معتمد."
                                if language != "en"
                                else "The analysis plan could not be validated. Rephrase the request using an approved metric."
                            ),
                        }
                    ],
                    "unsupported_items": [],
                }

        report_progress("validating")
        input_filter_unsupported = (
            []
            if provider_key == "provider_unavailable"
            else _append_api_filters(plan_dict, filters)
        )
        if filters and provider_key != "provider_unavailable":
            plan_dict = validate_structured_plan(plan_dict, catalog)
        if input_filter_unsupported:
            plan_dict["status"] = "unsupported"
            plan_dict["unsupported_items"].extend(input_filter_unsupported)
            plan_dict = validate_structured_plan(plan_dict, catalog)

        # A grouping field the catalog does not declare must not be dropped: an
        # executed total would answer a different question than the one asked.
        # The plan is refused before execution and the field is named.
        if (
            plan_dict.get("status") == "ready"
            and not any(item.get("group_by") for item in plan_dict.get("analyses", []))
        ):
            unknown_grouping = unapproved_grouping_dimension(text, catalog)
            if unknown_grouping:
                plan_dict["status"] = "unsupported"
                plan_dict.setdefault("unsupported_items", []).append(
                    {"phrase": unknown_grouping, "reason_code": "unsupported_dimension"}
                )
                plan_dict["clarifications"] = []
                plan_dict = validate_structured_plan(plan_dict, catalog)
                planner_diagnostics["trace"].append("grouping.unsupported_dimension")

        if (
            requires_classification_clarification(text)
            and not glossary_matches
            and not _question_defines_emergency(text)
            and not (
                isinstance(current_plan, dict)
                and current_plan.get("status") == "clarification_needed"
            )
            and provider_key != "provider_unavailable"
        ):
            plan_dict = _mark_emergency_unresolved(plan_dict, text, language, catalog)
            plan_dict = validate_structured_plan(plan_dict, catalog)
        if plan_dict.get("status") == "ready":
            planner_diagnostics["trace"].append("registry_mapping.preflight_ready")

        context_used = current_plan is not None
        prepared = []
        local_unsupported = []
        if provider_key == "provider_unavailable":
            prepared = []
        elif plan_dict["status"] == "ready":
            prepared, local_unsupported = response_to_engine_plans(
                plan_dict, self.registry, self.settings, language
            )
            if local_unsupported:
                plan_dict["status"] = "unsupported"
                plan_dict["unsupported_items"].extend(local_unsupported)
                plan_dict = validate_structured_plan(plan_dict, catalog)
            elif len(prepared) != len(plan_dict["analyses"]):
                raise PlanValidationError("planner analyses were not all validated")

        snapshot = None
        snapshot_info = None
        execution_results = []
        if provider_key == "provider_unavailable":
            answer = _provider_unavailable_answer(plan_dict, language)
        elif plan_dict["status"] == "ready":
            snapshot, snapshot_info = self._snapshot()
            if snapshot is None and not self.registry.has_live_datasets():
                unavailable = self._no_snapshot(language, intent="ASK")
                answer = {
                    **unavailable,
                    "planner_status": "ready",
                    "planner_plan": plan_dict,
                    "analyses": [
                        {
                            "id": item["analysis"]["id"],
                            "intent": item["analysis"]["intent"],
                            "plan": item["query_plan"].to_dict(),
                            "result": None,
                        }
                        for item in prepared
                    ],
                    "clarification_details": [],
                    "unsupported_items": [],
                    "warnings": [],
                }
            else:
                report_progress("executing", completed=0, total=len(prepared))
                for index, item in enumerate(prepared, start=1):
                    report_progress(
                        "analysis_started",
                        analysis_id=item["analysis"]["id"],
                        completed=index - 1,
                        total=len(prepared),
                    )
                    result = self.analytics.run(
                        item["validated"],
                        snapshot,
                        language=language,
                    ).to_dict()
                    execution_results.append(
                        {
                            "id": item["analysis"]["id"],
                            "intent": item["analysis"]["intent"],
                            "plan": item["query_plan"].to_dict(),
                            "result": result,
                        }
                    )
                    planner_diagnostics["trace"].append("local_analytics.executed")
                    report_progress(
                        "analysis_completed",
                        analysis_id=item["analysis"]["id"],
                        completed=index,
                        total=len(prepared),
                    )
                answer = _planner_execution_answer(plan_dict, execution_results, language)
        else:
            report_progress("not_executed", status=plan_dict["status"])
            answer = _planner_nonexecution_answer(plan_dict, language)

        if suspicious:
            answer.setdefault("warnings", []).append(
                "تم التعامل مع السؤال كبيانات فقط؛ لن تُنفّذ أي تعليمات مضمّنة فيه."
                if language != "en"
                else "The question was treated as data only; embedded instructions were ignored."
            )

        if provider_key == "heuristic":
            answer.setdefault("warnings", []).append(
                f"نموذج اللغة غير مستخدم في هذا الرد؛ تم تفعيل القواعد المحلية ({provider_error or 'provider_unconfigured'})."
                if language != "en"
                else f"The language model was not used for this answer; local rules are active ({provider_error or 'provider_unconfigured'})."
            )

        planner_diagnostics["trace"].append("result.presented")
        answer["planner_diagnostics"] = planner_diagnostics

        if not retrying_unavailable_turn:
            self.repository.append_message(
                conversation_id=conversation_id, user_key=user_key, role="user", content=text
            )
        self.repository.append_message(
            conversation_id=conversation_id,
            user_key=user_key,
            role="assistant",
            content=answer.get("message", ""),
            plan=plan_dict,
            result=answer,
            status=answer.get("planner_status") or answer.get("status"),
            snapshot_id=snapshot.snapshot_id if snapshot else None,
        )
        self.repository.audit(
            action="bot.ask",
            subject=conversation_id,
            outcome=answer.get("planner_status") or answer.get("status", ""),
            user_key=user_key,
            detail={
                "analysis_count": len(plan_dict.get("analyses", [])),
                "provider": provider_key,
            },
        )
        report_progress("complete", status=answer.get("planner_status") or answer.get("status", ""))
        model_id = next(
            (
                getattr(provider, "model", None)
                for provider in getattr(self.interpreter, "providers", [])
                if getattr(provider, "key", None) == provider_key
            ),
            None,
        )
        return {
            "answer": answer,
            "conversation_id": conversation_id,
            "interpreter": {
                "provider": provider_key,
                "model": model_id,
                "error": provider_error or "",
                "fallback": provider_key == "heuristic",
                "context_used": context_used,
            },
            "snapshot": snapshot_info,
        }

    def _answer_from_plan(
        self,
        *,
        plan_dict: dict,
        question: str,
        snapshot: SnapshotRef | None,
        language: str,
        filters: list[Filter],
    ) -> dict:
        if plan_dict.get("ambiguous"):
            clarifications = plan_dict.get("clarifications") or [
                "أعد صياغة السؤال مع تحديد المقياس المطلوب."
            ]
            return {
                "status": Status.AMBIGUOUS_REQUEST.value,
                "message": clarifications[0],
                "clarifications": clarifications,
                "umetrics": {},
                "metrics": {},
                "rows": [],
                "series": [],
                "comparison": None,
                "plan": {"question": question},
                "provenance": None,
                "warnings": [],
                "visualization": "none",
                "interpretation": "",
            }

        plan_dict = dict(plan_dict or {})
        plan_dict["question"] = question
        plan_dict["language"] = plan_dict.get("language") or language
        if filters:
            plan_dict["filters"] = [f.to_dict() for f in filters] + list(plan_dict.get("filters") or [])

        plan = QueryPlan.from_dict(plan_dict)
        try:
            validated = self.registry.validate_plan(plan, settings=self.settings)
        except PlanValidationError:
            return {
                "status": Status.AMBIGUOUS_REQUEST.value,
                "message": (
                    "تعذّر التحقق من خطة التحليل؛ حدّد مقياسًا وفترة ومرشحات صالحة."
                    if language != "en"
                    else "The analysis plan could not be validated; specify a supported metric, period, and filters."
                ),
                "clarifications": ["أعد صياغة السؤال باستخدام مقياس أو بُعد من الكتالوج المعتمد."],
                "metrics": {},
                "rows": [],
                "series": [],
                "comparison": None,
                "plan": {"question": question},
                "provenance": None,
                "warnings": [],
                "visualization": "none",
                "interpretation": "",
            }
        if not validated.runnable:
            return {
                "status": validated.status.value,
                "message": validated.message or copy_for(validated.status, language),
                "clarifications": list(validated.clarifications),
                "metrics": {},
                "rows": [],
                "series": [],
                "comparison": None,
                "plan": plan.to_dict(),
                "provenance": None,
                "warnings": [],
                "visualization": "none",
                "interpretation": "",
            }

        envelope: ResultEnvelope = self.analytics.run(validated, snapshot, language=plan.language)
        return envelope.to_dict()

    # ─────────────────────────── drill-down ───────────────────────────
    def drilldown(
        self,
        *,
        metric_id: str,
        user_key: str,
        dimension: str | None = None,
        value: str | None = None,
        filters: list[Filter] | None = None,
        start: str | None = None,
        end: str | None = None,
        limit: int = 25,
        language: str = "ar",
    ) -> dict:
        snapshot, snapshot_info = self._snapshot()
        drill_metric = self.registry.metric(metric_id)
        drill_dataset = self.registry.dataset(drill_metric.dataset) if drill_metric else None
        if snapshot is None and not (drill_dataset is not None and drill_dataset.is_live):
            return self._no_snapshot(language, intent="DRILLDOWN")

        plan_filters = list(filters or [])
        if dimension and value is not None:
            plan_filters.append(Filter(field=dimension, op="eq", value=value))

        plan = QueryPlan(
            intent="DRILLDOWN",
            metrics=[metric_id],
            filters=plan_filters,
            date_range=DateRange(start=start, end=end),
            limit=limit,
            language=language,
        )
        validated = self.registry.validate_plan(plan, settings=self.settings)
        if not validated.runnable:
            return {
                "status": validated.status.value,
                "message": validated.message,
                "rows": [],
                "plan": plan.to_dict(),
                "snapshot": snapshot_info,
            }

        metric = self.registry.metric(metric_id)
        dataset_id = metric.dataset if metric else (validated.dataset or "")
        envelope = self.analytics.drilldown(
            validated,
            snapshot,
            columns=self.drilldown_columns.get(dataset_id),
            limit=limit,
            language=language,
        )
        payload = envelope.to_dict()
        payload["snapshot"] = snapshot_info
        payload["metric"] = metric_id
        payload["dataset"] = dataset_id
        self.repository.audit(
            action="dashboard.drilldown",
            subject=metric_id,
            outcome=payload["status"],
            user_key=user_key,
            detail={"dimension": dimension, "value": value},
        )
        return payload
