"""VMware Cloud Director as VEAT Collector 1.8+ collects it (the ``cd_*`` tables of a Cloud Director export).

The build step adds a few derived tables:

* ``cd_vc_map``  - each vCenter registered in Cloud Director, matched to an imported vCenter export (by host name in
  its URL, by name or by instance UUID), so tenant VMs can be joined to the vCenter view;
* ``cd_vm_x``    - Cloud Director VMs with their vCenter VM (MoRef, else the "name (uuid)" name in vCenter);
* ``cd_extnet_x`` - external networks (provider gateways) with a readable backing kind;
* ``cd_edge_x``  - edge gateways with every provider gateway they are attached to (the collector names the first
  uplink; further uplinks are recognised by their gateway CIDR);
* ``cd_net_x``   - Org VDC networks with a kind (routed, isolated, imported, direct), the owner kind and VM counts;
* ``cd_nic_x``   - VM NICs resolved to their network;
* ``cd_vdc_x`` / ``cd_org_x`` - per Org VDC and per organization roll-ups.

``org_detail`` builds the organization's tenant topology (provider gateway -> edge gateway -> Org VDC / VDC group ->
networks -> vApps -> VMs) and, through ``vcfa``, its VCF Automation counterpart.
"""

from __future__ import annotations

from typing import Any

import duckdb

from ..store import one, rows

Cur = duckdb.DuckDBPyConnection

