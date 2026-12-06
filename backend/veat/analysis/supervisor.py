"""vSphere Supervisors and NSX VPCs, from the VEAT Collector sheets (vSupervisor … vIPBlock).

RVTools has none of this; VEAT Collector 1.3+ reads it from vCenter's own vSphere Automation API. Everything here is
empty for an RVTools export and the page, rules and checks that use it simply have nothing to show.

Derived at analysis time:

* ``sv_x``        one row per Supervisor: statuses, Kubernetes version (label and minor as 130 for 1.30), networking
                  (VDS, NSX segments, NSX VPC), load balancer kind, size and usage.
* ``sv_cluster``  Supervisor → cluster (a zonal Supervisor spans several), so findings roll up to clusters.
* ``sv_ns_x``     vSphere Namespaces with their quotas and usage.
* ``sv_svc_x``    Supervisor Services per Supervisor, with a pending upgrade flag.
* ``ipblock_x``   NSX IP blocks with their usage.

Address ranges (CIDRs, ranges, the control plane block) are parsed in Python for the networking checks.
"""

from __future__ import annotations

import ipaddress
import re
from collections import defaultdict
from typing import Any

import duckdb

from ..store import rows
from . import refdata

Cur = duckdb.DuckDBPyConnection

_SQL = r"""
CREATE OR REPLACE TABLE sv_x AS
WITH s AS (
    SELECT s.*, x.vcenter AS vc,
           regexp_extract(coalesce(s.k8s_version, ''), 'v?(\d+)\.(\d+)(\.\d+)?', ['maj', 'mnr', 'pat']) AS kv,
           coalesce(s.load_balancers, '') AS lbs
    FROM sv s LEFT JOIN src_x x ON x.source_id = s.source_id)
SELECT source_id, coalesce(vc, vcenter) AS vcenter, supervisor, supervisor_id,
       upper(coalesce(config_status, '')) AS config_status, upper(coalesce(k8s_status, '')) AS k8s_status,
       k8s_version, nullif(kv.maj || '.' || kv.mnr || kv.pat, '.') AS k8s_label,
       try_cast(kv.maj AS INTEGER) * 100 + try_cast(kv.mnr AS INTEGER) AS k8s_minor,
       nullif(trim(coalesce(available_versions, '')), '') AS available_versions, last_upgraded,
       list_filter(list_transform(string_split(coalesce(clusters, ''), ','), c -> trim(c)), c -> c <> '') AS cluster_list,
       datacenter, nullif(trim(coalesce(zones, '')), '') AS zones, lower(nullif(size, '')) AS size,
       upper(coalesce(network_provider, '')) AS network_provider,
       CASE upper(coalesce(network_provider, ''))
            WHEN 'NSX_VPC' THEN 'NSX VPC' WHEN 'NSXT_CONTAINER_PLUGIN' THEN 'NSX segments' WHEN 'VSPHERE_NETWORK' THEN 'VDS'
            WHEN '' THEN NULL ELSE network_provider END AS networking,
       CASE WHEN regexp_matches(lbs, '(?i)ha_?proxy') THEN 'HAProxy'
            WHEN regexp_matches(lbs, '(?i)\bavi\b|nsx_?alb') THEN 'Avi'
            WHEN regexp_matches(lbs, '(?i)\bflb\b|foundation|native') THEN 'Foundation Load Balancer'
            WHEN lbs <> '' THEN coalesce(nullif(regexp_extract(lbs, '\(([^)]+)\)', 1), ''), 'Other')
            WHEN upper(coalesce(network_provider, '')) IN ('NSXT_CONTAINER_PLUGIN', 'NSX_VPC') THEN 'NSX'
       END AS lb,
       load_balancers, api_endpoint, api_mgmt_endpoint, api_dns_names, cp_network, cp_start_ip, cp_ip_count, cp_gateway,
       primary_wl_network, wl_networks, service_cidr, pod_cidrs, ingress_cidrs, egress_cidrs, ns_subnet_prefix, routed_mode,
       dvs, nsx_edge_cluster, nsx_t0, nsx_project, vpc_profile, default_private_cidrs, cp_storage_policy, image_registry,
       content_libraries, coalesce(vsphere_pods, false) AS vsphere_pods, services_enabled,
       cpu_used_mhz, cpu_capacity_mhz, mem_used_mib, mem_capacity_mib, storage_used_mib, storage_capacity_mib,
       round(100.0 * cpu_used_mhz / nullif(cpu_capacity_mhz, 0), 1) AS cpu_pct,
       round(100.0 * mem_used_mib / nullif(mem_capacity_mib, 0), 1) AS mem_pct,
       round(100.0 * storage_used_mib / nullif(storage_capacity_mib, 0), 1) AS storage_pct,
       coalesce(namespaces, 0) AS namespaces, services, messages
FROM s;

CREATE OR REPLACE TABLE sv_cluster AS
WITH u AS (SELECT source_id, supervisor, unnest(cluster_list) AS cluster FROM sv_x)
SELECT u.source_id, u.supervisor, u.cluster, c.cluster IS NOT NULL AS known, c.datacenter
FROM u LEFT JOIN (SELECT DISTINCT source_id, cluster, datacenter FROM cluster_x) c ON c.source_id = u.source_id AND c.cluster = u.cluster;

CREATE OR REPLACE TABLE sv_ns_x AS
SELECT n.source_id, n.namespace, n.supervisor, n.clusters, upper(coalesce(n.config_status, '')) AS config_status,
       n.description, n.self_service, n.creator, n.cpu_used_mhz, n.mem_used_mib, n.storage_used_mib,
       nullif(n.cpu_limit_mhz, 0) AS cpu_limit_mhz, nullif(n.mem_limit_mib, 0) AS mem_limit_mib,
       nullif(n.storage_limit_mib, 0) AS storage_limit_mib,
       round(100.0 * n.cpu_used_mhz / nullif(n.cpu_limit_mhz, 0), 1) AS cpu_pct,
       round(100.0 * n.mem_used_mib / nullif(n.mem_limit_mib, 0), 1) AS mem_pct,
       round(100.0 * n.storage_used_mib / nullif(n.storage_limit_mib, 0), 1) AS storage_pct,
       n.storage_policies, n.vm_classes, n.content_libraries, n.zones, n.network_provider, n.networks, n.vpc,
       n.vpc_private_cidrs, n.default_subnet_size, n.access, n.messages
FROM sv_namespace n;

CREATE OR REPLACE TABLE sv_svc_x AS
SELECT source_id, service, service_id, upper(coalesce(state, '')) AS state, description, versions, nullif(supervisor, '') AS supervisor,
       installed_version, desired_version, upper(coalesce(config_status, '')) AS config_status,
       coalesce(nullif(installed_version, '') <> nullif(desired_version, ''), false) AS pending
FROM sv_service;

CREATE OR REPLACE TABLE ipblock_x AS
SELECT source_id, ip_block, project, kind, nsx_path, cidrs, ranges, used_ips, available_ips, available_ranges, vpc_profiles,
       used_ips + available_ips AS total_ips,
       round(100.0 * used_ips / nullif(used_ips + available_ips, 0), 1) AS used_pct
FROM nsx_ip_block;
"""


