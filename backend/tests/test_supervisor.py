"""Supervisors and VPCs from VEAT Collector exports: import, rules, roll-up, networking, convergence, sizing, API, bundle."""

import io
import zipfile

import duckdb
import pytest

from veat.analysis import bundle, converge, deck, engine, mgmt, network, queries, settings, supervisor
from veat.rvtools import importer
from veat.rvtools.schema import WCP_TABLES


def findings(db, rule_id):
    return db.execute("SELECT object, cluster, severity, detail FROM finding_v WHERE rule_id = ? ORDER BY object", [rule_id]).fetchall()


# ---- import ----------------------------------------------------------------------------------------------------

def test_collector_sheets_are_imported(collector_export, vpc_export):
    for path, expect in ((collector_export, {"vSupervisor": 2, "vSupervisorNet": 3, "vSupervisorService": 5, "vNamespace": 5, "vVMClass": 4}),
                         (vpc_export, {"vSupervisor": 2, "vZone": 1, "vNSXProject": 1, "vVPC": 2, "vVPCSubnet": 3, "vVPCProfile": 1,
                                       "vIPBlock": 2})):
        con = duckdb.connect()
        con.execute("BEGIN")
        r = importer.import_file(con, path, path.name)
        con.execute("COMMIT")
        assert r.rvtools_version == "VEAT-Collector 1.11.0"
        assert {k: r.tabs[k] for k in expect} == expect
        assert not r.missing_tabs


def test_rvtools_exports_do_not_miss_the_collector_sheets(import_result, db):
    assert not set(import_result.missing_tabs) & {"vSupervisor", "vNamespace", "vVPC", "vIPBlock"}
    assert db.execute("SELECT count(*) FROM sv_x").fetchone()[0] == 0
    assert not db.execute("SELECT count(*) FROM finding WHERE rule_id LIKE 'SV-%'").fetchone()[0]
    assert not supervisor.present(db)
    assert supervisor.overview(db, "9.1.0") == {"present": False}
    assert not [i for i in queries.readiness(db, settings.defaults())["checklist"] if i["id"].startswith("sv-")]


def test_supervisor_table_shape(sv_db):
    rows = {r[0]: r[1:] for r in sv_db.execute(
        "SELECT supervisor, k8s_label, k8s_minor, networking, lb, size, cluster_list FROM sv_x").fetchall()}
    assert rows["sv-ruh-mgmt"] == ("1.30.10", 130, "NSX segments", "NSX", "tiny", ["RUH-MGMT-01"])
    assert rows["sv-ruh-prod"] == ("1.29.7", 129, "VDS", "HAProxy", "small", ["RUH-PROD-01"])
    assert set(sv_db.execute("SELECT supervisor, cluster, known FROM sv_cluster").fetchall()) == {
        ("sv-ruh-mgmt", "RUH-MGMT-01", True), ("sv-ruh-prod", "RUH-PROD-01", True)}
    assert sv_db.execute("SELECT count(*) FROM sv_svc_x WHERE pending").fetchone()[0] == 1


# ---- helpers ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, expect", [
    ("10.0.0.0/24", [("10.0.0.0/24", 167772160, 167772415)]),
    ("10.0.0.5/24", [("10.0.0.0/24", 167772160, 167772415)]),
    ("10.1.0.10-10.1.0.20, 10.2.0.5 +4", [("10.1.0.10-10.1.0.20", 167837706, 167837716), ("10.2.0.5 +4", 167903237, 167903240)]),
    ("10.3.0.9", [("10.3.0.9", 167968777, 167968777)]),
    ("fd00::/64, nonsense, ", []),
])
def test_parse_ranges(text, expect):
    assert supervisor.parse_ranges(text) == expect


def test_kubernetes_windows():
    assert supervisor.minor_num("v1.29.7+vmware.1-fips-vsc0.1.10-24224934") == 129
    assert supervisor.minor_num("1.32") == 132 and supervisor.minor_num("") is None
    assert supervisor.k8s_window("9.1.0") == (130, 132)
    assert supervisor.k8s_window("9.1.1") == (132, 134)
    assert supervisor.k8s_window("9.1.2") == (133, 135)
    assert supervisor.k8s_window("8.0") is None


# ---- rules and readiness -------------------------------------------------------------------------------------------

