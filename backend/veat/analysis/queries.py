"""Read models for the UI: every function is one or a few aggregate queries."""

from __future__ import annotations

import math
import re
from typing import Any

import duckdb

from ..store import one, rows
from . import hcl, refdata, supervisor

Cur = duckdb.DuckDBPyConnection

_CLUSTER_COLS = """
    c.source_id, c.vcenter, c.datacenter, c.cluster, c.standalone, c.hosts, c.hosts_active, c.sockets, c.cores,
    c.licensed_cores, c.memory_gib, c.vms_all, c.vms_on, c.vcpus_on, round(c.vram_on_mib / 1024) AS vram_on_gib,
    c.vcpu_ratio, c.mem_ratio, c.cpu_used_pct, c.mem_used_pct, c.n1_cpu_pct, c.n1_mem_pct,
    c.max_host_cores, round(c.max_host_mem_mib / 1024) AS max_host_mem_gib,
    c.esx_versions, c.esx_builds, c.cpu_models, c.cpu_families, c.hardware, c.ha_enabled, c.admission_control,
    c.drs_enabled, c.drs_behavior, c.datastores, c.ds_types, c.ds_used_pct,
    round(c.ds_capacity_mib / 1048576, 2) AS ds_capacity_tib, round(c.ds_used_mib / 1048576, 2) AS ds_used_tib,
    c.min_vds, c.max_vss, c.max_nic_mbps, c.gpus, c.gpu_hosts, c.gpu_models, r.verdict, r.blockers, r.vm_blockers, r.remediations, r.reviews,
    coalesce(ct.tags, []::VARCHAR[]) AS tags
"""
_CLUSTER_FROM = ("FROM cluster_x c LEFT JOIN cluster_readiness r ON r.source_id = c.source_id AND r.cluster = c.cluster "
                 "LEFT JOIN cluster_tag ct ON ct.vcenter = coalesce(c.vcenter, '') AND ct.cluster = c.cluster")


def clusters(cur: Cur) -> list[dict]:
    out = rows(cur, f"SELECT {_CLUSTER_COLS} {_CLUSTER_FROM} ORDER BY c.standalone, c.datacenter, c.cluster")
    sv = supervisor.cluster_map(cur)
    for c in out:
        c["supervisors"] = sv.get((c["source_id"], c["cluster"]), [])
    return out


def _dist(cur: Cur, sql: str) -> list[dict]:
    return rows(cur, sql)


