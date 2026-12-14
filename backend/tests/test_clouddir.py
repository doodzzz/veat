"""VMware Cloud Director from VEAT Collector 1.8 exports: import, the vCenter join, the tenant topology, the VCF Automation
counterpart, the health and migration checks, the API and the reports."""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import duckdb
import gen_rvtools
import pytest
import xlsxwriter
from python_calamine import CalamineWorkbook

from veat.analysis import clouddir, engine, grid, rules, settings, vcfa
from veat.rvtools import importer, schema


@pytest.fixture(scope="module")
def files(tmp_path_factory) -> tuple[Path, Path]:
    d = tmp_path_factory.mktemp("vcd")
    vc = d / "VEAT-Collector_export_all_2026-12-09_10.00.00.xlsx"
    cd = d / "VEAT-Collector_vcd_export_2026-12-09_10.07.00.xlsx"
    gen_rvtools.build(str(vc), n_vms=900, seed=5, vcenter="vcsa05.corp.example", collector=True, vcd=str(cd))
    return vc, cd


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


@pytest.fixture(scope="module")
def only_vcd(files):
    return analyse(files[1])


S = settings.resolve({})


def sid(con) -> int:
    return con.execute("SELECT id FROM source WHERE kind = 'vcd'").fetchone()[0]


def findings(con, rule: str) -> list[tuple]:
    return con.execute("SELECT object, datacenter, detail, readiness FROM finding_v WHERE rule_id = ? ORDER BY object", [rule]).fetchall()


# ---- import ------------------------------------------------------------------------------------------------------

def test_schema_matches_the_collector_layout():
    assert len(schema.VCD_TABS) == 48 and all(t.kind == "vcd" and t.collector_only for t in schema.VCD_TABS)
    assert all(t.columns[-1].name == "vcd_server" for t in schema.VCD_TABS)
    assert schema.match_sheet("VEAT-Collector_tabvcdOrgNetwork").table == "cd_net"
    assert schema.match_sheet("vCD").table == "vm_cd"            # the CD drive sheet of the vCenter workbook is unaffected
    assert len({t.table for t in schema.TABS}) == len(schema.TABS)


def test_import_kinds_and_replacement(files):
    vc, cd = files
    con = duckdb.connect()
    con.execute("BEGIN")
    r1 = importer.import_file(con, vc, vc.name)
    r2 = importer.import_file(con, cd, cd.name)
    assert (r1.kind, r2.kind) == ("vcenter", "vcd")
    assert r2.vcenter == "vcd01.cloud.example" and r2.rvtools_version == "VEAT-Collector 1.8.0" and r2.missing_tabs == []
    assert r2.tabs["vcdVM"] > 50 and r2.tabs["vcdOrg"] == 4
    r3 = importer.import_file(con, cd, "again.xlsx")                 # same Cloud Director: replaces, the vCenter stays
    kinds = con.execute("SELECT kind, count(*) FROM source GROUP BY 1 ORDER BY 1").fetchall()
    assert kinds == [("vcd", 1), ("vcenter", 1)]
    assert con.execute("SELECT count(DISTINCT source_id) FROM cd_vm").fetchone()[0] == 1
    assert con.execute("SELECT max(source_id) FROM cd_vm").fetchone()[0] == r3.source_id
    con.execute("ROLLBACK")


def test_mixed_workbook_is_refused(tmp_path):
    path = tmp_path / "mixed.xlsx"
    wb = xlsxwriter.Workbook(str(path))
    wb.add_worksheet("vInfo").write_row(0, 0, ["VM", "Powerstate"])
    wb.worksheets()[0].write_row(1, 0, ["a", "poweredOn"])
    ws = wb.add_worksheet("vcdSite")
    ws.write_row(0, 0, ["Site", "Cloud Director version", "VCD Server"])
    ws.write_row(1, 0, ["x", "10.6.2", "vcd"])
    wb.close()
    con = duckdb.connect()
    with pytest.raises(importer.ImportError_, match="mixes vCenter and Cloud Director sheets"):
        importer.import_file(con, path, path.name)