_BUILD = r"""
CREATE OR REPLACE TABLE cd_vc_map AS
WITH s AS (SELECT id, lower(vcenter) AS vc FROM source WHERE kind = 'vcenter'),
u AS (SELECT DISTINCT source_id, lower(vcenter_uuid) AS uuid FROM vm WHERE coalesce(vcenter_uuid, '') <> ''),
m AS (
    SELECT c.source_id AS cd_source, c.name AS vc_name, s.id AS vc_source, 1 AS prio
    FROM cd_vcenter c JOIN u ON u.uuid = lower(c.uuid) JOIN s ON s.id = u.source_id
    UNION ALL
    SELECT c.source_id, c.name, s.id, 2 FROM cd_vcenter c
    JOIN s ON s.vc = lower(regexp_extract(coalesce(c.url, ''), '^(?:[a-z]+://)?([^/:]+)', 1))
    UNION ALL
    SELECT c.source_id, c.name, s.id, 3 FROM cd_vcenter c JOIN s ON s.vc = lower(c.name))
SELECT cd_source, vc_name, vc_source FROM m QUALIFY row_number() OVER (PARTITION BY cd_source, vc_name ORDER BY prio) = 1;

CREATE OR REPLACE TABLE cd_vm_x AS
WITH x AS (SELECT source_id, vm_id, vm, coalesce(vm_id, vm) AS k, datacenter, cluster, host, vcenter, is_on, os_family,
                  guest_status_vcf, hw_version, tools_status FROM vm_x WHERE NOT template)
SELECT v.*, coalesce(v.status = 'POWERED_ON', false) AS is_on, m.vc_source,
       coalesce(a.k, b.k) AS vc_k, coalesce(a.vm, b.vm) AS vc_vm, coalesce(a.datacenter, b.datacenter) AS vc_datacenter,
       coalesce(a.cluster, b.cluster) AS vc_cluster, coalesce(a.host, b.host) AS vc_host,
       coalesce(a.guest_status_vcf, b.guest_status_vcf) AS guest_status_vcf,
       CASE WHEN m.vc_source IS NULL THEN 'not imported' WHEN coalesce(a.k, b.k) IS NULL THEN 'not found' ELSE 'matched' END AS vc_match
FROM cd_vm v
LEFT JOIN cd_vc_map m ON m.cd_source = v.source_id AND m.vc_name = v.vcenter
LEFT JOIN x a ON a.source_id = m.vc_source AND a.vm_id = v.moref
LEFT JOIN x b ON b.source_id = m.vc_source AND a.k IS NULL AND b.vm = v.vc_name;

CREATE OR REPLACE TABLE cd_extnet_x AS
SELECT n.*, CASE upper(coalesce(n.backing_type, ''))
                 WHEN 'NSXT_TIER0' THEN 'Tier-0' WHEN 'NSXT_VRF_TIER0' THEN 'Tier-0 VRF'
                 WHEN 'IMPORTED_T_LOGICAL_SWITCH' THEN 'NSX segment' WHEN 'DV_PORTGROUP' THEN 'Port group'
                 WHEN 'PORTGROUP' THEN 'Port group' WHEN '' THEN NULL ELSE n.backing_type END AS backing_kind,
       nullif(n.dedicated_org, '') IS NOT NULL AS dedicated
FROM cd_extnet n;

CREATE OR REPLACE TABLE cd_edge_x AS
WITH g AS (SELECT e.source_id, e.org, e.name, trim(x) AS cidr
           FROM cd_edge e, unnest(string_split(coalesce(e.gateway_cidr, ''), ',')) t(x) WHERE trim(x) <> ''),
xn AS (SELECT n.source_id, n.name AS ext, trim(x) AS cidr
       FROM cd_extnet n, unnest(string_split(coalesce(n.gateway_cidr, ''), ',')) t(x) WHERE trim(x) <> ''),
u AS (SELECT g.source_id, g.org, g.name, xn.ext FROM g JOIN xn ON xn.source_id = g.source_id AND xn.cidr = g.cidr
      UNION SELECT source_id, org, name, uplink FROM cd_edge WHERE uplink IS NOT NULL),
ul AS (SELECT source_id, org, name, list(DISTINCT ext ORDER BY ext) AS uplink_list FROM u GROUP BY ALL),
fw AS (SELECT source_id, org, edge, count(*) FILTER (WHERE category = 'User') AS user_rules FROM cd_fw GROUP BY ALL),
nat AS (SELECT source_id, org, edge, count(*) FILTER (WHERE upper(type) LIKE '%SNAT%' AND NOT upper(type) LIKE 'NO%') AS snat,
               count(*) FILTER (WHERE upper(type) LIKE '%DNAT%' AND NOT upper(type) LIKE 'NO%') AS dnat,
               count(*) FILTER (WHERE upper(type) = 'REFLEXIVE') AS reflexive
        FROM cd_nat WHERE NOT coalesce(system_rule, false) GROUP BY ALL),
lb AS (SELECT source_id, org, edge, count(*) AS virtual_services FROM cd_lb_vs GROUP BY ALL),
rt AS (SELECT source_id, org, edge, count(*) AS static_routes FROM cd_route WHERE NOT coalesce(system_owned, false) GROUP BY ALL)
SELECT e.*, coalesce(ul.uplink_list, []) AS uplink_list, coalesce(fw.user_rules, 0) AS fw_user_rules,
       coalesce(nat.snat, 0) AS snat_rules, coalesce(nat.dnat, 0) AS dnat_rules, coalesce(nat.reflexive, 0) AS reflexive_rules,
       coalesce(lb.virtual_services, 0) AS virtual_services, coalesce(rt.static_routes, 0) AS static_routes,
       coalesce(e.owner_type = 'VDC group', false) AS group_owned
FROM cd_edge e
LEFT JOIN ul ON ul.source_id = e.source_id AND ul.org IS NOT DISTINCT FROM e.org AND ul.name = e.name
LEFT JOIN fw ON fw.source_id = e.source_id AND fw.org IS NOT DISTINCT FROM e.org AND fw.edge = e.name
LEFT JOIN nat ON nat.source_id = e.source_id AND nat.org IS NOT DISTINCT FROM e.org AND nat.edge = e.name
LEFT JOIN lb ON lb.source_id = e.source_id AND lb.org IS NOT DISTINCT FROM e.org AND lb.edge = e.name
LEFT JOIN rt ON rt.source_id = e.source_id AND rt.org IS NOT DISTINCT FROM e.org AND rt.edge = e.name;

CREATE OR REPLACE TABLE cd_group_vdc AS
SELECT g.source_id, g.org, g.name AS vdc_group, trim(x) AS vdc
FROM cd_vdcgroup g, unnest(string_split(coalesce(g.vdcs, ''), ',')) t(x) WHERE trim(x) <> '';

CREATE OR REPLACE TABLE cd_net_x AS
SELECT row_number() OVER (ORDER BY n.source_id, n.org, n.owner, n.name) AS net_id, n.*,
       CASE WHEN upper(n.type) IN ('NAT_ROUTED', 'ROUTED') THEN 'routed' WHEN upper(n.type) = 'ISOLATED' THEN 'isolated'
            WHEN upper(n.type) = 'OPAQUE' THEN 'imported' WHEN upper(n.type) LIKE 'DIRECT%' THEN 'direct'
            WHEN upper(n.type) = 'CROSS_VDC' THEN 'routed' ELSE lower(coalesce(n.type, 'other')) END AS kind,
       EXISTS (SELECT 1 FROM cd_vdcgroup g WHERE g.source_id = n.source_id AND g.org IS NOT DISTINCT FROM n.org AND g.name = n.owner) AS group_owned
FROM cd_net n;

CREATE OR REPLACE TABLE cd_nic_x AS
WITH c AS (
    SELECT i.source_id, i.org, i.vdc, i.vapp, i.vm, i.nic, i.network, n.net_id,
           CASE WHEN n.owner = i.vdc THEN 1 WHEN gv.vdc IS NOT NULL THEN 2 ELSE 3 END AS prio
    FROM cd_vm_nic i
    LEFT JOIN cd_net_x n ON n.source_id = i.source_id AND n.org IS NOT DISTINCT FROM i.org AND n.name = i.network
    LEFT JOIN cd_group_vdc gv ON gv.source_id = n.source_id AND gv.org IS NOT DISTINCT FROM n.org AND gv.vdc_group = n.owner
                              AND gv.vdc = i.vdc)
SELECT i.*, c.net_id FROM cd_vm_nic i
LEFT JOIN (SELECT * FROM c QUALIFY row_number() OVER (PARTITION BY source_id, org, vdc, vapp, vm, nic ORDER BY prio) = 1) c
       ON c.source_id = i.source_id AND c.org IS NOT DISTINCT FROM i.org AND c.vdc IS NOT DISTINCT FROM i.vdc
      AND c.vapp IS NOT DISTINCT FROM i.vapp AND c.vm = i.vm AND c.nic IS NOT DISTINCT FROM i.nic;

CREATE OR REPLACE TABLE cd_net_use AS
SELECT n.net_id, count(DISTINCT (i.vdc, i.vapp, i.vm)) AS vms, count(DISTINCT (i.vdc, i.vapp)) AS vapps,
       count(DISTINCT i.ip) FILTER (WHERE coalesce(i.ip, '') <> '') AS ips
FROM cd_net_x n LEFT JOIN cd_nic_x i ON i.net_id = n.net_id GROUP BY 1;

CREATE OR REPLACE TABLE cd_vdc_x AS
WITH vm AS (SELECT source_id, org, vdc, count(*) AS vms, count(*) FILTER (WHERE is_on) AS vms_on,
                   coalesce(sum(vcpus) FILTER (WHERE is_on), 0) AS vcpu_on, coalesce(sum(memory_mib) FILTER (WHERE is_on), 0) AS mem_on_mib,
                   coalesce(sum(vcpus), 0) AS vcpu, coalesce(sum(memory_mib), 0) AS mem_mib, coalesce(sum(disk_mib), 0) AS disk_mib,
                   count(DISTINCT vapp) AS vapps, list(DISTINCT vc_cluster ORDER BY vc_cluster) FILTER (WHERE vc_cluster IS NOT NULL) AS clusters
            FROM cd_vm_x GROUP BY ALL),
nt AS (SELECT n.source_id, n.org, coalesce(gv.vdc, n.owner) AS vdc,
              count(*) FILTER (WHERE kind = 'routed') AS routed, count(*) FILTER (WHERE kind = 'isolated') AS isolated,
              count(*) FILTER (WHERE kind IN ('imported', 'direct')) AS imported, count(*) AS networks
       FROM cd_net_x n LEFT JOIN cd_group_vdc gv ON gv.source_id = n.source_id AND gv.org IS NOT DISTINCT FROM n.org AND gv.vdc_group = n.owner
       GROUP BY ALL),
eg AS (SELECT e.source_id, e.org, coalesce(gv.vdc, e.owner) AS vdc, list(DISTINCT e.name ORDER BY e.name) AS edges
       FROM cd_edge_x e LEFT JOIN cd_group_vdc gv ON gv.source_id = e.source_id AND gv.org IS NOT DISTINCT FROM e.org AND gv.vdc_group = e.owner
       GROUP BY ALL),
gr AS (SELECT source_id, org, vdc, min(vdc_group) AS vdc_group FROM cd_group_vdc GROUP BY ALL)
SELECT d.*, coalesce(vm.vms, 0) AS vm_count, coalesce(vm.vms_on, 0) AS vms_on, coalesce(vm.vcpu_on, 0) AS vcpu_on,
       coalesce(vm.mem_on_mib, 0) AS mem_on_mib, coalesce(vm.vcpu, 0) AS vcpu, coalesce(vm.mem_mib, 0) AS mem_mib,
       coalesce(vm.disk_mib, 0) AS disk_mib, coalesce(vm.vapps, 0) AS vapp_count, coalesce(vm.clusters, []) AS clusters,
       coalesce(nt.routed, 0) AS routed_nets, coalesce(nt.isolated, 0) AS isolated_nets, coalesce(nt.imported, 0) AS imported_nets,
       coalesce(nt.networks, 0) AS network_count, coalesce(eg.edges, []) AS edges, gr.vdc_group
FROM cd_vdc d
LEFT JOIN vm ON vm.source_id = d.source_id AND vm.org IS NOT DISTINCT FROM d.org AND vm.vdc = d.name
LEFT JOIN nt ON nt.source_id = d.source_id AND nt.org IS NOT DISTINCT FROM d.org AND nt.vdc = d.name
LEFT JOIN eg ON eg.source_id = d.source_id AND eg.org IS NOT DISTINCT FROM d.org AND eg.vdc = d.name
LEFT JOIN gr ON gr.source_id = d.source_id AND gr.org IS NOT DISTINCT FROM d.org AND gr.vdc = d.name;

CREATE OR REPLACE TABLE cd_org_x AS
WITH v AS (SELECT source_id, org, count(*) AS vdcs, sum(vm_count) AS vms, sum(vms_on) AS vms_on, sum(vcpu_on) AS vcpu_on,
                  sum(mem_on_mib) AS mem_on_mib, sum(disk_mib) AS disk_mib, sum(vapp_count) AS vapps,
                  list(DISTINCT pvdc ORDER BY pvdc) AS pvdc_list, bool_or(coalesce(fast_provisioning, false)) AS fast_provisioning
           FROM cd_vdc_x GROUP BY ALL),
e AS (SELECT source_id, org, count(*) AS edges, sum(coalesce(nat_rules, 0)) AS nat_rules, sum(fw_user_rules) AS fw_rules,
             sum(coalesce(ipsec_tunnels, 0)) AS ipsec_tunnels, sum(virtual_services) AS lb_services,
             bool_or(coalesce(bgp, false)) AS bgp, list_sort(list_distinct(flatten(list(uplink_list)))) AS uplinks
      FROM cd_edge_x GROUP BY ALL),
n AS (SELECT source_id, org, count(*) AS networks, count(*) FILTER (WHERE kind = 'routed') AS routed,
             count(*) FILTER (WHERE kind = 'isolated') AS isolated, count(*) FILTER (WHERE kind IN ('imported', 'direct')) AS imported
      FROM cd_net_x GROUP BY ALL),
g AS (SELECT source_id, org, count(*) AS vdc_groups, count(*) FILTER (WHERE dfw) AS dfw_groups FROM cd_vdcgroup GROUP BY ALL),
d AS (SELECT g.source_id, g.org, count(*) AS dfw_rules FROM cd_dfw r JOIN cd_vdcgroup g ON g.source_id = r.source_id AND g.name = r.vdc_group
      GROUP BY ALL),
u AS (SELECT source_id, org, count(*) FILTER (WHERE coalesce(enabled, true)) AS users,
             count(*) FILTER (WHERE coalesce(enabled, true) AND upper(coalesce(provider_type, '')) IN ('INTEGRATED', 'LOCAL', '')) AS local_users,
             list(DISTINCT upper(provider_type) ORDER BY upper(provider_type)) FILTER (WHERE provider_type IS NOT NULL) AS idps
      FROM cd_user GROUP BY ALL),
gp AS (SELECT source_id, org, count(*) AS groups FROM cd_group GROUP BY ALL),
c AS (SELECT source_id, org, count(*) AS catalogs FROM cd_catalog GROUP BY ALL),
t AS (SELECT source_id, org, count(*) AS templates FROM cd_template GROUP BY ALL),
k AS (SELECT source_id, org, count(*) AS named_disks FROM cd_named_disk GROUP BY ALL)
SELECT o.source_id, o.name, o.display_name, o.enabled, o.can_manage_orgs, o.description, o.id,
       coalesce(v.vdcs, 0) AS vdcs, coalesce(v.vms, 0) AS vms, coalesce(v.vms_on, 0) AS vms_on, coalesce(v.vcpu_on, 0) AS vcpu_on,
       coalesce(v.mem_on_mib, 0) AS mem_on_mib, coalesce(v.disk_mib, 0) AS disk_mib, coalesce(v.vapps, 0) AS vapps,
       coalesce(v.pvdc_list, []) AS pvdcs, coalesce(v.fast_provisioning, false) AS fast_provisioning,
       coalesce(e.edges, 0) AS edges, coalesce(e.nat_rules, 0) AS nat_rules, coalesce(e.fw_rules, 0) AS fw_rules,
       coalesce(e.ipsec_tunnels, 0) AS ipsec_tunnels, coalesce(e.lb_services, 0) AS lb_services, coalesce(e.bgp, false) AS bgp,
       coalesce(e.uplinks, []) AS uplinks,
       coalesce(n.networks, 0) AS networks, coalesce(n.routed, 0) AS routed_nets, coalesce(n.isolated, 0) AS isolated_nets,
       coalesce(n.imported, 0) AS imported_nets, coalesce(g.vdc_groups, 0) AS vdc_groups, coalesce(g.dfw_groups, 0) AS dfw_groups,
       coalesce(d.dfw_rules, 0) AS dfw_rules, coalesce(u.users, 0) AS users, coalesce(u.local_users, 0) AS local_users,
       coalesce(u.idps, []) AS idps, coalesce(gp.groups, 0) AS groups, coalesce(c.catalogs, 0) AS catalogs,
       coalesce(t.templates, 0) AS templates, coalesce(k.named_disks, 0) AS named_disks
FROM cd_org o
LEFT JOIN v ON v.source_id = o.source_id AND v.org = o.name
LEFT JOIN e ON e.source_id = o.source_id AND e.org = o.name
LEFT JOIN n ON n.source_id = o.source_id AND n.org = o.name
LEFT JOIN g ON g.source_id = o.source_id AND g.org = o.name
LEFT JOIN d ON d.source_id = o.source_id AND d.org = o.name
LEFT JOIN u ON u.source_id = o.source_id AND u.org = o.name
LEFT JOIN gp ON gp.source_id = o.source_id AND gp.org = o.name
LEFT JOIN c ON c.source_id = o.source_id AND c.org = o.name
LEFT JOIN t ON t.source_id = o.source_id AND t.org = o.name
LEFT JOIN k ON k.source_id = o.source_id AND k.org = o.name
WHERE o.name <> 'System';
"""