def build(cur: Cur) -> None:
    cur.execute(_SQL)


def present(cur: Cur) -> bool:
    """Does the project hold any Supervisor or VPC data?"""
    try:
        return bool(cur.execute(
            "SELECT (SELECT count(*) FROM sv) + (SELECT count(*) FROM nsx_vpc) + (SELECT count(*) FROM nsx_project)").fetchone()[0])
    except duckdb.Error:
        return False


# ---- Kubernetes windows ----------------------------------------------------------------------------------------

def minor_num(label: str) -> int | None:
    m = re.match(r"v?(\d+)\.(\d+)", str(label or "").strip())
    return int(m.group(1)) * 100 + int(m.group(2)) if m else None


def minor_label(num: int | None) -> str:
    return f"{num // 100}.{num % 100}" if num else "?"


def k8s_window(release_id: str) -> tuple[int, int] | None:
    """(lowest, highest) Supervisor Kubernetes minor the target VCF release's vCenter supports, as 130 for 1.30."""
    versions = refdata.supervisor_rules().get("k8s_by_release", {}).get(release_id)
    nums = [n for n in (minor_num(v) for v in versions or []) if n]
    return (min(nums), max(nums)) if nums else None


def available_minors(text: str | None) -> list[int]:
    return sorted({n for n in (minor_num(v) for v in (text or "").split(",")) if n})


# ---- address ranges ------------------------------------------------------------------------------------------------

