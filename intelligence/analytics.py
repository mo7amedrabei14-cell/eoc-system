"""Deterministic analytics.

The engine — not the model — computes every number. Each run:

1. executes parameterized, allowlisted SQL against exactly one snapshot,
2. converts raw rows into metric results,
3. verifies the result independently where the metric allows it,
4. returns the figures with provenance and an honest status.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Callable

from intelligence import statistics as stats
from intelligence import version
from intelligence.models import Dataset, DimensionDef, MetricDef, Provenance, ResultEnvelope
from intelligence.querybuilder import SafeSQLBuilder
from intelligence.registry import (
    POST_OPERATIONS,
    VALUE_OPERATIONS,
    MetadataRegistry,
    ValidatedPlan,
)
from intelligence.status import Status, carries_numbers, copy_for

# Only COUNT and SUM can be recovered by summing group results. COUNT_DISTINCT
# cannot (a value may appear in several groups), so it is always re-queried.
ADDITIVE_AGGS = frozenset({"COUNT", "SUM"})


@dataclass
class SnapshotRef:
    snapshot_id: int
    published_at: str | None
    age_hours: float | None

    def stale(self, threshold_hours: float) -> bool:
        return self.age_hours is not None and self.age_hours > threshold_hours


class AnalyticsEngine:
    def __init__(self, adapter, registry: MetadataRegistry, settings):
        self.adapter = adapter
        self.registry = registry
        self.settings = settings
        self.builder = SafeSQLBuilder(adapter, registry)

    # ─────────────────────────── aggregate ───────────────────────────
    def run(
        self,
        validated: ValidatedPlan,
        snapshot: SnapshotRef | None,
        *,
        language: str = "ar",
        verify: bool = True,
    ) -> ResultEnvelope:
        started = time.monotonic()
        plan = validated.plan

        # A plan made only of live datasets does not need a published snapshot;
        # anything that reads a snapshot dataset does.
        live_only = bool(validated.metric_by_dataset) and all(
            (self.registry.dataset(ds) is not None and self.registry.dataset(ds).is_live)
            for ds in validated.metric_by_dataset
        )
        if snapshot is None and not live_only:
            return ResultEnvelope(
                status=Status.SOURCE_UNAVAILABLE,
                message=(
                    "لا توجد نسخة بيانات منشورة لهذا الطلب."
                    if language != "en"
                    else "No published snapshot is available for this request."
                ),
                plan=plan.to_dict(),
            )

        if not validated.runnable:
            return ResultEnvelope(
                status=validated.status,
                message=validated.message or copy_for(validated.status, language),
                plan=plan.to_dict(),
                clarifications=list(validated.clarifications),
            )

        status = Status.SUCCESS
        warnings: list[str] = []

        if snapshot is not None and not live_only and snapshot.stale(self.settings.stale_after_hours):
            status = Status.STALE_DATA
            warnings.append(
                f"البيانات من نسخة بتاريخ {snapshot.published_at} (أقدم من {self.settings.stale_after_hours:g} ساعة)."
                if language != "en"
                else f"Snapshot published {snapshot.published_at}, older than {self.settings.stale_after_hours:g}h."
            )

        metric_values: dict[str, Any] = {}
        series: list[dict] = []
        rows_scanned = 0
        fingerprints: list[str] = []
        sql_ms = 0
        datasets_used: list[str] = []

        print(f"DEBUG: validated.group_by_defs: {validated.group_by_defs}")
        print(f"DEBUG: validated.dimension_def: {validated.dimension_def}")
        dimensions = list(validated.group_by_defs)
        if not dimensions and validated.dimension_def:
            dimensions = [validated.dimension_def]

        derived_notes: list[str] = []

        for dataset_id, metrics in validated.metric_by_dataset.items():
            dataset = self.registry.dataset(dataset_id)
            if dataset is None:  # pragma: no cover - registry guarantees this
                continue
            datasets_used.append(dataset_id)

            # Statistics that no SQL dialect defines identically (median,
            # variance, percentiles, correlation) are computed exactly over the
            # values; everything else stays an aggregate in the database.
            sql_metrics = [m for m in metrics if m.operation not in VALUE_OPERATIONS]
            value_metrics = [m for m in metrics if m.operation in VALUE_OPERATIONS]
            dataset_series: list[dict] = []

            if sql_metrics:
                query = self.builder.build_aggregate(
                    validated,
                    dataset,
                    sql_metrics,
                    snapshot_id=_sid(dataset, snapshot),
                    dimension=validated.dimension_def,
                    group_dimensions=dimensions,
                    limit=min(plan.limit, self.settings.max_rows),
                    order=plan.order,
                )
                t0 = time.monotonic()
                raw = self._exec(query, dataset)
                sql_ms += int((time.monotonic() - t0) * 1000)
                fingerprints.append(query.fingerprint())
                rows_scanned += len(raw)

                if dimensions:
                    dataset_series = self._to_series(raw, sql_metrics, dimensions=validated.group_by_defs)
                else:
                    metric_values.update(self._to_metrics(raw, sql_metrics))

            if value_metrics:
                computed_series, computed_totals, value_rows, value_fingerprint = (
                    self._value_statistics(
                        validated, dataset, value_metrics, snapshot, dimensions
                    )
                )
                rows_scanned += value_rows
                fingerprints.append(value_fingerprint)
                if dimensions:
                    existing_by_key = {
                        _row_key(item, dimensions): item for item in dataset_series
                    }
                    for item in computed_series:
                        key = _row_key(item, dimensions)
                        target = existing_by_key.get(key)
                        if target is None:
                            dataset_series.append(item)
                            existing_by_key[key] = item
                        else:
                            for name, value in item.items():
                                if name not in ("dimension", "groups"):
                                    target[name] = value
                else:
                    metric_values.update(computed_totals)

            if dimensions:
                if plan.top_n is None:
                    additive = [
                        m for m in sql_metrics if m.agg.upper() in ADDITIVE_AGGS and not m.operation
                    ]
                    non_additive = [m for m in sql_metrics if m not in additive]
                    for metric in additive:
                        metric_values[metric.id] = sum(
                            float(row.get(metric.id) or 0) for row in dataset_series
                        )
                    if non_additive:
                        metric_values.update(
                            self._totals(validated, dataset, non_additive, snapshot)
                        )
                elif sql_metrics:
                    metric_values.update(self._totals(validated, dataset, sql_metrics, snapshot))

                derived_notes.extend(self._post_operations(validated, metrics, dataset_series))
                series = dataset_series
            else:
                # Without a breakdown the scope is the whole result set, so a
                # contribution is 100% of itself and a growth rate has no
                # previous period. Saying so explicitly beats a made-up number.
                for metric in metrics:
                    if metric.operation == "share":
                        metric_values[metric.id] = 100.0 if metric_values.get(metric.id) else None
                    elif metric.operation == "growth":
                        metric_values[metric.id] = None
                    elif metric.operation == "outlier":
                        metric_values[metric.id] = 0

        # A filter that matched nothing returns SQL zeros (COUNT/SUM over an empty
        # set), which must not be presented as a real zero result. Zeros are only
        # trusted after an independent row count confirms rows actually exist.
        warnings.extend(derived_notes)

        if not series and metric_values and all(
            value is None or (isinstance(value, (int, float)) and float(value) == 0)
            for value in metric_values.values()
        ):
            matched = 0
            for dataset_id in validated.metric_by_dataset:
                dataset = self.registry.dataset(dataset_id)
                if dataset is None:
                    continue
                count_query = self.builder.build_count(
                    validated, dataset, snapshot_id=_sid(dataset, snapshot)
                )
                count_rows = self._exec(count_query, dataset)
                matched += int(count_rows[0][0]) if count_rows else 0
            if matched == 0:
                return ResultEnvelope(
                    status=Status.NO_DATA,
                    message=(
                        "لا توجد صفوف مطابقة لهذا الطلب في النسخة الحالية."
                        if language != "en"
                        else "No rows match this request in the current snapshot."
                    ),
                    plan=plan.to_dict(),
                    metrics={m.id: 0 for m in validated.metrics},
                    provenance=self._provenance(
                        snapshot, validated, datasets_used, fingerprints, rows_scanned, sql_ms
                    ),
                )

        if rows_scanned == 0 and not series:
            return ResultEnvelope(
                status=Status.NO_DATA,
                message=(
                    "لا توجد صفوف مطابقة لهذا الطلب في النسخة الحالية."
                    if language != "en"
                    else "No rows match this request in the current snapshot."
                ),
                plan=plan.to_dict(),
                metrics={m.id: 0 for m in validated.metrics},
                provenance=self._provenance(
                    snapshot, validated, datasets_used, fingerprints, rows_scanned, sql_ms
                ),
            )

        if not metric_values and not series:
            return ResultEnvelope(
                status=Status.NO_DATA,
                message="لا توجد صفوف مطابقة لهذا الطلب في النسخة الحالية." if language != "en" else "No rows match this request in the current snapshot.",
                plan=plan.to_dict(),
                provenance=self._provenance(snapshot, validated, datasets_used, fingerprints, rows_scanned, sql_ms),
            )

        # ── period comparison ──
        comparison_payload = None
        if plan.comparison is not None and validated.date_range.start and validated.date_range.end:
            comparison_payload = self._compare(validated, snapshot, language)
            if comparison_payload and comparison_payload.get("deltas"):
                for metric_id, delta in comparison_payload["deltas"].items():
                    if delta.get("conflict"):
                        status = Status.DATA_CONFLICT
                        warnings.append(
                            f"تعارض في حساب {metric_id}: فرق التقريب بين النافذتين."
                            if language != "en"
                            else f"Rounding conflict while comparing {metric_id}."
                        )

        # ── verification ──
        # Dashboard tiles trade the independent cross-check for latency: the same
        # figures are recomputed on every request and never persisted, so an
        # extra aggregate per dataset buys nothing there. Question answers keep
        # the full check.
        if verify:
            verification = self._verify(validated, snapshot, metric_values, series)
        else:
            verification = {"checks": 0, "mismatches": []}
        if verification.get("mismatches"):
            status = Status.DATA_CONFLICT
            warnings.extend(verification["mismatches"])

        decimals = 2
        metric_values = {k: _round(v, decimals) for k, v in metric_values.items()}
        for row in series:
            for key, value in list(row.items()):
                if isinstance(value, (int, float)):
                    row[key] = _round(value, decimals)

        ordered_metrics = _ordered(metric_values, [m.id for m in validated.metrics])

        visualization = "none"
        if plan.intent in ("BREAKDOWN", "TREND", "COMPARISON") and series:
            visualization = "line" if plan.intent == "TREND" else "bar"
        elif not series and ordered_metrics:
            visualization = "kpi"

        message = self._message(validated, ordered_metrics, series, status, language)

        return ResultEnvelope(
            status=status,
            message=message,
            value=next(iter(ordered_metrics.values()), None) if not series else None,
            metrics=ordered_metrics,
            rows=series,
            series=series,
            comparison=comparison_payload,
            plan=plan.to_dict(),
            provenance=self._provenance(
                snapshot, validated, datasets_used, fingerprints, rows_scanned, sql_ms,
                verification=verification,
            ),
            warnings=warnings,
            visualization=visualization,
            interpretation="" if not carries_numbers(status) else "",
        )

    # ─────────────────────────── drill-down ───────────────────────────
    def drilldown(
        self,
        validated: ValidatedPlan,
        snapshot: SnapshotRef | None,
        *,
        columns: list[str] | None = None,
        limit: int = 25,
        language: str = "ar",
    ) -> ResultEnvelope:
        dataset_id = validated.dataset or next(iter(validated.metric_by_dataset), None)
        dataset = self.registry.dataset(dataset_id) if dataset_id else None
        if dataset is None:
            return ResultEnvelope(status=Status.UNSUPPORTED_METRIC, message="لا يوجد مصدر بيانات لهذا الطلب.")

        allowed_columns = set(dataset.columns) | set(dataset.columns.values())
        requested = [c for c in (columns or []) if c in allowed_columns][:20]
        if not requested:
            requested = [c for c in dataset.columns if c in allowed_columns][:12]

        query = self.builder.build_rows(
            validated, dataset, snapshot_id=_sid(dataset, snapshot), columns=requested, limit=limit
        )
        count_query = self.builder.build_count(validated, dataset, snapshot_id=_sid(dataset, snapshot))
        started = time.monotonic()
        rows = self._exec(query, dataset)
        total = self._exec(count_query, dataset)
        elapsed = int((time.monotonic() - started) * 1000)

        records = [dict(zip(requested, row)) for row in rows]
        total_rows = int(total[0][0]) if total else len(records)

        status = Status.SUCCESS
        if not records:
            status = Status.NO_DATA
        elif snapshot is not None and not dataset.is_live and snapshot.stale(self.settings.stale_after_hours):
            status = Status.STALE_DATA

        return ResultEnvelope(
            status=status,
            message=(
                f"{total_rows} سجلًا مطابقًا؛ المعروض {len(records)}."
                if language != "en"
                else f"{total_rows} matching records; showing {len(records)}."
            ),
            rows=records,
            metrics={"records_total": total_rows},
            plan=validated.plan.to_dict(),
            provenance=self._provenance(
                snapshot, validated, [dataset.id], [query.fingerprint()], total_rows, elapsed
            ),
            visualization="table",
        )

    # ─────────────────────────── execution ───────────────────────────
    def _exec(self, query, dataset: Dataset) -> list[tuple]:
        """Run a built query, using a read-only session for live datasets."""
        timeout_ms = self.settings.query_timeout_ms
        if dataset.is_live:
            readonly = getattr(self.adapter, "query_readonly", None)
            if readonly is not None:
                return readonly(query.sql, query.params, timeout_ms=timeout_ms)
        return self.adapter.query(query.sql, query.params, timeout_ms=timeout_ms)

    # ─────────────────────────── internals ───────────────────────────
    def _to_metrics(self, raw: list[tuple], metrics: list[MetricDef]) -> dict[str, Any]:
        if not raw:
            return {m.id: 0 for m in metrics if m.agg.upper() in ("COUNT", "COUNT_DISTINCT", "SUM")}
        row = raw[0]
        return {metric.id: row[index] for index, metric in enumerate(metrics)}

    def _to_series(
        self,
        raw: list[tuple],
        metrics: list[MetricDef],
        *,
        dimensions: list[DimensionDef],
    ) -> list[dict]:
        series = []
        for row in raw:
            dimension_count = len(dimensions)
            groups = {
                dimension.id: row[index]
                for index, dimension in enumerate(dimensions)
            }
            item = {"dimension": row[dimension_count - 1]}
            if dimension_count > 1:
                item["groups"] = groups
            for index, metric in enumerate(metrics):
                item[metric.id] = row[dimension_count + index]
            if len(row) > dimension_count + len(metrics):
                item["rank"] = int(row[dimension_count + len(metrics)])
            series.append(item)
        return series

    def _totals(self, validated: ValidatedPlan, dataset: Dataset, metrics: list[MetricDef], snapshot: SnapshotRef | None) -> dict:
        totals_validated = replace(
            validated,
            plan=replace(validated.plan, top_n=None, rank_scope=[]),
        )
        query = self.builder.build_aggregate(
            totals_validated,
            dataset,
            metrics,
            snapshot_id=_sid(dataset, snapshot),
            dimension=None,
            group_dimensions=[],
            limit=1,
        )
        return self._to_metrics(self._exec(query, dataset), metrics)

    # ─────────────────── derived statistics ───────────────────
    def _value_statistics(
        self,
        validated: ValidatedPlan,
        dataset: Dataset,
        metrics: list[MetricDef],
        snapshot: SnapshotRef | None,
        dimensions: list[DimensionDef],
    ) -> tuple[list[dict], dict, int, str]:
        """Compute value-based statistics per group, exactly, in Python."""
        columns: list[str] = []
        for metric in metrics:
            for column in (metric.column, metric.pair_column):
                if column and column not in columns:
                    columns.append(column)
        query = self.builder.build_value_rows(
            validated, dataset, columns=columns, snapshot_id=_sid(dataset, snapshot)
        )
        raw = self._exec(query, dataset)
        width = len(dimensions)

        groups: dict[tuple, list[dict]] = {}
        order: list[tuple] = []
        for row in raw:
            key = tuple(row[:width])
            record = {column: row[width + index] for index, column in enumerate(columns)}
            bucket = groups.get(key)
            if bucket is None:
                groups[key] = [record]
                order.append(key)
            else:
                bucket.append(record)

        if not dimensions:
            records = [record for bucket in groups.values() for record in bucket]
            return (
                [],
                {metric.id: _statistic(records, metric) for metric in metrics},
                len(raw),
                query.fingerprint() + "#values",
            )

        computed: list[dict] = []
        for key in order:
            item: dict = {"dimension": key[-1]}
            if width > 1:
                item["groups"] = {
                    dimension.id: key[index] for index, dimension in enumerate(dimensions)
                }
            for metric in metrics:
                item[metric.id] = _statistic(groups[key], metric)
            computed.append(item)
        return computed, {}, len(raw), query.fingerprint() + "#values"

    def _post_operations(
        self,
        validated: ValidatedPlan,
        metrics: list[MetricDef],
        rows: list[dict],
    ) -> list[str]:
        """Apply operations that are defined over the grouped result itself."""
        notes: list[str] = []
        for metric in metrics:
            if metric.operation not in POST_OPERATIONS or not rows:
                continue
            if metric.operation == "share":
                total = sum(float(row.get(metric.id) or 0) for row in rows)
                for row in rows:
                    value = row.get(metric.id)
                    row[metric.id] = (
                        _round(float(value) / total * 100.0, 2)
                        if total and value is not None
                        else None
                    )
                # The denominator is stated explicitly rather than implied.
                notes.append(
                    f"{metric.id}: نسبة مساهمة من إجمالي {total:g} داخل النطاق المحدد."
                )
            elif metric.operation in ("cumulative", "growth"):
                rows.sort(key=lambda row: str(row.get("dimension") or ""))
                running = 0.0
                previous: float | None = None
                for row in rows:
                    value = float(row.get(metric.id) or 0)
                    if metric.operation == "cumulative":
                        running += value
                        row[metric.id] = _round(running, 2)
                    else:
                        if previous is None or previous == 0:
                            row[metric.id] = None
                        else:
                            row[metric.id] = _round((value - previous) / previous * 100.0, 2)
                        previous = value
            elif metric.operation == "outlier":
                values = [row.get(metric.id) for row in rows]
                bounds = stats.iqr_bounds(values)
                flagged = 0
                for row in rows:
                    value = row.get(metric.id)
                    outlier = stats.is_outlier(value, bounds)
                    if outlier:
                        flagged += 1
                    row[metric.id] = 1 if outlier else 0
                if bounds is not None:
                    notes.append(
                        f"{metric.id}: كشف الشواذ بحدود IQR ({bounds[0]:g} إلى {bounds[1]:g}); عدد المجموعات الشاذة {flagged}."
                    )
        return notes

    def _compare(self, validated: ValidatedPlan, snapshot: SnapshotRef | None, language: str) -> dict | None:
        """Compare against the previous window or matching calendar-year dates."""
        from datetime import date, timedelta

        start = date.fromisoformat(validated.date_range.start)
        end = date.fromisoformat(validated.date_range.end)
        length = (end - start).days + 1
        if validated.plan.comparison and validated.plan.comparison.mode == "previous_year":
            def previous_year(value):
                try:
                    return value.replace(year=value.year - 1)
                except ValueError:
                    return value.replace(year=value.year - 1, day=28)

            prev_start = previous_year(start)
            prev_end = previous_year(end)
        else:
            prev_end = start - timedelta(days=1)
            prev_start = prev_end - timedelta(days=length - 1)

        current = {}
        previous = {}
        for dataset_id, metrics in validated.metric_by_dataset.items():
            dataset = self.registry.dataset(dataset_id)
            if dataset is None:
                continue
            query_now = self.builder.build_aggregate(
                validated, dataset, metrics, snapshot_id=_sid(dataset, snapshot), dimension=None, limit=1
            )
            current.update(self._to_metrics(self._exec(query_now, dataset), metrics))
            query_prev = self.builder.build_aggregate(
                _with_window(validated, prev_start.isoformat(), prev_end.isoformat()),
                dataset,
                metrics,
                snapshot_id=_sid(dataset, snapshot),
                dimension=None,
                limit=1,
            )
            previous.update(self._to_metrics(self._exec(query_prev, dataset), metrics))

        deltas = {}
        for metric_id, now_value in current.items():
            before = previous.get(metric_id)
            if before is None:
                continue
            try:
                change = float(now_value or 0) - float(before or 0)
            except (TypeError, ValueError):
                continue
            pct = (change / float(before) * 100.0) if before not in (None, 0) else None
            deltas[metric_id] = {
                "current": _round(now_value, 2),
                "previous": _round(before, 2),
                "absolute": _round(change, 2),
                "percent": _round(pct, 2) if pct is not None else None,
                "conflict": False,
            }
        return {
            "current_window": {"start": validated.date_range.start, "end": validated.date_range.end},
            "previous_window": {"start": prev_start.isoformat(), "end": prev_end.isoformat()},
            "deltas": deltas,
        }

    def _verify(self, validated: ValidatedPlan, snapshot: SnapshotRef, metric_values: dict, series: list[dict]) -> dict:
        """Recompute additive metrics without a breakdown and compare.

        Verification is deliberately cheap: one extra aggregate per dataset. If
        the two paths disagree, the answer is flagged as a conflict rather than
        presented as fact.
        """
        mismatches: list[str] = []
        checks = 0
        if not series:
            return {"checks": 0, "mismatches": mismatches}

        for dataset_id, metrics in validated.metric_by_dataset.items():
            dataset = self.registry.dataset(dataset_id)
            if dataset is None:
                continue
            additive = [
                m for m in metrics if m.agg.upper() in ADDITIVE_AGGS and not m.operation
            ]
            if not additive:
                continue
            totals = self._totals(validated, dataset, additive, snapshot)
            checks += 1
            for metric in additive:
                expected = metric_values.get(metric.id)
                actual = totals.get(metric.id)
                if expected is None or actual is None:
                    continue
                if abs(float(expected) - float(actual)) > 0.01:
                    mismatches.append(
                        f"تحقق {metric.id}: المجموع من التقسيم {expected} ≠ الإجمالي {actual}"
                    )
        return {"checks": checks, "mismatches": mismatches}

    def _provenance(
        self,
        snapshot: SnapshotRef | None,
        validated: ValidatedPlan,
        datasets_used: list[str],
        fingerprints: list[str],
        rows_scanned: int,
        sql_ms: int,
        *,
        verification: dict | None = None,
    ) -> Provenance:
        live_tables = [
            self.registry.dataset(ds).table
            for ds in datasets_used
            if self.registry.dataset(ds) is not None and self.registry.dataset(ds).is_live
        ]
        mode = "live" if live_tables else "snapshot"
        return Provenance(
            snapshot_id=snapshot.snapshot_id if snapshot else None,
            snapshot_published_at=snapshot.published_at if snapshot else None,
            snapshot_age_hours=snapshot.age_hours if snapshot else None,
            source_mode=mode,
            live_tables=live_tables,
            consistency_note=(
                "قراءة مباشرة من جداول تشغيلية معتمدة؛ القيمة لحظة التنفيذ وليست نسخة مجمّدة."
                if live_tables
                else ""
            ),
            datasets=datasets_used,
            metrics=[
                {
                    "id": m.id,
                    "agg": m.agg,
                    "operation": m.operation,
                    "dataset": m.dataset,
                    "label": m.labels(),
                }
                for m in validated.metrics
            ],
            filters_applied=[
                {"field": dim.id, "op": op, "value": value}
                for dim, op, value in validated.filters_resolved
            ],
            date_range=validated.date_range.to_dict(),
            rows_scanned=rows_scanned,
            sql_hash="+".join(fingerprints)[:64],
            executed_ms=sql_ms,
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            core_version=version.__version__,
            verification=verification or {},
        )

    def _message(self, validated: ValidatedPlan, metrics: dict, series: list[dict], status: Status, language: str) -> str:
        base = copy_for(status, language)
        if language == "en":
            detail = ", ".join(f"{k} = {v}" for k, v in metrics.items())
            return f"{base} {detail}".strip()
        detail = "، ".join(f"{k} = {v}" for k, v in metrics.items())
        if series:
            detail = f"{len(series)} مجموعة، " + detail
        return f"{base} {detail}".strip()


# ─────────────────────────── helpers ───────────────────────────
def _row_key(item: dict, dimensions: list[DimensionDef]) -> tuple:
    return tuple((item.get("groups") or {}).get(d.id, item.get("dimension")) for d in dimensions)


def _statistic(records: list[dict], metric: MetricDef) -> float | None:
    """One derived statistic over the records of a single group."""
    values = [record.get(metric.column) for record in records]
    operation = metric.operation
    if operation == "median":
        return _round(stats.median(values), 2)
    if operation == "variance":
        return _round(stats.variance(values), 2)
    if operation == "stdev":
        return _round(stats.stdev(values), 2)
    if operation == "percentile":
        return _round(stats.percentile(values, metric.percentile or 50.0), 2)
    if operation == "correlation":
        return _round(
            stats.pearson(values, [record.get(metric.pair_column) for record in records]), 4
        )
    return None


def _sid(dataset: Dataset, snapshot: SnapshotRef | None) -> int | None:
    """Snapshot id for a dataset: ``None`` for live reads, which never carry one."""
    if dataset.is_live:
        return None
    return snapshot.snapshot_id if snapshot else None


def _with_window(validated: ValidatedPlan, start: str, end: str) -> ValidatedPlan:
    clone = ValidatedPlan(
        plan=validated.plan,
        status=validated.status,
        dataset=validated.dataset,
        metrics=validated.metrics,
        dimensions=validated.dimensions,
        metric_by_dataset=validated.metric_by_dataset,
        dimension_def=validated.dimension_def,
        filters_resolved=validated.filters_resolved,
        date_range=validated.date_range,
        unsupported=validated.unsupported,
        clarifications=validated.clarifications,
    )
    clone.date_range = validated.date_range.__class__(
        start=start, end=end, preset=validated.date_range.preset, raw=validated.date_range.raw
    )
    return clone


def _round(value: Any, decimals: int = 2):
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        rounded = round(float(value), decimals)
        # Counts and sums are integers in SQL; returning 14 rather than 14.0 keeps
        # API payloads and UI display unambiguous.
        return int(rounded) if float(rounded).is_integer() else rounded
    return value


def _ordered(values: dict, preferred: list[str]) -> dict:
    result = {}
    for key in preferred:
        if key in values:
            result[key] = values[key]
    for key, value in values.items():
        result.setdefault(key, value)
    return result


__all__ = ["AnalyticsEngine", "SnapshotRef"]