def build(cur: Cur) -> None:
    cur.execute(_BUILD)


def present(cur: Cur) -> bool:
    return bool(cur.execute("SELECT count(*) FROM cd_site").fetchone()[0])


def stats(cur: Cur) -> dict[str, int]:
    r = one(cur, "SELECT (SELECT count(*) FROM cd_site) AS vcd_sites, (SELECT count(*) FROM cd_org_x) AS vcd_orgs, "
                 "(SELECT count(*) FROM cd_vm) AS vcd_vms")
    return {k: int(v or 0) for k, v in r.items()}


# ---------------------------------------------------------------- verdicts from the migration checks

_RANK = {"blocker": 0, "remediate": 1, "review": 2}


def checks(cur: Cur, source_id: int | None = None, org: str | None = None) -> list[dict[str, Any]]:
    """The VCF Automation migration findings (rules VCFA-*), provider-wide ones included for an organization."""
    where, args = ["f.rule_id LIKE 'VCFA-%'"], []
    if source_id is not None:
        where.append("f.source_id = ?")
        args.append(source_id)
    if org is not None:
        where.append("(f.datacenter = ? OR f.datacenter IS NULL)")
        args.append(org)
    return rows(cur, f"""
        SELECT f.rule_id, f.title, f.readiness, f.severity, f.object_type, f.object, f.datacenter AS org, f.detail, f.value,
               r.description, r.recommendation, r.reference, f.source_id
        FROM finding_v f JOIN rule r ON r.id = f.rule_id
        WHERE {' AND '.join(where)} ORDER BY f.readiness_rank, f.rule_id, f.object""", args)


