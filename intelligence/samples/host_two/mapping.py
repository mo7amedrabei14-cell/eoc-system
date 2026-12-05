"""Metadata for the second host — different tables, columns and vocabulary.

A live dataset (``mode="live"``) is read directly from the operational schema.
Its columns are deliberately unlike EOC's: ``area_code`` instead of ``branch``,
``headcount`` instead of ``participants``, ``item_group`` instead of
``category_raw``. Only the mapping changes; no core module is touched.
"""

from __future__ import annotations

from intelligence.models import Dataset, DimensionDef, MetricDef

HOST_KEY = "ops_portal"
INSTALLATION_ID = "host2"
NAMESPACE = "ops_intel"

DATASETS = (
    Dataset(
        id="engagements",
        label_ar="الأنشطة الميدانية",
        label_en="Field engagements",
        table="ops.engagements",
        key_column="engagement_id",
        columns={
            "district": "area_code",
            "activity": "activity_kind",
            "attendees": "headcount",
            "partner": "partner_code",
            "month": "period_month",
            "date": "held_on",
            "notes": "field_notes",
        },
        mode="live",
    ),
    Dataset(
        id="contributions",
        label_ar="مساهمات الشركاء",
        label_en="Partner contributions",
        table="ops.contributions",
        key_column="contribution_id",
        columns={
            "district": "area_code",
            "item": "item_group",
            "units": "units",
            "date": "booked_on",
        },
        mode="live",
    ),
    Dataset(
        id="partners",
        label_ar="دليل الشركاء",
        label_en="Partner directory",
        # A database VIEW, to prove live reads work through views too.
        table="ops.partner_directory",
        key_column="partner_code",
        columns={"region": "region_name", "partner": "partner_name"},
        mode="live",
    ),
)

DIMENSIONS = (
    DimensionDef("district", "المنطقة", "District", "engagements", "district", description="منطقة التنفيذ"),
    DimensionDef("activity", "نوع النشاط", "Activity kind", "engagements", "activity"),
    DimensionDef("partner", "الشريك", "Partner", "engagements", "partner", group="partnership"),
    DimensionDef("period", "الشهر", "Month", "engagements", "month", kind="month", description="شهر التنفيذ"),
    DimensionDef("contribution_district", "منطقة المساهمة", "Contribution district", "contributions", "district"),
    DimensionDef("item", "بند المساهمة", "Item group", "contributions", "item", group="partnership"),
    DimensionDef("region", "إقليم الشريك", "Partner region", "partners", "region", group="partnership"),
)

METRICS = (
    MetricDef("engagements_total", "عدد الأنشطة", "Engagements", "engagements", "COUNT", "*", unit="count"),
    MetricDef("attendees_total", "إجمالي الحضور", "Attendees", "engagements", "SUM", "attendees", unit="people"),
    MetricDef(
        "contributions_total", "إجمالي المساهمات", "Contributions", "contributions", "SUM", "units", unit="units"
    ),
    MetricDef(
        "partners_total", "عدد الشركاء", "Partners", "partners", "COUNT_DISTINCT", "partner", unit="organisations"
    ),
)

TERMINOLOGY = {
    "engagement": "نشاط ميداني",
    "contribution": "مساهمة شريك",
    "attendee": "حاضر",
}

SYNONYM_HINTS = {
    "engagements_total": ("أنشطة", "نشاط", "الأنشطة", "engagements", "activities"),
    "attendees_total": ("حضور", "الحضور", "attendees", "headcount"),
    "contributions_total": ("مساهمات", "المساهمات", "contributions"),
    "partners_total": ("شركاء", "الشركاء", "partners"),
}

DIMENSION_HINTS = {
    "district": ("منطقة", "المنطقة", "مناطق", "district"),
    "activity": ("نوع النشاط", "activity"),
    "period": ("شهري", "شهر", "monthly", "trend"),
    "item": ("بند", "بنود", "item"),
    "region": ("إقليم", "region"),
    "partner": ("شريك", "partner"),
}

# A district filter reaches the contributions dataset through its own district
# dimension. It deliberately does NOT reach the partner directory: a district is
# not a region, and pretending otherwise would produce a wrong number.
FILTER_ALIASES = {"district": {"contributions": "contribution_district"}}

DASHBOARD_KPIS = ("engagements_total", "attendees_total", "contributions_total", "partners_total")

DASHBOARD_CHARTS = (
    {
        "id": "engagements_by_activity",
        "dataset": "engagements",
        "metric": "engagements_total",
        "dimension": "activity",
        "chart": "bar",
        "title_ar": "الأنشطة حسب النوع",
        "title_en": "Engagements by activity",
    },
    {
        "id": "contributions_by_item",
        "dataset": "contributions",
        "metric": "contributions_total",
        "dimension": "item",
        "chart": "bar",
        "title_ar": "المساهمات حسب البند",
        "title_en": "Contributions by item",
    },
)
