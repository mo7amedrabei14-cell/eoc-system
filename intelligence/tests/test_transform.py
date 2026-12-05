"""Transformation rules that protect the numbers."""

from __future__ import annotations

from collections import Counter

import pytest

from intelligence.eoc import mapping as m
from intelligence.eoc.transform import (
    detect_structure,
    parse_date_value,
    parse_number,
    transform_rows,
)
from intelligence.tests.conftest import HEADERS, row


def three_pair_headers():
    return [
        m.H_TASK_CODE, m.H_DATE, m.H_MONTH, m.H_BRANCH,
        "تصنيف النشاط", "نوع النشاط", "تفاصيل النشاط", "النوع", "اسم النوع", "نوع الحدث",
        "اسم المهمة بالتفصيل", "عدد المتطوعين", "عدد غير المتطوعين", "عدد المشاركين",
        m.H_SERVICE_CATEGORY, m.H_SERVICE_COUNT,
        m.H_SERVICE_CATEGORY, m.H_SERVICE_COUNT,
        m.H_SERVICE_CATEGORY, m.H_SERVICE_COUNT,
        m.H_INDIRECT, m.H_NOTES,
    ]


def test_production_shape_has_30_columns_seven_pairs_and_six_levels(production_rows):
    structure = detect_structure(HEADERS)
    result = transform_rows(HEADERS, production_rows)
    assert len(HEADERS) == 30
    assert len(structure.service_pairs) == 7
    assert [result.tasks[0][f"level{level}"] for level in range(1, 7)] == [
        "صحة", "عيادة", "كشف", "خدمي", "طبي", "حملة",
    ]
    assert len({task["task_code"] for task in result.tasks}) == len(production_rows)


def test_service_pair_count_is_discovered_not_assumed():
    seven = detect_structure(HEADERS)
    three = detect_structure(three_pair_headers())
    assert len(seven.service_pairs) == 7
    assert len(three.service_pairs) == 3


def test_wide_rows_become_independent_service_records():
    rows = [row("T-1", "2026-01-05", "القاهرة", services=[("أسر", 10), ("أسر", 4), ("أطفال", 2)])]
    result = transform_rows(HEADERS, rows)
    assert len(result.services) == 3
    # Same category twice is preserved: Task ID + Service is not a unique key.
    assert [s["category_raw"] for s in result.services].count("أسر") == 2
    assert result.services[0]["count_value"] == 10
    assert result.services[1]["count_value"] == 4


def test_zero_and_dash_are_records_but_empty_slots_are_not():
    rows = [
        row(
            "T-1",
            "2026-01-05",
            "القاهرة",
            services=[("أسر", 10), ("أطفال", 0), ("مسنون", None), (None, "-")],
        ),
    ]
    result = transform_rows(HEADERS, rows)
    assert len(result.services) == 3
    assert [service["count_value"] for service in result.services] == [10, 0, 0]
    assert result.stats["skipped_service_slots"] == 4
    assert result.stats["invalid_numbers"] == 0
    assert result.publishable


def test_event_group_is_trimmed_without_changing_internal_text(production_rows):
    tasks = transform_rows(HEADERS, production_rows).tasks
    groups = [task["event_group"] for task in tasks]
    assert groups == ["EVT  A", "EVT  A", "EVT A", "EVT\u00a0A", "N/A", None]
    assert len({group for group in groups if group}) == 4


def test_month_key_uses_date_only_and_preserves_source_month():
    rows = [
        row("ROOM-2025", "2025-01-05", "القاهرة", services=[("أسر", 1)]),
        row("ROOM-2026", "2026-01-05", "الجيزة", services=[("أسر", 1)]),
    ]
    baseline = transform_rows(HEADERS, rows)

    changed_month_rows = [list(source_row) for source_row in rows]
    changed_month_rows[0][2] = "unrelated source label"
    changed_month_rows[1][2] = "2025-12"
    changed = transform_rows(HEADERS, changed_month_rows)

    assert [task["month_key"] for task in changed.tasks] == ["2025-01", "2026-01"]
    assert [task["month_raw"] for task in changed.tasks] == [
        "unrelated source label",
        "2025-12",
    ]
    assert [service["month_key"] for service in changed.services] == ["2025-01", "2026-01"]
    assert Counter(task["month_key"] for task in baseline.tasks) == Counter(
        task["month_key"] for task in changed.tasks
    ) == Counter({"2025-01": 1, "2026-01": 1})
    assert "month_date_mismatches" not in changed.stats
    assert not any(f.code == "MONTH_DATE_MISMATCH" for f in changed.findings)


def test_event_group_normalizes_whitespace_only():
    rows = [
        row("T-1", "2026-01-05", "القاهرة", notes="MN - 001"),
        row("T-2", "2026-01-05", "القاهرة", notes="   MN - 001  "),
        row("T-3", "2026-01-05", "القاهرة", notes=""),
        row("T-4", "2026-01-05", "القاهرة", notes="mn - 001"),
    ]
    result = transform_rows(HEADERS, rows)
    groups = [t["event_group"] for t in result.tasks]
    assert groups[0] == groups[1] == "MN - 001"
    assert groups[2] is None  # empty never becomes a group
    assert groups[3] == "mn - 001"  # no case folding, no prefix interpretation
    assert result.stats["distinct_event_groups"] == 2