def overview(cur: Cur) -> dict[str, Any]:
    totals = one(cur, """
        SELECT (SELECT count(*) FROM source WHERE kind = 'vcenter') AS vcenters,
               (SELECT count(DISTINCT (source_id, datacenter)) FROM host_x) AS datacenters,
               (SELECT count(*) FROM cluster_x WHERE NOT standalone) AS clusters,
               h.hosts, h.sockets, h.cores, h.memory_gib, h.cpu_used_pct, h.mem_used_pct, h.licensed_cores,
               v.vms, v.vms_on, v.templates, v.vcpus_on, v.vram_on_gib, v.provisioned_tib, v.in_use_tib,
               d.datastores, d.ds_capacity_tib, d.ds_used_tib, d.ds_used_pct,
               s.snapshots, s.snapshot_gib
        FROM (SELECT count(*) AS hosts, sum(num_cpu) AS sockets, sum(num_cores) AS cores, round(sum(memory_mib) / 1024) AS memory_gib,
                     round(100 * sum(cpu_used_mhz) / nullif(sum(cpu_mhz), 0), 1) AS cpu_used_pct,
                     round(100 * sum(mem_used_mib) / nullif(sum(memory_mib), 0), 1) AS mem_used_pct,
                     sum(licensed_cores) AS licensed_cores FROM host_x) h,
             (SELECT count(*) FILTER (WHERE NOT template) AS vms, count(*) FILTER (WHERE is_on) AS vms_on,
                     count(*) FILTER (WHERE template) AS templates, coalesce(sum(cpus) FILTER (WHERE is_on), 0) AS vcpus_on,
                     round(coalesce(sum(memory_mib) FILTER (WHERE is_on), 0) / 1024) AS vram_on_gib,
                     round(coalesce(sum(provisioned_mib), 0) / 1048576, 1) AS provisioned_tib,
                     round(coalesce(sum(in_use_mib), 0) / 1048576, 1) AS in_use_tib FROM vm_x) v,
             (SELECT count(*) AS datastores, round(coalesce(sum(capacity_mib), 0) / 1048576, 1) AS ds_capacity_tib,
                     round(coalesce(sum(in_use_mib), 0) / 1048576, 1) AS ds_used_tib,
                     round(100 * sum(in_use_mib) / nullif(sum(capacity_mib), 0), 1) AS ds_used_pct FROM datastore_x WHERE coalesce(accessible, true)) d,
             (SELECT count(*) AS snapshots, round(coalesce(sum(size_total_mib), 0) / 1024) AS snapshot_gib FROM vm_snapshot) s
    """)
    totals["vcpu_ratio"] = round(totals["vcpus_on"] / totals["cores"], 2) if totals.get("cores") else None
    totals["mem_ratio"] = round(totals["vram_on_gib"] / totals["memory_gib"], 2) if totals.get("memory_gib") else None
    return {
        "totals": totals,
        "sources": rows(cur, "SELECT id, filename, vcenter, vcenter_version, rvtools_version, exported_at, imported_at, size_bytes FROM source ORDER BY id"),
        "severity": {r["severity"]: r["n"] for r in rows(cur,
            "SELECT severity, count(*) AS n FROM finding_v WHERE list_contains(tracks, 'health') GROUP BY 1")},
        "readiness": {
            "findings": {r["readiness"]: r["n"] for r in rows(cur,
                "SELECT readiness, count(*) AS n FROM finding_v WHERE readiness IS NOT NULL GROUP BY 1")},
            "clusters": {r["verdict"]: r["n"] for r in rows(cur,
                "SELECT r.verdict, count(*) AS n FROM cluster_readiness r JOIN cluster_x c USING (source_id, cluster) WHERE NOT c.standalone GROUP BY 1")},
            "hosts": {r["verdict"]: r["n"] for r in rows(cur, "SELECT verdict, count(*) AS n FROM host_readiness GROUP BY 1")},
        },
        "compat": {r["status"]: r["n"] for r in rows(cur, "SELECT cpu_status AS status, count(*) AS n FROM host_x GROUP BY 1")},
        "top_rules": rows(cur, """
            SELECT rule_id, title, category, min(severity_rank) AS severity_rank, arg_min(severity, severity_rank) AS severity, count(*) AS n
            FROM finding_v WHERE list_contains(tracks, 'health') AND severity_rank <= 2
            GROUP BY rule_id, title, category ORDER BY severity_rank, n DESC LIMIT 10"""),
        "categories": rows(cur, """
            SELECT category, count(*) FILTER (WHERE severity = 'critical') AS critical, count(*) FILTER (WHERE severity = 'high') AS high,
                   count(*) FILTER (WHERE severity = 'medium') AS medium, count(*) FILTER (WHERE severity = 'low') AS low,
                   count(*) FILTER (WHERE severity = 'info') AS info
            FROM finding_v WHERE list_contains(tracks, 'health') GROUP BY 1 ORDER BY critical DESC, high DESC, medium DESC"""),
        "os_families": _dist(cur, "SELECT os_family AS name, count(*) AS n FROM vm_x WHERE NOT template GROUP BY 1 ORDER BY n DESC"),
        "esx_versions": _dist(cur, "SELECT esx_label AS name, esx_major AS major, count(*) AS n, any_value(esx_eogs) AS eogs FROM host_x GROUP BY 1, 2 ORDER BY max(esx_num) DESC, 1 DESC"),
        "cpu_generations": _dist(cur, """SELECT coalesce(cpu_family, 'Unclassified') AS name, any_value(cpu_codename) AS codename,
                                                any_value(cpu_status) AS status, count(*) AS n, sum(num_cores) AS cores
                                         FROM host_x GROUP BY 1 ORDER BY n DESC"""),
        "hw_versions": _dist(cur, "SELECT hw_version AS name, count(*) AS n FROM vm_x WHERE NOT template GROUP BY 1 ORDER BY 1 DESC NULLS LAST"),
        "power": _dist(cur, "SELECT CASE WHEN template THEN 'template' ELSE lower(powerstate) END AS name, count(*) AS n FROM vm_x GROUP BY 1 ORDER BY n DESC"),
        "tools": _dist(cur, "SELECT coalesce(tools_status, 'unknown') AS name, count(*) AS n FROM vm_x WHERE is_on GROUP BY 1 ORDER BY n DESC"),
        "vm_sizes": _dist(cur, """
            SELECT CASE WHEN cpus <= 2 AND memory_mib <= 8192 THEN 'Small (≤2 vCPU, ≤8 GiB)'
                        WHEN cpus <= 4 AND memory_mib <= 16384 THEN 'Medium (≤4 vCPU, ≤16 GiB)'
                        WHEN cpus <= 8 AND memory_mib <= 65536 THEN 'Large (≤8 vCPU, ≤64 GiB)'
                        WHEN cpus <= 16 AND memory_mib <= 131072 THEN 'X-Large (≤16 vCPU, ≤128 GiB)'
                        ELSE 'Monster (>16 vCPU or >128 GiB)' END AS name,
                   count(*) AS n, sum(cpus) AS vcpus, round(sum(memory_mib) / 1024) AS vram_gib,
                   min(CASE WHEN cpus <= 2 AND memory_mib <= 8192 THEN 1 WHEN cpus <= 4 AND memory_mib <= 16384 THEN 2
                            WHEN cpus <= 8 AND memory_mib <= 65536 THEN 3 WHEN cpus <= 16 AND memory_mib <= 131072 THEN 4 ELSE 5 END) AS ord
            FROM vm_x WHERE NOT template GROUP BY 1 ORDER BY ord"""),
        "clusters": clusters(cur),
    }


def topology(cur: Cur) -> dict[str, Any]:
    """Flat cluster and host lists; the UI nests vCenter > datacenter > cluster > host."""
    return {
        "clusters": clusters(cur),
        "hosts": rows(cur, """
            SELECT h.source_id, h.source_vcenter AS vcenter, h.datacenter, h.cluster, h.host, h.vendor, h.model, h.cpu_model,
                   h.cpu_family, h.cpu_codename, h.cpu_status, h.cpu_status_vcf, h.num_cpu AS sockets, h.num_cores AS cores,
                   h.memory_gib, h.cpu_usage_pct, h.memory_usage_pct, h.vms_on, h.vms_all, h.vcpus_on, h.vcpu_ratio,
                   h.esx_label, h.esx_major, h.esx_build, h.esx_eogs, h.maintenance_mode, h.nics, h.nics_10g, h.max_nic_mbps,
                   h.nic_drivers, h.nic_models, h.hba_drivers, h.gpus, h.gpu_models, h.gpu_modes, h.gpu_memory_mib, h.gpu_vms,
                   h.vds_count, h.vss_count, h.uptime_days, r.verdict, r.blockers, r.remediations, r.reviews,
                   coalesce(f.critical, 0) AS critical, coalesce(f.high, 0) AS high
            FROM host_x h
            LEFT JOIN host_readiness r ON r.source_id = h.source_id AND r.host = h.host
            LEFT JOIN (SELECT source_id, host, count(*) FILTER (WHERE severity = 'critical') AS critical,
                              count(*) FILTER (WHERE severity = 'high') AS high
                       FROM finding_v WHERE object_type = 'host' AND list_contains(tracks, 'health') GROUP BY 1, 2) f
                   ON f.source_id = h.source_id AND f.host = h.host
            ORDER BY h.datacenter, h.cluster, h.host"""),
    }


