import re

import duckdb
import pytest

from veat.analysis import converge, engine, mgmt, network, queries, refdata, roles, rules, settings, vcd


def count(db, rule_id: str) -> int:
    return db.execute("SELECT count(*) FROM finding WHERE rule_id = ?", [rule_id]).fetchone()[0]


def test_every_rule_executes(db, stats):
    assert db.execute("SELECT id, error FROM rule WHERE error IS NOT NULL").fetchall() == []
    assert stats["rules"] == len(rules.build(settings.defaults())) >= 90


def test_rule_ids_are_unique_and_metadata_is_complete():
    cat = rules.build(settings.defaults())
    assert len({r.id for r in cat}) == len(cat)
    for r in cat:
        assert r.severity in rules.SEVERITIES and r.description and r.recommendation, r.id
        assert set(r.tracks) <= {"health", "compat", "vcf"}, r.id
        assert ("vcf" in r.tracks) == (r.readiness is not None), r.id


@pytest.mark.parametrize("rule_id", [
    # every defect planted by scripts/gen_rvtools.py must be found
    "VCF-CPU-UNSUPPORTED", "VCF-CPU-DEPRECATED", "VCF-DRV-UNSUPPORTED", "VCF-DRV-DEPRECATED", "VCF-ESX-MIN", "VCF-NO-VDS",
    "VCF-VSS-RESIDUAL", "VCF-VDS-VERSION", "VCF-VDS-MTU", "VCF-VDS-LACP", "VCF-VMK-DHCP", "VCF-NIC-10G", "VCF-NTP",
    "VCF-HOST-STANDALONE", "VCF-CLUSTER-SIZE", "VCF-DRS-OFF", "VCF-DRS-MANUAL", "VCF-VVOL", "VCF-LOCAL-DS-VMS",
    "HW-CPU-UNSUPPORTED", "HW-DRV-UNSUPPORTED", "LC-ESX-EOGS", "LC-ESX-MIXED", "LC-UPGRADE-HOP", "LC-CERT-EXPIRY",
    "CMP-HOST-MAINTENANCE", "CMP-HT-OFF", "CMP-UPTIME", "CMP-EVAL-LICENSE", "CMP-MIXED-CPU", "AV-HA-OFF", "AV-HA-ADMISSION",
    "CAP-DS-USED", "STO-DS-INACCESSIBLE", "STO-VMFS-OLD", "STO-SNAP-AGE", "NET-PROMISCUOUS", "LC-GUEST-EOL", "LC-TOOLS-MISSING",
])
def test_planted_defects_are_detected(db, rule_id):
    assert count(db, rule_id) > 0, rule_id


def test_expected_objects_are_flagged(db):
    blocked = {r[0] for r in db.execute("SELECT DISTINCT cluster FROM finding WHERE rule_id = 'VCF-CPU-UNSUPPORTED'").fetchall()}
    assert blocked == {"JED-PROD-01", "JED-DMZ-01", "(standalone)"}
    assert {r[0] for r in db.execute("SELECT object FROM finding WHERE rule_id = 'VCF-VDS-VERSION'").fetchall()} == {"DSwitch-RUH-VDI"}
    assert {r[0] for r in db.execute("SELECT DISTINCT cluster FROM finding WHERE rule_id = 'VCF-VMK-DHCP'").fetchall()} == {"JED-EDGE-01"}
    assert {r[0] for r in db.execute("SELECT object FROM finding WHERE rule_id = 'LC-ESX-MIXED'").fetchall()} == {"RUH-PROD-02"}


def test_cluster_verdicts(db):
    v = dict(db.execute("SELECT cluster, verdict FROM cluster_readiness").fetchall())
    assert v["JED-PROD-01"] == v["JED-DMZ-01"] == v["(standalone)"] == "blocked"
    assert v["RUH-VDI-01"] == "remediate"        # ESXi 7.0, old VDS, MTU 1500
    assert v["RUH-MGMT-01"] in ("review", "ready", "remediate")
    assert "blocked" not in (v["RUH-PROD-01"], v["RUH-MGMT-01"], v["JED-EDGE-01"])


