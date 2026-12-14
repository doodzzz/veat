"""As-built sources (VEAT Collector 1.11): the six product workbooks and the vCenter configuration sheets are imported
with a schema generated from the collector's layout; their checks; the Inventory grids per data source; the VCF
instance model and the Word document per instance; the API."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import duckdb
import gen_rvtools
import pytest
from docx import Document

from veat.analysis import asbuilt, engine, grid
from veat.rvtools import importer, schema

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
KINDS = ("sddcm", "nsx", "vcfa", "avi", "recovery", "logs")


@pytest.fixture(scope="module")
def files(tmp_path_factory) -> list[Path]:
    d = tmp_path_factory.mktemp("asbuilt")
    vc = d / "VEAT-Collector_export_all_vcsa01_2026-12-14_10.00.00.xlsx"
    ops = d / "VEAT-Collector_vcfops_export_vcf-ops01_2026-12-14_10.10.00.xlsx"
    gen_rvtools.build(str(vc), n_vms=300, seed=11, vcenter="vcsa01.corp.example", collector=True, vcfops=str(ops))
    return [vc, ops] + [EXAMPLES / f"demo-veat-collector-{k}.xlsx" for k in KINDS]


def analyse(*paths: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("BEGIN")
    for p in paths:
        importer.import_file(con, p, p.name)
    engine.analyze(con, {})
    con.execute("COMMIT")
    return con


@pytest.fixture(scope="module")
def db(files):
    return analyse(*files)


def test_schema_from_the_collector_layout():
    assert schema.COLLECTOR_LAYOUT["version"] == "1.11.0"
    kinds = {t.kind for t in schema.ASBUILT_TABS}
    assert kinds == set(KINDS)
    for t in schema.ASBUILT_TABS:
        names = [c.name for c in t.columns]
        assert names[-1] == "server" and len(set(names)) == len(names), t.table
        assert not any("_v_" in n or n.startswith(("v_", "i_")) or n.endswith("_mi_b") for n in names), (t.table, names)
    assert [t.table for t in schema.ASBUILT_TABS if t.required] == ["nx_manager", "sm_manager", "fa_site", "av_controller", "dr_site", "lg_site"]
    assert schema.ASBUILT_SITE["nsx"] == ("nx_manager", "nx_meta")
    # a 'Server' column of its own keeps the tail free
    assert [c.name for c in schema.BY_TABLE["nx_compute_manager"].columns][1:2] == ["server_address"]
    cfg = {t.table: t for t in schema.CONFIG_TABS}
    assert len(cfg) == 16 and all(t.optional and t.kind == "vcenter" for t in cfg.values())
    assert {"cfg_cluster", "cfg_host", "cfg_vds", "cfg_vsan", "cfg_vcenter", "cfg_dns"} <= set(cfg)
    assert "vsan_enabled" in {c.name for c in cfg["cfg_cluster"].columns} and "network_io_control" in {c.name for c in cfg["cfg_vds"].columns}
    assert [c.name for c in cfg["cfg_host"].columns][-2:] == ["vcenter_uuid", "vcenter"]
    assert schema.snake("Memory capacity (MiB)") == "memory_capacity_mib" and schema.snake("vCenter(s)") == "vcenters"


def test_import(db):
    src = dict(db.execute("SELECT kind, vcenter FROM source").fetchall())
    assert src == {"vcenter": "vcsa01.corp.example", "vcfops": "vcf-ops01.corp.example", "sddcm": "ruh-sddc-manager.corp.example",
                   "nsx": "ruh-nsxmgr.corp.example", "vcfa": "ruh-vcfa.corp.example", "avi": "ruh-avi.corp.example",
                   "recovery": "dr-ruh.corp.example", "logs": "ops-logs.corp.example"}
    versions = dict(db.execute("SELECT kind, vcenter_version FROM source").fetchall())
    assert versions["nsx"].startswith("9.0.1") and versions["avi"] == "31.1.1"
    assert db.execute("SELECT count(*) FROM nx_host_node").fetchone()[0] == 24
    assert db.execute("SELECT count(*) FROM sm_domain").fetchone()[0] == 2
    assert db.execute("SELECT count(*) FROM dr_replication").fetchone()[0] == 18
    # the vCenter configuration sheets of the demo vCenter
    assert db.execute("SELECT count(*) FROM cfg_host").fetchone()[0] == db.execute("SELECT count(*) FROM host_x").fetchone()[0]
    assert db.execute("SELECT count(*) FROM cfg_cluster WHERE ha_enabled").fetchone()[0] >= 6
    assert db.execute("SELECT count(*) FROM vo_collector").fetchone()[0] == 3
    st = engine.project_stats(db)
    assert st["kinds"] == {"avi": 1, "logs": 1, "nsx": 1, "recovery": 1, "sddcm": 1, "vcenter": 1, "vcfa": 1, "vcfops": 1}
    assert st["asbuilt_sources"] == 6 and st["sources"] == 8 and st["config_vcenters"] == 1


def test_import_alone(files):
    con = analyse(files[3])   # an NSX export only: no vCenter sheets required
    assert engine.project_stats(con)["kinds"] == {"nsx": 1}


def test_checks(db):
    n = dict(db.execute("SELECT rule_id, count(*) FROM finding_v GROUP BY ALL").fetchall())
    assert n["NSX-HEALTH"] == 4 and n["AVI-HEALTH"] == 5 and n["DR-HEALTH"] == 3 and n["SDDCM-HEALTH"] == 2 and n["LOGS-HEALTH"] == 2
    sev = dict(db.execute("SELECT object, severity FROM finding_v WHERE rule_id = 'AVI-HEALTH'").fetchall())
    assert sev["ruh-se-04"] == "high" and sev["cairo-web-cert"] == "medium"
    for rule in ("CFG-SSH-ON", "CFG-SYSLOG", "CFG-VLCM-COMPLIANCE", "CFG-VLCM-BASELINES", "CFG-DNS-LOOKUP", "CFG-LOCKDOWN-OFF"):
        assert n.get(rule), rule
    assert db.execute("SELECT detail FROM finding_v WHERE rule_id = 'CFG-VLCM-COMPLIANCE'").fetchone()[0].endswith("non compliant")
    assert db.execute("SELECT readiness FROM finding_v WHERE rule_id = 'CFG-DNS-LOOKUP'").fetchone()[0] == "remediate"


def test_inventory_per_source(db):
    every = grid.describe(None)
    src = {e["key"]: e["source"] for e in every}
    assert src["vms"] == "vcenter" and src["cfg_host"] == "vcenter" and src["cd_vm"] == "vcd" and src["vo_domain"] == "vcfops"
    assert src["nx_segment"] == "nsx" and src["sm_domain"] == "sddcm" and src["lg_forwarder"] == "logs"
    assert not any(k.endswith("_meta") for k in src)
    labels = {e["key"]: (e["label"], e["group"]) for e in every}
    assert labels["cfg_host"] == ("Host settings", "Configuration") and labels["nx_tier0"] == ("Tier-0 gateways", "Routing")
    some = grid.describe({"vcenter": 1, "nsx": 1}, config=False)
    assert {e["source"] for e in some} == {"vcenter", "nsx"} and not any(e["group"] == "Configuration" for e in some)
    rows = grid.query(db, "cfg_dns", limit=5, sort="name")
    assert rows["total"] > 10
    rows = grid.query(db, "nx_host_node", limit=100)
    assert rows["total"] == 24 and rows["rows"][0]["server"] == "ruh-nsxmgr.corp.example"


def test_model(db):
    m = asbuilt.model(db)
    ids = [i.id for i in m.instances]
    assert ids == ["ruh-vcf01", "jed-vcf01"]
    ruh, jed = m.instances
    assert ruh.origin == "sddcm" and ruh.sddc_manager == "ruh-sddc-manager.corp.example" and ruh.vcfops_source
    mgmt, w01 = ruh.domains
    assert (mgmt.name, mgmt.type, w01.type) == ("ruh-m01", "Management", "Workload")
    kind = {s["id"]: s["kind"] for s in m.sources}
    assert kind[mgmt.vc_source] == "vcenter" and kind[mgmt.nsx_source] == "nsx"
    assert [kind[x] for x in mgmt.avi + mgmt.dr] == ["avi", "recovery"]
    assert w01.vc_source is None and w01.nsx_source is None
    # jed-vcf01 is known to VCF Operations only; its removed domain is left out
    assert jed.origin == "vcfops" and [d.name for d in jed.domains] == ["jed-m01"]
    assert {k: len(v) for k, v in m.fleet.items()} == {"vcfops": 1, "vcfa": 1, "logs": 1} and not m.unplaced


def test_model_without_sddc_manager(files):
    con = analyse(files[0], files[3], files[5])   # vCenter, NSX and Avi only
    m = asbuilt.model(con)
    (inst,) = m.instances
    assert inst.origin == "vcenter" and inst.id == "vcsa01" and inst.domains[0].type == "vCenter"
    # NSX lands on the vCenter it manages, Avi on the domain of its NSX cloud
    assert inst.domains[0].nsx_source and inst.domains[0].avi


def test_outline(db):
    o = asbuilt.outline(db, {"name": "QA"}, {})
    ruh = o["instances"][0]
    titles = [c["title"] for c in ruh["chapters"]]
    assert titles == ["About this document", "VCF fleet services", "Instance ruh-vcf01", "Management domain ruh-m01",
                      "Workload domain ruh-w01", "Appendix: findings", "Appendix: DNS lookups"]
    mgmt = ruh["chapters"][3]
    sections = [s["title"] for s in mgmt["sections"]]
    assert sections[:6] == ["vCenter vcsa01.corp.example", "Clusters", "ESX hosts", "Networking", "Storage", "Access"]
    assert "NSX ruh-nsxmgr.corp.example" in sections and "Avi Load Balancer ruh-avi.corp.example" in sections
    assert mgmt["tables"] > 50 and all(s["tables"] for s in mgmt["sections"])
    assert any("vcsa-w01.corp.example" in g for g in ruh["gaps"]) and ruh["domains"][0]["configuration"]
    assert [f["kind"] for f in o["fleet"]] == ["vcfops", "vcfa", "logs"]


def test_word_document(db):
    data = asbuilt.docx(db, {"name": "QA estate", "customer": "QA"}, {"report_prepared_by": "pytest"}, "ruh-vcf01")
    assert zipfile.ZipFile(io.BytesIO(data)).testzip() is None
    doc = Document(io.BytesIO(data))
    heads = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
    assert "1  About this document" in heads and "4  Management domain ruh-m01" in heads
    assert any(h.startswith("4.7  NSX ruh-nsxmgr") for h in heads)
    assert len(doc.tables) > 100
    first = doc.tables[0]
    assert first.cell(0, 0).text == "Prepared by" and first.cell(0, 1).text == "pytest"
    assert doc.core_properties.author == "pytest"
    texts = {c.text for t in doc.tables[:60] for r in t.rows for c in r.cells}
    assert "ruh-nsxmgr.corp.example" in texts and "RUH-EDGE-CL01" in texts
    # the header row repeats on every page
    assert doc.tables[5].rows[0]._tr.trPr.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tblHeader") is not None
    with pytest.raises(KeyError):
        asbuilt.docx(db, {"name": "QA"}, {}, "nope")


def test_api(client, files):
    pid = client.post("/api/projects", json={"name": "as built", "customer": "QA"}).json()["id"]
    for f in files:
        with f.open("rb") as fh:
            r = client.post(f"/api/projects/{pid}/imports", files={"file": (f.name, fh)})
            assert r.status_code == 200, r.text
    st = client.get(f"/api/projects/{pid}").json()["stats"]
    assert st["kinds"]["nsx"] == 1 and st["config_vcenters"] == 1
    ents = client.get(f"/api/projects/{pid}/inventory").json()
    assert {e["source"] for e in ents} == {"vcenter", "vcfops", "sddcm", "nsx", "vcfa", "avi", "recovery", "logs"}
    assert next(e for e in ents if e["key"] == "nx_manager")["source_label"] == "NSX Manager"
    o = client.get(f"/api/projects/{pid}/asbuilt").json()
    assert [i["id"] for i in o["instances"]] == ["ruh-vcf01", "jed-vcf01"]
    r = client.get(f"/api/projects/{pid}/asbuilt/ruh-vcf01.docx")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.wordprocessing")
    assert 'filename="VEAT-as_built-ruh-vcf01-as-built.docx"' in r.headers["content-disposition"]
    assert client.get(f"/api/projects/{pid}/asbuilt/nope.docx").status_code == 404