def cluster_detail(cur: Cur, source_id: int, cluster: str) -> dict[str, Any] | None:
    p = [source_id, cluster]
    head = one(cur, f"SELECT {_CLUSTER_COLS} {_CLUSTER_FROM} WHERE c.source_id = ? AND c.cluster = ?", p)
    if not head:
        return None
    head["supervisors"] = supervisor.cluster_map(cur).get((source_id, cluster), [])
    return {
        "cluster": head,
        "hosts": rows(cur, """
            SELECT h.host, h.vendor, h.model, h.cpu_model, h.cpu_family, h.cpu_status, h.cpu_status_vcf, h.num_cpu AS sockets,
                   h.num_cores AS cores, h.memory_gib, h.cpu_usage_pct, h.memory_usage_pct, h.vms_on, h.vcpus_on, h.esx_label,
                   h.esx_build, h.maintenance_mode, h.nics, h.nics_10g, h.max_nic_mbps, h.nic_drivers, h.nic_models, h.hba_drivers,
                   h.gpus, h.gpu_models, h.gpu_modes, h.uptime_days, r.verdict
            FROM host_x h LEFT JOIN host_readiness r ON r.source_id = h.source_id AND r.host = h.host
            WHERE h.source_id = ? AND h.cluster = ? ORDER BY h.host""", p),
        "datastores": rows(cur, """
            SELECT d.name, d.type, d.capacity_gib, d.free_gib, d.used_pct, d.prov_ratio, d.num_hosts, d.vms_total, d.is_local,
                   d.accessible, list(DISTINCT dh.host ORDER BY dh.host) AS hosts
            FROM datastore_x d JOIN ds_host dh ON dh.source_id = d.source_id AND dh.datastore = d.name
            JOIN host_x h ON h.source_id = dh.source_id AND h.host = dh.host
            WHERE h.source_id = ? AND h.cluster = ? GROUP BY ALL ORDER BY d.is_local, d.name""", p),
        "switches": rows(cur, """
            SELECT 'VDS' AS kind, d.switch AS name, s.version, s.max_mtu AS mtu, list(DISTINCT d.host ORDER BY d.host) AS hosts
            FROM dvs_host d JOIN host_x h ON h.source_id = d.source_id AND h.host = d.host
            LEFT JOIN dvswitch s ON s.source_id = d.source_id AND s.switch = d.switch
            WHERE h.source_id = $1 AND h.cluster = $2 GROUP BY ALL
            UNION ALL
            SELECT 'VSS', v.switch, NULL, max(v.mtu), list(DISTINCT v.host ORDER BY v.host)
            FROM vswitch v JOIN host_x h ON h.source_id = v.source_id AND h.host = v.host
            WHERE h.source_id = $1 AND h.cluster = $2 GROUP BY v.switch ORDER BY 1, 2""", p),
        "findings": rows(cur, """
            SELECT rule_id, title, severity, readiness, count(*) AS n, min(severity_rank) AS severity_rank
            FROM finding_v WHERE source_id = ? AND (cluster = ? OR (object_type = 'supervisor' AND object IN
                 (SELECT supervisor FROM sv_cluster WHERE source_id = $1 AND cluster = $2)))
            GROUP BY ALL ORDER BY severity_rank, n DESC LIMIT 40""", p),
        "vm_summary": one(cur, """
            SELECT count(*) FILTER (WHERE NOT template) AS vms, count(*) FILTER (WHERE is_on) AS vms_on,
                   coalesce(sum(cpus) FILTER (WHERE is_on), 0) AS vcpus, round(coalesce(sum(memory_mib) FILTER (WHERE is_on), 0) / 1024) AS vram_gib,
                   round(coalesce(sum(in_use_mib), 0) / 1048576, 2) AS in_use_tib
            FROM vm_x WHERE source_id = ? AND cluster = ?""", p),
        "os": rows(cur, "SELECT os_family AS name, count(*) AS n FROM vm_x WHERE source_id = ? AND cluster = ? AND NOT template GROUP BY 1 ORDER BY n DESC", p),
        "adapters": rows(cur, """
            SELECT 'NIC' AS kind, host, device, driver, model, vendor, pci_ids, pci, speed_mbps, switch,
                   hcl_status, hcl_status_vcf, hcl_model, hcl_releases, hcl_match
            FROM host_nic_x WHERE source_id = $1 AND cluster = $2
            UNION ALL
            SELECT 'HBA', host, device, driver, model, NULL, NULL, pci, NULL, hba_type,
                   hcl_status, hcl_status_vcf, hcl_model, hcl_releases, hcl_match
            FROM host_hba_x WHERE source_id = $1 AND cluster = $2
            ORDER BY host, kind DESC, device""", p),
        "gpus": rows(cur, """
            SELECT host, pci, model, vendor, pci_ids, mode, graphics_type, configured_type, memory_mib, pt_enabled, pt_active,
                   sriov_vfs, num_vms, vms, assignment_policy, host_vgpu_profiles,
                   hcl_status, hcl_status_vcf, hcl_model, hcl_releases, hcl_match
            FROM host_gpu_x WHERE source_id = ? AND cluster = ? ORDER BY host, pci""", p),
    }


_GPU_STATUS_ORDER = "CASE any_value(hcl_status_vcf) WHEN 'not_listed' THEN 0 WHEN 'no_match' THEN 1 WHEN 'listed' THEN 3 ELSE 2 END"


