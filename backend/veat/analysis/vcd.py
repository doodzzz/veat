"""VMware Cloud Director tenants, as far as vCenter (and therefore RVTools) shows them.

VCD leaves recognisable names in vCenter:

* every Provider VDC gets a resource pool ``System vDC (<uuid>)`` and every Org VDC a child pool
  ``<Org VDC name> (<uuid>)`` in each cluster it uses;
* VM folders follow the tenant: ``<org> (<uuid>)/<Org VDC> (<uuid>)/…``, sometimes with a vApp level;
* VMs created before VCD 9.5 are named ``<name> (<uuid>)``; newer ones carry a short random suffix.

``vcd_vm`` (built at analysis) holds what is parsed from those names. The tenant of a VM is decided at query
time from the project settings: *auto* (the organisation folder, else the Org VDC), *vdc* (every Org VDC is a
tenant) or *prefix* (a regular expression's first group applied to the Org VDC name). The feature is switched
on per project; ``vcd_vm`` is always built so the UI can say whether VCD is present.
"""

from __future__ import annotations

from typing import Any

import duckdb

from ..store import one, rows
from . import network

Cur = duckdb.DuckDBPyConnection

UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_NAMED = rf"^(.*\S)\s*\(({UUID})\)$"     # "name (uuid)"

_BUILD = rf"""
CREATE OR REPLACE TABLE vcd_vm AS
WITH v AS (
    SELECT source_id, coalesce(vm_id, vm) AS k, vm, resource_pool, folder,
           string_split(coalesce(resource_pool, ''), '/') AS rps, string_split(coalesce(folder, ''), '/') AS fs
    FROM vm_x
    WHERE NOT template AND regexp_matches(coalesce(resource_pool, ''), '\(({UUID})\)')),
p AS (
    SELECT v.*,
           list_filter(rps, lambda x: regexp_full_match(trim(x), '{_NAMED}') AND NOT regexp_matches(lower(x), '^\s*system vdc\s*\(')) AS vdc_segs,
           list_filter(rps, lambda x: regexp_matches(lower(x), '^\s*system vdc\s*\(')) AS pvdc_segs
    FROM v),
q AS (
    SELECT p.*, vdc_segs[-1] AS vdc_seg,
           regexp_extract(trim(vdc_segs[-1]), '{_NAMED}', 1) AS vdc, lower(regexp_extract(trim(vdc_segs[-1]), '{_NAMED}', 2)) AS vdc_uuid,
           lower(regexp_extract(pvdc_segs[-1], '\(({UUID})\)', 1)) AS pvdc_uuid,
           list_position(list_transform(fs, lambda x: lower(regexp_extract(trim(x), '{_NAMED}', 2))),
                         lower(regexp_extract(trim(vdc_segs[-1]), '{_NAMED}', 2))) AS fpos,
           len(rps) - list_position(list_reverse(rps), vdc_segs[-1]) + 1 AS rpos
    FROM p WHERE len(vdc_segs) > 0)
SELECT source_id, k, vm,
       regexp_replace(vm, '\s*\(({UUID})\)$', '') AS vcd_name,
       vdc, vdc_uuid, pvdc_uuid,
       CASE WHEN fpos > 1 AND regexp_full_match(trim(fs[fpos - 1]), '{_NAMED}')
            THEN regexp_extract(trim(fs[fpos - 1]), '{_NAMED}', 1) END AS org,
       CASE WHEN fpos > 1 AND regexp_full_match(trim(fs[fpos - 1]), '{_NAMED}')
            THEN lower(regexp_extract(trim(fs[fpos - 1]), '{_NAMED}', 2)) END AS org_uuid,
       CASE WHEN fpos IS NOT NULL AND fpos < len(fs) AND regexp_full_match(trim(fs[fpos + 1]), '{_NAMED}')
            THEN regexp_extract(trim(fs[fpos + 1]), '{_NAMED}', 1) END AS vapp,
       CASE WHEN fpos IS NOT NULL AND fpos < len(fs) AND regexp_full_match(trim(fs[fpos + 1]), '{_NAMED}')
            THEN lower(regexp_extract(trim(fs[fpos + 1]), '{_NAMED}', 2)) END AS vapp_uuid,
       array_to_string(rps[1:rpos], '/') AS rp_path, resource_pool, folder
FROM q
"""


