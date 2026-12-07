"""EOC analytical mapping.

This is host-specific (allowed): it names the logical datasets, metrics and
dimensions for the EOC system and supplies business terminology. The core never
imports this module.

Wording matters here as much as math. ``service_counts_total`` is the sum of
recorded service counts — it is never described as unique beneficiaries.
"""

from __future__ import annotations

from intelligence.models import Dataset, DimensionDef, MetricDef, Relationship

NAMESPACE = "intelligence"

# ── source headers (Arabic) ──────────────────────────────────────────────
H_TASK_CODE = "كود الغرفة"
H_DATE = "التاريخ"
H_MONTH = "الشهر"
H_BRANCH = "الفرع"
H_LEVELS = (
    "تصنيف النشاط",
    "نوع النشاط",
    "تفاصيل النشاط",
    "النوع",
    "اسم النوع",
    "نوع الحدث",
)
H_SERVICE_CATEGORY = "تصنيف المستفيدين"
H_SERVICE_COUNT = "عدد المستفيدين"
H_VOLUNTEERS = "عدد المتطوعين"
H_NON_VOLUNTEERS = "عدد غير المتطوعين"
H_PARTICIPANTS = "عدد المشاركين"
H_INDIRECT = "مستفيد غير مباشر"
H_NOTES = "ملاحظات"
H_TASK_DETAIL = "اسم المهمة بالتفصيل"

REQUIRED_HEADERS = (H_TASK_CODE, H_DATE, H_BRANCH)

# ── datasets ─────────────────────────────────────────────────────────────
TASK_COLUMNS = {
    "task_row_id": "task_row_id",
    "task_code": "task_code",
    "date": "date",
    "month_key": "month_key",
    "month_raw": "month_raw",
    "branch": "branch",
    "level1": "level1",
    "level2": "level2",
    "level3": "level3",
    "level4": "level4",
    "level5": "level5",
    "level6": "level6",
    "task_detail": "task_detail",
    "volunteers": "volunteers",
    "non_volunteers": "non_volunteers",
    "participants": "participants",
    "indirect_beneficiaries": "indirect_beneficiaries",
    "notes_raw": "notes_raw",
    "event_group": "event_group",
    "extras": "extras",
    "raw": "raw",
}

SERVICE_COLUMNS = {
    "service_record_id": "service_record_id",
    "task_row_id": "task_row_id",
    "task_code": "task_code",
    "date": "date",
    "month_key": "month_key",
    "branch": "branch",
    "slot_index": "slot_index",
    "category_raw": "category_raw",
    "count_value": "count_value",
    "raw": "raw",
}

DATASETS = [
    Dataset(
        id="tasks",
        label_ar="المهام",
        label_en="Tasks",
        table=f"{NAMESPACE}.fact_tasks",
        key_column="task_row_id",
        columns=TASK_COLUMNS,
    ),
    Dataset(
        id="services",
        label_ar="سجلات الخدمات",
        label_en="Service records",
        table=f"{NAMESPACE}.fact_services",
        key_column="service_record_id",
        columns=SERVICE_COLUMNS,
    ),
]