@pytest.mark.parametrize("model, ref_id, s80, s91", [
    ("Intel(R) Xeon(R) Gold 6338 CPU @ 2.00GHz", "intel-icx", "supported", "supported"),
    ("Intel(R) Xeon(R) Gold 6248R CPU @ 3.00GHz", "intel-clx", "supported", "deprecated"),
    ("Intel(R) Xeon(R) Platinum 8180 CPU @ 2.50GHz", "intel-skx", "supported", "deprecated"),
    ("Intel(R) Xeon(R) Silver 4410Y", "intel-spr", "supported", "supported"),
    ("INTEL(R) XEON(R) PLATINUM 8580", "intel-emr", "supported", "supported"),
    ("Intel(R) Xeon(R) 6980P", "intel-xeon6", "supported", "supported"),
    ("Intel(R) Xeon(R) CPU E5-2680 v4 @ 2.40GHz", "intel-e5v4", "deprecated", "discontinued"),
    ("Intel(R) Xeon(R) CPU E5-2699A v4 @ 2.40GHz", "intel-e5v4", "deprecated", "discontinued"),
    ("Intel(R) Xeon(R) CPU E7-8890 v3 @ 2.50GHz", "intel-e5v3", "deprecated", "discontinued"),
    ("Intel(R) Xeon(R) CPU E5-2620 v2 @ 2.10GHz", "intel-e5v2", "deprecated", "discontinued"),
    ("Intel(R) Xeon(R) CPU E5-2670 0 @ 2.60GHz", "intel-snb", "discontinued", "discontinued"),
    ("Intel(R) Xeon(R) CPU E3-1240 v6 @ 3.70GHz", "intel-e3v6", "supported", "discontinued"),
    ("Intel(R) Xeon(R) CPU X5670 @ 2.93GHz", "intel-legacy", "discontinued", "discontinued"),
    ("Intel(R) Xeon(R) CPU D-1541 @ 2.10GHz", "intel-xeond-bdx", "deprecated", "discontinued"),
    ("Intel(R) Xeon(R) E-2288G CPU @ 3.70GHz", "intel-xeone-cfl", "supported", "deprecated"),
    ("AMD EPYC 7742 64-Core Processor", "amd-rome", "supported", "deprecated"),
    ("AMD EPYC 7F52 16-Core Processor", "amd-rome", "supported", "deprecated"),
    ("AMD EPYC 7551P 32-Core Processor", "amd-naples", "deprecated", "deprecated"),
    ("AMD EPYC 7763 64-Core Processor", "amd-milan", "supported", "supported"),
    ("AMD EPYC 75F3 32-Core Processor", "amd-milan", "supported", "supported"),
    ("AMD EPYC 9654 96-Core Processor", "amd-genoa", "supported", "supported"),
    ("AMD EPYC 9755 128-Core Processor", "amd-turin", "supported", "supported"),
    ("AMD Opteron(tm) Processor 6380", "amd-opteron", "discontinued", "discontinued"),
    ("Some Future CPU 9000", None, None, None),
])
def test_cpu_classification(model, ref_id, s80, s91):
    match = next((e for e in refdata.load()["cpu"] if re.search(e["match"], model.lower())), None)
    assert (match["id"] if match else None) == ref_id
    if match:
        assert (match["status"]["8.0"], match["status"]["9.1"]) == (s80, s91)


@pytest.mark.parametrize("driver, s80, s91", [
    ("nmlx4_en", "discontinued", "discontinued"), ("bnx2x", "discontinued", "discontinued"), ("qedentv", "supported", "deprecated"),
    ("qfle3", "supported", "deprecated"), ("nenic", "supported", "review"), ("atlantic", "supported", "deprecated"),
])
def test_driver_classification(driver, s80, s91):
    match = next(e for e in refdata.load()["drivers"] if re.search(e["match"], driver))
    assert (match["status"]["8.0"], match["status"]["9.1"]) == (s80, s91)
    assert not any(re.search(e["match"], d) for e in refdata.load()["drivers"] for d in ("nmlx5_core", "icen", "i40en", "lpfc", "vmw_ahci"))


def _reanalyze(export, **overrides):
    from veat.rvtools import importer
    con = duckdb.connect()
    con.execute("BEGIN")
    importer.import_file(con, export, export.name)
    engine.analyze(con, overrides)
    con.execute("COMMIT")
    return con


def test_back_in_time_depends_on_the_vcf_release(export):
    """8.0 U3j (2026-05-27) is newer than VCF 9.1.0 GA (2026-05-12) but older than 9.1.1 (2026-09-03)."""
    assert count(_reanalyze(export, vcf_release="9.1.1"), "VCF-ESX-BACK-IN-TIME") == 0
    con = _reanalyze(export, vcf_release="9.1.0")
    assert {r[0] for r in con.execute("SELECT DISTINCT cluster FROM finding WHERE rule_id = 'VCF-ESX-BACK-IN-TIME'").fetchall()} == {"RUH-MGMT-01"}


