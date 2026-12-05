import json

from conftest import PASSWORD


def test_requires_authentication():
    from fastapi.testclient import TestClient

    from veat.app import app
    anon = TestClient(app, base_url="https://testserver")
    assert anon.get("/api/health").status_code == 200
    assert anon.get("/api/projects").status_code == 401
    assert anon.get("/api/system/info").status_code == 401
    assert anon.post("/api/auth/login", json={"password": "wrong-password"}).status_code == 401


def test_setup_is_single_use_and_cookie_is_hardened(client):
    assert client.post("/api/auth/setup", json={"password": "another long password"}).status_code == 409
    r = client.post("/api/auth/login", json={"password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie


def test_cross_origin_writes_are_refused(client):
    r = client.post("/api/projects", json={"name": "x"}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403


def test_security_headers(client):
    h = client.get("/api/health").headers
    assert h["x-frame-options"] == "DENY" and h["x-content-type-options"] == "nosniff" and "default-src 'self'" in h["content-security-policy"]


def test_project_lifecycle(client):
    r = client.post("/api/projects", json={"name": "temp project"})
    assert r.status_code == 201
    pid = r.json()["id"]
    assert client.post("/api/projects", json={"name": "temp project"}).status_code == 409
    assert client.get(f"/api/projects/{pid}/overview").status_code == 409   # nothing imported yet
    r = client.patch(f"/api/projects/{pid}", json={"customer": "ACME", "settings": {"target_version": "8.0", "cpu_ratio_warn": 3}})
    assert r.json()["customer"] == "ACME" and r.json()["settings"]["target_version"] == "8.0"
    assert client.delete(f"/api/projects/{pid}").status_code == 200
    assert client.get(f"/api/projects/{pid}").status_code == 404


def test_upload_validation(client, project):
    r = client.post(f"/api/projects/{project}/imports", files={"file": ("notes.txt", b"hello")})
    assert r.status_code == 415
    r = client.post(f"/api/projects/{project}/imports", files={"file": ("broken.xlsx", b"not a workbook")})
    assert r.status_code == 422
    assert client.get(f"/api/projects/{project}").json()["stats"]["vms"] > 0   # failed import left the data intact


def test_read_models(client, project):
    base = f"/api/projects/{project}"
    for view in ("overview", "topology", "capacity", "rightsizing", "licensing", "compatibility", "readiness",
                 "findings/summary?track=health", "findings/summary?track=vcf", "clusters/1/RUH-PROD-01", "clusters/1/(standalone)"):
        r = client.get(f"{base}/{view}")
        assert r.status_code == 200, (view, r.text[:300])
    assert client.get(f"{base}/clusters/1/nope").status_code == 404
    none = client.post(f"{base}/sizing", json={"model": "simple"}).json()
    assert none["clusters"] == [] and none["suggested_management"][0]["cluster"] == "RUH-MGMT-01"
    tag = [{"vcenter": "vcsa01.corp.example", "cluster": c, "tags": ["management"]} for c in ("RUH-PROD-01", "RUH-MGMT-01")]
    assert client.put(f"{base}/cluster-roles", json={"items": tag}).status_code == 200
    sz = client.post(f"{base}/sizing", json={"model": "ha_medium", "optional": {"nsx_edge": True}, "workload_domains": 1,
                                             "cluster": {"source_id": 1, "cluster": "RUH-PROD-01"}})
    assert sz.status_code == 200, sz.text[:300]
    assert sz.json()["selected"]["cluster"]["cluster"] == "RUH-PROD-01" and len(sz.json()["catalog"]["models"]) == 4
    assert client.post(f"{base}/sizing", json={"model": "x; drop", "instance": "first"}).status_code == 422
    comps = client.get(f"{base}/vmware-components").json()
    assert comps["vms"] and {s["component_id"] for s in comps["summary"]} >= {"vcenter", "nsx_manager"}
    assert client.get(f"{base}/findings/summary?track=bogus").status_code == 422
    topo = client.get(f"{base}/topology").json()
    assert len(topo["hosts"]) == 48 and {h["verdict"] for h in topo["hosts"]} <= {"blocked", "remediate", "review", "ready"}


def test_cluster_roles_api(client, project):
    base = f"/api/projects/{project}"
    r = client.get(f"{base}/cluster-roles").json()
    assert [t["id"] for t in r["tags"]] == ["management", "workload_compute", "workload_edge"]
    edge = next(c for c in r["clusters"] if c["cluster"] == "JED-EDGE-01")
    assert edge["suggested"] == ["workload_edge"]
    body = {"items": [{"vcenter": edge["vcenter"], "cluster": "JED-EDGE-01", "tags": ["workload_edge", "management"]}]}
    assert client.put(f"{base}/cluster-roles", json=body).json()["updated"] == 1
    assert client.put(f"{base}/cluster-roles", json={"items": [{**body["items"][0], "tags": ["gpu"]}]}).status_code == 422
    assert client.put(f"{base}/cluster-roles", json={"items": [{**body["items"][0], "cluster": "NOPE"}]}).status_code == 404
    assert client.put(f"{base}/cluster-roles", json={"items": []}).status_code == 422
    # roles survive a re-analysis and show on every cluster view
    assert client.post(f"{base}/analyze").status_code == 200
    topo = {c["cluster"]: c for c in client.get(f"{base}/topology").json()["clusters"]}
    assert topo["JED-EDGE-01"]["tags"] == ["management", "workload_edge"]
    assert client.get(f"{base}/clusters/1/JED-EDGE-01").json()["cluster"]["tags"] == ["management", "workload_edge"]
    sizing = client.post(f"{base}/sizing", json={"model": "simple"}).json()
    assert "JED-EDGE-01" in {c["cluster"] for c in sizing["clusters"]}
    client.put(f"{base}/cluster-roles", json={"items": [{**body["items"][0], "tags": []}]})
    assert client.get(f"{base}/cluster-roles").json()["summary"]["workload_edge"] == 0


def test_networking_api(client, project):
    base = f"/api/projects/{project}"
    n = client.get(f"{base}/networking").json()
    assert n["prefix"] == 24 and n["summary"]["vlans"] > 5 and n["summary"]["conflict"] >= 3
    assert {"vlans", "port_groups", "subnets", "vmkernel", "conflicts"} <= set(n)
    assert client.get(f"{base}/networking?prefix=16").json()["prefix"] == 16
    assert client.get(f"{base}/networking?prefix=4").status_code == 422


def test_vcd_api(client, project):
    base = f"/api/projects/{project}"
    off = client.get(f"{base}/vcd").json()
    assert off["enabled"] is False and off["detected"]["vdcs"] == 8 and "tenants" not in off
    assert client.get(f"{base}/vcd/vms").status_code == 409
    stats = client.get(base).json()["stats"]
    # switching the feature on does not re-run the analysis
    assert client.patch(base, json={"settings": {"vcd_enabled": True}}).json()["settings"]["vcd_enabled"] is True
    assert client.get(base).json()["stats"]["analysis_seconds"] == stats["analysis_seconds"]
    on = client.get(f"{base}/vcd").json()
    assert len(on["tenants"]) == 4 and on["totals"]["vms"] == off["detected"]["vms"]
    t = client.get(f"{base}/vcd/tenant", params={"name": "acme-logistics"}).json()
    assert t["tenant"]["vdcs"] == 2 and t["networks"]
    assert client.get(f"{base}/vcd/tenant", params={"name": "nobody"}).status_code == 404
    assert len(client.get(f"{base}/vcd/vms").json()) == on["totals"]["vms"]
    assert client.patch(base, json={"settings": {"vcd_tenant_mode": "prefix", "vcd_tenant_pattern": "(?<=x)a"}}).status_code == 422
    r = client.patch(base, json={"settings": {"vcd_tenant_mode": "prefix", "vcd_tenant_pattern": "^([A-Z]+)-"}})
    assert r.status_code == 200 and r.json()["settings"]["vcd_tenant_mode"] == "prefix"
    assert {x["tenant"] for x in client.get(f"{base}/vcd").json()["tenants"]} == {"ACME", "BLUEFIN", "CEDAR", "NIMBUS"}
    schema = client.get("/api/projects/settings-schema").json()
    assert schema["features"][0]["key"] == "vcd_enabled" and len(schema["tenant_modes"]) == 3
    client.patch(base, json={"settings": {"vcd_enabled": False, "vcd_tenant_mode": "auto"}})
    assert client.get(f"{base}/vcd").json()["enabled"] is False


def test_every_inventory_grid(client, project):
    base = f"/api/projects/{project}"
    entities = client.get(f"{base}/inventory").json()
    assert len(entities) >= 18
    for e in entities:
        r = client.get(f"{base}/grid/{e['key']}?limit=5&sort={e['sort']}")
        assert r.status_code == 200, (e["key"], r.text[:300])
        for c in e["columns"][:3]:
            assert client.get(f"{base}/grid/{e['key']}/facets?col={c['key']}").status_code == 200
    assert client.get(f"{base}/grid/nope").status_code == 404


def test_grid_search_filter_sort_page(client, project):
    base = f"/api/projects/{project}/grid/vms"
    all_rows = client.get(f"{base}?limit=1000").json()
    assert all_rows["total"] == 400 == len(all_rows["rows"])
    off = client.get(base, params={"filters": json.dumps([{"col": "powerstate", "op": "in", "val": ["poweredOff"]}])}).json()
    assert 0 < off["total"] < 400 and {r["powerstate"] for r in off["rows"]} == {"poweredOff"}
    big = client.get(base, params={"sort": "memory_mib", "dir": "desc", "limit": 3}).json()["rows"]
    assert big[0]["memory_mib"] >= big[1]["memory_mib"] >= big[2]["memory_mib"]
    page2 = client.get(f"{base}?limit=10&offset=10&sort=vm").json()["rows"]
    assert page2[0]["vm"] == sorted(r["vm"] for r in all_rows["rows"])[10]
    assert client.get(f"{base}?q=zzzz-no-such-vm").json()["total"] == 0
    # identifiers from the client are validated, values are bound: neither can inject SQL
    evil = client.get(base, params={"sort": "vm; DROP TABLE vm", "q": "'; DROP TABLE vm; --",
                                    "filters": json.dumps([{"col": 'vm" OR 1=1 --', "op": "eq", "val": "x"}])})
    assert evil.status_code == 200
    assert client.get(f"{base}?limit=1").json()["total"] == 400


def test_csv_export(client, project):
    r = client.get(f"/api/projects/{project}/grid/hosts/export.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert len(lines) == 49 and lines[0].startswith("Host,Cluster")


def test_findings_tracks(client, project):
    base = f"/api/projects/{project}/grid/findings"
    health, vcf, everything = (client.get(f"{base}?limit=1{t}").json()["total"] for t in ("&track=health", "&track=vcf", ""))
    assert 0 < vcf < health < everything
    blockers = client.get(base, params={"track": "vcf", "sort": "readiness_rank", "limit": 5}).json()["rows"]
    assert blockers[0]["readiness"] == "blocker"


def test_checklist_roundtrip(client, project):
    base = f"/api/projects/{project}"
    assert client.put(f"{base}/checklist", json={"item_id": "vlcm-images", "status": "fail", "note": "3 clusters on baselines"}).status_code == 200
    assert client.put(f"{base}/checklist", json={"item_id": "vlcm-images", "status": "maybe"}).status_code == 422
    item = next(i for i in client.get(f"{base}/readiness").json()["checklist"] if i["id"] == "vlcm-images")
    assert (item["status"], item["note"]) == ("fail", "3 clusters on baselines")
    # answers survive a re-analysis
    assert client.post(f"{base}/analyze").status_code == 200
    item = next(i for i in client.get(f"{base}/readiness").json()["checklist"] if i["id"] == "vlcm-images")
    assert item["status"] == "fail"


def test_settings_change_reanalyses(client, project):
    base = f"/api/projects/{project}"
    before = client.get(f"{base}/compatibility").json()["summary"]["hosts"]
    client.patch(base, json={"settings": {"target_version": "8.0"}})
    after = client.get(f"{base}/compatibility").json()
    assert after["target"] == "8.0" and after["summary"]["hosts"] != before
    client.patch(base, json={"settings": {"target_version": "9.1"}})
    assert client.get(f"{base}/compatibility").json()["summary"]["hosts"] == before


def test_report_workbook(client, project):
    r = client.get(f"/api/projects/{project}/report.xlsx")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    import io

    from python_calamine import CalamineWorkbook
    wb = CalamineWorkbook.from_filelike(io.BytesIO(r.content))
    assert {"Summary", "VCF 9.1 clusters", "VCF 9.1 checks", "CPU compatibility", "Cluster capacity", "Hosts", "Findings"} <= set(wb.sheet_names)
    assert len(wb.get_sheet_by_name("Hosts").to_python()) == 49
    assert {"Cluster roles", "Network VLANs", "Network port groups", "Network IP ranges", "Network VMkernel", "Network conflicts"} <= set(wb.sheet_names)
    assert "VCD tenants" not in wb.sheet_names                         # the VCD view is off for this project
    base = f"/api/projects/{project}"
    client.patch(base, json={"settings": {"vcd_enabled": True}})
    wb = CalamineWorkbook.from_filelike(io.BytesIO(client.get(f"{base}/report.xlsx").content))
    assert {"VCD tenants", "VCD Org VDCs", "VCD VMs"} <= set(wb.sheet_names)
    assert len(wb.get_sheet_by_name("VCD tenants").to_python()) == 5
    client.patch(base, json={"settings": {"vcd_enabled": False}})


def test_converge_api(client, project):
    base = f"/api/projects/{project}"
    r = client.get(f"{base}/converge")
    assert r.status_code == 200, r.text[:300]
    cv = r.json()
    assert cv["release"]["id"] and cv["model"]["id"] == "ha_small" and cv["supervisor_size"] == "small"
    vc = cv["vcenters"][0]
    assert vc["vcenter"] == "vcsa01.corp.example" and vc["recommended"] == "converge"
    assert {c["id"] for c in vc["checks"]} >= {"vcenter_version", "esx_version", "vds", "drs", "shared_storage", "mgmt_hosts"}
    assert {vc["converge"]["verdict"], vc["import"]["verdict"]} <= {"ready", "review", "fix_first"}
    assert cv["manual"] and all(m["id"].startswith("conv-") for m in cv["manual"])
    assert client.get(f"{base}/converge?model=simple&supervisor_size=none").json()["model"]["id"] == "simple"
    assert client.get(f"{base}/converge?supervisor_size=huge").status_code == 422
    assert client.get(f"{base}/converge?model=x;y").status_code == 422
    # manual prerequisites are recorded through the shared checklist and close the open count
    open_before = client.get(f"{base}/converge").json()["summary"]["manual_open"]
    assert client.put(f"{base}/checklist", json={"item_id": "conv-elm", "status": "pass", "note": "no ELM"}).status_code == 200
    after = client.get(f"{base}/converge").json()
    assert after["summary"]["manual_open"] == open_before - 1
    assert next(m for m in after["manual"] if m["id"] == "conv-elm")["status"] == "pass"
    client.put(f"{base}/checklist", json={"item_id": "conv-elm", "status": "open"})
    # the Supervisor control plane is part of the management sizing
    sz = client.post(f"{base}/sizing", json={"model": "ha_small", "supervisor_size": "medium"}).json()
    sup = next(x for x in sz["requirement"]["extras"] if x["id"] == "supervisor")
    assert sup["vms"] == 3 and sup["vcpu"] == 24
    none = client.post(f"{base}/sizing", json={"model": "ha_small", "supervisor_size": "none"}).json()
    assert not any(x["id"] == "supervisor" for x in none["requirement"]["extras"])
    assert client.post(f"{base}/sizing", json={"model": "simple", "supervisor_size": "xl"}).status_code == 422


def test_sizing_input_ranges(client, project):
    """The sizing overrides accept exactly the ranges the API publishes, which match the project settings."""
    base = f"/api/projects/{project}"
    r = client.post(f"{base}/sizing", json={"model": "simple"}).json()
    lim = r["limits"]
    assert lim["cpu_ratio"]["min"] == 0.5 and lim["cpu_ratio"]["max"] == 50 and lim["ha_failures"]["integer"] is True
    schema = {n["key"]: n for n in client.get("/api/projects/settings-schema").json()["numeric"]}
    assert (lim["mem_ratio"]["min"], lim["mem_ratio"]["max"]) == (schema["mem_ratio_warn"]["min"], schema["mem_ratio_warn"]["max"])
    for key, spec in lim.items():
        ok = client.post(f"{base}/sizing", json={"model": "simple", key: spec["min"]})
        assert ok.status_code == 200, (key, ok.text[:200])
        assert client.post(f"{base}/sizing", json={"model": "simple", key: spec["max"]}).status_code == 200, key
        below = client.post(f"{base}/sizing", json={"model": "simple", key: spec["min"] - 1})
        assert below.status_code == 422 and below.json()["detail"][0]["loc"][-1] == key
    assert client.post(f"{base}/sizing", json={"model": "simple", "cpu_ratio": 0}).status_code == 422
    assert client.post(f"{base}/sizing", json={"model": "simple", "ha_failures": 1.5}).status_code == 422
    assert client.post(f"{base}/sizing", json={"model": "simple", "cpu_ratio": None}).json()["rules"]["cpu_ratio"] == 4.0
    # project thresholds: out-of-range values are clamped, counts are whole numbers
    assert schema["ha_failures"]["integer"] is True and schema["cpu_ratio_warn"]["integer"] is False
    s = client.patch(base, json={"settings": {"cpu_ratio_warn": 0, "uptime_days": 400.6}}).json()["settings"]
    assert s["cpu_ratio_warn"] == 0.5 and s["uptime_days"] == 401
    client.patch(base, json={"settings": {"cpu_ratio_warn": 4.0, "uptime_days": 365}})


def test_report_bundle_and_deck(client, project):
    import csv
    import io
    import zipfile

    from pptx import Presentation

    base = f"/api/projects/{project}"
    assert client.patch(base, json={"settings": {"report_prepared_by": "Zealot · Cloud Practice"}}).status_code == 200
    assert client.patch(base, json={"settings": {"report_prepared_by": "two\nlines"}}).status_code == 422
    assert client.patch(base, json={"settings": {"report_prepared_by": "x" * 121}}).status_code == 422
    r = client.get(f"{base}/report-bundle.zip")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    name = r.headers["content-disposition"].split('filename="')[1].rstrip('"')
    assert name.startswith("veat-") and name.endswith(".zip")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    root = name[:-4]
    names = z.namelist()
    assert all(n.startswith(root + "/") for n in names)
    assert {f"{root}/README.txt"} <= set(names)
    assert sum(n.endswith(".pptx") for n in names) == 1 and sum(n.endswith(".xlsx") for n in names) == 1
    csvs = [n for n in names if n.endswith(".csv")]
    assert len(csvs) >= 30
    stems = " ".join(csvs)
    for part in ("summary", "health-findings", "vcf91-readiness", "import-convergence", "compatibility", "capacity",
                 "sizing", "network", "inventory-hosts"):
        assert part in stems, part
    assert "vcd-" not in stems                                         # the VCD view is off for this project
    readme = z.read(f"{root}/README.txt").decode()
    assert "Zealot · Cloud Practice" in readme and all(c.split("/", 1)[1] in readme for c in csvs)
    raw = z.read(next(n for n in csvs if "health-findings.csv" in n))
    assert raw[:3] == b"\xef\xbb\xbf" and b"\r\n" in raw
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    assert len(rows) > 10 and len({len(x) for x in rows}) == 1
    prs = Presentation(io.BytesIO(z.read(next(n for n in names if n.endswith(".pptx")))))
    assert len(prs.slides) >= 15
    text = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert "Executive summary" in text and "Recommended next steps" in text and "Zealot · Cloud Practice" in text
    assert prs.core_properties.author == "Zealot · Cloud Practice"
    for s in prs.slides:                                               # nothing spills off the 16:9 canvas
        for sh in s.shapes:
            w = sum(c.width for c in sh.table.columns) if sh.has_table else sh.width
            h = sum(r.height for r in sh.table.rows) if sh.has_table else sh.height
            assert sh.left >= 0 and sh.top >= 0 and sh.left + w <= prs.slide_width and sh.top + h <= prs.slide_height, sh.name
    d = client.get(f"{base}/report-deck.pptx")
    assert d.status_code == 200 and d.content[:2] == b"PK" and ".pptx" in d.headers["content-disposition"]
    client.patch(base, json={"settings": {"vcd_enabled": True}})
    names = zipfile.ZipFile(io.BytesIO(client.get(f"{base}/report-bundle.zip").content)).namelist()
    assert any("vcd-tenants" in n for n in names)
    client.patch(base, json={"settings": {"vcd_enabled": False, "report_prepared_by": ""}})


def test_core_calculation_api(client, project, export):
    """Cross-project core totals: per project, per customer (a host counted once), by ESX major version."""
    base = client.get("/api/cores").json()
    assert base["min_cores_per_cpu"] == 16
    qa = next(c for c in base["customers"] if c["key"] == "qa")
    mine = next(p for p in base["projects"] if p["id"] == project)
    ov = client.get(f"/api/projects/{project}/overview").json()["totals"]
    assert (mine["hosts"], mine["cores"], mine["licensed_cores"]) == (ov["hosts"], ov["cores"], ov["licensed_cores"])
    assert len(mine["by_version"]) > 1 and sum(v["cores"] for v in mine["by_version"]) == mine["cores"]
    assert [v["esx_major"] for v in mine["by_version"]] == sorted((v["esx_major"] for v in mine["by_version"]),
                                                                    key=lambda s: tuple(int(x) for x in s.split(".")), reverse=True)
    # the same export in a second project of the same customer (spelled differently) counts once for the customer
    pid2 = client.post("/api/projects", json={"name": "pytest estate again", "customer": " qa "}).json()["id"]
    with export.open("rb") as fh:
        assert client.post(f"/api/projects/{pid2}/imports", files={"file": (export.name, fh)}).status_code == 200
    empty = client.post("/api/projects", json={"name": "pytest empty", "customer": "Someone"}).json()["id"]
    r = client.get("/api/cores").json()
    qa2 = next(c for c in r["customers"] if c["key"] == "qa")
    assert qa2["projects"] == sorted([project, pid2], key=lambda i: {project: "pytest estate", pid2: "pytest estate again"}[i])
    assert (qa2["hosts"], qa2["cores"], qa2["licensed_cores"]) == (qa["hosts"], qa["cores"], qa["licensed_cores"])
    assert qa2["host_records"] == 2 * qa["hosts"] and qa2["duplicates"] == qa["hosts"]
    assert next(p for p in r["projects"] if p["id"] == empty)["hosts"] == 0
    hosts = client.get("/api/cores/hosts", params={"customer": "QA"}).json()
    assert len(hosts) == 2 * qa["hosts"] and sum(h["counted"] for h in hosts) == qa["hosts"]
    assert all(h["counted_in"] in ("pytest estate", "pytest estate again") for h in hosts if not h["counted"])
    assert len(client.get("/api/cores/hosts", params={"project": pid2}).json()) == qa["hosts"]
    assert client.get("/api/cores/hosts", params={"project": "../x"}).status_code == 422
    # deleting a project removes its hosts from the totals
    assert client.delete(f"/api/projects/{pid2}").status_code == 200
    client.delete(f"/api/projects/{empty}")
    r = client.get("/api/cores").json()
    assert next(c for c in r["customers"] if c["key"] == "qa")["host_records"] == qa["hosts"]
    assert all(p["id"] not in (pid2, empty) for p in r["projects"])


def test_core_calculation_snapshot_refresh(client, project):
    """Projects analysed before 1.4.0 have no analysis stamp: their hosts are read on first use, then on every new analysis."""
    from veat import meta
    before = next(p for p in client.get("/api/cores").json()["projects"] if p["id"] == project)
    stats = dict(meta.get_project(project)["stats"])
    stats.pop("analysed_at", None)
    meta.update_project(project, stats=stats)                        # what an upgraded 1.3.x project looks like
    assert next(p for p in client.get("/api/cores").json()["projects"] if p["id"] == project)["cores"] == before["cores"]
    sig = meta.host_cores_signatures()[project]
    assert sig.startswith("u")
    assert client.post(f"/api/projects/{project}/analyze").status_code == 200
    client.get("/api/cores")
    assert meta.host_cores_signatures()[project].startswith("a") and meta.host_cores_signatures()[project] != sig


def test_reference_pack_management(client):
    info = client.get("/api/system/info").json()
    assert info["mode"] == "offline" and info["refdata"]["origin"] == "bundled"
    assert client.post("/api/system/refdata/refresh").status_code == 409          # offline mode never dials out
    assert client.post("/api/system/refdata", files={"file": ("p.json", b"{}")}).status_code == 422
    pack = client.get("/api/system/refdata/pack").json()
    pack["version"] = "2099.1.1"
    assert client.post("/api/system/refdata", files={"file": ("p.json", json.dumps(pack).encode())}).json()["version"] == "2099.1.1"
    assert client.get("/api/system/info").json()["refdata"]["origin"] == "imported"
    assert client.delete("/api/system/refdata").json()["version"] == info["refdata"]["version"]


def test_password_change_and_logout(client):
    assert client.post("/api/auth/password", json={"current": "nope", "new": "a new long password"}).status_code == 403
    assert client.post("/api/auth/password", json={"current": PASSWORD, "new": "short"}).status_code == 422
    assert client.post("/api/auth/password", json={"current": PASSWORD, "new": PASSWORD}).status_code == 200
    assert client.get("/api/projects").status_code == 200


def test_ui_files_are_served_through_the_current_symlink(tmp_path, monkeypatch):
    """On an appliance the UI is at /opt/veat/current/frontend/dist, 'current' being a symlink to the release."""
    from fastapi.testclient import TestClient

    from veat import app as app_module
    from veat.config import get_config
    dist = tmp_path / "releases" / "9.9.9" / "frontend" / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=root></div>")
    (dist / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    (dist / "LICENSES.txt").write_text("Third-party assets")
    (dist / "assets" / "app.css").write_text("body{}")
    (tmp_path / "secret.txt").write_text("outside the UI folder")
    (tmp_path / "current").symlink_to(tmp_path / "releases" / "9.9.9")
    monkeypatch.setenv("VEAT_STATIC_DIR", str(tmp_path / "current" / "frontend" / "dist"))
    get_config.cache_clear()
    try:
        c = TestClient(app_module.create_app(), base_url="https://testserver")
        assert c.get("/favicon.svg").text.startswith("<svg")
        assert c.get("/LICENSES.txt").text == "Third-party assets"
        assert c.get("/assets/app.css").text == "body{}"
        assert "id=root" in c.get("/projects").text
        assert "id=root" in c.get("/../../secret.txt").text
        assert "id=root" in c.get("/%2e%2e/%2e%2e/%2e%2e/%2e%2e/secret.txt").text
    finally:
        get_config.cache_clear()