def test_participant_formula_conflict_is_recorded_not_overwritten():
    rows = [row("T-1", "2026-01-05", "القاهرة", volunteers=2, non_volunteers=3, participants=9)]
    result = transform_rows(HEADERS, rows)
    codes = {f.code for f in result.findings}
    assert "PARTICIPANT_FORMULA_CONFLICT" in codes
    assert result.tasks[0]["participants"] == 9  # source value preserved


def test_zero_participant_values_are_kept_and_checked(production_rows):
    result = transform_rows(HEADERS, production_rows)
    task = result.tasks[0]
    assert task["volunteers"] == 0
    assert task["participants"] == 0
    assert task["indirect_beneficiaries"] == 0
    assert any(f.code == "PARTICIPANT_FORMULA_CONFLICT" for f in result.findings)
    assert result.services[0]["count_value"] == 0


@pytest.mark.parametrize("zero_token", ["-", "--", "-*", "---", "----", "_"])
def test_approved_symbol_maps_to_zero_in_all_numeric_columns(zero_token):
    rows = [
        row(
            "T-SYMBOL",
            "2026-01-05",
            "القاهرة",
            volunteers=f" {zero_token} ",
            non_volunteers=zero_token,
            participants=f"\t{zero_token} ",
            services=[(f"تصنيف {i}", zero_token) for i in range(7)],
            indirect=zero_token,
        )
    ]

    result = transform_rows(HEADERS, rows)

    task = result.tasks[0]
    assert task["volunteers"] == 0
    assert task["non_volunteers"] == 0
    assert task["participants"] == 0
    assert task["indirect_beneficiaries"] == 0
    assert [service["count_value"] for service in result.services] == [0] * 7
    assert result.stats["invalid_numbers"] == 0
    assert result.publishable


def test_duplicate_task_ids_are_flagged_not_merged():
    rows = [
        row("T-9", "2026-01-05", "القاهرة"),
        row("T-9", "2026-01-06", "الجيزة"),
    ]
    result = transform_rows(HEADERS, rows)
    assert len(result.tasks) == 2
    assert [task["task_row_id"] for task in result.tasks] == [1, 2]
    assert result.stats["duplicate_task_codes"] == 1
    assert result.stats["duplicate_task_code_values"] == ["T-9"]
    assert not result.publishable
    assert any(f.code == "DUPLICATE_TASK_ID" for f in result.findings)


def test_six_levels_stay_independent():
    rows = [row("T-1", "2026-01-05", "القاهرة", levels=("صحة", "عيادة", "كشف", None, None, "حملة"))]
    result = transform_rows(HEADERS, rows)
    task = result.tasks[0]
    assert task["level1"] == "صحة"
    assert task["level6"] == "حملة"  # lower levels queryable without parents
    assert task["level4"] is None
    assert result.stats["hierarchy_empty_levels"] == 2


def test_event_type_and_event_group_are_different_fields():
    rows = [row("T-1", "2026-01-05", "القاهرة", notes="MN - 001",
                levels=("صحة", "عيادة", "كشف", "خدمي", "طبي", "حملة"))]
    task = transform_rows(HEADERS, rows).tasks[0]
    assert task["level6"] == "حملة"
    assert task["event_group"] == "MN - 001"


def test_missing_required_header_blocks_publication():
    headers = [h for h in HEADERS if h != m.H_BRANCH]
    result = transform_rows(headers, [row("T-1", "2026-01-05", "القاهرة")])
    assert not result.publishable
    assert any(f.code == "MISSING_REQUIRED_HEADER" for f in result.findings)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("١٢", 12),
        ("1,250", 1250),
        ("0", 0),
        ("-", 0),
        ("--", 0),
        ("-*", 0),
        ("---", 0),
        ("----", 0),
        ("_", 0),
        (" - ", 0),
        ("-5", -5),
        ("", None),
        (None, None),
        (7, 7),
    ],
)
def test_number_parsing(value, expected):
    assert parse_number(value) == expected


@pytest.mark.parametrize("value", ["غير متاح", "N/A", True, "--x", "*-", "__"])
def test_nonempty_invalid_number_is_not_silently_converted_to_none(value):
    with pytest.raises(ValueError):
        parse_number(value)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("2026-01-05", "2026-01-05"),
        ("05/01/2026", "2026-01-05"),
        ("5/1/2026", "2026-01-05"),
        (46027, "2026-01-05"),
        ("", None),
    ],
)
def test_date_parsing(value, expected):
    iso, problem = parse_date_value(value)
    assert iso == expected
    assert problem is None


def test_unparseable_date_is_reported():
    iso, problem = parse_date_value("٣٢/١٣/٢٠٢٦")
    assert iso is None
    assert problem == "unparseable"


def test_missing_task_id_is_reported_and_blocks_publication():
    rows = [row("", "2026-01-05", "القاهرة")]
    result = transform_rows(HEADERS, rows)
    assert result.tasks == []
    assert result.stats["rows_read"] == 1
    assert result.stats["missing_task_ids"] == 1
    assert result.stats["missing_task_id_rows"] == ["row:1"]
    assert not result.publishable
    assert any(f.code == "MISSING_TASK_ID" for f in result.findings)


def test_raw_lineage_is_preserved():
    rows = [row("T-1", "2026-01-05", "القاهرة", services=[("أسر", 10)])]
    result = transform_rows(HEADERS, rows)
    assert result.tasks[0]["raw"]
    assert "أسر" in result.services[0]["raw"]