def test_target_version_changes_compatibility(export):
    old = _reanalyze(export, target_version="8.0")
    new = _reanalyze(export, target_version="9.1")
    # Broadwell hosts are only deprecated on 8.0 but discontinued on 9.1
    assert count(old, "HW-CPU-UNSUPPORTED") < count(new, "HW-CPU-UNSUPPORTED")
    assert count(old, "HW-CPU-DEPRECATED") > 0
    # the VCF 9.1 track must not depend on the compatibility target
    q = "SELECT count(*) FROM finding WHERE rule_id LIKE 'VCF-CPU-%'"
    assert old.execute(q).fetchone() == new.execute(q).fetchone()


def test_thresholds_are_applied(export):
    strict = _reanalyze(export, ds_used_warn=10, ds_used_crit=20)
    loose = _reanalyze(export, ds_used_warn=99, ds_used_crit=100)
    assert count(strict, "CAP-DS-USED") > count(loose, "CAP-DS-USED")


def test_settings_reject_invalid_values():
    s = settings.resolve({"cpu_ratio_warn": "abc", "ha_failures": 99, "target_version": "1.0", "vcf_release": "x", "unknown": 1})
    d = settings.defaults()
    assert s["cpu_ratio_warn"] == d["cpu_ratio_warn"] and s["target_version"] == d["target_version"]
    assert s["ha_failures"] == 4 and "unknown" not in s


def test_capacity_and_licensing_numbers_add_up(db):
    cap = queries.capacity(db, settings.defaults())
    hosts = db.execute("SELECT count(*), sum(num_cores), sum(num_cpu * greatest(cores_per_cpu, 16)) FROM host").fetchone()
    assert sum(c["hosts"] for c in cap["clusters"]) == hosts[0]
    assert sum(c["cores"] for c in cap["clusters"]) == hosts[1]
    lic = queries.licensing(db)
    assert lic["totals"]["licensed_cores"] == hosts[2] >= hosts[1]
    assert lic["totals"]["eligible_cores"] < lic["totals"]["licensed_cores"]
    ov = queries.overview(db)
    assert ov["totals"]["vms"] + ov["totals"]["templates"] == 400


def test_vmware_components_are_detected(db):
    got = {r[0]: r[1:] for r in db.execute(
        "SELECT vm, vmw_id, vmw_confidence, cluster FROM vm_x WHERE vmw_id IS NOT NULL").fetchall()}
    assert got["ruh-vcsa01"][:2] == ("vcenter", "high")              # OVA annotation
    assert got["ruh-nsxmgr03"][:2] == ("nsx_manager", "medium")      # name + guest OS, no annotation
    assert got["ruh-nsx-edge01"][0] == "nsx_edge"                     # edge, not manager
    assert got["ruh-vrli01"][0] == "ops_logs"                         # 'Aria Operations for Logs' is not VCF Operations
    assert got["ruh-vcd-cell01"][0] == "vcd" and got["ruh-sddc-manager"][0] == "sddc_manager"
    assert any(k.startswith("vCLS-") and v[0] == "vcls" for k, v in got.items())
    # no ordinary workload VM is mistaken for an appliance
    assert all(k.startswith(("ruh-", "vCLS-")) for k in got), sorted(got)
    assert {v[2] for v in got.values()} == {"RUH-MGMT-01"}


def test_mgmt_requirement_follows_the_published_models():
    none = {"supervisor_size": "none"}
    r = mgmt.requirement({"model": "simple", **none})
    assert r["total"] == {"vcpu": 76, "ram_gb": 251, "disk_gb": 7448, "vms": 10} and r["spread"] == 1
    assert mgmt.requirement({"model": "ha_large", "instance": "additional", **none})["total"]["vcpu"] == 120
    edge = mgmt.requirement({"model": "simple", "optional": {"nsx_edge": True}, "edge_size": "large", **none})
    assert edge["total"]["vcpu"] == 76 + 16 and edge["total"]["vms"] == 12 and edge["spread"] == 2
    ha = mgmt.requirement({"model": "ha_small", "workload_domains": 2, "wld_vcenter_size": "medium", "wld_nsx_size": "large", **none})
    assert ha["total"]["vcpu"] == 106 + 2 * 8 + 2 * 3 * 12 and ha["spread"] == 3
    shared = mgmt.requirement({"model": "ha_small", "workload_domains": 2, "wld_nsx": "shared", **none})
    assert shared["total"]["vcpu"] == 106 + 2 * 8
    assert mgmt.requirement({"model": "ha_large", **none})["largest_vm"]["vcpu"] == 32


