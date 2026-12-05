"""Local file source (CSV / XLSX).

Used for offline verification and for customers who export a spreadsheet to a
shared folder. It implements the same ``DataSourceAdapter`` contract as Google
Sheets, so the transformer and the sync pipeline are identical for both.
"""

from __future__ import annotations

import csv
import os
from typing import Any

from intelligence.contracts import SourcePayload, SourceTab
from intelligence.errors import SourceError


class FileSourceAdapter:
    kind = "file"

    def __init__(self, *, path: str, tab: str = "", encoding: str = "utf-8-sig"):
        if not path:
            raise SourceError("A file path is required.")
        self.path = path
        self.tab = tab
        self.encoding = encoding

    # ── contract ──
    def describe(self) -> dict:
        return {
            "kind": self.kind,
            "path": os.path.basename(self.path),
            "tab": self.tab,
            "read_only": True,
            "exists": os.path.exists(self.path),
        }

    def list_tabs(self) -> list[SourceTab]:
        if not os.path.exists(self.path):
            raise SourceError("Source file not found.")
        suffix = os.path.splitext(self.path)[1].lower()
        if suffix in (".xlsx", ".xlsm"):
            try:
                import openpyxl
            except Exception as exc:  # pragma: no cover
                raise SourceError("openpyxl is required to read this workbook.") from exc
            workbook = openpyxl.load_workbook(self.path, read_only=True, data_only=True)
            tabs = []
            for name in workbook.sheetnames:
                sheet = workbook[name]
                header_row = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
                tabs.append(
                    SourceTab(
                        name=name,
                        headers=[("" if v is None else str(v)) for v in header_row],
                        row_count=max(0, (sheet.max_row or 1) - 1),
                    )
                )
            workbook.close()
            return tabs

        headers, count = self._csv_headers()
        return [SourceTab(name=self.tab or os.path.basename(self.path), headers=headers, row_count=count)]

    def fetch(self, tab: str, *, max_rows: int | None = None) -> SourcePayload:
        if not os.path.exists(self.path):
            raise SourceError("Source file not found.")
        suffix = os.path.splitext(self.path)[1].lower()
        if suffix in (".xlsx", ".xlsm"):
            return self._fetch_xlsx(tab, max_rows)
        return self._fetch_csv(max_rows)

    # ── csv ──
    def _csv_headers(self) -> tuple[list[str], int]:
        with open(self.path, "r", encoding=self.encoding, newline="") as handle:
            reader = csv.reader(handle)
            try:
                headers = [("" if v is None else str(v)) for v in next(reader)]
            except StopIteration:
                return [], 0
            count = sum(1 for _ in reader)
        return headers, count

    def _fetch_csv(self, max_rows: int | None) -> SourcePayload:
        with open(self.path, "r", encoding=self.encoding, newline="") as handle:
            reader = csv.reader(handle)
            rows = list(reader)
        if not rows:
            return SourcePayload(tab=self.tab, headers=[], rows=[], fetched_at=_now())
        headers = [("" if v is None else str(v)) for v in rows[0]]
        body: list[list[Any]] = [list(r) for r in rows[1:]]
        if max_rows is not None:
            body = body[:max_rows]
        return SourcePayload(tab=self.tab, headers=headers, rows=body, fetched_at=_now(),
                             source_revision=f"rows={len(body)};cols={len(headers)}")

    # ── xlsx ──
    def _fetch_xlsx(self, tab: str, max_rows: int | None) -> SourcePayload:
        try:
            import openpyxl
        except Exception as exc:  # pragma: no cover
            raise SourceError("openpyxl is required to read this workbook.") from exc
        workbook = openpyxl.load_workbook(self.path, read_only=True, data_only=True)
        try:
            name = tab or self.tab or workbook.sheetnames[0]
            if name not in workbook.sheetnames:
                raise SourceError("Tab not found in workbook.")
            sheet = workbook[name]
            rows = []
            for index, row in enumerate(sheet.iter_rows(values_only=True)):
                if max_rows is not None and index > max_rows:
                    break
                rows.append(list(row))
        finally:
            workbook.close()

        if not rows:
            return SourcePayload(tab=name, headers=[], rows=[], fetched_at=_now())
        headers = [("" if v is None else str(v)) for v in rows[0]]
        return SourcePayload(tab=name, headers=headers, rows=rows[1:], fetched_at=_now(),
                             source_revision=f"rows={len(rows) - 1};cols={len(headers)}")


def _now() -> str:
    from intelligence.eoc.repository import now_iso

    return now_iso()


__all__ = ["FileSourceAdapter"]
