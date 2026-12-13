"""Sheet staging: one RVTools tab -> one CSV with canonical headers.

Kept free of heavy imports because large workbooks are staged by a small pool of
worker processes (one sheet each), which start by importing this module.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from python_calamine import CalamineWorkbook

from .schema import BY_TABLE, norm

_workbooks: dict[str, CalamineWorkbook] = {}  # per-process cache: parse shared strings once


def _open(path: str) -> CalamineWorkbook:
    wb = _workbooks.get(path)
    if wb is None:
        _workbooks.clear()
        wb = _workbooks[path] = CalamineWorkbook.from_path(path)
    return wb


def write_csv(table: str, rows: list[list], out: str, from_excel: bool) -> tuple[list[str], int]:
    """Write rows (header first) to ``out``. Returns (canonical columns present, data row count)."""
    if not rows:
        return [], 0
    tab = BY_TABLE[table]
    alias = {a: c.name for c in tab.columns for a in c.aliases}
    header, present, seen = [], [], set()
    for i, raw in enumerate(rows[0]):
        key = norm(raw)
        # VCF Operations headers carry the run's warning window ("Certificates expiring within 30 days").
        name = alias.get(key) or alias.get(re.sub(r"\bwithin \d+ days\b", "within n days", key))
        if name and name not in seen:
            seen.add(name)
            present.append(name)
            header.append(name)
        else:
            header.append(f"_x{i}")
    body = rows[1:]
    if from_excel:
        # Excel stores every number as a float; write whole numbers without the trailing '.0'.
        body = [[int(v) if type(v) is float and v.is_integer() else v for v in row] for row in body]
    with Path(out).open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(body)
    return present, len(body)


def stage_sheet(path: str, sheet: str, table: str, out: str) -> tuple[str, str, list[str], int]:
    """Worker entry point: read one sheet of the workbook at ``path`` and stage it."""
    rows = _open(path).get_sheet_by_name(sheet).to_python(skip_empty_area=True)
    present, n = write_csv(table, rows, out, from_excel=True)
    return table, out, present, n
