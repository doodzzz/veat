"""Administration › Update HCL: Broadcom Compatibility Guide CSV exports, matching and the analysis they drive."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import duckdb
import gen_rvtools
import pytest

from veat.analysis import engine, hcl, hclmatch, queries
from veat.rvtools import importer

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "hcl"
FILES = {"server": "bcg-systems-servers-esxi-9.1-9.0.csv", "cpu": "bcg-cpu-series-esxi-9.1-9.0.csv",
         "io": "bcg-io-devices-esxi-9.1-9.0.csv", "gpu": "bcg-gpus-esxi-9.1-9.0.csv",
         "ssd": "bcg-vsan-ssd-esxi-9.1-9.0.csv", "memtier": "bcg-memory-tiering-esxi-9.1-9.0.csv"}


def raw(cat: str) -> bytes:
    return (EXAMPLES / FILES[cat]).read_bytes()


@pytest.fixture()
def loaded():
    """Upload the four sample exports for one test, then remove them (the HCL is appliance-wide)."""
    for c in hcl.ORDER:
        hcl.save(c, raw(c), FILES[c])
    yield
    for c in hcl.ORDER:
        hcl.delete(c)


def analyse(path: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("BEGIN")
    importer.import_file(con, path, path.name)
    engine.analyze(con, {})
    con.execute("COMMIT")
    return con


@pytest.fixture(scope="module")
def collector_file(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("hcl") / "VEAT-Collector_export_all_2026-12-08_10.00.00.xlsx"
    gen_rvtools.build(str(path), n_vms=200, seed=8, vcenter="vcsa09.corp.example", vpc=True)
    return path


# ---- parsing -----------------------------------------------------------------------------------------------------

def test_the_four_exports_parse():
    counts = {c: len(hcl.parse(raw(c), c)) for c in hcl.ORDER}
    assert counts["server"] > 3000 and counts["cpu"] == 39 and counts["io"] > 5000 and counts["gpu"] == 51
    assert counts["ssd"] > 5000 and 700 < counts["memtier"] < 828
    srv = hcl.parse(raw("server"), "server")
    # the site writes every comma as a line break: single values are re-joined
    assert "Intel Xeon Gold 6100/5100, Silver 4100, Bronze 3100 (Skylake-SP) Series" in {r["cpu_series"] for r in srv}
    assert all(r["releases"] and all(hcl.release_key(x) in ("9.0", "9.1") for x in r["releases"]) for r in srv)
    note = next(r for r in srv if r["vcf_note"])
    assert note["vcf_note"] == "ESXi 9.0, ESXi 9.1, KB428874"
    gpu = hcl.parse(raw("gpu"), "gpu")
    assert next(g for g in gpu if g["model"].startswith("AMD Instinct"))["partner"] == "Advanced Micro Devices, Inc."
    io = hcl.parse(raw("io"), "io")
    assert any(r["restricted"] for r in io) and not all(r["restricted"] for r in io)
    assert {t for r in io for t in r["device_type"]} >= {"Network", "SAS-RAID", "FC", "NVMe"}


@pytest.mark.parametrize("cat", hcl.ORDER)
def test_a_file_under_the_wrong_category_is_refused(cat):
    other = "cpu" if cat == "server" else "server"
    with pytest.raises(hcl.HclError, match=f"This is the {hcl.CATEGORIES[cat]['title']} export"):
        hcl.parse(raw(cat), other)
    with pytest.raises(hcl.HclError, match="missing column"):
        hcl.parse(b"Name,Value\n\"a\",\"b\"\n", cat)
    with pytest.raises(hcl.HclError, match="empty"):
        hcl.parse(b"", cat)


def test_tolerant_records():
    # unescaped quote inside a value (as the site writes it), a multi-line value, a trailing empty field
    site = 'Brand Name,Model,Device Type,Supported Releases,_\n"Acme","Card 19" rack","NIC\nNetwork","ESXi 9.1\nESXi 9.0",""\n'
    assert hcl.records(site)[1] == ["Acme", 'Card 19" rack', "NIC\nNetwork", "ESXi 9.1\nESXi 9.0", ""]
    # a spreadsheet re-save: BOM, quoted header, doubled quotes, CRLF
    excel = '﻿"Brand Name","Model","Device Type","Supported Releases"\r\n"Acme","Card ""X""","Network","ESXi 9.1"\r\n'.encode()
    rows = hcl.parse(excel, "io")
    assert rows == [{"brand": "Acme", "model": 'Card "X"', "device_type": ["Network"], "releases": ["ESXi 9.1"]}]
    # the same entry twice (another device id) is merged
    dup = (b'Brand Name,Model,Device Type,Supported Releases,_\n"A","M","NVMe","ESXi 9.1"," "\n'
           b'"A","M","NVMe","ESXi 9.0","Restricted"\n')
    assert hcl.parse(dup, "io") == [{"brand": "A", "model": "M", "device_type": ["NVMe"], "releases": ["ESXi 9.1", "ESXi 9.0"],
                                     "restricted": True}]