# ── dimensions ───────────────────────────────────────────────────────────
DIMENSIONS = [
    DimensionDef("branch", "الفرع", "Branch", "tasks", "branch", "categorical",
                 "الفرع المسجل للمهمة"),
    DimensionDef("date", "التاريخ", "Date", "tasks", "date", "date",
                 "تاريخ تنفيذ المهمة (ISO)"),
    DimensionDef("month", "الشهر", "Month", "tasks", "month_key", "month",
                 "شهر التنفيذ بصيغة YYYY-MM مشتق من التاريخ"),
    DimensionDef("activity_category", "تصنيف النشاط", "Activity category", "tasks", "level1", "categorical",
                 "المستوى الأول من هرمية النشاط"),
    DimensionDef("activity_type", "نوع النشاط", "Activity type", "tasks", "level2", "categorical",
                 "المستوى الثاني من هرمية النشاط"),
    DimensionDef("activity_detail", "تفاصيل النشاط", "Activity detail", "tasks", "level3", "categorical",
                 "المستوى الثالث من هرمية النشاط"),
    DimensionDef("activity_kind", "النوع", "Kind", "tasks", "level4", "categorical",
                 "المستوى الرابع من هرمية النشاط"),
    DimensionDef("kind_name", "اسم النوع", "Kind name", "tasks", "level5", "categorical",
                 "المستوى الخامس من هرمية النشاط"),
    DimensionDef("event_type", "نوع الحدث", "Event type", "tasks", "level6", "categorical",
                 "المستوى السادس من هرمية النشاط (ليس كود تجميع الحدث)"),
    DimensionDef("event_group", "مجموعة الحدث", "Event group", "tasks", "event_group", "categorical",
                 "كود تجميع الحدث المأخوذ من عمود الملاحظات"),
    DimensionDef("task_code", "كود المهمة", "Task code", "tasks", "task_code", "categorical",
                 "كود الغرفة — معرّف المهمة"),
    DimensionDef("task_detail", "اسم المهمة", "Task detail", "tasks", "task_detail", "categorical",
                 "وصف المهمة بالتفصيل"),
    DimensionDef("service_category", "تصنيف الخدمة", "Service category", "services", "category_raw", "categorical",
                 "تصنيف المستفيدين كما ورد في المصدر لكل سجل خدمة"),
    DimensionDef("service_date", "تاريخ الخدمة", "Service date", "services", "date", "date",
                 "تاريخ المهمة المرتبطة بسجل الخدمة"),
    DimensionDef("service_month", "شهر الخدمة", "Service month", "services", "month_key", "month",
                 "شهر تقديم الخدمة بصيغة YYYY-MM"),
    DimensionDef("service_branch", "فرع الخدمة", "Service branch", "services", "branch", "categorical",
                 "فرع المهمة التي قُدمت فيها الخدمة"),
    DimensionDef("service_task_code", "كود مهمة الخدمة", "Service task code", "services", "task_code", "categorical",
                 "كود المهمة المرتبطة بسجل الخدمة"),
]