def test_supervisor_control_plane_is_a_management_component():
    # one control plane VM in the simple model, three in high availability; Small by default
    s = mgmt.requirement({"model": "simple"})
    sup = next(e for e in s["extras"] if e["id"] == "supervisor")
    assert (sup["vms"], sup["vcpu"], sup["ram_gb"], sup["disk_gb"]) == (1, 4, 16, 32) and sup["deployment"] == "1× Small"
    assert s["base"]["vcpu"] == 76 and s["total"] == {"vcpu": 80, "ram_gb": 267, "disk_gb": 7480, "vms": 11}
    h = mgmt.requirement({"model": "ha_medium", "supervisor_size": "medium"})
    sup = next(e for e in h["extras"] if e["id"] == "supervisor")
    assert (sup["vms"], sup["vcpu"], sup["ram_gb"]) == (3, 24, 72) and h["total"]["vcpu"] == 184 + 24 and h["spread"] >= 3
    large = mgmt.requirement({"model": "simple", "supervisor_size": "large"})
    assert next(e for e in large["extras"] if e["id"] == "supervisor")["vcpu"] == 16
    assert all(e["id"] != "supervisor" for e in mgmt.requirement({"model": "ha_small", "supervisor_size": "none"})["extras"])
    assert mgmt.catalog()["supervisor"]["nodes"] == {"simple": 1, "ha": 3}


def test_mgmt_sizing_checks(db):
    s = settings.defaults()
    # nothing is tagged yet: no candidate cluster, but the management cluster is suggested
    empty = mgmt.sizing(db, {"model": "simple"}, s)
    assert empty["clusters"] == [] and empty["selected"] is None and empty["requirement"]["total"]["vcpu"] == 80
    assert [c["cluster"] for c in empty["suggested_management"]] == ["RUH-MGMT-01"]
    everything = [{"vcenter": r["vcenter"], "cluster": r["cluster"], "tags": ["management"]} for r in roles.listing(db)]
    roles.set_tags(db, everything)
    res = mgmt.sizing(db, {"model": "simple"}, s)
    names = {c["cluster"] for c in res["clusters"]}
    assert "(standalone)" not in names and "RUH-MGMT-01" in names and len(names) == len(everything)
    sel = res["selected"]
    assert sel["cluster"]["cluster"] == "RUH-MGMT-01"                 # most detected management VMs
    assert {d["component_id"] for d in sel["detected"]} >= {"vcenter", "nsx_manager", "vcd"}
    facts = {f["cluster"]: f for f in mgmt.cluster_facts(db, [])}
    f = facts["RUH-MGMT-01"]
    cpu = next(c for c in sel["dedicated"]["checks"] if c["id"] == "cpu")
    assert cpu["have"] == round(sum(f["cores_desc"][1:]) * s["cpu_ratio_warn"]) and cpu["need"] == 76 + 4   # + 1 Small Supervisor VM
    along = next(c for c in sel["alongside"]["checks"] if c["id"] == "cpu")
    assert along["need"] == 80 + f["vcpu_on"]
    replaced = mgmt.sizing(db, {"model": "simple", "replace": ["vcenter", "nsx_manager", "vcd"]}, s)["selected"]
    assert next(c for c in replaced["alongside"]["checks"] if c["id"] == "cpu")["need"] < along["need"]
    assert replaced["cluster"]["replaced_vms"] >= 5
    by = {c["cluster"]: c for c in res["clusters"]}
    blocked = [c for c in res["clusters"] if c["readiness"] == "blocked"]
    assert blocked and all(c["dedicated"]["verdict"] == "does_not_fit" and "VCF 9.1 readiness" in c["dedicated"]["limits"] for c in blocked)
    ha = mgmt.sizing(db, {"model": "ha_small"}, s)
    small = {c["cluster"]: c for c in ha["clusters"]}["JED-DMZ-01"]
    assert by["JED-DMZ-01"]["hosts"] == 2 and "Hosts" in small["dedicated"]["limits"]
    assert [m["id"] for m in sel["models"]] == ["simple", "ha_small", "ha_medium", "ha_large"]
    # only management-tagged clusters are candidates
    roles.set_tags(db, [{**e, "tags": ["workload_compute"]} for e in everything if e["cluster"] != "RUH-MGMT-01"])
    only = mgmt.sizing(db, {"model": "simple"}, s)
    assert [c["cluster"] for c in only["clusters"]] == ["RUH-MGMT-01"] and only["suggested_management"] == []
    roles.set_tags(db, [{**e, "tags": []} for e in everything])
    assert roles.summary(db)["untagged"] == len(everything)