def test_csv_zip_of_the_cloud_director_export(files, tmp_path):
    wb = CalamineWorkbook.from_path(str(files[1]))
    z = tmp_path / "VEAT-Collector_vcd_export_2026-12-09_10.07.00_csv.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for name in wb.sheet_names:
            buf = io.StringIO()
            csv.writer(buf).writerows(wb.get_sheet_by_name(name).to_python())
            zf.writestr(f"VEAT-Collector_vcd_export_2026-12-09_10.07.00_csv/VEAT-Collector_tab{name}.csv", "﻿" + buf.getvalue())
    con = duckdb.connect()
    r = importer.import_file(con, z, z.name)
    assert r.kind == "vcd" and r.missing_tabs == [] and r.tabs["vcdOrgNetwork"] > 10


def test_cloud_director_only_project(only_vcd):
    st = engine.project_stats(only_vcd)
    assert st["vcenters"] == 0 and st["vcd_sites"] == 1 and st["vcd_orgs"] == 4 and st["sources"] == 1
    assert only_vcd.execute("SELECT count(*) FROM rule WHERE error IS NOT NULL").fetchone()[0] == 0
    assert {r[0] for r in only_vcd.execute("SELECT DISTINCT vc_match FROM cd_vm_x").fetchall()} == {"not imported"}
    assert clouddir.org_detail(only_vcd, S, sid(only_vcd), "acme-logistics")["topology"]["nodes"]


# ---- derived tables and the vCenter join ---------------------------------------------------------------------

def test_vms_join_their_vcenter_vms(db):
    rows = db.execute("SELECT vc_match, count(*) FROM cd_vm_x GROUP BY 1").fetchall()
    assert rows == [("matched", db.execute("SELECT count(*) FROM cd_vm").fetchone()[0])]
    # matched by MoRef: the VCD VM name differs from the vCenter name (suffix or uuid)
    assert db.execute("SELECT count(*) FROM cd_vm_x WHERE vc_vm <> name AND vc_cluster LIKE 'RUH-PROD-02%'").fetchone()[0] > 0
    assert db.execute("SELECT count(*) FROM cd_nic_x WHERE net_id IS NULL").fetchone()[0] == 0


def test_edges_networks_and_organizations(db):
    up = dict(db.execute("SELECT name, uplink_list FROM cd_edge_x").fetchall())
    assert up["nimbus-prod-edge"] == ["ruh-pgw-internet", "ruh-pgw-nimbus-mpls"]      # second uplink found by its gateway CIDR
    kinds = dict(db.execute("SELECT name, kind FROM cd_net_x").fetchall())
    assert kinds["acme-dev-web"] == "isolated" and kinds["nimbus-ext-vlan650"] == "imported" and kinds["cedar-web"] == "routed"
    assert db.execute("SELECT group_owned FROM cd_net_x WHERE name = 'cedar-web'").fetchone()[0]
    orgs = {r[0]: r for r in db.execute("SELECT name, vdcs, edges, local_users, groups, dfw_rules FROM cd_org_x").fetchall()}
    assert set(orgs) == {"acme-logistics", "bluefin-retail", "cedar-health", "nimbus-fintech"}
    assert orgs["nimbus-fintech"][1:3] == (3, 2) and orgs["cedar-health"][5] == 3 and orgs["acme-logistics"][4] == 0


# ---- checks ----------------------------------------------------------------------------------------------------