# ── metrics ──────────────────────────────────────────────────────────────
METRICS = [
    MetricDef("tasks_count", "عدد المهام", "Tasks", "tasks", "COUNT", "*", "tasks",
              "عدد صفوف المهام في النسخة الحالية. قد يتضمن تكرارًا في كود المهمة إذا وُجد في المصدر."),
    MetricDef("distinct_task_codes", "عدد أكواد المهام المختلفة", "Distinct task codes", "tasks",
              "COUNT_DISTINCT", "task_code", "tasks",
              "عدد أكواد الغرف المختلفة — أدق من عدد الصفوف عند وجود تكرار."),
    MetricDef("participants_total", "عدد المشاركين", "Participants", "tasks", "SUM", "participants", "people",
              "مجموع عدد المشاركين كما هو مسجل في المصدر."),
    MetricDef("volunteers_total", "عدد المتطوعين", "Volunteers", "tasks", "SUM", "volunteers", "people",
              "مجموع المتطوعين."),
    MetricDef("non_volunteers_total", "عدد غير المتطوعين", "Non-volunteers", "tasks", "SUM", "non_volunteers",
              "people", "مجموع غير المتطوعين."),
    MetricDef("indirect_beneficiaries_total", "المستفيدون غير المباشرين", "Indirect beneficiaries", "tasks",
              "SUM", "indirect_beneficiaries", "people",
              "مقياس منفصل تمامًا ولا يُضاف إلى أعداد الخدمات."),
    MetricDef("avg_participants_per_task", "متوسط المشاركين للمهمة", "Average participants per task", "tasks",
              "AVG", "participants", "people", "متوسط عدد المشاركين في المهمة."),
    MetricDef("event_groups_count", "عدد مجموعات الأحداث", "Event groups", "tasks", "COUNT_DISTINCT",
              "event_group", "groups", "عدد أكواد الأحداث المختلفة (من عمود الملاحظات)."),
    MetricDef("service_counts_total", "إجمالي أعداد الخدمات المقدمة", "Total recorded service counts", "services",
              "SUM", "count_value", "services",
              "مجموع الأعداد المسجلة للخدمات المقدمة — وليس عدد الأشخاص الفريدين.",
              requires_non_null=("count_value",)),
    MetricDef("service_records_total", "مرات تقديم الخدمات", "Service records", "services", "COUNT", "*", "records",
              "عدد سجلات الخدمة — كل تصنيف/عدد مسجل يُحتسب سجلًا مستقلًا."),
    MetricDef("distinct_service_categories", "عدد تصنيفات الخدمات", "Distinct service categories", "services",
              "COUNT_DISTINCT", "category_raw", "categories",
              "عدد تصنيفات الخدمات المختلفة.", requires_non_null=("category_raw",)),
    MetricDef("avg_service_count", "متوسط عدد الخدمة", "Average service count", "services", "AVG", "count_value",
              "services", "متوسط العدد المسجل لكل سجل خدمة.", requires_non_null=("count_value",)),
    MetricDef("distinct_branches", "عدد الفروع", "Branches", "tasks", "COUNT_DISTINCT", "branch", "branches",
              "عدد الفروع المختلفة التي نُفذت فيها مهام."),
    # ── derived statistics (computed exactly by the engine) ──
    MetricDef("median_participants", "وسيط المشاركين", "Median participants", "tasks", "RAW",
              "participants", "people",
              "الوسيط الحقيقي لعدد المشاركين لكل مهمة (ليس متوسطًا تقريبيًا).",
              operation="median"),
    MetricDef("variance_participants", "تباين المشاركين", "Participants variance", "tasks", "RAW",
              "participants", "people2",
              "تباين العينة لعدد المشاركين لكل مهمة.",
              operation="variance"),
    MetricDef("stdev_participants", "الانحراف المعياري للمشاركين", "Participants std dev", "tasks",
              "RAW", "participants", "people",
              "الانحراف المعياري للعينة لعدد المشاركين لكل مهمة.",
              operation="stdev"),
    MetricDef("p25_participants", "المئين 25 للمشاركين", "Participants P25", "tasks", "RAW",
              "participants", "people", "المئين الخامس والعشرون لعدد المشاركين.",
              operation="percentile", percentile=25.0),
    MetricDef("p75_participants", "المئين 75 للمشاركين", "Participants P75", "tasks", "RAW",
              "participants", "people", "المئين الخامس والسبعون لعدد المشاركين.",
              operation="percentile", percentile=75.0),
    MetricDef("p90_participants", "المئين 90 للمشاركين", "Participants P90", "tasks", "RAW",
              "participants", "people", "المئين التسعون لعدد المشاركين.",
              operation="percentile", percentile=90.0),
    MetricDef("median_service_count", "وسيط عدد الخدمة", "Median service count", "services", "RAW",
              "count_value", "services", "وسيط الأعداد المسجلة لكل سجل خدمة.",
              operation="median", requires_non_null=("count_value",)),
    MetricDef("stdev_service_count", "الانحراف المعياري لعدد الخدمة", "Service count std dev",
              "services", "RAW", "count_value", "services",
              "الانحراف المعياري لأعداد الخدمات المسجلة.",
              operation="stdev", requires_non_null=("count_value",)),
    MetricDef("correlation_participants_indirect", "ارتباط المشاركين بالمستفيدين غير المباشرين",
              "Participants vs indirect correlation", "tasks", "RAW", "participants", "ratio",
              "معامل ارتباط بيرسون بين عدد المشاركين والمستفيدين غير المباشرين على مستوى المهمة.",
              operation="correlation", pair_column="indirect_beneficiaries"),
    MetricDef("participants_share", "نسبة مساهمة المشاركين", "Participants share %", "tasks", "SUM",
              "participants", "percent",
              "نسبة مساهمة كل مجموعة من إجمالي المشاركين داخل النطاق المحدد (المقام معلن).",
              operation="share"),
    MetricDef("participants_cumulative", "المشاركون التراكمي", "Cumulative participants", "tasks",
              "SUM", "participants", "people",
              "الإجمالي التراكمي للمشاركين بترتيب التقسيم الزمني تصاعديًا.",
              operation="cumulative"),
    MetricDef("participants_growth", "معدل نمو المشاركين", "Participants growth %", "tasks", "SUM",
              "participants", "percent",
              "نسبة التغير في المشاركين مقارنة بالتقسيم السابق بالترتيب الزمني.",
              operation="growth"),
    MetricDef("participants_outlier_groups", "مجموعات شاذة في المشاركين", "Outlier groups", "tasks",
              "SUM", "participants", "flag",
              "يشير إلى المجموعات التي يقع إجمالي مشاركيها خارج حدود 1.5×IQR.",
              operation="outlier"),
    MetricDef("large_tasks_count", "المهام بمشاركين 50 أو أكثر", "Tasks with 50+ participants",
              "tasks", "COUNT", "*", "tasks",
              "تجميع شرطي: عدد المهام التي بلغ عدد مشاركيها 50 أو أكثر.",
              operation="conditional", condition_column="participants", condition_op="gte",
              condition_value=50),
]

