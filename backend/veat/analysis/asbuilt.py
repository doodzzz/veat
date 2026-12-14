"""As-built documentation (VEAT 1.13): one low-level design document per VCF instance.

The imported exports are grouped into VCF instances and their domains:

* an SDDC Manager export is an instance; its domains name their vCenter and NSX Manager, which are matched to the
  vCenter and NSX exports by name (the NSX VIP, its FQDN or a manager node);
* a VCF instance that VCF Operations knows but that has no SDDC Manager export is an instance built from
  VCF Operations' domain list;
* a vCenter export that no domain names is an instance of its own (a vSphere estate before VCF);
* an NSX export lands on the domain whose vCenter it manages (its compute managers) when no domain names it, Avi on
  the domain of its cloud's NSX Manager or vCenter, VCF Protection and Recovery on the domain of its vCenter;
* VCF Operations, VCF Automation and VCF Operations for logs are fleet services: every document describes them.

``spec()`` turns one instance into a list of blocks (headings, key/value tables, tables, gaps); ``outline()`` is the
on-screen summary of those blocks and ``docx()`` renders them as a Word document.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import duckdb

from ..rvtools.schema import BY_TABLE, KIND_LABEL
from ..store import one, rows

Cur = duckdb.DuckDBPyConnection

# Tables longer than this are cut in the document (the Inventory page and its CSV export have every row).
MAX_ROWS = 400


def _norm(s: Any) -> str:
    return str(s or "").strip().lower().rstrip(".")


def _short(s: Any) -> str:
    n = _norm(s)
    return n if re.fullmatch(r"[0-9.:]+", n) else n.split(".")[0]


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "instance"


def _has(cur: Cur, table: str, source_ids: list[int]) -> int:
    if not source_ids:
        return 0
    q = ",".join("?" * len(source_ids))
    return cur.execute(f'SELECT count(*) FROM "{table}" WHERE source_id IN ({q})', source_ids).fetchone()[0]


# ----------------------------------------------------------------------------------------------------------- model

@dataclass
class Domain:
    name: str
    type: str                      # Management, Workload, vCenter (no VCF domain)
    vcenter: str | None = None
    nsx: str | None = None
    status: str | None = None
    vc_source: int | None = None
    nsx_source: int | None = None
    avi: list[int] = field(default_factory=list)
    dr: list[int] = field(default_factory=list)
    clusters: list[str] = field(default_factory=list)


@dataclass
class Instance:
    id: str
    name: str
    origin: str                    # sddcm, vcfops or vcenter
    sddc_manager: str | None = None
    version: str | None = None
    sddcm_source: int | None = None
    vcfops_source: int | None = None
    domains: list[Domain] = field(default_factory=list)

    def sources(self) -> list[int]:
        out = [s for s in (self.sddcm_source,) if s]
        for d in self.domains:
            out += [s for s in (d.vc_source, d.nsx_source) if s] + d.avi + d.dr
        return list(dict.fromkeys(out))


@dataclass
class Model:
    sources: list[dict[str, Any]]
    instances: list[Instance]
    fleet: dict[str, list[int]]
    unplaced: list[dict[str, Any]]

    def source(self, sid: int) -> dict[str, Any]:
        return next(s for s in self.sources if s["id"] == sid)


def model(cur: Cur) -> Model:
    srcs = rows(cur, """SELECT id, kind, vcenter AS server, vcenter_version AS version, rvtools_version AS tool, exported_at, filename
                        FROM source ORDER BY id""")
    by_kind: dict[str, list[dict]] = {}
    for s in srcs:
        by_kind.setdefault(s["kind"] or "vcenter", []).append(s)
    vc_src = {_norm(s["server"]): s["id"] for s in by_kind.get("vcenter", [])}
    vc_short = {_short(s["server"]): s["id"] for s in by_kind.get("vcenter", [])}

    nsx_names: dict[str, int] = {}
    for s in by_kind.get("nsx", []):
        names = {s["server"]}
        for r in rows(cur, "SELECT vip_fqdn, cluster_vip FROM nx_manager WHERE source_id = ?", [s["id"]]):
            names |= {r["vip_fqdn"], r["cluster_vip"]}
        for r in rows(cur, "SELECT node, ip_address FROM nx_manager_node WHERE source_id = ?", [s["id"]]):
            names |= {r["node"], r["ip_address"]}
        for n in filter(None, names):
            nsx_names.setdefault(_norm(n), s["id"])
            nsx_names.setdefault(_short(n), s["id"])

    def vc_of(name: Any) -> int | None:
        return vc_src.get(_norm(name)) or (vc_short.get(_short(name)) if name else None)

    def nsx_of(name: Any) -> int | None:
        return nsx_names.get(_norm(name)) or (nsx_names.get(_short(name)) if name else None)

    vo_inst = rows(cur, "SELECT * FROM vo_instance ORDER BY instance") if by_kind.get("vcfops") else []
    vo_by_mgr = {_norm(r["sddc_manager"]): r for r in vo_inst if r.get("sddc_manager")}
    instances: list[Instance] = []
    for s in by_kind.get("sddcm", []):
        mgr = one(cur, "SELECT * FROM sm_manager WHERE source_id = ?", [s["id"]])
        fqdn = mgr.get("fqdn") or s["server"]
        vo = vo_by_mgr.pop(_norm(fqdn), None)
        inst = Instance("", vo["instance"] if vo else _short(fqdn), "sddcm", fqdn,
                        (vo or {}).get("vcf_version") or mgr.get("sddc_manager_version"), s["id"], (vo or {}).get("source_id"))
        for d in rows(cur, """SELECT domain, type, status, vcenter, nsx_manager FROM sm_domain WHERE source_id = ?
                              ORDER BY upper(type) <> 'MANAGEMENT', domain""", [s["id"]]):
            clusters = [r["cluster"] for r in rows(cur, "SELECT cluster FROM sm_cluster WHERE source_id = ? AND domain = ? ORDER BY cluster",
                                                     [s["id"], d["domain"]])]
            inst.domains.append(Domain(d["domain"], "Management" if (d["type"] or "").upper() == "MANAGEMENT" else "Workload",
                                       d["vcenter"], d["nsx_manager"], d["status"], clusters=clusters))
        instances.append(inst)
    for vo in vo_by_mgr.values():
        inst = Instance("", vo["instance"], "vcfops", vo.get("sddc_manager"), vo.get("vcf_version"), None, vo["source_id"])
        for d in rows(cur, """SELECT domain, type, vcenter, nsx, state, cluster_names FROM vo_domain WHERE source_id = ? AND instance = ?
                              AND coalesce(state, '') <> 'Removed' ORDER BY type <> 'Management', domain""", [vo["source_id"], vo["instance"]]):
            inst.domains.append(Domain(d["domain"] or d["vcenter"] or "?", "Management" if d["type"] == "Management" else "Workload",
                                       d["vcenter"], d["nsx"], d["state"],
                                       clusters=[c.strip() for c in (d["cluster_names"] or "").split(",") if c.strip()]))
        instances.append(inst)

    used_vc: set[int] = set()
    used_nsx: set[int] = set()
    for inst in instances:
        for d in inst.domains:
            d.vc_source = vc_of(d.vcenter)
            d.nsx_source = nsx_of(d.nsx)
            used_vc |= {d.vc_source} - {None}
            used_nsx |= {d.nsx_source} - {None}
    for s in by_kind.get("vcenter", []):
        if s["id"] not in used_vc:
            instances.append(Instance("", _short(s["server"]), "vcenter", None, s["version"], None, None,
                                      [Domain(s["server"], "vCenter", s["server"], vc_source=s["id"])]))
    domains = [d for i in instances for d in i.domains]
    unplaced: list[dict] = []
    for s in by_kind.get("nsx", []):
        if s["id"] in used_nsx:
            continue
        managed = {_norm(r["v"]) for r in rows(cur, """SELECT name AS v FROM nx_compute_manager WHERE source_id = ?
                                                       UNION SELECT server_address FROM nx_compute_manager WHERE source_id = ?""",
                                                    [s["id"], s["id"]])}
        target = next((d for d in domains if d.nsx_source is None and _norm(d.vcenter) in managed), None)
        if target:
            target.nsx_source = s["id"]
        else:
            unplaced.append(s)
    for s in by_kind.get("avi", []):
        ends = [r["endpoint"] for r in rows(cur, "SELECT endpoint FROM av_cloud WHERE source_id = ?", [s["id"]]) if r["endpoint"]]
        target = next((d for e in ends for d in domains
                       if (nsx_of(e) and nsx_of(e) == d.nsx_source) or _norm(e) in (_norm(d.nsx), _norm(d.vcenter))), None)
        (target.avi.append(s["id"]) if target else unplaced.append(s))
    for s in by_kind.get("recovery", []):
        vcs = [r["vcenter"] for r in rows(cur, "SELECT vcenter FROM dr_site WHERE source_id = ?", [s["id"]])]
        target = next((d for v in vcs for d in domains if _norm(v) == _norm(d.vcenter)), None)
        (target.dr.append(s["id"]) if target else unplaced.append(s))
    seen: set[str] = set()
    for inst in instances:
        base = _slug(inst.name)
        inst.id, k = base, 2
        while inst.id in seen:
            inst.id, k = f"{base}-{k}", k + 1
        seen.add(inst.id)
    fleet = {k: [s["id"] for s in by_kind.get(k, [])] for k in ("vcfops", "vcfa", "logs")}
    return Model(srcs, instances, fleet, unplaced)


# ------------------------------------------------------------------------------------------------------ formatting

def fmt(v: Any, col: str = "") -> str:
    if v is None or v == "" or (isinstance(v, float) and math.isnan(v)):
        return "—"
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d") if (v.hour, v.minute) == (0, 0) else v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, date):
        return v.isoformat()
    if col.endswith("_mib") and isinstance(v, str) and re.fullmatch(r"[0-9]+(\.[0-9]+)?", v):
        v = float(v)
    if col.endswith("_mib") and isinstance(v, (int, float)):
        return f"{v / 1048576:,.1f} TiB" if v >= 1048576 else f"{v / 1024:,.0f} GiB"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else f"{v:,.2f}".rstrip("0").rstrip(".")
    if isinstance(v, (list, tuple)):
        return ", ".join(fmt(x) for x in v) or "—"
    return str(v)


def _label(table: str, col: str) -> str:
    t = BY_TABLE.get(table)
    c = next((c for c in t.columns if c.name == col), None) if t else None
    return (c.label if c and c.label else col.replace("_", " ").capitalize())


# ----------------------------------------------------------------------------------------------------------- spec

@dataclass
class Spec:
    title: str
    subtitle: str
    blocks: list[dict[str, Any]] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    _num: list[int] = field(default_factory=lambda: [0, 0, 0])

    def h(self, level: int, text: str) -> None:
        self._num[level - 1] += 1
        for i in range(level, 3):
            self._num[i] = 0
        num = ".".join(str(n) for n in self._num[:level])
        self.blocks.append({"t": "h", "level": level, "num": num, "text": text})

    def p(self, text: str) -> None:
        self.blocks.append({"t": "p", "text": text})

    def gap(self, text: str, record: bool = True) -> None:
        """Something the document cannot show because an export is missing; ``record`` lists it in About as well."""
        if record and text not in self.gaps:
            self.gaps.append(text)
        self.blocks.append({"t": "gap", "text": text})

    def kv(self, title: str | None, items: list[tuple[str, Any]]) -> None:
        items = [(k, fmt(v)) for k, v in items if v is not None and v != ""]
        if items:
            self.blocks.append({"t": "kv", "title": title, "items": items})

    def table(self, title: str | None, columns: list[str], data: list[list[str]], total: int | None = None) -> None:
        if data:
            self.blocks.append({"t": "table", "title": title, "columns": columns, "rows": data, "total": total or len(data)})


class Builder:
    """Reads one instance's tables into a Spec."""

    def __init__(self, cur: Cur, m: Model, inst: Instance, project: dict[str, Any], settings: dict[str, Any]):
        self.cur, self.m, self.inst, self.project, self.settings = cur, m, inst, project, settings
        self.s = Spec(f"{inst.name} — as-built", "VMware Cloud Foundation instance" if inst.origin != "vcenter" else "vSphere environment")
        self.nsx_done: dict[int, str] = {}

    # -- helpers
    def q(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        return rows(self.cur, sql, params or [])

    def tab(self, title: str | None, table: str, cols: list[str], sids: list[int] | int | None, where: str = "", params: list | None = None,
            order: str | None = None, src: str | None = None) -> int:
        """A table of ``cols`` (``name`` or ``name:Label``) from ``table`` (or the query ``src``) for the sources ``sids``."""
        sids = [sids] if isinstance(sids, int) else list(sids or [])
        if not sids:
            return 0
        names = [c.split(":", 1)[0] for c in cols]
        labels = [c.split(":", 1)[1] if ":" in c else _label(table, c.split(":", 1)[0]) for c in cols]
        labels = [lab.replace(" (MiB)", "") if n.endswith("_mib") else lab for lab, n in zip(labels, names)]   # shown in GiB/TiB
        frm = f"({src})" if src else f'"{table}"'
        cond = f"source_id IN ({','.join('?' * len(sids))})" + (f" AND ({where})" if where else "")
        sel = ", ".join(f'"{n}"' for n in names)
        total = self.cur.execute(f"SELECT count(*) FROM {frm} t WHERE {cond}", sids + (params or [])).fetchone()[0]
        if not total:
            return 0
        data = self.cur.execute(f"SELECT {sel} FROM {frm} t WHERE {cond} ORDER BY {order or chr(34) + names[0] + chr(34)} NULLS LAST LIMIT {MAX_ROWS}",
                                sids + (params or [])).fetchall()
        self.s.table(title, labels, [[fmt(v, n) for v, n in zip(r, names)] for r in data], total)
        return total

    def kv_row(self, title: str | None, table: str, sid: int, cols: list[str], where: str = "", params: list | None = None) -> dict:
        r = one(self.cur, f'SELECT * FROM "{table}" WHERE source_id = ?' + (f" AND {where}" if where else "") + " LIMIT 1", [sid] + (params or []))
        if r:
            items = []
            for c in cols:
                n, lab = (c.split(":", 1) + [None])[:2]
                items.append((lab or _label(table, n), r.get(n)))
            self.s.kv(title, items)
        return r

    def src_label(self, sid: int) -> str:
        s = self.m.source(sid)
        return f"{KIND_LABEL.get(s['kind'], s['kind'])} {s['server']}"

    # -- document
    def build(self) -> Spec:
        self.about()
        if any(self.m.fleet.values()):
            self.fleet()
        self.instance()
        for d in self.inst.domains:
            self.domain(d)
        self.appendix()
        return self.s

    def about(self) -> None:
        s, inst = self.s, self.inst
        s.h(1, "About this document")
        s.p(f"This document records the configuration of {'VCF instance' if inst.origin != 'vcenter' else 'the vSphere environment of'} "
            f"{inst.name} as it was read by VEAT Collector, as a low-level design reference: the fleet services, the instance, and for "
            "each domain its vCenter, clusters, hosts, networking, storage, NSX and the services attached to it. It is generated by VEAT "
            "from the exports imported into the project; every value is what the product APIs returned at collection time.")
        from .. import __version__  # noqa: PLC0415
        s.kv("Document", [("Project", self.project.get("name")), ("Customer", self.project.get("customer")),
                          ("Instance", inst.name), ("VCF version" if inst.origin != "vcenter" else "vCenter version", inst.version),
                          ("SDDC Manager", inst.sddc_manager), ("Domains", len(inst.domains)),
                          ("Prepared by", self.settings.get("report_prepared_by")), ("Generated", datetime.now().strftime("%Y-%m-%d %H:%M")),
                          ("Generated with", f"VEAT {__version__}")])
        used = set(inst.sources()) | {sid for ids in self.m.fleet.values() for sid in ids}
        data = [[KIND_LABEL.get(x["kind"], x["kind"]), x["server"] or "—", x["version"] or "—", x["tool"] or "—", fmt(x["exported_at"])]
                for x in self.m.sources if x["id"] in used]
        s.table("Sources", ["Source", "Server", "Product version", "Collected with", "Exported"], data)
        # what is missing, before anyone reads further
        if inst.origin == "vcfops":
            s.gap(f"No SDDC Manager export of {inst.sddc_manager or inst.name}: the instance and its domains come from VCF Operations.")
        elif inst.origin == "vcenter":
            s.gap("No SDDC Manager names this vCenter: it is documented as a vSphere environment (collect SDDC Manager if it is part of VCF).")
        for d in inst.domains:
            if d.vcenter and not d.vc_source:
                s.gap(f"Domain {d.name}: no vCenter export of {d.vcenter}.")
            elif d.vc_source and not _has(self.cur, "cfg_host", [d.vc_source]):
                s.gap(f"Domain {d.name}: the export of {d.vcenter} has no configuration sheets (VEAT Collector 1.11 or later, "
                      "without --exclude-configuration).")
            if d.nsx and not d.nsx_source:
                s.gap(f"Domain {d.name}: no NSX Manager export of {d.nsx}.")
        for k in ("vcfops", "vcfa", "logs"):
            if not self.m.fleet[k]:
                s.gap(f"No {KIND_LABEL[k]} export in the project.")

    # -- fleet
    def fleet(self) -> None:
        s, f = self.s, self.m.fleet
        s.h(1, "VCF fleet services")
        s.p("Services shared by the VCF instances of the fleet: VCF Operations (monitoring, fleet lifecycle, certificates and "
            "passwords), VCF Automation (consumption) and VCF Operations for logs.")
        for sid in f["vcfops"]:
            s.h(2, f"VCF Operations {self.m.source(sid)['server']}")
            self.kv_row(None, "vo_site", sid, ["version", "node_status", "fleet_version", "fleet_target", "fleet_up", "fleet_address",
                                               "integrations", "adapters", "instances", "domains", "fleet_components", "mgmt_services",
                                               "esx_hosts", "certificates", "passwords", "policies"])
            self.tab("VCF instances", "vo_instance", ["instance", "sddc_manager", "vcf_version", "health", "mgmt_vcenter", "domains",
                                                      "is_primary", "sddc_group", "full_backup"], sid)
            self.tab("Fleet components", "vo_component", ["component", "version", "type", "deployment", "size", "fqdn", "status", "health"], sid,
                     "scope = 'Fleet'")
            self.tab("Management services", "vo_mgmt_service", ["service", "version", "type", "health", "status", "fqdn"], sid)
            self.tab("Collectors and cloud proxies", "vo_collector", ["collector", "host", "state", "version", "collector_groups"], sid)
            self.tab("Management packs", "vo_solution", ["solution", "version", "adapter_kinds"], sid)
            self.tab("Licenses", "vo_license", ["license_key", "edition", "capacity", "usage", "expiry"], sid)
            self.tab("Authentication sources", "vo_auth_source", ["source", "type", "host", "base_dn"], sid)
            self.tab("Outbound plug-ins", "vo_outbound", ["plugin", "type", "enabled", "settings"], sid)
            self.tab("Policies", "vo_policy", ["policy", "default", "description", "last_modified"], sid)
            self.tab("Password policies", "vo_pw_policy", ["policy", "fleet_wide", "min_length", "history", "expiration_days", "lockout_failures",
                                                           "lockout_period_s"], sid)
            self.tab("Certificate authority", "vo_ca", ["type", "server_url", "template", "common_name"], sid)
        for sid in f["vcfa"]:
            s.h(2, f"VCF Automation {self.m.source(sid)['server']}")
            self.kv_row(None, "fa_site", sid, ["vcf_automation_version", "cells", "organizations", "regions", "zones", "supervisors",
                                               "region_quotas", "namespaces", "provider_gateways", "ip_spaces"])
            self.tab("vCenters", "fa_vcenter", ["vcenter", "version", "status", "mode", "connected"], sid)
            self.tab("NSX Managers", "fa_nsx_manager", ["nsx_manager", "url", "version", "status"], sid)
            self.tab("Regions", "fa_region", ["region", "nsx_manager", "supervisors", "storage_policies", "cpu_capacity_mhz",
                                              "memory_capacity_mib", "load_balancer", "status"], sid)
            self.tab("Zones", "fa_zone", ["zone", "region", "supervisor", "cpu_capacity_mhz", "memory_capacity_mib", "status"], sid)
            self.tab("Supervisors", "fa_supervisor", ["supervisor", "region", "vcenter", "nsx_manager", "load_balancer"], sid)
            self.tab("Storage classes", "fa_storage_class", ["storage_class", "region", "storage_policy", "zones"], sid)
            self.tab("VM classes", "fa_vm_class", ["vm_class", "region", "vcpus", "memory_mib", "reserved"], sid)
            self.tab("Organizations", "fa_org", ["organization", "type", "enabled", "managed_by", "region_quotas", "identity_provider", "status"], sid)
            self.tab("Region quotas", "fa_region_quota", ["organization", "region_quota", "region", "zone", "cpu_limit_mhz", "memory_limit_mib",
                                                          "vm_classes"], sid)
            self.tab("Namespaces", "fa_namespace", ["organization", "namespace", "project", "zone", "class", "status"], sid)
            self.tab("Provider gateways", "fa_provider_gateway", ["provider_gateway", "organization", "region", "backing_type", "backing",
                                                                  "ip_spaces", "outbound_snat"], sid)
            self.tab("IP spaces", "fa_ip_space", ["ip_space", "region", "internal_scope", "external_scope", "ip_ranges", "status"], sid)
            self.tab("Edge clusters", "fa_edge_cluster", ["edge_cluster", "region", "nsx_manager", "edge_nodes", "health"], sid)
            self.tab("Content libraries", "fa_content_library", ["content_library", "organization", "type", "subscribed", "storage_classes"], sid)
            self.tab("Organization identity providers", "fa_identity_provider", ["organization", "type", "mode_provider", "endpoint", "enabled"], sid)
        for sid in f["logs"]:
            s.h(2, f"VCF Operations for logs {self.m.source(sid)['server']}")
            self.kv_row(None, "lg_site", sid, ["vcf_operations_for_logs_version", "cluster_vips", "time_reference", "ntp_servers",
                                               "authentication_providers", "active_directory_domain", "vcf_operations_integration",
                                               "license_entitlement", "ceip"])
            self.tab("Nodes", "lg_node", ["node", "ip_address", "role", "status", "version"], sid)
            self.tab("Virtual IPs", "lg_vip", ["vip", "fqdn", "tags"], sid)
            self.tab("vSphere integrations", "lg_vsphere", ["vcenter", "account", "syslog_protocol", "esx_hosts_configured", "vsphere_events",
                                                            "collection_status"], sid)
            self.tab("Log forwarders", "lg_forwarder", ["forwarder", "host", "port", "protocol", "ssl", "filter", "state"], sid)
            self.tab("Content packs", "lg_content_pack", ["content_pack", "version", "author"], sid)
            self.tab("Agent groups", "lg_agent_group", ["agent_group", "criteria", "agents"], sid)
            self.tab("User groups", "lg_user_group", ["group", "provider", "domain", "roles"], sid)

    # -- instance
    def instance(self) -> None:
        s, inst = self.s, self.inst
        s.h(1, f"Instance {inst.name}")
        sid = inst.sddcm_source
        dom = [[d.name, d.type, d.vcenter or "—", d.nsx or "—", d.status or "—", ", ".join(d.clusters) or "—",
                "Yes" if d.vc_source else "No"] for d in inst.domains]
        s.table("Domains", ["Domain", "Type", "vCenter", "NSX Manager", "State", "Clusters", "vCenter export"], dom)
        if sid:
            s.h(2, f"SDDC Manager {inst.sddc_manager}")
            self.kv_row(None, "sm_manager", sid, ["sddc_manager_version", "fqdn", "ip_address", "dns_servers", "ntp_servers", "proxy_enabled",
                                                  "proxy", "depot_account", "depot_account_status", "offline_depot", "offline_depot_host",
                                                  "backup_target", "backup_protocol", "backup_schedule", "backups_kept",
                                                  "certificate_authorities", "workload_domains", "clusters", "hosts", "unassigned_hosts"])
            self.tab("Services", "sm_service", ["service", "version", "status"], sid)
            s.h(2, "Domains, clusters and hosts")
            self.tab("Clusters", "sm_cluster", ["cluster", "domain", "hosts", "primary_datastore", "datastore_type", "stretched",
                                                "image_based_vlcm", "status"], sid, order="domain, cluster")
            self.tab("vCenters", "sm_vcenter", ["vcenter", "ip_address", "version", "domain"], sid)
            self.tab("NSX Managers", "sm_nsx_cluster", ["nsx_manager", "vip", "version", "domains", "nodes", "shared"], sid)
            self.tab("Edge clusters", "sm_edge_cluster", ["edge_cluster", "nsx_manager", "edge_nodes"], sid)
            self.tab("Hosts", "sm_host", ["host", "domain", "cluster", "status", "esx_version", "management_ip", "vmotion_ip", "vsan_ip",
                                          "model"], sid, order="domain, cluster, host")
            s.h(2, "Networks")
            self.tab("Network pools", "sm_network_pool", ["network_pool", "network_type", "vlan", "mtu", "subnet", "mask", "gateway",
                                                          "ip_ranges"], sid, order="network_pool, network_type")
            self.tab("Distributed switches", "sm_vds", ["cluster", "distributed_switch", "mtu", "uplinks", "used_by_nsx", "nsx_transport_zones",
                                                        "network_io_control"], sid)
            self.tab("Port groups", "sm_port_group", ["cluster", "distributed_switch", "port_group", "traffic", "vlan", "teaming_policy",
                                                      "active_uplinks", "standby_uplinks"], sid, order="cluster, port_group")
            self.tab("Application virtual networks", "sm_avn", ["network", "region_type", "subnet", "mask", "gateway", "mtu", "router"], sid)
            s.h(2, "Lifecycle and security")
            self.tab("Releases", "sm_release", ["product", "version", "release_date", "minimum_compatible_vcf", "applicable"], sid,
                     order="version")
            self.tab("vLCM images", "sm_image", ["image", "esx_version", "vendor_add_on", "components"], sid)
            self.tab("Certificates", "sm_certificate", ["domain", "resource", "issuer", "valid_to", "days_to_expiry", "expiry_state"], sid,
                     order="domain, resource")
            self.tab("Certificate authorities", "sm_ca", ["type", "server_address", "template", "common_name"], sid)
            self.tab("Users and groups", "sm_user", ["name", "domain", "type", "role"], sid)
        elif inst.vcfops_source:
            self.tab("Instance components (VCF Operations)", "vo_component", ["component", "domain", "version", "type", "fqdn", "status",
                                                                              "health"], inst.vcfops_source,
                     "instance = ? AND coalesce(type, '') NOT ILIKE '%host%'", [inst.name], order="domain, component")

    # -- domain
    def domain(self, d: Domain) -> None:
        s = self.s
        s.h(1, f"{d.type} domain {d.name}" if d.type != "vCenter" else f"vCenter {d.name}")
        vc = d.vc_source
        if not vc:
            s.gap(f"No vCenter export of {d.vcenter or d.name}: collect it with VEAT Collector to document its clusters, hosts, "
                  "networking and storage.", record=False)
        else:
            self.vcenter(d, vc)
            self.clusters(vc)
            self.hosts(vc)
            self.network(vc)
            self.storage(vc)
            self.access(vc)
        if d.nsx_source:
            self.nsx(d.nsx_source)
        elif d.nsx:
            s.h(2, f"NSX {d.nsx}")
            s.gap(f"No NSX Manager export of {d.nsx}: collect it with VEAT Collector (--source nsx).", record=False)
        for sid in d.avi:
            self.avi(sid)
        for sid in d.dr:
            self.recovery(sid)

    def vcenter(self, d: Domain, vc: int) -> None:
        s = self.s
        s.h(2, f"vCenter {d.vcenter}")
        src = self.m.source(vc)
        r = self.kv_row(None, "cfg_vcenter", vc, ["version", "build", "appliance_type", "host_name", "dns_servers", "dns_mode",
                                                  "search_domains", "ntp_servers", "time_synchronization", "time_zone", "syslog_forwarding",
                                                  "backup_location", "backup_schedule", "backups_kept", "backup_schedule_enabled", "health",
                                                  "ssh_enabled", "fips_mode", "issuer", "valid_to:Certificate valid to",
                                                  "days_to_expiry:Certificate days to expiry"])
        if not r:
            s.kv(None, [("vCenter", src["server"]), ("Version", src["version"])])
        self.tab("SSO topology", "cfg_vcenter_node", ["node", "type", "domain", "replication_partners"], vc)
        self.tab("Licenses", "license", ["name:License", "cost_unit:Unit", "total:Total", "used:Used", "expiration:Expires"], vc)

    def clusters(self, vc: int) -> None:
        s = self.s
        s.h(2, "Clusters")
        cfg = _has(self.cur, "cfg_cluster", [vc])
        if cfg:
            self.tab("Cluster services", "cfg_cluster", ["cluster", "datacenter", "hosts", "ha_enabled", "admission_control_policy",
                                                          "failover_cpu_pct:Failover CPU %", "drs_automation", "drs_migration_threshold:DRS threshold",
                                                          "evc_mode", "vsan_enabled", "image_managed_vlcm:vLCM image"], vc)
            self.tab("vSphere HA", "cfg_cluster", ["cluster", "host_monitoring", "vm_restart_priority", "host_isolation_response",
                                                   "vm_component_protection", "apd_response", "pdl_response", "heartbeat_datastore_policy",
                                                   "proactive_ha"], vc, "ha_enabled")
        else:
            self.tab("Clusters", "cluster_x", ["cluster:Cluster", "datacenter:Datacenter", "hosts:Hosts", "cores:Cores",
                                               "memory_mib:Memory", "ha_enabled:HA", "drs_enabled:DRS", "drs_behavior:DRS automation",
                                               "esx_versions:ESX versions"], vc, "NOT standalone")
        self.tab("Capacity", "cluster_x", ["cluster:Cluster", "hosts:Hosts", "cores:Cores", "memory_mib:Memory", "vms_on:VMs on",
                                           "vcpu_ratio:vCPU:pCore", "cpu_used_pct:CPU used %", "mem_used_pct:Memory used %",
                                           "ds_capacity_mib:Datastore capacity"], vc, "NOT standalone")
        self.tab("Rules", "cfg_cluster_rule", ["cluster", "rule", "type", "members", "enabled", "mandatory"], vc, order="cluster, rule")
        self.tab("VM and host groups", "cfg_cluster_group", ["cluster", "group", "type", "members_count", "members"], vc, order="cluster, \"group\"")
        self.tab("vLCM images", "cfg_cluster_image", ["cluster", "esx_base_image", "vendor_add_on", "solutions", "compliance"], vc)

    def hosts(self, vc: int) -> None:
        s = self.s
        s.h(2, "ESX hosts")
        self.tab("Hardware and version", "host_x", ["host:Host", "cluster:Cluster", "vendor:Vendor", "model:Model", "cpu_model:CPU",
                                                    "num_cores:Cores", "memory_mib:Memory", "esx_version:ESX"], vc, order="cluster, host")
        if _has(self.cur, "cfg_host", [vc]):
            self.tab("Time, name resolution and logging", "cfg_host", ["host", "ntp_servers", "ntp_service", "dns_servers", "search_domains",
                                                                       "syslog_servers"], vc, order="cluster, host")
            self.tab("Security", "cfg_host", ["host", "ssh", "esxi_shell", "lockdown_mode", "account_lock_failures", "tpm_version",
                                              "encryption_state", "valid_to:Certificate valid to", "days_to_expiry:Days"], vc,
                     order="cluster, host")
        else:
            self.tab("Time and name resolution", "host_x", ["host:Host", "ntp_servers:NTP servers", "ntpd_running:NTP running",
                                                            "dns_servers:DNS servers", "domain:Domain"], vc, order="cluster, host")

    def network(self, vc: int) -> None:
        s = self.s
        s.h(2, "Networking")
        if _has(self.cur, "cfg_vds", [vc]):
            self.tab("Distributed switches", "cfg_vds", ["switch", "version", "mtu", "uplinks", "hosts", "network_io_control:NIOC",
                                                         "discovery_protocol", "lacp_groups:LACP"], vc)
            self.tab("Network I/O Control shares", "cfg_vds_traffic", ["switch", "traffic_type", "shares_level", "shares",
                                                                       "reservation_mbit_s", "limit_mbit_s"], vc, order="switch, traffic_type")
        else:
            self.tab("Distributed switches", "dvswitch", ["switch:Switch", "version:Version", "max_mtu:MTU", "host_members:Hosts",
                                                          "cdp_type:Discovery", "lacp_mode:LACP"], vc)
        self.tab("Distributed port groups", "dvport", ["port:Port group", "switch:Switch", "vlan:VLAN", "active_uplink:Active uplinks",
                                                       "standby_uplink:Standby uplinks", "policy:Teaming", "promiscuous:Promiscuous",
                                                       "forged_transmits:Forged transmits"], vc, "NOT coalesce(port_type, '') ILIKE '%uplink%'",
                 order="switch, port")
        svc = ("SELECT v.*, c.services, c.tcp_ip_stack FROM vmk v LEFT JOIN cfg_vmk_service c ON c.source_id = v.source_id "
               "AND c.host = v.host AND c.device = v.device") if _has(self.cur, "cfg_vmk_service", [vc]) else \
              "SELECT v.*, NULL AS services, NULL AS tcp_ip_stack FROM vmk v"
        self.tab("VMkernel adapters", "vmk", ["host:Host", "device:Device", "port_group:Port group", "ip:IP address", "subnet_mask:Mask",
                                              "mtu:MTU", "services:Services", "tcp_ip_stack:TCP/IP stack"], vc, src=svc, order="host, device")
        self.tab("Physical switch neighbours (LLDP/CDP)", "cfg_nic_neighbor", ["host", "physical_nic", "switch", "switch_port", "platform",
                                                                               "vlan", "mtu"], vc, order="host, physical_nic")

    def storage(self, vc: int) -> None:
        s = self.s
        s.h(2, "Storage")
        self.tab("vSAN", "cfg_vsan", ["cluster", "architecture", "deduplication", "compression", "data_at_rest_encryption",
                                      "data_in_transit_encryption", "stretched_or_two_node", "file_service", "health"], vc)
        self.tab("Datastores", "datastore_x", ["name:Datastore", "type:Type", "capacity_mib:Capacity", "free_pct:Free %", "num_hosts:Hosts",
                                               "clusters:Clusters"], vc, "NOT coalesce(is_local, false)", order="type, name")
        self.tab("Storage policies", "cfg_storage_policy", ["policy", "rules", "default"], vc)

    def access(self, vc: int) -> None:
        if not (_has(self.cur, "cfg_role", [vc]) or _has(self.cur, "cfg_permission", [vc])):
            return
        self.s.h(2, "Access")
        self.tab("Roles", "cfg_role", ["role", "system_role", "privileges"], vc, order="system_role DESC, role")
        self.tab("Permissions", "cfg_permission", ["object", "object_type", "principal", "group", "role", "propagate"], vc)

    # -- NSX
    def nsx(self, sid: int) -> None:
        s = self.s
        src = self.m.source(sid)
        s.h(2, f"NSX {src['server']}")
        if sid in self.nsx_done:
            s.p(f"This NSX Manager is shared with domain {self.nsx_done[sid]}, where it is documented.")
            return
        self.nsx_done[sid] = next((d.name for d in self.inst.domains if d.nsx_source == sid), src["server"])
        self.kv_row(None, "nx_manager", sid, ["nsx_version", "manager_nodes", "cluster_status", "cluster_vip", "vip_fqdn", "ntp_servers",
                                              "dns_servers", "syslog_exporters", "backup_enabled", "backup_schedule", "backup_target",
                                              "last_backup", "identity_manager_host", "ldap_identity_sources"])
        self.tab("Manager nodes", "nx_manager_node", ["node", "ip_address", "roles", "status"], sid)
        self.tab("Compute managers", "nx_compute_manager", ["name", "type", "version", "connection", "trust_oidc_provider", "access_level"], sid)
        self.tab("Transport zones", "nx_transport_zone", ["name", "type", "default", "uplink_teaming_policies"], sid)
        self.tab("Uplink profiles", "nx_uplink_profile", ["name", "teaming_policy", "active_uplinks", "standby_uplinks", "transport_vlan",
                                                          "mtu", "lags"], sid)
        self.tab("Transport node profiles", "nx_transport_node_profile", ["profile", "host_switch", "mode", "transport_zones", "uplink_mapping",
                                                                          "tep_addressing", "applied_to_clusters"], sid)
        self.tab("IP pools", "nx_ip_pool", ["pool", "cidr", "gateway", "ranges"], sid)
        self.tab("Host transport nodes", "nx_host_node", ["host", "cluster", "host_switches", "tep_ips", "state"], sid, order="cluster, host")
        s.h(3, "Edges and routing")
        self.tab("Edge clusters", "nx_edge_cluster", ["name", "members", "edge_nodes", "deployment_type"], sid)
        self.tab("Edge nodes", "nx_edge_node", ["edge_node", "edge_cluster", "form_factor", "management_ip", "compute_cluster", "tep_ips",
                                                "uplink_profiles", "state"], sid)
        self.tab("Tier-0 gateways", "nx_tier0", ["name", "type", "ha_mode", "edge_cluster", "bgp_enabled", "local_as", "ecmp",
                                                 "route_redistribution"], sid)
        self.tab("Tier-0 interfaces", "nx_tier0_interface", ["gateway", "interface", "type", "addresses", "edge_node", "segment", "access_vlan",
                                                             "mtu"], sid, order="gateway, interface")
        self.tab("BGP neighbours", "nx_bgp_neighbor", ["gateway", "neighbor", "remote_as", "source_addresses", "bfd", "keep_alive_s",
                                                       "hold_down_s", "route_filters"], sid)
        self.tab("Static routes", "nx_static_route", ["gateway", "network", "next_hops"], sid)
        self.tab("Tier-1 gateways", "nx_tier1", ["name", "tier_0", "edge_cluster", "ha_mode", "route_advertisement"], sid)
        self.tab("NAT rules", "nx_nat_rule", ["gateway", "rule", "action", "source", "destination", "translated", "enabled"], sid,
                 order="gateway, sequence")
        s.h(3, "Networking")
        self.tab("Segments", "nx_segment", ["name", "type", "transport_zone", "connected_to", "vlan_ids", "gateway_subnets"], sid)
        self.tab("Gateway connections", "nx_gateway_connection", ["name", "kind", "tier_0", "vlan", "gateway_addresses"], sid)
        self.tab("IP blocks", "nx_ip_block", ["name", "project", "cidrs", "visibility"], sid)
        self.tab("Projects", "nx_project", ["name", "tier_0s", "edge_clusters", "external_ip_blocks", "external_connections", "vpcs"], sid)
        self.tab("Transit gateways", "nx_transit_gateway", ["project", "name", "default", "transit_subnets", "attachments"], sid)
        self.tab("VPC connectivity profiles", "nx_vpc_profile", ["project", "name", "transit_gateway", "external_ip_blocks",
                                                                 "private_tgw_ip_blocks", "default_outbound_nat"], sid)
        self.tab("VPCs", "nx_vpc", ["project", "name", "private_ips", "connectivity_profile", "load_balancer", "subnets"], sid)
        self.tab("VPC subnets", "nx_vpc_subnet", ["project", "vpc", "subnet", "access_mode", "cidr", "dhcp"], sid, order="project, vpc, subnet")
        s.h(3, "Security")
        self.tab("Distributed firewall policies", "nx_dfw_policy", ["policy", "category", "sequence", "applied_to", "stateful", "rules"], sid,
                 order="category, sequence")
        self.tab("Distributed firewall rules", "nx_dfw_rule", ["policy", "rule", "sources", "destinations", "services", "action", "logged",
                                                               "disabled"], sid, order="category, policy, sequence")
        self.tab("Gateway firewall rules", "nx_gateway_rule", ["policy", "rule", "sources", "destinations", "services", "applied_to",
                                                               "action"], sid, order="category, policy, sequence")
        self.tab("Groups", "nx_group", ["group", "group_type", "criteria"], sid)
        s.h(3, "Operations")
        self.tab("Certificates", "nx_certificate", ["name", "used_by", "issuer", "valid_to", "days_to_expiry", "expiry_state"], sid)
        self.tab("Licenses", "nx_license", ["description", "license_key", "capacity_type", "quantity", "expiry"], sid)
        self.tab("Identity sources", "nx_identity_source", ["name", "type", "domain", "base_dn", "servers"], sid)
        self.tab("Role bindings", "nx_role_binding", ["name", "type", "identity_source", "roles"], sid)

    def avi(self, sid: int) -> None:
        s = self.s
        s.h(2, f"Avi Load Balancer {self.m.source(sid)['server']}")
        self.kv_row(None, "av_controller", sid, ["avi_version", "cluster", "cluster_vip", "controller_nodes", "cluster_state", "dns_servers",
                                                 "ntp_servers", "license_tier", "backup_remote", "backup_schedule", "backup_schedule_enabled",
                                                 "tenants"])
        self.tab("Controller nodes", "av_controller_node", ["node", "ip_address", "role", "state"], sid)
        self.tab("Clouds", "av_cloud", ["cloud", "type", "endpoint", "management_network", "transport_zone", "data_tier_1s", "ipam_profile",
                                        "dns_profile"], sid)
        self.tab("Service Engine groups", "av_se_group", ["se_group", "cloud", "ha_mode", "min_ses", "max_ses", "vcpus_per_se",
                                                          "memory_per_se_mb", "hosts_clusters"], sid)
        self.tab("Service Engines", "av_service_engine", ["service_engine", "se_group", "management_ip", "data_ips", "host", "version",
                                                          "state"], sid)
        self.tab("Virtual services", "av_virtual_service", ["virtual_service", "tenant", "se_group", "vip", "fqdn", "ports", "pool",
                                                            "certificates", "state"], sid)
        self.tab("Pools", "av_pool", ["pool", "tenant", "algorithm", "server_addresses", "default_port", "health_monitors", "state"], sid)
        self.tab("Networks", "av_network", ["network", "cloud", "subnets", "static_ranges", "vrf"], sid)
        self.tab("IPAM and DNS profiles", "av_ipam_dns", ["profile", "type", "usable_networks", "dns_domains"], sid)
        self.tab("VRF contexts", "av_vrf", ["vrf_context", "cloud", "static_routes", "bgp_local_as", "bgp_peers"], sid)
        self.tab("Certificates", "av_certificate", ["certificate", "type", "issuer", "valid_to", "days_to_expiry", "self_signed"], sid)
        self.tab("Authentication profiles", "av_auth_profile", ["profile", "type", "servers", "base_dn"], sid)
        self.tab("Licenses", "av_license", ["license", "tier", "cores", "expiry", "type"], sid)

    def recovery(self, sid: int) -> None:
        s = self.s
        s.h(2, f"VCF Protection and Recovery {self.m.source(sid)['server']}")
        self.kv_row(None, "dr_site", sid, ["site_recovery_server", "site_recovery_version", "build", "server_status", "vcenter",
                                           "vsphere_replication_version", "protection_groups", "recovery_plans", "protected_vms", "replications"])
        self.tab("Pairings", "dr_pairing", ["kind", "local_server", "local_vcenter", "remote_server", "remote_vcenter", "remote_status"], sid)
        self.tab("Inventory mappings", "dr_mapping", ["kind", "protected_site_object", "recovery_site_object"], sid, order="kind, protected_site_object")
        self.tab("Array managers", "dr_array_manager", ["site", "array_manager", "storage_adapter", "status"], sid)
        self.tab("Protection groups", "dr_protection_group", ["protection_group", "replication_type", "vms", "protected_site", "recovery_site",
                                                              "status"], sid)
        self.tab("Recovery plans", "dr_recovery_plan", ["recovery_plan", "protection_groups", "protected_site", "recovery_site", "status"], sid)
        self.tab("Protected VMs", "dr_protected_vm", ["protection_group", "vm", "protection_status", "recovery_priority"], sid,
                 order="protection_group, vm")
        self.tab("Replications", "dr_replication", ["vm", "target_site", "rpo_min", "status", "point_in_time_instances", "quiescing",
                                                    "network_compression", "encryption"], sid)

    # -- appendix
    def appendix(self) -> None:
        s = self.s
        sids = self.inst.sources() + [sid for ids in self.m.fleet.values() for sid in ids]
        s.h(1, "Appendix: findings")
        s.p("The health findings VEAT raised on the sources of this document, one row per check, most severe first, with the "
            "number of objects and the first of them (the Health findings page lists every object).")
        summary = ("SELECT source_id, rule_id, title, category, min(severity_rank) AS severity_rank, "
                   "arg_min(severity, severity_rank) AS severity, count(*) AS objects, "
                   "array_to_string(list(object ORDER BY severity_rank, object)[1:5], ', ') "
                   "|| CASE WHEN count(*) > 5 THEN ', …' ELSE '' END AS examples "
                   "FROM finding_v WHERE list_contains(tracks, 'health') GROUP BY source_id, rule_id, title, category")
        n = self.tab(None, "finding_v", ["severity:Severity", "title:Finding", "category:Area", "objects:Objects", "examples:Objects (first five)"],
                     sids, src=summary, order="severity_rank, objects DESC, title")
        if not n:
            s.p("No findings.")
        vcs = [d.vc_source for d in self.inst.domains if d.vc_source]
        if _has(self.cur, "cfg_dns", vcs):
            s.h(1, "Appendix: DNS lookups")
            s.p("Forward and reverse lookups of the vCenter and ESX host names, made by VEAT Collector from the machine it ran on.")
            self.tab(None, "cfg_dns", ["name", "kind", "address", "forward_lookup", "forward_matches", "reverse_lookup", "reverse_matches"],
                     vcs, order="kind DESC, name")


# --------------------------------------------------------------------------------------------------------- public

def spec(cur: Cur, project: dict[str, Any], settings: dict[str, Any], instance_id: str, m: Model | None = None) -> Spec:
    m = m or model(cur)
    inst = next((i for i in m.instances if i.id == instance_id), None)
    if inst is None:
        raise KeyError(instance_id)
    return Builder(cur, m, inst, project, settings).build()


def outline(cur: Cur, project: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
    """The instances, their domains and sources, and for each the chapters of its document (sections with the number of
    tables and rows) and what is missing."""
    m = model(cur)
    out = []
    for inst in m.instances:
        sp = Builder(cur, m, inst, project, settings).build()
        chapters: list[dict[str, Any]] = []
        for b in sp.blocks:
            if b["t"] == "h" and b["level"] == 1:
                chapters.append({"num": b["num"], "title": b["text"], "sections": [], "tables": 0, "rows": 0, "gaps": 0})
            elif b["t"] == "h" and b["level"] == 2 and chapters:
                chapters[-1]["sections"].append({"num": b["num"], "title": b["text"], "tables": 0, "rows": 0, "gaps": 0})
            elif chapters:
                tgt = [chapters[-1]] + chapters[-1]["sections"][-1:]
                for t in tgt:
                    if b["t"] in ("table", "kv"):
                        t["tables"] += 1
                        t["rows"] += b["total"] if b["t"] == "table" else len(b["items"])
                    elif b["t"] == "gap":
                        t["gaps"] += 1
        out.append({
            "id": inst.id, "name": inst.name, "origin": inst.origin, "version": inst.version, "sddc_manager": inst.sddc_manager,
            "domains": [{"name": d.name, "type": d.type, "vcenter": d.vcenter, "nsx": d.nsx, "status": d.status, "clusters": d.clusters,
                         "vcenter_export": bool(d.vc_source), "nsx_export": bool(d.nsx_source),
                         "configuration": bool(d.vc_source and _has(cur, "cfg_host", [d.vc_source])),
                         "avi": [m.source(x)["server"] for x in d.avi], "recovery": [m.source(x)["server"] for x in d.dr]} for d in inst.domains],
            "sources": [{"kind": m.source(x)["kind"], "label": KIND_LABEL.get(m.source(x)["kind"]), "server": m.source(x)["server"]}
                        for x in inst.sources()],
            "gaps": sp.gaps, "chapters": chapters,
            "tables": sum(c["tables"] for c in chapters), "rows": sum(c["rows"] for c in chapters),
        })
    return {"instances": out,
            "fleet": [{"kind": k, "label": KIND_LABEL[k], "servers": [m.source(x)["server"] for x in ids]} for k, ids in m.fleet.items()],
            "unplaced": [{"kind": s["kind"], "label": KIND_LABEL.get(s["kind"]), "server": s["server"]} for s in m.unplaced]}


def filename(project: dict[str, Any], instance_id: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", f"VEAT-{project.get('name', 'project')}-{instance_id}-as-built").strip("_")
    return f"{base}.docx"


def docx(cur: Cur, project: dict[str, Any], settings: dict[str, Any], instance_id: str) -> bytes:
    from .asbuilt_docx import render  # noqa: PLC0415
    sp = spec(cur, project, settings, instance_id)
    return render(sp, project, settings)

