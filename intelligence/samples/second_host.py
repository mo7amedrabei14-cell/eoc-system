"""Second sample host — reusability proof.

A deliberately different integration:

* its own physical tables (``ops.host2_missions`` / ``ops.host2_activities``),
* its own column names (``mission_code``, ``office_code``, ``beneficiary_count``…),
* its own metric/dimension ids and labels (English vocabulary),
* its own cross-filter aliases.

The core modules — ``registry``, ``querybuilder``, ``analytics``, ``engine`` —
are imported unchanged. A new customer integration is this file plus a host
adapter, nothing more.
"""

from __future__ import annotations

from intelligence.models import Dataset, DimensionDef, MetricDef, Relationship

NAMESPACE = "intelligence"

DATASETS = [
    Dataset(
        id="missions",
        label_ar="المهمات",
        label_en="Missions",
        table="ops.host2_missions",
        key_column="mission_id",
        columns={
            "snapshot_id": "snapshot_id",
            "task_row_id": "mission_id",
            "task_code": "mission_code",
            "date": "mission_date",
            "month_key": "period_key",
            "branch": "office_code",
            "level1": "theme_label",
            "participants": "beneficiary_count",
            "volunteers": "volunteer_count",
            "event_group": "batch_ref",
        },
    ),
    Dataset(
        id="activities",
        label_ar="الأنشطة",
        label_en="Activities",
        table="ops.host2_activities",
        key_column="activity_id",
        columns={
            "snapshot_id": "snapshot_id",
            "service_record_id": "activity_id",
            "task_row_id": "mission_id",
            "task_code": "mission_code",
            "date": "activity_date",
            "month_key": "period_key",
            "branch": "office_code",
            "category_raw": "activity_type",
            "count_value": "quantity",
        },
    ),
]

DIMENSIONS = [
    DimensionDef("office", "المكتب", "Office", "missions", "branch", "categorical"),
    DimensionDef("mission_date", "التاريخ", "Date", "missions", "date", "date"),
    DimensionDef("period", "الفترة", "Period", "missions", "month_key", "month"),
    DimensionDef("theme", "الموضوع", "Theme", "missions", "level1", "categorical"),
    DimensionDef("batch", "الدفعة", "Batch", "missions", "event_group", "categorical"),
    DimensionDef("activity_type", "نوع النشاط", "Activity type", "activities", "category_raw", "categorical"),
    DimensionDef("activity_period", "فترة النشاط", "Activity period", "activities", "month_key", "month"),
]

METRICS = [
    MetricDef("missions_count", "عدد المهمات", "Missions", "missions", "COUNT", "*", "missions",
              "Number of mission rows."),
    MetricDef("beneficiaries_total", "عدد المستفيدين", "Beneficiaries", "missions", "SUM",
              "participants", "people", "Sum of recorded beneficiaries."),
    MetricDef("volunteers_total", "المتطوعون", "Volunteers", "missions", "SUM", "volunteers", "people",
              "Sum of recorded volunteers."),
    MetricDef("activity_quantity_total", "إجمالي كميات الأنشطة", "Activity quantity", "activities",
              "SUM", "count_value", "units", "Sum of recorded activity quantities.",
              requires_non_null=("count_value",)),
    MetricDef("activity_records", "سجلات الأنشطة", "Activity records", "activities", "COUNT", "*", "records",
              "Number of activity rows; repeats are preserved."),
    MetricDef("distinct_offices", "عدد المكاتب", "Offices", "missions", "COUNT_DISTINCT", "branch", "offices",
              "Distinct offices."),
]

RELATIONSHIPS = [
    Relationship(
        id="activity_belongs_to_mission",
        left_dataset="activities",
        right_dataset="missions",
        left_column="task_row_id",
        right_column="task_row_id",
        cardinality="many_to_one",
        explanation="Each activity row belongs to exactly one mission row in the same snapshot.",
    ),
]

TERMINOLOGY = {
    "mission": "missions_count",
    "missions": "missions_count",
    "beneficiaries": "beneficiaries_total",
    "volunteers": "volunteers_total",
    "activity": "activity_quantity_total",
    "activities": "activity_quantity_total",
    "office": "office",
}

HINTS = {
    "missions_count": ("missions", "mission count", "number of missions"),
    "beneficiaries_total": ("beneficiaries", "beneficiary"),
    "volunteers_total": ("volunteers",),
    "activity_quantity_total": ("activity quantity",),
    "activity_records": ("activity records",),
    "distinct_offices": ("office count", "distinct offices"),
}

DIMENSION_HINTS = {
    "office": ("by office", "office"),
    "period": ("month", "monthly", "period"),
    "theme": ("theme",),
    "activity_type": ("activity type",),
}

FILTER_ALIASES = {
    "office": {"missions": "office", "activities": "office"},
    "period": {"missions": "period", "activities": "activity_period"},
}


def build_registry():
    from intelligence.registry import MetadataRegistry

    return MetadataRegistry(
        datasets=list(DATASETS),
        dimensions=list(DIMENSIONS),
        metrics=list(METRICS),
        relationships=list(RELATIONSHIPS),
        terminology=TERMINOLOGY,
        hints=HINTS,
        dimension_hints=DIMENSION_HINTS,
        filter_aliases=FILTER_ALIASES,
    )


DDL = [
    """
    CREATE TABLE IF NOT EXISTS host2_missions (
        snapshot_id INTEGER NOT NULL,
        mission_id INTEGER NOT NULL,
        mission_code TEXT,
        mission_date TEXT,
        period_key TEXT,
        office_code TEXT,
        theme_label TEXT,
        beneficiary_count INTEGER,
        volunteer_count INTEGER,
        batch_ref TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS host2_activities (
        snapshot_id INTEGER NOT NULL,
        activity_id INTEGER NOT NULL,
        mission_id INTEGER NOT NULL,
        mission_code TEXT,
        activity_date TEXT,
        period_key TEXT,
        office_code TEXT,
        activity_type TEXT,
        quantity INTEGER
    )
    """,
]
