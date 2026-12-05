"""Deterministic SQL construction.

Rules enforced here, not by convention:

* Every identifier comes from the registry (dataset columns, dimension columns,
  metric columns). Anything else raises ``UnsafeIdentifierError``.
* Every value is bound as a parameter — string interpolation of values is a bug.
* Aggregations are a fixed set of functions, never model-supplied SQL.
* A ``snapshot_id`` predicate is mandatory, so no query can mix snapshots.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

from intelligence.errors import UnsafeIdentifierError
from intelligence.models import Dataset, DimensionDef, Filter, MetricDef
from intelligence.registry import ValidatedPlan

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass
class BuiltQuery:
    sql: str
    params: list[Any] = field(default_factory=list)
    identifiers: list[str] = field(default_factory=list)
    metric_aliases: dict[str, str] = field(default_factory=dict)
    dimension_alias: str | None = None

    def fingerprint(self) -> str:
        """Stable hash for audit logs. Stores no values, only structure."""
        payload = self.sql + "|" + ",".join(f"{k}={v}" for k, v in sorted(self.metric_aliases.items()))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def assert_identifier(name: str) -> str:
    if not name or not _IDENT_RE.match(name):
        raise UnsafeIdentifierError("element name is not a plain identifier")
    return name


class SafeSQLBuilder:
    """Builds aggregate and drill-down queries for one dataset at a time."""

    def __init__(self, adapter, registry):
        self.adapter = adapter
        self.registry = registry

    # ── helpers ──
    def _table(self, dataset: Dataset) -> str:
        # ``dataset.table`` is a logical ``schema.object`` name; the adapter owns
        # quoting and whether the prefix applies to its engine.
        schema, _, table = dataset.table.rpartition(".")
        if table:
            assert_identifier(schema or "public")
            assert_identifier(table)
        return self.adapter.table_ref(dataset.table)

    def _column(
        self,
        dataset: Dataset,
        canonical: str,
        allowed: set[str],
        table_alias: str | None = None,
    ) -> str:
        physical = dataset.physical(canonical)
        assert_identifier(physical)
        if physical not in allowed:
            # Allowed set is built from registry metadata; this catches a mapping
            # that drifted from the approved column list.
            raise UnsafeIdentifierError(f"column '{canonical}' is not in the approved column set")
        column = self.adapter.quote(physical)
        return f"{table_alias}.{column}" if table_alias else column

    def _dimension_sql(
        self,
        dataset: Dataset,
        dimension: DimensionDef,
        allowed: set[str],
        table_alias: str | None = None,
    ) -> str:
        """Column expression for a dimension, including discovered source fields.

        A field discovered after a schema refresh is stored inside a JSON object
        column; reading it needs a dialect-specific path expression, so the
        adapter supplies one. The key is a validated identifier and the column
        is resolved from the registry, so no text from the question reaches SQL.
        """
        base = self._column(dataset, dimension.column, allowed, table_alias)
        if not dimension.json_key:
            return base
        assert_identifier(dimension.json_key)
        json_text = getattr(self.adapter, "json_text", None)
        if json_text is None:
            raise UnsafeIdentifierError("this engine cannot read discovered source fields")
        return json_text(base, dimension.json_key)

    def _allowed_columns(self, dataset: Dataset) -> set[str]:
        keys = set(dataset.columns.keys()) | set(dataset.columns.values())
        keys.add(dataset.key_column)
        if not dataset.is_live:
            keys.add(dataset.snapshot_column)
        keys.add("date")
        return keys

    def _snapshot_clause(
        self,
        dataset: Dataset,
        snapshot_id: int | None,
        allowed: set[str],
        table_alias: str | None = None,
    ):
        """Snapshot scoping, or its deliberate absence for a live dataset.

        A live dataset has no snapshot column at all, so adding one would either
        fail or (worse) silently filter on an operational column that happens to
        be named ``snapshot_id``. The two modes are mutually exclusive by
        construction, and a caller that passes the wrong combination gets an
        error instead of a plausible-looking number.
        """
        if dataset.is_live:
            if snapshot_id is not None:
                raise UnsafeIdentifierError(
                    f"live dataset '{dataset.id}' cannot be scoped to a snapshot"
                )
            return [], []
        if snapshot_id is None:
            raise UnsafeIdentifierError(
                f"snapshot dataset '{dataset.id}' requires a snapshot id"
            )
        column = self._column(dataset, dataset.snapshot_column, allowed, table_alias)
        return [f"{column} = %s"], [snapshot_id]

    def _agg_sql(
        self,
        metric: MetricDef,
        dataset: Dataset,
        allowed: set[str],
        table_alias: str | None = None,
    ) -> tuple[str, list[Any]]:
        """One metric expression plus the parameters it needs, if any."""
        agg = metric.agg.upper()
        if metric.operation == "conditional":
            col = self._column(dataset, metric.condition_column, allowed, table_alias)
            operator = {
                "gt": ">",
                "gte": ">=",
                "lt": "<",
                "lte": "<=",
                "eq": "=",
            }.get(metric.condition_op)
            if operator is None:
                raise UnsafeIdentifierError("unapproved condition operator")
            # COUNT(*) matching the predicate; the threshold is bound, never
            # interpolated.
            return (
                f"SUM(CASE WHEN {col} {operator} %s THEN 1 ELSE 0 END)",
                [metric.condition_value],
            )
        if agg == "RAW":
            raise UnsafeIdentifierError(
                "RAW metrics are computed by the engine and cannot be aggregated in SQL"
            )
        if agg == "COUNT":
            if metric.column in ("", "*"):
                return "COUNT(*)", []
            return f"COUNT({self._column(dataset, metric.column, allowed, table_alias)})", []
        if agg == "COUNT_DISTINCT":
            return (
                f"COUNT(DISTINCT {self._column(dataset, metric.column, allowed, table_alias)})",
                [],
            )
        if metric.json_key:
            assert_identifier(metric.json_key)
            base_col = self._column(dataset, metric.column or "extras", allowed, table_alias)
            json_text = getattr(self.adapter, "json_text", None)
            if json_text is None:
                raise UnsafeIdentifierError("this engine cannot read discovered source fields")
            extracted = json_text(base_col, metric.json_key)
            col = f"CAST({extracted} AS REAL)"
        else:
            col = self._column(dataset, metric.column, allowed, table_alias)
        if agg in ("SUM", "AVG", "MIN", "MAX"):
            inner = f"{agg}({col})"
            # SUM over an empty set is a legitimate zero; AVG/MIN/MAX stay NULL
            # so "no data" is distinguishable from "zero".
            return (f"COALESCE({inner}, 0)" if agg == "SUM" else inner), []
        raise UnsafeIdentifierError(f"unapproved aggregation '{agg}'")

    def _from_clause(
        self,
        dataset: Dataset,
        validated: ValidatedPlan,
    ) -> tuple[str, dict[str, str]]:
        requested_dimensions = list(validated.group_by_defs)
        if not requested_dimensions and validated.dimension_def:
            requested_dimensions.append(validated.dimension_def)
        requested_dimensions.extend(item[0] for item in validated.filters_resolved)
        external = {
            dimension.dataset
            for dimension in requested_dimensions
            if dimension.dataset != dataset.id
        }
        if not external:
            return f"FROM {self._table(dataset)}", {dataset.id: ""}
        if len(external) != 1:
            raise UnsafeIdentifierError("a query may join only one approved dimension dataset")

        target_id = next(iter(external))
        relationship = next(
            (
                item
                for item in self.registry.relationships
                if item.left_dataset == dataset.id
                and item.right_dataset == target_id
                and item.cardinality in ("many_to_one", "one_to_one")
                and item.join_type in ("INNER", "LEFT")
            ),
            None,
        )
        target = self.registry.dataset(target_id)
        if relationship is None or target is None:
            raise UnsafeIdentifierError("no safe approved relationship for the requested dimension")

        source_allowed = self._allowed_columns(dataset)
        target_allowed = self._allowed_columns(target)
        source_key = self._column(dataset, relationship.left_column, source_allowed, "base")
        target_key = self._column(target, relationship.right_column, target_allowed, "related")
        from_sql = (
            f"FROM {self._table(dataset)} AS base "
            f"{relationship.join_type} JOIN {self._table(target)} AS related "
            f"ON {source_key} = {target_key}"
        )
        return from_sql, {dataset.id: "base", target_id: "related"}

    def _where(
        self,
        dataset: Dataset,
        validated: ValidatedPlan,
        snapshot_id: int | None,
        allowed: set[str],
        aliases: dict[str, str] | None = None,
    ):
        aliases = aliases or {}
        base_alias = aliases.get(dataset.id) or None
        clauses, params = self._snapshot_clause(dataset, snapshot_id, allowed, base_alias)

        date_dim_present = "date" in dataset.columns or "date" in set(dataset.columns.values())
        dr = validated.date_range
        if dr.start and dr.end and date_dim_present:
            col = self._column(dataset, "date", allowed, base_alias)
            clauses.append(f"{col} >= %s AND {col} <= %s")
            params.extend([dr.start, dr.end])

        for dim, op, value in validated.filters_resolved:
            # A cross-filter (e.g. branch) may live on another dataset's dimension;
            # resolve it to this dataset's equivalent before touching SQL.
            effective = self.registry.dimension_for(dataset.id, dim.id) or dim
            dimension_dataset = self.registry.dataset(effective.dataset)
            dimension_allowed = (
                self._allowed_columns(dimension_dataset)
                if dimension_dataset is not None
                else allowed
            )
            col = self._dimension_sql(
                dimension_dataset or dataset,
                effective,
                dimension_allowed,
                aliases.get(effective.dataset) or None,
            )
            if op == "eq":
                clauses.append(f"{col} = %s")
                params.append(value)
            elif op == "ne":
                clauses.append(f"({col} <> %s OR {col} IS NULL)")
                params.append(value)
            elif op == "in":
                placeholders = ", ".join(["%s"] * len(value))
                clauses.append(f"{col} IN ({placeholders})")
                params.extend(value)
            elif op == "not_in":
                placeholders = ", ".join(["%s"] * len(value))
                clauses.append(f"({col} NOT IN ({placeholders}) OR {col} IS NULL)")
                params.extend(value)
            elif op == "gte":
                clauses.append(f"{col} >= %s")
                params.append(value)
            elif op == "lte":
                clauses.append(f"{col} <= %s")
                params.append(value)
            elif op == "contains":
                clauses.append(f"{col} LIKE %s")
                params.append(f"%{value}%")
            elif op == "is_null":
                clauses.append(f"{col} IS NULL")
            elif op == "not_null":
                clauses.append(f"{col} IS NOT NULL")
            else:  # pragma: no cover - registry blocks this first
                raise UnsafeIdentifierError("unapproved operator")

        # A metric may declare columns that must be present for the number to
        # mean anything (e.g. a service count with no recorded value). These are
        # still allowlisted identifiers, never values.
        for col_name in metric_required_nulls(validated, dataset, self):
            clauses.append(f"{col_name} IS NOT NULL")

        # A live dataset with no filters has no predicates at all: emitting
        # "WHERE" with an empty clause list would be a syntax error.
        if not clauses:
            return "", params
        return " WHERE " + " AND ".join(clauses), params

    # ── public API ──
    def build_aggregate(
        self,
        validated: ValidatedPlan,
        dataset: Dataset,
        metrics: list[MetricDef],
        *,
        snapshot_id: int | None = None,
        dimension: DimensionDef | None = None,
        group_dimensions: list[DimensionDef] | None = None,
        limit: int = 500,
        order: str = "desc",
    ) -> BuiltQuery:
        allowed = self._allowed_columns(dataset)
        aliases: dict[str, str] = {}
        select_parts: list[str] = []
        from_sql, table_aliases = self._from_clause(dataset, validated)
        dimensions_to_group = []
        if group_dimensions is not None:
            dimensions_to_group = list(group_dimensions)
        elif validated.group_by_defs:
            dimensions_to_group = list(validated.group_by_defs)
        elif dimension is not None:
            dimensions_to_group = [dimension]

        dimension_columns: list[str] = []
        dimension_expressions: list[str] = []

        for index, group_dimension in enumerate(dimensions_to_group):
            dimension_dataset = self.registry.dataset(group_dimension.dataset)
            dimension_allowed = (
                self._allowed_columns(dimension_dataset)
                if dimension_dataset is not None
                else allowed
            )
            dim_col = self._dimension_sql(
                dimension_dataset or dataset,
                group_dimension,
                dimension_allowed,
                table_aliases.get(group_dimension.dataset) or None,
            )
            alias = "dim" if len(dimensions_to_group) == 1 else f"dim{index}"
            dimension_columns.append(alias)
            dimension_expressions.append(dim_col)
            select_parts.append(f"{dim_col} AS {alias}")

        select_params: list[Any] = []
        metric_aliases: dict[str, str] = {}
        for index, metric in enumerate(metrics):
            alias = f"m{index}"
            metric_aliases[alias] = metric.id
            expression, expression_params = self._agg_sql(
                metric, dataset, allowed, table_aliases.get(dataset.id) or None
            )
            select_parts.append(f"{expression} AS {alias}")
            select_params.extend(expression_params)

        where_sql, params = self._where(
            dataset, validated, snapshot_id, allowed, table_aliases
        )
        # SELECT parameters precede WHERE parameters in statement order.
        params = select_params + params
        sql = f"SELECT {', '.join(select_parts)} {from_sql}{where_sql}"

        if dimensions_to_group:
            sql += " GROUP BY " + ", ".join(dimension_expressions)

        top_n = validated.plan.top_n
        sort_metric = validated.plan.sort_metric or metrics[0].id
        sort_alias = next(
            (alias for alias, metric_id in metric_aliases.items() if metric_id == sort_metric),
            None,
        )
        if top_n is not None:
            if not dimensions_to_group or sort_alias is None:
                raise UnsafeIdentifierError("ranked aggregation needs a grouped metric")
            partition_aliases = [
                dimension_columns[index]
                for index in range(len(validated.plan.rank_scope))
            ]
            partition_sql = (
                "PARTITION BY " + ", ".join(f"grouped.{alias}" for alias in partition_aliases)
                if partition_aliases
                else ""
            )
            direction = "DESC" if order != "asc" else "ASC"
            tie_breakers = [
                f"grouped.{alias} ASC" for alias in dimension_columns[len(partition_aliases):]
            ]
            window_order = ", ".join(
                [f"grouped.{sort_alias} {direction}", *tie_breakers]
            )
            window_partition = f"{partition_sql} " if partition_sql else ""
            window = (
                f"ROW_NUMBER() OVER ({window_partition}ORDER BY {window_order}) AS __rank"
            )
            sql = (
                f"SELECT ranked.* FROM (SELECT grouped.*, {window} "
                f"FROM ({sql}) AS grouped) AS ranked WHERE ranked.__rank <= %s"
            )
            params.append(top_n)

        if dimensions_to_group:
            if top_n is not None:
                partition_order = [
                    f"ranked.{dimension_columns[index]} ASC"
                    for index in range(len(validated.plan.rank_scope))
                ]
                ranked_order = [
                    f"ranked.{sort_alias} {'DESC' if order != 'asc' else 'ASC'}",
                    *[
                        f"ranked.{alias} ASC"
                        for alias in dimension_columns[len(partition_order):]
                    ],
                ]
                sql += " ORDER BY " + ", ".join([*partition_order, *ranked_order])
            elif all(item.kind in ("date", "month") for item in dimensions_to_group):
                sql += " ORDER BY " + ", ".join(f"{alias} ASC" for alias in dimension_columns)
            else:
                direction = "DESC" if order != "asc" else "ASC"
                sql += " ORDER BY " + ", ".join(
                    [f"{sort_alias or 'm0'} {direction}", *[f"{alias} ASC" for alias in dimension_columns]]
                )

        safe_limit = max(1, min(int(limit), 5000))
        sql += f" LIMIT {safe_limit}"

        return BuiltQuery(
            sql=sql,
            params=params,
            identifiers=list(allowed),
            metric_aliases=metric_aliases,
            dimension_alias=dimension_columns[-1] if dimension_columns else None,
        )

    def build_rows(
        self,
        validated: ValidatedPlan,
        dataset: Dataset,
        *,
        snapshot_id: int | None = None,
        columns: list[str],
        limit: int = 50,
    ) -> BuiltQuery:
        """Row-level evidence behind a KPI (drill-down)."""
        allowed = self._allowed_columns(dataset)
        selected = []
        for canonical in columns:
            selected.append(f"{self._column(dataset, canonical, allowed)} AS {assert_identifier(canonical)}")
        if not selected:
            raise UnsafeIdentifierError("drill-down needs at least one column")

        where_sql, params = self._where(dataset, validated, snapshot_id, allowed)
        safe_limit = max(1, min(int(limit), 1000))
        sql = f"SELECT {', '.join(selected)} FROM {self._table(dataset)}{where_sql} LIMIT {safe_limit}"
        return BuiltQuery(sql=sql, params=params, identifiers=list(allowed))

    def build_value_rows(
        self,
        validated: ValidatedPlan,
        dataset: Dataset,
        *,
        columns: list[str],
        snapshot_id: int | None = None,
        limit: int = 200_000,
    ) -> BuiltQuery:
        """Group labels plus raw values, for statistics SQL cannot express.

        No aggregation happens here: the engine computes the statistic exactly
        over these values. That is deliberately different from an aggregate —
        approximate or dialect-specific SQL would silently change the number.
        """
        allowed = self._allowed_columns(dataset)
        dimensions = list(validated.group_by_defs)
        if not dimensions and validated.dimension_def:
            dimensions = [validated.dimension_def]

        from_sql, table_aliases = self._from_clause(dataset, validated)
        select_parts: list[str] = []
        for index, dimension in enumerate(dimensions):
            dimension_dataset = self.registry.dataset(dimension.dataset)
            dimension_allowed = (
                self._allowed_columns(dimension_dataset)
                if dimension_dataset is not None
                else allowed
            )
            expression = self._dimension_sql(
                dimension_dataset or dataset,
                dimension,
                dimension_allowed,
                table_aliases.get(dimension.dataset) or None,
            )
            select_parts.append(f"{expression} AS dim{index}")

        for index, canonical in enumerate(columns):
            select_parts.append(
                f"{self._column(dataset, canonical, allowed, table_aliases.get(dataset.id) or None)} AS v{index}"
            )

        where_sql, params = self._where(dataset, validated, snapshot_id, allowed, table_aliases)
        safe_limit = max(1, min(int(limit), 500_000))
        sql = f"SELECT {', '.join(select_parts)} {from_sql}{where_sql}"
        if dimensions:
            sql += " ORDER BY " + ", ".join(
                f"dim{index} ASC" for index in range(len(dimensions))
            )
        sql += f" LIMIT {safe_limit}"
        return BuiltQuery(
            sql=sql,
            params=params,
            identifiers=list(allowed),
            dimension_alias=f"dim{len(dimensions) - 1}" if dimensions else None,
        )

    def build_count(
        self, validated: ValidatedPlan, dataset: Dataset, *, snapshot_id: int | None = None
    ) -> BuiltQuery:
        allowed = self._allowed_columns(dataset)
        from_sql, table_aliases = self._from_clause(dataset, validated)
        where_sql, params = self._where(
            dataset, validated, snapshot_id, allowed, table_aliases
        )
        sql = f"SELECT COUNT(*) AS n {from_sql}{where_sql}"
        return BuiltQuery(sql=sql, params=params, identifiers=list(allowed))


def metric_required_nulls(validated: ValidatedPlan, dataset: Dataset, builder: SafeSQLBuilder) -> list[str]:
    """Extra IS NOT NULL guards a metric needs to be meaningful."""
    clauses: list[str] = []
    allowed = builder._allowed_columns(dataset)
    for metric in validated.metrics:
        if metric.dataset != dataset.id:
            continue
        for canonical in metric.requires_non_null:
            clauses.append(builder._column(dataset, canonical, allowed))
    return clauses


__all__ = ["SafeSQLBuilder", "BuiltQuery", "assert_identifier", "Filter"]
