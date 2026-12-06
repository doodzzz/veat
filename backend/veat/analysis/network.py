"""Networking: VLANs, port groups, IP ranges and VMkernel networks, and the conflicts between them.

Derived at analysis time (cheap, one pass each):

* ``pg_x``   one row per port group: distributed (switch + name) or standard (cluster + switch + name, because a
             standard port group is defined host by host). VLAN parsed into access / untagged / trunk / none / pvlan.
* ``nic_x``  every VM network adapter with the VLAN of the port group it is connected to.
* ``vm_ip``  every IPv4 address a VM reports (VMware Tools), one row each, as text and as an integer.
* ``vmk_x``  every VMkernel adapter with its address, mask, prefix, network, MTU and VLAN.

Subnets of VMs are inferred at query time at a chosen prefix length (RVTools carries no VM netmask);
VMkernel subnets are exact. Conflicts are computed at query time from those tables.
"""

from __future__ import annotations

import ipaddress
from typing import Any

import duckdb

from ..store import rows
from . import supervisor

Cur = duckdb.DuckDBPyConnection

_IP_RE = r"^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$"
_OCT = "['a', 'b', 'c', 'd']"


def _ip_int(col: str) -> str:
    """SQL: dotted quad in ``col`` → BIGINT, NULL when it is not a valid address."""
    o = f"regexp_extract(trim(split_part(coalesce({col}, ''), '/', 1)), '{_IP_RE}', {_OCT})"
    return f"""(SELECT CASE WHEN try_cast(o.a AS INTEGER) <= 255 AND try_cast(o.b AS INTEGER) <= 255
                             AND try_cast(o.c AS INTEGER) <= 255 AND try_cast(o.d AS INTEGER) <= 255
                        THEN (o.a::BIGINT << 24) + (o.b::BIGINT << 16) + (o.c::BIGINT << 8) + o.d::BIGINT END
                FROM (SELECT {o} AS o))"""


_MACROS = r"""
CREATE OR REPLACE TEMP MACRO veat_vlan_type(raw) AS
    CASE WHEN trim(coalesce(raw, '')) = '' THEN 'none'
         WHEN regexp_full_match(trim(raw), '\d+') THEN
              CASE WHEN try_cast(trim(raw) AS INTEGER) = 0 THEN 'untagged'
                   WHEN try_cast(trim(raw) AS INTEGER) = 4095 THEN 'trunk'
                   WHEN try_cast(trim(raw) AS INTEGER) BETWEEN 1 AND 4094 THEN 'access' ELSE 'other' END
         WHEN regexp_full_match(trim(raw), '[\d\s,\-]+') THEN 'trunk'
         WHEN regexp_matches(lower(raw), 'private|pvlan') THEN 'pvlan'
         ELSE 'other' END;
CREATE OR REPLACE TEMP MACRO veat_vlan_id(raw) AS
    CASE WHEN regexp_full_match(trim(coalesce(raw, '')), '\d+') AND try_cast(trim(raw) AS INTEGER) BETWEEN 1 AND 4094
         THEN try_cast(trim(raw) AS INTEGER)
         WHEN regexp_matches(lower(coalesce(raw, '')), 'private|pvlan') THEN try_cast(regexp_extract(raw, '(\d+)', 1) AS INTEGER) END;
CREATE OR REPLACE TEMP MACRO veat_vlan_label(raw) AS
    CASE veat_vlan_type(raw) WHEN 'access' THEN trim(raw) WHEN 'untagged' THEN '0 (untagged)'
         WHEN 'trunk' THEN 'Trunk ' || CASE WHEN trim(raw) = '4095' THEN '4095 (all)' ELSE trim(raw) END
         WHEN 'none' THEN 'No VLAN' ELSE trim(raw) END;
"""

_PG = """
CREATE OR REPLACE TABLE pg_x AS
WITH dv AS (
    SELECT source_id, switch, port AS port_group, mode(vlan) AS vlan_raw, any_value(port_type) AS port_type,
           bool_or(coalesce(promiscuous, false)) AS promiscuous, bool_or(coalesce(forged_transmits, false)) AS forged_transmits,
           bool_or(coalesce(mac_changes, false)) AS mac_changes, any_value(active_uplink) AS active_uplink,
           any_value(standby_uplink) AS standby_uplink, any_value(policy) AS policy
    FROM dvport WHERE port IS NOT NULL GROUP BY 1, 2, 3),
dvh AS (
    SELECT d.source_id, d.switch, count(DISTINCT d.host) AS hosts, list(DISTINCT h.cluster ORDER BY h.cluster) AS clusters,
           any_value(h.datacenter) AS datacenter
    FROM dvs_host d LEFT JOIN host_x h ON h.source_id = d.source_id AND h.host = d.host GROUP BY 1, 2),
ss AS (
    SELECT source_id, coalesce(cluster, '(standalone)') AS cluster, switch, port_group, mode(vlan) AS vlan_raw,
           list(DISTINCT veat_vlan_label(vlan) ORDER BY veat_vlan_label(vlan)) AS vlan_values,
           count(DISTINCT host) AS hosts, any_value(datacenter) AS datacenter,
           bool_or(coalesce(promiscuous, false)) AS promiscuous, bool_or(coalesce(forged_transmits, false)) AS forged_transmits,
           bool_or(coalesce(mac_changes, false)) AS mac_changes, any_value(policy) AS policy
    FROM vport WHERE port_group IS NOT NULL GROUP BY 1, 2, 3, 4),
u AS (
    SELECT dv.source_id, 'VDS' AS switch_type, dv.switch, dv.port_group, NULL::VARCHAR AS cluster,
           coalesce(dvh.clusters, []::VARCHAR[]) AS clusters, coalesce(dvh.hosts, 0) AS hosts,
           coalesce(dvh.datacenter, s.datacenter) AS datacenter, dv.vlan_raw, [veat_vlan_label(dv.vlan_raw)] AS vlan_values,
           dv.port_type, dv.promiscuous, dv.forged_transmits, dv.mac_changes, dv.active_uplink, dv.standby_uplink, dv.policy,
           s.max_mtu AS switch_mtu,
           dv.port_group ILIKE '%dvuplink%' OR dv.port_group ILIKE '%-uplinks-%' OR coalesce(dv.port_type, '') ILIKE '%uplink%' AS is_uplink
    FROM dv LEFT JOIN dvh ON dvh.source_id = dv.source_id AND dvh.switch = dv.switch
    LEFT JOIN dvswitch s ON s.source_id = dv.source_id AND s.switch = dv.switch
    UNION ALL
    SELECT ss.source_id, 'VSS', ss.switch, ss.port_group, ss.cluster, [ss.cluster], ss.hosts, ss.datacenter, ss.vlan_raw,
           ss.vlan_values, NULL, ss.promiscuous, ss.forged_transmits, ss.mac_changes, NULL, NULL, ss.policy,
           (SELECT max(w.mtu) FROM vswitch w WHERE w.source_id = ss.source_id AND coalesce(w.cluster, '(standalone)') = ss.cluster
                                               AND w.switch = ss.switch) AS switch_mtu,
           false
    FROM ss)
SELECT concat_ws('|', u.source_id, u.switch_type, u.switch, coalesce(u.cluster, ''), u.port_group) AS pg_key,
       u.*, x.vcenter,
       CASE WHEN u.is_uplink THEN 'uplink' ELSE veat_vlan_type(u.vlan_raw) END AS vlan_type,
       CASE WHEN u.is_uplink THEN NULL ELSE veat_vlan_id(u.vlan_raw) END AS vlan_id,
       CASE WHEN u.is_uplink THEN 'Uplinks' ELSE veat_vlan_label(u.vlan_raw) END AS vlan_label,
       len(u.vlan_values) AS vlan_variants
FROM u LEFT JOIN source x ON x.id = u.source_id
"""