def verdict(items: list[dict[str, Any]]) -> str:
    worst = min((_RANK.get(i["readiness"] or "", 9) for i in items), default=9)
    return {0: "blocked", 1: "remediate", 2: "review"}.get(worst, "ready")


# ---------------------------------------------------------------- provider view

def overview(cur: Cur) -> dict[str, Any]:
    orgs = rows(cur, "SELECT * FROM cd_org_x ORDER BY vms DESC, name")
    all_checks = checks(cur)
    for o in orgs:
        mine = [c for c in all_checks if c["source_id"] == o["source_id"] and (c["org"] in (None, o["name"]))]
        o["verdict"] = verdict(mine)
        o["blockers"] = sum(1 for c in mine if c["readiness"] == "blocker")
        o["remediations"] = sum(1 for c in mine if c["readiness"] == "remediate")
        o["reviews"] = sum(1 for c in mine if c["readiness"] == "review")
    q = lambda sql: rows(cur, sql)  # noqa: E731
    return {
        "sites": q("""SELECT s.*, m.collector_version, m.anonymized, m.created AS exported_at, x.vcenter AS server, x.filename
                      FROM cd_site s LEFT JOIN cd_meta m ON m.source_id = s.source_id LEFT JOIN source x ON x.id = s.source_id
                      ORDER BY s.source_id"""),
        "cells": q("SELECT * FROM cd_cell ORDER BY source_id, name"),
        "vcenters": q("""SELECT c.*, m.vc_source, s.vcenter AS imported_as FROM cd_vcenter c
                         LEFT JOIN cd_vc_map m ON m.cd_source = c.source_id AND m.vc_name = c.name
                         LEFT JOIN source s ON s.id = m.vc_source ORDER BY c.source_id, c.name"""),
        "nsx": q("SELECT * FROM cd_nsx ORDER BY source_id, name"),
        "pvdcs": q("""SELECT p.*, (SELECT list(DISTINCT d.org ORDER BY d.org) FROM cd_vdc d WHERE d.source_id = p.source_id AND d.pvdc = p.name) AS orgs
                      FROM cd_pvdc p ORDER BY p.source_id, p.name"""),
        "pvdc_storage": q("SELECT * FROM cd_pvdc_sp ORDER BY source_id, pvdc, name"),
        "hosts": q("SELECT * FROM cd_host ORDER BY source_id, vcenter, name"),
        "datastores": q("SELECT * FROM cd_ds ORDER BY source_id, name"),
        "network_pools": q("SELECT * FROM cd_netpool ORDER BY source_id, name"),
        "provider_gateways": q("""SELECT n.*, (SELECT list(DISTINCT e.org ORDER BY e.org) FROM cd_edge_x e
                                               WHERE e.source_id = n.source_id AND list_contains(e.uplink_list, n.name)) AS orgs,
                                         (SELECT count(*) FROM cd_edge_x e WHERE e.source_id = n.source_id AND list_contains(e.uplink_list, n.name)) AS edges
                                  FROM cd_extnet_x n ORDER BY n.source_id, n.name"""),
        "ip_spaces": q("SELECT * FROM cd_ipspace ORDER BY source_id, type, name"),
        "edge_clusters": q("SELECT * FROM cd_edge_cluster ORDER BY source_id, name"),
        "compute_policies": q("SELECT * FROM cd_cpolicy ORDER BY source_id, name"),
        "global_roles": q("SELECT * FROM cd_global_role ORDER BY source_id, name"),
        "rights_bundles": q("SELECT * FROM cd_bundle ORDER BY source_id, name"),
        "certificates": q("SELECT * FROM cd_cert ORDER BY source_id, days_left NULLS LAST, alias"),
        "plugins": q("SELECT * FROM cd_plugin ORDER BY source_id, name"),
        "settings": q("SELECT * FROM cd_setting ORDER BY source_id"),
        "health": q("SELECT * FROM cd_health ORDER BY source_id, kind, name"),
        "orgs": orgs,
        "checks": [c for c in all_checks if c["org"] is None],
        "org_checks": all_checks,
        "totals": one(cur, """SELECT (SELECT count(*) FROM cd_org_x) AS orgs, (SELECT count(*) FROM cd_vdc) AS vdcs,
                                     (SELECT count(*) FROM cd_edge) AS edges, (SELECT count(*) FROM cd_net) AS networks,
                                     (SELECT count(*) FROM cd_vapp) AS vapps, (SELECT count(*) FROM cd_vm) AS vms,
                                     (SELECT count(*) FROM cd_vm_x WHERE is_on) AS vms_on,
                                     (SELECT count(*) FROM cd_vm_x WHERE vc_match = 'matched') AS vms_matched,
                                     (SELECT count(*) FROM cd_pvdc) AS pvdcs, (SELECT count(*) FROM cd_extnet) AS provider_gateways"""),
    }


