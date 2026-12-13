"""Assessment workbook export (.xlsx)."""

from __future__ import annotations

import io
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any

import duckdb
import xlsxwriter

from . import clouddir, memtier, mgmt, network, queries, refdata, roles, supervisor, vcd, vcfops

_SEV_COLORS = {"critical": "#D03B3B", "high": "#EC835A", "medium": "#FAB219", "low": "#86B6EF", "info": "#C3C2B7",
               "blocker": "#D03B3B", "blocked": "#D03B3B", "remediate": "#EC835A", "review": "#FAB219", "ready": "#0CA30C",
               "discontinued": "#D03B3B", "not_supported": "#D03B3B", "deprecated": "#FAB219", "supported": "#0CA30C",
               "conflict": "#D03B3B", "warning": "#FAB219"}


class _Book:
    def __init__(self) -> None:
        self.buf = io.BytesIO()
        self.wb = xlsxwriter.Workbook(self.buf, {"in_memory": True, "remove_timezone": True,
                                                 "default_date_format": "yyyy-mm-dd"})
        self.h = self.wb.add_format({"bold": True, "bg_color": "#1F2A37", "font_color": "#FFFFFF", "border": 0, "valign": "vcenter"})
        self.title = self.wb.add_format({"bold": True, "font_size": 16})
        self.label = self.wb.add_format({"bold": True, "font_color": "#52514E"})
        self.wrap = self.wb.add_format({"text_wrap": True, "valign": "top"})
        self._badge: dict[str, Any] = {}

    def badge(self, value: str) -> Any:
        if value not in self._badge:
            dark = value in ("medium", "review", "deprecated", "low", "info", "warning")
            self._badge[value] = self.wb.add_format({"bg_color": _SEV_COLORS[value], "bold": True,
                                                     "font_color": "#0B0B0B" if dark else "#FFFFFF"})
        return self._badge[value]

    def table(self, name: str, headers: list[str], data: Iterable[Iterable[Any]], widths: list[int] | None = None) -> None:
        ws = self.wb.add_worksheet(name[:31])
        ws.freeze_panes(1, 0)
        ws.write_row(0, 0, headers, self.h)
        n = 0
        for n, row in enumerate(data, start=1):
            for col, value in enumerate(row):
                if isinstance(value, str) and value in _SEV_COLORS:
                    ws.write_string(n, col, value, self.badge(value))
                elif isinstance(value, (datetime, date)):
                    ws.write_datetime(n, col, value)
                elif isinstance(value, (list, tuple)):
                    ws.write_string(n, col, ", ".join(str(v) for v in value))
                elif value is None:
                    continue
                else:
                    ws.write(n, col, value)
        if n:
            ws.autofilter(0, 0, n, len(headers) - 1)
        for col, header in enumerate(headers):
            ws.set_column(col, col, (widths[col] if widths and col < len(widths) else max(12, min(48, len(header) + 6))))

    def close(self) -> bytes:
        self.wb.close()
        return self.buf.getvalue()


def _pick(items: list[dict], keys: list[str]) -> Iterable[list[Any]]:
    for item in items:
        yield [item.get(k) for k in keys]