def test_cluster_roles(db):
    listing = {r["cluster"]: r for r in roles.listing(db)}
    assert "(standalone)" not in listing
    assert listing["RUH-MGMT-01"]["suggested"] == ["management"] and "vCenter Server" in listing["RUH-MGMT-01"]["reason"]
    assert listing["JED-EDGE-01"]["suggested"] == ["workload_edge"]
    assert listing["RUH-PROD-01"]["suggested"] == ["workload_compute"]
    roles.set_tags(db, [{"vcenter": "vcsa01.corp.example", "cluster": "JED-EDGE-01", "tags": ["workload_edge", "workload_compute", "bogus"]}])
    clusters = {c["cluster"]: c for c in queries.clusters(db)}
    assert clusters["JED-EDGE-01"]["tags"] == ["workload_compute", "workload_edge"] and clusters["RUH-PROD-01"]["tags"] == []
    with pytest.raises(KeyError):
        roles.set_tags(db, [{"vcenter": "vcsa01.corp.example", "cluster": "NOPE", "tags": ["management"]}])
    roles.set_tags(db, [{"vcenter": "vcsa01.corp.example", "cluster": "JED-EDGE-01", "tags": []}])
    assert roles.summary(db)["workload_edge"] == 0


def test_networking(db):
    ov = network.overview(db, 24)
    vlans = {(v["datacenter"], v["vlan_id"]): v for v in ov["vlans"]}
    assert vlans[("DC-Riyadh", 120)]["vms"] > 0 and "10.20.120.0/24" in vlans[("DC-Riyadh", 120)]["subnets"]
    assert vlans[("DC-Riyadh", 30)]["vmks"] > 0 and vlans[("DC-Riyadh", 30)]["vm_nics"] == 0     # vSAN, VMkernel only
    pgs = {(p["switch"], p["port_group"]): p for p in ov["port_groups"]}
    assert pgs[("DSwitch-RUH-Prod", "dvpg-trunk-edge-uplink")]["vlan_type"] == "trunk"
    assert any(p["is_uplink"] for p in ov["port_groups"]) and any(p["vlan_type"] == "none" for p in ov["port_groups"])
    # unique addresses except the planted ones
    kinds = {(c["severity"], c["kind"], c["object"]) for c in ov["conflicts"]}
    assert ("conflict", "duplicate_ip", "10.20.120.12") in kinds and ("conflict", "duplicate_ip", "10.40.110.11") in kinds
    assert sum(1 for k in kinds if k[1] == "duplicate_ip" and k[0] == "conflict") == 2
    assert ("warning", "subnet_vlans", "10.20.120.0/24") in kinds
    assert any(k[1] == "stray_ip" for k in kinds) and any(k[1] == "apipa" for k in kinds)
    assert ("warning", "vss_vlan", "JED-PROD-01 · pg-web-vlan120") in kinds
    assert ("warning", "vmk_mtu", "RUH-DB-01 · dvpg-vmotion") in kinds
    assert ("conflict", "vmk_mtu_switch", "RUH-VDI-01 · dvpg-vmotion") in kinds
    assert any(k[0] == "info" and k[1] == "overlap" and k[2] == "192.168.10.0/24" for k in kinds)   # two tenants, one range
    vmk = {(g["cluster"], g["port_group"]): g for g in ov["vmkernel"]["networks"]}
    assert vmk[("RUH-MGMT-01", "dvpg-vsan")]["traffic"] == ["vSAN"] and vmk[("RUH-MGMT-01", "dvpg-vsan")]["subnets"] == ["10.20.30.0/24"]
    sub = {(s["kind"], s["subnet"]): s for s in ov["subnets"]}
    assert sub[("VMkernel", "10.20.10.0/24")]["gateways"] == ["10.20.10.1"] and sub[("VMs", "172.16.10.0/24")]["scope"] == "private"
    # a wider prefix merges subnets
    assert len(network.subnets(db, 16)) < len(ov["subnets"])