def orgs(cur: Cur) -> list[dict[str, Any]]:
    return overview(cur)["orgs"]


# ---------------------------------------------------------------- one organization

def _org_rows(cur: Cur, table: str, sid: int, org: str, order: str, col: str = "org") -> list[dict[str, Any]]:
    return rows(cur, f'SELECT * FROM "{table}" WHERE source_id = ? AND "{col}" = ? ORDER BY {order}', [sid, org])


def org_detail(cur: Cur, s: dict[str, Any], source_id: int, name: str) -> dict[str, Any] | None:
    from . import vcfa  # noqa: PLC0415  (vcfa imports this module)

    head = one(cur, "SELECT * FROM cd_org_x WHERE source_id = ? AND name = ?", [source_id, name])
    if not head:
        return None
    org = one(cur, "SELECT * FROM cd_org WHERE source_id = ? AND name = ?", [source_id, name]) or {}
    sid = source_id
    R = lambda t, order, col="org": _org_rows(cur, t, sid, name, order, col)  # noqa: E731
    vdcs = R("cd_vdc_x", "name")
    groups = R("cd_vdcgroup", "name")
    edges = R("cd_edge_x", "name")
    nets = rows(cur, """SELECT n.*, coalesce(u.vms, 0) AS vms, coalesce(u.vapps, 0) AS vapps, coalesce(u.ips, 0) AS ips_seen
                        FROM cd_net_x n LEFT JOIN cd_net_use u ON u.net_id = n.net_id
                        WHERE n.source_id = ? AND n.org = ? ORDER BY n.owner, n.name""", [sid, name])
    vapps = R("cd_vapp", "vdc, name")
    vms = rows(cur, """SELECT v.name, v.vdc, v.vapp, v.status, v.is_on, v.guest_os, v.vcpus, v.memory_mib, v.disk_mib, v.nics,
                              v.primary_ip, v.network, v.storage_policy, v.sizing_policy, v.placement_policy, v.compliant,
                              v.hw_version, v.tools_version, v.firmware, v.encrypted, v.tpm, v.host, v.datastore, v.vcenter,
                              v.vc_name, v.moref, v.created, v.expired, v.vc_source, v.vc_vm, v.vc_cluster, v.vc_host,
                              v.vc_datacenter, v.vc_match, v.guest_status_vcf, r.verdict AS cluster_readiness,
                              (SELECT list(DISTINCT i.net_id) FROM cd_nic_x i WHERE i.source_id = v.source_id AND i.org = v.org
                                 AND i.vdc IS NOT DISTINCT FROM v.vdc AND i.vapp IS NOT DISTINCT FROM v.vapp AND i.vm = v.name
                                 AND i.net_id IS NOT NULL) AS net_ids
                       FROM cd_vm_x v LEFT JOIN cluster_readiness r ON r.source_id = v.vc_source AND r.cluster = v.vc_cluster
                       WHERE v.source_id = ? AND v.org = ? ORDER BY v.vdc, v.vapp, v.name""", [sid, name])
    nics = R("cd_nic_x", "vdc, vapp, vm, nic")
    ext = rows(cur, """SELECT * FROM cd_extnet_x WHERE source_id = ? AND (dedicated_org = ? OR name IN (
                           SELECT unnest(uplink_list) FROM cd_edge_x WHERE source_id = ? AND org = ?)) ORDER BY name""",
               [sid, name, sid, name])
    ip_spaces = rows(cur, """SELECT * FROM cd_ipspace WHERE source_id = ? AND (org = ? OR upper(type) <> 'PRIVATE')
                             ORDER BY CASE upper(type) WHEN 'PRIVATE' THEN 1 ELSE 0 END, name""", [sid, name])
    detail: dict[str, Any] = {
        "source_id": sid, "org": {**org, **head}, "vdcs": vdcs, "vdc_groups": groups, "edges": edges, "networks": nets,
        "vapps": vapps, "vms": vms, "nics": nics, "provider_gateways": ext, "ip_spaces": ip_spaces,
        "nat": R("cd_nat", "edge, priority NULLS LAST"),
        "firewall": R("cd_fw", "edge, ord NULLS LAST"),
        "dfw": rows(cur, """SELECT r.* FROM cd_dfw r JOIN cd_vdcgroup g ON g.source_id = r.source_id AND g.name = r.vdc_group
                            WHERE r.source_id = ? AND g.org = ? ORDER BY r.vdc_group, r.ord""", [sid, name]),
        "firewall_groups": R("cd_fwgroup", "name"),
        "app_ports": rows(cur, "SELECT * FROM cd_app_port WHERE source_id = ? AND (org = ? OR upper(scope) = 'PROVIDER') ORDER BY scope, name",
                          [sid, name]),
        "ipsec": R("cd_ipsec", "edge, name"),
        "routes": R("cd_route", "edge, name"),
        "lb_services": R("cd_lb_vs", "edge, name"),
        "lb_pools": R("cd_lb_pool", "edge, name"),
        "storage_policies": R("cd_vdc_sp", "vdc, name"),
        "vm_policies": R("cd_vdc_cpolicy", "vdc, policy"),
        "catalogs": R("cd_catalog", "name"),
        "templates": R("cd_template", "catalog, name"),
        "media": R("cd_media", "catalog, name"),
        "named_disks": R("cd_named_disk", "vdc, name"),
        "users": R("cd_user", "username"),
        "groups": R("cd_group", "name"),
        "roles": R("cd_role", "name"),
        "settings": rows(cur, "SELECT * FROM cd_org_setting WHERE source_id = ? AND org = ?", [sid, name]),
        "health": R("cd_health", "kind, name"),
    }
    detail["checks"] = checks(cur, sid, name)
    detail["verdict"] = verdict(detail["checks"])
    detail["topology"] = topology(detail)
    detail["vcfa"] = vcfa.target(detail, s)
    detail.pop("nics")
    return detail


