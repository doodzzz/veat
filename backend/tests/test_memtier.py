"""NVMe Memory Tiering: host disks (VEAT Collector 1.7 vHostDisk, vHBA fallback), the vSAN SSD and Memory Tiering lists,
and the per-cluster assessment."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import duckdb
import gen_rvtools
import pytest

from veat.analysis import engine, hcl, hclmatch, memtier, settings
from veat.rvtools import importer

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "hcl"
LISTS = {"ssd": "bcg-vsan-ssd-esxi-9.1-9.0.csv", "memtier": "bcg-memory-tiering-esxi-9.1-9.0.csv"}


def analyse(path: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("BEGIN")
    importer.import_file(con, path, path.name)
    engine.analyze(con, {})
    con.execute("COMMIT")
    return con


@pytest.fixture(scope="module")
def collector_file(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("mt") / "VEAT-Collector_export_all_2026-12-09_10.00.00.xlsx"
    gen_rvtools.build(str(path), n_vms=400, seed=11, vcenter="vcsa11.corp.example", vpc=True)
    return path


@pytest.fixture(scope="module")
def rvtools_file(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("mt") / "RVTools_export_all_2026-12-09.xlsx"
    gen_rvtools.build(str(path), n_vms=400, seed=11, vcenter="vcsa12.corp.example")
    return path


@pytest.fixture()
def lists():
    for c, f in LISTS.items():
        hcl.save(c, (EXAMPLES / f).read_bytes(), f)
    yield
    for c in LISTS:
        hcl.delete(c)


def by_cluster(r: dict) -> dict[str, dict]:
    return {c["cluster"]: c for c in r["clusters"]}


# ---- lists and matching ------------------------------------------------------------------------------------------

def test_the_two_lists_parse_and_are_told_apart():
    ssd = hcl.parse((EXAMPLES / LISTS["ssd"]).read_bytes(), "ssd")
    mt = hcl.parse((EXAMPLES / LISTS["memtier"]).read_bytes(), "memtier")
    assert len(ssd) > 5000 and 700 < len(mt) < 828
    assert all(r["tiers"] for r in ssd[:50]) and {hcl.release_key(x) for r in ssd for x in r["releases"]} == {"9.0", "9.1"}
    assert hcl.detect(["Partner Name", "Model", "Supported Releases"]) == "memtier"
    assert hcl.detect(["Partner Name", "Model", "Tier", "Supported Releases"]) == "ssd"
    assert hcl.detect(["Partner Name", "Model", "CPU Series", "Supported Releases"]) == "server"
    with pytest.raises(hcl.HclError, match="This is the vSAN SSD export"):
        hcl.parse((EXAMPLES / LISTS["ssd"]).read_bytes(), "memtier")
    with pytest.raises(hcl.HclError, match="This is the Memory Tiering export"):
        hcl.parse((EXAMPLES / LISTS["memtier"]).read_bytes(), "ssd")
    assert hcl.release_key("ESXi 9.0 (vSAN  9.0)") == "9.0" and hcl.release_key("ESXi 8.0 U3 (vSAN  8.0 Update 3)") == "8.0"


def test_disk_model_keys_codes_and_capacity():
    assert hclmatch.disk_key("Dell Ent NVMe SED P5600 MU U.2 3.2TB") == hclmatch.disk_key("Dell Ent NVMe P5600 MU U.2 3.2TB") == "p5600mu32tb"
    assert hclmatch.disk_key("Dell Ent NVMe P5620 MU U.2 1.6TB") == hclmatch.disk_key("Dell Ent NVMe P5620 MU 1.6TB")
    assert hclmatch.disk_capacity_gb("Dell Ent NVMe CM7 U.2 MU 3.2TB/XFNX0") == 3200
    assert hclmatch.disk_capacity_gb("HPE 960GB NVMe Main RI CD6 SSD") == 960
    assert hclmatch.disk_capacity_gb("MO001600KXPTR") is None
    assert hclmatch.disk_codes("Dell Ent NVMe CM7 U.2 MU 3.2TB/XFNX0") == {"cm7", "xfnx0"}
    assert "3dnand" in hclmatch.disk_codes("NVMe Datacenter SSD [3DNAND] SE/ME U.2 (P4510/P4610/P5510/P5520/P5600)")


def test_disk_index_matches():
    mt = hclmatch.DiskIndex(hcl.parse((EXAMPLES / LISTS["memtier"]).read_bytes(), "memtier"))
    ssd = hclmatch.DiskIndex(hcl.parse((EXAMPLES / LISTS["ssd"]).read_bytes(), "ssd"))
    hit, how = mt.match("Dell Ent NVMe P5600 MU U.2 3.2TB", "Dell Inc.", 3200)
    assert how == "model name" and all("P5600" in r["model"] and "3.2TB" in r["model"] for r in hit)
    hit, how = mt.match("Dell Ent NVMe CM7 U.2 MU 3.2TB", "Dell Inc.", 3200)
    assert "CM7" in hit[0]["model"] and "3.2TB" in hit[0]["model"]
    assert mt.match("Dell Ent NVMe CM6 RI 1.92TB", "Dell Inc.", 1920) is None          # read intensive: not for tiering
    assert ssd.match("Dell Ent NVMe CM6 RI 1.92TB", "Dell Inc.", 1920)                  # ... but a vSAN SSD
    hit, how = mt.match("Dell NVMe CM6 MU", "Dell Inc.", 1600)                          # no capacity in the name: the device's size
    assert all("1.6TB" in r["model"] for r in hit) and how == "model code CM6 + 1.6 TB"
    assert mt.match("Dell NVMe CM6 MU", "Dell Inc.", 1000) is None                      # no such capacity: another drive
    hit, how = ssd.match("SAMSUNG MZWLJ3T8HBLS-00007", "Dell Inc.", 3840)
    assert "MZWLJ3T8HBLS-00007" in hit[0]["model"] and how.startswith("model code")
    # An adapter's PCI name (RVTools vHBA) is not a drive model: no loose code match
    assert mt.match("NVMe SSD Controller CM6", "Dell Inc.", None, strict=True) is None
    assert mt.match("NVMe SSD Controller CM6", "Dell Inc.", None) is not None
    assert mt.match("MO001600KXPTR", "HPE", 1600) is None


# ---- import and the derived disk table ---------------------------------------------------------------------------

def test_collector_disks_are_imported(collector_file):
    con = analyse(collector_file)
    n, nvme = con.execute("SELECT count(*), count(*) FILTER (WHERE nvme) FROM host_disk_x").fetchone()
    assert n > nvme > 0
    assert con.execute("SELECT count(*) FROM host_disk_x WHERE data_source <> 'vHostDisk'").fetchone()[0] == 0
    uses = dict(con.execute("SELECT use, count(*) FROM host_disk_x GROUP BY 1").fetchall())
    assert {"free", "vmfs", "vsan", "tier", "not_nvme"} <= set(uses)
    tier = con.execute("SELECT memory_tiering, tier_nvme_mib, tier_nvme_pct, pmem_mib FROM host WHERE tier_nvme_mib > 0").fetchall()
    assert len(tier) == 1 and tier[0][0] == "softwareTiering" and tier[0][2] == 25
    assert con.execute("SELECT count(*) FROM host WHERE memory_tiering = 'noTiering'").fetchone()[0] > 10
    ds = con.execute("SELECT datastores, use FROM host_disk_x WHERE coalesce(datastores, '') <> '' LIMIT 1").fetchone()
    assert ds[0].endswith("-nvme-01") and ds[1] == "vmfs"
    stats = engine.project_stats(con)
    assert stats["nvme_devices"] == nvme
    con.close()


def test_rvtools_exports_fall_back_to_nvme_adapters(rvtools_file):
    con = analyse(rvtools_file)
    rows = con.execute("SELECT DISTINCT data_source, use, transport FROM host_disk_x").fetchall()
    assert rows and all(r == ("vHBA", "unknown", "PCIe") for r in rows)
    r = memtier.analysis(con, settings.resolve({}))
    assert r["data"]["disk_sheet"] is False and r["data"]["hosts_from_hba"] > 0
    assert r["summary"]["gain_gib"] == 0                          # no device sizes: no gain is claimed
    mgmt = next(c for c in r["clusters"] if c["cluster"].startswith("RUH-MGMT-01"))
    assert any("probably vSAN disks" in i["text"] for i in mgmt["issues"])
    vdi = next(c for c in r["clusters"] if c["cluster"].startswith("RUH-VDI-01"))
    assert vdi["verdict"] == "not_ready" and "NVMe adapters only" in vdi["issues"][0]["text"]
    con.close()


# ---- assessment --------------------------------------------------------------------------------------------------

def test_cluster_verdicts_with_the_lists(collector_file, lists):
    con = analyse(collector_file)
    r = memtier.analysis(con, settings.resolve({}))
    cl = by_cluster(r)
    assert cl["RUH-PROD-01"]["verdict"] == "ready" and cl["RUH-PROD-01"]["gain_gib"] > 0
    assert cl["RUH-PROD-02"]["verdict"] == "review" and cl["RUH-PROD-02"]["issues"][0]["text"] == "No HCL Match in the Memory Tiering list"
    assert cl["RUH-DB-01"]["verdict"] == "not_ready" and "VMFS" in cl["RUH-DB-01"]["issues"][0]["text"]
    assert cl["RUH-MGMT-01"]["verdict"] == "not_ready" and "vSAN" in cl["RUH-MGMT-01"]["issues"][0]["text"]
    assert cl["RUH-VDI-01"]["verdict"] == "not_ready" and cl["RUH-VDI-01"]["issues"][0]["text"] == "No NVMe device"
    assert cl["JED-PROD-01"]["verdict"] == "not_ready"
    assert cl["JED-PROD-01"]["issues"][0]["text"].startswith("Device not on the Memory Tiering list")
    edge = cl["JED-EDGE-01"]
    assert edge["verdict"] == "ready" and edge["active"] == 1 and edge["ready"] == 2
    hosts = {h["host"]: h for h in r["hosts"]}
    h = next(x for x in hosts.values() if x["cluster"] == "RUH-PROD-01")
    assert h["verdict"] == "ready" and h["device"]["mt_status"] == "listed" and h["nvme_usable"] == 2
    assert h["tier_gib"] == h["dram_gib"]                                   # 1:1, the 3.2 TB device is large enough
    assert any(c["text"].startswith("ESX 8.0") for c in h["checks"])
    dev = next(d for d in r["devices"] if d["model"] == "Dell Ent NVMe CM6 RI 1.92TB")
    assert dev["mt_status"] == "not_listed" and dev["ssd_status"] == "listed" and "vSAN SSD" in dev["mt_match"]
    s = r["summary"]
    assert s["hosts_active"] == 1 and s["nvme_listed"] > 0 and s["clusters_ready"] == 2
    assert r["sources"]["requirements"].startswith("https://techdocs.broadcom.com/") and r["release"] == "9.1.2"
    con.close()


def test_ratio_capacity_and_limits(collector_file, lists):
    con = analyse(collector_file)
    base = by_cluster(memtier.analysis(con, settings.resolve({})))["RUH-PROD-01"]
    double = by_cluster(memtier.analysis(con, settings.resolve({}), 200))["RUH-PROD-01"]
    assert double["tier_gib"] == 2 * base["tier_gib"]                       # 768 GiB DRAM x 2, still within the 3.2 TB device
    quad = by_cluster(memtier.analysis(con, settings.resolve({}), 400))["RUH-PROD-01"]
    assert quad["tier_gib"] < 4 * base["tier_gib"]                         # limited by the device size
    host = next(h for h in memtier.analysis(con, settings.resolve({}), 400)["hosts"] if h["cluster"] == "RUH-PROD-01")
    assert any("smaller than DRAM x 400%" in c["text"] for c in host["checks"])
    assert base["supported_vram_gib"] >= base["today_vram_gib"] and base["logical_ha_gib"] < base["logical_gib"]
    assert base["limited_by"] in ("active memory", "capacity")
    con.close()


def test_without_the_lists_devices_are_to_confirm(collector_file):
    con = analyse(collector_file)
    r = memtier.analysis(con, settings.resolve({}))
    assert not r["lists"]["memtier"]["loaded"]
    assert by_cluster(r)["RUH-PROD-01"]["verdict"] == "review"
    h = next(x for x in r["hosts"] if x["cluster"] == "RUH-PROD-01")
    assert any("Memory Tiering list not uploaded" in c["text"] for c in h["checks"])
    con.close()


def test_persistent_memory_blocks_and_dram_only_vms(collector_file, lists):
    con = analyse(collector_file)
    host = con.execute("SELECT host FROM host_x WHERE cluster = 'RUH-PROD-01' ORDER BY host LIMIT 1").fetchone()[0]
    con.execute("UPDATE host_x SET pmem_mib = 262144 WHERE host = ?", [host])
    r = memtier.analysis(con, settings.resolve({}))
    h = next(x for x in r["hosts"] if x["host"] == host)
    assert h["verdict"] == "not_ready" and "Persistent memory" in h["checks"][0]["text"]
    assert by_cluster(r)["RUH-PROD-01"]["verdict"] == "partial"
    reasons = {w for v in r["dram_only"] for w in v["reasons"]}
    assert {"Fault Tolerance", "vGPU (PCI passthrough device)"} <= reasons
    assert all(v["reasons"] for v in r["dram_only"])
    # a large VM (more than 512 GB and 64 vCPUs) stays in DRAM
    vm = con.execute("SELECT vm FROM vm_x WHERE is_on AND cluster = 'RUH-DB-01' LIMIT 1").fetchone()[0]
    con.execute("UPDATE vm_x SET memory_mib = 600 * 1024, cpus = 96 WHERE vm = ?", [vm])
    r = memtier.analysis(con, settings.resolve({}))
    big = next(v for v in r["dram_only"] if v["vm"] == vm)
    assert big["reasons"] == ["Large VM (more than 512 GB and 64 vCPUs)"]
    con.close()


def test_api_bundle_and_grid(client, collector_file, lists):
    pid = client.post("/api/projects", json={"name": "memory tiering", "customer": "QA"}).json()["id"]
    with collector_file.open("rb") as fh:
        assert client.post(f"/api/projects/{pid}/imports", files={"file": (collector_file.name, fh)}).status_code == 200
    r = client.get(f"/api/projects/{pid}/memory-tiering").json()
    assert r["ratio_pct"] == 100 and r["summary"]["clusters_ready"] == 2
    assert client.get(f"/api/projects/{pid}/memory-tiering?ratio=200").json()["ratio_pct"] == 200
    assert client.get(f"/api/projects/{pid}/memory-tiering?ratio=500").status_code == 422
    assert client.get(f"/api/projects/{pid}").json()["stats"]["nvme_devices"] > 0
    g = client.get(f"/api/projects/{pid}/grid/host_disks", params={"limit": 5}).json()
    assert g["total"] > 0 and "mt_status" in g["rows"][0]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/projects/{pid}/report-bundle.zip").content))
    names = " ".join(z.namelist())
    assert all(f"memory-tiering-{x}.csv" in names for x in ("clusters", "hosts", "nvme-devices", "dram-vms"))
    book = next(n for n in z.namelist() if n.endswith(".xlsx"))
    wb = zipfile.ZipFile(io.BytesIO(z.read(book))).read("xl/workbook.xml")
    assert b"Memory tiering" in wb and b"Host disks" in wb
    assert client.delete(f"/api/projects/{pid}").status_code == 200
