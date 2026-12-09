"""VCF 9.1.2 as a target: reference data, back-in-time, convergence and import checks, sizing rules."""

from __future__ import annotations

from datetime import date

import duckdb
import pytest

from veat.analysis import converge, engine, mgmt, queries, refdata, settings, supervisor
from veat.rvtools import importer


def test_release_and_builds():
    vcf = refdata.load()["vcf"]
    assert vcf["default_release"] == "9.1.2" and settings.defaults()["vcf_release"] == "9.1.2"
    assert {"id": "9.1.2", "label": "VCF 9.1.2", "ga": "2026-11-24", "source": "vcf912rn"} in vcf["releases"]
    esx = {b[0]: (b[1], b[2]) for b in refdata.load()["esx_builds"]}
    assert esx[25946735] == ("9.1.2.0", "2026-11-24") and esx[25926933] == ("8.0 U3m", "2026-11-19")
    vc = {b[0]: b[1:] for b in refdata.vcenter_builds()}
    assert vc[25946533] == ["9.1.2.0", "9.1.2.0", "2026-11-24"] and vc[25934264] == ["8.0 U3m", "8.0.3.01200", "2026-11-19"]
    assert supervisor.k8s_window("9.1.2") == (133, 135)
    assert settings.resolve({"vcf_release": "9.1.1"})["vcf_release"] == "9.1.1"      # projects keep the release they chose


@pytest.fixture(scope="module")
def con(export) -> duckdb.DuckDBPyConnection:
    c = duckdb.connect()
    c.execute("BEGIN")
    importer.import_file(c, export, export.name)
    c.execute("COMMIT")
    # a second vMotion adapter on every host of RUH-PROD-01
    c.execute("""INSERT INTO vmk BY NAME
                 SELECT * REPLACE ('vmk9' AS device, '10.99.0.' || row_number() OVER () AS ip)
                 FROM vmk WHERE cluster = 'RUH-PROD-01' AND lower(port_group) LIKE '%vmotion%'""")
    assert c.execute("SELECT count(*) FROM vmk WHERE device = 'vmk9'").fetchone()[0] > 0
    return c


def _checks(c: duckdb.DuckDBPyConnection, rel: str) -> dict[str, dict]:
    engine.analyze(c, {"vcf_release": rel})
    a = converge.analysis(c, settings.resolve({"vcf_release": rel}))
    return {k["id"]: k for k in a["vcenters"][0]["checks"]} | {"_release_note": {"detail": a["release_note"]}}


def test_several_vmkernel_adapters_need_912(con):
    old, new = _checks(con, "9.1.1"), _checks(con, "9.1.2")
    assert old["vmk_single"]["converge"] == "fail" and "VCF 9.1.2 does" in old["vmk_single"]["detail"]
    assert new["vmk_single"]["converge"] == new["vmk_single"]["import"] == "pass"
    assert "supported from VCF 9.1.2" in new["vmk_single"]["detail"]
    assert "VCF management VLAN" in new["mgmt_vlan"]["detail"] and new["mgmt_vlan"]["converge"] == "info"
    assert "supported from VCF 9.1.2" in old["mgmt_vlan"]["detail"]
    assert "8.0 U3m" in new["_release_note"]["detail"] and "U3j" in old["_release_note"]["detail"]
    assert new["vmk_required"]["converge"] in ("pass", "warn")


def test_model_needs_911(con):
    c910 = _checks(con, "9.1.0")["mgmt_capacity"]
    assert "needs VCF 9.1.1 or later" in c910["detail"] and c910["converge"] in ("warn", "fail")
    assert "needs VCF 9.1.1" not in _checks(con, "9.1.2")["mgmt_capacity"]["detail"]
    small_ha = next(m for m in refdata.mgmt_sizing()["models"] if m["id"] == "ha_small")
    assert mgmt.model_unavailable(small_ha, "9.1.0") and not mgmt.model_unavailable(small_ha, "9.1.2")