def build(cur: duckdb.DuckDBPyConnection, project: dict[str, Any], settings: dict[str, Any]) -> bytes:
    book = _Book()
    ov = queries.overview(cur)
    t = ov["totals"]
    ready = queries.readiness(cur, settings)
    compat = queries.compatibility(cur, settings)
    cap = queries.capacity(cur, settings)
    lic = queries.licensing(cur)
    pack = refdata.load()

    ws = book.wb.add_worksheet("Summary")
    ws.set_column(0, 0, 36)
    ws.set_column(1, 1, 28)
    ws.set_column(2, 2, 60)
    ws.write(0, 0, f"VEAT assessment - {project['name']}", book.title)
    lines: list[tuple[str, Any]] = [
        ("Customer", project.get("customer") or "-"), ("Generated", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("Target vSphere release", settings["target_version"]), ("VCF target release", ready["release"]["label"]),
        ("Reference data pack", pack["version"]), ("", ""),
        ("vCenter Servers", t["vcenters"]), ("Clusters", t["clusters"]), ("Hosts", t["hosts"]),
        ("Physical cores", t["cores"]), ("Physical memory (GiB)", t["memory_gib"]), ("VMs (excluding templates)", t["vms"]),
        ("VMs powered on", t["vms_on"]), ("vCPU allocated (powered on)", t["vcpus_on"]), ("vRAM allocated (GiB)", t["vram_on_gib"]),
        ("vCPU : pCore", t["vcpu_ratio"]), ("vRAM : RAM", t["mem_ratio"]), ("Datastore capacity (TiB)", t["ds_capacity_tib"]),
        ("Datastore used (TiB)", t["ds_used_tib"]), ("VCF licensed cores (16-core minimum per CPU)", lic["totals"]["licensed_cores"]),
        ("", ""),
    ]
    lines += [(f"Health findings - {sev}", ov["severity"].get(sev, 0)) for sev in ("critical", "high", "medium", "low", "info")]
    lines += [("", "")]
    lines += [(f"VCF 9.1 clusters - {v}", ov["readiness"]["clusters"].get(v, 0)) for v in ("blocked", "remediate", "review", "ready")]
    lines += [(f"VCF 9.1 findings - {v}", ov["readiness"]["findings"].get(v, 0)) for v in ("blocker", "remediate", "review")]
    for i, (k, v) in enumerate(lines, start=2):
        ws.write(i, 0, k, book.label)
        if v is not None:
            ws.write(i, 1, v)
    ws.write(len(lines) + 3, 0, "Scope note", book.label)
    ws.write(len(lines) + 3, 2, "Usage figures are the single sample RVTools took at export time. Compatibility entries marked "
             "'indicative' must be confirmed in the Broadcom Compatibility Guide.", book.wrap)

    book.table("VCF 9.1 clusters",
               ["Cluster", "Datacenter", "vCenter", "Verdict", "Blockers", "Remediations", "Reviews", "Hosts", "VMs on", "ESXi",
                "CPU families", "Upgrade path", "Blocking reasons", "Remediation reasons"],
               ([c["cluster"], c["datacenter"], c["vcenter"], c["verdict"], c["blockers"], c["remediations"], c["reviews"],
                 c["hosts"], c["vms_on"], c["esx_versions"], c["cpu_families"], " → ".join(c["path"]),
                 c["blocker_titles"], c["remediate_titles"]] for c in ready["clusters"]),
               [22, 16, 22, 12, 9, 12, 9, 7, 8, 18, 30, 34, 60, 60])
    book.table("VCF 9.1 checks",
               ["Impact", "Rule", "Check", "Category", "Findings", "Clusters", "Why it matters", "Recommendation", "Reference"],
               _pick(ready["rules"], ["readiness", "id", "title", "category", "n", "clusters", "description", "recommendation", "reference"]),
               [11, 22, 46, 16, 9, 9, 70, 70, 40])
    book.table("VCF 9.1 checklist", ["Area", "Item", "Impact", "Status", "Note", "Why", "How to verify"],
               _pick(ready["checklist"], ["area", "title", "impact", "status", "note", "why", "verify"]), [14, 60, 11, 10, 30, 70, 60])

    versions = compat["versions"]
    book.table("CPU compatibility", ["CPU model", "Family", "Codename", "Hosts", "Cores", "Clusters"] + [f"vSphere {v}" for v in versions] + ["Confidence", "Note"],
               ([c["cpu_model"], c["family"], c["codename"], c["hosts"], c["cores"], c["clusters"]] + [c["status"][v] for v in versions]
                + [c["confidence"], c["note"]] for c in compat["cpus"]), [44, 30, 26, 7, 7, 34] + [14] * len(versions) + [12, 70])
    book.table("Device compatibility", ["Driver", "Kind", "Device family", "Devices", "Hosts", "Clusters"] + [f"vSphere {v}" for v in versions] + ["Confidence", "Note"],
               ([d["driver"], d["kind"], d["family"] or d["models"], d["devices"], d["hosts"], d["clusters"]] + [d["status"][v] for v in versions]
                + [d["confidence"], d["note"]] for d in compat["devices"]), [16, 7, 40, 9, 7, 34] + [14] * len(versions) + [12, 70])
    hv = compat.get("hcl") or {}
    lab = {"listed": "Listed", "confirm": "Listed, confirm with vendor", "not_listed": "Not listed", "no_match": "No HCL Match"}
    if hv.get("servers"):
        book.table("HCL servers", ["Vendor", "Model", "CPU", "CPU series", "Hosts", "Clusters", "HCL model", "Listed for", "Note",
                                   f"vSphere {compat['target']}", "VCF 9.1", "Detail"],
                   ([x["vendor"], x["model"], x["cpu_model"], x["cpu_series"], x["hosts"], x["clusters"], x["hcl_model"], x["releases"],
                     x["note"], lab.get(x["status"], x["status"]), lab.get(x["status_vcf"], x["status_vcf"]), x["detail"]] for x in hv["servers"]),
                   [16, 26, 40, 44, 7, 30, 26, 22, 30, 16, 16, 60])
    if hv.get("devices"):
        book.table("HCL IO devices", ["Kind", "Model", "Vendor", "PCI IDs", "Drivers", "Devices", "Hosts", "HCL brand", "HCL model",
                                      "Matched by", "Listed for", f"vSphere {compat['target']}", "VCF 9.1"],
                   ([x["kind"], x["model"], x["vendor"], x["pci_ids"], x["drivers"], x["devices"], x["hosts"], x["hcl_brand"], x["hcl_model"],
                     x["match"], x["releases"], lab.get(x["status"], x["status"]), lab.get(x["status_vcf"], x["status_vcf"])] for x in hv["devices"]),
                   [7, 48, 22, 22, 14, 9, 7, 20, 48, 22, 22, 16, 16])
    if hv.get("host_gpus"):
        book.table("HCL host GPUs", ["GPU model", "Vendor", "PCI IDs", "GPUs", "Hosts", "Clusters", "Used as", "HCL model", "Matched by",
                                     "Listed for", f"vSphere {compat['target']}", "VCF 9.1"],
                   ([x["model"], x["vendor"], x["pci_ids"], x["gpus"], x["hosts"], x["clusters"], x["modes"], x["hcl_model"], x["match"],
                     x["releases"], lab.get(x["status"], x["status"]), lab.get(x["status_vcf"], x["status_vcf"])] for x in hv["host_gpus"]),
                   [36, 22, 22, 7, 7, 30, 20, 36, 22, 22, 16, 16])
    book.table("Guest OS", ["Guest OS", "VMs", "Powered on", "Vendor end of support"] + [f"vSphere {v}" for v in versions],
               ([g["os"], g["vms"], g["vms_on"], g["vendor_eol"]] + [g["status"][v] for v in versions] for g in compat["guests"]),
               [50, 8, 11, 20] + [14] * len(versions))

    role_label = roles.LABELS
    book.table("Cluster roles", ["Cluster", "Datacenter", "vCenter", "Roles", "Suggested", "Why suggested", "Hosts", "Cores",
                                 "Memory GiB", "VMs on", "VCF 9.1 readiness"],
               ([r["cluster"], r["datacenter"], r["vcenter"], ", ".join(role_label[t] for t in r["tags"]) or "(not tagged)",
                 ", ".join(role_label[t] for t in r["suggested"]), r["reason"], r["hosts"], r["cores"], r["memory_gib"], r["vms_on"],
                 r["verdict"]] for r in roles.listing(cur)),
               [22, 16, 22, 30, 30, 70, 7, 7, 11, 8, 16])
    book.table("Cluster capacity",
               ["Cluster", "Datacenter", "Hosts", "Cores", "Memory GiB", "VMs on", "vCPU", "vRAM GiB", "vCPU:pCore", "vRAM:RAM", "CPU used %",
                "Memory used %", "CPU after host loss %", "Memory after host loss %", "vCPU headroom", "vRAM headroom GiB",
                "Additional average VMs", "Constraint", "Storage used %", "HA", "DRS", "Roles"],
               ([*row, ", ".join(role_label[t] for t in c["tags"])] for c, row in zip(cap["clusters"], _pick(cap["clusters"], [
                   "cluster", "datacenter", "hosts", "cores", "memory_gib", "vms_on", "vcpus_on", "vram_on_gib", "vcpu_ratio", "mem_ratio",
                   "cpu_used_pct", "mem_used_pct", "n1_cpu_pct", "n1_mem_pct", "vcpu_headroom", "vram_headroom_gib", "vm_slots",
                   "constraint", "ds_used_pct", "ha_enabled", "drs_enabled"]))))
    book.table("Licensing", ["Cluster", "Datacenter", "Hosts", "Sockets", "Physical cores", "Licensed cores", "Cores on VCF-eligible CPUs", "Current licenses"],
               _pick(lic["clusters"], ["cluster", "datacenter", "hosts", "sockets", "cores", "licensed_cores", "eligible_cores", "current_licenses"]),
               [24, 16, 7, 9, 14, 14, 24, 50])

    fit_rows = []
    for m in refdata.mgmt_sizing()["models"]:
        res = mgmt.sizing(cur, {"model": m["id"]}, settings)
        req = res["requirement"]["total"]
        for c in res["clusters"]:
            fit_rows.append([m["label"], req["vcpu"], req["ram_gb"], req["disk_gb"], c["cluster"], c["datacenter"], c["hosts"],
                             c["readiness"], c["alongside"]["verdict"], ", ".join(c["alongside"]["limits"]), c["alongside"]["cpu_headroom"],
                             c["alongside"]["mem_headroom_gb"], c["dedicated"]["verdict"], ", ".join(c["dedicated"]["limits"]),
                             c["detected_mgmt"]])
    if not fit_rows:
        fit_rows = [["No cluster is tagged for management. Tag candidates in Plan › Cluster roles, then export again."]]
    book.table("VCF 9.1 management fit",
               ["Model (first instance)", "Need vCPU", "Need memory GB", "Need disk GB", "Cluster", "Datacenter", "Hosts", "VCF 9.1 readiness",
                "Alongside today's VMs", "Alongside: limited by", "Alongside: vCPU left", "Alongside: memory GB left",
                "Dedicated cluster", "Dedicated: limited by", "VMware management VMs detected"],
               fit_rows, [26, 10, 14, 12, 22, 16, 7, 16, 20, 34, 16, 20, 20, 34, 16])
    comps = mgmt.components(cur)
    book.table("VMware components",
               ["Component", "Group", "VM", "Cluster", "Host", "Power", "vCPU", "Memory GB", "Used GB", "Confidence", "Evidence",
                "Guest OS", "Annotation"],
               _pick(comps["vms"], ["component", "group", "vm", "cluster", "host", "powerstate", "cpus", "memory_gb", "used_gb",
                                    "confidence", "evidence", "os", "annotation"]),
               [34, 22, 36, 20, 30, 11, 6, 10, 9, 11, 26, 36, 40])

    net = network.overview(cur, 24)
    book.table("Network VLANs", ["Datacenter", "VLAN", "Port groups", "Switches", "Clusters", "VM NICs", "VMs", "VMkernel adapters",
                                 "IP addresses", "Subnets (VMs /24, VMkernel exact)", "vCenter"],
               _pick(net["vlans"], ["datacenter", "vlan_id", "port_groups", "switches", "clusters", "vm_nics", "vms", "vmks", "ips",
                                    "subnets", "vcenter"]), [16, 7, 40, 24, 34, 9, 7, 10, 10, 40, 22])
    book.table("Network port groups", ["Port group", "Switch", "Type", "VLAN", "VLAN type", "Cluster (standard)", "Clusters", "Hosts",
                                       "VM NICs", "VMs", "VMkernel", "IP addresses", "Subnets (/24)", "Promiscuous", "Forged transmits",
                                       "MAC changes", "Datacenter", "vCenter"],
               _pick(net["port_groups"], ["port_group", "switch", "switch_type", "vlan_label", "vlan_type", "cluster", "clusters", "hosts",
                                          "vm_nics", "vms", "vmks", "ips", "subnets", "promiscuous", "forged_transmits", "mac_changes",
                                          "datacenter", "vcenter"]),
               [34, 22, 6, 14, 10, 18, 30, 7, 9, 7, 9, 10, 30, 11, 11, 11, 16, 22])
    book.table("Network IP ranges", ["Subnet", "Source", "Scope", "IPs used", "Usable", "Used %", "First", "Last", "VLANs", "Port groups",
                                     "Datacenters", "Clusters", "Gateways", "Traffic"],
               _pick(net["subnets"], ["subnet", "kind", "scope", "ips", "usable", "used_pct", "first", "last", "vlans", "port_groups",
                                      "datacenters", "clusters", "gateways", "traffic"]),
               [18, 10, 12, 9, 8, 8, 15, 15, 16, 40, 16, 34, 16, 16])
    book.table("Network VMkernel", ["Cluster", "Port group", "Traffic", "Hosts", "Adapters", "Subnets", "Range", "Gateways", "MTU",
                                    "Switch MTU", "VLAN", "DHCP", "Switch", "Datacenter"],
               _pick(net["vmkernel"]["networks"], ["cluster", "port_group", "traffic", "hosts", "devices", "subnets", "range", "gateways",
                                                   "mtus", "switch_mtu", "vlans", "dhcp", "switch", "datacenter"]),
               [22, 26, 16, 7, 12, 18, 30, 16, 10, 10, 8, 6, 22, 16])
    book.table("Network conflicts", ["Severity", "Issue", "Object", "Detail", "Datacenter", "Cluster", "VLANs", "Port groups"],
               _pick(net["conflicts"], ["severity", "title", "object", "detail", "datacenter", "cluster", "vlans", "port_groups"]),
               [10, 40, 36, 100, 16, 22, 12, 40])

    if clouddir.present(cur):
        cd = clouddir.overview(cur)
        tg = {(t["source_id"], t["org"]["name"]): t for t in clouddir.targets(cur, settings)}
        design = lambda o, k: ((tg.get((o["source_id"], o["name"])) or {}).get("vcfa") or {}).get("design", {}).get(k)  # noqa: E731
        book.table("Cloud Director orgs", ["Organization", "Display name", "Org VDCs", "vApps", "VMs", "VMs on", "vCPU on", "Memory on GiB",
                                           "Edge gateways", "Networks", "Isolated", "Imported", "Identity", "VCF Automation migration",
                                           "Blockers", "Remediate", "Review", "External connection", "Transit gateway", "Connectivity",
                                           "vSphere Namespaces"],
                   ([o["name"], o["display_name"], o["vdcs"], o["vapps"], o["vms"], o["vms_on"], o["vcpu_on"], round(o["mem_on_mib"] / 1024),
                     o["edges"], o["networks"], o["isolated_nets"], o["imported_nets"], ", ".join(o["idps"]), o["verdict"],
                     o["blockers"], o["remediations"], o["reviews"], design(o, "provider_gateway"), design(o, "tgw"), design(o, "connectivity_label"),
                     len(((tg.get((o["source_id"], o["name"])) or {}).get("vcfa") or {}).get("namespaces", []))] for o in cd["orgs"]),
                   [24, 22, 9, 8, 7, 8, 8, 12, 12, 9, 8, 8, 18, 22, 9, 10, 8, 18, 14, 14, 12])
        book.table("VCF Automation mapping", ["Organization", "Cloud Director", "Count", "In this organization", "VCF Automation 9.1", "Becomes",
                                              "How", "Note"],
                   ([t["org"]["name"], m["vcd"], m["count"], m["examples"], m["vcfa"], m["target"], m["how_label"], m["note"]]
                    for t in tg.values() for m in t["vcfa"]["mapping"]),
                   [22, 30, 7, 44, 34, 40, 14, 90])
        book.table("VCF Automation gaps", ["Organization", "Gap", "Count", "Impact", "Workaround"],
                   ([t["org"]["name"], g["title"], g["count"], g["impact"], g["workaround"]] for t in tg.values() for g in t["vcfa"]["gaps"]),
                   [22, 36, 7, 60, 80])
        book.table("VCFA migration checks", ["Impact", "Check", "Organization", "Object", "Detail", "What to do", "Reference"],
                   ([c["readiness"], c["title"], c["org"] or "provider-wide", c["object"], c["detail"], c["recommendation"],
                     c["reference"]] for c in cd["org_checks"]),
                   [11, 50, 22, 30, 80, 70, 40])
        book.table("Cloud Director VMs", ["Organization", "Org VDC", "vApp", "VM", "Status", "vCPU", "Memory MiB", "Disk MiB", "IP", "Network",
                                          "Guest OS", "VM in vCenter", "Cluster", "Host", "vCenter match"],
                   cur.execute("""SELECT org, vdc, vapp, name, status, vcpus, memory_mib, disk_mib, primary_ip, network, guest_os, vc_vm,
                                         vc_cluster, vc_host, vc_match FROM cd_vm_x ORDER BY org, vdc, vapp, name""").fetchall(),
                   [22, 24, 18, 28, 13, 6, 11, 11, 16, 22, 34, 30, 18, 30, 12])
    elif settings.get("vcd_enabled"):
        v = vcd.overview(cur, settings)
        book.table("VCD tenants", ["Tenant", "Organisations", "Org VDCs", "vApps", "VMs", "VMs on", "vCPU on", "vRAM on GB", "Used GB",
                                   "Networks", "IP addresses", "Clusters", "VMs on blocked clusters", "vCenter"],
                   _pick(v["tenants"], ["tenant", "orgs", "vdcs", "vapps", "vms", "vms_on", "vcpu_on", "vram_on_gb", "used_gb", "networks",
                                        "ips", "clusters", "vms_blocked", "vcenters"]),
                   [26, 26, 9, 7, 7, 8, 8, 11, 10, 9, 11, 24, 14, 22])
        book.table("VCD Org VDCs", ["Tenant", "Org VDC", "Allocation model (inferred)", "CPU limit GHz", "CPU reserved GHz", "Memory limit GB",
                                    "Memory reserved GB", "vApps", "VMs", "VMs on", "vCPU on", "vRAM on GB", "Used GB", "Clusters",
                                    "Org VDC UUID", "Provider VDC pool UUID"],
                   ([d["tenant"], d["vdc"], d["allocation_model"], "unlimited" if d["cpu_unlimited"] else d["cpu_limit_ghz"],
                     d["cpu_reservation_ghz"], "unlimited" if d["mem_unlimited"] else d["mem_limit_gb"], d["mem_reservation_gb"], d["vapps"],
                     d["vms"], d["vms_on"], d["vcpu_on"], d["vram_on_gb"], d["used_gb"], d["clusters"], d["vdc_uuid"], d["pvdc_uuid"]]
                    for d in v["vdcs"]),
                   [24, 26, 24, 12, 14, 14, 16, 7, 7, 8, 8, 11, 10, 22, 38, 38])
        book.table("VCD VMs", ["Tenant", "Organisation", "Org VDC", "vApp", "VM (vCenter)", "VM (VCD)", "Power", "vCPU", "Memory GB",
                               "Used GB", "Guest OS", "Networks", "IP addresses", "Cluster", "Host", "VCF 9.1 readiness"],
                   _pick(vcd.vms(cur, settings), ["tenant", "org", "vdc", "vapp", "vm", "vcd_name", "powerstate", "cpus", "memory_gb",
                                                  "used_gb", "os", "networks", "ips", "cluster", "host", "readiness"]),
                   [22, 22, 24, 18, 34, 28, 11, 6, 10, 9, 36, 34, 20, 18, 30, 14])

    if vcfops.present(cur):
        vo = vcfops.overview(cur)
        target = settings.get("vcf_release", "")
        book.table("VCF instances", ["Instance", "VCF release", "Health", "Primary", "Lifecycle status", "SDDC Manager", "Management vCenter",
                                     "Domains", "Configured", "With vCenter export", "Components", f"Behind VCF {target}",
                                     f"ESX hosts behind VCF {target}", "Adapters reporting a problem", "Full backup", "VCF integration",
                                     "Last collected"],
                   _pick(vo["instances"], ["instance", "release", "health", "is_primary", "status", "sddc_manager", "mgmt_vcenter", "domains",
                                           "domains_configured", "domains_linked", "components", "components_behind", "hosts_behind",
                                           "adapter_problems", "full_backup", "integration", "last_collected"]),
                   [16, 12, 10, 8, 12, 32, 30, 8, 10, 12, 11, 12, 14, 14, 24, 16, 18])
        book.table("VCF domains", ["Instance", "Domain", "Type", "vCenter", "vCenter version", "NSX version", "Principal storage",
                                   "State in VCF Operations", "Health", "Clusters (VCF Operations)", "ESX hosts (VCF Operations)", "ESX versions",
                                   f"ESX hosts behind VCF {target}", "vCenter export", "Clusters", "Hosts", "VMs", "Certificates",
                                   "Expired or expiring", "Password accounts", "Expired or expiring"],
                   _pick(vo["domains"], ["instance", "label", "type", "vcenter", "vcenter_version", "nsx_version", "principal_storage", "state",
                                         "health", "clusters_ops", "esx_ops", "esx_versions_ops", "hosts_behind", "vc_export", "clusters",
                                         "hosts_vc", "vms", "certificates", "certs_bad", "passwords", "pw_bad"]),
                   [16, 24, 12, 30, 18, 18, 12, 16, 10, 12, 12, 18, 14, 30, 9, 8, 8, 12, 12, 12, 12])
        book.table("VCF components", ["Fleet / instance", "Domain", "Component", "Version", f"VCF {target} version", "Behind", "Health", "Status",
                                      "Deployment", "FQDN", "Nodes", "Certificate days left", "Source"],
                   ([c["owner"], c["domain"], c["component"], c["version"], c["bom_version"],
                     "yes" if c["behind"] else "no" if c["behind"] is False else "", c["health"], c["status"], c["deployment"], c["fqdn"],
                     c["nodes"], c["cert_days"], c["source"]] for c in vo["components"]),
                   [16, 14, 34, 20, 20, 8, 10, 14, 20, 32, 7, 12, 30])
        if vo["hosts"]:
            book.table("VCF ESX hosts", ["Instance", "Domain", "Cluster", "ESX host", "Version", f"VCF {target} version", "Behind", "State", "Health"],
                       ([h["instance"], h["domain"], h["cluster"], h["fqdn"], h["version"], h["bom_version"],
                         "yes" if h["behind"] else "no" if h["behind"] is False else "", h["status"], h["health"]] for h in vo["hosts"]),
                       [16, 16, 24, 34, 20, 20, 8, 24, 10])
        if vo["adapters"]:
            book.table("VCF adapters", ["Adapter type", "Name", "Target", "Instance", "Last collected", "Minutes since collection",
                                        "Resources collected", "Message"],
                       _pick(vo["adapters"], ["adapter_type", "name", "target", "instance", "last_collected", "minutes", "resources", "message"]),
                       [26, 40, 30, 14, 18, 12, 12, 60])
        book.table("VCF certificates", ["Expiry state", "Days to expire", "Appliance", "Appliance FQDN", "Instance", "Domain", "Issued by",
                                        "Expires", "Auto renew", "Auto renew failure"],
                   _pick(vo["certificates"], ["expiry_state", "days", "appliance", "appliance_fqdn", "instance", "domain", "issued_by",
                                              "expires", "auto_renew", "auto_renew_failure"]),
                   [12, 10, 16, 34, 14, 12, 36, 18, 12, 40])
        book.table("VCF passwords", ["Expiry state", "Days to expire", "Appliance", "Appliance FQDN", "User", "Instance", "Domain",
                                     "Status", "Last changed", "Expires"],
                   _pick(vo["passwords"], ["expiry_state", "days", "appliance", "appliance_fqdn", "user", "instance", "domain", "status",
                                           "last_changed", "expires"]),
                   [12, 10, 16, 34, 26, 14, 12, 10, 18, 18])
        book.table("VCF Operations findings", ["Severity", "Check", "Instance", "Object", "Detail", "What to do", "Reference"],
                   ([c["severity"], c["title"], c["instance"] or "fleet", c["object"], c["detail"], c["recommendation"], c["reference"]]
                    for c in vo["checks"]),
                   [10, 40, 14, 34, 80, 70, 40])

    sv = supervisor.overview(cur, settings["vcf_release"])
    if sv.get("present"):
        book.table("Supervisors", ["vCenter", "Supervisor", "Clusters", "Config status", "Kubernetes status", "Kubernetes",
                                   f"In the {sv['window']['release'] if sv['window'] else 'target'} window", "Size", "Networking",
                                   "Load balancer", "Namespaces", "CPU %", "Memory %", "Storage %", "Supervisor Services", "Messages"],
                   ([x["vcenter"], x["supervisor"], ", ".join(x["clusters"]), x["config_status"], x["k8s_status"], x["k8s_label"],
                     "" if x["in_window"] is None else "yes" if x["in_window"] else "no", x["size"], x["networking"], x["lb"],
                     x["namespaces"], x["cpu_pct"], x["mem_pct"], x["storage_pct"], x["services"], x["messages"]] for x in sv["supervisors"]),
                   [22, 22, 24, 13, 15, 11, 12, 8, 14, 14, 11, 7, 9, 9, 50, 60])
        book.table("vSphere Namespaces", ["Supervisor", "Namespace", "Config status", "CPU used MHz", "CPU limit MHz", "Memory used MiB",
                                          "Memory limit MiB", "Storage used MiB", "Storage limit MiB", "VM classes", "Networking", "VPC", "Messages"],
                   _pick(sv["namespaces"], ["supervisor", "namespace", "config_status", "cpu_used_mhz", "cpu_limit_mhz", "mem_used_mib",
                                            "mem_limit_mib", "storage_used_mib", "storage_limit_mib", "vm_classes", "network_provider", "vpc",
                                            "messages"]),
                   [20, 24, 12, 12, 12, 14, 14, 14, 14, 40, 22, 22, 60])
        book.table("Supervisor Services", ["Service", "Supervisor", "State", "Installed", "Desired", "Upgrade pending", "Config status"],
                   _pick(sv["services"], ["service", "supervisor", "state", "installed_version", "desired_version", "pending", "config_status"]),
                   [30, 22, 12, 26, 26, 14, 14])
        if sv["vpcs"] or sv["ip_blocks"]:
            book.table("NSX VPCs", ["Project", "VPC", "Connectivity profile", "Private CIDRs", "Subnets", "Namespaces"],
                       _pick(sv["vpcs"], ["project", "vpc", "vpc_profile", "private_cidrs", "subnets", "namespaces"]), [16, 26, 20, 36, 30, 30])
            book.table("NSX IP blocks", ["Project", "IP block", "Kind", "CIDRs", "Used", "Available", "Used %", "Available ranges"],
                       _pick(sv["ip_blocks"], ["project", "ip_block", "kind", "cidrs", "used_ips", "available_ips", "used_pct", "available_ranges"]),
                       [16, 22, 14, 30, 9, 10, 8, 40])

    def stream(sql: str) -> Iterable[tuple]:
        res = cur.execute(sql)
        while chunk := res.fetchmany(5000):
            yield from chunk

    book.table("Hosts", ["Host", "Cluster", "Datacenter", "Vendor", "Model", "CPU model", "CPU family", "CPU status (target)", "CPU status (VCF 9.1)",
                         "Sockets", "Cores", "Memory GiB", "CPU %", "Memory %", "VMs on", "ESXi", "Build", "NICs >=10GbE", "VCF verdict"],
               stream("""SELECT h.host, h.cluster, h.datacenter, h.vendor, h.model, h.cpu_model, h.cpu_family, h.cpu_status, h.cpu_status_vcf,
                                h.num_cpu, h.num_cores, h.memory_gib, h.cpu_usage_pct, h.memory_usage_pct, h.vms_on, h.esx_label, h.esx_build,
                                h.nics_10g, r.verdict
                         FROM host_x h LEFT JOIN host_readiness r USING (source_id, host) ORDER BY h.datacenter, h.cluster, h.host"""),
               [36, 20, 14, 14, 24, 44, 30, 18, 18, 8, 7, 11, 7, 9, 8, 12, 11, 12, 12])
    if cur.execute("SELECT count(*) FROM host_gpu_x").fetchone()[0]:
        book.table("Host GPUs", ["Host", "Cluster", "PCI address", "Model", "Vendor", "PCI IDs", "Used as", "Memory MiB", "VMs", "VM names",
                                 "Host vGPU profiles", "HCL (target)", "HCL (VCF 9.1)"],
                   stream("""SELECT host, cluster, pci, model, vendor, pci_ids, mode, memory_mib, num_vms, vms, host_vgpu_profiles,
                                    hcl_status, hcl_status_vcf FROM host_gpu_x ORDER BY datacenter, cluster, host, pci"""),
                   [36, 20, 14, 30, 20, 22, 20, 11, 6, 50, 40, 13, 13])
    if cur.execute("SELECT count(*) FROM vm_gpu_x").fetchone()[0]:
        book.table("VM GPUs", ["VM", "Power", "Cluster", "Host", "Device", "Type", "vGPU profile", "GPU model", "VID", "DID",
                               "vMotion supported", "3D renderer", "Graphics memory MiB"],
                   stream("""SELECT vm, powerstate, cluster, host, device, gpu_type, vgpu_profile, model, vid, did, vmotion_supported,
                                    renderer_3d, graphics_memory_mib FROM vm_gpu_x ORDER BY vm, device"""),
                   [36, 11, 20, 34, 16, 20, 20, 30, 7, 7, 9, 12, 12])
    mt = memtier.analysis(cur, settings)
    vlab = {"ready": "Ready", "active": "Active", "review": "Review", "partial": "Partly ready", "not_ready": "Not ready"}
    book.table("Memory tiering", ["Cluster", "Datacenter", "Verdict", "Hosts", "Ready", "Review", "Not ready", "DRAM GiB", "NVMe tier GiB",
                                   "Active % of DRAM", "vRAM running GiB", "vRAM it can run GiB", "Gain GiB", "VMs kept in DRAM",
                                   "What to address"],
               ([c["cluster"], c["datacenter"], vlab.get(c["verdict"], c["verdict"]), c["hosts"], c["ready"] + c["active"], c["review"],
                 c["not_ready"], c["dram_gib"], c["tier_gib"], c["active_pct"], c["vram_gib"], c["supported_vram_gib"], c["gain_gib"],
                 c["dram_only_vms"], "; ".join(i["text"] for i in c["issues"] + c["notes"])] for c in mt["clusters"]),
               [20, 14, 12, 7, 7, 7, 9, 10, 12, 10, 12, 14, 10, 10, 70])
    if cur.execute("SELECT count(*) FROM host_disk_x").fetchone()[0]:
        book.table("Host disks", ["Host", "Cluster", "Device", "Model", "NVMe", "Size MiB", "Used by", "Datastores", "vSAN", "Transport",
                                  "Memory Tiering list", "vSAN SSD list", "From"],
                   stream("""SELECT host, cluster, device, model, nvme, capacity_mib, used_by, datastores, vsan, transport, mt_status,
                                    ssd_status, data_source FROM host_disk_x ORDER BY datacenter, cluster, host, device"""),
                   [36, 20, 44, 40, 7, 11, 16, 24, 8, 10, 14, 14, 10])
    book.table("Physical NICs", ["Host", "Cluster", "Device", "Model", "Vendor", "PCI IDs", "Driver", "Speed Mb/s", "Switch", "MAC",
                                 "HCL (target)", "HCL (VCF 9.1)", "HCL entry"],
               stream("""SELECT host, cluster, device, model, vendor, pci_ids, driver, speed_mbps, switch, mac, hcl_status, hcl_status_vcf,
                                hcl_model FROM host_nic_x ORDER BY datacenter, cluster, host, device"""),
               [36, 20, 9, 44, 22, 22, 12, 10, 18, 18, 13, 13, 44])
    book.table("Findings", ["Severity", "VCF 9.1 impact", "Category", "Finding", "Object type", "Object", "Cluster", "Host", "Detail", "Rule"],
               stream("""SELECT severity, readiness, category, title, object_type, object, cluster, host, detail, rule_id
                         FROM finding_v ORDER BY severity_rank, title, object LIMIT 500000"""),
               [10, 13, 16, 46, 11, 36, 20, 34, 90, 22])
    book.table("Rule catalogue", ["Rule", "Title", "Category", "Default severity", "VCF 9.1 impact", "Tracks", "Description", "Recommendation", "Reference"],
               stream("SELECT id, title, category, severity, readiness, array_to_string(tracks, ', '), description, recommendation, reference FROM rule ORDER BY id"),
               [22, 46, 16, 14, 13, 16, 70, 70, 40])
    return book.close()