def gpus(cur: Cur) -> dict[str, Any]:
    """Explore › GPUs: the physical GPUs of the hosts and the GPU devices of the VMs (VEAT Collector 1.6+)."""
    summary = one(cur, """
        SELECT (SELECT count(*) FROM host_gpu_x) AS gpus,
               (SELECT count(DISTINCT (source_id, host)) FROM host_gpu_x) AS hosts,
               (SELECT count(DISTINCT (source_id, cluster)) FROM host_gpu_x) AS clusters,
               (SELECT round(coalesce(sum(memory_mib), 0) / 1024) FROM host_gpu_x) AS memory_gib,
               (SELECT count(*) FROM host_gpu_x WHERE mode = 'vGPU') AS vgpu_gpus,
               (SELECT count(*) FROM host_gpu_x WHERE mode = 'DirectPath I/O') AS passthrough_gpus,
               (SELECT count(*) FROM host_gpu_x WHERE mode = 'Not in use') AS idle_gpus,
               (SELECT count(DISTINCT (source_id, coalesce(vm_uuid, vm))) FROM vm_gpu_x) AS vms,
               (SELECT count(DISTINCT (source_id, coalesce(vm_uuid, vm))) FROM vm_gpu_x WHERE is_on) AS vms_on,
               (SELECT count(*) FROM vm_gpu_x) AS vm_devices,
               (SELECT count(DISTINCT (source_id, coalesce(vm_uuid, vm))) FROM vm_gpu_x
                 WHERE gpu_type IN ('DirectPath I/O', 'Dynamic DirectPath I/O')
                    OR (gpu_type = 'vGPU' AND NOT coalesce(vmotion_supported, false))) AS vms_pinned""")
    models = rows(cur, f"""
        SELECT model, any_value(vendor) AS vendor, any_value(vid) || ':' || any_value(did) AS ids, count(*) AS gpus,
               count(DISTINCT (source_id, host)) AS hosts, string_agg(DISTINCT cluster, ', ' ORDER BY cluster) AS clusters,
               string_agg(DISTINCT mode, ', ' ORDER BY mode) AS modes, round(sum(memory_mib) / 1024) AS memory_gib,
               sum(coalesce(num_vms, 0)) AS vms, any_value(hcl_model) AS hcl_model, any_value(hcl_releases) AS hcl_releases,
               any_value(hcl_match) AS hcl_match, any_value(hcl_status) AS hcl_status, any_value(hcl_status_vcf) AS hcl_status_vcf
        FROM host_gpu_x GROUP BY model ORDER BY {_GPU_STATUS_ORDER}, gpus DESC""")
    hosts = rows(cur, """
        SELECT source_id, datacenter, cluster, host, pci, model, vendor, pci_ids, mode, graphics_type, configured_type, memory_mib,
               pt_capable, pt_enabled, pt_active, sriov_vfs, num_vms, vms, assignment_policy, host_vgpu_profiles,
               hcl_status, hcl_status_vcf, hcl_model, hcl_releases, hcl_match
        FROM host_gpu_x ORDER BY datacenter, cluster, host, pci""")
    vms = rows(cur, """
        SELECT source_id, vm, powerstate, is_on, cluster, host, device, gpu_type, vgpu_profile, model, vendor, vid, did, pci,
               custom_label, vmotion_supported, renderer_3d, graphics_memory_mib, coalesce(os_tools, os_config) AS os,
               hcl_status, hcl_status_vcf, hcl_model
        FROM vm_gpu_x ORDER BY vm, device""")
    types = rows(cur, """
        SELECT gpu_type AS name, count(*) AS devices, count(DISTINCT (source_id, coalesce(vm_uuid, vm))) AS vms
        FROM vm_gpu_x GROUP BY 1 ORDER BY devices DESC""")
    profiles = rows(cur, """
        SELECT vgpu_profile AS profile, count(*) AS devices, count(DISTINCT (source_id, coalesce(vm_uuid, vm))) AS vms,
               count(*) FILTER (WHERE is_on) AS running, bool_and(coalesce(vmotion_supported, false)) AS vmotion,
               string_agg(DISTINCT cluster, ', ' ORDER BY cluster) AS clusters
        FROM vm_gpu_x WHERE coalesce(vgpu_profile, '') <> '' GROUP BY 1 ORDER BY vms DESC""")
    return {"summary": summary, "models": models, "hosts": hosts, "vms": vms, "types": types, "profiles": profiles,
            "hcl_loaded": hcl.load("gpu") is not None}


def capacity(cur: Cur, s: dict[str, Any]) -> dict[str, Any]:
    f = int(s["ha_failures"])
    cl = rows(cur, f"""
        SELECT {_CLUSTER_COLS},
               greatest(c.cores - {f} * c.max_host_cores, 0) AS usable_cores,
               round(greatest(c.memory_mib - {f} * c.max_host_mem_mib, 0) / 1024) AS usable_mem_gib,
               round(c.vcpus_on / nullif(c.vms_on, 0), 2) AS avg_vcpu, round(c.vram_on_mib / 1024 / nullif(c.vms_on, 0), 1) AS avg_vram_gib
        {_CLUSTER_FROM} ORDER BY c.standalone, c.datacenter, c.cluster""")
    for c in cl:
        vcpu_cap = (c["usable_cores"] or 0) * s["cpu_ratio_warn"]
        mem_cap = (c["usable_mem_gib"] or 0) * s["mem_ratio_warn"]
        c["vcpu_headroom"] = round(vcpu_cap - (c["vcpus_on"] or 0))
        c["vram_headroom_gib"] = round(mem_cap - (c["vram_on_gib"] or 0))
        by_cpu = c["vcpu_headroom"] / c["avg_vcpu"] if c["avg_vcpu"] else None
        by_mem = c["vram_headroom_gib"] / c["avg_vram_gib"] if c["avg_vram_gib"] else None
        slots = [x for x in (by_cpu, by_mem) if x is not None]
        c["vm_slots"] = math.floor(min(slots)) if slots else None
        c["constraint"] = None if not slots else ("CPU" if by_mem is None or (by_cpu is not None and by_cpu <= by_mem) else "Memory")
    return {
        "settings": {k: s[k] for k in ("cpu_ratio_warn", "cpu_ratio_crit", "mem_ratio_warn", "mem_ratio_crit", "host_cpu_warn",
                                       "host_cpu_crit", "host_mem_warn", "host_mem_crit", "ds_used_warn", "ds_used_crit", "ha_failures")},
        "clusters": cl,
        "hosts": rows(cur, """
            SELECT source_id, source_vcenter AS vcenter, host, cluster, datacenter, num_cores AS cores, memory_gib, cpu_usage_pct,
                   memory_usage_pct, vms_on, vcpus_on, vcpu_ratio, mem_ratio, round(coalesce(vm_ballooned_mib, 0) / 1024, 1) AS ballooned_gib,
                   round(coalesce(vm_swapped_mib, 0) / 1024, 1) AS swapped_gib, maintenance_mode
            FROM host_x ORDER BY greatest(coalesce(cpu_usage_pct, 0), coalesce(memory_usage_pct, 0)) DESC"""),
        "storage_by_type": rows(cur, """
            SELECT type, count(*) AS datastores, round(sum(capacity_mib) / 1048576, 2) AS capacity_tib,
                   round(sum(in_use_mib) / 1048576, 2) AS used_tib, round(sum(provisioned_mib) / 1048576, 2) AS provisioned_tib,
                   round(100 * sum(in_use_mib) / nullif(sum(capacity_mib), 0), 1) AS used_pct, sum(vms_total) AS vms
            FROM datastore_x WHERE coalesce(accessible, true) GROUP BY 1 ORDER BY capacity_tib DESC"""),
        "datastores": rows(cur, """
            SELECT d.source_id, s.vcenter, d.name, d.type, d.clusters, d.datacenter, d.capacity_gib, d.free_gib, d.used_pct, d.prov_ratio,
                   round(d.provisioned_mib / 1024) AS provisioned_gib, d.vms_total, d.num_hosts, d.is_local, d.accessible
            FROM datastore_x d LEFT JOIN source s ON s.id = d.source_id ORDER BY d.used_pct DESC NULLS LAST LIMIT 10000"""),
    }