@pytest.mark.parametrize("arch, hosts, factor", [
    ("esa", 2, 2.0), ("esa", 3, 1.5), ("esa", 5, 1.5), ("esa", 6, 1.25), ("esa", 7, 1.5), ("esa", 16, 1.5),
    ("osa", 3, 2.0), ("osa", 4, 2.0), ("osa", 5, 1.33), ("osa", 12, 1.33),
])
def test_vsan_policy_by_cluster_size(arch, hosts, factor):
    f, text = mgmt.vsan_factor({"vsan_overhead": None, "vsan_arch": arch}, hosts)
    assert f == factor and arch.upper() in text
    assert mgmt.vsan_factor({"vsan_overhead": 1.8, "vsan_arch": arch}, hosts)[0] == 1.8


def test_free_capacity_reserve():
    f = {"hosts": 4, "cores_desc": [32, 32, 32, 32], "mem_desc": [512, 512, 512, 512], "vcpu_on": 0, "vram_on_gb": 0,
         "replaced_vcpu": 0, "replaced_vram_gb": 0, "ds_cap_gb": 20000, "ds_used_gb": 0, "vm_used_gb": 0, "replaced_used_gb": 0,
         "datastores": 1, "ds_types": "VMFS", "all_vsan": False, "has_vsan": False, "min_host_cores": 32, "min_host_mem_gb": 512,
         "readiness": "ready"}
    req = mgmt.requirement({"model": "ha_small", "supervisor_size": "none"})
    rules = {"cpu_ratio": 1.0, "mem_ratio": 1.0, "ha_failures": 1, "ds_fill_pct": 100, "vsan_overhead": None, "vsan_arch": "esa"}
    rules["cpu_ratio"] = req["total"]["vcpu"] * 1.1 / 96           # 10% above the need: fits, but short of the 20% reserve
    plain = mgmt.evaluate(f, req, rules, dedicated=True)
    kept = mgmt.evaluate(f, req, rules, dedicated=True, reserve_pct=20)
    cpu_plain = next(c for c in plain["checks"] if c["id"] == "cpu")
    cpu_kept = next(c for c in kept["checks"] if c["id"] == "cpu")
    assert cpu_plain["status"] == "warn" or cpu_plain["status"] == "pass"
    assert cpu_kept["status"] == "warn" and "20% free-capacity reserve" in cpu_kept["detail"]
    assert any("reserve" in w for w in kept["warnings"])


def test_checklist_follows_the_release(db):
    def ids(rel: str) -> set[str]:
        return {i["id"] for i in queries.readiness(db, settings.resolve({"vcf_release": rel}))["checklist"]}
    assert "vc-backup-912" in ids("9.1.2") and "vc-backup-912" not in ids("9.1.1")


def test_back_in_time_readiness_for_912(db):
    engine.analyze(db, {"vcf_release": "9.1.2"})
    rows = db.execute("SELECT count(*) FROM finding WHERE rule_id = 'VCF-ESX-BACK-IN-TIME'").fetchone()[0]
    assert rows == 0                                    # every demo build predates 24 Nov 2026
    engine.analyze(db, {})


def test_sizing_api(client, project):
    r = client.post(f"/api/projects/{project}/sizing", json={"model": "ha_small", "vsan_arch": "osa"}).json()
    assert r["rules"]["vsan_overhead"] is None and r["rules"]["vsan_arch"] == "osa"
    assert r["target"] == {"release": "9.1.2", "unavailable": None}
    assert r["catalog"]["applies_from"] == "9.1.1" and r["catalog"]["vsan_policy"]["osa"]
    assert next(m for m in r["catalog"]["models"] if m["id"] == "ha_small")["min_release"] == "9.1.1"
    r = client.post(f"/api/projects/{project}/sizing", json={"model": "ha_small", "vsan_overhead": 2.0}).json()
    assert r["rules"]["vsan_overhead"] == 2.0
    assert client.post(f"/api/projects/{project}/sizing", json={"vsan_arch": "raid"}).status_code == 422
    conv = client.get(f"/api/projects/{project}/converge").json()
    assert conv["release"]["id"] == "9.1.2" and conv["release_note"] and conv["sources"]["installer_912"]
    assert date.fromisoformat(conv["release"]["ga"]) == date(2026, 11, 24)
