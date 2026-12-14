"""RVTools import: workbook (or zip of CSV exports) -> typed DuckDB tables.

Pipeline, per recognised tab:
  1. the sheet is read by calamine (Rust) and dumped to a temporary CSV with the
     header rewritten to canonical column names (stage.py; large workbooks use a
     small pool of worker processes, one sheet per worker);
  2. DuckDB bulk-loads the CSV as VARCHAR and casts to the typed table in SQL.
Parsing and typing stay in native code, which keeps a 20k-VM export in the seconds range.
"""

from __future__ import annotations

import csv
import hashlib
import io
import logging
import multiprocessing
import os
import re
import shutil
import tempfile
import time
import zipfile
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from pathlib import Path

import duckdb
from python_calamine import CalamineWorkbook

from ..config import get_config
from . import stage
from .schema import ASBUILT_SITE, BY_TABLE, KIND_LABEL, TABS, Tab, match_sheet

BY_SHEET = {t.sheet: t for t in TABS}

log = logging.getLogger("veat.import")


class ImportError_(ValueError):
    """The file is not a usable RVTools export."""


@dataclass
class ImportResult:
    source_id: int
    filename: str
    vcenter: str                    # the vCenter, or for a Cloud Director export the Cloud Director ("VCD Server")
    rvtools_version: str
    tabs: dict[str, int] = field(default_factory=dict)
    missing_tabs: list[str] = field(default_factory=list)
    seconds: float = 0.0
    kind: str = "vcenter"           # "vcenter", "vcd", "vcfops" or an as-built source (nsx, sddcm, vcfa, avi, recovery, logs)


SOURCE_DDL = """
CREATE TABLE IF NOT EXISTS source (
    id INTEGER PRIMARY KEY,
    filename VARCHAR, sha256 VARCHAR, size_bytes BIGINT,
    vcenter VARCHAR, vcenter_version VARCHAR, rvtools_version VARCHAR,
    exported_at VARCHAR, imported_at TIMESTAMP, tabs VARCHAR, kind VARCHAR
)
"""


def ensure_schema(cur: duckdb.DuckDBPyConnection) -> None:
    cur.execute(SOURCE_DDL)
    # Projects from before 1.11 have no source kind: everything in them is a vCenter export.
    if not cur.execute("SELECT count(*) FROM duckdb_columns() WHERE schema_name = current_schema() "
                       "AND table_name = 'source' AND column_name = 'kind'").fetchone()[0]:
        cur.execute("ALTER TABLE source ADD COLUMN kind VARCHAR")
    cur.execute("UPDATE source SET kind = 'vcenter' WHERE kind IS NULL")
    for tab in TABS:
        cur.execute(tab.ddl)
    # Projects created by an older release lack the columns added to a tab since; add them (empty) in place.
    have = {(t, c) for t, c in cur.execute(
        "SELECT table_name, column_name FROM duckdb_columns() WHERE schema_name = current_schema()").fetchall()}
    for tab in TABS:
        for col in tab.columns:
            if (tab.table, col.name) not in have:
                cur.execute(f'ALTER TABLE "{tab.table}" ADD COLUMN "{col.name}" {col.sql_type}')


# Workbooks above this size are staged by worker processes, one sheet per worker.
_PARALLEL_BYTES = 4 * 1024 * 1024
_MAX_WORKERS = 4


def _stage_xlsx(path: Path, workdir: Path) -> Iterator[tuple[Tab, Path, list[str], int]]:
    """Stage every recognised sheet of a workbook, yielding (tab, csv, columns, rows) as each completes."""
    try:
        names = CalamineWorkbook.from_path(str(path)).sheet_names
    except Exception as exc:  # calamine raises several error types
        raise ImportError_(f"Not a readable Excel workbook: {exc}") from exc
    jobs = [(name, tab) for name in names if (tab := match_sheet(name)) is not None]
    args = [(str(path), name, tab.table, str(workdir / f"{tab.table}.csv")) for name, tab in jobs]
    workers = min(_MAX_WORKERS, os.cpu_count() or 1, len(args))
    done: set[str] = set()
    if workers > 1 and path.stat().st_size >= _PARALLEL_BYTES:
        try:
            # 'spawn' keeps the workers independent of this process's threads and open databases.
            with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn")) as pool:
                futures = [pool.submit(stage.stage_sheet, *a) for a in args]
                for future in as_completed(futures):
                    table, out, present, n = future.result()
                    done.add(table)
                    yield BY_TABLE[table], Path(out), present, n
        except (BrokenProcessPool, OSError) as exc:
            # Worker processes are an optimisation only: finish the remaining sheets in-process.
            log.warning("parallel staging unavailable (%s); continuing sequentially", exc)
    for a in args:
        if a[2] not in done:
            table, out, present, n = stage.stage_sheet(*a)
            yield BY_TABLE[table], Path(out), present, n