def test_vcd_tenants(db):
    s = settings.defaults()
    assert vcd.overview(db, s) == {"enabled": False, "mode": "auto", "pattern": s["vcd_tenant_pattern"],
                                   "detected": vcd.overview(db, s)["detected"]}
    det = vcd.detected(db)
    assert det["vdcs"] == 8 and det["orgs"] == 4 and det["pvdcs"] == 1 and det["vms"] > 30
    assert "ACME-PROD-OVDC" in det["vdc_names"] and len(det["vdc_names"]) == 8
    on = {**s, "vcd_enabled": True}
    ov = vcd.overview(db, on)
    assert {t["tenant"] for t in ov["tenants"]} == {"acme-logistics", "bluefin-retail", "cedar-health", "nimbus-fintech"}
    models = {v["vdc"]: v["allocation_model"] for v in ov["vdcs"]}
    assert models["BLUEFIN-PROD-OVDC"] == "Reservation pool" and models["ACME-PROD-OVDC"] == "Allocation pool"
    assert models["CEDAR-PROD-OVDC"] == "Allocation pool" and models["ACME-DEV-OVDC"] == "Pay-As-You-Go or Flex"
    assert sum(t["vms"] for t in ov["tenants"]) == det["vms"]
    # VMs named before VCD 9.5 carry their UUID in vCenter; the VCD name drops it
    old = db.execute("SELECT vm, vcd_name FROM vcd_vm WHERE vm LIKE '% (%)'").fetchall()
    assert old and all("(" not in r[1] for r in old)
    # every Org VDC is a tenant / a regular expression on the Org VDC name
    assert len(vcd.overview(db, {**on, "vcd_tenant_mode": "vdc"})["tenants"]) == 8
    pre = vcd.overview(db, {**on, "vcd_tenant_mode": "prefix", "vcd_tenant_pattern": "^([A-Z]+)-"})
    assert {t["tenant"] for t in pre["tenants"]} == {"ACME", "BLUEFIN", "CEDAR", "NIMBUS"} and pre["unmatched"] == 0
    miss = vcd.overview(db, {**on, "vcd_tenant_mode": "prefix", "vcd_tenant_pattern": "^(ACME)-"})
    assert miss["unmatched"] == 6 and len(miss["tenants"]) == 7          # ACME (2 Org VDCs) + 6 unmatched Org VDCs
    d = vcd.tenant(db, on, "nimbus-fintech")
    assert d["tenant"]["vdcs"] == 3 and len(d["vdcs"]) == 3 and d["vms"] and d["clusters"][0]["cluster"] == "RUH-PROD-02"
    nets = {n["port_group"]: n for n in d["networks"]}
    assert nets["dvpg-nimbus-ext-vlan650"]["vlan"] == "650" and any(n["vlan_type"] == "none" for n in d["networks"])
    assert vcd.tenant(db, on, "nobody") is None
    assert settings.pattern_error("^(a") and settings.pattern_error("abc") and settings.pattern_error("(?<=x)(a)")
    assert settings.pattern_error("^([A-Z]+)-") is None
    assert settings.resolve({"vcd_tenant_pattern": "^(a", "vcd_tenant_mode": "bogus", "vcd_enabled": "yes"}) == settings.defaults()


def test_reference_pack_validation(tmp_path):
    pack = refdata.load()
    assert refdata.validate(pack)["version"]
    with pytest.raises(refdata.RefPackError, match="missing"):
        refdata.validate({"schema": 1})
    with pytest.raises(refdata.RefPackError, match="pattern"):
        refdata.validate({**pack, "cpu": [{**pack["cpu"][0], "match": "("}]})
    with pytest.raises(refdata.RefPackError, match="http"):
        refdata.fetch("file:///etc/passwd")
    assert refdata.version_num("8.0.3") == 80003 and refdata.version_num("9.1") == 90100


def _status(r, cid, path):
    return next(c[path] for c in r["vcenters"][0]["checks"] if c["id"] == cid)


def test_converge_and_import_checks(db):
    s = settings.defaults()
    r = converge.analysis(db, s)
    assert r["summary"]["vcenters"] == 1 and r["release"]["id"] == s["vcf_release"]
    v = r["vcenters"][0]
    assert v["recommended"] == "converge" and v["label"] == "8.0 U3g" and v["vc_vm"] == "ruh-vcsa01"
    assert v["mgmt"]["cluster"] == "RUH-MGMT-01" and v["mgmt"]["why"] == "runs the vCenter VM"
    assert _status(r, "vcenter_version", "converge") == "pass" and _status(r, "vcenter_location", "converge") == "pass"
    drs = next(c for c in v["checks"] if c["id"] == "drs")
    assert drs["converge"] == "fail" and {o.split(" ")[0] for o in drs["objects"]} == {"JED-DMZ-01", "RUH-VDI-01"}
    assert _status(r, "vmk_vds", "import") == "fail" and _status(r, "vmk_static", "converge") == "fail"   # JED-PROD std, JED-EDGE DHCP
    assert _status(r, "host_fqdn", "converge") == "pass" and _status(r, "mgmt_hosts", "import") == "na"
    cap = next(c for c in v["checks"] if c["id"] == "mgmt_capacity")
    assert cap["import"] == "na" and "on RUH-MGMT-01" in cap["detail"] and "118 vCPU" in cap["detail"]   # HA Small + 3 Supervisor VMs
    assert v["converge"]["verdict"] == "fix_first" and "DRS fully automated" in v["converge"]["fails"]
    clusters = {c["cluster"]: c for c in r["clusters"]}
    assert "DRS not fully automated" in clusters["JED-DMZ-01"]["issues"] and clusters["RUH-MGMT-01"]["mgmt_candidate"]
    # VCF 9.1.0: ESX 8.0 U3j hosts (RUH-MGMT-01) can be imported but not converged (KB 450972)
    r910 = converge.analysis(db, {**s, "vcf_release": "9.1.0"})
    esx = next(c for c in r910["vcenters"][0]["checks"] if c["id"] == "esx_version")
    assert "not supported for convergence with VCF 9.1.0" in esx["detail"] and "not supported for import" not in esx["detail_import"]
    assert "ESX build not supported for the target release" in {c["cluster"]: c for c in r910["clusters"]}["RUH-MGMT-01"]["issues"]
    # manual answers count in the verdict
    open_before = r["summary"]["manual_open"]
    db.execute("INSERT OR REPLACE INTO checklist_state VALUES ('conv-elm', 'pass', '')")
    assert converge.analysis(db, s)["summary"]["manual_open"] == open_before - 1
    db.execute("DELETE FROM checklist_state WHERE item_id = 'conv-elm'")