# ---------------------------------------------------------------- tenant topology (tiered graph)

def _n(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _vapp_key(vdc: str | None, vapp: str | None) -> str:
    return f"vapp|{vdc or ''}|{vapp or ''}"


def topology(d: dict[str, Any]) -> dict[str, Any]:
    """Nodes and links of the tenant topology, column by column: provider gateways, edge gateways, Org VDCs and VDC
    groups, networks, vApps, VMs. vApps and VMs carry ``parent`` keys so the page can expand them on demand."""
    nodes: list[dict[str, Any]] = []
    links: list[tuple[str, str]] = []
    add = nodes.append
    pg_names = {p["name"] for p in d["provider_gateways"]}
    for p in d["provider_gateways"]:
        add({"id": f"pgw|{p['name']}", "col": 0, "kind": "provider_gateway", "label": p["name"],
             "sub": " · ".join(x for x in (p.get("backing_kind"), "dedicated" if p.get("dedicated") else "shared") if x),
             "detail": p})
    group_names = {g["name"] for g in d["vdc_groups"]}
    for e in d["edges"]:
        eid = f"edge|{e['name']}"
        badges = []
        for key, label in (("snat_rules", "SNAT"), ("dnat_rules", "DNAT"), ("fw_user_rules", "FW"), ("ipsec_tunnels", "IPsec"),
                           ("virtual_services", "LB"), ("static_routes", "routes")):
            if e.get(key):
                badges.append(f"{label} {e[key]}")
        if e.get("bgp"):
            badges.append(f"BGP AS {e.get('local_as') or '?'}")
        add({"id": eid, "col": 1, "kind": "edge", "label": e["name"], "sub": e.get("edge_cluster") or "", "badges": badges, "detail": e})
        for u in e.get("uplink_list") or []:
            if u in pg_names:
                links.append((f"pgw|{u}", eid))
        owner = e.get("owner")
        if owner:
            links.append((eid, f"{'group' if owner in group_names else 'vdc'}|{owner}"))
    for g in d["vdc_groups"]:
        add({"id": f"group|{g['name']}", "col": 2, "kind": "vdc_group", "label": g["name"],
             "sub": f"VDC group · {g.get('vdc_count') or 0} Org VDCs" + (" · DFW" if g.get("dfw") else ""),
             "badges": [x.strip() for x in (g.get("vdcs") or "").split(",") if x.strip()], "detail": g})
    own_net_owners = {n.get("owner") for n in d["networks"] if not n.get("group_owned")}
    own_edge_owners = {e.get("owner") for e in d["edges"]}
    folded = {v["name"]: v["vdc_group"] for v in d["vdcs"]
              if v.get("vdc_group") and v["name"] not in own_net_owners and v["name"] not in own_edge_owners}
    for v in d["vdcs"]:
        if v["name"] in folded:        # shown inside its VDC group's node
            continue
        add({"id": f"vdc|{v['name']}", "col": 2, "kind": "vdc", "label": v["name"],
             "sub": " · ".join(x for x in (v.get("allocation_model"), v.get("pvdc")) if x),
             "badges": [_n(v["vm_count"], "VM")] + (["fast provisioning"] if v.get("fast_provisioning") else [])
             + ([] if v.get("enabled", True) is not False else ["disabled"]), "detail": v})
    for n in d["networks"]:
        nid = f"net|{n['net_id']}"
        owner = n.get("owner")
        sub = " · ".join(x for x in (n["kind"], n.get("gateway_cidr")) if x)
        badges = [_n(n["vapps"], "vApp"), _n(n["vms"], "VM")]
        if n["kind"] == "routed" and n.get("connected_to"):
            badges.append(f"via {n['connected_to']}")
        if n.get("shared"):
            badges.append("shared")
        add({"id": nid, "col": 3, "kind": f"net_{n['kind']}", "label": n["name"], "sub": sub, "badges": badges, "detail": n,
             "expandable": n["vapps"] > 0})
        if owner:
            links.append((f"{'group' if n.get('group_owned') else 'vdc'}|{owner}", nid))
    # vApps under the networks their VMs use; VMs under their vApp
    vapp_nets: dict[str, set[int]] = {}
    vapp_vms: dict[str, list[dict[str, Any]]] = {}
    for vm in d["vms"]:
        key = _vapp_key(vm["vdc"], vm["vapp"])
        vapp_vms.setdefault(key, []).append(vm)
        vapp_nets.setdefault(key, set()).update(vm.get("net_ids") or [])
    vapp_rows = {_vapp_key(a["vdc"], a["name"]): a for a in d["vapps"]}
    for key, members in vapp_vms.items():
        a = vapp_rows.get(key, {})
        vdc, vapp = key.split("|", 2)[1:]
        parents = [f"net|{n}" for n in sorted(vapp_nets.get(key, set()))]
        if not parents:
            parents = [f"group|{folded[vdc]}" if vdc in folded else f"vdc|{vdc}"]
        on = sum(1 for m in members if m["is_on"])
        add({"id": key, "col": 4, "kind": "vapp", "label": vapp or "(standalone VMs)", "sub": vdc,
             "badges": [_n(len(members), "VM"), f"{on} on"] + (["lease expired"] if a.get("expired") else []),
             "parents": parents, "expandable": True, "detail": a or {"name": vapp, "vdc": vdc}})
        for p in parents:
            links.append((p, key))
        for m in members:
            vid = f"vm|{vdc}|{vapp}|{m['name']}"
            add({"id": vid, "col": 5, "kind": "vm", "label": m["name"],
                 "sub": " · ".join(x for x in (f"{m['vcpus']} vCPU" if m.get("vcpus") else None,
                                               f"{round((m.get('memory_mib') or 0) / 1024)} GiB" if m.get("memory_mib") else None,
                                               m.get("primary_ip")) if x),
                 "tone": "good" if m["is_on"] else "neutral", "parents": [key], "detail": m})
            links.append((key, vid))
    return {"columns": ["Provider gateways", "Edge gateways", "Org VDCs & VDC groups", "Networks", "vApps", "VMs"],
            "nodes": nodes, "links": [{"from": a, "to": b} for a, b in dict.fromkeys(links)]}


def targets(cur: Cur, s: dict[str, Any], limit: int = 500) -> list[dict[str, Any]]:
    """Every organization with its VCF Automation counterpart (reports and the bundle), without the diagrams."""
    out = []
    for o in rows(cur, "SELECT source_id, name FROM cd_org_x ORDER BY vms DESC, name LIMIT ?", [limit]):
        d = org_detail(cur, s, o["source_id"], o["name"])
        if not d:
            continue
        v = d["vcfa"]
        v.pop("topology", None)
        out.append({"org": d["org"], "verdict": d["verdict"], "checks": d["checks"], "vcfa": v, "source_id": o["source_id"]})
    return out