def _stage_zip(path: Path, workdir: Path) -> Iterator[tuple[Tab, Path, list[str], int]]:
    with zipfile.ZipFile(path) as zf:
        for info in zf.infolist():
            if info.is_dir() or not info.filename.lower().endswith(".csv"):
                continue
            tab = match_sheet(Path(info.filename).stem)
            if tab is None:
                continue
            text = zf.read(info).decode("utf-8-sig", errors="replace")
            first = text.split("\n", 1)[0]
            rows = list(csv.reader(io.StringIO(text), delimiter=";" if first.count(";") > first.count(",") else ","))
            width = len(rows[0]) if rows else 0
            rows = [(r + [""] * width)[:width] for r in rows if r]
            out = workdir / f"{tab.table}.csv"
            present, n = stage.write_csv(tab.table, rows, str(out), from_excel=False)
            yield tab, out, present, n


def _load(cur: duckdb.DuckDBPyConnection, tab: Tab, csv_path: Path, present: list[str], source_id: int) -> int:
    have = set(present)
    exprs = [c.cast(f'"{c.name}"') if c.name in have else "NULL" for c in tab.columns]
    names = ", ".join(f'"{c.name}"' for c in tab.columns)
    first = tab.columns[0].name
    where = f'WHERE nullif(trim("{first}"), \'\') IS NOT NULL' if first in have else ""
    cur.execute(
        f'INSERT INTO "{tab.table}" (source_id, {names}) '
        f"SELECT {source_id}, {', '.join(exprs)} "
        f"FROM read_csv(?, all_varchar = true, header = true, delim = ',', quote = '\"', escape = '\"', "
        f"max_line_size = 16777216) {where}",
        [str(csv_path)],
    )
    return cur.execute(f'SELECT count(*) FROM "{tab.table}" WHERE source_id = ?', [source_id]).fetchone()[0]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def delete_source(cur: duckdb.DuckDBPyConnection, source_id: int) -> None:
    for tab in TABS:
        cur.execute(f'DELETE FROM "{tab.table}" WHERE source_id = ?', [source_id])
    cur.execute("DELETE FROM source WHERE id = ?", [source_id])


def _export_time(value: str | None) -> str:
    """The export time as written; a native workbook date arrives as '2026-12-05 09:14:03.250000', kept to the second."""
    v = (value or "").strip()
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})\.\d+", v)
    return m.group(1).replace("T", " ") if m else v