_NIC = """
CREATE OR REPLACE TABLE nic_x AS
SELECT n.source_id, coalesce(n.vm_id, n.vm) AS k, n.vm, coalesce(n.cluster, '(standalone)') AS cluster, n.datacenter, n.host,
       n.nic_label, n.adapter, n.network AS port_group, n.switch, n.connected, n.mac, n.ipv4,
       coalesce(v.is_on, false) AS is_on, coalesce(v.template, false) AS template,
       coalesce(pd.pg_key, ps.pg_key) AS pg_key, coalesce(pd.switch_type, ps.switch_type) AS switch_type,
       coalesce(pd.vlan_type, ps.vlan_type) AS vlan_type, coalesce(pd.vlan_id, ps.vlan_id) AS vlan_id,
       coalesce(pd.vlan_label, ps.vlan_label) AS vlan_label
FROM vm_nic n
LEFT JOIN vm_x v ON v.source_id = n.source_id AND coalesce(v.vm_id, v.vm) = coalesce(n.vm_id, n.vm)
LEFT JOIN pg_x pd ON pd.switch_type = 'VDS' AND pd.source_id = n.source_id AND pd.switch = n.switch AND pd.port_group = n.network
LEFT JOIN pg_x ps ON ps.switch_type = 'VSS' AND ps.source_id = n.source_id AND ps.cluster = coalesce(n.cluster, '(standalone)')
                 AND ps.switch = n.switch AND ps.port_group = n.network
"""

_VM_IP = f"""
CREATE OR REPLACE TABLE vm_ip AS
WITH s AS (
    SELECT n.* EXCLUDE (ipv4), trim(x.ip) AS ip
    FROM nic_x n, unnest(regexp_split_to_array(coalesce(n.ipv4, ''), '[,;\\s]+')) AS x(ip)
    WHERE trim(x.ip) <> '' AND NOT n.template),
p AS (SELECT *, {_ip_int('ip')} AS ip_int FROM s)
SELECT * FROM p
WHERE ip_int IS NOT NULL AND (ip_int >> 24) NOT IN (0, 127) AND (ip_int >> 24) < 224
QUALIFY row_number() OVER (PARTITION BY source_id, k, ip ORDER BY nic_label) = 1
"""

_VMK = f"""
CREATE OR REPLACE TABLE vmk_x AS
WITH k AS (
    SELECT m.source_id, m.host, coalesce(m.cluster, h.cluster, '(standalone)') AS cluster, coalesce(m.datacenter, h.datacenter) AS datacenter,
           m.device, m.port_group, trim(m.ip) AS ip, trim(m.subnet_mask) AS subnet_mask, nullif(trim(m.gateway), '0.0.0.0') AS gateway,
           m.mtu, coalesce(m.dhcp, false) AS dhcp, m.mac, {_ip_int('m.ip')} AS ip_int, {_ip_int('m.subnet_mask')} AS mask_int
    FROM vmk m LEFT JOIN host_x h ON h.source_id = m.source_id AND h.host = m.host),
pd AS (
    SELECT dh.source_id, dh.host, p.port_group, any_value(p.switch) AS switch, any_value(p.pg_key) AS pg_key,
           any_value(p.vlan_type) AS vlan_type, any_value(p.vlan_id) AS vlan_id, any_value(p.vlan_label) AS vlan_label,
           any_value(p.switch_mtu) AS switch_mtu
    FROM dvs_host dh JOIN pg_x p ON p.switch_type = 'VDS' AND p.source_id = dh.source_id AND p.switch = dh.switch
    GROUP BY 1, 2, 3),
ps AS (
    SELECT vp.source_id, vp.host, vp.port_group, any_value(vp.switch) AS switch, any_value(vp.vlan) AS vlan
    FROM vport vp GROUP BY 1, 2, 3)
SELECT k.*, x.vcenter,
       CASE WHEN k.mask_int IS NOT NULL THEN bit_count(k.mask_int) END AS prefix,
       CASE WHEN k.ip_int IS NOT NULL AND k.mask_int IS NOT NULL THEN k.ip_int & k.mask_int END AS net_int,
       CASE WHEN pd.port_group IS NOT NULL THEN 'VDS' WHEN ps.port_group IS NOT NULL THEN 'VSS' END AS switch_type,
       coalesce(pd.switch, ps.switch) AS switch,
       coalesce(pd.pg_key, CASE WHEN ps.port_group IS NOT NULL THEN concat_ws('|', k.source_id, 'VSS', ps.switch, k.cluster, k.port_group) END) AS pg_key,
       coalesce(pd.vlan_type, veat_vlan_type(ps.vlan)) AS vlan_type, coalesce(pd.vlan_id, veat_vlan_id(ps.vlan)) AS vlan_id,
       coalesce(pd.vlan_label, CASE WHEN ps.port_group IS NOT NULL THEN veat_vlan_label(ps.vlan) END) AS vlan_label,
       coalesce(pd.switch_mtu, (SELECT max(w.mtu) FROM vswitch w WHERE w.source_id = k.source_id AND w.host = k.host AND w.switch = ps.switch)) AS switch_mtu,
       CASE WHEN regexp_matches(lower(coalesce(k.port_group, '')), 'vmotion') THEN 'vMotion'
            WHEN regexp_matches(lower(coalesce(k.port_group, '')), 'witness') THEN 'vSAN witness'
            WHEN regexp_matches(lower(coalesce(k.port_group, '')), 'vsan') THEN 'vSAN'
            WHEN regexp_matches(lower(coalesce(k.port_group, '')), 'nfs|iscsi|storage|nvme') THEN 'Storage'
            WHEN regexp_matches(lower(coalesce(k.port_group, '')), 'replic') THEN 'Replication'
            WHEN regexp_matches(lower(coalesce(k.port_group, '')), '(^|[^a-z])ft([^a-z]|$)|fault') THEN 'Fault tolerance'
            WHEN regexp_matches(lower(coalesce(k.port_group, '')), 'tep|vtep|overlay|nsx|vxw') THEN 'NSX TEP'
            WHEN regexp_matches(lower(coalesce(k.port_group, '')), 'mgmt|management|mgt') OR k.device = 'vmk0' THEN 'Management'
            ELSE 'Other' END AS traffic
FROM k
LEFT JOIN pd ON pd.source_id = k.source_id AND pd.host = k.host AND pd.port_group = k.port_group
LEFT JOIN ps ON ps.source_id = k.source_id AND ps.host = k.host AND ps.port_group = k.port_group
LEFT JOIN source x ON x.id = k.source_id
"""