def rightsizing(cur: Cur, s: dict[str, Any]) -> dict[str, Any]:
    base = f"""
        SELECT source_id, vcenter, datacenter, vm, cluster, host, os_family, cpus, round(memory_mib / 1024) AS memory_gib, cpu_usage_pct, mem_active_pct,
               greatest(2, ceil(cpus * 0.25), ceil(cpus * greatest(cpu_usage_pct, 5) / 50.0))::INT AS suggested_vcpu,
               greatest(2, ceil(greatest(active_mib * 2, memory_mib * 0.25) / 1024 / 2) * 2)::INT AS suggested_mem_gib
        FROM vm_x WHERE is_on AND cpu_usage_pct IS NOT NULL AND mem_active_pct IS NOT NULL
          AND ((cpus >= 4 AND cpu_usage_pct < {s['oversize_cpu_pct']}) OR (memory_mib >= 8192 AND mem_active_pct < {s['oversize_mem_pct']}))"""
    over = rows(cur, f"""
        SELECT *, greatest(cpus - least(suggested_vcpu, cpus), 0) AS reclaim_vcpu,
               greatest(memory_gib - least(suggested_mem_gib, memory_gib), 0) AS reclaim_mem_gib
        FROM ({base}) ORDER BY reclaim_mem_gib + reclaim_vcpu * 4 DESC LIMIT 1000""")
    summary = one(cur, f"""
        SELECT count(*) AS vms, coalesce(sum(greatest(cpus - least(suggested_vcpu, cpus), 0)), 0) AS reclaim_vcpu,
               coalesce(sum(greatest(memory_gib - least(suggested_mem_gib, memory_gib), 0)), 0) AS reclaim_mem_gib
        FROM ({base})""")
    return {
        "oversized": over, "summary": summary,
        "undersized": rows(cur, """
            SELECT source_id, vcenter, datacenter, vm, cluster, host, cpus, round(memory_mib / 1024) AS memory_gib, cpu_usage_pct, mem_active_pct,
                   round(coalesce(ballooned_mib, 0) / 1024, 1) AS ballooned_gib, round(coalesce(swapped_mib, 0) / 1024, 1) AS swapped_gib,
                   concat_ws(', ', CASE WHEN cpu_usage_pct >= 90 THEN 'CPU saturated' END,
                                   CASE WHEN coalesce(ballooned_mib, 0) > 0 THEN 'ballooning' END,
                                   CASE WHEN coalesce(swapped_mib, 0) > 0 THEN 'swapping' END,
                                   CASE WHEN mem_active_pct >= 90 THEN 'memory saturated' END) AS reason
            FROM vm_x WHERE is_on AND (cpu_usage_pct >= 90 OR coalesce(ballooned_mib, 0) > 0 OR coalesce(swapped_mib, 0) > 0 OR mem_active_pct >= 90)
            ORDER BY coalesce(swapped_mib, 0) + coalesce(ballooned_mib, 0) DESC, cpu_usage_pct DESC LIMIT 1000"""),
        "reclaim": one(cur, """
            SELECT (SELECT count(*) FROM vm_x WHERE lower(powerstate) = 'poweredoff' AND NOT template) AS powered_off_vms,
                   (SELECT round(coalesce(sum(in_use_mib), 0) / 1024) FROM vm_x WHERE lower(powerstate) = 'poweredoff' AND NOT template) AS powered_off_gib,
                   (SELECT count(*) FROM vm_snapshot) AS snapshots,
                   (SELECT round(coalesce(sum(size_total_mib), 0) / 1024) FROM vm_snapshot) AS snapshot_gib,
                   (SELECT count(*) FROM health WHERE message ILIKE '%zombie%') AS zombie_files,
                   (SELECT count(*) FROM vm_x WHERE template) AS templates,
                   (SELECT round(coalesce(sum(in_use_mib), 0) / 1024) FROM vm_x WHERE template) AS template_gib"""),
    }


def licensing(cur: Cur) -> dict[str, Any]:
    vcf = refdata.load()["vcf"]
    per = rows(cur, """
        SELECT h.source_id, any_value(h.source_vcenter) AS vcenter, h.datacenter, h.cluster, count(*) AS hosts, sum(h.num_cpu) AS sockets,
               sum(h.num_cores) AS cores,
               sum(h.licensed_cores) AS licensed_cores,
               sum(h.licensed_cores) FILTER (WHERE h.cpu_status_vcf NOT IN ('discontinued', 'not_supported')) AS eligible_cores,
               count(*) FILTER (WHERE h.cores_per_cpu < 16) AS hosts_below_min,
               string_agg(DISTINCT h.license, ', ') AS current_licenses
        FROM host_x h GROUP BY h.source_id, h.datacenter, h.cluster ORDER BY h.datacenter, h.cluster""")
    vsan = one(cur, "SELECT round(coalesce(sum(capacity_mib), 0) / 1048576, 1) AS tib FROM datastore_x WHERE type = 'VSAN'")
    total = sum(r["licensed_cores"] or 0 for r in per)
    eligible = sum(r["eligible_cores"] or 0 for r in per)
    return {
        "min_cores_per_cpu": vcf["min_cores_per_cpu_license"], "vsan_tib_per_core": vcf["vsan_tib_per_core"],
        "clusters": per,
        "totals": {"hosts": sum(r["hosts"] for r in per), "sockets": sum(r["sockets"] or 0 for r in per),
                   "cores": sum(r["cores"] or 0 for r in per), "licensed_cores": total, "eligible_cores": eligible,
                   "vsan_entitlement_tib": total * vcf["vsan_tib_per_core"],
                   "vsan_entitlement_eligible_tib": eligible * vcf["vsan_tib_per_core"], "vsan_capacity_tib": vsan.get("tib", 0)},
        "installed": rows(cur, "SELECT name, cost_unit, total, used, expiration FROM license ORDER BY name"),
    }