def import_file(cur: duckdb.DuckDBPyConnection, path: Path, filename: str) -> ImportResult:
    """Import one export into the project open on ``cur`` (inside a transaction): an RVTools or VEAT Collector
    vCenter export, a VEAT Collector Cloud Director export (its sheets all start with "vcd") or a VEAT Collector
    VCF Operations export (sheets starting with "vcfops").

    Re-importing a file of the same vCenter (or Cloud Director, or VCF Operations) replaces its previous data,
    so a project always holds the latest export per vCenter, per Cloud Director and per VCF Operations.
    """
    started = time.perf_counter()
    ensure_schema(cur)
    suffix = Path(filename).suffix.lower()
    if suffix not in (".xlsx", ".xlsm", ".xls", ".zip"):
        raise ImportError_("Unsupported file type. Upload an RVTools or VEAT Collector .xlsx export, or a .zip of its CSV files.")

    source_id = cur.execute("SELECT coalesce(max(id), 0) + 1 FROM source").fetchone()[0]
    workdir = Path(tempfile.mkdtemp(prefix="veat-import-", dir=get_config().tmp_dir))
    counts: dict[str, int] = {}
    try:
        staged = _stage_zip(path, workdir) if suffix == ".zip" else _stage_xlsx(path, workdir)
        for tab, csv_path, present, n in staged:
            if n and present:
                counts[tab.sheet] = _load(cur, tab, csv_path, present, source_id)
            csv_path.unlink(missing_ok=True)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    counts = {t.sheet: counts[t.sheet] for t in TABS if t.sheet in counts}  # stable, schema order
    kinds = {BY_SHEET[k].kind for k in counts}
    if len(kinds) > 1:
        names = " and ".join(KIND_LABEL[k] for k in sorted(kinds, key=list(KIND_LABEL).index))
        raise ImportError_(f"This file mixes {names} sheets. Import each export as a separate file.")
    kind = next(iter(kinds)) if kinds else "vcenter"
    tabs = [t for t in TABS if t.kind == kind]

    missing_required = [t.sheet for t in tabs if t.required and not counts.get(t.sheet)]
    if missing_required:
        what = {"vcd": "a VEAT Collector Cloud Director export", "vcfops": "a VEAT Collector VCF Operations export"}.get(
            kind, f"a VEAT Collector {KIND_LABEL.get(kind, '')} export" if kind in ASBUILT_SITE else "an RVTools or VEAT Collector export")
        raise ImportError_(f"This does not look like {what}: required tab(s) {', '.join(missing_required)} are missing or empty.")

    if kind in ASBUILT_SITE:
        site, meta_t = ASBUILT_SITE[kind]
        ver = BY_TABLE[meta_t].columns[0].name
        vcenter = (cur.execute(
            f'SELECT coalesce((SELECT max(server) FROM "{site}" WHERE source_id = $1), (SELECT max(server) FROM "{meta_t}" WHERE source_id = $1))',
            [source_id]).fetchone()[0] or Path(filename).stem)
        meta = cur.execute(
            f'SELECT (SELECT max("{ver}") FROM "{meta_t}" WHERE source_id = $1), '
            f"(SELECT 'VEAT-Collector ' || max(veat_collector_version) FROM \"{meta_t}\" WHERE source_id = $1), "
            f"(SELECT strftime(max(xlsx_creation_datetime), '%Y-%m-%d %H:%M:%S') FROM \"{meta_t}\" WHERE source_id = $1)", [source_id]).fetchone()
    elif kind == "vcfops":
        vcenter = (cur.execute(
            "SELECT coalesce((SELECT max(ops_server) FROM vo_site WHERE source_id = $1), "
            "(SELECT max(ops_server) FROM vo_meta WHERE source_id = $1))", [source_id]).fetchone()[0] or Path(filename).stem)
        meta = cur.execute(
            "SELECT coalesce((SELECT max(version) FROM vo_site WHERE source_id = $1), (SELECT max(version) FROM vo_meta WHERE source_id = $1)), "
            "(SELECT 'VEAT-Collector ' || max(collector_version) FROM vo_meta WHERE source_id = $1), "
            "(SELECT strftime(max(created), '%Y-%m-%d %H:%M:%S') FROM vo_meta WHERE source_id = $1)", [source_id]).fetchone()
    elif kind == "vcd":
        vcenter = (cur.execute(
            "SELECT coalesce((SELECT max(vcd_server) FROM cd_site WHERE source_id = $1), "
            "(SELECT max(server) FROM cd_meta WHERE source_id = $1))", [source_id]).fetchone()[0] or Path(filename).stem)
        meta = cur.execute(
            "SELECT (SELECT max(version) FROM cd_site WHERE source_id = $1), "
            "(SELECT 'VEAT-Collector ' || max(collector_version) FROM cd_meta WHERE source_id = $1), "
            "(SELECT strftime(max(created), '%Y-%m-%d %H:%M:%S') FROM cd_meta WHERE source_id = $1)", [source_id]).fetchone()
    else:
        vcenter = (cur.execute(
            "SELECT coalesce((SELECT max(vcenter) FROM vsource WHERE source_id = $1), "
            "(SELECT max(vcenter) FROM vm WHERE source_id = $1), "
            "(SELECT max(vcenter) FROM host WHERE source_id = $1))", [source_id]).fetchone()[0]
            or Path(filename).stem)
        meta = cur.execute(
            "SELECT (SELECT max(fullname) FROM vsource WHERE source_id = $1), "
            "(SELECT coalesce('VEAT-Collector ' || max(collector_version), max(rvtools_version)) FROM vmeta WHERE source_id = $1), "
            "(SELECT max(execution_time) FROM vmeta WHERE source_id = $1)", [source_id]).fetchone()

    # Latest export wins for a given vCenter (or Cloud Director, or VCF Operations).
    for (old,) in cur.execute("SELECT id FROM source WHERE vcenter = ? AND kind = ?", [vcenter, kind]).fetchall():
        delete_source(cur, old)

    cur.execute(
        "INSERT INTO source (id, filename, sha256, size_bytes, vcenter, vcenter_version, rvtools_version, exported_at, "
        "imported_at, tabs, kind) VALUES (?, ?, ?, ?, ?, ?, ?, ?, now()::TIMESTAMP, ?, ?)",
        [source_id, filename, _sha256(path), path.stat().st_size, vcenter, meta[0], meta[1] or "",
         _export_time(meta[2]), ", ".join(f"{k}:{v}" for k, v in counts.items()), kind],
    )
    return ImportResult(
        source_id=source_id, filename=filename, vcenter=vcenter, rvtools_version=meta[1] or "",
        tabs=counts, missing_tabs=[t.sheet for t in tabs if t.sheet not in counts and (kind != "vcenter" or not t.collector_only) and not t.optional and kind not in ASBUILT_SITE],
        seconds=round(time.perf_counter() - started, 3), kind=kind,
    )