def test_health_and_migration_checks(db):
    assert db.execute("SELECT count(*) FROM rule WHERE error IS NOT NULL").fetchone()[0] == 0
    got = {r[0] for r in db.execute("SELECT DISTINCT rule_id FROM finding WHERE rule_id LIKE 'VCD-%' OR rule_id LIKE 'VCFA-%'").fetchall()}
    for rid in ("VCFA-VCD-VERSION", "VCFA-EXTENSION-RPQ", "VCFA-FW-IPV6", "VCFA-FW-APP-PROFILE", "VCFA-FW-NON-L4", "VCFA-FW-GROUPS",
                "VCFA-DFW", "VCFA-EDGE-SERVICES", "VCFA-NET-ISOLATED", "VCFA-NET-IMPORTED", "VCFA-FAST-PROVISIONING", "VCFA-LOCAL-USERS",
                "VCFA-NAMED-DISKS", "VCD-CERTIFICATE", "VCD-STORAGE-POLICY-LIMIT", "VCD-VDC-DISABLED", "VCD-LEASE-EXPIRED",
                "VCD-VM-POLICY", "VCD-EDGE-CLUSTER-LOAD"):
        assert rid in got, rid
    assert "VCFA-PVDC-MULTI-VCENTER" not in got and "VCFA-NSXV" not in got
    v = findings(db, "VCFA-VCD-VERSION")
    assert v[0][1] is None and v[0][3] == "blocker" and "10.6.2 directly" in v[0][2]
    assert [r[0] for r in findings(db, "VCFA-FW-IPV6")] == ["bluefin-edge-01"]
    assert findings(db, "VCFA-LOCAL-USERS") == [("acme-logistics", "acme-logistics", "4 local user(s), no external identity provider", "review")]
    cert = db.execute("SELECT object, severity FROM finding_v WHERE rule_id = 'VCD-CERTIFICATE' ORDER BY object").fetchall()
    assert cert == [("cell02-https", "high"), ("legacy-ldap-ca", "critical")]
    # VCD findings never land on a vCenter cluster's readiness
    assert db.execute("SELECT count(*) FROM readiness_hit WHERE rule_id LIKE 'VCFA-%'").fetchone()[0] == 0


def test_version_and_multi_vcenter_rules(db):
    rs = {r.id: r for r in rules.build(S)}
    db.execute("BEGIN")
    try:
        db.execute("UPDATE cd_site SET version = '10.6.2'")
        assert db.execute(f"SELECT count(*) FROM ({rs['VCFA-VCD-VERSION'].sql})").fetchone()[0] == 0
        db.execute("UPDATE cd_site SET version = '10.5.1.1'")
        assert "10.6.0 or 10.6.1 first" in db.execute(f"SELECT detail FROM ({rs['VCFA-VCD-VERSION'].sql})").fetchone()[0]
        db.execute("""INSERT INTO cd_pvdc (source_id, name, vcenter, network_provider)
                      SELECT source_id, 'JED-PVDC-01', 'jed-vc01', 'NSX_T' FROM cd_pvdc LIMIT 1""")
        db.execute("""INSERT INTO cd_vdc (source_id, name, org, pvdc, network_pool)
                      SELECT source_id, 'X-OVDC', 'acme-logistics', 'JED-PVDC-01', 'RUH-GENEVE-POOL' FROM cd_pvdc LIMIT 1""")
        hit = db.execute(f"SELECT object, value FROM ({rs['VCFA-PVDC-MULTI-VCENTER'].sql}) ORDER BY object").fetchall()
        assert [h[0] for h in hit] == ["JED-PVDC-01", "RUH-PVDC-01"] and hit[0][1] == 2
    finally:
        db.execute("ROLLBACK")


# ---- tenant topology and VCF Automation ------------------------------------------------------------------------