def _status_matrix(entries: list[dict], text: str, versions: list[str], default: str) -> tuple[dict | None, dict[str, str]]:
    for e in entries:
        if re.search(e["match"], text.lower()):
            return e, {v: e.get("status", {}).get(v, default) for v in versions}
    return None, {v: "unknown" if default == "unknown" else "not_assessed" for v in versions}


def _hcl_covered() -> dict[str, set[str]]:
    """Releases each uploaded list covers ("9.0", "9.1"), keyed by the basis of a CPU decision."""
    out: dict[str, set[str]] = {}
    for cat in ("server", "cpu"):
        d = hcl.load(cat)
        if d:
            out[cat] = {k for k in (hcl.release_key(x) for x in d.get("releases", [])) if k}
    return out


def hcl_view(cur: Cur) -> dict[str, Any]:
    """What the uploaded Compatibility Guide lists say about this project's hardware (Compatibility › HCL)."""
    lists = hcl.summaries()
    if not any(x["loaded"] for x in lists):
        return {"lists": lists, "servers": [], "cpus": [], "devices": [], "gpus": [], "host_gpus": [], "summary": {}}
    servers = rows(cur, """
        SELECT vendor, model, cpu_model, any_value(cpu_series) AS cpu_series, any_value(server_partner) AS hcl_partner,
               any_value(server_model) AS hcl_model, any_value(server_releases) AS releases, any_value(server_note) AS note,
               any_value(server_status) AS status, any_value(server_status_vcf) AS status_vcf, any_value(server_detail) AS detail,
               count(*) AS hosts, string_agg(DISTINCT cluster, ', ' ORDER BY cluster) AS clusters
        FROM hcl_host WHERE server_status IS NOT NULL GROUP BY 1, 2, 3
        ORDER BY CASE any_value(server_status_vcf) WHEN 'not_listed' THEN 0 WHEN 'no_match' THEN 1 WHEN 'confirm' THEN 2 ELSE 3 END, hosts DESC""")
    cpus = rows(cur, """
        SELECT cpu_model, any_value(cpu_series) AS cpu_series, any_value(cpu_releases) AS releases, any_value(cpu_basis) AS basis,
               any_value(cpu_hcl_status) AS status, any_value(cpu_hcl_status_vcf) AS status_vcf, count(*) AS hosts,
               string_agg(DISTINCT cluster, ', ' ORDER BY cluster) AS clusters
        FROM hcl_host WHERE cpu_hcl_status IS NOT NULL GROUP BY 1
        ORDER BY CASE any_value(cpu_hcl_status_vcf) WHEN 'not_listed' THEN 0 WHEN 'no_match' THEN 1 ELSE 2 END, hosts DESC""")
    devices = rows(cur, """
        SELECT kind, model, any_value(vendor) AS vendor, string_agg(DISTINCT pci_ids, ', ') AS pci_ids,
               string_agg(DISTINCT driver, ', ') AS drivers, any_value(hcl_brand) AS hcl_brand, any_value(hcl_model) AS hcl_model,
               any_value(hcl_type) AS hcl_type, any_value(match) AS match, any_value(candidates) AS candidates, bool_or(restricted) AS restricted,
               any_value(releases) AS releases, any_value(status) AS status, any_value(status_vcf) AS status_vcf, count(*) AS devices,
               count(DISTINCT (source_id, host)) AS hosts, string_agg(DISTINCT cluster, ', ' ORDER BY cluster) AS clusters
        FROM hcl_device GROUP BY 1, 2
        ORDER BY CASE any_value(status_vcf) WHEN 'not_listed' THEN 0 WHEN 'no_match' THEN 1 ELSE 2 END, hosts DESC""")
    gpus = rows(cur, """
        SELECT profile, gpu, string_agg(DISTINCT vm_class, ', ') AS vm_classes, any_value(hcl_model) AS hcl_model, any_value(releases) AS releases,
               any_value(status) AS status, any_value(status_vcf) AS status_vcf, flatten(list(supervisors)) AS supervisors
        FROM hcl_gpu GROUP BY 1, 2 ORDER BY 1""")
    for g in gpus:
        g["supervisors"] = sorted(set(g["supervisors"] or []))
    host_gpus = rows(cur, """
        SELECT model, any_value(vendor) AS vendor, string_agg(DISTINCT pci_ids, ', ') AS pci_ids, count(*) AS gpus,
               count(DISTINCT (source_id, host)) AS hosts, string_agg(DISTINCT cluster, ', ' ORDER BY cluster) AS clusters,
               string_agg(DISTINCT mode, ', ' ORDER BY mode) AS modes, any_value(hcl_model) AS hcl_model,
               any_value(hcl_releases) AS releases, any_value(hcl_match) AS match,
               any_value(hcl_status) AS status, any_value(hcl_status_vcf) AS status_vcf
        FROM host_gpu_x WHERE hcl_status IS NOT NULL GROUP BY model
        ORDER BY CASE any_value(hcl_status_vcf) WHEN 'not_listed' THEN 0 WHEN 'no_match' THEN 1 ELSE 2 END, hosts DESC""")

    def count(items: list[dict[str, Any]], key: str = "status_vcf") -> dict[str, int]:
        out: dict[str, int] = {}
        for it in items:
            n = it.get("hosts") or 1
            out[it[key]] = out.get(it[key], 0) + n
        return out
    return {"lists": lists, "servers": servers, "cpus": cpus, "devices": devices, "gpus": gpus, "host_gpus": host_gpus,
            "summary": {"servers": count(servers), "cpus": count(cpus), "devices": count(devices), "gpus": count(gpus),
                        "host_gpus": count(host_gpus)}}


