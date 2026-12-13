"""Reporting bundle: one ZIP with a CSV per analysis area, the executive presentation and the Excel workbook.

Everything is read from the same read models the UI uses, so the bundle always matches the screens. CSV files
are UTF-8 with a BOM (Excel opens them directly), lists are joined with "; ", and text that starts like a
spreadsheet formula is prefixed with an apostrophe.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import date, datetime
from typing import Any

import duckdb

from .. import __version__
from ..store import rows
from . import clouddir, converge, deck, grid, memtier, mgmt, network, queries, refdata, report, roles, supervisor, vcd, vcfops

Cur = duckdb.DuckDBPyConnection


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-") or "veat"


# ---- data ------------------------------------------------------------------------------------------------------

def collect(cur: Cur, project: dict[str, Any], s: dict[str, Any]) -> dict[str, Any]:
    """Every read model the bundle and the presentation need, computed once."""
    models = refdata.mgmt_sizing()["models"]
    data: dict[str, Any] = {
        "project": project, "settings": s, "generated": datetime.now(), "version": __version__,
        "refpack": refdata.load()["version"],
        "overview": queries.overview(cur),
        "capacity": queries.capacity(cur, s),
        "rightsizing": queries.rightsizing(cur, s),
        "licensing": queries.licensing(cur),
        "compat": queries.compatibility(cur, s),
        "readiness": queries.readiness(cur, s),
        "health": queries.findings_summary(cur, "health"),
        "vcf_rules": queries.findings_summary(cur, "vcf"),
        "network": network.overview(cur, 24),
        "converge": converge.analysis(cur, s),
        "roles": roles.listing(cur),
        "sizing": {m["id"]: mgmt.sizing(cur, {"model": m["id"]}, s) for m in models},
        "models": [{"id": m["id"], "label": m["label"]} for m in models],
        "components": mgmt.components(cur),
        "vcd": vcd.overview(cur, s) if s.get("vcd_enabled") and not clouddir.present(cur) else None,
        "cloud": clouddir.overview(cur) if clouddir.present(cur) else None,
        "cloud_targets": clouddir.targets(cur, s) if clouddir.present(cur) else [],
        "vcfops": vcfops.overview(cur) if vcfops.present(cur) else None,
        "supervisors": supervisor.overview(cur, s["vcf_release"]),
        "gpus": queries.gpus(cur),
        "memtier": memtier.analysis(cur, s),
        "sources": rows(cur, """SELECT id, filename, vcenter, vcenter_version, rvtools_version, exported_at, imported_at, kind
                                FROM source ORDER BY id"""),
        "hosts_by_verdict": rows(cur, """SELECT r.verdict, count(*) AS hosts FROM host_readiness r GROUP BY 1"""),
        "datacenters": rows(cur, "SELECT DISTINCT datacenter FROM host_x WHERE datacenter IS NOT NULL ORDER BY 1"),
    }
    return data


# ---- CSV -------------------------------------------------------------------------------------------------------

def _cell(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, (list, tuple)):
        return "; ".join("" if x is None else str(x) for x in v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, (int,)):
        return v
    text = str(v)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def to_csv(headers: list[str], data: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(headers)
    for r in data:
        w.writerow([_cell(v) for v in r])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def _pick(items: list[dict[str, Any]], cols: list[tuple[str, str]]) -> tuple[list[str], list[list[Any]]]:
    return [c[1] for c in cols], [[i.get(c[0]) for c in cols] for i in items]


def _query(cur: Cur, sql: str, params: list[Any] | None = None) -> tuple[list[str], list[list[Any]]]:
    res = cur.execute(sql, params or [])
    return [d[0] for d in res.description], [list(r) for r in res.fetchall()]


def csv_files(cur: Cur, d: dict[str, Any]) -> list[tuple[str, str, bytes]]:
    """(file name, description, content) for every CSV in the bundle."""
    out: list[tuple[str, str, bytes]] = []

    def add(name: str, desc: str, table: tuple[list[str], list[list[Any]]]) -> None:
        out.append((f"{len(out) + 1:02d}-{name}.csv", desc, to_csv(*table)))

    t = d["overview"]["totals"]
    s = d["settings"]
    summary = [
        ["Project", d["project"]["name"]], ["Customer", d["project"].get("customer") or ""],
        ["Generated", d["generated"].strftime("%Y-%m-%d %H:%M")], ["VEAT version", d["version"]], ["Reference pack", d["refpack"]],
        ["Target vSphere release", s["target_version"]], ["VCF target release", d["readiness"]["release"]["label"]],
        *[[k.replace("_", " ").capitalize(), t.get(k)] for k in (
            "vcenters", "datacenters", "clusters", "hosts", "sockets", "cores", "memory_gib", "vms", "vms_on", "templates",
            "vcpus_on", "vram_on_gib", "vcpu_ratio", "mem_ratio", "datastores", "ds_capacity_tib", "ds_used_tib", "ds_used_pct",
            "snapshots", "snapshot_gib", "licensed_cores")],
        *[[f"Health findings - {k}", d["overview"]["severity"].get(k, 0)] for k in ("critical", "high", "medium", "low", "info")],
        *[[f"VCF 9.1 clusters - {k}", d["overview"]["readiness"]["clusters"].get(k, 0)] for k in ("blocked", "remediate", "review", "ready")],
        *[[f"Network - {k.replace('_', ' ')}", d["network"]["summary"].get(k)] for k in (
            "vlans_in_use", "port_groups", "subnets", "ips", "conflict", "warning", "info")],
    ]
    add("summary", "Headline figures of the estate and of every analysis", (["Item", "Value"], summary))

    finding_cols = """severity, readiness AS vcf_impact, category, title, object_type, object, vcenter, datacenter, cluster, host,
                      detail, value, rule_id"""
    add("health-findings", "Every health finding (issues), worst first",
        _query(cur, f"SELECT {finding_cols} FROM finding_v WHERE list_contains(tracks, 'health') ORDER BY severity_rank, title, object"))
    add("health-findings-by-rule", "Health checks with the number of objects each one flags",
        _pick([r for r in d["health"]["rules"] if r["n"]], [
            ("id", "Rule"), ("title", "Check"), ("category", "Area"), ("default_severity", "Severity"), ("n", "Objects"),
            ("critical", "Critical"), ("high", "High"), ("description", "Why it matters"), ("recommendation", "Recommendation"),
            ("reference", "Reference")]))

    rd = d["readiness"]
    add("vcf91-readiness-clusters", f"VCF 9.1 readiness per cluster ({rd['release']['label']})",
        _pick([{**c, "path_text": " > ".join(c["path"])} for c in rd["clusters"]], [
            ("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("verdict", "Verdict"),
            ("blockers", "Blockers"), ("remediations", "Remediations"), ("reviews", "Reviews"), ("hosts", "Hosts"),
            ("vms_on", "VMs on"), ("esx_versions", "ESXi"), ("cpu_families", "CPU families"), ("path_text", "Upgrade path"),
            ("blocker_titles", "Blocking reasons"), ("remediate_titles", "Remediation reasons"), ("tags", "Roles")]))
    add("vcf91-readiness-hosts", "VCF 9.1 verdict per host", _query(cur, """
        SELECT h.source_vcenter AS vcenter, h.datacenter, h.cluster, h.host, r.verdict, r.blockers, r.remediations, r.reviews,
               h.vendor, h.model, h.cpu_model, h.cpu_status_vcf, h.esx_label AS esxi, h.esx_build, h.nics_10g
        FROM host_x h LEFT JOIN host_readiness r USING (source_id, host) ORDER BY h.datacenter, h.cluster, h.host"""))
    add("vcf91-readiness-findings", "Every VCF 9.1 readiness finding",
        _query(cur, f"SELECT {finding_cols} FROM finding_v WHERE list_contains(tracks, 'vcf') ORDER BY readiness_rank, title, object"))
    add("vcf91-readiness-checks", "VCF 9.1 checks with the objects each one flags",
        _pick(rd["rules"], [("id", "Rule"), ("title", "Check"), ("category", "Area"), ("readiness", "Impact"), ("n", "Findings"),
                            ("clusters", "Clusters"), ("description", "Why it matters"), ("recommendation", "Recommendation"),
                            ("reference", "Reference")]))
    add("vcf91-manual-checklist", "Manual VCF 9.1 prerequisites and their recorded status",
        _pick(rd["checklist"], [("area", "Area"), ("title", "Item"), ("impact", "Impact"), ("status", "Status"), ("note", "Note"),
                                ("why", "Why"), ("verify", "How to verify")]))

    cv = d["converge"]
    add("import-convergence-vcenters", f"VCF 9.1 import and convergence verdict per vCenter ({cv['release']['label']})",
        _pick([{**v, "converge_verdict": v["converge"]["verdict"], "import_verdict": v["import"]["verdict"],
                "converge_fails": v["converge"]["fails"], "import_fails": v["import"]["fails"],
                "mgmt_cluster": (v["mgmt"] or {}).get("cluster"), "mgmt_fit": (v["mgmt"] or {}).get("verdict")} for v in cv["vcenters"]], [
            ("vcenter", "vCenter"), ("label", "Release"), ("build", "Build"), ("hosts", "Hosts"), ("clusters", "Clusters"),
            ("recommended", "Recommended path"), ("reason", "Why"), ("converge_verdict", "Converge"), ("converge_fails", "Converge: fix first"),
            ("import_verdict", "Import"), ("import_fails", "Import: fix first"), ("mgmt_cluster", "Management cluster"),
            ("mgmt_fit", "Management components fit"), ("vc_vm", "vCenter VM"), ("vc_vm_location", "vCenter VM runs on")]))
    add("import-convergence-checks", "Every import / convergence check per vCenter, with the objects concerned",
        (["vCenter", "Area", "Check", "Converge", "Import", "Detail (converge)", "Detail (import)", "Objects", "Count",
          "Remediation", "Reference"],
         [[v["vcenter"], c["area"], c["label"], c["converge"], c["import"], c["detail"], c["detail_import"] or c["detail"],
           c["objects"], c["count"], c["remediation"], c["ref"]] for v in cv["vcenters"] for c in v["checks"]]))
    add("import-convergence-clusters", "Per-cluster facts for import and convergence",
        _pick(cv["clusters"], [("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("hosts", "Hosts"),
                               ("status", "Status"), ("issues", "Fix first"), ("drs", "DRS"), ("shared_ds", "Shared datastores"),
                               ("shared_types", "Shared datastore types"), ("vvols", "vVols datastores"), ("esx", "ESX releases"),
                               ("readiness", "VCF 9.1 readiness"), ("tags", "Roles"), ("mgmt_candidate", "Management cluster candidate")]))
    add("import-convergence-manual-checklist", "Manual prerequisites for import and convergence and their recorded status",
        _pick([{**m, "paths_text": m["paths"]} for m in cv["manual"]], [
            ("area", "Area"), ("title", "Item"), ("paths_text", "Applies to"), ("impact", "Impact"), ("status", "Status"),
            ("note", "Note"), ("why", "Why"), ("verify", "How to verify")]))

    cp = d["compat"]
    versions = cp["versions"]
    add("compatibility-cpu", f"CPU support per vSphere release (target {cp['target']})",
        (["CPU model", "Family", "Codename", "Hosts", "Cores", "Clusters"] + [f"vSphere {v}" for v in versions] + ["Confidence", "Note"],
         [[c["cpu_model"], c["family"], c["codename"], c["hosts"], c["cores"], c["clusters"]] + [c["status"][v] for v in versions]
          + [c["confidence"], c["note"]] for c in cp["cpus"]]))
    add("compatibility-devices", "I/O device drivers per vSphere release",
        (["Driver", "Kind", "Device family", "Devices", "Hosts", "Clusters"] + [f"vSphere {v}" for v in versions] + ["Confidence", "Note"],
         [[x["driver"], x["kind"], x["family"] or x["models"], x["devices"], x["hosts"], x["clusters"]] + [x["status"][v] for v in versions]
          + [x["confidence"], x["note"]] for x in cp["devices"]]))
    add("compatibility-guest-os", "Guest operating systems per vSphere release",
        (["Guest OS", "VMs", "Powered on", "Family", "Vendor end of support"] + [f"vSphere {v}" for v in versions],
         [[g["os"], g["vms"], g["vms_on"], g["family"], g["vendor_eol"]] + [g["status"][v] for v in versions] for g in cp["guests"]]))
    add("compatibility-esxi-upgrade-paths", f"ESXi releases in use and their path to vSphere {cp['target']}",
        _pick(cp["esx"], [("label", "ESXi"), ("version", "Version"), ("hosts", "Hosts"), ("vms", "VMs"), ("eogs", "End of general support"),
                          ("path", "Path to target"), ("clusters", "Clusters")]))
    hv = cp.get("hcl") or {}
    lists = {x["category"]: x for x in hv.get("lists", []) if x.get("loaded")}
    label = {"listed": "Listed", "confirm": "Listed, confirm with vendor", "not_listed": "Not listed", "no_match": "No HCL Match"}

    def st(v: Any) -> Any:
        return label.get(v, v)
    if "server" in lists:
        add("hcl-servers", f"Servers against the uploaded Compatibility Guide list ({lists['server']['file_name']})",
            (["Vendor", "Model", "CPU", "CPU series", "Hosts", "Clusters", "HCL partner", "HCL model", "Listed for", "Note",
              f"vSphere {cp['target']}", "VCF 9.1", "Detail"],
             [[x["vendor"], x["model"], x["cpu_model"], x["cpu_series"], x["hosts"], x["clusters"], x["hcl_partner"], x["hcl_model"],
               x["releases"], x["note"], st(x["status"]), st(x["status_vcf"]), x["detail"]] for x in hv["servers"]]))
    if "cpu" in lists or "server" in lists:
        add("hcl-cpus", "CPUs against the uploaded Compatibility Guide lists",
            (["CPU model", "CPU series", "Decided by", "Listed for", "Hosts", "Clusters", f"vSphere {cp['target']}", "VCF 9.1"],
             [[x["cpu_model"], x["cpu_series"], {"server": "Systems / Servers", "cpu": "CPU Series"}.get(x["basis"], ""), x["releases"],
               x["hosts"], x["clusters"], st(x["status"]), st(x["status_vcf"])] for x in hv["cpus"]]))
    if "io" in lists:
        add("hcl-io-devices", f"Host adapters against the uploaded Compatibility Guide list ({lists['io']['file_name']})",
            (["Kind", "Model", "Vendor", "PCI IDs", "Drivers", "Devices", "Hosts", "Clusters", "HCL brand", "HCL model", "HCL type",
              "Matched by", "Candidates", "Restricted", "Listed for", f"vSphere {cp['target']}", "VCF 9.1"],
             [[x["kind"], x["model"], x["vendor"], x["pci_ids"], x["drivers"], x["devices"], x["hosts"], x["clusters"], x["hcl_brand"],
               x["hcl_model"], x["hcl_type"], x["match"], x["candidates"], x["restricted"], x["releases"], st(x["status"]),
               st(x["status_vcf"])] for x in hv["devices"]]))
    if "gpu" in lists and hv.get("host_gpus"):
        add("hcl-host-gpus", f"Host GPUs against the uploaded Compatibility Guide list ({lists['gpu']['file_name']})",
            (["GPU model", "Vendor", "PCI IDs", "GPUs", "Hosts", "Clusters", "Used as", "HCL model", "Matched by", "Listed for",
              f"vSphere {cp['target']}", "VCF 9.1"],
             [[x["model"], x["vendor"], x["pci_ids"], x["gpus"], x["hosts"], x["clusters"], x["modes"], x["hcl_model"], x["match"],
               x["releases"], st(x["status"]), st(x["status_vcf"])] for x in hv["host_gpus"]]))
    if "gpu" in lists and hv.get("gpus"):
        add("hcl-gpus", f"vGPU profiles of VM classes against the uploaded Compatibility Guide list ({lists['gpu']['file_name']})",
            (["vGPU profile", "GPU", "VM classes", "Supervisors", "HCL model", "Listed for", f"vSphere {cp['target']}", "VCF 9.1"],
             [[x["profile"], x["gpu"], x["vm_classes"], ", ".join(x["supervisors"]), x["hcl_model"], x["releases"],
               st(x["status"]), st(x["status_vcf"])] for x in hv["gpus"]]))
    add("compatibility-findings", "Every hardware and software compatibility finding for the target release",
        _query(cur, f"SELECT {finding_cols} FROM finding_v WHERE list_contains(tracks, 'compat') ORDER BY severity_rank, title, object"))

    ca = d["capacity"]
    add("capacity-clusters", "Cluster allocation, utilisation, failure tolerance and headroom",
        _pick(ca["clusters"], [("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("tags", "Roles"),
                               ("hosts", "Hosts"), ("cores", "Cores"), ("memory_gib", "Memory GiB"), ("vms_on", "VMs on"),
                               ("vcpus_on", "vCPU"), ("vram_on_gib", "vRAM GiB"), ("vcpu_ratio", "vCPU:pCore"), ("mem_ratio", "vRAM:RAM"),
                               ("cpu_used_pct", "CPU used %"), ("mem_used_pct", "Memory used %"), ("n1_cpu_pct", "CPU after host loss %"),
                               ("n1_mem_pct", "Memory after host loss %"), ("vcpu_headroom", "vCPU headroom"),
                               ("vram_headroom_gib", "vRAM headroom GiB"), ("vm_slots", "Additional average VMs"),
                               ("constraint", "Limited by"), ("ds_used_pct", "Storage used %"), ("ha_enabled", "HA"), ("drs_enabled", "DRS")]))
    add("capacity-hosts", "Host utilisation", _pick(ca["hosts"], [
        ("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("host", "Host"), ("cores", "Cores"),
        ("memory_gib", "Memory GiB"), ("cpu_usage_pct", "CPU used %"), ("memory_usage_pct", "Memory used %"), ("vms_on", "VMs on"),
        ("vcpus_on", "vCPU"), ("vcpu_ratio", "vCPU:pCore"), ("mem_ratio", "vRAM:RAM"), ("ballooned_gib", "Ballooned GiB"),
        ("swapped_gib", "Swapped GiB"), ("maintenance_mode", "Maintenance")]))
    add("capacity-datastores", "Datastore capacity and use", _pick(ca["datastores"], [
        ("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("name", "Datastore"), ("type", "Type"), ("clusters", "Clusters"),
        ("capacity_gib", "Capacity GiB"), ("free_gib", "Free GiB"), ("used_pct", "Used %"), ("provisioned_gib", "Provisioned GiB"),
        ("prov_ratio", "Over-provisioning"), ("vms_total", "VMs"), ("num_hosts", "Hosts"), ("is_local", "Local"), ("accessible", "Accessible")]))
    rs = d["rightsizing"]
    add("rightsizing-oversized-vms", "Oversized VMs and what right-sizing would reclaim", _pick(rs["oversized"], [
        ("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("vm", "VM"), ("os_family", "OS"), ("cpus", "vCPU"),
        ("memory_gib", "Memory GiB"), ("cpu_usage_pct", "CPU used %"), ("mem_active_pct", "Memory active %"),
        ("suggested_vcpu", "Suggested vCPU"), ("suggested_mem_gib", "Suggested GiB"), ("reclaim_vcpu", "Reclaim vCPU"),
        ("reclaim_mem_gib", "Reclaim GiB")]))
    add("rightsizing-undersized-vms", "VMs short of CPU or memory", _pick(rs["undersized"], [
        ("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("vm", "VM"), ("cpus", "vCPU"),
        ("memory_gib", "Memory GiB"), ("cpu_usage_pct", "CPU used %"), ("mem_active_pct", "Memory active %"),
        ("ballooned_gib", "Ballooned GiB"), ("swapped_gib", "Swapped GiB"), ("reason", "Reason")]))
    add("licensing", "VCF core licensing estimate per cluster (16-core minimum per CPU)", _pick(d["licensing"]["clusters"], [
        ("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("hosts", "Hosts"), ("sockets", "Sockets"),
        ("cores", "Physical cores"), ("licensed_cores", "Licensed cores"), ("eligible_cores", "Cores on VCF-eligible CPUs"),
        ("hosts_below_min", "Hosts below 16 cores per CPU"), ("current_licenses", "Current licenses")]))

    add("cluster-roles", "Cluster roles (management, workload compute, workload edge) and suggestions",
        _pick(d["roles"], [("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("tags", "Roles"),
                           ("suggested", "Suggested"), ("reason", "Why suggested"), ("hosts", "Hosts"), ("cores", "Cores"),
                           ("memory_gib", "Memory GiB"), ("vms_on", "VMs on"), ("verdict", "VCF 9.1 readiness")]))
    req_rows = []
    for m in d["models"]:
        r = d["sizing"][m["id"]]["requirement"]
        for c in r["components"]:
            req_rows.append([m["label"], c["name"], c["deployment"], c["vms"], None, None, None, "included in the model total", r["source"]])
        req_rows.append([m["label"], f"{m['label']} model total (Broadcom)", "first instance", r["base"]["vms"], r["base"]["vcpu"],
                         r["base"]["ram_gb"], r["base"]["disk_gb"], "verified", r["source"]])
        for e in r["extras"]:
            req_rows.append([m["label"], e["name"], e["deployment"], e["vms"], e["vcpu"], e["ram_gb"], e["disk_gb"], e.get("confidence"), e.get("source")])
        req_rows.append([m["label"], "Total", "", r["total"]["vms"], r["total"]["vcpu"], r["total"]["ram_gb"], r["total"]["disk_gb"], "", ""])
    add("sizing-vcf91-management-requirement", "VCF 9.1 management components per deployment model (with the Supervisor control plane)",
        (["Model", "Component", "Deployment", "VMs", "vCPU", "Memory GB", "Disk GB", "Basis", "Source"], req_rows))
    fit_rows = []
    for m in d["models"]:
        res = d["sizing"][m["id"]]
        for c in res["clusters"]:
            fit_rows.append([m["label"], c["vcenter"], c["datacenter"], c["cluster"], c["hosts"], c["readiness"],
                             c["alongside"]["verdict"], c["alongside"]["limits"], c["alongside"]["warnings"], c["alongside"]["cpu_headroom"],
                             c["alongside"]["mem_headroom_gb"], c["dedicated"]["verdict"], c["dedicated"]["limits"], c["detected_mgmt"]])
    add("sizing-vcf91-management-fit", "Every model on every cluster tagged Management (empty when none is tagged)",
        (["Model", "vCenter", "Datacenter", "Cluster", "Hosts", "VCF 9.1 readiness", "Alongside today's VMs", "Alongside: limited by",
          "Alongside: warnings", "Alongside: vCPU left", "Alongside: memory GB left", "Dedicated", "Dedicated: limited by",
          "VMware management VMs"], fit_rows))
    add("vmware-components", "VMware appliances recognised among the VMs", _pick(d["components"]["vms"], [
        ("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("vm", "VM"), ("component", "Component"),
        ("group", "Group"), ("confidence", "Confidence"), ("evidence", "Evidence"), ("powerstate", "Power"), ("cpus", "vCPU"),
        ("memory_gb", "Memory GB"), ("used_gb", "Used GB"), ("os", "Guest OS"), ("dns_name", "DNS name")]))

    n = d["network"]
    add("network-vlans", "VLANs in use per datacenter", _pick(n["vlans"], [
        ("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("vlan_id", "VLAN"), ("port_groups", "Port groups"), ("switches", "Switches"),
        ("clusters", "Clusters"), ("vms", "VMs"), ("vms_on", "VMs on"), ("vm_nics", "VM NICs"), ("vmks", "VMkernel adapters"),
        ("ips", "IP addresses"), ("subnets", "Subnets"), ("in_use", "In use")]))
    add("network-port-groups", "Distributed and standard port groups", _pick(n["port_groups"], [
        ("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("switch_type", "Switch type"), ("switch", "Switch"), ("port_group", "Port group"),
        ("cluster", "Cluster (standard)"), ("vlan_label", "VLAN"), ("vlan_type", "VLAN type"), ("vlan_values", "VLAN per host"),
        ("clusters", "Clusters"), ("hosts", "Hosts"), ("vms", "VMs"), ("vm_nics", "VM NICs"), ("vmks", "VMkernel"), ("traffic", "VMkernel traffic"),
        ("ips", "IP addresses"), ("subnets", "Subnets (/24)"), ("promiscuous", "Promiscuous"), ("forged_transmits", "Forged transmits"),
        ("mac_changes", "MAC changes"), ("switch_mtu", "Switch MTU"), ("is_uplink", "Uplink port group")]))
    add("network-ip-ranges", "IP ranges in use (VM subnets inferred at /24, VMkernel subnets exact)", _pick(n["subnets"], [
        ("subnet", "Subnet"), ("kind", "Seen on"), ("scope", "Scope"), ("ips", "Addresses used"), ("usable", "Usable"), ("used_pct", "Used %"),
        ("first", "First"), ("last", "Last"), ("vlans", "VLANs"), ("port_groups", "Port groups"), ("datacenters", "Datacenters"),
        ("clusters", "Clusters"), ("vms", "VMs"), ("hosts", "Hosts"), ("gateways", "Gateways"), ("traffic", "Traffic"), ("mtus", "MTU")]))
    add("network-vmkernel", "VMkernel networks per cluster and port group", _pick(n["vmkernel"]["networks"], [
        ("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("port_group", "Port group"), ("traffic", "Traffic"),
        ("hosts", "Hosts"), ("devices", "Adapters"), ("subnets", "Subnets"), ("range", "Addresses"), ("gateways", "Gateways"),
        ("mtus", "MTU"), ("switch_mtu", "Switch MTU"), ("vlans", "VLAN"), ("dhcp", "DHCP adapters"), ("switch", "Switch")]))
    add("network-conflicts", "Network overlaps and conflicts", _pick(n["conflicts"], [
        ("severity", "Severity"), ("title", "Issue"), ("object", "Object"), ("detail", "Detail"), ("datacenter", "Datacenter"),
        ("cluster", "Cluster"), ("vlans", "VLANs"), ("port_groups", "Port groups"), ("kind", "Check")]))

    if d["vcd"]:
        v = d["vcd"]
        add("vcd-tenants", "VMware Cloud Director tenants", _pick(v["tenants"], [
            ("tenant", "Tenant"), ("orgs", "Organisations"), ("vdcs", "Org VDCs"), ("vdc_names", "Org VDC names"), ("vapps", "vApps"),
            ("vms", "VMs"), ("vms_on", "VMs on"), ("vcpu_on", "vCPU on"), ("vram_on_gb", "vRAM on GB"), ("used_gb", "Used GB"),
            ("networks", "Networks"), ("ips", "IP addresses"), ("clusters", "Clusters"), ("vms_blocked", "VMs on blocked clusters")]))
        add("vcd-org-vdcs", "VCD Org VDCs with the allocation model inferred from their resource pools", _pick(v["vdcs"], [
            ("tenant", "Tenant"), ("org", "Organisation"), ("vdc", "Org VDC"), ("allocation_model", "Allocation model"),
            ("cpu_limit_ghz", "CPU limit GHz"), ("cpu_unlimited", "CPU unlimited"), ("cpu_reservation_ghz", "CPU reserved GHz"),
            ("mem_limit_gb", "Memory limit GB"), ("mem_unlimited", "Memory unlimited"), ("mem_reservation_gb", "Memory reserved GB"),
            ("vapps", "vApps"), ("vms", "VMs"), ("vms_on", "VMs on"), ("vcpu_on", "vCPU on"), ("vram_on_gb", "vRAM on GB"),
            ("used_gb", "Used GB"), ("clusters", "Clusters"), ("vdc_uuid", "Org VDC UUID"), ("pvdc_uuid", "Provider VDC pool UUID")]))
        add("vcd-vms", "VCD-managed VMs with their tenant, Org VDC and vApp", _pick(vcd.vms(cur, d["settings"]), [
            ("tenant", "Tenant"), ("org", "Organisation"), ("vdc", "Org VDC"), ("vapp", "vApp"), ("vm", "VM (vCenter)"),
            ("vcd_name", "VM (VCD)"), ("powerstate", "Power"), ("cpus", "vCPU"), ("memory_gb", "Memory GB"), ("used_gb", "Used GB"),
            ("os", "Guest OS"), ("networks", "Networks"), ("ips", "IP addresses"), ("cluster", "Cluster"), ("host", "Host"),
            ("readiness", "VCF 9.1 readiness")]))

    cd = d.get("cloud")
    if cd:
        add_cloud(add, cur, d)
    if d.get("vcfops"):
        add_vcfops(add, d)

    sv = d["supervisors"]
    if sv.get("present"):
        add("supervisors", "vSphere Supervisors (VEAT Collector): status, Kubernetes version, networking, load balancer, size and usage",
            _pick([{**x, "in_window_text": "" if x["in_window"] is None else "yes" if x["in_window"] else "no"} for x in sv["supervisors"]], [
                ("vcenter", "vCenter"), ("supervisor", "Supervisor"), ("clusters", "Clusters"), ("zones", "Zones"), ("config_status", "Config status"),
                ("k8s_status", "Kubernetes status"), ("k8s_label", "Kubernetes"), ("in_window_text", f"In the {sv['window']['release'] if sv['window'] else 'target'} window"),
                ("available", "Updates offered"), ("size", "Size"), ("networking", "Networking"), ("lb", "Load balancer"),
                ("load_balancers", "Load balancers (detail)"), ("namespaces", "Namespaces"), ("services", "Supervisor Services"),
                ("cpu_pct", "CPU used %"), ("mem_pct", "Memory used %"), ("storage_pct", "Storage used %"), ("api_endpoint", "API endpoint"),
                ("service_cidr", "Service CIDR"), ("pod_cidrs", "Pod CIDRs"), ("ingress_cidrs", "Ingress CIDRs"), ("egress_cidrs", "Egress CIDRs"),
                ("nsx_project", "NSX project"), ("vpc_profile", "VPC connectivity profile"), ("default_private_cidrs", "Default private CIDRs"),
                ("messages", "Messages")]))
        add("supervisor-workload-networks", "Supervisor workload networks", _pick(sv["networks"], [
            ("vcenter", "vCenter"), ("supervisor", "Supervisor"), ("network", "Network"), ("is_primary", "Primary"),
            ("network_provider", "Provider"), ("port_group", "Port group"), ("ip_mode", "IP mode"), ("address_ranges", "Address ranges"),
            ("subnet_mask", "Subnet mask"), ("gateway", "Gateway"), ("ns_cidrs", "Namespace network CIDRs"), ("ingress_cidrs", "Ingress CIDRs"),
            ("egress_cidrs", "Egress CIDRs"), ("namespaces", "Namespaces")]))
        add("supervisor-services", "Supervisor Services per Supervisor", _pick(sv["services"], [
            ("vcenter", "vCenter"), ("service", "Service"), ("service_id", "Service ID"), ("state", "State"), ("supervisor", "Supervisor"),
            ("installed_version", "Installed"), ("desired_version", "Desired"), ("pending", "Upgrade pending"), ("config_status", "Config status"),
            ("versions", "Registered versions")]))
        add("vsphere-namespaces", "vSphere Namespaces with their limits and usage", _pick(sv["namespaces"], [
            ("vcenter", "vCenter"), ("supervisor", "Supervisor"), ("namespace", "Namespace"), ("config_status", "Config status"),
            ("cpu_used_mhz", "CPU used MHz"), ("cpu_limit_mhz", "CPU limit MHz"), ("mem_used_mib", "Memory used MiB"),
            ("mem_limit_mib", "Memory limit MiB"), ("storage_used_mib", "Storage used MiB"), ("storage_limit_mib", "Storage limit MiB"),
            ("no_limits", "Without limit"), ("storage_policies", "Storage policies"), ("vm_classes", "VM classes"), ("zones", "Zones"),
            ("network_provider", "Networking"), ("networks", "Networks"), ("vpc", "VPC"), ("vpc_private_cidrs", "VPC private CIDRs"),
            ("self_service", "Self-service"), ("access", "Access"), ("messages", "Messages")]))
        add("vm-classes", "VM classes", _pick(sv["vm_classes"], [
            ("vcenter", "vCenter"), ("vm_class", "VM class"), ("vcpus", "vCPU"), ("memory_mib", "Memory MiB"),
            ("cpu_reservation_pct", "CPU reservation %"), ("mem_reservation_pct", "Memory reservation %"), ("vgpu_profiles", "vGPU profiles"),
            ("dpio_devices", "DirectPath I/O devices"), ("namespaces", "Namespaces"), ("vms", "VMs"), ("config_status", "Status")]))
        add("vsphere-zones", "vSphere Zones", _pick(sv["zones"], [
            ("vcenter", "vCenter"), ("zone", "Zone"), ("clusters", "Clusters"), ("supervisors", "Supervisors"), ("namespaces", "Namespaces"),
            ("description", "Description")]))
        add("nsx-projects", "NSX projects vCenter shows", _pick(sv["projects"], [
            ("vcenter", "vCenter"), ("project", "Project"), ("is_default", "Default"), ("nsx_path", "NSX path"), ("gateways", "Gateways"),
            ("edge_clusters", "Edge clusters"), ("external_ip_blocks", "External IP blocks"), ("vpc_profiles", "VPC connectivity profiles"),
            ("vpcs", "VPCs")]))
        add("nsx-vpcs", "NSX VPCs and their subnets", _pick(sv["vpcs"], [
            ("vcenter", "vCenter"), ("project", "Project"), ("vpc", "VPC"), ("vpc_profile", "VPC connectivity profile"),
            ("private_cidrs", "Private CIDRs"), ("subnets", "Subnets"), ("namespaces", "Namespaces"), ("nsx_path", "NSX path")]))
        add("nsx-vpc-connectivity-profiles", "VPC connectivity profiles", _pick(sv["profiles"], [
            ("vcenter", "vCenter"), ("project", "Project"), ("profile", "Profile"), ("is_default", "Default"), ("network_stack", "Network stack"),
            ("transit_gateway", "Transit gateway"), ("external_ip_blocks", "External IP blocks"), ("private_tgw_ip_blocks", "Private TGW IP blocks")]))
        add("nsx-ip-blocks", "NSX IP blocks and their usage", _pick(sv["ip_blocks"], [
            ("vcenter", "vCenter"), ("project", "Project"), ("ip_block", "IP block"), ("kind", "Kind"), ("cidrs", "CIDRs"), ("ranges", "Ranges"),
            ("used_ips", "Used"), ("available_ips", "Available"), ("used_pct", "Used %"), ("available_ranges", "Available ranges"),
            ("vpc_profiles", "VPC connectivity profiles")]))

    gp = d["gpus"]
    if gp["hosts"] or gp["vms"]:
        label2 = {"listed": "Listed", "not_listed": "Not listed", "no_match": "No HCL Match"}
        add("gpus-hosts", "Physical GPUs of the hosts (VEAT Collector 1.6+): model, PCI IDs, mode, VMs and Compatibility Guide status",
            _pick([{**x, "hcl": label2.get(x["hcl_status"], x["hcl_status"]), "hcl_vcf": label2.get(x["hcl_status_vcf"], x["hcl_status_vcf"])}
                   for x in gp["hosts"]], [
                ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("host", "Host"), ("pci", "PCI address"), ("model", "Model"),
                ("vendor", "Vendor"), ("pci_ids", "PCI IDs"), ("mode", "Used as"), ("graphics_type", "Graphics type"),
                ("configured_type", "Configured type"), ("memory_mib", "Memory MiB"), ("pt_enabled", "Passthrough enabled"),
                ("pt_active", "Passthrough active"), ("sriov_vfs", "SR-IOV VFs"), ("num_vms", "VMs"), ("vms", "VM names"),
                ("assignment_policy", "Assignment policy"), ("host_vgpu_profiles", "Host vGPU profiles"),
                ("hcl_model", "HCL model"), ("hcl_releases", "HCL releases"), ("hcl", f"HCL vSphere {cp['target']}"), ("hcl_vcf", "HCL VCF 9.1")]))
        add("gpus-vms", "GPU devices of the VMs: vGPU, DirectPath I/O, Dynamic DirectPath I/O and shared graphics (vSGA)",
            _pick(gp["vms"], [
                ("vm", "VM"), ("powerstate", "Power"), ("cluster", "Cluster"), ("host", "Host"), ("device", "Device"), ("gpu_type", "Type"),
                ("vgpu_profile", "vGPU profile"), ("model", "GPU model"), ("vendor", "Vendor"), ("vid", "VID"), ("did", "DID"),
                ("pci", "Host PCI address"), ("custom_label", "Custom label"), ("vmotion_supported", "vMotion supported"),
                ("renderer_3d", "3D renderer"), ("graphics_memory_mib", "Graphics memory MiB"), ("os", "Guest OS")]))
    mt = d["memtier"]
    vlab = {"ready": "Ready", "active": "Active", "review": "Review", "partial": "Partly ready", "not_ready": "Not ready", "listed": "Listed", "not_listed": "Not listed", "no_match": "No HCL Match"}
    add("memory-tiering-clusters", f"NVMe Memory Tiering per cluster (VCF {mt['release']}, DRAM : NVMe {mt['ratio_pct']}%): verdict, memory and gain",
        _pick([{**c, "verdict_label": vlab.get(c["verdict"], c["verdict"]), "points": "; ".join(i["text"] for i in c["issues"] + c["notes"])}
               for c in mt["clusters"]], [
            ("vcenter", "vCenter"), ("datacenter", "Datacenter"), ("cluster", "Cluster"), ("verdict_label", "Verdict"), ("hosts", "Hosts"),
            ("ready", "Ready"), ("active", "Already tiering"), ("review", "Review"), ("not_ready", "Not ready"), ("dram_gib", "DRAM GiB"),
            ("tier_gib", "NVMe tier GiB"), ("logical_gib", "Memory with tiering GiB"), ("active_pct", "Active memory % of DRAM"),
            ("vram_gib", "vRAM running GiB"), ("supported_vram_gib", "vRAM it can run GiB"), ("today_vram_gib", "vRAM without tiering GiB"),
            ("gain_gib", "Gain GiB"), ("limited_by", "Limited by"), ("dram_only_vms", "VMs kept in DRAM"), ("dram_only_gib", "Their memory GiB"),
            ("points", "What to address")]))
    add("memory-tiering-hosts", "NVMe Memory Tiering per host: the device for the tier and every check",
        _pick([{**h, "verdict_label": vlab.get(h["verdict"], h["verdict"]), "dev_model": (h["device"] or {}).get("model"),
                 "dev_size": (h["device"] or {}).get("capacity_gib"), "dev_use": (h["device"] or {}).get("use_label"),
                 "dev_class": vlab.get((h["device"] or {}).get("mt_status") or "", ""), "points": "; ".join(c["text"] for c in h["checks"])}
               for h in mt["hosts"]], [
            ("cluster", "Cluster"), ("host", "Host"), ("verdict_label", "Verdict"), ("dram_gib", "DRAM GiB"), ("dev_model", "NVMe device"),
            ("dev_size", "Size GiB"), ("dev_use", "In use by"), ("dev_class", "Memory Tiering list"), ("tier_gib", "Tier GiB"),
            ("active_pct", "Active memory %"), ("nvme", "NVMe devices"), ("nvme_usable", "Usable"), ("esx_label", "ESX today"),
            ("points", "Checks")]))
    if mt["devices"]:
        add("memory-tiering-nvme-devices", "NVMe devices of the hosts: size, use and the Memory Tiering / vSAN SSD lists",
            _pick([{**x, "mt": vlab.get(x["mt_status"] or "", ""), "ssd": vlab.get(x["ssd_status"] or "", "")} for x in mt["devices"]], [
                ("cluster", "Cluster"), ("host", "Host"), ("device", "Device"), ("model", "Model"), ("capacity_gib", "Size GiB"),
                ("use_label", "In use by"), ("used_by", "Partitions used by"), ("datastores", "Datastores"), ("vsan", "vSAN"),
                ("transport", "Transport"), ("adapter", "Adapter"), ("driver", "Driver"), ("mt", "Memory Tiering list"),
                ("mt_model", "Memory Tiering entry"), ("ssd", "vSAN SSD list"), ("ssd_model", "vSAN SSD entry"), ("data_source", "From")]))
    if mt["dram_only"]:
        add("memory-tiering-dram-vms", "Running VMs Memory Tiering keeps in DRAM, and why",
            _pick([{**v, "why": ", ".join(v["reasons"])} for v in mt["dram_only"]], [
                ("cluster", "Cluster"), ("host", "Host"), ("vm", "VM"), ("cpus", "vCPUs"), ("memory_gib", "Memory GiB"), ("why", "Why")]))
    nic_e = grid.ENTITIES["pnics"]
    add("inventory-physical-nics", "Physical NICs: model, vendor, PCI IDs, driver, speed and Compatibility Guide status", (
        [c.label for c in nic_e.columns],
        [list(r) for r in cur.execute(f'SELECT {", ".join(chr(34) + c.key + chr(34) for c in nic_e.columns)} FROM host_nic_x '
                                      'ORDER BY cluster, host, device').fetchall()]))

    for entity, desc in (("hosts", "Host inventory"), ("vms", "Virtual machine inventory")):
        e = grid.ENTITIES[entity]
        add(f"inventory-{entity}", desc, (
            [c.label + (" (MiB)" if c.fmt == "mib" else " (%)" if c.fmt == "pct" else " (MHz)" if c.fmt == "mhz" else "") for c in e.columns],
            [list(r) for r in cur.execute(f'SELECT {", ".join(chr(34) + c.key + chr(34) for c in e.columns)} FROM "{e.table}"').fetchall()]))
    return out


def add_vcfops(add: Any, d: dict[str, Any]) -> None:
    """The VCF Operations CSVs."""
    vo = d["vcfops"]
    target = d["settings"].get("vcf_release", "")
    add("vcf-instances", "VCF instances (VCF Operations): release, health, SDDC Lifecycle, management vCenter, backups, components behind the target",
        _pick(vo["instances"], [
            ("instance", "Instance"), ("release", "VCF release"), ("sddc_manager", "SDDC Manager"), ("health", "Health"),
            ("is_primary", "Primary"), ("status", "Lifecycle status"), ("sddc_lcm", "SDDC Lifecycle"),
            ("mgmt_vcenter", "Management vCenter"), ("domains", "Domains"), ("domains_configured", "Configured"),
            ("domains_linked", "With a vCenter export"), ("components", "Components"), ("components_behind", f"Behind VCF {target}"),
            ("hosts_behind", f"ESX hosts behind VCF {target}"), ("adapter_problems", "Adapters reporting a problem"),
            ("full_backup", "Full backup"), ("incremental_backup", "Incremental backup"), ("integration", "VCF integration"),
            ("last_collected", "Last collected"), ("clusters", "Clusters (vCenter exports)"), ("hosts_vc", "Hosts (vCenter exports)"),
            ("clusters_ops", "Clusters (VCF Operations)"), ("esx_ops", "ESX hosts (VCF Operations)")]))
    add("vcf-domains", "Management and workload domains with their versions, hosts, vCenter export, certificates and passwords",
        _pick(vo["domains"], [
            ("instance", "Instance"), ("label", "Domain"), ("type", "Type"), ("vcenter", "vCenter"), ("vcenter_version", "vCenter version"),
            ("nsx", "NSX Manager"), ("nsx_version", "NSX version"), ("principal_storage", "Principal storage"),
            ("state", "State in VCF Operations"), ("health", "Health"), ("clusters_ops", "Clusters (VCF Operations)"),
            ("esx_ops", "ESX hosts (VCF Operations)"), ("esx_versions_ops", "ESX versions"), ("hosts_behind", f"ESX hosts behind VCF {target}"),
            ("vc_export", "vCenter export"), ("clusters", "Clusters (vCenter export)"), ("hosts_vc", "Hosts (vCenter export)"), ("vms", "VMs"),
            ("certificates", "Certificates"), ("certs_bad", "Certificates expired or expiring"), ("passwords", "Password accounts"),
            ("pw_bad", "Passwords expired or expiring"), ("domain_id", "Domain ID")]))
    add("vcf-components", f"Fleet and instance components and appliances with their version, health and the VCF {target} bill of materials",
        _pick([{**c, "behind_text": "yes" if c["behind"] else "no" if c["behind"] is False else ""} for c in vo["components"]], [
            ("owner", "Fleet / instance"), ("domain", "Domain"), ("component", "Component"), ("version", "Version"),
            ("bom_version", f"VCF {target} version"), ("behind_text", "Behind"), ("health", "Health"), ("status", "Status"),
            ("deployment", "Deployment"), ("size", "Size"), ("fqdn", "FQDN"), ("nodes", "Nodes"), ("runtime", "VCF Services Runtime"),
            ("import_status", "Import status"), ("cert_days", "Certificate days left"), ("source", "Source")]))
    if vo.get("hosts"):
        add("vcf-esx-hosts", f"ESX hosts of the VCF domains as VCF Operations reports them, with their version against VCF {target}",
            _pick([{**h, "behind_text": "yes" if h["behind"] else "no" if h["behind"] is False else ""} for h in vo["hosts"]], [
                ("instance", "Instance"), ("domain", "Domain"), ("cluster", "Cluster"), ("fqdn", "ESX host"), ("version", "Version"),
                ("bom_version", f"VCF {target} version"), ("behind_text", "Behind"), ("status", "State"), ("health", "Health")]))
    add("vcf-management-services", "Management services on the VCF Services Runtime and the endpoints registered in VCF Operations",
        _pick(vo["services"], [
            ("scope", "Scope"), ("instance", "Instance"), ("service", "Service"), ("version", "Version"), ("health", "Health"),
            ("collection_status", "Collection status"), ("status", "Status"), ("fqdn", "FQDN"), ("runtime", "VCF Services Runtime"),
            ("cluster_type", "Cluster type"), ("parts", "Parts"), ("registered", "Registered in VCF Operations"), ("endpoint", "Endpoint"),
            ("cert_days", "Certificate days left"), ("source", "Source")]))
    if vo.get("adapters"):
        add("vcf-adapters", "Adapter instances in VCF Operations: what they collect from and whether they collect",
            _pick(vo["adapters"], [
                ("adapter_type", "Adapter type"), ("name", "Name"), ("target", "Target"), ("instance", "Instance"), ("collector", "Collector"),
                ("last_collected", "Last collected"), ("minutes", "Minutes since collection"), ("resources", "Resources collected"),
                ("metrics", "Metrics collected"), ("message", "Message")]))
    add("vcf-certificates", "Fleet-managed certificates with their expiry state, soonest first",
        _pick(vo["certificates"], [
            ("expiry_state", "Expiry state"), ("days", "Days to expire"), ("appliance", "Appliance"), ("appliance_fqdn", "Appliance FQDN"),
            ("instance", "Instance"), ("domain", "Domain"), ("issued_to_cn", "Issued to (CN)"), ("issued_by", "Issued by"), ("ca_type", "CA type"),
            ("expires", "Expires"), ("auto_renew", "Auto renew"), ("auto_renew_failure", "Auto renew failure")]))
    add("vcf-passwords", "Fleet-managed password accounts with their expiry state (no passwords), soonest first",
        _pick(vo["passwords"], [
            ("expiry_state", "Expiry state"), ("days", "Days to expire"), ("appliance", "Appliance"), ("appliance_fqdn", "Appliance FQDN"),
            ("user", "User"), ("instance", "Instance"), ("domain", "Domain"), ("account_type", "Account type"), ("status", "Status"),
            ("last_changed", "Last changed"), ("age_days", "Age (days)"), ("expires", "Expires")]))
    add("vcf-operations-findings", "VCF Operations findings: certificates, passwords, components, backups, versions",
        _pick(vo["checks"], [
            ("severity", "Severity"), ("title", "Check"), ("instance", "Instance"), ("object", "Object"), ("detail", "Detail"),
            ("recommendation", "What to do"), ("reference", "Reference"), ("rule_id", "Rule")]))


def add_cloud(add: Any, cur: Cur, d: dict[str, Any]) -> None:
    """The Cloud Director and VCF Automation CSVs."""
    cd, tg = d["cloud"], d["cloud_targets"]
    by = {(t["source_id"], t["org"]["name"]): t for t in tg}
    add("cloud-director-organizations", "VMware Cloud Director organizations (VEAT Collector) with their VCF Automation migration verdict and design",
        _pick([{**o, "idp": ", ".join(o["idps"]), "pvdc_list": ", ".join(o["pvdcs"]),
                "tgw": (by.get((o["source_id"], o["name"])) or {}).get("vcfa", {}).get("design", {}).get("tgw"),
                "conn": (by.get((o["source_id"], o["name"])) or {}).get("vcfa", {}).get("design", {}).get("connectivity_label"),
                "ns": len((by.get((o["source_id"], o["name"])) or {}).get("vcfa", {}).get("namespaces", []))} for o in cd["orgs"]], [
            ("name", "Organization"), ("display_name", "Display name"), ("vdcs", "Org VDCs"), ("pvdc_list", "Provider VDCs"),
            ("vapps", "vApps"), ("vms", "VMs"), ("vms_on", "VMs on"), ("vcpu_on", "vCPU on"), ("mem_on_mib", "Memory on MiB"),
            ("edges", "Edge gateways"), ("networks", "Networks"), ("routed_nets", "Routed"), ("isolated_nets", "Isolated"),
            ("imported_nets", "Imported"), ("nat_rules", "NAT rules"), ("fw_rules", "Firewall rules"), ("ipsec_tunnels", "IPsec tunnels"),
            ("lb_services", "LB services"), ("dfw_rules", "DFW rules"), ("idp", "Identity"), ("verdict", "VCF Automation migration"),
            ("blockers", "Blockers"), ("remediations", "Remediate"), ("reviews", "Review"), ("tgw", "Transit gateway"),
            ("conn", "Connectivity design"), ("ns", "vSphere Namespaces")]))
    add("cloud-director-org-vdcs", "Org VDCs with allocation, use and their VCF Automation region quota",
        _query(cur, """SELECT org AS "Organization", name AS "Org VDC", allocation_model AS "Allocation model", pvdc AS "Provider VDC",
                              enabled AS "Enabled", vdc_group AS "VDC group", cpu_limit_mhz AS "CPU limit MHz", cpu_reserved_mhz AS "CPU reserved MHz",
                              cpu_used_mhz AS "CPU used MHz", mem_limit_mib AS "Memory limit MiB", mem_reserved_mib AS "Memory reserved MiB",
                              mem_used_mib AS "Memory used MiB", storage_limit_mib AS "Storage limit MiB", storage_used_mib AS "Storage used MiB",
                              vm_count AS "VMs", vms_on AS "VMs on", vapp_count AS "vApps", fast_provisioning AS "Fast provisioning",
                              array_to_string(edges, ', ') AS "Edge gateways", network_count AS "Networks"
                       FROM cd_vdc_x ORDER BY org, name"""))
    add("cloud-director-edge-gateways", "Edge gateways with uplinks and services",
        _query(cur, """SELECT org AS "Organization", name AS "Edge gateway", owner AS "Owner", owner_type AS "Owner type",
                              array_to_string(uplink_list, ', ') AS "Provider gateways", primary_ip AS "Primary IP", edge_cluster AS "Edge cluster",
                              snat_rules AS "SNAT", dnat_rules AS "DNAT", fw_user_rules AS "Firewall user rules", ipsec_tunnels AS "IPsec tunnels",
                              static_routes AS "Static routes", bgp AS "BGP", local_as AS "Local AS", virtual_services AS "LB virtual services",
                              dns_forwarder AS "DNS forwarder", status AS "Status"
                       FROM cd_edge_x ORDER BY org, name"""))
    add("cloud-director-networks", "Org VDC networks with kind, owner, edge gateway and use",
        _query(cur, """SELECT n.org AS "Organization", n.name AS "Network", n.kind AS "Kind", n.owner AS "Owner", n.connected_to AS "Edge gateway",
                              n.gateway_cidr AS "Gateway CIDR", n.ip_ranges AS "IP ranges", n.used_ips AS "Used IPs", u.vms AS "VMs",
                              u.vapps AS "vApps", n.shared AS "Shared", n.backing_type AS "Backing type", n.backing AS "Backing"
                       FROM cd_net_x n LEFT JOIN cd_net_use u USING (net_id) ORDER BY n.org, n.owner, n.name"""))
    add("cloud-director-vms", "Cloud Director VMs with their vCenter VM, cluster and VCF 9.1 readiness",
        _query(cur, """SELECT v.org AS "Organization", v.vdc AS "Org VDC", v.vapp AS "vApp", v.name AS "VM", v.status AS "Status",
                              v.vcpus AS "vCPU", v.memory_mib AS "Memory MiB", v.disk_mib AS "Disk MiB", v.primary_ip AS "IP", v.network AS "Network",
                              v.guest_os AS "Guest OS", v.sizing_policy AS "Sizing policy", v.storage_policy AS "Storage policy",
                              v.vc_vm AS "VM in vCenter", v.vc_cluster AS "Cluster", v.vc_host AS "Host", v.vc_match AS "vCenter match",
                              r.verdict AS "VCF 9.1 readiness"
                       FROM cd_vm_x v LEFT JOIN cluster_readiness r ON r.source_id = v.vc_source AND r.cluster = v.vc_cluster
                       ORDER BY v.org, v.vdc, v.vapp, v.name"""))
    add("vcfa-mapping", "Cloud Director objects and their VCF Automation 9.1 counterparts, per organization",
        _pick([{**m, "org": t["org"]["name"]} for t in tg for m in t["vcfa"]["mapping"]], [
            ("org", "Organization"), ("vcd", "Cloud Director"), ("count", "Count"), ("examples", "In this organization"),
            ("vcfa", "VCF Automation 9.1"), ("target", "Becomes"), ("how_label", "How"), ("note", "Note")]))
    add("vcfa-gaps", "Gaps and workarounds per organization",
        _pick([{**g, "org": t["org"]["name"]} for t in tg for g in t["vcfa"]["gaps"]], [
            ("org", "Organization"), ("title", "Gap"), ("count", "Count"), ("impact", "Impact"), ("workaround", "Workaround")]))
    add("vcfa-namespaces", "vSphere Namespaces (one per vApp) with their region quota and subnets",
        _pick([{**n, "org": t["org"]["name"], "subs": ", ".join(n["subnets"]), "cls": ", ".join(n["vm_classes"])}
               for t in tg for n in t["vcfa"]["namespaces"]], [
            ("org", "Organization"), ("name", "Namespace"), ("vapp", "From vApp"), ("region_quota", "Region quota (Org VDC)"),
            ("region", "Region (Provider VDC)"), ("vms", "VMs"), ("vcpu", "vCPU"), ("memory_gib", "Memory GiB"), ("subs", "Subnets"),
            ("cls", "VM classes")]))
    add("vcfa-subnets", "VPC subnets from the Org VDC networks",
        _pick([{**x, "org": t["org"]["name"]} for t in tg for x in t["vcfa"]["subnets"]], [
            ("org", "Organization"), ("vpc", "VPC"), ("name", "Subnet"), ("from", "From network"), ("cidr", "CIDR"), ("type", "Subnet type"),
            ("how", "How"), ("why", "Why"), ("vms", "VMs")]))
    add("vcfa-transit-gateways", "Transit gateways (one per edge gateway) with model, services and firewall migration",
        _pick([{**x, "org": t["org"]["name"], "conn": ", ".join(x["connections"]), "svc": ", ".join(x["services"]),
                "why": ", ".join(x["reasons"] + x["stateful"])} for t in tg for x in t["vcfa"]["transit_gateways"]], [
            ("org", "Organization"), ("name", "Transit gateway"), ("from", "From edge gateway"), ("model", "Model"), ("conn", "External connections"),
            ("svc", "Services"), ("why", "Edge services in use"), ("firewall", "Firewall migration")]))
    add("vcfa-migration-checks", "VCF Automation migration checks (provider-wide and per organization)",
        _pick(cd["org_checks"], [("readiness", "Impact"), ("title", "Check"), ("org", "Organization"), ("object_type", "Object type"),
                                 ("object", "Object"), ("detail", "Detail"), ("recommendation", "What to do"), ("reference", "Reference")]))


# ---- bundle ----------------------------------------------------------------------------------------------------

def _readme(d: dict[str, Any], files: list[tuple[str, str]]) -> str:
    p = d["project"]
    lines = [
        f"VEAT assessment bundle - {p['name']}",
        "=" * (26 + len(p["name"])),
        "",
        f"Customer:        {p.get('customer') or '-'}",
        f"Prepared by:     {d['settings'].get('report_prepared_by') or '-'}",
        f"Generated:       {d['generated'].strftime('%Y-%m-%d %H:%M')} with VEAT {d['version']}, reference pack {d['refpack']}",
        f"Targets:         vSphere {d['settings']['target_version']}, {d['readiness']['release']['label']}",
        f"Data:            {len(d['sources'])} export(s): "
        + ", ".join(f"{s['vcenter']} ({deck.iso(s['exported_at']) or 'date unknown'})" for s in d["sources"]),
        "",
        "Contents",
        "--------",
    ]
    width = max(len(f) for f, _ in files) + 2
    lines += [f"  {f.ljust(width)}{desc}" for f, desc in files]
    lines += [
        "",
        "Notes",
        "-----",
        "* CSV files are UTF-8 with a byte-order mark and open directly in Excel. Lists inside a cell are separated by '; '.",
        "* Text that starts like a spreadsheet formula (=, +, -, @) is prefixed with an apostrophe.",
        "* Usage figures are the single sample RVTools took at export time; allocation figures do not depend on it.",
        "* 'indicative' reference entries must be confirmed in the Broadcom Compatibility Guide before a design decision.",
        "* VM subnets are inferred at /24 from the addresses VMware Tools reports (RVTools has no VM netmask).",
        "",
    ]
    return "\r\n".join(lines)


def build(cur: Cur, project: dict[str, Any], s: dict[str, Any]) -> tuple[str, bytes]:
    """(file name, ZIP bytes) of the whole reporting bundle."""
    d = collect(cur, project, s)
    stamp = d["generated"].strftime("%Y-%m-%d")
    name = slug(project["name"])
    base = f"veat-{name}-{stamp}"
    csvs = csv_files(cur, d)
    pptx_name = f"{name}-presentation.pptx"
    xlsx_name = f"{name}-workbook.xlsx"
    index = [(pptx_name, "Executive presentation: current state, findings, next steps; appendix with detail tables"),
             (xlsx_name, "Assessment workbook: every analysis on its own formatted sheet"),
             *[(f"csv/{name}", desc) for name, desc, _ in csvs]]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr(f"{base}/README.txt", _readme(d, index))
        z.writestr(f"{base}/{pptx_name}", deck.build(d))
        z.writestr(f"{base}/{xlsx_name}", report.build(cur, project, s))
        for name, _, content in csvs:
            z.writestr(f"{base}/csv/{name}", content)
    return f"{base}.zip", buf.getvalue()


def presentation(cur: Cur, project: dict[str, Any], s: dict[str, Any]) -> tuple[str, bytes]:
    d = collect(cur, project, s)
    return f"{slug(project['name'])}-presentation.pptx", deck.build(d)