def build(cur: Cur) -> None:
    cur.execute(_BUILD)


def detected(cur: Cur) -> dict[str, Any]:
    r = one(cur, """SELECT count(*) AS vms, count(DISTINCT vdc_uuid) AS vdcs, count(DISTINCT coalesce(org_uuid, vdc_uuid)) AS orgs,
                           count(DISTINCT pvdc_uuid) AS pvdcs
                    FROM vcd_vm""")
    out: dict[str, Any] = {k: int(v or 0) for k, v in r.items()}
    # a sample of Org VDC names, so the settings page can preview a tenant pattern
    out["vdc_names"] = [x[0] for x in cur.execute(
        "SELECT DISTINCT vdc FROM vcd_vm WHERE vdc IS NOT NULL ORDER BY vdc LIMIT 24").fetchall()]
    return out


def _tenant(s: dict[str, Any]) -> tuple[str, list[Any]]:
    mode = s.get("vcd_tenant_mode", "auto")
    if mode == "vdc":
        return "w.vdc", []
    if mode == "prefix":
        return "coalesce(nullif(regexp_extract(w.vdc, ?, 1), ''), w.vdc)", [s.get("vcd_tenant_pattern") or "^(.+)$"]
    return "coalesce(w.org, w.vdc)", []


def _base(s: dict[str, Any]) -> tuple[str, list[Any]]:
    """CTE ``t``: every VCD VM with its tenant and the VM facts the views need."""
    expr, params = _tenant(s)
    matched = ("regexp_extract(w.vdc, ?, 1) <> ''" if s.get("vcd_tenant_mode") == "prefix" else "true")
    if s.get("vcd_tenant_mode") == "prefix":
        params = params + params
    return f"""t AS (
        SELECT w.*, {expr} AS tenant, {matched} AS tenant_matched, x.vcenter, v.datacenter, v.cluster, v.host,
               v.powerstate, v.is_on, v.cpus, v.memory_mib, v.provisioned_mib, v.in_use_mib, v.os, v.os_family,
               v.hw_version, v.tools_status, v.primary_ip, v.guest_status_vcf, v.vmw_component
        FROM vcd_vm w JOIN vm_x v ON v.source_id = w.source_id AND coalesce(v.vm_id, v.vm) = w.k
        LEFT JOIN source x ON x.id = w.source_id)""", params


_RP = """
rp AS (
    SELECT r.source_id, w.vdc_uuid, count(*) AS pools,
           sum(CASE WHEN r.cpu_limit > 0 THEN r.cpu_limit END) AS cpu_limit_mhz, bool_or(coalesce(r.cpu_limit, -1) < 0) AS cpu_unlimited,
           sum(greatest(coalesce(r.cpu_reservation, 0), 0)) AS cpu_reservation_mhz,
           sum(CASE WHEN r.mem_limit > 0 THEN r.mem_limit END) AS mem_limit_mib, bool_or(coalesce(r.mem_limit, -1) < 0) AS mem_unlimited,
           sum(greatest(coalesce(r.mem_reservation, 0), 0)) AS mem_reservation_mib,
           bool_or(coalesce(r.cpu_expandable, false) OR coalesce(r.mem_expandable, false)) AS expandable
    FROM (SELECT DISTINCT source_id, vdc_uuid, rp_path FROM vcd_vm) w
    JOIN resource_pool r ON r.source_id = w.source_id AND r.path = w.rp_path
    GROUP BY 1, 2)"""

_MODEL = """CASE
        WHEN rp.pools IS NULL THEN 'Unknown (pool not in the export)'
        WHEN rp.cpu_reservation_mhz > 0 AND rp.mem_reservation_mib > 0 AND NOT rp.cpu_unlimited AND NOT rp.mem_unlimited
             AND rp.cpu_reservation_mhz >= 0.99 * rp.cpu_limit_mhz AND rp.mem_reservation_mib >= 0.99 * rp.mem_limit_mib THEN 'Reservation pool'
        WHEN rp.cpu_reservation_mhz > 0 OR rp.mem_reservation_mib > 0 THEN 'Allocation pool'
        ELSE 'Pay-As-You-Go or Flex' END"""