def compatibility(cur: Cur, s: dict[str, Any]) -> dict[str, Any]:
    """Compatibility matrix across every vSphere release known to the reference pack."""
    pack = refdata.load()
    versions = pack["versions"]
    target = s["target_version"]

    cpus = rows(cur, """
        SELECT cpu_model, count(*) AS hosts, sum(num_cores) AS cores, sum(vms_on) AS vms,
               string_agg(DISTINCT cluster, ', ' ORDER BY cluster) AS clusters,
               string_agg(DISTINCT vendor || ' ' || model, ', ') AS hardware
        FROM host_x GROUP BY 1 ORDER BY hosts DESC""")
    hcl_cpu = {r["cpu_model"]: r for r in rows(cur, """
        SELECT cpu_model, any_value(cpu_series) AS series, any_value(cpu_releases) AS releases, any_value(cpu_basis) AS basis,
               any_value(cpu_hcl_status) AS status FROM hcl_host WHERE cpu_hcl_status IS NOT NULL GROUP BY 1""")}
    covered = _hcl_covered()
    for c in cpus:
        ref, status = _status_matrix(pack["cpu"], c["cpu_model"] or "", versions, "unknown")
        c.update(status=status, family=ref["family"] if ref else None, codename=ref["codename"] if ref else None,
                 confidence=ref.get("confidence") if ref else None, note=ref.get("note") if ref else
                 "Not in the reference data: check the Broadcom Compatibility Guide.")
        h = hcl_cpu.get(c["cpu_model"])
        c["hcl"] = h["status"] if h else None
        if h and h["status"] != "no_match":
            # The Compatibility Guide decides for the releases its uploaded list covers.
            listed = {hcl.release_key(x) for x in (h["releases"] or "").split(", ")}
            for v in versions:
                if v in covered.get(h["basis"], set()):
                    status[v] = "supported" if v in listed else "not_supported"
            c.update(family=h["series"], codename=None, confidence="hcl", hcl_series=h["series"], hcl_releases=h["releases"],
                     hcl_versions=sorted(covered.get(h["basis"], set())),
                     note=f"Broadcom Compatibility Guide ({'Systems / Servers' if h['basis'] == 'server' else 'CPU Series'} list): "
                          f"listed for {h['releases'] or 'no release'}.")

    devices = rows(cur, """
        SELECT driver, kind, count(*) AS devices, count(DISTINCT (source_id, host)) AS hosts,
               string_agg(DISTINCT model, ', ') AS models, string_agg(DISTINCT cluster, ', ' ORDER BY cluster) AS clusters,
               max(speed_mbps) AS max_speed_mbps
        FROM (SELECT source_id, host, coalesce(cluster, '(standalone)') AS cluster, driver, 'NIC' AS kind, nullif(model, '') AS model, speed_mbps FROM host_nic
              UNION ALL
              SELECT source_id, host, coalesce(cluster, '(standalone)'), driver, 'HBA', model, NULL FROM host_hba)
        WHERE driver IS NOT NULL GROUP BY 1, 2 ORDER BY hosts DESC""")
    for d in devices:
        ref, status = _status_matrix(pack["drivers"], d["driver"], versions, "supported")
        d.update(status=status, family=ref["family"] if ref else None, confidence=ref.get("confidence") if ref else None,
                 note=ref.get("note") if ref else "No known deprecation in the reference data; confirm the exact device in the Broadcom Compatibility Guide.")

    guests = rows(cur, "SELECT os, count(*) AS vms, count(*) FILTER (WHERE is_on) AS vms_on FROM vm_x WHERE NOT template AND os IS NOT NULL GROUP BY 1 ORDER BY vms DESC")
    for g in guests:
        ref, _ = _status_matrix(pack["guest_os"], g["os"], versions, "supported")
        g.update(status={v: (ref or {}).get("status", {}).get(v, "supported") for v in versions},
                 family=ref["family"] if ref else None, vendor_eol=(ref or {}).get("vendor_eol"))

    target_num = refdata.version_num(target)
    min_direct = pack["upgrade_paths"].get(target, {}).get("min_direct", "0")
    esx = rows(cur, """
        SELECT esx_label AS label, esx_major AS major, esx_ver AS version, max(esx_num) AS num, count(*) AS hosts,
               sum(vms_on) AS vms, any_value(esx_eogs) AS eogs, string_agg(DISTINCT cluster, ', ' ORDER BY cluster) AS clusters
        FROM host_x GROUP BY 1, 2, 3 ORDER BY num DESC, label DESC""")
    for e in esx:
        num = e["num"] or 0
        e["path"] = ("at or above target" if num >= target_num
                     else "direct upgrade" if num >= refdata.version_num(min_direct)
                     else f"intermediate upgrade needed (direct from {min_direct}+)")
    max_hw = pack.get("virtual_hardware", {})
    return {
        "target": target, "versions": versions, "max_hw": max_hw,
        "summary": {
            "hosts": {r["status"]: r["n"] for r in rows(cur, "SELECT cpu_status AS status, count(*) AS n FROM host_x GROUP BY 1")},
            "cores": {r["status"]: r["n"] for r in rows(cur, "SELECT cpu_status AS status, sum(num_cores) AS n FROM host_x GROUP BY 1")},
            "vms_on_unsupported": one(cur, "SELECT coalesce(sum(vms_on), 0) AS n FROM host_x WHERE cpu_status IN ('discontinued', 'not_supported')")["n"],
            "device_hosts": one(cur, """SELECT count(DISTINCT (f.source_id, f.host)) AS n FROM finding f WHERE f.rule_id = 'HW-DRV-UNSUPPORTED'""")["n"],
            "guests": {r["status"]: r["n"] for r in rows(cur, "SELECT guest_status AS status, count(*) AS n FROM vm_x WHERE NOT template GROUP BY 1")},
        },
        "cpus": cpus, "devices": devices, "guests": guests, "esx": esx, "hcl": hcl_view(cur),
        "hw_versions": rows(cur, "SELECT hw_version AS hw, count(*) AS vms FROM vm_x WHERE NOT template AND hw_version IS NOT NULL GROUP BY 1 ORDER BY 1 DESC"),
        "sources": pack.get("sources", {}),
    }