def test_release_keys():
    assert [hcl.release_key(x) for x in ("ESXi 9.1", "ESXi 8.0 U3", "ESXi 7.0", "9.0.1", "junk")] == ["9.1", "8.0", "7.0", "9.0", None]


# ---- matching ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("cpu", "cores", "series"), [
    ("Intel(R) Xeon(R) Gold 6338 CPU @ 2.00GHz", 32, "Intel Xeon Gold 6300/5300 (Ice-Lake-SP) Series"),
    ("Intel(R) Xeon(R) Gold 6348H CPU @ 2.30GHz", 24, "Intel Xeon Gold 6300/5300 (Cooper-Lake-SP) Series"),
    ("Intel(R) Xeon(R) Gold 6248R CPU @ 3.00GHz", 24, "Intel Xeon Gold 6200/5200 (Cascade-Lake-SP/Refresh) Series"),
    ("Intel(R) Xeon(R) Gold 6154 CPU @ 3.00GHz", 18, "Intel Xeon Gold 6100/5100, Silver 4100, Bronze 3100 (Skylake-SP) Series"),
    ("Intel(R) Xeon(R) Bronze 3204 CPU @ 1.90GHz", 6, "Intel Xeon Silver 4200, Bronze 3200 (Cascade-Lake-SP/Refresh) Series"),
    ("Intel(R) Xeon(R) Platinum 8480+", 56, "Intel Xeon Platinum 8400 (Sapphire-Rapids-SP) Series"),
    ("Intel(R) Xeon(R) 6787P", 86, "Intel Xeon 6500P/6700P (Granite Rapids-SP) Series"),
    ("Intel(R) Xeon(R) E-2288G CPU @ 3.70GHz", 8, "Intel Xeon E-2200 (8-core) Series"),
    ("Intel(R) Xeon(R) E-2234 CPU @ 3.60GHz", 4, "Intel Xeon E-2200 (4 or 6-core) Series"),
    ("Intel(R) Atom(TM) CPU C3758 @ 2.20GHz", 8, "Intel Atom C3000 Series"),
    ("AMD EPYC 7402 24-Core Processor", 24, "AMD EPYC 7002/7Fx2/7Hx2 Series"),
    ("AMD EPYC 7F52 16-Core Processor", 16, "AMD EPYC 7002/7Fx2/7Hx2 Series"),
    ("AMD EPYC 7773X 64-Core Processor", 64, "AMD EPYC 7003/7003X Series"),
    ("AMD EPYC 9575F 64-Core Processor", 64, "AMD EPYC 9005 Series"),
    ("Intel(R) Xeon(R) CPU E5-2680 v4 @ 2.40GHz", 14, None),
    (None, 8, None),
])
def test_cpu_series(cpu, cores, series):
    names = [c["series"] for c in hcl.parse(raw("cpu"), "cpu")]
    assert hclmatch.match_series(cpu, cores, names) == series