def test_supervisor_rules(sv_db, vpc_db):
    assert [f[0] for f in findings(sv_db, "SV-HAPROXY")] == ["sv-ruh-prod"]
    assert [f[0] for f in findings(sv_db, "SV-K8S-STATUS")] == ["sv-ruh-mgmt"]
    assert [f[0] for f in findings(sv_db, "SV-NSX-SEGMENTS")] == ["sv-ruh-mgmt"]
    assert [f[0] for f in findings(sv_db, "SV-NS-ERROR")] == ["platform-ops"]
    assert [f[0] for f in findings(sv_db, "SV-NS-NO-LIMITS")] == ["observability", "sandbox"]
    assert [f[0] for f in findings(sv_db, "SV-SERVICE-PENDING")] == ["vSphere Kubernetes Service on sv-ruh-mgmt"]
    assert [f[0] for f in findings(sv_db, "SV-UPDATE-AVAILABLE")] == ["sv-ruh-prod"]
    assert "1.30" in findings(sv_db, "SV-UPDATE-AVAILABLE")[0][3] and "vmware" not in findings(sv_db, "SV-UPDATE-AVAILABLE")[0][3]
    # the default target is 9.1.2, whose vCenter supports Kubernetes 1.33-1.35
    assert [f[0] for f in findings(sv_db, "SV-K8S-BELOW")] == ["sv-ruh-mgmt", "sv-ruh-prod"]
    ipb = findings(vpc_db, "SV-IPBLOCK-USAGE")
    assert [(f[0], f[2]) for f in ipb] == [("ext-ruh", "medium")]
    assert not findings(vpc_db, "SV-HAPROXY")


def test_kubernetes_window_follows_the_target_release(collector_export):
    con = duckdb.connect()
    con.execute("BEGIN")
    importer.import_file(con, collector_export, collector_export.name)
    engine.analyze(con, {"vcf_release": "9.1.0"})               # 9.1.0: 1.30-1.32
    assert [f[0] for f in findings(con, "SV-K8S-BELOW")] == ["sv-ruh-prod"]
    con.execute("UPDATE sv SET k8s_version = 'v1.34.1+vmware.1' WHERE supervisor = 'sv-ruh-mgmt'")
    engine.analyze(con, {"vcf_release": "9.1.0"})
    assert [f[0] for f in findings(con, "SV-K8S-ABOVE")] == ["sv-ruh-mgmt"]
    assert con.execute("SELECT readiness FROM rule WHERE id = 'SV-K8S-ABOVE'").fetchone()[0] == "blocker"
    assert dict(con.execute("SELECT cluster, verdict FROM cluster_readiness").fetchall())["RUH-MGMT-01"] == "blocked"
    con.execute("COMMIT")


def test_supervisor_findings_roll_up_to_their_clusters(sv_db):
    hits = set(sv_db.execute("SELECT cluster, rule_id FROM readiness_hit WHERE object_type = 'supervisor'").fetchall())
    assert ("RUH-PROD-01", "SV-HAPROXY") in hits and ("RUH-MGMT-01", "SV-K8S-STATUS") in hits
    v = dict(sv_db.execute("SELECT cluster, verdict FROM cluster_readiness").fetchall())
    assert v["RUH-MGMT-01"] in ("remediate", "blocked") and v["RUH-PROD-01"] in ("remediate", "blocked")
    detail = queries.cluster_detail(sv_db, 1, "RUH-PROD-01")
    assert detail["cluster"]["supervisors"][0]["supervisor"] == "sv-ruh-prod"
    assert any(f["rule_id"] == "SV-HAPROXY" for f in detail["findings"])
    assert {c["cluster"]: [s["supervisor"] for s in c["supervisors"]] for c in queries.clusters(sv_db) if c["supervisors"]} == {
        "RUH-MGMT-01": ["sv-ruh-mgmt"], "RUH-PROD-01": ["sv-ruh-prod"]}


def test_conditional_checklist_items(sv_db):
    items = {i["id"]: i for i in queries.readiness(sv_db, settings.defaults())["checklist"]}
    # default target 9.1.2: the KB 455737 vLCM check applies to 9.1.0/9.1.1 only; the 9.1.2 backup-format item appears
    assert {"sv-clusterclass", "sv-upgrade-order", "vc-backup-912"} <= set(items) and "sv-vlcm-db" not in items
    old = {i["id"]: i for i in queries.readiness(sv_db, settings.resolve({"vcf_release": "9.1.1"}))["checklist"]}
    assert {"sv-vlcm-db", "sv-clusterclass", "sv-upgrade-order"} <= set(old) and "vc-backup-912" not in old
    assert old["sv-vlcm-db"]["reference"].startswith("https://knowledge.broadcom.com/")


# ---- networking ------------------------------------------------------------------------------------------------------

