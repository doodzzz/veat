import csv
import io
import zipfile

import duckdb
import pytest

from veat.rvtools import importer
from veat.rvtools.schema import TABS, match_sheet, norm


@pytest.mark.parametrize("raw, expected", [
    ("Provisioned MB", "provisioned mib"), ("Provisioned MiB", "provisioned mib"), ("# CPU", "num cpu"),
    ("CPU usage %", "cpu usage pct"), ("  Cores p/s ", "cores p s"), ("Network #1", "network num 1"), (None, ""),
])
def test_header_normalisation(raw, expected):
    assert norm(raw) == expected


@pytest.mark.parametrize("name, table", [
    ("vInfo", "vm"), ("tabvInfo", "vm"), ("RVTools_tabvHost", "host"), ("vSC_VMK", "vmk"), ("dvSwitch", "dvswitch"),
    ("RVTools_export_all_2026_vInfo", None), ("Sheet1", None),
])
def test_sheet_matching(name, table):
    tab = match_sheet(name)
    assert (tab.table if tab else None) == table


def test_schema_has_no_duplicate_columns():
    for tab in TABS:
        names = [c.name for c in tab.columns]
        assert len(names) == len(set(names)), tab.sheet


def test_import_loads_every_tab(import_result):
    r = import_result
    assert r.vcenter == "vcsa01.corp.example"
    assert r.rvtools_version.startswith("4.")
    assert not r.missing_tabs
    assert r.tabs["vInfo"] == 400 and r.tabs["vHost"] == 48


def test_types_survive_the_round_trip(db):
    row = db.execute("""SELECT typeof(cpus), typeof(memory_mib), typeof(template), typeof(creation_date), typeof(provisioned_mib),
                               count(*) FILTER (WHERE creation_date IS NULL), count(*) FILTER (WHERE cpus IS NULL)
                        FROM vm GROUP BY ALL""").fetchone()
    assert row == ("BIGINT", "BIGINT", "BOOLEAN", "TIMESTAMP", "DOUBLE", 0, 0)
    assert db.execute("SELECT count(*) FROM host WHERE boot_time IS NULL OR num_cores IS NULL").fetchone()[0] == 0
    # whole numbers from Excel must not surface as '21.0'
    assert db.execute("SELECT count(*) FROM vm WHERE hw_version LIKE '%.0'").fetchone()[0] == 0


def test_annotations_with_newlines_do_not_break_rows(db):
    n = db.execute("SELECT count(*) FROM vm WHERE annotation LIKE '%' || chr(10) || '%'").fetchone()[0]
    assert n > 0
    assert db.execute("SELECT count(*) FROM vm").fetchone()[0] == 400


def test_reimport_replaces_the_same_vcenter(export):
    con = duckdb.connect()
    con.execute("BEGIN")
    importer.import_file(con, export, "first.xlsx")
    importer.import_file(con, export, "second.xlsx")
    con.execute("COMMIT")
    assert con.execute("SELECT count(*), max(filename) FROM source").fetchone() == (1, "second.xlsx")
    assert con.execute("SELECT count(*) FROM vm").fetchone()[0] == 400


def test_rejects_non_rvtools_workbook(tmp_path):
    import xlsxwriter
    path = tmp_path / "other.xlsx"
    wb = xlsxwriter.Workbook(str(path))
    wb.add_worksheet("Budget").write_row(0, 0, ["a", "b"])
    wb.close()
    con = duckdb.connect()
    con.execute("BEGIN")
    with pytest.raises(importer.ImportError_, match="vInfo"):
        importer.import_file(con, path, "other.xlsx")


