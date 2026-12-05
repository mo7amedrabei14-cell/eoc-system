"""Deterministic follow-up resolution.

A follow-up such as "استبعد الجيزة" or "قسمها حسب الفرع" changes one part of the
previous analytical plan. Sending it to a language model is both unnecessary and
risky: a model that does not receive the full plan can silently drop the metric,
the period or a filter. This module recognises the narrow set of follow-up
instructions that are unambiguous, applies them to the *previous* plan and
returns the complete updated plan.

Rules:

* Only a ready plan with at least one analysis is modified.
* An instruction is applied only when every part of it resolves against the
  approved catalog; otherwise ``None`` is returned and the provider is asked.
* Nothing is inferred about business values: an exclusion uses the value the
  user supplied, and a grouping/date uses an approved dimension or a calendar
  month.
"""

from __future__ import annotations

import re
import unicodedata
from copy import deepcopy

from intelligence.planner import (
    DIMENSION_TO_REGISTRY,
    StructuredPlanError,
    public_catalog,
    validate_structured_plan,
)

# Dimension vocabulary used only to recognise which approved dimension the user
# is naming. These are labels for existing IDs — never new capabilities.
_DIMENSION_ALIASES = {
    "branch": ("فرع", "الفروع", "فرع العمليات", "branch", "branches"),
    "activity_classification": (
        "تصنيف النشاط",
        "تصنيف نشاط",
        "التصنيف",
        "activity classification",
        "classification",
    ),
    "activity_type": ("نوع النشاط", "نوع نشاط", "activity type"),
    "activity_details": ("تفاصيل النشاط", "تفاصيل نشاط", "activity details"),
    "category": ("الفئة", "فئة", "التصنيف الخدمي", "category"),
    "event_type": ("نوع الحدث", "event type"),
    "task_date": ("التاريخ", "الشهر", "date", "month"),
}

_MONTHS = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "مايو": 5,
    "يونيو": 6, "يونيه": 6, "يوليو": 7, "يوليه": 7, "أغسطس": 8, "اغسطس": 8,
    "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
}

_EXCLUDE_RE = re.compile(
    r"(?:استبعد|استبعاد|شيل|احذف|امنع|بدون|ماعدا|غير|exclude|excludes|remove|without)\s+(.+)",
    re.IGNORECASE,
)
_GROUP_RE = re.compile(
    r"(?:قسمها|قسم|اعرضها|رتبها|group(?:\s+it)?|split(?:\s+it)?|break(?:\s+it)?)\s*"
    r"(?:حسب|بواسطة|على|by)\s+(.+)",
    re.IGNORECASE,
)
_GROUP_ONLY_RE = re.compile(r"^\s*(?:حسب|by)\s+(.+)$", re.IGNORECASE)
_TOP_RE = re.compile(
    r"(?:أعلى|اعلي|أفضل|افضل|أول|اول|top|best|highest)\s*(\d{1,4})", re.IGNORECASE
)
_BOTTOM_RE = re.compile(
    r"(?:أقل|اقل|bottom|lowest|worst)\s*(\d{1,4})", re.IGNORECASE
)
_YEAR_RE = re.compile(r"\b(20\d{2}|19\d{2})\b")

# An explicit grouping request ("حسب الفرع", "grouped by branch"). Used to
# detect a field the catalog does not have, so the planner cannot silently drop
# it and answer with a different (total) number.
_GROUP_TAIL_RE = re.compile(
    r"(?:حسب|بواسط(?:ة|ه)|\bgroup(?:ed)?\s+by\b|\bby\b)\s+([^,،.؟?!\n]+)",
    re.IGNORECASE,
)
_GROUP_STOP_RE = re.compile(
    r"\s+(?:من\s+حيث|في|خلال|لعام|لسنة|لشهر|for|in|during|over)\s+",
    re.IGNORECASE,
)


def unapproved_grouping_dimension(question: str, catalog: dict) -> str | None:
    """The first dimension named in an explicit grouping request that the
    catalog does not declare, or ``None`` when every named field resolves.

    This is a *detector*, not a planner: it never invents a mapping. It only
    lets the engine refuse a question like "عدد المهام حسب المنطقة" instead of
    executing a plan whose grouping was silently dropped.
    """
    text = str(question or "")
    for match in _GROUP_TAIL_RE.finditer(text):
        tail = _GROUP_STOP_RE.split(match.group(1))[0]
        parts = re.split(r"\s*(?:,|،|;|؛|\s+و\s+|\s+and\s+)\s*", tail)
        for part in parts:
            candidate = part.strip(" .؟?!:—-")
            if not candidate:
                continue
            words = candidate.split()
            for size in (3, 2, 1):
                if _resolve_dimension(" ".join(words[:size]), catalog):
                    break
            else:
                return " ".join(words[:3])
    return None