def test_supervisor_and_vpc_ranges_in_networking(sv_db, vpc_db):
    cf = {(c["kind"], c["object"]): c for c in network.conflicts(sv_db, 24)}
    egress = cf[("sv_vlan_overlap", "sv-ruh-mgmt · 10.20.120.224/27")]
    assert egress["severity"] == "warning" and "10.20.120.0/24" in egress["detail"]
    cf = {(c["kind"], c["object"]): c for c in network.conflicts(vpc_db, 24)}
    assert cf[("sv_private_overlap", "team-payments-vpc · 10.20.110.0/26")]["severity"] == "info"
    assert cf[("ipblock_usage", "ext-ruh (External)")]["severity"] == "warning"
    ranges = [r for r in network.subnets(vpc_db, 24) if r["kind"] not in ("VMs", "VMkernel")]
    assert {(r["kind"], r["detail"], r["subnet"]) for r in ranges} >= {
        ("VPC", "VPC private CIDR", "172.27.0.0/24"), ("IP block", "External IP block", "10.50.0.0/22"),
        ("Supervisor", "Egress CIDR", "10.20.120.224/27"), ("Supervisor", "Control plane range", "10.20.10.70 +5")}
    assert next(r for r in ranges if r["subnet"] == "10.50.0.0/22")["used_pct"] == 85.0
    assert network.overview(vpc_db, 24)["summary"]["sv_ranges"] == len(ranges)


def test_overlapping_ranges_within_and_between_supervisors(collector_export):
    con = duckdb.connect()
    con.execute("BEGIN")
    importer.import_file(con, collector_export, collector_export.name)
    con.execute("UPDATE sv SET service_cidr = '10.20.230.0/25' WHERE supervisor = 'sv-ruh-mgmt'")      # inside its ingress CIDR
    con.execute("UPDATE sv SET egress_cidrs = '10.20.230.128/26' WHERE supervisor = 'sv-ruh-prod'")   # inside the other's ingress
    engine.analyze(con, {})
    con.execute("COMMIT")
    kinds = {(c["kind"], c["severity"]) for c in network.conflicts(con, 24)}
    assert ("sv_overlap", "conflict") in kinds
    assert ("sv_overlap_other", "conflict") in kinds


# ---- convergence and sizing ----------------------------------------------------------------------------------------

def test_convergence_checks_and_detected_supervisor_size(collector_export):
    con = duckdb.connect()
    con.execute("BEGIN")
    importer.import_file(con, collector_export, collector_export.name)
    engine.analyze(con, {})
    vc = con.execute("SELECT vcenter FROM cluster_x LIMIT 1").fetchone()[0]
    con.execute("INSERT INTO cluster_tag (vcenter, cluster, tags) VALUES (?, 'RUH-MGMT-01', ['management'])", [vc])
    con.execute("COMMIT")
    s = settings.defaults()
    cv = converge.analysis(con, s)
    checks = {c["id"]: c for c in cv["vcenters"][0]["checks"]}
    assert checks["supervisor"]["converge"] == "info" and checks["supervisor"]["count"] == 2
    assert checks["supervisor_health"]["converge"] == "warn"
    assert checks["supervisor_lb"]["objects"] == ["sv-ruh-prod"]
    assert checks["supervisor_k8s"]["import"] == "warn" and checks["supervisor_k8s"]["count"] == 2
    assert cv["supervisor_size"] == "tiny" and cv["supervisor_detected"]["supervisor"] == "sv-ruh-mgmt"
    assert cv["supervisor_sizes"][0] == "detected"
    assert converge.analysis(con, s, supervisor_size="large")["supervisor_size"] == "large"
    z = mgmt.sizing(con, {"model": "ha_small"}, s)
    assert z["supervisor"] == {"size": "tiny", "detected": {"size": "tiny", "supervisor": "sv-ruh-mgmt", "cluster": "RUH-MGMT-01"}}
    tiny = z["requirement"]["total"]["vcpu"]
    large = mgmt.sizing(con, {"model": "ha_small", "supervisor_size": "large"}, s)["requirement"]["total"]["vcpu"]
    assert large - tiny == 3 * (16 - 2)                      # three HA control plane VMs, 2 → 16 vCPU each


def test_convergence_detects_the_supervisor_on_each_management_cluster(collector_export):
    """Without a Management tag, each vCenter's management cluster (the one running its vCenter VM) sets the size."""
    con = duckdb.connect()
    con.execute("BEGIN")
    importer.import_file(con, collector_export, collector_export.name)
    engine.analyze(con, {})
    con.execute("COMMIT")
    s = settings.defaults()
    cv = converge.analysis(con, s)
    v = cv["vcenters"][0]
    assert v["mgmt"]["cluster"] == "RUH-MGMT-01" and v["mgmt"]["why"] == "runs the vCenter VM"
    assert v["supervisor"] == {"size": "tiny", "detected": {"size": "tiny", "supervisor": "sv-ruh-mgmt", "cluster": "RUH-MGMT-01"}}
    assert cv["supervisor_detected"]["supervisor"] == "sv-ruh-mgmt"
    assert v["requirement"]["vcpu"] < converge.analysis(con, s, supervisor_size="large")["vcenters"][0]["requirement"]["vcpu"]
    assert converge.analysis(con, s, supervisor_size="medium")["vcenters"][0]["supervisor"]["size"] == "medium"


