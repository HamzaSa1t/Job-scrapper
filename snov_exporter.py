"""Write snov.io prospect records to a color-coded Excel file."""
from __future__ import annotations

import os
import time

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

GREEN = PatternFill("solid", fgColor="C6EFCE")
RED = PatternFill("solid", fgColor="FFC7CE")
YELLOW = PatternFill("solid", fgColor="FFEB9C")
HEADER_FILL = PatternFill("solid", fgColor="305496")

COLUMNS = ["employee_name", "company_name", "employee_email", "linkedin_url"]


def write_snov_xlsx(records: list[dict], path: str) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "prospects"

    ws.append(COLUMNS)
    for col_idx, _ in enumerate(COLUMNS, start=1):
        c = ws.cell(row=1, column=col_idx)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center", vertical="center")

    for rec in records:
        ws.append([rec.get(col) for col in COLUMNS])

    for row_idx in range(2, ws.max_row + 1):
        fill = _row_fill(records[row_idx - 2])
        for col_idx in range(1, len(COLUMNS) + 1):
            ws.cell(row=row_idx, column=col_idx).fill = fill

    widths = {"employee_name": 26, "company_name": 28, "employee_email": 34, "linkedin_url": 48}
    for col_idx, col in enumerate(COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = widths.get(col, 22)

    ws.freeze_panes = "A2"
    final_path = _save_with_fallback(wb, path)
    if final_path != path:
        print(f"[exporter] WARNING: {os.path.basename(path)} was locked (open in Excel?) — "
              f"saved to {os.path.basename(final_path)} instead.")
        print(f"[exporter] Your new data is in: {final_path}")
        print(f"[exporter] The original {os.path.basename(path)} is UNCHANGED.")
    else:
        print(f"[exporter] Wrote {len(records)} records to {final_path}")


def _save_with_fallback(wb: Workbook, path: str) -> str:
    """Save the workbook. If the target is locked (Excel has it open), write to
    a timestamped sibling file instead so the scraped data isn't lost."""
    try:
        wb.save(path)
        return path
    except PermissionError:
        base, ext = os.path.splitext(path)
        alt = f"{base}_{time.strftime('%Y%m%d_%H%M%S')}{ext}"
        wb.save(alt)
        return alt


def load_existing_records(path: str) -> list[dict]:
    """Read prospect records back from a previously-written xlsx.

    Returns [] if the file doesn't exist or can't be opened. Used so the
    scraper appends to prior runs instead of overwriting them.
    """
    if not os.path.exists(path):
        return []
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as e:
        print(f"[exporter] couldn't open {path}: {e!r} — starting fresh")
        return []
    try:
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()
    if not rows:
        return []
    headers = [(h or "").strip() for h in rows[0]]
    records = []
    for row in rows[1:]:
        rec = {}
        for i, col in enumerate(headers):
            v = row[i] if i < len(row) else None
            if isinstance(v, str) and not v.strip():
                v = None
            rec[col] = v
        if any(rec.get(c) for c in COLUMNS):
            records.append(rec)
    return records


def _row_fill(rec: dict) -> PatternFill:
    if rec.get("employee_email"):
        return GREEN
    if rec.get("linkedin_url"):
        return YELLOW
    return RED