def test_tenant_topology(db):
    d = clouddir.org_detail(db, S, sid(db), "nimbus-fintech")
    g = d["topology"]
    ids = {n["id"]: n for n in g["nodes"]}
    links = {(x["from"], x["to"]) for x in g["links"]}
    assert ("pgw|ruh-pgw-nimbus-mpls", "edge|nimbus-prod-edge") in links and ("pgw|ruh-pgw-internet", "edge|nimbus-prod-edge") in links
    assert ("edge|nimbus-prod-edge", "vdc|NIMBUS-PROD-OVDC") in links
    prod_web = next(n for n in g["nodes"] if n["label"] == "nimbus-prod-web")
    assert ("vdc|NIMBUS-PROD-OVDC", prod_web["id"]) in links and prod_web["kind"] == "net_routed"
    vapps = [n for n in g["nodes"] if n["kind"] == "vapp"]
    assert vapps and all(n["parents"] and all(p in ids for p in n["parents"]) for n in vapps)
    vms = [n for n in g["nodes"] if n["kind"] == "vm"]
    assert len(vms) == len(d["vms"]) and all(n["parents"][0] in ids for n in vms)
    assert {n["col"] for n in g["nodes"]} == {0, 1, 2, 3, 4, 5}
    # cedar: the VDC group owns the edge and the networks; its member VDCs are folded into it
    c = clouddir.org_detail(db, S, sid(db), "cedar-health")["topology"]
    kinds = {n["id"]: n["kind"] for n in c["nodes"]}
    assert kinds["group|cedar-dcg"] == "vdc_group" and "vdc|CEDAR-PROD-OVDC" not in kinds
    assert ("edge|cedar-dcg-edge", "group|cedar-dcg") in {(x["from"], x["to"]) for x in c["links"]}


def test_vcf_automation_counterpart(db):
    n = clouddir.org_detail(db, S, sid(db), "nimbus-fintech")["vcfa"]
    assert n["org_type"] == "All Apps organization"
    assert n["design"]["provider_gateway"] == "dedicated" and n["design"]["tgw"] == "centralized" and n["design"]["connectivity"] == "multi_exit"
    assert {t["name"] for t in n["transit_gateways"]} == {"nimbus-prod-edge-tgw", "nimbus-dev-edge-tgw", "nimbus-fintech-default-tgw"}
    sub = {x["from"]: x for x in n["subnets"]}
    assert sub["nimbus-prod-web"]["type"] == "Private TGW subnet (advertised)"
    assert sub["nimbus-ext-vlan650"]["type"] == "VLAN-backed subnet" and sub["nimbus-ext-vlan650"]["how"] == "partial"
    assert sub["nimbus-test-web"]["how"] == "partial"
    vpc = {v["from"]: v for v in n["vpcs"]}
    assert vpc["NIMBUS-TEST-OVDC"]["tgw"] == "nimbus-fintech-default-tgw"
    assert len(n["namespaces"]) == db.execute("SELECT count(DISTINCT (vdc, vapp)) FROM cd_vm WHERE org = 'nimbus-fintech'").fetchone()[0]
    assert all(len(x["name"]) <= 63 and x["name"] == vcfa.slug(x["name"]) for x in n["namespaces"])
    how = {m["id"]: m["how"] for m in n["mapping"]}
    assert how["org"] == how["vapp"] == how["edge"] == "tool" and how["isolated"] == how["imported"] == "partial"
    assert how["bgp"] == "verify" and how["named_disk"] == "verify" and how["catalog"] == "rebuild"
    assert {g["id"] for g in n["gaps"]} >= {"isolated", "imported", "vapps", "named_disk", "services"}

    c = clouddir.org_detail(db, S, sid(db), "cedar-health")["vcfa"]
    assert [v["kind"] for v in c["vpcs"]] == ["VDC group"] and all(x["type"] == "Private TGW subnet" for x in c["subnets"])
    assert c["transit_gateways"][0]["firewall"].startswith("skipped") and {m["id"]: m["how"] for m in c["mapping"]}["dfw"] == "rebuild"
    b = clouddir.org_detail(db, S, sid(db), "bluefin-retail")["vcfa"]
    assert "IPsec VPN (1 tunnel)" in b["design"]["tgw_reasons"] and b["design"]["connectivity"] == "baseline"
    a = clouddir.org_detail(db, S, sid(db), "acme-logistics")
    assert a["verdict"] == "blocked" and {g["id"] for g in a["vcfa"]["gaps"]} >= {"identity", "fast", "isolated"}
    assert vcfa.slug("ACME-PROD-OVDC / web portal") == "acme-prod-ovdc-web-portal" and vcfa.slug("") == "unnamed"