def test_model_and_vendor_keys():
    assert hclmatch.model_key("ThinkSystem SR650 V3 -[7D76CTO1WW]-") == hclmatch.model_key("ThinkSystem SR650 V3")
    assert hclmatch.model_key("UCSC-C240-M5SX") == hclmatch.model_key("Cisco UCS-C240-M5SX")
    assert hclmatch.model_key("UCSB-B200-M5") == hclmatch.model_key("Cisco UCS B200 M5")
    assert hclmatch.model_key("ProLiant DL380 Gen10") != hclmatch.model_key("ProLiant DL380 Gen10 Plus")
    assert hclmatch.vendor_group("HP") == hclmatch.vendor_group("Hewlett Packard Enterprise") == "hpe"
    assert hclmatch.vendor_group("Fujitsu") == hclmatch.vendor_group("Fsas Technologies Inc.")


def test_io_and_gpu_matching():
    idx = hclmatch.IoIndex(hcl.parse(raw("io"), "io"))
    hit, how = idx.match("Intel(R) Ethernet Controller X710 for 10GbE SFP+", "NIC")
    assert how == "model name" and hit[0]["brand"] == "Intel Corporation"
    hit, how = idx.match("Smart Array P440ar", "HBA")
    assert how == "model code P440AR"
    assert idx.match("Lewisburg SATA AHCI Controller", "NIC") is None        # an HBA never matches a network row
    assert idx.match("Totally Unknown Adapter", "HBA") is None
    assert hclmatch.io_codes("Broadcom 2x25G SFP28 PCIe Gen4 x16 OCP3.0 BCM57414") == {"bcm57414"}
    assert [hclmatch.gpu_token(p) for p in ("grid_a100-8c", "nvidia_l40s-48q", "grid_t4-16q", "vmx")] == ["a100", "l40s", "t4", None]
    gpus = hcl.parse(raw("gpu"), "gpu")
    assert {g["model"] for g in hclmatch.match_gpu("l40", gpus)} == {"NVIDIA L40"}


# ---- analysis ----------------------------------------------------------------------------------------------------

def test_nothing_uploaded_changes_nothing(collector_file):
    con = analyse(collector_file)
    assert con.execute("SELECT count(*) FROM hcl_host").fetchone()[0] == 0
    assert not con.execute("SELECT count(*) FROM finding WHERE rule_id LIKE '%HCL%'").fetchone()[0]


def test_the_hcl_decides(loaded, collector_file):
    con = analyse(collector_file)
    st = {r[0]: r[1:] for r in con.execute(
        "SELECT model, server_status_vcf, cpu_hcl_status_vcf, cpu_basis FROM hcl_host GROUP BY ALL").fetchall()}
    assert st["PowerEdge R750"] == ("listed", "listed", "server")
    assert st["PowerEdge R740"][0] == "confirm"                                   # Skylake: KB 428874 note
    assert st["PowerEdge R730"] == ("no_match", "no_match", None)                 # E5-2680 v4 is not in a 9.x list
    # the CPU status follows the guide where it matched
    cpu = dict(con.execute("SELECT model, any_value(cpu_status_vcf) FROM host_x GROUP BY 1").fetchall())
    assert cpu["PowerEdge R750"] == "supported" and cpu["PowerEdge R740"] == "deprecated"
    assert con.execute("SELECT count(*) FROM host_x WHERE cpu_codename = 'Broadcom Compatibility Guide'").fetchone()[0] > 0
    rules = dict(con.execute("SELECT rule_id, count(*) FROM finding GROUP BY 1").fetchall())
    assert rules["VCF-HCL-SERVER-CONFIRM"] and rules["HCL-SERVER-NO-MATCH"] and rules["HCL-CPU-NO-MATCH"]
    # adapters the guide matched no longer get the driver-name rules; unmatched ones keep them
    dev = dict(con.execute("SELECT model, any_value(status_vcf) FROM hcl_device GROUP BY 1").fetchall())
    assert dev["MT27800 Family [ConnectX-5]"] == "listed" and dev["MT27520 Family [ConnectX-3 Pro]"] == "no_match"
    assert dev["Ethernet Controller E810-XXV for SFP"] == "listed"
    drv = {r[0] for r in con.execute("SELECT detail FROM finding WHERE rule_id = 'VCF-DRV-UNSUPPORTED'").fetchall()}
    assert drv and all("nmlx4_en" in d for d in drv)
    assert con.execute("SELECT status_vcf FROM hcl_gpu").fetchall() == [("listed",)]
    v = queries.hcl_view(con.cursor())
    assert v["summary"]["servers"]["confirm"] > 0 and {d["kind"] for d in v["devices"]} == {"HBA", "NIC"}
    assert con.execute("SELECT count(*) FROM rule WHERE error IS NOT NULL").fetchone()[0] == 0


