"""Cluster roles: management, workload compute and workload edge.

Roles are planning input, not derived data. They live in ``cluster_tag``, keyed by vCenter name and cluster
name, so they survive re-analysis and re-imports (source ids change, names do not). A cluster can carry several
roles (a consolidated design runs management and edge on one cluster). Suggestions come from the VMware
appliances found on the cluster and from its name; nothing is tagged until the user says so.
"""

from __future__ import annotations

from typing import Any

import duckdb

from ..store import rows
from . import vcfops

Cur = duckdb.DuckDBPyConnection

TAGS = ("management", "workload_compute", "workload_edge")
LABELS = {"management": "Management", "workload_compute": "Workload compute", "workload_edge": "Workload edge"}

# Appliances that only run in a management domain (edges, service engines, vCLS and the like do not count).
CORE_MGMT = ("vcenter", "nsx_manager", "sddc_manager", "vcf_operations", "vcfms", "license_server", "lifecycle",
             "identity", "automation", "orchestrator", "ops_logs", "ops_networks", "cloud_proxy", "vcf_installer",
             "cloud_builder", "vcd", "avi_controller")
EDGE = ("nsx_edge", "avi_se")

DDL = """CREATE TABLE IF NOT EXISTS cluster_tag (
    vcenter VARCHAR, cluster VARCHAR, tags VARCHAR[], updated_at TIMESTAMP DEFAULT current_timestamp,
    PRIMARY KEY (vcenter, cluster))"""

# Join used by every read model that shows roles; ``c`` is a cluster_x-shaped relation.
JOIN = "LEFT JOIN cluster_tag ct ON ct.vcenter = coalesce(c.vcenter, '') AND ct.cluster = c.cluster"
TAGS_COL = "coalesce(ct.tags, []::VARCHAR[]) AS tags"


def ensure(cur: Cur) -> None:
    cur.execute(DDL)


def _suggest(r: dict[str, Any], vcf: dict[str, Any] | None = None) -> tuple[list[str], str]:
    name = (r["cluster"] or "").lower()
    tags: list[str] = []
    why: list[str] = []
    if vcf and vcf.get("runs_lcm"):
        # The cluster that runs the instance's SDDC Lifecycle is the management domain's management cluster.
        tags.append("management")
        why.append(f"runs the SDDC Lifecycle of VCF instance {vcf['instance']} ({vcf['domain']}, management domain)")
    named_mgmt = any(k in name for k in ("mgmt", "management", "mgt"))
    named_edge = "edge" in name
    if (r["mgmt_vms"] >= 2 or named_mgmt) and "management" not in tags:
        tags.append("management")
        if r["mgmt_vms"]:
            why.append(f"{r['mgmt_vms']} management appliance{'s' if r['mgmt_vms'] != 1 else ''} ({r['mgmt_kinds']})")
        if named_mgmt:
            why.append("name says management")
    if named_edge or (r["edge_vms"] >= 2 and "management" not in tags):
        tags.append("workload_edge")
        why.append("name says edge" if named_edge else f"{r['edge_vms']} NSX Edge / Avi service engine VMs")
    if not tags:
        tags.append("workload_compute")
        if vcf and vcf.get("type") == "Workload":
            why.append(f"in workload domain {vcf['domain']} of VCF instance {vcf['instance']}")
        why.append("no management appliances; runs ordinary workloads" if r["vms"] else "no management appliances")
    elif "management" in tags and r["edge_vms"]:
        why.append(f"also hosts {r['edge_vms']} edge VM{'s' if r['edge_vms'] != 1 else ''}")
    return tags, "; ".join(why)


def listing(cur: Cur) -> list[dict[str, Any]]:
    """Every cluster (standalone hosts excluded) with its roles and a suggestion."""
    core = "[" + ", ".join(f"'{x}'" for x in CORE_MGMT) + "]"
    edge = "[" + ", ".join(f"'{x}'" for x in EDGE) + "]"
    out = rows(cur, f"""
        WITH v AS (
            SELECT source_id, cluster, count(*) FILTER (WHERE NOT template) AS vms,
                   count(*) FILTER (WHERE list_contains({core}, vmw_id) AND NOT template) AS mgmt_vms,
                   count(*) FILTER (WHERE list_contains({edge}, vmw_id) AND NOT template) AS edge_vms,
                   string_agg(DISTINCT vmw_component, ', ' ORDER BY vmw_component)
                       FILTER (WHERE list_contains({core}, vmw_id)) AS mgmt_kinds
            FROM vm_x GROUP BY 1, 2)
        SELECT c.source_id, c.vcenter, c.datacenter, c.cluster, c.hosts, c.cores, c.memory_gib, c.vms_on,
               c.vcpus_on, c.ds_types, r.verdict, {TAGS_COL}, ct.updated_at,
               coalesce(v.vms, 0) AS vms, coalesce(v.mgmt_vms, 0) AS mgmt_vms, coalesce(v.edge_vms, 0) AS edge_vms,
               v.mgmt_kinds
        FROM cluster_x c
        LEFT JOIN cluster_readiness r ON r.source_id = c.source_id AND r.cluster = c.cluster
        LEFT JOIN v ON v.source_id = c.source_id AND v.cluster = c.cluster
        {JOIN}
        WHERE NOT c.standalone
        ORDER BY c.vcenter, c.datacenter, c.cluster""")
    vcf = vcfops.cluster_roles(cur)
    for r in out:
        v = vcf.get((r["source_id"], r["cluster"]))
        r["vcf_domain"] = f"{v['domain']} ({v['type'].lower()}, {v['instance']})" if v else None
        r["suggested"], r["reason"] = _suggest(r, v)
        r["tags"] = [t for t in TAGS if t in (r["tags"] or [])]
    return out


def set_tags(cur: Cur, items: list[dict[str, Any]]) -> int:
    """Replace the roles of the given clusters; an empty list clears them. Unknown clusters raise KeyError."""
    ensure(cur)
    known = {(r[0] or "", r[1]) for r in cur.execute("SELECT vcenter, cluster FROM cluster_x WHERE NOT standalone").fetchall()}
    for it in items:
        key = (it["vcenter"] or "", it["cluster"])
        if key not in known:
            raise KeyError(f"{it['cluster']} ({it['vcenter'] or 'no vCenter'})")
    for it in items:
        tags = [t for t in TAGS if t in set(it["tags"])]
        cur.execute("DELETE FROM cluster_tag WHERE vcenter = ? AND cluster = ?", [it["vcenter"] or "", it["cluster"]])
        if tags:
            cur.execute("INSERT INTO cluster_tag (vcenter, cluster, tags) VALUES (?, ?, ?)",
                        [it["vcenter"] or "", it["cluster"], tags])
    return len(items)


def summary(cur: Cur) -> dict[str, int]:
    """How many clusters carry each role (and how many have none)."""
    r = cur.execute(f"""
        SELECT count(*) FILTER (WHERE list_contains(ct.tags, 'management')),
               count(*) FILTER (WHERE list_contains(ct.tags, 'workload_compute')),
               count(*) FILTER (WHERE list_contains(ct.tags, 'workload_edge')),
               count(*) FILTER (WHERE ct.tags IS NULL OR len(ct.tags) = 0), count(*)
        FROM cluster_x c {JOIN} WHERE NOT c.standalone""").fetchone()
    return dict(zip(("management", "workload_compute", "workload_edge", "untagged", "clusters"), r))