def test_overview_and_targets(db):
    ov = clouddir.overview(db)
    assert ov["totals"]["orgs"] == 4 and {o["verdict"] for o in ov["orgs"]} == {"blocked"}
    assert [c["rule_id"] for c in ov["checks"] if c["readiness"] == "blocker"] == ["VCFA-VCD-VERSION"]
    assert ov["vcenters"][0]["imported_as"] == "vcsa05.corp.example"
    t = clouddir.targets(db, S)
    assert len(t) == 4 and all("topology" not in x["vcfa"] for x in t)


# ---- API, grids, reports -------------------------------------------------------------------------------------------

def test_api_grids_and_reports(client, files, project):
    assert client.get(f"/api/projects/{project}/cloud-director").status_code == 404
    names = {e["key"] for e in client.get(f"/api/projects/{project}/inventory").json()}
    assert "cd_vm" not in names
    pid = client.post("/api/projects", json={"name": "cloud director", "customer": "QA"}).json()["id"]
    for f in files:
        with f.open("rb") as fh:
            r = client.post(f"/api/projects/{pid}/imports", files={"file": (f.name, fh)})
            assert r.status_code == 200, r.text
    assert r.json()["import"]["kind"] == "vcd"
    st = client.get(f"/api/projects/{pid}").json()["stats"]
    assert st["vcd_sites"] == 1 and st["vcd_orgs"] == 4 and st["vcenters"] == 1
    ov = client.get(f"/api/projects/{pid}/cloud-director").json()
    o = ov["orgs"][0]
    d = client.get(f"/api/projects/{pid}/cloud-director/org", params={"source": o["source_id"], "name": o["name"]}).json()
    assert d["org"]["name"] == o["name"] and d["topology"]["nodes"] and d["vcfa"]["mapping"]
    assert client.get(f"/api/projects/{pid}/cloud-director/org", params={"source": o["source_id"], "name": "nope"}).status_code == 404
    ents = {e["key"]: e for e in client.get(f"/api/projects/{pid}/inventory").json()}
    assert ents["cd_vm"]["source"] == "vcd" and ents["cd_vm"]["group"] == "Workloads" and "cd_meta" not in ents
    g = client.get(f"/api/projects/{pid}/grid/cd_vm", params={"limit": 3}).json()
    assert g["total"] > 50 and g["rows"][0]["vc_cluster"]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/projects/{pid}/report-bundle.zip").content))
    have = " ".join(z.namelist())
    for name in ("cloud-director-organizations", "cloud-director-vms", "vcfa-mapping", "vcfa-gaps", "vcfa-namespaces",
                 "vcfa-transit-gateways", "vcfa-migration-checks"):
        assert name in have, name
    from pptx import Presentation
    deck = next(n for n in z.namelist() if n.endswith(".pptx"))
    texts = " ".join(sh.text_frame.text for sl in Presentation(io.BytesIO(z.read(deck))).slides for sh in sl.shapes if sh.has_text_frame)
    assert "Cloud Director organizations run" in texts and "map to VCF Automation" in texts
    xl = next(n for n in z.namelist() if n.endswith(".xlsx"))
    sheets = CalamineWorkbook.from_filelike(io.BytesIO(z.read(xl))).sheet_names
    assert {"Cloud Director orgs", "VCF Automation mapping", "VCFA migration checks"} <= set(sheets)
    assert client.delete(f"/api/projects/{pid}").status_code == 200
    assert grid.ENTITIES["cd_net"].table == "cd_net_x"