def overview(cur: Cur, s: dict[str, Any]) -> dict[str, Any]:
    det = detected(cur)
    out: dict[str, Any] = {
        "enabled": bool(s.get("vcd_enabled")), "mode": s.get("vcd_tenant_mode", "auto"),
        "pattern": s.get("vcd_tenant_pattern"), "detected": det,
    }
    if not out["enabled"]:
        return out
    base, params = _base(s)
    out["tenants"] = rows(cur, f"""
        WITH {base},
        rd AS (SELECT t.tenant, count(*) FILTER (WHERE r.verdict = 'blocked') AS vms_blocked,
                      count(*) FILTER (WHERE r.verdict = 'remediate') AS vms_remediate
               FROM t LEFT JOIN cluster_readiness r ON r.source_id = t.source_id AND r.cluster = t.cluster GROUP BY 1),
        nw AS (SELECT t.tenant, count(DISTINCT n.pg_key) AS networks, count(DISTINCT i.ip) AS ips
               FROM t LEFT JOIN nic_x n ON n.source_id = t.source_id AND n.k = t.k
               LEFT JOIN vm_ip i ON i.source_id = t.source_id AND i.k = t.k GROUP BY 1)
        SELECT t.tenant, list(DISTINCT t.org ORDER BY t.org) FILTER (WHERE t.org IS NOT NULL) AS orgs,
               count(DISTINCT t.vdc_uuid) AS vdcs, list(DISTINCT t.vdc ORDER BY t.vdc) AS vdc_names,
               count(DISTINCT t.vapp_uuid) AS vapps, count(*) AS vms, count(*) FILTER (WHERE t.is_on) AS vms_on,
               coalesce(sum(t.cpus) FILTER (WHERE t.is_on), 0) AS vcpu_on,
               round(coalesce(sum(t.memory_mib) FILTER (WHERE t.is_on), 0) / 1024) AS vram_on_gb,
               sum(t.cpus) AS vcpu, round(sum(t.memory_mib) / 1024) AS vram_gb,
               round(coalesce(sum(t.provisioned_mib), 0) / 1024) AS provisioned_gb, round(coalesce(sum(t.in_use_mib), 0) / 1024) AS used_gb,
               list(DISTINCT t.cluster ORDER BY t.cluster) AS clusters, list(DISTINCT t.vcenter ORDER BY t.vcenter) AS vcenters,
               count(DISTINCT t.pvdc_uuid) AS pvdcs, bool_and(t.tenant_matched) AS matched,
               any_value(nw.networks) AS networks, any_value(nw.ips) AS ips,
               any_value(rd.vms_blocked) AS vms_blocked, any_value(rd.vms_remediate) AS vms_remediate
        FROM t LEFT JOIN nw ON nw.tenant = t.tenant LEFT JOIN rd ON rd.tenant = t.tenant
        GROUP BY t.tenant ORDER BY vms DESC, t.tenant""", params)
    out["vdcs"] = rows(cur, f"""
        WITH {base}, {_RP}
        SELECT t.tenant, any_value(t.org) AS org, t.vdc, t.vdc_uuid, any_value(t.pvdc_uuid) AS pvdc_uuid,
               list(DISTINCT t.cluster ORDER BY t.cluster) AS clusters, list(DISTINCT t.vcenter ORDER BY t.vcenter) AS vcenters,
               count(DISTINCT t.vapp_uuid) AS vapps, count(*) AS vms, count(*) FILTER (WHERE t.is_on) AS vms_on,
               coalesce(sum(t.cpus) FILTER (WHERE t.is_on), 0) AS vcpu_on,
               round(coalesce(sum(t.memory_mib) FILTER (WHERE t.is_on), 0) / 1024) AS vram_on_gb,
               round(coalesce(sum(t.in_use_mib), 0) / 1024) AS used_gb,
               any_value({_MODEL}) AS allocation_model,
               any_value(round(rp.cpu_limit_mhz / 1000, 1)) AS cpu_limit_ghz, any_value(rp.cpu_unlimited) AS cpu_unlimited,
               any_value(round(rp.cpu_reservation_mhz / 1000, 1)) AS cpu_reservation_ghz,
               any_value(round(rp.mem_limit_mib / 1024)) AS mem_limit_gb, any_value(rp.mem_unlimited) AS mem_unlimited,
               any_value(round(rp.mem_reservation_mib / 1024)) AS mem_reservation_gb, any_value(rp.pools) AS pools
        FROM t LEFT JOIN rp ON rp.source_id = t.source_id AND rp.vdc_uuid = t.vdc_uuid
        GROUP BY t.tenant, t.vdc, t.vdc_uuid ORDER BY t.tenant, t.vdc""", params * 1)
    out["unmatched"] = sum(1 for t in out["tenants"] if not t["matched"])
    out["totals"] = {
        "tenants": len(out["tenants"]), "vdcs": len(out["vdcs"]), "vms": sum(t["vms"] for t in out["tenants"]),
        "vms_on": sum(t["vms_on"] for t in out["tenants"]), "vcpu_on": sum(t["vcpu_on"] for t in out["tenants"]),
        "vram_on_gb": sum(t["vram_on_gb"] for t in out["tenants"]), "used_gb": sum(t["used_gb"] for t in out["tenants"]),
        "vapps": sum(t["vapps"] for t in out["tenants"]),
    }
    return out