def test_converge_release_rules():
    rel910 = refdata.converge_import()["releases"]["9.1.0"]
    rel911 = refdata.converge_import()["releases"]["9.1.1"]
    from datetime import date
    ga910, ga911 = date(2026, 5, 12), date(2026, 9, 3)
    m = {"converge": 80003, "import": 80003}
    st = converge._path_status("8.0 U3k", date(2026, 7, 29), 80003, m, ga910, rel910)
    assert st["converge"][0] == "fail" and st["import"][0] == "pass"
    st = converge._path_status("8.0 U3k", date(2026, 7, 29), 80003, m, ga911, rel911)
    assert st["converge"][0] == "pass" and st["import"][0] == "pass"                    # 9.1.1 restored U3j/U3k (KB 454369)
    st = converge._path_status("9.0.2.0100", date(2026, 7, 29), 90002, m, ga910, rel910)
    assert st["converge"][0] == st["import"][0] == "fail"                                # back-in-time
    assert converge._path_status("9.0.2.0100", date(2026, 7, 29), 90002, m, ga911, rel911)["import"][0] == "pass"
    assert converge._path_status("7.0 U3q", date(2024, 1, 1), 70003, m, ga911, rel911)["converge"][0] == "fail"
    # 8.0 U3m (19 Nov 2026) is back-in-time for 9.1.1 when converging, never for import (an 8.0 U3 source is imported as is);
    # 9.1.2 (24 Nov 2026) restores the path
    rel912, ga912 = refdata.converge_import()["releases"]["9.1.2"], date(2026, 11, 24)
    st = converge._path_status("8.0 U3m", date(2026, 11, 19), 80003, m, ga911, rel911)
    assert st["converge"][0] == "fail" and st["import"] == ("pass", "imported as is: back-in-time does not apply (KB 450972)")
    st = converge._path_status("8.0 U3m", date(2026, 11, 19), 80003, m, ga912, rel912)
    assert st["converge"][0] == st["import"][0] == "pass"
    assert converge._path_status("9.0.2.0300", date(2026, 11, 24), 90002, m, ga912, rel912)["converge"][0] == "pass"
    assert rel912["multi_vmk"] and rel912["mgmt_vlan_any"] and not rel911.get("multi_vmk")
    assert converge._vc_release({"vc_build": "25934264"}, builds := refdata.vcenter_builds())[0] == "8.0 U3m"
    assert converge._vc_release({"vc_build": "24022515"}, builds)[0] == "8.0 U3"
    assert converge._vc_release({"vc_build": "x", "vc_version": "8.0.3", "patch_level": "00900"}, builds)[0] == "8.0 U3j"


def test_converge_two_vcenters(tmp_path):
    import gen_rvtools

    from veat.rvtools import importer
    a, b = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    gen_rvtools.build(str(a), n_vms=120, seed=3, vcenter="vcsa01.corp.example")
    gen_rvtools.build(str(b), n_vms=120, seed=4, vcenter="VCSA02.corp.example", prefix="W-")
    con = duckdb.connect()
    con.execute("BEGIN")
    importer.import_file(con, a, a.name)
    importer.import_file(con, b, b.name)
    engine.analyze(con, {})
    con.execute("COMMIT")
    roles.set_tags(con, [{"vcenter": "VCSA02.corp.example", "cluster": "W-RUH-MGMT-01", "tags": ["management"]}])
    r = converge.analysis(con, settings.defaults())
    by = {v["vcenter"]: v for v in r["vcenters"]}
    assert by["VCSA02.corp.example"]["recommended"] == "converge" and by["vcsa01.corp.example"]["recommended"] == "import"
    assert by["VCSA02.corp.example"]["reason"] == "has the cluster tagged Management"
    up = next(c for c in by["VCSA02.corp.example"]["checks"] if c["id"] == "vcenter_fqdn")
    assert up["import"] == "fail" and up["converge"] == "warn"                          # capital letters


