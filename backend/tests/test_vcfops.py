"""VCF Operations from VEAT Collector 1.10 exports: import, the vCenter link, versions against the target release, the
checks, the fleet topology, convergence and cluster roles, the API and the reports. Also: the CTGW blog is gone."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import duckdb
import gen_rvtools
import pytest
import xlsxwriter
from python_calamine import CalamineWorkbook

from veat.analysis import converge, engine, grid, refdata, roles, settings, vcfops
from veat.rvtools import importer, schema


@pytest.fixture(scope="module")
def files(tmp_path_factory) -> tuple[Path, Path]:
    d = tmp_path_factory.mktemp("vcfops")
    vc = d / "VEAT-Collector_export_all_vcsa06_2026-12-13_10.00.00.xlsx"
    ops = d / "VEAT-Collector_vcfops_export_vcf-ops01_2026-12-13_10.12.00.xlsx"
    gen_rvtools.build(str(vc), n_vms=900, seed=6, vcenter="vcsa06.corp.example", collector=True, vcfops=str(ops))
    return vc, ops


def analyse(*paths: Path, stored: dict | None = None) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("BEGIN")
    for p in paths:
        importer.import_file(con, p, p.name)
    engine.analyze(con, stored or {})
    con.execute("COMMIT")
    return con


@pytest.fixture(scope="module")
def db(files):
    return analyse(*files)


@pytest.fixture(scope="module")
def only_ops(files):
    return analyse(files[1])


def findings(con, rule: str) -> list[tuple]:
    return con.execute("SELECT object, datacenter, detail, severity FROM finding_v WHERE rule_id = ? ORDER BY object", [rule]).fetchall()


def test_schema_matches_the_collector_layout():
    tabs = {t.sheet: t for t in schema.VCFOPS_TABS}
    assert len(tabs) == 18 and all(t.kind == "vcfops" and t.collector_only for t in tabs.values())
    assert all(t.columns[-1].label == "VCF Operations" for t in tabs.values())
    assert [t.sheet for t in schema.VCFOPS_TABS if t.required] == ["vcfopsSite"]
    assert len(tabs["vcfopsCertificate"].columns) == 24 and len(tabs["vcfopsPassword"].columns) == 17
    assert len(tabs["vcfopsInstance"].columns) == 22 and len(tabs["vcfopsComponent"].columns) == 18
    assert schema.match_sheet("VEAT-Collector_tabvcfopsDomain") is tabs["vcfopsDomain"]


def test_import(db, files):
    src = db.execute("SELECT kind, vcenter, vcenter_version, rvtools_version FROM source ORDER BY id").fetchall()
    assert src == [("vcenter", "vcsa06.corp.example", src[0][2], src[0][3]),
                   ("vcfops", "vcf-ops01.corp.example", "9.1.1.0", "VEAT-Collector 1.10.0")]
    # the two vcfopsSite headers carry the run's windows ("... within 30 days") and still map
    assert db.execute("SELECT certs_expiring, pw_expiring FROM vo_site").fetchone() == (2, 1)
    counts = {t.table: db.execute(f'SELECT count(*) FROM "{t.table}"').fetchone()[0] for t in schema.VCFOPS_TABS}
    assert counts["vo_instance"] == 2 and counts["vo_domain"] == 5 and counts["vo_component"] == 21 and counts["vo_release"] == 56
    assert all(counts.values()), counts
    # a newer export of the same VCF Operations replaces the old one
    con = analyse(files[1], files[1])
    assert con.execute("SELECT count(*) FROM source").fetchone()[0] == 1
    assert con.execute("SELECT count(*) FROM vo_certificate").fetchone()[0] == counts["vo_certificate"]


def test_window_header_with_another_window(tmp_path):
    t = next(t for t in schema.VCFOPS_TABS if t.sheet == "vcfopsSite")
    p = tmp_path / "VEAT-Collector_vcfops_export_x_2026-12-13_10.00.00.xlsx"
    wb = xlsxwriter.Workbook(str(p))
    ws = wb.add_worksheet("vcfopsSite")
    heads = [c.label.replace("within N days", "within 45 days" if "Certificates" in c.label else "within 7 days") for c in t.columns]
    ws.write_row(0, 0, heads)
    ws.write_row(1, 0, ["9.1.2.0" if h == "VCF Operations version" else 4 if "within" in h else "ops.example:8443" if h == "VCF Operations" else ""
                        for h in heads])
    wb.close()
    con = duckdb.connect()
    r = importer.import_file(con, p, p.name)
    assert r.kind == "vcfops" and r.vcenter == "ops.example:8443"
    assert con.execute("SELECT certs_expiring, pw_expiring, version FROM vo_site").fetchone() == (4, 4, "9.1.2.0")


def test_mixed_file_refused(tmp_path, files):
    p = tmp_path / "mixed.xlsx"
    wb = xlsxwriter.Workbook(str(p))
    for name, src in (("vInfo", files[0]), ("vcfopsSite", files[1])):
        rows = CalamineWorkbook.from_path(str(src)).get_sheet_by_name(name).to_python()
        ws = wb.add_worksheet(name)
        for i, row in enumerate(rows[:5]):
            ws.write_row(i, 0, [str(x) for x in row])
    wb.close()
    with pytest.raises(importer.ImportError_, match="mixes vCenter and VCF Operations sheets"):
        importer.import_file(duckdb.connect(), p, p.name)


def test_vcenter_link_and_instances(db):
    d = {r[0]: r[1:] for r in db.execute(
        "SELECT label, type, configured, vc_source IS NOT NULL, clusters, hosts_vc, esx_ops FROM vo_domain_x").fetchall()}
    assert d["ruh-m01"][:3] == ("Management", True, True) and d["ruh-m01"][3] > 0 and d["ruh-m01"][4] > 0
    assert d["ruh-m01"][5] == d["ruh-m01"][4] - 1          # every clustered host has an ESX certificate (the standalone one has not)
    assert d["ruh-w01"][:3] == ("Workload", True, False) and d["jed-m01"][2] is False
    assert d["vcsa-w02.corp.example"][1] is False          # not configured: labelled by its vCenter
    inst = {r[0]: r[1:] for r in db.execute(
        "SELECT instance, release, components, domains_configured, domains_linked, backup_on, hours_since_collect > 24 FROM vo_instance_x").fetchall()}
    assert inst["ruh-vcf01"] == ("9.0.1.0", 6, 2, 1, True, False)
    assert inst["jed-vcf01"] == ("9.1.0.0", 6, 1, 0, False, True)
    assert vcfops.vcenter_membership(db)[1]["domain"] == "ruh-m01"


def test_versions_against_the_target(db, files):
    comp = {(r[0], r[1]): r[2:] for r in db.execute("SELECT owner, component, bom_version, behind FROM vo_component_x").fetchall()}
    assert comp[("Fleet", "VCF Operations")] == ("9.1.2.0.25946540", True)
    assert comp[("ruh-vcf01", "Telemetry")] == (None, True)      # not in the release list: compared with the release number
    assert db.execute("SELECT count(*) FROM vo_component_x WHERE behind").fetchone()[0] == 21
    # target 9.1.1: the fleet components at 9.1.1 are current, Log Management (9.1.0) and the instances are not
    con = analyse(*files, stored={"vcf_release": "9.1.1"})
    behind = {r[0] for r in con.execute("SELECT owner || ' ' || component FROM vo_component_x WHERE behind").fetchall()}
    assert "Fleet Log Management" in behind and "Fleet VCF Operations" not in behind and "ruh-vcf01 SDDC Lifecycle" in behind
    assert len(behind) == 13


def test_rules(db):
    counts = dict(db.execute("SELECT rule_id, count(*) FROM finding WHERE rule_id LIKE 'VCFOPS-%' GROUP BY 1").fetchall())
    assert counts == {"VCFOPS-CERT-EXPIRED": 2, "VCFOPS-CERT-EXPIRING": 2, "VCFOPS-CERT-RENEW-FAILED": 1, "VCFOPS-COMPONENT-STATUS": 1,
                      "VCFOPS-DOMAIN-NO-EXPORT": 2, "VCFOPS-DOMAIN-STATE": 2, "VCFOPS-INTEGRATION-STALE": 1, "VCFOPS-NO-BACKUP": 1,
                      "VCFOPS-NODE-SERVICE": 1, "VCFOPS-NODE-STATUS": 1, "VCFOPS-PASSWORD-EXPIRED": 3, "VCFOPS-PASSWORD-EXPIRING": 1,
                      "VCFOPS-PASSWORD-POLICY": 2, "VCFOPS-SDDC-LIFECYCLE": 1, "VCFOPS-SERVICE-CERT": 1, "VCFOPS-VERSION-BEHIND": 21}
    assert not db.execute("SELECT id, error FROM rule WHERE error IS NOT NULL").fetchall()
    exp = findings(db, "VCFOPS-CERT-EXPIRED")
    assert all(f[1] == "ruh-vcf01" and f[3] == "critical" and "expired 12 days ago" in f[2] for f in exp)
    assert findings(db, "VCFOPS-CERT-EXPIRING")[0][3] == "low"     # 9 days, auto renewal on
    assert "VCF Operations for networks collector: status Unknown; import failed" in findings(db, "VCFOPS-COMPONENT-STATUS")[0][2]
    assert findings(db, "VCFOPS-SERVICE-CERT")[0][2] == "Software depot certificate of ruh-vcf01 expires in 21 days"
    # none of these reach a vCenter cluster's readiness, and the version check is a review item of the vcf track
    assert db.execute("SELECT count(*) FROM finding WHERE rule_id LIKE 'VCFOPS-%' AND cluster IS NOT NULL").fetchone()[0] == 0
    assert db.execute("SELECT readiness, tracks FROM rule WHERE id = 'VCFOPS-VERSION-BEHIND'").fetchone() == ("review", ["health", "vcf"])
    ref = db.execute("SELECT reference FROM rule WHERE id = 'VCFOPS-CERT-EXPIRED'").fetchone()[0]
    assert ref and ref.startswith("https://")


def test_topology(db, only_ops):
    t = vcfops.topology(db)
    kinds = {n["kind"] for n in t["nodes"]}
    assert {"fleet", "instance", "domain_management", "domain_workload", "component", "cluster", "host"} <= kinds
    assert t["columns"][0] == "Fleet" and len(t["columns"]) == 5
    hosts = [n for n in t["nodes"] if n["kind"] == "host"]
    comps = [n for n in t["nodes"] if n["kind"] == "component"]
    assert hosts and all(n["parents"] and n["parents"][0].startswith("k") for n in hosts)
    assert len(comps) == 21 and all(n["parents"] for n in comps)
    assert all(not n.get("parents") for n in t["nodes"] if n["kind"] in ("instance", "cluster") or n["kind"].startswith("domain"))
    ids = {n["id"] for n in t["nodes"]}
    assert all(link["from"] in ids and link["to"] in ids for link in t["links"])
    ruh = next(n for n in t["nodes"] if n["label"] == "ruh-m01")
    assert any(link["from"] == ruh["id"] for link in t["links"])
    # without vCenter exports the fleet stops at the domains
    t2 = vcfops.topology(only_ops)
    assert t2["counts"]["cluster"] == 0 and t2["counts"]["domain"] == 5
    assert all("no vCenter export" in n["badges"] for n in t2["nodes"] if n["kind"].startswith("domain") and n["detail"]["configured"])


def test_converge_and_roles(db):
    c = converge.analysis(db, settings.resolve({}))
    assert c["summary"]["vcenters"] == 1 and c["summary"]["in_vcf"] == 1   # the VCF Operations source is not a vCenter
    v = c["vcenters"][0]
    assert v["vcf"]["instance"] == "ruh-vcf01" and v["vcf"]["type"] == "Management"
    chk = next(x for x in v["checks"] if x["id"] == "sddc_manager")
    assert chk["converge"] == "fail" and chk["import"] == "fail" and "ruh-m01" in chk["detail"]
    r = {x["cluster"]: x for x in roles.listing(db)}
    mgmt = next(x for x in r.values() if x["cluster"].startswith("RUH-MGMT"))
    assert "management" in mgmt["suggested"] and "SDDC Lifecycle of VCF instance ruh-vcf01" in mgmt["reason"]
    assert all(x["vcf_domain"] == "ruh-m01 (management, ruh-vcf01)" for x in r.values())


def test_only_ops_project(only_ops):
    st = engine.project_stats(only_ops)
    assert st["vcfops_sites"] == 1 and st["vcenters"] == 0 and st["sources"] == 1 and st["vcf_instances"] == 2
    assert only_ops.execute("SELECT count(*) FROM src_x").fetchone()[0] == 0
    ov = vcfops.overview(only_ops)
    assert ov["summary"]["domains_linked"] == 0 and ov["summary"]["components_behind"] == 21 and ov["checks"]


def test_ctgw_blog_removed():
    pack = refdata.load()
    assert "ctgwseries" not in pack["sources"]
    assert "pikapod" not in json.dumps(pack)
    mig = refdata.vcfa_migration()
    assert "designs" not in mig["sources"] and not any(k in mig["design"] for k in ("A", "B", "C", "D"))
    assert {"advertised", "multi_exit", "baseline", "public"} <= set(mig["design"])
    assert pack["vcf"]["vcf_operations"]["min_version"] == "9.1"


def test_api_grids_and_reports(client, files, project):
    assert client.get(f"/api/projects/{project}/vcf-operations").status_code == 404
    assert client.get(f"/api/projects/{project}/vcf-operations/topology").status_code == 404
    names = {e["key"] for e in client.get(f"/api/projects/{project}/inventory").json()}
    assert "vo_certificate" not in names
    pid = client.post("/api/projects", json={"name": "vcf operations", "customer": "QA"}).json()["id"]
    for f in files:
        with f.open("rb") as fh:
            r = client.post(f"/api/projects/{pid}/imports", files={"file": (f.name, fh)})
            assert r.status_code == 200, r.text
    assert r.json()["import"]["kind"] == "vcfops"
    st = client.get(f"/api/projects/{pid}").json()["stats"]
    assert st["vcfops_sites"] == 1 and st["vcf_instances"] == 2 and st["vcf_domains"] == 5 and st["vcenters"] == 1
    ov = client.get(f"/api/projects/{pid}/vcf-operations").json()
    assert ov["summary"]["instances"] == 2 and len(ov["certificates"]) > 50 and ov["checks"]
    topo = client.get(f"/api/projects/{pid}/vcf-operations/topology").json()
    assert topo["counts"]["host"] > 10
    ents = {e["key"]: e for e in client.get(f"/api/projects/{pid}/inventory").json()}
    assert ents["vo_certificate"]["group"] == "VCF Operations" and "vo_meta" not in ents
    g = client.get(f"/api/projects/{pid}/grid/vo_domain", params={"limit": 10}).json()
    assert g["total"] == 5 and "vc_export" in g["rows"][0]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/projects/{pid}/report-bundle.zip").content))
    have = " ".join(z.namelist())
    for name in ("vcf-instances", "vcf-domains", "vcf-components", "vcf-management-services", "vcf-certificates", "vcf-passwords",
                 "vcf-operations-findings"):
        assert name in have, name
    from pptx import Presentation
    deck = next(n for n in z.namelist() if n.endswith(".pptx"))
    texts = " ".join(sh.text_frame.text for sl in Presentation(io.BytesIO(z.read(deck))).slides for sh in sl.shapes if sh.has_text_frame)
    assert "2 VCF instances: 21/21 components behind 9.1.2" in texts
    xl = next(n for n in z.namelist() if n.endswith(".xlsx"))
    sheets = CalamineWorkbook.from_filelike(io.BytesIO(z.read(xl))).sheet_names
    assert {"VCF instances", "VCF domains", "VCF components", "VCF certificates", "VCF passwords", "VCF Operations findings"} <= set(sheets)
    assert client.delete(f"/api/projects/{pid}").status_code == 200
    assert grid.ENTITIES["vo_component"].table == "vo_component_x"