def test_not_listed_blocks_the_cluster(collector_file):
    # a Systems / Servers list where the R750 + Ice Lake row only has ESXi 9.0
    text = raw("server").decode("utf-8")
    row = '"Dell","PowerEdge R750","Intel Xeon Gold 6300/5300 (Ice-Lake-SP) Series ","ESXi 9.1\nESXi 9.0"'
    assert row in text
    hcl.save("server", text.replace(row, row.replace('"ESXi 9.1\nESXi 9.0"', '"ESXi 9.0"')).encode(), "edited.csv")
    try:
        con = analyse(collector_file)
        hits = con.execute("SELECT DISTINCT cluster FROM finding WHERE rule_id = 'VCF-HCL-SERVER-NOT-LISTED'").fetchall()
        assert hits == [("RUH-PROD-01",)]
        assert dict(con.execute("SELECT cluster, verdict FROM cluster_readiness").fetchall())["RUH-PROD-01"] == "blocked"
        assert con.execute("SELECT any_value(cpu_status_vcf) FROM host_x WHERE model = 'PowerEdge R750'").fetchone()[0] == "not_supported"
    finally:
        hcl.delete("server")


# ---- API ---------------------------------------------------------------------------------------------------------

def test_api(client, collector_file):
    pid = client.post("/api/projects", json={"name": "hcl", "customer": "QA"}).json()["id"]
    with collector_file.open("rb") as fh:
        assert client.post(f"/api/projects/{pid}/imports", files={"file": (collector_file.name, fh)}).status_code == 200
    before = client.get(f"/api/projects/{pid}/compatibility").json()
    assert not any(x["loaded"] for x in before["hcl"]["lists"])
    try:
        r = client.post("/api/hcl/cpu", files={"file": ("x.csv", raw("server"))})
        assert r.status_code == 422 and "Systems / Servers" in r.json()["detail"]
        assert client.post("/api/hcl/nope", files={"file": ("x.csv", raw("cpu"))}).status_code == 404
        for c in hcl.ORDER:
            r = client.post(f"/api/hcl/{c}", files={"file": (FILES[c], raw(c))})
            assert r.status_code == 200 and r.json()["loaded"] and r.json()["file_name"] == FILES[c]
        ov = client.get("/api/hcl").json()
        assert [x["category"] for x in ov["categories"]] == list(hcl.ORDER) and all(x["loaded"] for x in ov["categories"])
        found = client.get("/api/hcl/server/rows", params={"q": "poweredge r750", "release": "ESXi 9.1"}).json()
        assert found["total"] >= 3 and all("R750" in r["model"] for r in found["rows"])
        # the project is re-analysed with the guide on its next view
        after = client.get(f"/api/projects/{pid}/compatibility").json()
        assert after["hcl"]["servers"] and any(c.get("hcl") == "listed" for c in after["cpus"])
        assert client.get(f"/api/projects/{pid}").json()["stats"]["hcl"] == ov["stamp"]
        z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/projects/{pid}/report-bundle.zip").content))
        names = " ".join(z.namelist())
        assert all(f"hcl-{x}.csv" in names for x in ("servers", "cpus", "io-devices", "gpus"))
        book = next(n for n in z.namelist() if n.endswith(".xlsx"))
        assert b"HCL servers" in zipfile.ZipFile(io.BytesIO(z.read(book))).read("xl/workbook.xml")
        assert client.delete("/api/hcl/gpu").json()["deleted"] is True
        assert "gpu:-," in client.get("/api/hcl").json()["stamp"]
    finally:
        for c in hcl.ORDER:
            client.delete(f"/api/hcl/{c}")
