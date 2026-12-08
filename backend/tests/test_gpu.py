"""VEAT Collector 1.6: the physical NIC behind each vmnic (model, vendor, PCI IDs) and the GPU sheets (vHostGPU, vVMGPU):
import, derived tables, Compatibility Guide matching, rules, grids, views, exports and the API."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import duckdb
import pytest

from veat.analysis import bundle, grid, hcl, hclmatch, queries, report, settings
from veat.rvtools import importer
from veat.rvtools.schema import GPU_TABLES, WCP_TABLES

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "hcl"


def test_gpu_sheets_and_nic_ids_are_imported(collector_export):
    con = duckdb.connect()
    con.execute("BEGIN")
    r = importer.import_file(con, collector_export, collector_export.name)
    con.execute("COMMIT")
    assert r.tabs["vHostGPU"] > 0 and r.tabs["vVMGPU"] > 0 and not r.missing_tabs
    nic = con.execute("SELECT model, vendor, vid, did, svid, ssid FROM host_nic WHERE driver = 'icen' LIMIT 1").fetchone()
    assert nic == ("Ethernet Controller E810-XXV for SFP", "Intel(R)", "8086", "159b", "8086", "0003")
    assert not set(GPU_TABLES) & set(WCP_TABLES)


def test_rvtools_exports_have_no_gpus(import_result, db):
    assert "vHostGPU" not in import_result.missing_tabs and "vVMGPU" not in import_result.missing_tabs
    assert db.execute("SELECT count(*) FROM host_gpu_x").fetchone()[0] == 0
    assert db.execute("SELECT sum(gpus) FROM host_x").fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM host_nic_x WHERE pci_ids IS NOT NULL").fetchone()[0] == 0
    assert "host_gpus" not in {e["key"] for e in grid.describe(gpus=False)}
    assert queries.gpus(db)["summary"]["gpus"] == 0


def test_device_tables(sv_db):
    nic = sv_db.execute("SELECT pci_ids FROM host_nic_x WHERE driver = 'bnxtnet' LIMIT 1").fetchone()[0]
    assert nic == "14e4:16d7 14e4:4140"
    modes = dict(sv_db.execute("SELECT model, any_value(mode) FROM host_gpu_x GROUP BY 1").fetchall())
    assert modes["GA100 [A100 PCIe 80GB]"] == "vGPU" and modes["TU104GL [Tesla T4]"] == "DirectPath I/O"
    h = sv_db.execute("""SELECT gpus, gpu_models, gpu_modes, nic_models FROM host_x
                         WHERE cluster = 'RUH-VDI-01' ORDER BY host LIMIT 1""").fetchone()
    assert h[0] == 4 and h[1] == "GM107GL [Tesla M10]" and h[2] == "vGPU" and h[3] == "VIC Ethernet NIC"
    c = dict(sv_db.execute("SELECT cluster, gpus FROM cluster_x WHERE gpus > 0").fetchall())
    assert c["RUH-PROD-01"] == 6 and c["RUH-VDI-01"] == 24 and c["JED-PROD-01"] == 2
    vm = sv_db.execute("SELECT count(*) FILTER (WHERE gpus > 0), count(*) FILTER (WHERE gpu LIKE 'vGPU grid_a100d-%') FROM vm_x").fetchone()
    assert vm[0] > 0 and vm[1] > 0
    # numbers or mixed case from CSV readers become 4 lower-case hex digits
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT * FROM (VALUES ('159B'), ('0x8086'), ('7'), ('8086.0'), (''), (NULL)) v(x)")
    from veat.analysis.derive import _hex
    assert [r[0] for r in con.execute(f"SELECT {_hex('x')} FROM t").fetchall()] == ["159b", "8086", "0007", "8086", None, None]


def test_gpu_vms_that_cannot_move(sv_db):
    rows = sv_db.execute("SELECT object, detail FROM finding_v WHERE rule_id = 'VM-GPU-PINNED'").fetchall()
    details = " | ".join(d for _, d in rows)
    assert "DirectPath I/O on TU104GL [Tesla T4]" in details and "vGPU vMotion not supported" in details
    assert "grid_a100d" not in details                       # the A100 vGPUs support vMotion


def test_no_hcl_leaves_the_status_empty(sv_db):
    assert sv_db.execute("SELECT count(*) FROM host_gpu_x WHERE hcl_status IS NOT NULL").fetchone()[0] == 0
    assert sv_db.execute("SELECT count(*) FROM host_nic_x WHERE hcl_status IS NOT NULL").fetchone()[0] == 0


@pytest.fixture()
def gpu_io_loaded():
    hcl.save("gpu", (EXAMPLES / "bcg-gpus-esxi-9.1-9.0.csv").read_bytes(), "gpus.csv")
    hcl.save("io", (EXAMPLES / "bcg-io-devices-esxi-9.1-9.0.csv").read_bytes(), "io.csv")
    yield
    hcl.delete("gpu")
    hcl.delete("io")


def _analysed(path: Path) -> duckdb.DuckDBPyConnection:
    from veat.analysis import engine
    con = duckdb.connect()
    con.execute("BEGIN")
    importer.import_file(con, path, path.name)
    engine.analyze(con, {})
    con.execute("COMMIT")
    return con


def test_the_hcl_matches_gpus_and_nics(gpu_io_loaded, collector_export):
    con = _analysed(collector_export)
    g = {r[0]: r[1:] for r in con.execute(
        "SELECT model, any_value(hcl_status_vcf), any_value(hcl_model), any_value(hcl_match) FROM host_gpu_x GROUP BY 1").fetchall()}
    assert g["GA100 [A100 PCIe 80GB]"] == ("listed", "NVIDIA A100 80GB PCIe", "device ID 20b5")
    assert g["GM107GL [Tesla M10]"][0] == "listed" and g["TU104GL [Tesla T4]"][0] == "listed"
    assert g["GK210GL [Tesla K80]"] == ("no_match", None, None)
    assert {r[0] for r in con.execute("SELECT object FROM finding_v WHERE rule_id = 'HCL-GPU-NO-MATCH' AND object_type = 'host'").fetchall()}
    vm = dict(con.execute("SELECT gpu_type, any_value(hcl_status_vcf) FROM vm_gpu_x WHERE is_on GROUP BY 1").fetchall())
    assert vm["vGPU"] == "listed" and vm["DirectPath I/O"] in ("listed", "no_match")
    nic = dict(con.execute("SELECT model, any_value(hcl_status_vcf) FROM host_nic_x GROUP BY 1").fetchall())
    assert nic["Ethernet Controller E810-XXV for SFP"] == "listed" and nic["MT27520 Family [ConnectX-3 Pro]"] == "no_match"
    v = queries.hcl_view(con.cursor())
    assert {x["model"] for x in v["host_gpus"]} >= {"GA100 [A100 PCIe 80GB]", "GK210GL [Tesla K80]"}
    assert any(d["pci_ids"] for d in v["devices"] if d["kind"] == "NIC")
    assert con.execute("SELECT count(*) FROM rule WHERE error IS NOT NULL").fetchone()[0] == 0


def test_io_lists_with_pci_ids_match_by_id():
    raw = (b"Brand Name,Model,Device Type,Supported Releases,_,VID,DID,SVID,SSID\n"
           b'"Intel","Intel(R) Ethernet Network Adapter E810-XXVDA2","Network","ESXi 9.1"," ","8086","159b","8086","0003"\n'
           b'"Intel","Intel(R) Ethernet Network Adapter E810-XXVDA4","Network","ESXi 9.0"," ","0x8086","159B","8086","0001"\n')
    rows = hcl.parse(raw, "io")
    assert rows[1]["ids"] == ["8086:159b:8086:0001"]
    idx = hclmatch.IoIndex(rows)
    hit, how = idx.match("Ethernet Controller E810-XXV for SFP", "NIC", "Intel(R)", ("8086", "159b", "8086", "0003"))
    assert [r["model"] for r in hit] == ["Intel(R) Ethernet Network Adapter E810-XXVDA2"] and how == "PCI IDs 8086:159b 8086:0003"
    hit, how = idx.match("Ethernet Controller E810-XXV for SFP", "NIC", "Intel(R)", ("8086", "159b", "8086", "0009"))
    assert len(hit) == 2 and "any subsystem" in how
    # vendor names pick the chip vendor's own entries
    assert hclmatch.io_vendor("Mellanox Technologies") == hclmatch.io_vendor("NVIDIA") == "nvidia"
    assert hclmatch.io_key("Intel(R) Ethernet Controller X710 for 10GbE SFP+") == hclmatch.io_key("Ethernet Controller X710 for 10GbE SFP+")


def test_gpu_model_tokens():
    assert hclmatch.gpu_model_tokens("GA100 [A100 PCIe 80GB]") == ["a100", "ga100"]
    assert hclmatch.gpu_model_tokens("NVIDIAA100-PCIE-80GB") == ["a100"]
    rows = hcl.parse((EXAMPLES / "bcg-gpus-esxi-9.1-9.0.csv").read_bytes(), "gpu")
    hit, how = hclmatch.match_host_gpu("GA107GL [A16]", "10de", "25b6", rows)     # 25b6 is listed for both A16 and A2
    assert [r["model"] for r in hit] == ["NVIDIA A16"] and how == "device ID 25b6"
    assert hclmatch.match_host_gpu("Some GPU", "1002", "20b5", rows) is None        # an NVIDIA device ID, but an AMD vendor ID


def test_views_and_exports(sv_db):
    g = queries.gpus(sv_db)
    assert g["summary"]["gpus"] == 34 and g["summary"]["vms_pinned"] > 0 and g["summary"]["vgpu_gpus"] == 30
    assert {t["name"] for t in g["types"]} == {"vGPU", "DirectPath I/O", "Shared graphics (vSGA)"}
    assert g["profiles"] and g["models"][0]["gpus"]
    detail = queries.cluster_detail(sv_db, 1, "RUH-VDI-01")
    assert len(detail["gpus"]) == 24 and {a["kind"] for a in detail["adapters"]} == {"NIC", "HBA"}
    assert detail["cluster"]["gpus"] == 24
    topo = {h["host"]: h for h in queries.topology(sv_db)["hosts"]}
    assert any(h["gpus"] for h in topo.values()) and all("nic_models" in h for h in topo.values())
    d = bundle.collect(sv_db, {"name": "x", "customer": "", "id": "x"}, settings.defaults())
    names = [n for n, _, _ in bundle.csv_files(sv_db, d)]
    assert any(n.endswith("gpus-hosts.csv") for n in names) and any(n.endswith("inventory-physical-nics.csv") for n in names)
    xlsx = report.build(sv_db, {"name": "x", "customer": "", "id": "x"}, settings.defaults())
    with zipfile.ZipFile(io.BytesIO(xlsx)) as z:
        wb = z.read("xl/workbook.xml").decode()
    assert "Host GPUs" in wb and "VM GPUs" in wb and "Physical NICs" in wb


def test_api(client, collector_export):
    pid = client.post("/api/projects", json={"name": "gpus", "customer": "QA"}).json()["id"]
    with collector_export.open("rb") as fh:
        assert client.post(f"/api/projects/{pid}/imports", files={"file": (collector_export.name, fh)}).status_code == 200
    proj = client.get(f"/api/projects/{pid}").json()
    assert proj["stats"]["gpus"] == 34 and proj["stats"]["vm_gpus"] > 0
    keys = {e["key"] for e in client.get(f"/api/projects/{pid}/inventory").json()}
    assert {"host_gpus", "vm_gpus", "pnics"} <= keys
    rows = client.get(f"/api/projects/{pid}/grid/host_gpus", params={"limit": 5}).json()
    assert rows["total"] == 34 and rows["rows"][0]["model"]
    nics = client.get(f"/api/projects/{pid}/grid/pnics", params={"limit": 1}).json()["rows"][0]
    assert nics["model"] and nics["hcl_status"] is None
    g = client.get(f"/api/projects/{pid}/gpus").json()
    assert g["summary"]["hosts"] == 12 and len(g["hosts"]) == 34