_V4 = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def parse_ranges(text: str | None) -> list[tuple[str, int, int]]:
    """'10.0.0.0/24, 10.1.0.10-10.1.0.20, 10.2.0.5 +16, 10.3.0.9' → [(text, first, last)] (IPv4 only)."""
    out = []
    for part in (text or "").split(","):
        p = part.strip()
        if not p:
            continue
        try:
            if "/" in p:
                n = ipaddress.ip_network(p, strict=False)
                if n.version == 4:
                    out.append((str(n), int(n.network_address), int(n.broadcast_address)))
            elif "-" in p:
                a, b = (x.strip() for x in p.split("-", 1))
                if _V4.match(a) and _V4.match(b):
                    lo, hi = int(ipaddress.IPv4Address(a)), int(ipaddress.IPv4Address(b))
                    out.append((p, min(lo, hi), max(lo, hi)))
            elif "+" in p:
                a, n = (x.strip() for x in p.split("+", 1))
                if _V4.match(a) and n.isdigit():
                    lo = int(ipaddress.IPv4Address(a))
                    out.append((p, lo, lo + max(int(n), 1) - 1))
            elif _V4.match(p):
                lo = int(ipaddress.IPv4Address(p))
                out.append((p, lo, lo))
        except ValueError:
            continue
    return out


# Roles: 'internal' never leaves the Supervisor or VPC (service, pod and private CIDRs); 'routed' is reachable from the
# physical network (ingress, egress, external IP blocks); 'workload' / 'control' sit on a port group whose VMs (VKS
# nodes, control plane VMs) legitimately use those addresses.
def ranges(cur: Cur) -> list[dict[str, Any]]:
    """Every IPv4 range the Supervisors and VPCs use, one row each, with its owner, kind and role."""
    if not present(cur):
        return []
    out: list[dict[str, Any]] = []

    def add(r: dict[str, Any], owner_kind: str, owner: str, kind: str, role: str, text: str | None) -> None:
        for t, lo, hi in parse_ranges(text):
            out.append({"source_id": r["source_id"], "vcenter": r.get("vcenter"), "owner_kind": owner_kind, "owner": owner,
                        "supervisor": r.get("supervisor"), "kind": kind, "role": role, "range": t, "first": lo, "last": hi,
                        "size": hi - lo + 1, "datacenter": r.get("datacenter")})

    for s in rows(cur, "SELECT * FROM sv_x ORDER BY source_id, supervisor"):
        name = s["supervisor"]
        add(s, "Supervisor", name, "Service CIDR", "internal", s["service_cidr"])
        add(s, "Supervisor", name, "Pod CIDR", "internal", s["pod_cidrs"])
        add(s, "Supervisor", name, "Ingress CIDR", "routed", s["ingress_cidrs"])
        add(s, "Supervisor", name, "Egress CIDR", "routed", s["egress_cidrs"])
        add(s, "Supervisor", name, "Default private CIDR", "internal", s["default_private_cidrs"])
        if s["cp_start_ip"] and _V4.match(s["cp_start_ip"].strip()):
            add(s, "Supervisor", name, "Control plane range", "control", f"{s['cp_start_ip'].strip()} +{s['cp_ip_count'] or 5}")
        for lb in re.findall(r"VIPs ([^ ]+(?: ?, ?[^ ]+)*)", s["load_balancers"] or ""):
            add(s, "Supervisor", name, "Load balancer VIPs", "routed", lb)
    seen = {(r["source_id"], r["supervisor"], r["range"]) for r in out}
    for n in rows(cur, "SELECT n.*, s.vcenter, s.datacenter FROM sv_net n LEFT JOIN sv_x s USING (source_id, supervisor)"):
        name = n["supervisor"]
        for kind, role, text in (("Workload network range", "workload", n["address_ranges"]),
                                 ("Namespace network CIDR", "internal", n["ns_cidrs"]),
                                 ("Ingress CIDR", "routed", n["ingress_cidrs"]), ("Egress CIDR", "routed", n["egress_cidrs"])):
            for t, lo, hi in parse_ranges(text):
                if (n["source_id"], name, t) in seen:        # pod CIDRs = namespace network CIDRs; ingress/egress repeat
                    continue
                seen.add((n["source_id"], name, t))
                out.append({"source_id": n["source_id"], "vcenter": n["vcenter"], "owner_kind": "Supervisor", "owner": name,
                            "supervisor": name, "kind": kind, "role": role, "range": t, "first": lo, "last": hi,
                            "size": hi - lo + 1, "datacenter": n["datacenter"], "network": n["network"],
                            "port_group": n["port_group"]})
    for v in rows(cur, "SELECT v.*, x.vcenter FROM nsx_vpc v LEFT JOIN src_x x USING (source_id)"):
        add(v, "VPC", v["vpc"], "VPC private CIDR", "internal", v["private_cidrs"])
    for n in rows(cur, "SELECT n.*, s.vcenter, s.datacenter FROM sv_ns_x n LEFT JOIN sv_x s USING (source_id, supervisor) WHERE n.vpc_private_cidrs <> ''"):
        for t, lo, hi in parse_ranges(n["vpc_private_cidrs"]):
            if any(r["owner_kind"] == "VPC" and r["source_id"] == n["source_id"] and r["owner"] == n["vpc"] and r["range"] == t for r in out):
                continue
            out.append({"source_id": n["source_id"], "vcenter": n["vcenter"], "owner_kind": "VPC", "owner": n["vpc"] or n["namespace"],
                        "supervisor": n["supervisor"], "kind": "VPC private CIDR", "role": "internal", "range": t, "first": lo,
                        "last": hi, "size": hi - lo + 1, "datacenter": n["datacenter"]})
    for b in rows(cur, "SELECT b.*, x.vcenter FROM ipblock_x b LEFT JOIN src_x x USING (source_id)"):
        role = "internal" if "private" in (b["kind"] or "").lower() else "routed"
        kind = f"{b['kind'] or 'IP'} IP block"
        add(b, "IP block", b["ip_block"], kind, role, ", ".join(x for x in (b["cidrs"], b["ranges"]) if x))
    return out