def _norm(value: str) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = text.replace("_", " ")
    text = re.sub(r"[«»\"'`]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _catalog_dimensions(catalog: dict) -> dict[str, str]:
    """semantic dimension id -> canonical label, for approved dimensions only."""
    labels: dict[str, str] = {}
    try:
        dimensions = public_catalog(catalog).get("dimensions", [])
    except (TypeError, AttributeError):
        dimensions = catalog.get("dimensions", []) if isinstance(catalog, dict) else []
    for item in dimensions:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        dimension_id = item["id"]
        label = item.get("label")
        if isinstance(label, str) and label.strip():
            labels[dimension_id] = label.strip()
    return labels


def _resolve_dimension(text: str, catalog: dict) -> str | None:
    """Map a user-named dimension to one approved semantic dimension id."""
    haystack = _norm(text)
    if not haystack:
        return None
    matches: set[str] = set()
    approved = set(_catalog_dimensions(catalog))
    for dimension_id in approved:
        candidates = {dimension_id.replace("_", " ")}
        registry_id = DIMENSION_TO_REGISTRY.get(dimension_id)
        if registry_id:
            candidates.add(registry_id.replace("_", " "))
        candidates.update(_DIMENSION_ALIASES.get(dimension_id, ()))
        label = _catalog_dimensions(catalog).get(dimension_id)
        if label:
            candidates.add(label)
            candidates.add(label.replace("ال", "", 1))
        for candidate in candidates:
            token = _norm(candidate)
            if len(token) >= 3 and token in haystack:
                matches.add(dimension_id)
    # A longer name that contains a shorter one wins ("نوع النشاط" over "النشاط").
    if len(matches) == 1:
        return next(iter(matches))
    if matches:
        return max(matches, key=lambda item: len(_norm(_catalog_dimensions(catalog).get(item, item))))
    return None


def _split_values(text: str) -> list[str]:
    raw = re.split(r"\s*(?:،|,|;|؛|\s+و\s+|\s+and\s+)\s*", str(text or ""))
    values = []
    for item in raw:
        value = item.strip(" \t\r\n.؟?!:—-")
        if value and value.casefold() not in {"الفرع", "فرع", "branch", "branches"}:
            values.append(value)
    return values


def _analysis_scope(plan: dict) -> list[dict]:
    return [item for item in plan.get("analyses", []) if isinstance(item, dict)]


def _categorical_dimensions(plan: dict) -> set[str]:
    dimensions = set()
    for analysis in _analysis_scope(plan):
        for item in analysis.get("filters", []):
            if isinstance(item, dict) and item.get("operator") in ("in", "not_in"):
                dimensions.add(str(item.get("dimension")))
    return dimensions


def _apply_exclusion(plan: dict, text: str, catalog: dict) -> bool:
    match = _EXCLUDE_RE.search(text)
    if not match:
        return False
    values = _split_values(match.group(1))
    if not values:
        return False
    changed = False
    for analysis in _analysis_scope(plan):
        filters = analysis.setdefault("filters", [])
        if not isinstance(filters, list):
            filters = analysis["filters"] = []
        removed = False
        # 1) The value is already included by an `in` filter: excluding it means
        #    dropping it from that filter, not adding a second filter.
        for index, item in enumerate(filters):
            if not isinstance(item, dict) or item.get("operator") != "in":
                continue
            current = [str(value) for value in item.get("values", [])]
            remaining = [value for value in current if _norm(value) not in {_norm(v) for v in values}]
            if remaining != current:
                target_dimension = item.get("dimension")
                if remaining:
                    filters[index] = {**item, "values": remaining}
                else:
                    filters.pop(index)
                removed = True
                break
        if removed:
            changed = True
            continue
        # 2) Otherwise exclude the values on the most specific approved
        #    dimension already in the plan (grouping, then filters).
        dimension = None
        group_by = [str(item) for item in analysis.get("group_by", [])]
        for candidate in reversed(group_by):
            if candidate and candidate != "task_date":
                dimension = candidate
                break
        if dimension is None:
            existing = _categorical_dimensions(plan)
            if len(existing) == 1:
                dimension = next(iter(existing))
        if dimension is None:
            return False
        filters.append({"dimension": dimension, "operator": "not_in", "values": values})
        changed = True
    return changed


def _apply_grouping(plan: dict, text: str, catalog: dict) -> bool:
    match = _GROUP_RE.search(text) or _GROUP_ONLY_RE.search(text)
    if not match:
        return False
    candidate = re.split(r"(?:،|,|\s+و\s+)", match.group(1))[0]
    dimension = _resolve_dimension(candidate, catalog)
    if not dimension or dimension == "task_date":
        return False
    changed = False
    for analysis in _analysis_scope(plan):
        group_by = [str(item) for item in analysis.get("group_by", [])]
        if dimension in group_by:
            continue
        analysis["group_by"] = group_by + [dimension]
        changed = True
    return changed


def _month_window(text: str, plan: dict) -> tuple[str, str] | None:
    norm = _norm(text)
    found = None
    for name in sorted(_MONTHS, key=len, reverse=True):
        if _norm(name) in norm:
            found = _MONTHS[name]
            break
    if found is None:
        return None
    year_match = _YEAR_RE.search(text)
    year = int(year_match.group(1)) if year_match else None
    if year is None:
        for analysis in _analysis_scope(plan):
            for item in analysis.get("filters", []):
                if isinstance(item, dict) and item.get("operator") == "between":
                    start = str(item.get("start") or "")
                    if len(start) >= 4 and start[:4].isdigit():
                        year = int(start[:4])
                        break
            if year:
                break
    if year is None:
        return None
    import calendar

    last_day = calendar.monthrange(year, found)[1]
    return f"{year}-{found:02d}-01", f"{year}-{found:02d}-{last_day:02d}"


def _apply_date_change(plan: dict, text: str) -> bool:
    change_terms = ("بدل", "خليها", "خلي", "حوّلها", "حولها", "غيّر", "غير", "instead", "change", "make it")
    norm = _norm(text)
    if not any(_norm(term) in norm for term in change_terms):
        return False
    window = _month_window(text, plan)
    if window is None:
        return False
    start, end = window
    changed = False
    for analysis in _analysis_scope(plan):
        filters = analysis.setdefault("filters", [])
        if not isinstance(filters, list):
            filters = analysis["filters"] = []
        date_indexes = [
            index
            for index, item in enumerate(filters)
            if isinstance(item, dict) and item.get("operator") == "between"
        ]
        if date_indexes:
            index = date_indexes[0]
            filters[index] = {
                "dimension": filters[index].get("dimension", "task_date"),
                "operator": "between",
                "start": start,
                "end": end,
            }
            changed = True
        elif changed:
            filters.append({"dimension": "task_date", "operator": "between", "start": start, "end": end})
    return changed


def _apply_top_n(plan: dict, text: str) -> bool:
    match = _TOP_RE.search(text) or _BOTTOM_RE.search(text)
    if not match:
        return False
    direction = "desc" if _TOP_RE.search(text) else "asc"
    count = int(match.group(1))
    if not 1 <= count <= 1000:
        return False
    changed = False
    for analysis in _analysis_scope(plan):
        group_by = list(analysis.get("group_by") or [])
        metrics = [str(item) for item in analysis.get("metrics") or []]
        if not group_by or not metrics:
            continue
        analysis["intent"] = "rank"
        analysis["top_n"] = count
        analysis["rank_scope"] = []
        analysis["sort"] = {"metric": metrics[0], "direction": direction}
        changed = True
    return changed


def _apply_comparison(plan: dict, text: str) -> bool:
    norm = _norm(text)
    comparison = None
    if any(_norm(term) in norm for term in ("السنة اللي فاتت", "العام الماضي", "last year", "previous year")):
        comparison = "previous_year"
    elif any(_norm(term) in norm for term in ("الشهر اللي فات", "الفترة السابقة", "last month", "previous period")):
        comparison = "previous_period"
    if comparison is None:
        return False
    changed = False
    for analysis in _analysis_scope(plan):
        if analysis.get("group_by"):
            # A period comparison is only meaningful for a single scope.
            continue
        analysis["comparison"] = comparison
        changed = True
    return changed


def resolve_followup(
    question: str,
    current_plan: dict | None,
    catalog: dict,
) -> dict | None:
    """Apply an unambiguous follow-up to the previous plan, or return ``None``."""
    if not isinstance(current_plan, dict) or current_plan.get("status") != "ready":
        return None
    if not _analysis_scope(current_plan):
        return None
    text = str(question or "").strip()
    if not text:
        return None

    updated = deepcopy(current_plan)
    changed = False
    changed |= _apply_exclusion(updated, text, catalog)
    changed |= _apply_grouping(updated, text, catalog)
    changed |= _apply_date_change(updated, text)
    changed |= _apply_top_n(updated, text)
    changed |= _apply_comparison(updated, text)
    if not changed:
        return None

    # A follow-up never executes a clarification question: it either produces a
    # complete ready plan or leaves the previous plan untouched.
    updated["status"] = "ready"
    updated["clarifications"] = []
    updated["unsupported_items"] = []
    for analysis in _analysis_scope(updated):
        analysis["unresolved_concepts"] = []
        if analysis.get("intent") in ("aggregate", "compare") and analysis.get("sort") is not None:
            analysis["sort"] = None
        if analysis.get("intent") in ("rank", "compare_and_rank") and analysis.get("sort") is None:
            metrics = [str(item) for item in analysis.get("metrics") or []]
            if metrics and analysis.get("group_by"):
                analysis["sort"] = {"metric": metrics[0], "direction": "desc"}
            else:
                analysis["intent"] = "aggregate"
    try:
        return validate_structured_plan(updated, catalog)
    except StructuredPlanError:
        return None