def readiness(cur: Cur, s: dict[str, Any]) -> dict[str, Any]:
    pack = refdata.load()
    vcf = pack["vcf"]
    release = next((r for r in vcf["releases"] if r["id"] == s["vcf_release"]), vcf["releases"][-1])
    min_num = refdata.version_num(vcf["min_source_esx"])
    cl = rows(cur, f"""
        SELECT {_CLUSTER_COLS}, c.esx_num_min, c.esx_num_max,
               (SELECT list(DISTINCT title) FROM (SELECT v.title FROM readiness_hit h JOIN rule v ON v.id = h.rule_id
                 WHERE h.source_id = c.source_id AND h.cluster = c.cluster AND h.readiness = 'blocker' AND h.object_type <> 'vm' LIMIT 50)) AS blocker_titles,
               (SELECT list(DISTINCT title) FROM (SELECT v.title FROM readiness_hit h JOIN rule v ON v.id = h.rule_id
                 WHERE h.source_id = c.source_id AND h.cluster = c.cluster AND (h.readiness = 'remediate' OR (h.readiness = 'blocker' AND h.object_type = 'vm')) LIMIT 50)) AS remediate_titles
        {_CLUSTER_FROM} ORDER BY r.blockers DESC, r.remediations DESC, c.cluster""")
    for c in cl:
        lo = c.pop("esx_num_min") or 0
        c.pop("esx_num_max")
        steps = []
        if lo < 60700:
            steps.append("ESXi 6.7 U3 / 7.0 U3")
        if lo < min_num:
            steps.append("vSphere 8.0 U3")
        if lo < 90100:
            steps.append(release["label"])
        c["path"] = steps
    state = {r["item_id"]: r for r in rows(cur, "SELECT item_id, status, note FROM checklist_state")}
    has_sv = supervisor.present(cur)
    return {
        "release": release, "releases": vcf["releases"],
        "requirements": {k: vcf[k] for k in ("min_source_esx", "min_nsx", "min_aria_operations", "min_boot_device_gb",
                                              "min_nic_speed_mbps", "recommended_nic_speed_mbps", "min_cluster_hosts_vsan",
                                              "min_cluster_hosts_external", "recommended_mgmt_hosts")},
        "clusters": cl,
        "hosts": {r["verdict"]: r for r in rows(cur, """
            SELECT r.verdict, count(*) AS hosts, sum(h.num_cores) AS cores, sum(h.vms_on) AS vms
            FROM host_readiness r JOIN host_x h USING (source_id, host) GROUP BY 1""")},
        "vms_by_cluster_verdict": {r["verdict"]: r["vms"] for r in rows(cur, """
            SELECT r.verdict, sum(c.vms_on) AS vms FROM cluster_readiness r JOIN cluster_x c USING (source_id, cluster) GROUP BY 1""")},
        "rules": rows(cur, """
            SELECT r.id, r.title, r.category, r.severity, r.readiness, r.description, r.recommendation, r.reference,
                   count(f.rule_id) AS n, count(DISTINCT f.cluster) AS clusters,
                   CASE r.readiness WHEN 'blocker' THEN 0 WHEN 'remediate' THEN 1 ELSE 2 END AS readiness_rank
            FROM rule r LEFT JOIN finding f ON f.rule_id = r.id
            WHERE list_contains(r.tracks, 'vcf') GROUP BY ALL
            ORDER BY (n = 0), readiness_rank, n DESC"""),
        "checklist": [{**item, "reference": pack.get("sources", {}).get(item.get("ref") or "") or item.get("reference"),
                       "status": state.get(item["id"], {}).get("status", "open"),
                       "note": state.get(item["id"], {}).get("note", "")}
                      for item in vcf["checklist"] if _applies(item, has_sv, release["id"])],
    }


def _applies(item: dict[str, Any], has_supervisor: bool, release_id: str | None = None) -> bool:
    """Checklist items can be conditional: ``requires: supervisor`` only when the project has Supervisor data,
    ``releases`` only for those target VCF releases."""
    if item.get("requires") == "supervisor" and not has_supervisor:
        return False
    return not item.get("releases") or release_id is None or release_id in item["releases"]


def findings_summary(cur: Cur, track: str) -> dict[str, Any]:
    return {
        "rules": rows(cur, """
            SELECT r.id, r.title, r.category, r.severity AS default_severity, r.readiness, r.description, r.recommendation,
                   r.reference, count(f.rule_id) AS n,
                   count(*) FILTER (WHERE coalesce(f.severity, r.severity) = 'critical' AND f.rule_id IS NOT NULL) AS critical,
                   count(*) FILTER (WHERE coalesce(f.severity, r.severity) = 'high' AND f.rule_id IS NOT NULL) AS high,
                   min(CASE coalesce(f.severity, r.severity) WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 WHEN 'low' THEN 3 ELSE 4 END) AS severity_rank
            FROM rule r LEFT JOIN finding f ON f.rule_id = r.id
            WHERE list_contains(r.tracks, ?) GROUP BY ALL ORDER BY (n = 0), severity_rank, n DESC""", [track]),
        "severity": {r["severity"]: r["n"] for r in rows(cur,
            "SELECT severity, count(*) AS n FROM finding_v WHERE list_contains(tracks, ?) GROUP BY 1", [track])},
        "categories": {r["category"]: r["n"] for r in rows(cur,
            "SELECT category, count(*) AS n FROM finding_v WHERE list_contains(tracks, ?) GROUP BY 1 ORDER BY n DESC", [track])},
    }