# ---- read models ---------------------------------------------------------------------------------------------------

def cluster_map(cur: Cur) -> dict[tuple[int, str], list[dict[str, Any]]]:
    """(source_id, cluster) → the Supervisors running on that cluster, for topology and cluster pages."""
    out: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    if not present(cur):
        return out
    for r in rows(cur, """
        SELECT c.source_id, c.cluster, s.supervisor, s.k8s_label, s.networking, s.lb, s.config_status, s.k8s_status, s.size,
               s.namespaces, len(s.cluster_list) AS clusters
        FROM sv_cluster c JOIN sv_x s USING (source_id, supervisor) ORDER BY s.supervisor"""):
        out[(r.pop("source_id"), r.pop("cluster"))].append(r)
    return out


def detected_size(cur: Cur, clusters: list[tuple[int, str]]) -> dict[str, Any] | None:
    """The size of the Supervisor running on any of ``clusters`` (largest first), for the sizing default."""
    if not clusters or not present(cur):
        return None
    order = {"tiny": 0, "small": 1, "medium": 2, "large": 3}
    hits = rows(cur, """
        SELECT c.source_id, c.cluster, s.supervisor, s.size FROM sv_cluster c JOIN sv_x s USING (source_id, supervisor)
        WHERE s.size IS NOT NULL""")
    hits = [h for h in hits if (h["source_id"], h["cluster"]) in set(clusters) and h["size"] in order]
    if not hits:
        return None
    best = max(hits, key=lambda h: order[h["size"]])
    return {"size": best["size"], "supervisor": best["supervisor"], "cluster": best["cluster"]}


def resolve_size(cur: Cur, requested: str | None, clusters: list[tuple[int, str]]) -> tuple[str, dict[str, Any] | None]:
    """'detected' (or nothing) → the size of the Supervisor found on ``clusters``, else the reference default."""
    detected = detected_size(cur, clusters)
    if requested and requested != "detected":
        return requested, detected
    return (detected["size"] if detected else refdata.supervisor_sizing()["default_size"]), detected


def management_clusters(cur: Cur) -> list[tuple[int, str]]:
    """Clusters tagged Management (Plan › Cluster roles)."""
    try:
        return [(r["source_id"], r["cluster"]) for r in rows(cur, """
            SELECT DISTINCT c.source_id, c.cluster FROM cluster_x c
            JOIN cluster_tag t ON t.vcenter = coalesce(c.vcenter, '') AND t.cluster = c.cluster
            WHERE list_contains(t.tags, 'management')""")]
    except duckdb.Error:
        return []


def by_source(cur: Cur) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    if not present(cur):
        return out
    for r in rows(cur, "SELECT * FROM sv_x ORDER BY supervisor"):
        out[r["source_id"]].append(r)
    return out