def vms(cur: Cur, s: dict[str, Any], tenant: str | None = None) -> list[dict[str, Any]]:
    base, params = _base(s)
    where = "WHERE t.tenant = ?" if tenant is not None else ""
    return rows(cur, f"""
        WITH {base},
        nic AS (SELECT source_id, k, list(DISTINCT port_group ORDER BY port_group) AS networks FROM nic_x GROUP BY 1, 2),
        ip AS (SELECT source_id, k, list(ip ORDER BY ip_int) AS ips FROM vm_ip GROUP BY 1, 2)
        SELECT t.tenant, t.org, t.vdc, t.vapp, t.vm, t.vcd_name, t.vcenter, t.datacenter, t.cluster, t.host, t.powerstate, t.is_on,
               t.cpus, round(t.memory_mib / 1024, 1) AS memory_gb, round(coalesce(t.in_use_mib, 0) / 1024) AS used_gb,
               round(coalesce(t.provisioned_mib, 0) / 1024) AS provisioned_gb, t.os, t.os_family, t.hw_version, t.tools_status,
               nic.networks, ip.ips, r.verdict AS readiness, t.guest_status_vcf, t.source_id
        FROM t LEFT JOIN nic ON nic.source_id = t.source_id AND nic.k = t.k LEFT JOIN ip ON ip.source_id = t.source_id AND ip.k = t.k
        LEFT JOIN cluster_readiness r ON r.source_id = t.source_id AND r.cluster = t.cluster
        {where} ORDER BY t.tenant, t.vdc, t.vapp NULLS LAST, t.vm""", params + ([tenant] if tenant is not None else []))