def test_core_calculation_rules():
    """Licensed cores use the 16-core minimum per CPU; customers count a host once, from its latest export."""
    from veat.analysis import cores

    def host(pid, name, major, cpus, per, as_of, vc="vc1.example"):
        return {"project_id": pid, "source_id": 1, "vcenter": vc, "datacenter": "DC", "cluster": "C", "host": name, "esx_major": major,
                "esx_label": major, "num_cpu": cpus, "cores_per_cpu": per, "num_cores": cpus * per if per else 0, "maintenance": 0,
                "cpu_model": "x", "vendor": "v", "model": "m", "as_of": as_of}

    projects = [
        {"id": "a1", "name": "Bank - 2025", "customer": "Demo Bank", "updated_at": 1, "stats": {"sources": 1}},
        {"id": "a2", "name": "Bank - 2026", "customer": "  demo   BANK ", "updated_at": 2, "stats": {"sources": 1}},
        {"id": "b1", "name": "Telco", "customer": "Telco", "updated_at": 3, "stats": {"sources": 1}},
        {"id": "n1", "name": "Lab", "customer": "", "updated_at": 4, "stats": {"sources": 0}},
    ]
    rows = [
        host("a1", "esx01.example", "7.0", 2, 12, "2025-01-01 10:00"),       # 24 physical, 32 licensed; superseded by a2
        host("a1", "esx02.example", "7.0", 2, 20, "2025-01-01 10:00"),       # 40 / 40, only in a1
        host("a2", "ESX01.example", "8.0", 2, 12, "2026-01-01 10:00"),       # same host, upgraded: counts once, as 8.0
        host("a2", "esx03.example", "8.0", 1, 8, "2026-01-01 10:00"),        # 8 / 16
        host("b1", "esx01.example", "8.0", 2, 32, "2026-02-01 10:00"),       # another customer: never deduplicated against Demo Bank
        host("b1", "esx09.example", "9.0", 0, 0, "2026-02-01 10:00"),        # no CPU data
    ]
    r = cores.calculate(projects, rows)
    assert r["min_cores_per_cpu"] == 16 and r["versions"] == ["9.0", "8.0", "7.0"]
    bank = next(c for c in r["customers"] if c["key"] == "demo bank")
    assert bank["customer"] == "Demo Bank" or bank["customer"] == "demo BANK"
    assert (bank["host_records"], bank["duplicates"], bank["hosts"]) == (4, 1, 3)
    assert (bank["cores"], bank["licensed_cores"]) == (24 + 40 + 8, 32 + 40 + 16)
    assert {v["esx_major"]: (v["hosts"], v["cores"], v["licensed_cores"]) for v in bank["by_version"]} == {"8.0": (2, 32, 48), "7.0": (1, 40, 40)}
    a1 = next(p for p in r["projects"] if p["id"] == "a1")
    assert (a1["hosts"], a1["cores"], a1["licensed_cores"]) == (2, 64, 72)                  # project totals are not deduplicated
    assert [v["esx_major"] for v in a1["by_version"]] == ["7.0"]
    old = next(h for h in r["hosts"] if h["project_id"] == "a1" and h["host"] == "esx01.example")
    assert old["counted"] is False and old["counted_in"] == "Bank - 2026"
    telco = next(c for c in r["customers"] if c["key"] == "telco")
    assert (telco["hosts"], telco["cores"], telco["licensed_cores"], telco["no_cpu_data"]) == (2, 64, 64, 1)
    nobody = r["customers"][-1]
    assert nobody["key"] == "" and nobody["customer"] == "No customer" and nobody["hosts"] == 0
    assert r["totals"]["cores"] == bank["cores"] + telco["cores"] and r["totals"]["duplicates"] == 1
    assert sum(v["licensed_cores"] for v in r["totals"]["by_version"]) == r["totals"]["licensed_cores"]
    assert cores.host_figures({"num_cpu": 2, "cores_per_cpu": None, "num_cores": 36}, 16)["licensed_cores"] == 36
    assert cores.host_figures({"num_cpu": None, "cores_per_cpu": None, "num_cores": 8}, 16)["licensed_cores"] == 16
