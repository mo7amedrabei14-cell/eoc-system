"""Additional golden understanding cases (round 2).

Written by hand, one sentence at a time, to widen coverage beyond the original
corpus: Egyptian dialect, English and mixed-language sentences, spelling
variants, multiple metrics, multiple dimensions, inclusion/exclusion filters,
temporal windows, ranking and comparison.

These are *new* questions, not permutations of a template: each line states a
different operational question, and the expected values are the meaning of that
question (registry ids), not a recording of what the parser happened to do.
"""

from __future__ import annotations

# Local copies of the small vocabulary, so this module never imports the corpus
# that imports it (which would be a circular import at collection time).
READY = "ready"
CLARIFY = "clarification_needed"
UNSUPPORTED = "unsupported"
AG = "aggregate"
RANK = "rank"
CMP = "compare"

EXTRA_CASES: list[tuple[str, str, str, tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = [
    # ── Arabic: the same measure asked in different operational words ──────
    ("المهام المنفذة كام؟", READY, AG, ("tasks_count",), (), ()),
    ("كم عدد الأنشطة المنفذة؟", READY, AG, ("tasks_count",), (), ()),
    ("ما هو عدد المهام؟", READY, AG, ("tasks_count",), (), ()),
    ("أريد عدد المهام", READY, AG, ("tasks_count",), (), ()),
    ("احسب لي عدد المهام", READY, AG, ("tasks_count",), (), ()),
    ("المهام كلها كام؟", READY, AG, ("tasks_count",), (), ()),
    ("عدد المشاركين كام؟", READY, AG, ("participants_total",), (), ()),
    ("المشاركون في الأنشطة كام؟", READY, AG, ("participants_total",), (), ()),
    ("كم مشارك؟", READY, AG, ("participants_total",), (), ()),
    ("المتطوعون كام؟", READY, AG, ("volunteers_total",), (), ()),
    ("كم عدد المتطوعين المشاركين؟", READY, AG, ("volunteers_total",), (), ()),
    ("غير المتطوعين كام؟", READY, AG, ("non_volunteers_total",), (), ()),
    ("عدد غير المتطوعين المشاركين", READY, AG, ("non_volunteers_total",), (), ()),
    ("إجمالي الخدمات المقدمة كام؟", READY, AG, ("service_counts_total",), (), ()),
    ("كم خدمة تم تقديمها؟", READY, AG, ("service_counts_total",), (), ()),
    ("عدد الخدمات المقدمة", READY, AG, ("service_counts_total",), (), ()),
    ("كام كود مهمة مختلف عندنا؟", READY, AG, ("distinct_task_codes",), (), ()),
    ("عدد الفروع العاملة", READY, AG, ("distinct_branches",), (), ()),

    # ── Arabic: one grouping, many phrasings ──────────────────────────────
    ("عدد المهام على مستوى الفروع", READY, AG, ("tasks_count",), ("branch",), ()),
    ("المهام موزعة على الفروع", READY, AG, ("tasks_count",), ("branch",), ()),
    ("توزيع المهام على الفروع", READY, AG, ("tasks_count",), ("branch",), ()),
    ("عدد المهام لكل فرع على حدة", READY, AG, ("tasks_count",), ("branch",), ()),
    ("المهام حسب الفروع", READY, AG, ("tasks_count",), ("branch",), ()),
    ("عدد المهام حسب التصنيف النشاطي", READY, AG, ("tasks_count",), ("activity_category",), ()),
    ("توزيع المهام على تصنيفات النشاط", READY, AG, ("tasks_count",), ("activity_category",), ()),
    ("عدد المهام حسب نوع النشاط المنفذ", READY, AG, ("tasks_count",), ("activity_type",), ()),
    ("المهام لكل نوع نشاط", READY, AG, ("tasks_count",), ("activity_type",), ()),
    ("المشاركون موزعين على الفروع", READY, AG, ("participants_total",), ("branch",), ()),
    ("توزيع المشاركين على الفروع", READY, AG, ("participants_total",), ("branch",), ()),
    ("المشاركون حسب تصنيف النشاط", READY, AG, ("participants_total",), ("activity_category",), ()),
    ("المتطوعون موزعين على الفروع", READY, AG, ("volunteers_total",), ("branch",), ()),
    ("عدد المتطوعين لكل تصنيف نشاط", READY, AG, ("volunteers_total",), ("activity_category",), ()),
    ("غير المتطوعين موزعين على الفروع", READY, AG, ("non_volunteers_total",), ("branch",), ()),
    ("الخدمات المقدمة حسب تصنيف الخدمة", READY, AG, ("service_counts_total",), ("service_category",), ()),
    ("توزيع الخدمات على التصنيفات الخدمية", READY, AG, ("service_counts_total",), ("service_category",), ()),
    ("عدد الخدمات لكل نوع خدمة", READY, AG, ("service_counts_total",), ("service_category",), ()),

    # ── Arabic: two groupings ─────────────────────────────────────────────
    ("عدد المهام حسب الفرع وتصنيف النشاط", READY, AG, ("tasks_count",), ("branch", "activity_category"), ()),
    ("المشاركون لكل فرع ولكل نوع نشاط", READY, AG, ("participants_total",), ("branch", "activity_type"), ()),
    ("المتطوعون حسب الفرع وحسب تصنيف النشاط", READY, AG, ("volunteers_total",), ("branch", "activity_category"), ()),
    ("الخدمات حسب تصنيف الخدمة والفرع", READY, AG, ("service_counts_total",), ("service_category", "branch"), ()),
    ("عدد المهام لكل فرع ولكل تصنيف خدمة", READY, AG, ("tasks_count",), ("branch", "service_category"), ()),
    ("غير المتطوعين لكل فرع ولكل تصنيف نشاط", READY, AG, ("non_volunteers_total",), ("branch", "activity_category"), ()),

    # ── Arabic: several measures in one question ──────────────────────────
    ("عدد المهام وعدد المشاركين", READY, AG, ("tasks_count", "participants_total"), (), ()),
    ("المشاركون والمتطوعون", READY, AG, ("participants_total", "volunteers_total"), (), ()),
    ("عدد المهام والمشاركين والمتطوعين", READY, AG, ("tasks_count", "participants_total", "volunteers_total"), (), ()),
    ("عدد المهام والخدمات المقدمة", READY, AG, ("tasks_count", "service_counts_total"), (), ()),
    ("عدد المهام والمشاركين حسب الفرع", READY, AG, ("tasks_count", "participants_total"), ("branch",), ()),
    ("المشاركون والمتطوعون لكل فرع", READY, AG, ("participants_total", "volunteers_total"), ("branch",), ()),
    ("عدد المهام وعدد الخدمات حسب تصنيف النشاط", CLARIFY, AG, (), (), ()),

    # ── Arabic: inclusion filters ─────────────────────────────────────────
    ("عدد المهام في فرع القاهرة", READY, AG, ("tasks_count",), (), ("branch",)),
    ("المهام المنفذة في الجيزة", READY, AG, ("tasks_count",), (), ("branch",)),
    ("المشاركون في القاهرة", READY, AG, ("participants_total",), (), ("branch",)),
    ("عدد المتطوعين في الإسكندرية", READY, AG, ("volunteers_total",), (), ("branch",)),
    ("غير المتطوعين في الجيزة", READY, AG, ("non_volunteers_total",), (), ("branch",)),
    ("الخدمات المقدمة في القاهرة", READY, AG, ("service_counts_total",), (), ("service_branch",)),
    ("عدد المهام في القاهرة والجيزة", READY, AG, ("tasks_count",), (), ("branch",)),
    ("عدد المهام حسب الفرع في القاهرة", READY, AG, ("tasks_count",), ("branch",), ("branch",)),
    ("عدد المهام في القاهرة في 2026", READY, AG, ("tasks_count",), (), ("branch",)),

    # ── Arabic: exclusions ────────────────────────────────────────────────
    ("عدد المهام بدون القاهرة", READY, AG, ("tasks_count",), (), ("branch",)),
    ("عدد المهام ما عدا الجيزة", READY, AG, ("tasks_count",), (), ("branch",)),
    ("عدد المهام باستثناء الإسكندرية", READY, AG, ("tasks_count",), (), ("branch",)),
    ("عدد المهام حسب الفرع باستثناء الجيزة", READY, AG, ("tasks_count",), ("branch",), ("branch",)),
    ("المشاركون بدون الجيزة", READY, AG, ("participants_total",), (), ("branch",)),
    ("المتطوعون ما عدا القاهرة", READY, AG, ("volunteers_total",), (), ("branch",)),
    ("الخدمات المقدمة بدون الإسكندرية", READY, AG, ("service_counts_total",), (), ("service_branch",)),
    ("عدد المهام بدون القاهرة والإسكندرية", READY, AG, ("tasks_count",), (), ("branch",)),

    # ── Arabic: temporal windows (a window is not a filter dimension) ──────
    ("عدد المهام اليوم", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام أمس", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام هذا الأسبوع", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام الأسبوع الماضي", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام هذا الشهر", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام الشهر الماضي", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام هذا العام", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام العام الماضي", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام خلال الربع الأول", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام في يناير 2026", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام في نوفمبر 2026", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام في 2025", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام من 2026-01-01 إلى 2026-03-31", READY, AG, ("tasks_count",), (), ()),
    ("عدد المهام من يناير إلى مارس 2026", READY, AG, ("tasks_count",), (), ()),
    ("المشاركون في الربع الثالث", READY, AG, ("participants_total",), (), ()),
    ("المتطوعون في الشهر الماضي", READY, AG, ("volunteers_total",), (), ()),
    ("عدد المهام حسب الفرع في 2026", READY, AG, ("tasks_count",), ("branch",), ()),
    ("عدد المهام حسب الفرع خلال الربع الأول", READY, AG, ("tasks_count",), ("branch",), ()),
    ("عدد المهام في القاهرة في يناير 2026", READY, AG, ("tasks_count",), (), ("branch",)),

    # ── Arabic: ranking and ordering ──────────────────────────────────────
    ("أعلى 5 فروع بعدد المهام", READY, RANK, ("tasks_count",), ("branch",), ()),
    ("أقل 3 فروع بعدد المهام", READY, RANK, ("tasks_count",), ("branch",), ()),
    ("أعلى 10 تصنيفات نشاط بعدد المهام", READY, RANK, ("tasks_count",), ("activity_category",), ()),
    ("أقل 5 تصنيفات بعدد المشاركين", READY, RANK, ("participants_total",), ("activity_category",), ()),
    ("أعلى 4 فروع بعدد المتطوعين", READY, RANK, ("volunteers_total",), ("branch",), ()),
    ("أعلى 3 فروع من حيث الخدمات المقدمة", READY, RANK, ("service_counts_total",), ("branch",), ()),
    ("أعلى 2 فروع بعدد غير المتطوعين", READY, RANK, ("non_volunteers_total",), ("branch",), ()),
    ("أعلى 3 فروع بعدد المهام والمشاركين", READY, RANK, ("tasks_count", "participants_total"), ("branch",), ()),
    ("أفضل 5 فروع بعدد المهام", READY, RANK, ("tasks_count",), ("branch",), ()),
    ("أكبر 5 فروع بعدد المشاركين", READY, RANK, ("participants_total",), ("branch",), ()),
    ("عدد المهام حسب الفرع مرتبة تنازليا", READY, RANK, ("tasks_count",), ("branch",), ()),
    ("عدد المهام حسب الفرع مرتبة تصاعديا", READY, RANK, ("tasks_count",), ("branch",), ()),

    # ── Arabic: comparison ────────────────────────────────────────────────
    ("قارن عدد المهام بين 2025 و2026", READY, CMP, ("tasks_count",), (), ()),
    ("قارن المشاركين بين القاهرة والجيزة", READY, CMP, ("participants_total",), (), ("branch",)),
    ("مقارنة عدد المهام هذا الشهر والشهر الماضي", READY, CMP, ("tasks_count",), (), ()),

    # ── Egyptian dialect ─────────────────────────────────────────────────
    ("المهام النهاردة كام؟", READY, AG, ("tasks_count",), (), ()),
    ("المهام امبارح كام؟", READY, AG, ("tasks_count",), (), ()),
    ("المهام الاسبوع ده كام؟", READY, AG, ("tasks_count",), (), ()),
    ("الشهر ده فيه كام مهمة؟", READY, AG, ("tasks_count",), (), ()),
    ("عايز أعرف عدد المهام", READY, AG, ("tasks_count",), (), ()),
    ("عايز عدد المشاركين", READY, AG, ("participants_total",), (), ()),
    ("عايزة أعرف المتطوعين كام", READY, AG, ("volunteers_total",), (), ()),
    ("قولي عدد الخدمات المقدمة", READY, AG, ("service_counts_total",), (), ()),
    ("المهام في القاهرة كام؟", READY, AG, ("tasks_count",), (), ("branch",)),
    ("المهام في الجيزة كام؟", READY, AG, ("tasks_count",), (), ("branch",)),
    ("المشاركين في الجيزة كام؟", READY, AG, ("participants_total",), (), ("branch",)),
    ("المتطوعين في القاهرة كام؟", READY, AG, ("volunteers_total",), (), ("branch",)),
    ("المهام على حسب الفرع", READY, AG, ("tasks_count",), ("branch",), ()),
    ("المهام على حسب التصنيف", READY, AG, ("tasks_count",), ("activity_category",), ()),
    ("المشاركين على حسب الفرع", READY, AG, ("participants_total",), ("branch",), ()),
    ("المهام لكل فرع بالتفصيل", READY, AG, ("tasks_count",), ("branch",), ()),
    ("رتب الفروع حسب عدد المهام", READY, RANK, ("tasks_count",), ("branch",), ()),
    ("رتبهم من الأكبر للأصغر", CLARIFY, AG, (), (), ()),
    ("المهام مش عايز القاهرة", READY, AG, ("tasks_count",), (), ("branch",)),
    ("المهام بدون القاهرة والجيزة كام؟", READY, AG, ("tasks_count",), (), ("branch",)),
    ("وكمان المشاركين في القاهرة", READY, AG, ("participants_total",), (), ("branch",)),
    ("أعلى 3 فروع في عدد المهام", READY, RANK, ("tasks_count",), ("branch",), ()),
    ("أقل 3 تصنيفات في عدد المهام", READY, RANK, ("tasks_count",), ("activity_category",), ()),

    # ── Spelling variants ────────────────────────────────────────────────
    ("عدد المهام في القاهره", READY, AG, ("tasks_count",), (), ("branch",)),
    ("عدد المهام في الجیزه", READY, AG, ("tasks_count",), (), ("branch",)),
    ("عدد المهام في الاسكندرية", READY, AG, ("tasks_count",), (), ("branch",)),
    ("عدد المهام حسب الفرع مرتبه من الاكبر للاصغر", READY, RANK, ("tasks_count",), ("branch",), ()),
    ("اجمالي عدد المهام", READY, AG, ("tasks_count",), (), ()),

    # ── Numbers written as words ─────────────────────────────────────────
    ("أعلى ثلاثة فروع بعدد المهام", READY, RANK, ("tasks_count",), ("branch",), ()),
    ("أقل خمس فروع بعدد المشاركين", READY, RANK, ("participants_total",), ("branch",), ()),

    # ── English ──────────────────────────────────────────────────────────
    ("how many tasks?", READY, AG, ("tasks_count",), (), ()),
    ("total participants", READY, AG, ("participants_total",), (), ()),
    ("number of volunteers", READY, AG, ("volunteers_total",), (), ()),
    ("how many volunteers took part", READY, AG, ("volunteers_total",), (), ()),
    ("non volunteers total", READY, AG, ("non_volunteers_total",), (), ()),
    ("total services delivered", READY, AG, ("service_counts_total",), (), ()),
    ("distinct task codes", READY, AG, ("distinct_task_codes",), (), ()),
    ("average participants per task", READY, AG, ("avg_participants_per_task",), (), ()),
    ("number of branches", READY, AG, ("distinct_branches",), (), ()),
    ("tasks by branch", READY, AG, ("tasks_count",), ("branch",), ()),
    ("tasks per branch", READY, AG, ("tasks_count",), ("branch",), ()),
    ("tasks grouped by branch", READY, AG, ("tasks_count",), ("branch",), ()),
    ("tasks by activity classification", READY, AG, ("tasks_count",), ("activity_category",), ()),
    ("tasks by activity type", READY, AG, ("tasks_count",), ("activity_type",), ()),
    ("participants by activity classification", READY, AG, ("participants_total",), ("activity_category",), ()),
    ("volunteers by branch", READY, AG, ("volunteers_total",), ("branch",), ()),
    ("non volunteers by branch", READY, AG, ("non_volunteers_total",), ("branch",), ()),
    ("services by service category", READY, AG, ("service_counts_total",), ("service_category",), ()),
    ("tasks by branch and activity classification", READY, AG, ("tasks_count",), ("branch", "activity_category"), ()),
    ("participants and volunteers by branch", READY, AG, ("participants_total", "volunteers_total"), ("branch",), ()),
    ("tasks and participants", READY, AG, ("tasks_count", "participants_total"), (), ()),
    ("tasks, participants, and non-volunteers", READY, AG, ("tasks_count", "participants_total", "non_volunteers_total"), (), ()),
    ("tasks in Cairo", READY, AG, ("tasks_count",), (), ("branch",)),
    ("tasks in Cairo branch", READY, AG, ("tasks_count",), (), ("branch",)),
    ("participants in Giza", READY, AG, ("participants_total",), (), ("branch",)),
    ("volunteers in Alexandria", READY, AG, ("volunteers_total",), (), ("branch",)),
    ("services delivered in Cairo", READY, AG, ("service_counts_total",), (), ("service_branch",)),
    ("tasks in Cairo and Giza", READY, AG, ("tasks_count",), (), ("branch",)),
    ("tasks by branch excluding Cairo", READY, AG, ("tasks_count",), ("branch",), ("branch",)),
    ("tasks without Cairo", READY, AG, ("tasks_count",), (), ("branch",)),
    ("participants excluding Giza", READY, AG, ("participants_total",), (), ("branch",)),
    ("tasks in November 2026", READY, AG, ("tasks_count",), (), ()),
    ("tasks this month", READY, AG, ("tasks_count",), (), ()),
    ("tasks last month", READY, AG, ("tasks_count",), (), ()),
    ("tasks this week", READY, AG, ("tasks_count",), (), ()),
    ("tasks yesterday", READY, AG, ("tasks_count",), (), ()),
    ("tasks from 2026-01-01 to 2026-03-31", READY, AG, ("tasks_count",), (), ()),
    ("tasks in 2026 by branch", READY, AG, ("tasks_count",), ("branch",), ()),
    ("top 10 activity categories by tasks", READY, RANK, ("tasks_count",), ("activity_category",), ()),
    ("top 5 branches by participants", READY, RANK, ("participants_total",), ("branch",), ()),
    ("bottom 3 branches by non volunteers", READY, RANK, ("non_volunteers_total",), ("branch",), ()),
    ("top 3 branches by tasks and participants", READY, RANK, ("tasks_count", "participants_total"), ("branch",), ()),
    ("compare tasks between 2025 and 2026", READY, CMP, ("tasks_count",), (), ()),
    ("compare Cairo and Giza participants", READY, CMP, ("participants_total",), (), ("branch",)),
    ("highest 5 branches by services", READY, RANK, ("service_counts_total",), ("branch",), ()),
    ("lowest 3 activity classifications by tasks", READY, RANK, ("tasks_count",), ("activity_category",), ()),
    ("tasks sorted by branch", READY, AG, ("tasks_count",), ("branch",), ()),

    # ── Mixed Arabic/English ─────────────────────────────────────────────
    ("tasks في القاهرة", READY, AG, ("tasks_count",), (), ("branch",)),
    ("عدد tasks حسب branch", READY, AG, ("tasks_count",), ("branch",), ()),
    ("participants حسب الفرع", READY, AG, ("participants_total",), ("branch",), ()),
    ("volunteers في الجيزة", READY, AG, ("volunteers_total",), (), ("branch",)),
    ("top 5 فروع بعدد المهام", READY, RANK, ("tasks_count",), ("branch",), ()),
    ("non volunteers حسب الفرع", READY, AG, ("non_volunteers_total",), ("branch",), ()),
    ("sum of عدد الخدمات by category", READY, AG, ("service_counts_total",), ("service_category",), ()),
    ("average participants per task حسب الفرع", READY, AG, ("avg_participants_per_task",), ("branch",), ()),

    # ── Explicitly unsupported requests ──────────────────────────────────
    ("توقع عدد المهام الشهر القادم", UNSUPPORTED, AG, (), (), ()),
    ("توقع عدد المشاركين في 2027", UNSUPPORTED, AG, (), (), ()),
    ("forecast participants next year", UNSUPPORTED, AG, (), (), ()),
    ("لماذا انخفض عدد المهام؟", UNSUPPORTED, AG, (), (), ()),
    ("why did tasks drop last month", UNSUPPORTED, AG, (), (), ()),
    ("أرسل التقرير على الإيميل", UNSUPPORTED, AG, (), (), ()),

    # ── A quarter the question pins to its year ──────────────────────────
    ("عدد المهام في الربع الثاني من 2026", READY, AG, ("tasks_count",), (), ()),
    ("عدد المشاركين في الربع الأول من 2026", READY, AG, ("participants_total",), (), ()),
    ("المشاركين في الربع الثالث من 2026", READY, AG, ("participants_total",), (), ()),
    ("غير المتطوعين في الربع الرابع من 2025", READY, AG, ("non_volunteers_total",), (), ()),
    ("tasks in Q1 2026", READY, AG, ("tasks_count",), (), ()),
    ("number of tasks by branch in Q4 2026", READY, AG, ("tasks_count",), ("branch",), ()),
    ("average participants per task by branch in Q2 2026", READY, AG, ("avg_participants_per_task",), ("branch",), ()),

    # ── Grouping combined with an explicit filter or several measures ────
    ("عدد المشاركين حسب الفرع في يناير 2026", READY, AG, ("participants_total",), ("branch",), ()),
    ("عدد المهام وعدد المشاركين حسب الفرع", READY, AG, ("tasks_count", "participants_total"), ("branch",), ()),
    ("إجمالي المتطوعين لكل فرع", READY, AG, ("volunteers_total",), ("branch",), ()),
    ("عايز عدد المهام حسب الفرع", READY, AG, ("tasks_count",), ("branch",), ()),

    # ── Unresolvable periods and cross-dataset requests ask, never guess ─
    ("كام مهمة في يناير", CLARIFY, AG, (), (), ()),
    ("tasks and services by branch", CLARIFY, AG, (), (), ()),
    ("عدد المهام والخدمات حسب الفرع", CLARIFY, AG, (), (), ()),
]