def test_zip_of_csv_exports_with_old_headers(tmp_path):
    """RVTools 3.x style: CSV per tab, 'MB' units, semicolon delimiter, a subset of columns."""
    def sheet(rows, delimiter=","):
        buf = io.StringIO()
        csv.writer(buf, delimiter=delimiter).writerows(rows)
        return buf.getvalue()
    path = tmp_path / "export.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("RVTools_tabvInfo.csv", sheet([
            ["VM", "Powerstate", "Template", "CPUs", "Memory", "Provisioned MB", "In Use MB", "Cluster", "Host", "VM ID", "HW version",
             "OS according to the configuration file"],
            ["app01", "poweredOn", "False", "4", "8,192", "102400", "51200", "C1", "esx1", "vm-1", "vmx-13", "Microsoft Windows Server 2019 (64-bit)"],
            ["app02", "poweredOff", "False", "2", "4096", "51200", "1024", "C1", "esx1", "vm-2", "11", "CentOS 7 (64-bit)"]], ";"))
        zf.writestr("RVTools_tabvHost.csv", sheet([
            ["Host", "Datacenter", "Cluster", "CPU Model", "Speed", "# CPU", "Cores per CPU", "# Cores", "# Memory", "ESX Version"],
            ["esx1", "DC", "C1", "Intel(R) Xeon(R) CPU E5-2680 v4 @ 2.40GHz", "2400", "2", "14", "28", "262144", "VMware ESXi 6.7.0 build-14320388"]]))
    con = duckdb.connect()
    con.execute("BEGIN")
    r = importer.import_file(con, path, "export.zip")
    con.execute("COMMIT")
    assert r.tabs == {"vInfo": 2, "vHost": 1}
    assert con.execute("SELECT memory_mib, provisioned_mib, hw_version FROM vm ORDER BY vm").fetchall() == [
        (8192, 102400.0, "vmx-13"), (4096, 51200.0, "11")]
    from veat.analysis import engine
    con.execute("BEGIN")
    stats = engine.analyze(con, {})
    con.execute("COMMIT")
    assert stats["hosts"] == 1
    assert con.execute("SELECT hw_version FROM vm_x ORDER BY vm").fetchall() == [(13,), (11,)]
    assert con.execute("SELECT cpu_status_vcf, esx_major FROM host_x").fetchone() == ("discontinued", "6.7")
    assert not con.execute("SELECT id FROM rule WHERE error IS NOT NULL").fetchall()


def _csv(rows):
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return buf.getvalue()


_COLLECTOR_VINFO = [
    ["VM", "Powerstate", "Template", "CPUs", "Memory", "Provisioned MiB", "In Use MiB", "Datacenter", "Cluster", "Host", "VM ID",
     "HW version", "VI SDK Server"],
    ["app01", "poweredOn", "False", "4", "8192", "102400", "51200", "DC", "C1", "esx1", "vm-1", "19", "vc01.example"],
]
_COLLECTOR_VHOST = [
    ["Host", "Datacenter", "Cluster", "CPU Model", "Speed", "# CPU", "Cores per CPU", "# Cores", "# Memory", "ESX Version",
     "VI SDK Server"],
    ["esx1", "DC", "C1", "Intel(R) Xeon(R) Gold 6338 CPU @ 2.00GHz", "2000", "2", "32", "64", "524288",
     "VMware ESXi 8.0.3 build-24280767", "vc01.example"],
]


@pytest.mark.parametrize("name, table", [
    ("VEAT-Collector_tabvInfo", "vm"), ("VEAT-Collector_tabvMetaData", "vmeta"), ("veat-collector_tabdvSwitch", "dvswitch"),
    ("VEAT-Collector_export_all_2026-12-05_09.14.03", None),
])
def test_collector_sheet_names(name, table):
    tab = match_sheet(name)
    assert (tab.table if tab else None) == table


def test_zip_of_collector_csv_files(tmp_path):
    """VEAT Collector --csv output: one VEAT-Collector_tab<sheet>.csv per sheet in a folder named after the workbook."""
    folder = "VEAT-Collector_export_all_2026-12-05_09.14.03_csv/"
    path = tmp_path / "collector.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(folder + "VEAT-Collector_tabvInfo.csv", "﻿" + _csv(_COLLECTOR_VINFO))
        zf.writestr(folder + "VEAT-Collector_tabvHost.csv", _csv(_COLLECTOR_VHOST))
        zf.writestr(folder + "VEAT-Collector_tabvMetaData.csv", _csv([
            ["VEAT-Collector major version", "VEAT-Collector version", "xlsx creation datetime", "Server"],
            ["1.2", "1.2.0", "2026/12/05 09:14:03", "vc01.example"]]))
    con = duckdb.connect()
    con.execute("BEGIN")
    r = importer.import_file(con, path, "collector.zip")
    con.execute("COMMIT")
    assert r.tabs == {"vInfo": 1, "vHost": 1, "vMetaData": 1}
    assert r.vcenter == "vc01.example"
    assert r.rvtools_version == "VEAT-Collector 1.2.0"
    assert con.execute("SELECT rvtools_version, exported_at FROM source").fetchone() == ("VEAT-Collector 1.2.0", "2026/12/05 09:14:03")


