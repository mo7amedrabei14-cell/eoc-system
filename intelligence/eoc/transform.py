"""Source transformation for the EOC sheet.

Responsibilities:

* detect the repeated ``تصنيف المستفيدين`` / ``عدد المستفيدين`` pairs dynamically
  (the sheet currently has seven; that number is not assumed),
* expand each pair into its own service record (duplicates preserved),
* keep the six-level hierarchy as six independent fields,
* derive the event group from ``ملاحظات`` by trimming surrounding whitespace only,
* validate task ids, dates, numbers and the participants formula without ever
  rewriting a source value.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from math import isfinite
from typing import Any, Iterable, Sequence

from intelligence.eoc import mapping as m

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_WS = re.compile(r"\s+")
_ZERO_TOKENS = frozenset({"-", "--", "-*", "---", "----", "_"})

SEVERITY_HIGH = "high"
SEVERITY_MEDIUM = "medium"
SEVERITY_LOW = "low"


@dataclass
class Finding:
    code: str
    severity: str
    subject: str
    detail: str

    def to_dict(self) -> dict:
        return {"code": self.code, "severity": self.severity, "subject": self.subject, "detail": self.detail}


@dataclass
class TransformResult:
    tasks: list[dict] = field(default_factory=list)
    services: list[dict] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    structure: dict = field(default_factory=dict)
    # Verified metadata for columns the host mapping does not declare.
    custom_fields: list[dict] = field(default_factory=list)

    def findings_by_code(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for finding in self.findings:
            counts[finding.code] = counts.get(finding.code, 0) + 1
        return counts

    @property
    def publishable(self) -> bool:
        """Structural and business-identity failures block publication."""
        blocking = {
            "MISSING_REQUIRED_HEADER",
            "NO_SERVICE_PAIRS",
            "EMPTY_SHEET",
            "UNREADABLE_SHEET",
            "MISSING_TASK_ID",
            "DUPLICATE_TASK_ID",
            "INVALID_NUMBER",
        }
        return not any(f.code in blocking for f in self.findings)


# ─────────────────────────── normalisation helpers ───────────────────────────
def clean_text(value: Any) -> str | None:
    """Whitespace-only normalisation. Values are otherwise preserved verbatim."""
    if value is None:
        return None
    text = str(value).replace("\u00a0", " ").strip()
    if not text or text in ("-", "—", "–", "N/A", "n/a"):
        return None
    return _WS.sub(" ", text)


def raw_text(value: Any) -> str | None:
    """Original text kept for lineage — trailing spaces trimmed, nothing else."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_number(value: Any) -> int | float | None:
    """Parse a number; only an empty cell maps to None."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Boolean values are not numeric counts.")
    if isinstance(value, (int, float)):
        number = float(value)
        if not isfinite(number):
            raise ValueError(f"Invalid numeric value: {value!r}")
        return int(number) if number.is_integer() else number
    text = str(value).strip()
    if not text:
        return None
    if text in _ZERO_TOKENS:
        return 0
    text = text.translate(ARABIC_DIGITS).replace(",", "").replace("٬", "")
    try:
        number = float(text)
    except ValueError as exc:
        raise ValueError(f"Invalid numeric value: {value!r}") from exc
    if not isfinite(number):
        raise ValueError(f"Invalid numeric value: {value!r}")
    return int(number) if number.is_integer() else number


def parse_date_value(value: Any) -> tuple[str | None, str | None]:
    """Return (iso_date, problem). Accepts Excel serials, ISO and day-first text."""
    if value is None:
        return None, None
    if isinstance(value, datetime):
        return value.date().isoformat(), None
    if isinstance(value, date):
        return value.isoformat(), None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # Excel serial date (1900 date system).
        if 20000 <= float(value) <= 80000:
            try:
                return (date(1899, 12, 30) + timedelta(days=int(value))).isoformat(), None
            except (ValueError, OverflowError):
                return None, "unparseable"
        return None, "unparseable"
    text = str(value).translate(ARABIC_DIGITS).strip()
    if not text or text in ("-", "—", "–"):
        return None, None
    text = text.split(" ")[0].split("T")[0]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat(), None
        except ValueError:
            continue
    return None, "unparseable"


# ─────────────────────────── structure detection ───────────────────────────
@dataclass
class Structure:
    headers: list[str]
    index: dict[str, int]
    service_pairs: list[tuple[int, int]]
    missing_required: list[str]
    # Headers that no declared mapping consumes: (position, original header).
    extra_headers: list[tuple[int, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing_required and bool(self.service_pairs)

    def to_dict(self) -> dict:
        return {
            "headers": self.headers,
            "header_count": len(self.headers),
            "service_pair_count": len(self.service_pairs),
            "service_pair_positions": [c for c, _ in self.service_pairs],
            "missing_required": self.missing_required,
            "mapped_headers": {k: v for k, v in self.index.items()},
            "unmapped_headers": [header for _, header in self.extra_headers],
        }


def detect_structure(headers: Sequence[Any]) -> Structure:
    """Map headers by meaning and discover service pairs by position."""
    cleaned = [clean_text(h) or "" for h in headers]
    index: dict[str, int] = {}

    def _first(label: str) -> int | None:
        for position, header in enumerate(cleaned):
            if header == label:
                return position
        return None

    for label, key in (
        (m.H_TASK_CODE, "task_code"),
        (m.H_DATE, "date"),
        (m.H_MONTH, "month_raw"),
        (m.H_BRANCH, "branch"),
        (m.H_LEVELS[0], "level1"),
        (m.H_LEVELS[1], "level2"),
        (m.H_LEVELS[2], "level3"),
        (m.H_LEVELS[3], "level4"),
        (m.H_LEVELS[4], "level5"),
        (m.H_LEVELS[5], "level6"),
        (m.H_TASK_DETAIL, "task_detail"),
        (m.H_VOLUNTEERS, "volunteers"),
        (m.H_NON_VOLUNTEERS, "non_volunteers"),
        (m.H_PARTICIPANTS, "participants"),
        (m.H_INDIRECT, "indirect_beneficiaries"),
        (m.H_NOTES, "notes_raw"),
    ):
        position = _first(label)
        if position is not None:
            index[key] = position

    # Service pairs: a category header immediately followed by a count header.
    # Positional rather than name-unique, so the pair count can change freely.
    pairs: list[tuple[int, int]] = []
    for position, header in enumerate(cleaned[:-1]):
        if header == m.H_SERVICE_CATEGORY and cleaned[position + 1] == m.H_SERVICE_COUNT:
            pairs.append((position, position + 1))

    # Fallback: category and count separated by unrelated columns (rare), pair
    # each category with the next unused count header.
    if not pairs:
        count_positions = [i for i, h in enumerate(cleaned) if h == m.H_SERVICE_COUNT]
        for category_position in [i for i, h in enumerate(cleaned) if h == m.H_SERVICE_CATEGORY]:
            following = [p for p in count_positions if p > category_position]
            if following:
                pairs.append((category_position, following[0]))
                count_positions.remove(following[0])

    # Every position the declared mapping already owns. Anything left over is a
    # column the source gained that the mapping does not name yet.
    consumed = set(index.values()) | {position for pair in pairs for position in pair}
    extra_headers = [
        (position, header)
        for position, header in enumerate(cleaned)
        if header and position not in consumed
    ]

    missing = [label for label in m.REQUIRED_HEADERS if _first(label) is None]
    return Structure(
        headers=cleaned,
        index=index,
        service_pairs=pairs,
        missing_required=missing,
        extra_headers=extra_headers,
    )


# ─────────────────── discovered source fields ───────────────────
# A column the mapping does not declare is never trusted by name. Its values are
# profiled, and only a bounded, non-identifying categorical field becomes a
# queryable dimension. Numeric fields are reported but not promoted to measures
# automatically, and anything identifier-like is refused.
_IDENTIFIER_HEADER = re.compile(
    r"(كود|رمز|رقم|هوية|موبايل|جوال|هاتف|هاتفى|بريد|اسم|شخص|عنوان|شارع|موقع|(?<![A-Za-z])id(?![A-Za-z])|code|uuid|phone|email|identity|serial|name|address|person)",
    re.IGNORECASE,
)
_LONG_DIGITS = re.compile(r"^\d{6,}$")

MIN_FIELD_ROWS = 2
MIN_COVERAGE = 0.2
MAX_DIMENSION_DISTINCT = 200


def field_id_for(header: str) -> str:
    """Stable, safe identifier for a discovered header.

    Derived from the normalised header text so the same column keeps the same
    id across snapshots, and restricted to ``[a-z0-9_]`` so it can never be
    interpreted as anything but a plain identifier.
    """
    normalised = clean_text(header) or ""
    digest = hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:10]
    return f"src_{digest}"


def _numeric_ratio(values: list[str]) -> float:
    if not values:
        return 0.0
    numeric = 0
    for value in values:
        try:
            parse_number(value)
            numeric += 1
        except ValueError:
            continue
    return numeric / len(values)


def classify_field(field_id: str, header: str, values: list[Any], rows_total: int) -> dict:
    """Decide whether a discovered column is safely queryable, and why."""
    present = [str(value).strip() for value in values if value not in (None, "")]
    non_null = len(present)
    distinct = len(set(present))
    coverage = (non_null / rows_total) if rows_total else 0.0
    field = {
        "field_id": field_id,
        "header": header,
        "rows": rows_total,
        "non_null": non_null,
        "distinct_count": distinct,
        "coverage": round(coverage, 4),
        "kind": "unknown",
        "status": "unusable",
        "reason": "",
    }

    if non_null < MIN_FIELD_ROWS or distinct == 0:
        field["reason"] = "empty_or_too_few_values"
        return field
    if coverage < MIN_COVERAGE:
        field["reason"] = "too_sparse"
        return field
    if distinct == 1:
        field["kind"] = "constant"
        field["reason"] = "constant_value"
        return field
    if _IDENTIFIER_HEADER.search(header):
        field["kind"] = "identifier"
        field["status"] = "rejected"
        field["reason"] = "identifier_header"
        return field
    if sum(1 for value in present if _LONG_DIGITS.match(value)) / non_null >= 0.9:
        field["kind"] = "identifier"
        field["status"] = "rejected"
        field["reason"] = "looks_like_numeric_identifier"
        return field
    if _numeric_ratio(present) >= 0.95:
        # Numeric columns are recorded for review but are never promoted to
        # measures automatically: summing an unknown number is a claim about
        # its meaning that the schema refresh cannot make. A numeric column of
        # distinct values is therefore still numeric, never an identifier.
        field["kind"] = "numeric"
        field["status"] = "not_exposed"
        field["reason"] = "numeric_is_not_a_measure_without_review"
        return field
    if distinct == non_null and non_null >= 5:
        field["kind"] = "identifier"
        field["status"] = "rejected"
        field["reason"] = "unique_per_row"
        return field
    if distinct > MAX_DIMENSION_DISTINCT:
        field["kind"] = "free_text"
        field["reason"] = "high_cardinality"
        return field

    # A bounded text column is *plausible* metadata, not approved metadata.
    # Discovery only records what the source looks like; an Owner decides that
    # the column is a dimension (and under which label) before it can be grouped
    # or filtered on. Auto-approving it would let an unreviewed source header
    # become part of the analytical vocabulary.
    field["kind"] = "categorical"
    field["status"] = "pending"
    field["reason"] = "categorical_requires_owner_approval"
    return field


# ─────────────────────────── main entry point ───────────────────────────
def transform_rows(headers: Sequence[Any], rows: Iterable[Sequence[Any]]) -> TransformResult:
    result = TransformResult()
    structure = detect_structure(headers)
    result.structure = structure.to_dict()

    if structure.missing_required:
        result.findings.append(
            Finding(
                "MISSING_REQUIRED_HEADER",
                SEVERITY_HIGH,
                ",".join(structure.missing_required),
                "الأعمدة الأساسية مفقودة من المصدر؛ لا يمكن بناء نسخة معتمدة.",
            )
        )
        return result

    if not structure.service_pairs:
        result.findings.append(
            Finding(
                "NO_SERVICE_PAIRS",
                SEVERITY_HIGH,
                "service_pairs",
                "لم يتم العثور على أزواج تصنيف/عدد الخدمات في رؤوس الأعمدة.",
            )
        )
        return result

    extra_specs = [
        (position, header, field_id_for(header))
        for position, header in structure.extra_headers
    ]
    extra_values: dict[str, list[Any]] = {field_id: [] for _, _, field_id in extra_specs}

    code_index = structure.index["task_code"]
    seen_codes: dict[str, int] = {}
    duplicate_codes: set[str] = set()
    formula_conflicts = 0
    invalid_dates = 0
    invalid_numbers = 0
    missing_codes = 0
    missing_code_rows: list[str] = []
    service_records = 0
    skipped_service_slots = 0
    tasks_with_events = 0
    row_ordinal = 0
    sourced = 0

    def cell(row: Sequence[Any], position: int | None) -> Any:
        if position is None or position >= len(row):
            return None
        return row[position]

    def number_value(value: Any, subject: str) -> int | float | None:
        nonlocal invalid_numbers
        try:
            return parse_number(value)
        except ValueError:
            invalid_numbers += 1
            result.findings.append(
                Finding(
                    "INVALID_NUMBER",
                    SEVERITY_HIGH,
                    subject,
                    f"قيمة عددية غير صالحة: {value!r}.",
                )
            )
            return None

    for row in rows:
        if row is None:
            continue
        if not any(clean_text(v) for v in row):
            continue  # blank separator row

        row_ordinal += 1
        task_code = clean_text(cell(row, code_index))
        iso_date, date_problem = parse_date_value(cell(row, structure.index.get("date")))
        branch = clean_text(cell(row, structure.index.get("branch")))
        raw_month = cell(row, structure.index.get("month_raw"))
        month_raw = None if raw_month is None else str(raw_month)

        subject = task_code or f"row:{row_ordinal}"
        volunteers = number_value(cell(row, structure.index.get("volunteers")), subject)
        non_volunteers = number_value(cell(row, structure.index.get("non_volunteers")), subject)
        participants = number_value(cell(row, structure.index.get("participants")), subject)
        indirect = number_value(cell(row, structure.index.get("indirect_beneficiaries")), subject)

        notes = raw_text(cell(row, structure.index.get("notes_raw")))
        event_group = notes

        levels = [clean_text(cell(row, structure.index.get(f"level{i}"))) for i in range(1, 7)]

        if not task_code:
            missing_codes += 1
            missing_code_rows.append(f"row:{row_ordinal}")
            result.findings.append(
                Finding("MISSING_TASK_ID", SEVERITY_HIGH, f"row:{row_ordinal}",
                        "صف بدون كود غرفة؛ لم يُنشأ له سجل مهمة.")
            )
        else:
            seen_codes[task_code] = seen_codes.get(task_code, 0) + 1
            if seen_codes[task_code] == 2:
                duplicate_codes.add(task_code)

        if date_problem:
            invalid_dates += 1
            result.findings.append(
                Finding("INVALID_DATE", SEVERITY_MEDIUM, task_code or f"row:{row_ordinal}",
                        "تاريخ غير قابل للتحليل؛ تم حفظ القيمة الخام بدون تاريخ.")
            )

        # Participants formula: reported value is preserved, conflict recorded.
        if participants is not None and volunteers is not None and non_volunteers is not None:
            expected = volunteers + non_volunteers
            if abs(float(participants) - float(expected)) > 0.001:
                formula_conflicts += 1
                result.findings.append(
                    Finding(
                        "PARTICIPANT_FORMULA_CONFLICT",
                        SEVERITY_MEDIUM,
                        task_code or f"row:{row_ordinal}",
                        f"عدد المشاركين المسجل {participants} ≠ مجموع المتطوعين وغير المتطوعين {expected}.",
                    )
                )

        if not task_code:
            continue

        sourced += 1
        if event_group:
            tasks_with_events += 1

        extra_payload: dict[str, str] = {}
        for position, _header, field_id in extra_specs:
            value = raw_text(cell(row, position))
            extra_values[field_id].append(value)
            if value is not None:
                extra_payload[field_id] = value

        month_key = iso_date[:7] if iso_date else None
        result.tasks.append(
            {
                "task_row_id": row_ordinal,
                "task_code": task_code,
                "date": iso_date,
                "month_key": month_key,
                "month_raw": month_raw,
                "branch": branch,
                "level1": levels[0],
                "level2": levels[1],
                "level3": levels[2],
                "level4": levels[3],
                "level5": levels[4],
                "level6": levels[5],
                "task_detail": clean_text(cell(row, structure.index.get("task_detail"))),
                "volunteers": volunteers,
                "non_volunteers": non_volunteers,
                "participants": participants,
                "indirect_beneficiaries": indirect,
                "notes_raw": notes,
                "event_group": event_group,
                "extras": (
                    json.dumps(extra_payload, ensure_ascii=False) if extra_payload else None
                ),
                "raw": json.dumps([None if v is None else str(v) for v in row], ensure_ascii=False),
            }
        )

        # ── wide -> long service records ──
        for slot_index, (category_pos, count_pos) in enumerate(structure.service_pairs):
            category = clean_text(cell(row, category_pos))
            count_value = number_value(cell(row, count_pos), task_code or f"row:{row_ordinal}")
            if count_value is None:
                # Empty cells have no service record; invalid values are findings.
                skipped_service_slots += 1
                continue
            if category is None:
                result.findings.append(
                    Finding(
                        "SERVICE_WITHOUT_CATEGORY",
                        SEVERITY_LOW,
                        f"{task_code}#{slot_index}",
                        f"عدد خدمة مسجل ({count_value}) بدون تصنيف.",
                    )
                )
            service_records += 1
            result.services.append(
                {
                    "service_record_id": service_records,
                    "task_row_id": row_ordinal,
                    "task_code": task_code,
                    "date": iso_date,
                    "month_key": month_key,
                    "branch": branch,
                    "slot_index": slot_index,
                    "category_raw": category,
                    "count_value": count_value,
                    "raw": json.dumps(
                        {
                            "category": None if cell(row, category_pos) is None else str(cell(row, category_pos)),
                            "count": None if cell(row, count_pos) is None else str(cell(row, count_pos)),
                        },
                        ensure_ascii=False,
                    ),
                }
            )

    for code in sorted(duplicate_codes):
        result.findings.append(
            Finding("DUPLICATE_TASK_ID", SEVERITY_HIGH, code,
                    f"كود الغرفة مكرر {seen_codes.get(code)} مرات؛ لم يتم الدمج تلقائيًا.")
        )

    if not result.tasks:
        result.findings.append(
            Finding("EMPTY_SHEET", SEVERITY_HIGH, "tasks", "لا توجد صفوف مهام صالحة في الورقة.")
        )

    # ── six-level hierarchy: recorded separately, never merged ──
    hierarchy_gaps = 0
    for task in result.tasks:
        for level in range(1, 7):
            if not task.get(f"level{level}"):
                hierarchy_gaps += 1

    result.custom_fields = [
        classify_field(field_id, header, extra_values[field_id], len(result.tasks))
        for _position, header, field_id in extra_specs
    ]

    result.stats = {
        "unmapped_columns": len(extra_specs),
        "discovered_fields": sum(
            1 for field in result.custom_fields if field["status"] == "approved"
        ),
        "rows_read": row_ordinal,
        "source_rows": row_ordinal,
        "tasks": len(result.tasks),
        "services": len(result.services),
        "service_pairs_detected": len(structure.service_pairs),
        "duplicate_task_codes": len(duplicate_codes),
        "duplicate_task_code_values": sorted(duplicate_codes),
        "missing_task_ids": missing_codes,
        "missing_task_id_rows": missing_code_rows,
        "invalid_dates": invalid_dates,
        "invalid_numbers": invalid_numbers,
        "participant_formula_conflicts": formula_conflicts,
        "skipped_service_slots": skipped_service_slots,
        "tasks_with_event_group": tasks_with_events,
        "distinct_event_groups": len({t["event_group"] for t in result.tasks if t["event_group"]}),
        "hierarchy_empty_levels": hierarchy_gaps,
        "headers_count": len(structure.headers),
    }
    return result


__all__ = [
    "transform_rows",
    "detect_structure",
    "TransformResult",
    "Finding",
    "Structure",
    "clean_text",
    "parse_number",
    "parse_date_value",
]