def test_no_detected_size_falls_back_to_the_default(db):
    size, detected = supervisor.resolve_size(db, "detected", [(1, "RUH-MGMT-01")])
    assert (size, detected) == ("small", None)


# ---- API, bundle, deck ---------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def vpc_project(client, vpc_export) -> str:
    pid = client.post("/api/projects", json={"name": "collector vpc", "customer": "QA"}).json()["id"]
    with vpc_export.open("rb") as fh:
        r = client.post(f"/api/projects/{pid}/imports", files={"file": (vpc_export.name, fh)})
    assert r.status_code == 200, r.text
    return pid


def test_supervisors_api(client, project, vpc_project):
    assert client.get(f"/api/projects/{project}/supervisors").json() == {"present": False}
    d = client.get(f"/api/projects/{vpc_project}/supervisors").json()
    assert d["present"] and d["summary"]["supervisors"] == 2 and d["summary"]["vpcs"] == 2
    assert d["summary"]["ip_block_max_pct"] == 85.0 and d["window"]["release"] == "9.1.2"
    sup = {x["supervisor"]: x for x in d["supervisors"]}
    assert sup["sv-ruh-prod"]["networking"] == "NSX VPC" and sup["sv-ruh-prod"]["in_window"] is False
    assert sup["sv-ruh-prod"]["window_side"] == "below" and sup["sv-ruh-mgmt"]["window_side"] == "below"   # 9.1.2: 1.33-1.35
    assert {n["namespace"]: n["no_limits"] for n in d["namespaces"]}["sandbox"] == ["CPU", "memory"]
    for key in ("networks", "services", "vm_classes", "zones", "projects", "vpcs", "subnets", "profiles", "ip_blocks", "ranges"):
        assert isinstance(d[key], list)
    stats = client.get(f"/api/projects/{vpc_project}").json()["stats"]
    assert stats["supervisors"] == 2 and stats["vpcs"] == 2
    sz = client.post(f"/api/projects/{vpc_project}/sizing", json={"supervisor_size": "detected"})
    assert sz.status_code == 200 and sz.json()["supervisor"]["size"] in ("tiny", "small")
    assert client.get(f"/api/projects/{vpc_project}/converge", params={"supervisor_size": "detected"}).status_code == 200
    assert client.get(f"/api/projects/{vpc_project}/converge", params={"supervisor_size": "huge"}).status_code == 422


def test_bundle_and_deck_carry_supervisors(client, vpc_project):
    r = client.get(f"/api/projects/{vpc_project}/report-bundle.zip")
    assert r.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    for part in ("supervisors.csv", "vsphere-namespaces.csv", "nsx-vpcs.csv", "nsx-ip-blocks.csv", "supervisor-services.csv"):
        assert any(n.endswith(part) for n in names), part
    from pptx import Presentation
    deck_name = next(n for n in names if n.endswith(".pptx"))
    prs = Presentation(io.BytesIO(zipfile.ZipFile(io.BytesIO(r.content)).read(deck_name)))
    def text(sl):
        out = [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame]
        out += [c.text for sh in sl.shapes if sh.has_table for r in sh.table.rows for c in r.cells]
        return " ".join(out)
    texts = [text(sl) for sl in prs.slides]
    assert any("vSphere Supervisors" in t and "sv-ruh-prod" in t for t in texts)
    for s in prs.slides:                                               # nothing spills off the 16:9 canvas
        for sh in s.shapes:
            w = sum(c.width for c in sh.table.columns) if sh.has_table else sh.width
            h = sum(r.height for r in sh.table.rows) if sh.has_table else sh.height
            assert sh.left >= 0 and sh.top >= 0 and sh.left + w <= prs.slide_width and sh.top + h <= prs.slide_height, sh.name


def test_wcp_tables_are_in_the_schema(sv_db):
    have = {r[0] for r in sv_db.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    assert set(WCP_TABLES) <= have
    assert {"sv_x", "sv_cluster", "sv_ns_x", "sv_svc_x", "ipblock_x"} <= have


def test_deck_without_supervisors_has_no_supervisor_slide(db):
    d = bundle.collect(db, {"name": "x", "customer": "", "id": "x"}, settings.defaults())
    assert d["supervisors"] == {"present": False}
    deck._supervisors(None, d, {})          # returns before touching the canvas