def test_collector_workbook_with_native_dates(tmp_path):
    """The collector's workbook writes the creation time as a date cell; it is kept to the second."""
    from datetime import datetime

    import xlsxwriter

    path = tmp_path / "VEAT-Collector_export_all_2026-12-05_09.14.03.xlsx"
    wb = xlsxwriter.Workbook(str(path))
    for sheet, rows in (("vInfo", _COLLECTOR_VINFO), ("vHost", _COLLECTOR_VHOST)):
        ws = wb.add_worksheet(sheet)
        for i, row in enumerate(rows):
            ws.write_row(i, 0, row)
    ws = wb.add_worksheet("vMetaData")
    ws.write_row(0, 0, ["VEAT-Collector major version", "VEAT-Collector version", "xlsx creation datetime", "Server"])
    ws.write_row(1, 0, ["1.2", "1.2.0"])
    ws.write_datetime(1, 2, datetime(2026, 12, 5, 9, 14, 3, 250000), wb.add_format({"num_format": "yyyy/mm/dd hh:mm:ss"}))
    ws.write(1, 3, "vc01.example")
    wb.close()
    con = duckdb.connect()
    con.execute("BEGIN")
    r = importer.import_file(con, path, path.name)
    con.execute("COMMIT")
    assert r.rvtools_version == "VEAT-Collector 1.2.0"
    assert con.execute("SELECT exported_at FROM source").fetchone() == ("2026-12-05 09:14:03",)
    from veat.analysis import engine
    con.execute("BEGIN")
    engine.analyze(con, {})
    con.execute("COMMIT")
    assert con.execute("SELECT strftime(as_of, '%Y-%m-%d %H:%M:%S') FROM src_x").fetchone() == ("2026-12-05 09:14:03",)


def test_rvtools_metadata_keeps_its_version_and_creation_time(tmp_path):
    path = tmp_path / "rv.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("RVTools_tabvInfo.csv", _csv(_COLLECTOR_VINFO))
        zf.writestr("RVTools_tabvHost.csv", _csv(_COLLECTOR_VHOST))
        zf.writestr("RVTools_tabvMetaData.csv", _csv([
            ["RVTools major version", "RVTools version", "xlsx creation datetime", "Server"], ["4.8", "4.8.2.0", "2026/11/30 18:02:11", "vc01"]]))
    con = duckdb.connect()
    con.execute("BEGIN")
    r = importer.import_file(con, path, "rv.zip")
    con.execute("COMMIT")
    assert r.rvtools_version == "4.8.2.0"
    assert con.execute("SELECT exported_at FROM source").fetchone() == ("2026/11/30 18:02:11",)


def test_tool_label():
    from veat.rvtools.schema import tool_label
    assert tool_label("4.7.1.4") == "RVTools 4.7.1.4"
    assert tool_label("VEAT-Collector 1.2.0") == "VEAT-Collector 1.2.0"
    assert tool_label("") == tool_label(None) == ""


def test_older_project_gains_new_columns():
    """A project imported before a column was added to a tab gets the column (empty) on its next import."""
    from veat.rvtools.schema import BY_TABLE
    con = duckdb.connect()
    importer.ensure_schema(con)
    con.execute('ALTER TABLE vmeta DROP COLUMN collector_version')
    importer.ensure_schema(con)
    cols = [r[0] for r in con.execute("SELECT column_name FROM duckdb_columns() WHERE table_name = 'vmeta'").fetchall()]
    assert set(cols) == {"source_id", *(c.name for c in BY_TABLE["vmeta"].columns)}