def tenant(cur: Cur, s: dict[str, Any], name: str, prefix: int = 24) -> dict[str, Any] | None:
    base, params = _base(s)
    p = params + [name]
    head = one(cur, f"""
        WITH {base}
        SELECT t.tenant, list(DISTINCT t.org ORDER BY t.org) FILTER (WHERE t.org IS NOT NULL) AS orgs,
               count(DISTINCT t.vdc_uuid) AS vdcs, count(DISTINCT t.vapp_uuid) AS vapps, count(*) AS vms,
               count(*) FILTER (WHERE t.is_on) AS vms_on, coalesce(sum(t.cpus) FILTER (WHERE t.is_on), 0) AS vcpu_on,
               round(coalesce(sum(t.memory_mib) FILTER (WHERE t.is_on), 0) / 1024) AS vram_on_gb,
               round(coalesce(sum(t.provisioned_mib), 0) / 1024) AS provisioned_gb, round(coalesce(sum(t.in_use_mib), 0) / 1024) AS used_gb,
               count(DISTINCT t.cluster) AS clusters, count(DISTINCT t.pvdc_uuid) AS pvdcs
        FROM t WHERE t.tenant = ? GROUP BY t.tenant""", p)
    if not head:
        return None
    m = (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF
    nets = rows(cur, f"""
        WITH {base},
        tv AS (SELECT source_id, k FROM t WHERE t.tenant = ?),
        tn AS (SELECT n.*, coalesce(n.pg_key, 'nic|' || coalesce(n.port_group, '?')) AS key FROM nic_x n JOIN tv USING (source_id, k)),
        ipn AS (SELECT coalesce(i.pg_key, 'nic|' || coalesce(i.port_group, '?')) AS key, count(DISTINCT i.ip) AS ips,
                       list(DISTINCT i.ip_int & {m}) AS nets
                FROM vm_ip i JOIN tv USING (source_id, k) GROUP BY 1),
        oth AS (SELECT o.pg_key AS key, count(DISTINCT (o.source_id, o.k)) AS other_vms
                FROM nic_x o ANTI JOIN tv ON tv.source_id = o.source_id AND tv.k = o.k
                WHERE NOT o.template AND o.pg_key IN (SELECT key FROM tn) GROUP BY 1)
        SELECT tn.key, any_value(tn.port_group) AS port_group, any_value(tn.switch) AS switch,
               any_value(tn.switch_type) AS switch_type, any_value(tn.vlan_type) AS vlan_type, any_value(tn.vlan_label) AS vlan,
               count(*) AS nics, count(DISTINCT (tn.source_id, tn.k)) AS vms, coalesce(any_value(ipn.ips), 0) AS ips,
               any_value(ipn.nets) AS nets, coalesce(any_value(oth.other_vms), 0) AS other_vms
        FROM tn LEFT JOIN ipn USING (key) LEFT JOIN oth USING (key)
        GROUP BY tn.key ORDER BY vms DESC, port_group""", p)
    for r in nets:
        r.pop("key")
        r["subnets"] = sorted({network._cidr(x, prefix) for x in r.pop("nets") or []} - {None})
        r["shared"] = r["other_vms"] > 0
    return {
        "tenant": head,
        "vdcs": [v for v in overview(cur, {**s, "vcd_enabled": True})["vdcs"] if v["tenant"] == name],
        "vapps": rows(cur, f"""
            WITH {base}
            SELECT coalesce(t.vapp, '(no vApp folder)') AS vapp, t.vdc, count(*) AS vms, count(*) FILTER (WHERE t.is_on) AS vms_on,
                   coalesce(sum(t.cpus) FILTER (WHERE t.is_on), 0) AS vcpu_on,
                   round(coalesce(sum(t.memory_mib) FILTER (WHERE t.is_on), 0) / 1024) AS vram_on_gb,
                   round(coalesce(sum(t.in_use_mib), 0) / 1024) AS used_gb, list(DISTINCT t.cluster ORDER BY t.cluster) AS clusters
            FROM t WHERE t.tenant = ? GROUP BY ALL ORDER BY t.vdc, vapp""", p),
        "vms": vms(cur, s, name),
        "networks": nets,
        "clusters": rows(cur, f"""
            WITH {base}
            SELECT t.vcenter, t.datacenter, t.cluster, t.source_id, count(*) AS vms, count(*) FILTER (WHERE t.is_on) AS vms_on,
                   coalesce(sum(t.cpus) FILTER (WHERE t.is_on), 0) AS vcpu_on, any_value(r.verdict) AS readiness,
                   any_value(r.blockers) AS blockers, any_value(r.remediations) AS remediations
            FROM t LEFT JOIN cluster_readiness r ON r.source_id = t.source_id AND r.cluster = t.cluster
            WHERE t.tenant = ? GROUP BY ALL ORDER BY vms DESC""", p),
        "findings": rows(cur, f"""
            WITH {base}
            SELECT f.rule_id, f.title, f.severity, f.readiness, count(*) AS vms, min(f.severity_rank) AS severity_rank
            FROM finding_v f JOIN t ON t.source_id = f.source_id AND t.vm = f.object
            WHERE f.object_type = 'vm' AND t.tenant = ? GROUP BY ALL ORDER BY severity_rank, vms DESC LIMIT 50""", p),
        "os": rows(cur, f"""
            WITH {base}
            SELECT t.os_family AS name, count(*) AS n FROM t WHERE t.tenant = ? GROUP BY 1 ORDER BY n DESC""", p),
    }