TASK_FLAT_COLUMNS = (
    "task_row_id",
    "task_code",
    "date",
    "branch",
    "level1",
    "level2",
    "level3",
    "level4",
    "level5",
    "level6",
    "participants",
    "volunteers",
    "non_volunteers",
    "event_group",
)
SERVICE_FLAT_COLUMNS = (
    "service_record_id",
    "task_code",
    "date",
    "branch",
    "category_raw",
    "count_value",
    "slot_index",
)

# ── dashboard contract ───────────────────────────────────────────────────
# Fixed order, left-to-right even in RTL: the product spec names this order and
# the UI renders it with an explicit LTR row so it is preserved.
DASHBOARD_KPIS = (
    "tasks_count",
    "participants_total",
    "volunteers_total",
    "non_volunteers_total",
    "service_counts_total",
)

DASHBOARD_CHARTS = (
    {
        "id": "tasks_by_branch",
        "title_ar": "المهام حسب الفرع",
        "title_en": "Tasks by branch",
        "metric": "tasks_count",
        "dimension": "branch",
        "dataset": "tasks",
        "chart": "bar",
    },
    {
        "id": "services_by_category",
        "title_ar": "توزيع أعداد الخدمات حسب التصنيف",
        "title_en": "Service counts by category",
        "metric": "service_counts_total",
        "dimension": "service_category",
        "dataset": "services",
        "chart": "bar",
    },
)

# ── relationships ────────────────────────────────────────────────────────
RELATIONSHIPS = [
    Relationship(
        id="service_belongs_to_task",
        left_dataset="services",
        right_dataset="tasks",
        left_column="task_row_id",
        right_column="task_row_id",
        cardinality="many_to_one",
        join_type="INNER",
        validated=True,
        explanation="كل سجل خدمة ينتمي لمهمة واحدة بنفس مُعرّف الصف داخل نفس النسخة.",
    ),
]

# ── terminology (helps the model and the deterministic fallback) ─────────
TERMINOLOGY = {
    "مهمة": "tasks",
    "مهام": "tasks",
    "المهام": "tasks",
    "عملية": "tasks",
    "عمليات": "tasks",
    "نشاط": "tasks",
    "أنشطة": "tasks",
    "مشارك": "participants_total",
    "مشاركين": "participants_total",
    "متطوع": "volunteers_total",
    "متطوعين": "volunteers_total",
    "غير المتطوعين": "non_volunteers_total",
    "خدمة": "service_counts_total",
    "خدمات": "service_counts_total",
    "مستفيد": "service_counts_total",
    "فرع": "branch",
    "فروع": "branch",
    "شهر": "month",
    "تطور": "TREND",
    "اتجاه": "TREND",
    "مقارنة": "COMPARISON",
    "توزيع": "BREAKDOWN",
    "حدث": "event_group",
    "أحداث": "event_group",
}