def build(cur: Cur) -> None:
    cur.execute(_MACROS)
    for sql in (_PG, _NIC, _VM_IP, _VMK):
        cur.execute(sql)


# ---- read models ----------------------------------------------------------------------------------------------

def _scope(net: int) -> str:
    a = ipaddress.IPv4Address(net)
    if a in ipaddress.IPv4Network("169.254.0.0/16"):
        return "link-local"
    if a in ipaddress.IPv4Network("100.64.0.0/10"):
        return "shared (CGNAT)"
    return "private" if a.is_private else "public"


def _cidr(net: int | None, prefix: int | None) -> str | None:
    return None if net is None or prefix is None else f"{ipaddress.IPv4Address(int(net))}/{int(prefix)}"


def _usable(prefix: int) -> int:
    return max(1, 2 ** (32 - prefix) - (2 if prefix < 31 else 0))


def _mask(prefix: int) -> int:
    return (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF


def vlans(cur: Cur, prefix: int) -> list[dict[str, Any]]:
    """VLAN ids in use, per datacenter (a VLAN id in two sites is two layer-2 domains)."""
    m = _mask(prefix)
    out = rows(cur, f"""
        WITH pg AS (SELECT * FROM pg_x WHERE vlan_type IN ('access', 'pvlan') AND vlan_id IS NOT NULL),
        nic AS (SELECT pg_key, count(*) AS nics, count(DISTINCT (source_id, k)) AS vms,
                       count(DISTINCT (source_id, k)) FILTER (WHERE is_on) AS vms_on
                FROM nic_x WHERE NOT template GROUP BY 1),
        vk AS (SELECT pg_key, count(*) AS vmks, list(DISTINCT [net_int, prefix]) FILTER (WHERE net_int IS NOT NULL) AS nets
               FROM vmk_x GROUP BY 1),
        ip AS (SELECT pg_key, list(DISTINCT ip_int & {m}) AS nets, count(DISTINCT ip) AS ips FROM vm_ip GROUP BY 1)
        SELECT pg.vcenter, pg.datacenter, pg.vlan_id, any_value(pg.vlan_type) AS vlan_type,
               list(DISTINCT pg.port_group ORDER BY pg.port_group) AS port_groups,
               list(DISTINCT pg.switch ORDER BY pg.switch) AS switches,
               list(DISTINCT pg.switch_type ORDER BY pg.switch_type) AS switch_types,
               list_sort(list_distinct(flatten(list(pg.clusters)))) AS clusters,
               coalesce(sum(nic.nics), 0) AS vm_nics, coalesce(sum(nic.vms), 0) AS vms, coalesce(sum(nic.vms_on), 0) AS vms_on,
               coalesce(sum(vk.vmks), 0) AS vmks, coalesce(sum(ip.ips), 0) AS ips,
               flatten(list(ip.nets) FILTER (WHERE ip.nets IS NOT NULL)) AS vm_nets,
               flatten(list(vk.nets) FILTER (WHERE vk.nets IS NOT NULL)) AS vmk_nets
        FROM pg LEFT JOIN nic USING (pg_key) LEFT JOIN vk USING (pg_key) LEFT JOIN ip USING (pg_key)
        GROUP BY ALL ORDER BY pg.datacenter, pg.vlan_id""")
    for r in out:
        nets = {_cidr(n, prefix) for n in r.pop("vm_nets") or []} | {_cidr(n, p) for n, p in r.pop("vmk_nets") or []}
        r["subnets"] = sorted(nets - {None}, key=ipaddress.IPv4Network)
        r["in_use"] = bool(r["vm_nics"] or r["vmks"])
    return out


def port_groups(cur: Cur, prefix: int) -> list[dict[str, Any]]:
    m = _mask(prefix)
    out = rows(cur, f"""
        WITH nic AS (SELECT pg_key, count(*) AS nics, count(DISTINCT (source_id, k)) AS vms,
                            count(DISTINCT (source_id, k)) FILTER (WHERE is_on) AS vms_on,
                            list(DISTINCT adapter ORDER BY adapter) FILTER (WHERE adapter IS NOT NULL) AS adapters
                     FROM nic_x WHERE NOT template GROUP BY 1),
        vk AS (SELECT pg_key, count(*) AS vmks, list(DISTINCT traffic ORDER BY traffic) AS traffic FROM vmk_x GROUP BY 1),
        ip AS (SELECT pg_key, count(DISTINCT ip) AS ips, list(DISTINCT ip_int & {m}) AS nets FROM vm_ip GROUP BY 1)
        SELECT p.pg_key, p.source_id, p.vcenter, p.datacenter, p.switch_type, p.switch, p.port_group, p.cluster, p.clusters, p.hosts,
               p.vlan_raw, p.vlan_type, p.vlan_id, p.vlan_label, p.vlan_values, p.vlan_variants, p.is_uplink, p.port_type,
               p.promiscuous, p.forged_transmits, p.mac_changes, p.active_uplink, p.standby_uplink, p.policy, p.switch_mtu,
               coalesce(nic.nics, 0) AS vm_nics, coalesce(nic.vms, 0) AS vms, coalesce(nic.vms_on, 0) AS vms_on, nic.adapters,
               coalesce(vk.vmks, 0) AS vmks, vk.traffic, coalesce(ip.ips, 0) AS ips, ip.nets
        FROM pg_x p LEFT JOIN nic USING (pg_key) LEFT JOIN vk USING (pg_key) LEFT JOIN ip USING (pg_key)
        ORDER BY p.datacenter, p.switch, p.vlan_id NULLS LAST, p.port_group""")
    for r in out:
        r["subnets"] = sorted((_cidr(n, prefix) for n in (r.pop("nets") or [])), key=ipaddress.IPv4Network)
    return out


def subnets(cur: Cur, prefix: int) -> list[dict[str, Any]]:
    """IP ranges in use: VM subnets inferred at ``prefix`` plus the exact VMkernel subnets."""
    m = _mask(prefix)
    vm = rows(cur, f"""
        SELECT ip_int & {m} AS net, count(DISTINCT ip) AS ips, count(DISTINCT (source_id, k)) AS vms,
               min(ip_int) AS first_int, max(ip_int) AS last_int,
               list(DISTINCT vlan_label ORDER BY vlan_label) FILTER (WHERE vlan_label IS NOT NULL) AS vlans,
               list(DISTINCT vlan_id ORDER BY vlan_id) FILTER (WHERE vlan_id IS NOT NULL) AS vlan_ids,
               list(DISTINCT port_group ORDER BY port_group) AS port_groups,
               list(DISTINCT datacenter ORDER BY datacenter) FILTER (WHERE datacenter IS NOT NULL) AS datacenters,
               list(DISTINCT cluster ORDER BY cluster) AS clusters,
               list(DISTINCT vlan_type) AS vlan_types
        FROM vm_ip GROUP BY 1""")
    vk = rows(cur, """
        SELECT net_int AS net, prefix, count(DISTINCT ip) AS ips, count(DISTINCT (source_id, host)) AS hosts,
               min(ip_int) AS first_int, max(ip_int) AS last_int,
               list(DISTINCT vlan_label ORDER BY vlan_label) FILTER (WHERE vlan_label IS NOT NULL) AS vlans,
               list(DISTINCT vlan_id ORDER BY vlan_id) FILTER (WHERE vlan_id IS NOT NULL) AS vlan_ids,
               list(DISTINCT port_group ORDER BY port_group) AS port_groups,
               list(DISTINCT datacenter ORDER BY datacenter) FILTER (WHERE datacenter IS NOT NULL) AS datacenters,
               list(DISTINCT cluster ORDER BY cluster) AS clusters,
               list(DISTINCT gateway ORDER BY gateway) FILTER (WHERE gateway IS NOT NULL) AS gateways,
               list(DISTINCT traffic ORDER BY traffic) AS traffic, list(DISTINCT mtu ORDER BY mtu) AS mtus
        FROM vmk_x WHERE net_int IS NOT NULL GROUP BY 1, 2""")
    out = []
    for kind, data in (("VMs", vm), ("VMkernel", vk)):
        for r in data:
            p = int(r.pop("prefix", None) or prefix)
            net = int(r.pop("net"))
            r.update(kind=kind, subnet=_cidr(net, p), network=str(ipaddress.IPv4Address(net)), prefix=p,
                     first=str(ipaddress.IPv4Address(int(r.pop("first_int")))), last=str(ipaddress.IPv4Address(int(r.pop("last_int")))),
                     scope=_scope(net), usable=_usable(p), net_int=net)
            r["used_pct"] = round(100 * r["ips"] / r["usable"], 1)
            r["inferred"] = kind == "VMs"
            r.setdefault("hosts", None)
            r.setdefault("vms", None)
            r.setdefault("gateways", [])
            r.setdefault("traffic", [])
            r.setdefault("mtus", [])
            out.append(r)
    out += supervisor_ranges(cur)
    out.sort(key=lambda r: (r["net_int"], r["prefix"] or 32, r["kind"]))
    return out


def vmkernel(cur: Cur) -> dict[str, Any]:
    """VMkernel networks per cluster and port group, plus every adapter."""
    groups = rows(cur, """
        SELECT source_id, vcenter, datacenter, cluster, port_group, any_value(switch_type) AS switch_type,
               any_value(switch) AS switch, list(DISTINCT traffic ORDER BY traffic) AS traffic, count(*) AS vmks,
               count(DISTINCT host) AS hosts, list(DISTINCT device ORDER BY device) AS devices,
               list(DISTINCT [net_int, prefix]) FILTER (WHERE net_int IS NOT NULL) AS nets,
               list(DISTINCT gateway ORDER BY gateway) FILTER (WHERE gateway IS NOT NULL) AS gateways,
               list(DISTINCT mtu ORDER BY mtu) FILTER (WHERE mtu IS NOT NULL) AS mtus, max(switch_mtu) AS switch_mtu,
               count(*) FILTER (WHERE dhcp) AS dhcp,
               list(DISTINCT vlan_label ORDER BY vlan_label) FILTER (WHERE vlan_label IS NOT NULL) AS vlans,
               min(ip_int) AS first_int, max(ip_int) AS last_int
        FROM vmk_x GROUP BY source_id, vcenter, datacenter, cluster, port_group
        ORDER BY datacenter, cluster, min(device), port_group""")
    for g in groups:
        g["subnets"] = sorted({_cidr(n, p) for n, p in g.pop("nets") or []} - {None}, key=ipaddress.IPv4Network)
        f, la = g.pop("first_int"), g.pop("last_int")
        g["range"] = f"{ipaddress.IPv4Address(int(f))} – {ipaddress.IPv4Address(int(la))}" if f is not None else None
    adapters = rows(cur, """
        SELECT source_id, vcenter, datacenter, cluster, host, device, port_group, traffic, ip, subnet_mask, prefix,
               net_int, gateway, mtu, switch_mtu, dhcp, switch_type, switch, vlan_label, mac
        FROM vmk_x ORDER BY datacenter, cluster, host, device""")
    for a in adapters:
        n = a.pop("net_int")
        a["network"] = _cidr(n, a["prefix"])
    return {"networks": groups, "adapters": adapters}


def conflicts(cur: Cur, prefix: int) -> list[dict[str, Any]]:
    """Addressing and configuration problems, worst first. Severity: conflict, warning, info."""
    m = _mask(prefix)
    out: list[dict[str, Any]] = []

    def add(sev: str, kind: str, title: str, obj: str, detail: str, **extra: Any) -> None:
        out.append({"severity": sev, "kind": kind, "title": title, "object": obj, "detail": detail,
                    "datacenter": extra.pop("datacenter", None), "cluster": extra.pop("cluster", None), **extra})

    # 1. the same address on more than one VM / VMkernel adapter. Reuse across isolated (no-VLAN) segments is
    #    normal for cloud tenants: it is summarised per subnet below rather than listed address by address.
    reused: dict[int, int] = {}
    for r in rows(cur, """
        WITH o AS (
            SELECT ip, ip_int, 'VM ' || vm AS owner, datacenter, cluster, port_group, vlan_type, vlan_label, is_on FROM vm_ip
            UNION ALL
            SELECT ip, ip_int, 'VMkernel ' || host || ' ' || device, datacenter, cluster, port_group, vlan_type, vlan_label, true
            FROM vmk_x WHERE ip_int IS NOT NULL)
        SELECT ip, any_value(ip_int) AS ip_int, list(DISTINCT owner ORDER BY owner) AS owners,
               list(DISTINCT port_group ORDER BY port_group) AS port_groups, list(DISTINCT vlan_label ORDER BY vlan_label) AS vlans,
               list(DISTINCT datacenter ORDER BY datacenter) FILTER (WHERE datacenter IS NOT NULL) AS datacenters,
               list(DISTINCT cluster ORDER BY cluster) AS clusters,
               bool_and(vlan_type = 'none') AS all_overlay, count(DISTINCT port_group) AS n_pg
        FROM o WHERE (ip_int >> 16) <> 43518  -- 169.254/16 is reported separately
        GROUP BY ip HAVING count(DISTINCT owner) > 1 ORDER BY ip_int"""):
        owners = r["owners"]
        who = ", ".join(owners[:4]) + (f" and {len(owners) - 4} more" if len(owners) > 4 else "")
        if r["all_overlay"] and r["n_pg"] > 1:
            net = int(r["ip_int"]) & m
            reused[net] = reused.get(net, 0) + 1
        elif len(r["datacenters"] or []) > 1:
            add("warning", "duplicate_ip", "Same IP address in several datacenters", r["ip"],
                f"{who} in {', '.join(r['datacenters'])}: a DR copy, or overlapping address plans",
                port_groups=r["port_groups"], vlans=r["vlans"], datacenter=", ".join(r["datacenters"]), items=len(owners))
        else:
            add("conflict", "duplicate_ip", "Duplicate IP address", r["ip"],
                f"{who} report this address" + (f" on {', '.join(r['port_groups'][:3])}" if r["port_groups"] else ""),
                port_groups=r["port_groups"], vlans=r["vlans"], datacenter=", ".join(r["datacenters"] or []),
                cluster=", ".join(r["clusters"] or []), items=len(owners))

    # 2. a subnet seen on more than one VLAN (VM subnets at the chosen prefix, VMkernel subnets exact)
    for r in rows(cur, f"""
        WITH s AS (
            SELECT ip_int & {m} AS net, {prefix} AS prefix, datacenter, vlan_id, vlan_type, port_group FROM vm_ip
            UNION ALL
            SELECT net_int, prefix, datacenter, vlan_id, vlan_type, port_group FROM vmk_x WHERE net_int IS NOT NULL)
        SELECT net, prefix, list(DISTINCT datacenter ORDER BY datacenter) FILTER (WHERE datacenter IS NOT NULL) AS dcs,
               list(DISTINCT vlan_id ORDER BY vlan_id) FILTER (WHERE vlan_type = 'access') AS vlan_ids,
               max(n_dc_vlans) AS max_vlans_in_dc,
               list(DISTINCT port_group ORDER BY port_group) FILTER (WHERE vlan_type = 'none') AS overlay_pgs
        FROM (SELECT *, count(DISTINCT vlan_id) FILTER (WHERE vlan_type = 'access') OVER (PARTITION BY net, prefix, datacenter) AS n_dc_vlans FROM s)
        GROUP BY net, prefix
        HAVING count(DISTINCT (datacenter, vlan_id)) FILTER (WHERE vlan_type = 'access') > 1 OR len(overlay_pgs) > 1
        ORDER BY net"""):
        cidr = _cidr(r["net"], r["prefix"])
        if len(r["vlan_ids"] or []) > 1 and (r["max_vlans_in_dc"] or 0) > 1:
            add("warning", "subnet_vlans", "Subnet on several VLANs", cidr,
                f"Addresses of {cidr} sit on VLANs {', '.join(map(str, r['vlan_ids']))}"
                + (" (inferred subnet: check the real mask)" if r["prefix"] == prefix else ""),
                vlans=[str(v) for v in r["vlan_ids"]], datacenter=", ".join(r["dcs"] or []))
        elif len(r["vlan_ids"] or []) > 1:
            add("info", "subnet_sites", "Same range in several datacenters", cidr,
                f"{cidr} is used on VLAN {', '.join(map(str, r['vlan_ids']))} in {', '.join(r['dcs'] or [])}",
                vlans=[str(v) for v in r["vlan_ids"]], datacenter=", ".join(r["dcs"] or []))
        if len(r["overlay_pgs"] or []) > 1:
            n = reused.get(int(r["net"]), 0) if r["prefix"] == prefix else 0
            add("info", "overlap", "Overlapping ranges on isolated networks", cidr,
                f"{cidr} is used on {len(r['overlay_pgs'])} no-VLAN segments ({', '.join(r['overlay_pgs'][:4])}"
                + (", …" if len(r["overlay_pgs"]) > 4 else "") + ")"
                + (f"; {n} address{'es' if n != 1 else ''} appear on more than one" if n else "")
                + ". Normal for isolated tenant networks; it matters if they are ever routed together",
                port_groups=r["overlay_pgs"], datacenter=", ".join(r["dcs"] or []), items=n or None)

    # 3. a VM whose address belongs to another VLAN's subnet: the subnet is the main one of a port group on a
    #    different VLAN, and only one or two addresses of this port group are in it (wrong address or wrong port group)
    for r in rows(cur, f"""
        WITH s AS (SELECT pg_key, port_group, vlan_id, datacenter, cluster, vm, ip, ip_int, ip_int & {m} AS net
                   FROM vm_ip WHERE (ip_int >> 16) <> 43518),
        t AS (SELECT pg_key, count(*) AS total FROM s GROUP BY 1),
        c AS (SELECT pg_key, net, count(*) AS n FROM s GROUP BY 1, 2),
        top AS (SELECT pg_key, arg_max(net, n) AS main_net, max(n) AS main_n, any_value(vlan_id) AS vlan_id,
                       any_value(datacenter) AS datacenter FROM c JOIN (SELECT DISTINCT pg_key, vlan_id, datacenter FROM s) USING (pg_key)
                GROUP BY 1),
        owner AS (SELECT datacenter, main_net AS net, list(DISTINCT vlan_id ORDER BY vlan_id) AS vlans FROM top
                  WHERE vlan_id IS NOT NULL GROUP BY 1, 2)
        SELECT s.vm, s.ip, s.port_group, s.vlan_id, s.datacenter, s.cluster, top.main_net, top.main_n, t.total, owner.vlans AS owner_vlans
        FROM s JOIN c USING (pg_key, net) JOIN t USING (pg_key) JOIN top USING (pg_key)
        JOIN owner ON owner.datacenter IS NOT DISTINCT FROM s.datacenter AND owner.net = s.net
        WHERE t.total >= 5 AND c.n <= 2 AND c.n * 5 <= t.total AND s.net <> top.main_net
          AND NOT list_contains(owner.vlans, s.vlan_id)
        ORDER BY s.datacenter, s.port_group, s.ip_int"""):
        main = _cidr(r["main_net"], prefix)
        add("warning", "stray_ip", "Address in another VLAN's subnet", f"{r['vm']} · {r['ip']}",
            f"{r['ip']} on {r['port_group']} (VLAN {r['vlan_id']}), where {r['main_n']} of {r['total']} addresses are in {main}; "
            f"its subnet belongs to VLAN {', '.join(map(str, r['owner_vlans']))}: wrong address or wrong port group",
            port_groups=[r["port_group"]], datacenter=r["datacenter"], cluster=r["cluster"])

    # 4. link-local (APIPA) addresses: DHCP failed or no address configured
    for r in rows(cur, """
        SELECT datacenter, cluster, list(DISTINCT vm ORDER BY vm) AS vms FROM vm_ip WHERE (ip_int >> 16) = 43518 GROUP BY 1, 2
        UNION ALL
        SELECT datacenter, cluster, list(DISTINCT host || ' ' || device ORDER BY host || ' ' || device) FROM vmk_x
        WHERE (ip_int >> 16) = 43518 GROUP BY 1, 2"""):
        add("warning", "apipa", "Link-local 169.254.x.x addresses", r["cluster"],
            f"{len(r['vms'])} adapter(s) without a real address: {', '.join(r['vms'][:5])}" + (" …" if len(r["vms"]) > 5 else ""),
            datacenter=r["datacenter"], cluster=r["cluster"], items=len(r["vms"]))

    # 5. a standard port group defined with different VLANs on the hosts of one cluster
    for r in rows(cur, "SELECT * FROM pg_x WHERE switch_type = 'VSS' AND vlan_variants > 1 ORDER BY datacenter, cluster, port_group"):
        add("warning", "vss_vlan", "Standard port group with different VLANs per host", f"{r['cluster']} · {r['port_group']}",
            f"{r['port_group']} on {r['switch']} uses {', '.join(r['vlan_values'])} across the hosts of {r['cluster']}: "
            "VMs lose connectivity when they move", datacenter=r["datacenter"], cluster=r["cluster"], port_groups=[r["port_group"]])

    # 6. VMkernel networks that are not consistent within a cluster, or larger than their switch's MTU
    for g in rows(cur, """
        SELECT datacenter, cluster, port_group, count(DISTINCT mtu) AS n_mtu, list(DISTINCT mtu ORDER BY mtu) AS mtus,
               count(DISTINCT gateway) AS n_gw, list(DISTINCT gateway ORDER BY gateway) FILTER (WHERE gateway IS NOT NULL) AS gws,
               count(DISTINCT (net_int, prefix)) FILTER (WHERE net_int IS NOT NULL) AS n_net,
               max(mtu) AS max_mtu, min(switch_mtu) AS switch_mtu,
               list(DISTINCT host ORDER BY host) FILTER (WHERE mtu > switch_mtu) AS over_hosts,
               count(*) FILTER (WHERE dhcp) AS dhcp, count(*) AS n
        FROM vmk_x WHERE cluster <> '(standalone)' GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"""):
        obj = f"{g['cluster']} · {g['port_group']}"
        if g["n_mtu"] > 1:
            add("warning", "vmk_mtu", "VMkernel MTU differs between hosts", obj,
                f"MTU {', '.join(map(str, g['mtus']))} on {g['port_group']}: jumbo frames fail between the hosts that differ",
                datacenter=g["datacenter"], cluster=g["cluster"], port_groups=[g["port_group"]])
        if g["over_hosts"]:
            add("conflict", "vmk_mtu_switch", "VMkernel MTU above the switch MTU", obj,
                f"MTU {g['max_mtu']} on the VMkernel adapter but {g['switch_mtu']} on the switch "
                f"({len(g['over_hosts'])} host{'s' if len(g['over_hosts']) != 1 else ''}): large frames are dropped",
                datacenter=g["datacenter"], cluster=g["cluster"], port_groups=[g["port_group"]], items=len(g["over_hosts"]))
        if g["n_gw"] > 1:
            add("warning", "vmk_gateway", "VMkernel gateways differ between hosts", obj,
                f"Gateways {', '.join(g['gws'])} on {g['port_group']}", datacenter=g["datacenter"], cluster=g["cluster"],
                port_groups=[g["port_group"]])
        if g["n_net"] > 1:
            add("warning", "vmk_subnet", "VMkernel adapters in different subnets", obj,
                f"{g['n_net']} subnets on {g['port_group']} in one cluster: check addressing and masks",
                datacenter=g["datacenter"], cluster=g["cluster"], port_groups=[g["port_group"]])
        if 0 < g["dhcp"] < g["n"]:
            add("info", "vmk_dhcp", "Mixed DHCP and static VMkernel addressing", obj,
                f"{g['dhcp']} of {g['n']} adapters use DHCP", datacenter=g["datacenter"], cluster=g["cluster"])

    # 7. one switch with several port groups on the same VLAN (duplicates, or names that drifted apart)
    for r in rows(cur, """
        SELECT datacenter, switch_type, switch, cluster, vlan_id, list(DISTINCT port_group ORDER BY port_group) AS pgs
        FROM pg_x WHERE vlan_type = 'access' GROUP BY ALL HAVING count(DISTINCT port_group) > 1
        ORDER BY datacenter, switch, cluster, vlan_id"""):
        where = r["switch"] + (f" ({r['cluster']})" if r["cluster"] else "")
        add("info", "vlan_names", "Several port groups for one VLAN on a switch", f"{where} · VLAN {r['vlan_id']}",
            f"{', '.join(r['pgs'][:5])}" + (" …" if len(r["pgs"]) > 5 else "") + f" all carry VLAN {r['vlan_id']} on {where}",
            datacenter=r["datacenter"], cluster=r["cluster"], vlans=[str(r["vlan_id"])], port_groups=r["pgs"])

    # 8. vSphere Supervisor and NSX VPC address ranges (VEAT Collector exports)
    sv_ranges = supervisor.ranges(cur)
    if sv_ranges:
        _supervisor_conflicts(cur, prefix, sv_ranges, add)

    rank = {"conflict": 0, "warning": 1, "info": 2}
    out.sort(key=lambda c: (rank[c["severity"]], c["kind"], c["datacenter"] or "", c["object"]))
    return out


def _overlap(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return a["first"] <= b["last"] and b["first"] <= a["last"]


def _supervisor_conflicts(cur: Cur, prefix: int, sv_ranges: list[dict[str, Any]], add: Any) -> None:
    """Supervisor and VPC ranges against each other and against the VLAN-backed VM and VMkernel subnets.

    Roles (see :func:`supervisor.ranges`): internal ranges stay inside the Supervisor or VPC, routed ranges are reachable
    from the physical network, workload and control plane ranges sit on port groups whose VKS node and control plane
    VMs legitimately use them, so those are only checked against VMkernel addresses.
    """
    m, size = _mask(prefix), 2 ** (32 - prefix)
    vm_nets = [{**r, "first": int(r["net"]), "last": int(r["net"]) + size - 1, "label": _cidr(r["net"], prefix)} for r in rows(cur, f"""
        SELECT ip_int & {m} AS net, count(DISTINCT ip) AS ips, list(DISTINCT vlan_label ORDER BY vlan_label) FILTER (WHERE vlan_label IS NOT NULL) AS vlans,
               list(DISTINCT port_group ORDER BY port_group) AS port_groups,
               list(DISTINCT datacenter ORDER BY datacenter) FILTER (WHERE datacenter IS NOT NULL) AS dcs
        FROM vm_ip WHERE vlan_type IN ('access', 'untagged', 'pvlan') AND (ip_int >> 16) <> 43518 GROUP BY 1""")]
    vmk_nets = [{**r, "first": int(r["net"]), "last": int(r["net"]) + 2 ** (32 - int(r["prefix"])) - 1, "label": _cidr(r["net"], r["prefix"])}
                for r in rows(cur, """
        SELECT net_int AS net, prefix, list(DISTINCT port_group ORDER BY port_group) AS port_groups,
               list(DISTINCT traffic ORDER BY traffic) AS traffic,
               list(DISTINCT datacenter ORDER BY datacenter) FILTER (WHERE datacenter IS NOT NULL) AS dcs
        FROM vmk_x WHERE net_int IS NOT NULL AND prefix BETWEEN 8 AND 32 GROUP BY 1, 2""")]
    vmk_ips = rows(cur, "SELECT ip, ip_int, host, device, datacenter, cluster FROM vmk_x WHERE ip_int IS NOT NULL")

    def who(r: dict[str, Any]) -> str:
        return f"{r['kind']} {r['range']} of {r['owner_kind']} {r['owner']}"

    # within one Supervisor: its internal ranges must not overlap the ranges it routes or sits on
    for s in {(r["source_id"], r["supervisor"]) for r in sv_ranges if r["owner_kind"] == "Supervisor"}:
        mine = [r for r in sv_ranges if (r["source_id"], r["supervisor"]) == s and r["owner_kind"] == "Supervisor"]
        for a in (r for r in mine if r["role"] == "internal"):
            for b in (r for r in mine if r["role"] != "internal"):
                if _overlap(a, b):
                    add("conflict", "sv_overlap", "Supervisor ranges overlap", f"{s[1]} · {a['range']}",
                        f"{a['kind']} {a['range']} overlaps {b['kind']} {b['range']} of the same Supervisor: traffic to those addresses is misrouted",
                        datacenter=a.get("datacenter"))
    # between Supervisors: routed, workload and control plane ranges must be unique
    shared = [r for r in sv_ranges if r["owner_kind"] == "Supervisor" and r["role"] != "internal"]
    for i, a in enumerate(shared):
        for b in shared[i + 1:]:
            if a["supervisor"] != b["supervisor"] and _overlap(a, b):
                same_vc = a["source_id"] == b["source_id"]
                add("conflict" if same_vc else "warning", "sv_overlap_other", "Supervisors share an address range", f"{a['range']} · {b['range']}",
                    f"{who(a)} overlaps {who(b)}" + ("" if same_vc else " (different vCenters: a conflict if they share a network)"),
                    datacenter=a.get("datacenter"))
    # routed ranges inside VLAN subnets in use, any range on a VMkernel subnet, control plane addresses on VMkernel adapters
    reported: set[tuple[str, str, str]] = set()
    for r in sv_ranges:
        nets = ([("VM subnet", n) for n in vm_nets] if r["role"] in ("routed", "internal") else []) + [("VMkernel subnet", n) for n in vmk_nets]
        for what, n in nets:
            if not _overlap(r, n) or (r["range"], what, n["label"]) in reported:
                continue
            if r["role"] in ("control", "workload") and what == "VMkernel subnet":
                if r["role"] == "workload":
                    add("info", "sv_vmk_subnet", "Supervisor workload network on a VMkernel subnet", f"{r['owner']} · {r['range']}",
                        f"{who(r)} lies in the VMkernel subnet {n['label']} ({', '.join(n['traffic'] or [])}): keep workload and host traffic apart",
                        datacenter=", ".join(n["dcs"] or []) or r.get("datacenter"), port_groups=n["port_groups"])
                    reported.add((r["range"], what, n["label"]))
                continue
            reported.add((r["range"], what, n["label"]))
            where = (f"VLAN {', '.join(n['vlans'])}" if what == "VM subnet" and n.get("vlans") else
                     ", ".join(n.get("traffic") or n.get("port_groups") or []))
            if r["role"] == "routed":
                add("warning", "sv_vlan_overlap", f"{r['owner_kind']} range overlaps a {what}", f"{r['owner']} · {r['range']}",
                    f"{who(r)} overlaps the {what} {n['label']}" + (f" ({where})" if where else "")
                    + ": the same addresses are used by the physical network and by NSX",
                    datacenter=", ".join(n["dcs"] or []) or r.get("datacenter"), port_groups=n["port_groups"])
            else:
                sev = "warning" if r["kind"] == "Service CIDR" and what == "VMkernel subnet" else "info"
                add(sev, "sv_private_overlap", f"{r['owner_kind']} private range overlaps a {what}", f"{r['owner']} · {r['range']}",
                    f"{who(r)} overlaps the {what} {n['label']}" + (f" ({where})" if where else "")
                    + ": workloads behind it cannot reach those addresses",
                    datacenter=", ".join(n["dcs"] or []) or r.get("datacenter"), port_groups=n["port_groups"])
    for r in (r for r in sv_ranges if r["role"] == "control"):
        hit = [k for k in vmk_ips if r["first"] <= int(k["ip_int"]) <= r["last"]]
        if hit:
            add("conflict", "sv_cp_ip", "Supervisor control plane address on a VMkernel adapter", f"{r['owner']} · {r['range']}",
                f"{', '.join(k['host'] + ' ' + k['device'] + ' (' + k['ip'] + ')' for k in hit[:4])} use addresses of {who(r)}",
                datacenter=hit[0]["datacenter"], cluster=hit[0]["cluster"], items=len(hit))
    # IP blocks running out of addresses
    rules = supervisor.refdata.supervisor_rules()
    warn, crit = rules.get("ipblock_warn_pct", 80), rules.get("ipblock_crit_pct", 95)
    for b in rows(cur, f"SELECT * FROM ipblock_x WHERE used_pct >= {warn} ORDER BY used_pct DESC"):
        add("conflict" if b["used_pct"] >= crit else "warning", "ipblock_usage", "NSX IP block running out of addresses",
            f"{b['ip_block']} ({b['kind']})", f"{b['used_ips']} of {b['total_ips']} addresses used ({b['used_pct']} %) in project {b['project']}",
            items=b["used_ips"])


def supervisor_ranges(cur: Cur) -> list[dict[str, Any]]:
    """Supervisor and VPC ranges as rows of the IP ranges table."""
    out = []
    blocks = {(b["source_id"], b["ip_block"]): b for b in rows(cur, "SELECT * FROM ipblock_x")} if supervisor.present(cur) else {}
    clusters = {(r["source_id"], r["supervisor"]): r["clusters"] for r in rows(cur,
                "SELECT source_id, supervisor, cluster_list AS clusters FROM sv_x")} if blocks or supervisor.present(cur) else {}
    for r in supervisor.ranges(cur):
        b = blocks.get((r["source_id"], r["owner"])) if r["owner_kind"] == "IP block" else None
        cidr = "/" in r["range"]
        net = ipaddress.ip_network(r["range"], strict=False) if cidr else None
        out.append({
            "kind": r["owner_kind"], "owner": r["owner"], "detail": r["kind"], "role": r["role"], "subnet": r["range"],
            "network": str(ipaddress.IPv4Address(r["first"])), "prefix": net.prefixlen if net else None, "net_int": r["first"],
            "first": str(ipaddress.IPv4Address(r["first"])), "last": str(ipaddress.IPv4Address(r["last"])), "scope": _scope(r["first"]),
            "usable": r["size"], "ips": b["used_ips"] if b else None, "used_pct": b["used_pct"] if b else None, "inferred": False,
            "vlans": [], "vlan_ids": [], "port_groups": [r["port_group"]] if r.get("port_group") else [],
            "datacenters": [r["datacenter"]] if r.get("datacenter") else [],
            "clusters": clusters.get((r["source_id"], r.get("supervisor")), []) if r.get("supervisor") else [],
            "hosts": None, "vms": None, "gateways": [], "traffic": [r["kind"]], "mtus": [],
        })
    return out


def overview(cur: Cur, prefix: int = 24) -> dict[str, Any]:
    prefix = min(max(int(prefix), 8), 30)
    v, pg, sn, vk, cf = vlans(cur, prefix), port_groups(cur, prefix), subnets(cur, prefix), vmkernel(cur), conflicts(cur, prefix)
    counts = {s: sum(1 for c in cf if c["severity"] == s) for s in ("conflict", "warning", "info")}
    ips = cur.execute("SELECT count(DISTINCT ip), count(DISTINCT (source_id, k)) FROM vm_ip").fetchone()
    return {
        "prefix": prefix,
        "summary": {
            "vlans": len({r["vlan_id"] for r in v}), "vlans_in_use": len({r["vlan_id"] for r in v if r["in_use"]}),
            "port_groups": sum(1 for p in pg if not p["is_uplink"]), "port_groups_unused": sum(1 for p in pg if not p["is_uplink"] and not p["vm_nics"] and not p["vmks"]),
            "trunks": sum(1 for p in pg if p["vlan_type"] == "trunk"), "no_vlan": sum(1 for p in pg if p["vlan_type"] == "none"),
            "subnets": sum(1 for s in sn if s["kind"] == "VMs"), "vmk_subnets": sum(1 for s in sn if s["kind"] == "VMkernel"),
            "sv_ranges": sum(1 for s in sn if s["kind"] not in ("VMs", "VMkernel")),
            "ips": ips[0], "vms_with_ip": ips[1], "vmks": len(vk["adapters"]), **counts,
        },
        "vlans": v, "port_groups": pg, "subnets": sn, "vmkernel": vk, "conflicts": cf,
    }