def overview(cur: Cur, release_id: str | None = None) -> dict[str, Any]:
    """Everything the Supervisors & VPCs page shows."""
    if not present(cur):
        return {"present": False}
    window = k8s_window(release_id) if release_id else None
    sups = rows(cur, """
        SELECT s.*, (SELECT count(*) FROM sv_ns_x n WHERE n.source_id = s.source_id AND n.supervisor = s.supervisor
                     AND n.config_status = 'ERROR') AS ns_errors,
               (SELECT count(*) FROM sv_svc_x v WHERE v.source_id = s.source_id AND v.supervisor = s.supervisor) AS service_count,
               (SELECT count(*) FROM finding_v f WHERE f.object_type = 'supervisor' AND f.source_id = s.source_id
                     AND f.object = s.supervisor) AS findings
        FROM sv_x s ORDER BY s.vcenter, s.supervisor""")
    for s in sups:
        s["available"] = [minor_label(n) for n in available_minors(s["available_versions"])]
        s["in_window"] = None if not (window and s["k8s_minor"]) else window[0] <= s["k8s_minor"] <= window[1]
        s["window_side"] = None if s["in_window"] is not False else "below" if s["k8s_minor"] < window[0] else "above"
        s["clusters"] = s.pop("cluster_list") or []
    nets = rows(cur, "SELECT n.*, s.vcenter FROM sv_net n LEFT JOIN sv_x s USING (source_id, supervisor) ORDER BY n.supervisor, NOT coalesce(n.is_primary, false), n.network")
    namespaces = rows(cur, "SELECT n.*, s.vcenter FROM sv_ns_x n LEFT JOIN sv_x s USING (source_id, supervisor) ORDER BY n.supervisor, n.namespace")
    for n in namespaces:
        n["no_limits"] = [k for k, v in (("CPU", n["cpu_limit_mhz"]), ("memory", n["mem_limit_mib"]), ("storage", n["storage_limit_mib"])) if not v]
    services = rows(cur, "SELECT v.*, x.vcenter FROM sv_svc_x v LEFT JOIN src_x x USING (source_id) ORDER BY v.service, v.supervisor NULLS LAST")
    vmclasses = rows(cur, "SELECT c.*, x.vcenter FROM sv_vmclass c LEFT JOIN src_x x USING (source_id) ORDER BY c.vm_class")
    zones = rows(cur, "SELECT z.*, x.vcenter FROM sv_zone z LEFT JOIN src_x x USING (source_id) ORDER BY z.zone")
    projects = rows(cur, "SELECT p.*, x.vcenter FROM nsx_project p LEFT JOIN src_x x USING (source_id) ORDER BY p.project")
    vpcs = rows(cur, "SELECT v.*, x.vcenter FROM nsx_vpc v LEFT JOIN src_x x USING (source_id) ORDER BY v.project, v.vpc")
    subnets = rows(cur, "SELECT s.*, x.vcenter FROM nsx_vpc_subnet s LEFT JOIN src_x x USING (source_id) ORDER BY s.project, s.vpc, s.subnet")
    profiles = rows(cur, "SELECT p.*, x.vcenter FROM nsx_vpc_profile p LEFT JOIN src_x x USING (source_id) ORDER BY p.project, p.profile")
    blocks = rows(cur, "SELECT b.*, x.vcenter FROM ipblock_x b LEFT JOIN src_x x USING (source_id) ORDER BY b.project, b.kind, b.ip_block")
    rules = refdata.supervisor_rules()
    k8s = [minor_label(n) for n in sorted({s["k8s_minor"] for s in sups if s["k8s_minor"]})]
    return {
        "present": True,
        "summary": {
            "supervisors": len(sups), "clusters": len({(s["source_id"], c) for s in sups for c in s["clusters"]}),
            "zonal": sum(1 for s in sups if len(s["clusters"]) > 1), "namespaces": len(namespaces),
            "namespace_errors": sum(1 for n in namespaces if n["config_status"] == "ERROR"),
            "namespaces_without_limits": sum(1 for n in namespaces if n["no_limits"]),
            "services": len({v["service_id"] for v in services}), "services_pending": sum(1 for v in services if v["pending"]),
            "vm_classes": len(vmclasses), "zones": len(zones), "projects": len(projects), "vpcs": len(vpcs),
            "vpc_subnets": len(subnets), "ip_blocks": len(blocks),
            "ip_block_max_pct": max((b["used_pct"] or 0 for b in blocks), default=None) if blocks else None,
            "unhealthy": sum(1 for s in sups if (s["config_status"] and s["config_status"] != "RUNNING")
                             or (s["k8s_status"] and s["k8s_status"] != "READY")),
            "kubernetes": k8s, "networking": sorted({s["networking"] for s in sups if s["networking"]}),
            "load_balancers": sorted({s["lb"] for s in sups if s["lb"]}),
        },
        "window": {"release": release_id, "lowest": minor_label(window[0]), "highest": minor_label(window[1])} if window else None,
        "notes": {"haproxy": rules.get("haproxy"), "nsx_segments": rules.get("nsx_segments")},
        "supervisors": sups, "networks": nets, "namespaces": namespaces, "services": services, "vm_classes": vmclasses,
        "zones": zones, "projects": projects, "vpcs": vpcs, "subnets": subnets, "profiles": profiles, "ip_blocks": blocks,
        "ranges": [{k: v for k, v in r.items() if k not in ("first", "last")} for r in ranges(cur)],
    }