# Arabic synonym hints for the deterministic fallback parser.
SYNONYM_HINTS = {
    "tasks_count": ("عدد المهام", "المهام", "عدد العمليات", "العمليات", "مهمة", "عمليات", "أنشطة", "الأنشطة", "نشاط"),
    "distinct_task_codes": (
        "أكواد المهام",
        "كود المهمة",
        "كود مهمة",
        "أكواد الغرف",
        "كود الغرفة",
        "task codes",
        "task code",
    ),
    "participants_total": (
        "المشاركين", "مشاركين", "عدد المشاركين", "المشاركون", "مشاركون", "المشارك",
        "مشارك", "participant", "participants",
    ),
    "volunteers_total": (
        "المتطوعين", "متطوعين", "عدد المتطوعين", "المتطوعون", "متطوعون", "المتطوع",
        "متطوع", "volunteer", "volunteers",
    ),
    "non_volunteers_total": (
        "غير المتطوعين",
        "غير متطوعين",
        "non volunteers",
        "non-volunteers",
        "nonvolunteers",
    ),
    "indirect_beneficiaries_total": ("غير المباشرين", "المستفيدين غير المباشرين", "مستفيد غير مباشر"),
    "service_counts_total": (
        "أعداد الخدمات",
        "الخدمة",
        "خدمة",
        "service counts",
        "total services",
        "الخدمات المقدمة",
        "إجمالي الخدمات",
        "عدد الخدمات",
        "خدمات",
        "الخدمات",
        "إجمالي أعداد الخدمات",
        "total services",
        "services provided",
        "services",
    ),
    "service_records_total": ("مرات تقديم", "سجلات الخدمة", "عدد سجلات"),
    "distinct_service_categories": ("تصنيفات الخدمات", "أنواع الخدمات", "تصنيفات المستفيدين"),
    "avg_service_count": ("متوسط الخدمة", "متوسط أعداد الخدمات"),
    "avg_participants_per_task": ("متوسط المشاركين",),
    "event_groups_count": ("مجموعات الأحداث", "عدد الأحداث", "أكواد الأحداث"),
    # "الفروع" alone is the branch *dimension* ("لكل فرع"); only "عدد الفروع"
    # asks for the count of distinct branches.
    "distinct_branches": ("عدد الفروع", "عدد الفروع المختلفة", "number of branches"),
    "median_participants": ("وسيط المشاركين", "الوسيط"),
    "variance_participants": ("تباين المشاركين", "التباين"),
    "stdev_participants": ("الانحراف المعياري", "الانحراف المعياري للمشاركين"),
    "p25_participants": ("المئين 25", "الربيع الأول"),
    "p75_participants": ("المئين 75", "الربيع الثالث"),
    "p90_participants": ("المئين 90",),
    "median_service_count": ("وسيط الخدمة", "وسيط أعداد الخدمات"),
    "stdev_service_count": ("الانحراف المعياري للخدمة",),
    "correlation_participants_indirect": ("الارتباط", "علاقة المشاركين"),
    "participants_share": ("نسبة المساهمة", "حصة المشاركين", "النسبة من الإجمالي"),
    "participants_cumulative": ("التراكمي", "الإجمالي التراكمي"),
    "participants_growth": ("معدل النمو", "نسبة النمو"),
    "participants_outlier_groups": ("الشواذ", "القيم الشاذة"),
    "large_tasks_count": ("مهام بمشاركين 50", "التجميع الشرطي"),
}

# Cross-dataset filter concepts: one dashboard/global filter must map onto each
# dataset's own equivalent column, never onto a guessed column.
FILTER_ALIASES = {
    "branch": {"tasks": "branch", "services": "service_branch"},
    "date": {"tasks": "date", "services": "service_date"},
    "month": {"tasks": "month", "services": "service_month"},
    "task_code": {"tasks": "task_code", "services": "service_task_code"},
}

DIMENSION_HINTS = {
    "branch": ("فرع", "فروع", "الفرع", "الفروع"),
    "month": ("شهر", "شهور", "شهري", "الأشهر"),
    "date": ("تاريخ", "يوم", "يومي"),
    "activity_category": (
        "تصنيف النشاط",
        "تصنيفات النشاط",
        "التصنيفات",
        "تصنيفات",
        "تصنيف نشاط",
        "التصنيف",
        "activity classification",
        "activity category",
        "activity categories",
        "classifications of activity",
    ),
    "activity_type": ("نوع النشاط", "أنواع النشاط", "نوع نشاط"),
    "activity_detail": ("تفاصيل النشاط",),
    "activity_kind": ("النوع",),
    "kind_name": ("اسم النوع",),
    "event_type": ("نوع الحدث",),
    "event_group": ("مجموعة الحدث", "كود الحدث", "ملاحظات"),
    "service_category": (
        "تصنيف المستفيدين",
        "تصنيف الخدمة",
        "تصنيفات الخدمات",
        "التصنيف الخدمي",
        "التصنيفات الخدمية",
        "التصنيفات الخدميه",
        "تصنيف خدمة",
        "نوع الخدمة",
        "نوع خدمة",
        "أنواع الخدمات",
        "service category",
        "service categories",
    ),
    # "فرع الخدمة" names the branch recorded against the service, not the task
    # branch. The longer phrase must win over the bare "فرع".
    "service_branch": (
        "فرع الخدمة",
        "فرع تقديم الخدمة",
        "الفرع الخدمي",
        "service branch",
    ),
    "task_code": ("كود الغرفة", "كود المهمة"),
    "task_detail": ("اسم المهمة", "وصف المهمة"),
}
