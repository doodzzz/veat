"""Checks over a VEAT Collector Cloud Director export (the cd_* tables).

Health checks (track ``health``, category "Cloud Director") follow the collector's vcdHealth conditions with a
severity each. Migration checks (track ``vcf``, ids ``VCFA-*``) look for what stops or changes the VCF Automation 9.1
Migration Tool. Every row names the organization in the ``datacenter`` column (NULL for provider-wide checks), so the
organization page can pick its own checks plus the provider-wide ones.
"""

from __future__ import annotations

from typing import Any


def _q(text: str) -> str:
    return text.replace("'", "''")


def build(rule, pack: dict[str, Any], src: dict[str, str]) -> list[Any]:
    """``rule`` is the Rule class; ``pack`` the reference pack's vcf.vcfa_migration section."""
    R = rule
    mig = pack
    ms = mig.get("sources", {})
    ref = lambda key: src.get(ms.get(key, ""))  # noqa: E731
    min_vcd = mig.get("min_vcd", "10.6.2")
    upgrade_from = ", ".join(f"'{_q(v)}'" for v in mig.get("vcd_upgrade_from", [])) or "''"
    rpq = " OR ".join(f"regexp_matches(coalesce(name, '') || ' ' || coalesce(description, ''), '{_q(p)}')"
                      for p, _ in mig.get("rpq_extensions", [])) or "false"
    rpq_name = " ".join(f"WHEN regexp_matches(coalesce(name, '') || ' ' || coalesce(description, ''), '{_q(p)}') THEN '{_q(n)}'"
                        for p, n in mig.get("rpq_extensions", []))
    non_l4 = _q(mig.get("fw_non_l4", "(?i)\\b(icmp|igmp|gre)\\b"))
    vnum = lambda col: f"list_transform(string_split(regexp_extract(coalesce({col}, '0'), '^[0-9.]+'), '.'), x -> coalesce(try_cast(x AS INTEGER), 0))"  # noqa: E731
    min_list = "[" + ", ".join(str(int(x)) for x in min_vcd.split(".")) + "]"
    # One row per (edge, rule) with the firewall groups its sources and destinations name.
    fw_groups = """
        WITH r AS (SELECT f.*, trim(g) AS grp FROM cd_fw f,
                   unnest(string_split(coalesce(f.sources, '') || ',' || coalesce(f.destinations, ''), ',')) t(g)
                   WHERE f.category <> 'System')
        SELECT r.source_id, r.org, r.edge, r.name AS rule, r.grp, g.type, g.ip_addresses FROM r
        JOIN cd_fwgroup g ON g.source_id = r.source_id AND g.name = r.grp AND (g.org IS NOT DISTINCT FROM r.org OR g.org IS NULL)"""
    edge_cols = "source_id, 'vcd_edge' AS object_type, edge AS object, org AS datacenter, NULL AS cluster, NULL AS host"
    org_cols = "source_id, 'vcd_org' AS object_type, name AS object, name AS datacenter, NULL AS cluster, NULL AS host"
    H = ("health",)
    V = ("vcf",)
    return [
        # ------------------------------------------------------------------ Cloud Director health
        R("VCD-CELL-INACTIVE", "Cloud Director cell not active", "Cloud Director", "high",
          """SELECT source_id, 'vcd_cell' AS object_type, name AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                    'Cell ' || name || coalesce(' (' || primary_ip || ')', '') || ' is not active' AS detail, NULL AS value
             FROM cd_cell WHERE NOT coalesce(active, true)""",
          "A Cloud Director cell is registered but not active: the site runs with less capacity and redundancy than designed.",
          "Check the cell's services (cell-management-tool, vmware-vcd) and its database connection.", H),
        R("VCD-VCENTER-STATE", "vCenter not healthy in Cloud Director", "Cloud Director", "high",
          """SELECT source_id, 'vcd_vcenter' AS object_type, name AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                    concat_ws('; ', CASE WHEN NOT coalesce(enabled, true) THEN 'disabled' END,
                              CASE WHEN upper(coalesce(listener_state, 'CONNECTED')) <> 'CONNECTED' THEN 'listener ' || listener_state END,
                              CASE WHEN upper(coalesce(cluster_health, 'GREEN')) <> 'GREEN' THEN 'cluster health ' || cluster_health END) AS detail,
                    NULL AS value
             FROM cd_vcenter WHERE NOT coalesce(enabled, true) OR upper(coalesce(listener_state, 'CONNECTED')) <> 'CONNECTED'
                OR upper(coalesce(cluster_health, 'GREEN')) <> 'GREEN'""",
          "Cloud Director does not see this vCenter as connected and healthy: tenant operations on it may fail.",
          "Reconnect the vCenter in the provider portal and check its clusters.", H),
        R("VCD-HOST-STATE", "Cloud Director host not available", "Cloud Director", "medium",
          """SELECT source_id, 'vcd_host' AS object_type, name AS object, NULL AS datacenter, NULL AS cluster, name AS host,
                    concat_ws('; ', CASE WHEN maintenance THEN 'in maintenance mode' END,
                              CASE WHEN upper(coalesce(connection_state, 'CONNECTED')) <> 'CONNECTED' THEN 'connection ' || connection_state END,
                              CASE WHEN hung THEN 'host agent hung' END) AS detail, NULL AS value,
                    CASE WHEN hung OR upper(coalesce(connection_state, 'CONNECTED')) <> 'CONNECTED' THEN 'high' ELSE 'low' END AS severity
             FROM cd_host WHERE coalesce(maintenance, false) OR coalesce(hung, false)
                OR upper(coalesce(connection_state, 'CONNECTED')) <> 'CONNECTED'""",
          "The host is in maintenance mode, disconnected or its agent is hung in Cloud Director.",
          "Bring the host back or remove it from the provider VDC's resource pool.", H),
        R("VCD-DATASTORE-FREE", "Cloud Director datastore almost full", "Cloud Director", "high",
          """SELECT source_id, 'vcd_datastore' AS object_type, name AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                    round(free_pct, 1) || ' % free of ' || round(capacity_mib / 1048576, 1) || ' TiB' AS detail, free_pct AS value,
                    CASE WHEN free_pct < 5 THEN 'critical' WHEN free_pct < 10 THEN 'high' ELSE 'medium' END AS severity
             FROM cd_ds WHERE free_pct < 15 AND coalesce(enabled, true)""",
          "Cloud Director places new VMs and disks on its datastores; one this full fails placements and snapshots.",
          "Add capacity, move VMs, or disable the datastore for new placements.", H),
        R("VCD-STORAGE-POLICY-LIMIT", "Org VDC storage policy near its limit", "Cloud Director", "medium",
          """SELECT source_id, 'vcd_storage_policy' AS object_type, vdc || ' / ' || name AS object, org AS datacenter, NULL AS cluster,
                    NULL AS host, round(used_pct, 1) || ' % of ' || round(limit_mib / 1024) || ' GiB used' AS detail, used_pct AS value,
                    CASE WHEN used_pct >= 98 THEN 'high' ELSE 'medium' END AS severity
             FROM cd_vdc_sp WHERE limit_mib > 0 AND used_pct >= 90""",
          "The tenant is about to hit the storage limit of this policy: new VMs, disks and snapshots will fail.",
          "Raise the limit with the tenant, or clean up unused disks and templates.", H),
        R("VCD-VDC-DISABLED", "Org VDC disabled", "Cloud Director", "low",
          """SELECT source_id, 'vcd_vdc' AS object_type, name AS object, org AS datacenter, NULL AS cluster, NULL AS host,
                    'Disabled with ' || coalesce(vms, 0) || ' VMs (' || coalesce(running_vms, 0) || ' running)' AS detail, vms AS value
             FROM cd_vdc WHERE enabled = false""",
          "A disabled Org VDC still holds its VMs but accepts no new deployments.",
          "Confirm whether it is being retired; delete or re-enable it.", H),
        R("VCD-NOT-REALIZED", "Edge gateway or network not realized", "Cloud Director", "high",
          """SELECT source_id, 'vcd_edge' AS object_type, name AS object, org AS datacenter, NULL AS cluster, NULL AS host,
                    'Edge gateway status ' || status AS detail, NULL AS value FROM cd_edge WHERE upper(coalesce(status, 'REALIZED')) <> 'REALIZED'
             UNION ALL
             SELECT source_id, 'vcd_network', name, org, NULL, NULL, 'Org VDC network status ' || status, NULL
             FROM cd_net WHERE upper(coalesce(status, 'REALIZED')) <> 'REALIZED'""",
          "Cloud Director's configuration is not realized in NSX: the tenant's networking does not match what the portal shows.",
          "Open the object in Cloud Director and retry or repair it; check NSX Manager for the failed operation.", H),
        R("VCD-VM-POLICY", "VM not compliant with its VM policy", "Cloud Director", "medium",
          """SELECT source_id, 'vcd_vm' AS object_type, name AS object, org AS datacenter, NULL AS cluster, NULL AS host,
                    vdc || coalesce(' / ' || vapp, '') || coalesce(': sizing ' || sizing_policy, '') || coalesce(', placement ' || placement_policy, '') AS detail,
                    NULL AS value FROM cd_vm WHERE compliant = false""",
          "The VM no longer matches its sizing or placement policy (changed in vCenter, or the policy changed).",
          "Re-apply the policy from Cloud Director, or change the VM's policy.", H),
        R("VCD-VM-STATE", "VM in a failed or unknown state", "Cloud Director", "medium",
          """SELECT source_id, 'vcd_vm' AS object_type, name AS object, org AS datacenter, NULL AS cluster, NULL AS host,
                    vdc || coalesce(' / ' || vapp, '') || ': status ' || status AS detail, NULL AS value
             FROM cd_vm WHERE upper(status) LIKE '%FAIL%' OR upper(status) IN ('UNRESOLVED', 'UNKNOWN', 'UNRECOGNIZED', 'INCONSISTENT_STATE')""",
          "Cloud Director cannot tell the state of this VM: its last operation failed or vCenter and Cloud Director disagree.",
          "Open the VM in Cloud Director and repair it; check the vCenter task history.", H),
        R("VCD-LEASE-EXPIRED", "vApp lease expired", "Cloud Director", "low",
          """SELECT source_id, 'vcd_vapp' AS object_type, name AS object, org AS datacenter, NULL AS cluster, NULL AS host,
                    vdc || ': ' || coalesce(vms, 0) || ' VMs' AS detail, vms AS value FROM cd_vapp WHERE expired""",
          "The vApp's runtime or storage lease expired: depending on the organization's lease settings it was powered off or is due for deletion.",
          "Renew the lease with the owner, or let the clean-up run.", H),
        R("VCD-CERTIFICATE", "Cloud Director certificate expired or expiring", "Cloud Director", "high",
          """SELECT source_id, 'vcd_certificate' AS object_type, alias AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                    coalesce(subject, '') || CASE WHEN days_left < 0 THEN ' - expired ' || -days_left || ' day(s) ago'
                                                  ELSE ' - expires in ' || days_left || ' day(s)' END AS detail, days_left AS value,
                    CASE WHEN days_left < 0 THEN 'critical' ELSE 'high' END AS severity
             FROM cd_cert WHERE days_left <= 30""",
          "A certificate in the provider certificate library is expired or expires within 30 days (days counted when collected).",
          "Renew the certificate and replace it where it is used (cells, consoles, trusted endpoints).", H),
        R("VCD-EDGE-CLUSTER-LOAD", "NSX edge cluster busy", "Cloud Director", "medium",
          """SELECT source_id, 'vcd_edge_cluster' AS object_type, name AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                    'Average CPU ' || round(avg_cpu_pct) || ' %, memory ' || round(avg_mem_pct) || ' % across ' || coalesce(nodes, 0) || ' nodes' AS detail,
                    greatest(coalesce(avg_cpu_pct, 0), coalesce(avg_mem_pct, 0)) AS value
             FROM cd_edge_cluster WHERE coalesce(avg_cpu_pct, 0) >= 80 OR coalesce(avg_mem_pct, 0) >= 85""",
          "The edge cluster's nodes carry the tenants' gateway services (NAT, firewall, VPN, load balancing); sustained load this high "
          "leaves no room for a node failure.",
          "Add edge nodes, use larger nodes, or move edge gateways to another edge cluster.", H),
        R("VCD-IP-SPACE-USAGE", "IP Space running out of addresses", "Cloud Director", "medium",
          """SELECT source_id, 'vcd_ip_space' AS object_type, name AS object, org AS datacenter, NULL AS cluster, NULL AS host,
                    coalesce(type, '') || ': ' || fip_allocated || ' of ' || fip_total || ' floating IPs allocated' AS detail,
                    round(100.0 * fip_allocated / fip_total, 1) AS value,
                    CASE WHEN fip_allocated >= 0.95 * fip_total THEN 'high' ELSE 'medium' END AS severity
             FROM cd_ipspace WHERE fip_total > 0 AND fip_allocated >= 0.8 * fip_total""",
          "Tenants allocate NAT and load balancer addresses from this IP Space; at this use new allocations may soon fail.",
          "Add a range to the IP Space, or reclaim unused floating IPs.", H),
        R("VCD-VM-NOT-IN-VCENTER", "Cloud Director VM not found in its vCenter export", "Cloud Director", "low",
          """SELECT source_id, 'vcd_vm' AS object_type, name AS object, org AS datacenter, NULL AS cluster, NULL AS host,
                    'MoRef ' || coalesce(moref, '?') || ' / ' || coalesce(vc_name, '?') || ' on ' || coalesce(vcenter, '?') AS detail, NULL AS value
             FROM cd_vm_x WHERE vc_match = 'not found'""",
          "The vCenter export of this VM's vCenter is imported, but the VM is not in it: the exports were taken at different times, "
          "or the VM was moved or deleted in vCenter outside Cloud Director.",
          "Re-collect both exports at the same time; if the VM really is gone, clean it up in Cloud Director.", H),
        # ------------------------------------------------------------------ VCF Automation migration (provider-wide)
        R("VCFA-VCD-VERSION", f"Cloud Director below {min_vcd}, the Migration Tool's source", "Cloud Director migration", "high",
          f"""SELECT source_id, 'vcd_site' AS object_type, coalesce(site, vcd_server) AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                     'Cloud Director ' || version || ': ' || CASE WHEN version IN ({upgrade_from}) THEN 'upgrade it to {min_vcd} directly'
                     ELSE 'upgrade it to 10.6.0 or 10.6.1 first, then to {min_vcd}' END || ' before migrating to VCF Automation.' AS detail,
                     NULL AS value
              FROM cd_site WHERE {vnum('version')} < {min_list}""",
          f"VCF Automation 9.1 migrates Cloud Director in place, and Cloud Director {min_vcd} is the documented source for the Migration "
          f"Tool. {min_vcd} upgrades from 10.6.0 and 10.6.1 and shares its end of life with VCF 9.1.",
          f"Upgrade Cloud Director to {min_vcd}, run the Environment Assessment Tool (EAT) and request the migration guide from Broadcom.",
          V, "blocker", ref("vcd1062")),
        R("VCFA-NSXV", "NSX Data Center for vSphere in Cloud Director", "Cloud Director migration", "high",
          """SELECT source_id, 'vcd_pvdc' AS object_type, name AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                    'Provider VDC on ' || network_provider AS detail, NULL AS value
             FROM cd_pvdc WHERE regexp_matches(upper(coalesce(network_provider, '')), 'NSX_?V\\b|NSXV|VCNS')
             UNION ALL
             SELECT source_id, 'vcd_network_pool', name, NULL, NULL, NULL, 'Network pool of type ' || type, NULL
             FROM cd_netpool WHERE upper(coalesce(type, '')) IN ('VXLAN', 'NSXV', 'VCDNI')
             UNION ALL
             SELECT source_id, 'vcd_vcenter', name, NULL, NULL, NULL, 'NSX-V Manager ' || nsxv_manager || ' registered', NULL
             FROM cd_vcenter WHERE coalesce(nsxv_manager, '') <> ''""",
          "The VCF Automation migration converts tenant networking into NSX VPCs; NSX Data Center for vSphere backed objects have no path.",
          "Move the affected Org VDCs to NSX-backed provider VDCs first (NSX Migration for VMware Cloud Director).", V, "blocker", ref("migration")),
        R("VCFA-PVDC-MULTI-VCENTER", "Provider VDCs on one NSX Manager backed by several vCenters", "Cloud Director migration", "high",
          """WITH pn AS (SELECT DISTINCT d.source_id, d.pvdc, p.network_provider AS nsx
                         FROM cd_vdc d JOIN cd_netpool p ON p.source_id = d.source_id AND p.name = d.network_pool WHERE p.network_provider IS NOT NULL),
                  pv AS (SELECT v.source_id, v.name, v.vcenter, coalesce(pn.nsx, CASE WHEN (SELECT count(*) FROM cd_nsx n WHERE n.source_id = v.source_id) = 1
                                                                                       THEN (SELECT max(name) FROM cd_nsx n WHERE n.source_id = v.source_id) END) AS nsx
                         FROM cd_pvdc v LEFT JOIN pn ON pn.source_id = v.source_id AND pn.pvdc = v.name),
                  m AS (SELECT source_id, nsx, count(DISTINCT vcenter) AS vcs, string_agg(DISTINCT vcenter, ', ' ORDER BY vcenter) AS vc_list
                        FROM pv WHERE nsx IS NOT NULL GROUP BY ALL HAVING count(DISTINCT vcenter) > 1)
             SELECT pv.source_id, 'vcd_pvdc' AS object_type, pv.name AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                    'NSX Manager ' || pv.nsx || ' serves Provider VDCs on ' || m.vcs || ' vCenters (' || m.vc_list || ')' AS detail, m.vcs AS value
             FROM pv JOIN m ON m.source_id = pv.source_id AND m.nsx = pv.nsx""",
          "The Migration Tool in VCF Automation 9.1 cannot migrate Provider VDCs on the same NSX Manager that are backed by several "
          "vCenter Servers (CANNOT_MIGRATE_PVDCS_ACROSS_MULTIPLE_VCENTERS).",
          "Plan with Broadcom (KB 451182): separate the NSX Managers per vCenter, or consolidate the Provider VDCs before migrating.",
          V, "blocker", ref("multi_vcenter")),
        R("VCFA-EXTENSION-RPQ", "Cloud Director extension supported on request only", "Cloud Director migration", "low",
          f"""SELECT source_id, 'vcd_plugin' AS object_type, name AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                     CASE {rpq_name} ELSE name END || ' ' || coalesce(version, '') || ' is installed' AS detail, NULL AS value
              FROM cd_plugin WHERE coalesce(enabled, true) AND ({rpq})""",
          "With Cloud Director 10.6.2 the Container Service, Data Solutions and Object Storage extensions are supported on request "
          "(RPQ) only; Cloud Director Availability is supported.",
          "Raise an RPQ with Broadcom for the extension, or plan its replacement in VCF (VKS, Data Services Manager, object storage).",
          V, "review", ref("vcd1062")),
        # ------------------------------------------------------------------ VCF Automation migration (per organization)
        R("VCFA-FW-IPV6", "Edge firewall rule with IPv6: gateway firewall migration skipped", "Cloud Director migration", "medium",
          f"""WITH x AS (SELECT source_id, org, edge, name AS rule FROM cd_fw WHERE category <> 'System' AND upper(coalesce(ip_protocol, '')) = 'IPV6'
                         UNION SELECT source_id, org, edge, rule FROM ({fw_groups}) WHERE ip_addresses LIKE '%:%')
              SELECT {edge_cols}, 'IPv6 in rule(s) ' || string_agg(DISTINCT rule, ', ' ORDER BY rule) AS detail, count(DISTINCT rule) AS value
              FROM x GROUP BY source_id, org, edge""",
          "Rules with IPv6 addresses make the Migration Tool skip the whole gateway's firewall migration (all or nothing per gateway).",
          "Remove or rewrite the IPv6 rules in Cloud Director before migrating, or recreate this gateway's policy on its transit gateway.",
          V, "remediate", ref("firewall")),
        R("VCFA-FW-APP-PROFILE", "Edge firewall rule with a custom application port profile", "Cloud Director migration", "medium",
          f"""WITH r AS (SELECT f.source_id, f.org, f.edge, f.name AS rule, trim(a) AS app FROM cd_fw f,
                         unnest(string_split(coalesce(f.applications, ''), ',')) t(a) WHERE f.category <> 'System'),
                  x AS (SELECT r.* FROM r JOIN cd_app_port p ON p.source_id = r.source_id AND p.name = r.app
                        AND upper(coalesce(p.scope, '')) <> 'SYSTEM' AND (p.org IS NOT DISTINCT FROM r.org OR p.org IS NULL))
              SELECT {edge_cols}, 'Custom profile(s) ' || string_agg(DISTINCT app, ', ' ORDER BY app) || ' in rule(s) '
                     || string_agg(DISTINCT rule, ', ' ORDER BY rule) AS detail, count(DISTINCT rule) AS value
              FROM x GROUP BY source_id, org, edge""",
          "Only Cloud Director's system-defined application port profiles are supported by the edge firewall migration; one unsupported "
          "rule rejects the whole gateway.",
          "Replace the custom profiles with system profiles in Cloud Director, or plan to recreate the policy on the transit gateway.",
          V, "remediate", ref("firewall")),
        R("VCFA-FW-NON-L4", "Edge firewall rule with a non-TCP/UDP service", "Cloud Director migration", "medium",
          f"""WITH x AS (SELECT source_id, org, edge, name AS rule, applications FROM cd_fw
                         WHERE category <> 'System' AND regexp_matches(coalesce(applications, ''), '{non_l4}'))
              SELECT {edge_cols}, 'Rule(s) ' || string_agg(DISTINCT rule || ' (' || applications || ')', ', ') AS detail,
                     count(DISTINCT rule) AS value
              FROM x GROUP BY source_id, org, edge""",
          "The edge firewall migration supports only L4 protocols (TCP and UDP); a rule using ICMP or another protocol rejects the whole gateway.",
          "Rewrite or remove these rules in Cloud Director, or recreate the policy on the transit gateway after the migration.",
          V, "remediate", ref("firewall")),
        R("VCFA-FW-GROUPS", "Edge firewall rule with a static or dynamic group", "Cloud Director migration", "low",
          f"""WITH x AS (SELECT * FROM ({fw_groups}) WHERE upper(coalesce(type, '')) NOT IN ('IP_SET', 'IPSET'))
              SELECT {edge_cols}, 'Group(s) ' || string_agg(DISTINCT grp || ' (' || type || ')', ', ') || ' in rule(s) '
                     || string_agg(DISTINCT rule, ', ' ORDER BY rule) AS detail, count(DISTINCT rule) AS value
              FROM x GROUP BY source_id, org, edge""",
          "The edge firewall migration documents IP sets, which become network security groups; static groups of networks and dynamic "
          "groups of VMs are not listed as supported.",
          "Confirm in the migration guide; otherwise replace them with IP sets before migrating, or rebuild the groups in VCF Automation.",
          V, "review", ref("firewall")),
        R("VCFA-DFW", "Distributed firewall rules to recreate", "Cloud Director migration", "medium",
          """SELECT g.source_id, 'vcd_vdc_group' AS object_type, g.name AS object, g.org AS datacenter, NULL AS cluster, NULL AS host,
                    count(r.ord) || ' distributed firewall rule(s)' || CASE WHEN count(*) FILTER (WHERE coalesce(r.context_profiles, '') <> '') > 0
                         THEN ', ' || count(*) FILTER (WHERE coalesce(r.context_profiles, '') <> '') || ' with context profiles' ELSE '' END AS detail,
                    count(r.ord) AS value
             FROM cd_vdcgroup g JOIN cd_dfw r ON r.source_id = g.source_id AND r.vdc_group = g.name GROUP BY ALL""",
          "The Migration Tool bypasses distributed firewall rules. VCF Automation 9.1 gives organizations vDefend distributed firewall policies.",
          "Recreate the VDC group's rules as distributed firewall policies in the organization before the workloads move.",
          V, "remediate", ref("firewall")),
        R("VCFA-EDGE-SERVICES", "Edge gateway services to confirm in the migration guide", "Cloud Director migration", "info",
          """SELECT source_id, 'vcd_edge' AS object_type, name AS object, org AS datacenter, NULL AS cluster, NULL AS host,
                    concat_ws(', ', CASE WHEN snat_rules + dnat_rules + reflexive_rules > 0 THEN (snat_rules + dnat_rules + reflexive_rules) || ' NAT rules' END,
                              CASE WHEN ipsec_tunnels > 0 THEN ipsec_tunnels || ' IPsec tunnel(s)' END,
                              CASE WHEN static_routes > 0 THEN static_routes || ' static route(s)' END,
                              CASE WHEN bgp THEN 'BGP AS ' || coalesce(local_as, '?') END,
                              CASE WHEN virtual_services > 0 THEN virtual_services || ' load balancer virtual service(s)' END) AS detail,
                    NULL AS value
             FROM cd_edge_x WHERE snat_rules + dnat_rules + reflexive_rules + coalesce(ipsec_tunnels, 0) + static_routes + virtual_services > 0
                OR coalesce(bgp, false)""",
          "The published migration pages cover the edge gateway, its firewall rules and IP sets; NAT, IPsec, routing and load balancing "
          "exist in VCF Automation 9.1 (on the transit gateway and through Avi) but are not documented as migrated.",
          "Confirm these services in the Broadcom migration guide, plan to recreate them on the transit gateway, and test each tenant.",
          V, "review", ref("migration")),
        R("VCFA-NET-ISOLATED", "Isolated network", "Cloud Director migration", "info",
          """SELECT source_id, 'vcd_network' AS object_type, name AS object, org AS datacenter, NULL AS cluster, NULL AS host,
                    owner || coalesce(' · ' || gateway_cidr, '') AS detail, NULL AS value FROM cd_net_x WHERE kind = 'isolated'""",
          "VCF Automation has no fully disconnected network; the closest is a private VPC subnet whose connectivity profile has outbound NAT off.",
          "Map it to a private VPC subnet without outbound NAT and confirm the tenant accepts that it can reach other subnets of the VPC.",
          V, "review", ref("networking")),
        R("VCFA-NET-IMPORTED", "Imported or direct (VLAN) network", "Cloud Director migration", "low",
          """SELECT source_id, 'vcd_network' AS object_type, name AS object, org AS datacenter, NULL AS cluster, NULL AS host,
                    kind || ' network on ' || coalesce(backing, backing_type, '?') || coalesce(' · ' || gateway_cidr, '') AS detail, NULL AS value
             FROM cd_net_x WHERE kind IN ('imported', 'direct')""",
          "Imported and direct networks bring a VLAN into the tenant. VCF Automation offers provider-created VLAN-backed subnets and VPC VLAN "
          "extension, which cover this only partly.",
          "Plan a VLAN-backed subnet (or VLAN extension) per network and validate tenant isolation.", V, "review", ref("networking")),
        R("VCFA-VDC-GROUP-REGIONS", "VDC group across Provider VDCs", "Cloud Director migration", "low",
          """SELECT g.source_id, 'vcd_vdc_group' AS object_type, g.name AS object, g.org AS datacenter, NULL AS cluster, NULL AS host,
                    'Member Org VDCs on ' || string_agg(DISTINCT d.pvdc, ', ' ORDER BY d.pvdc) AS detail, count(DISTINCT d.pvdc) AS value
             FROM cd_vdcgroup g JOIN cd_group_vdc gv ON gv.source_id = g.source_id AND gv.vdc_group = g.name
             JOIN cd_vdc d ON d.source_id = gv.source_id AND d.name = gv.vdc AND d.org IS NOT DISTINCT FROM g.org
             GROUP BY ALL HAVING count(DISTINCT d.pvdc) > 1""",
          "A VDC group stretches networks across Org VDCs; in VCF Automation a VPC spans a single region.",
          "Plan one VPC per region (or organization-wide shared subnets) and the routing between them.", V, "review", ref("networking")),
        R("VCFA-FAST-PROVISIONING", "Fast provisioning (linked clones) in use", "Cloud Director migration", "info",
          """SELECT source_id, 'vcd_vdc' AS object_type, name AS object, org AS datacenter, NULL AS cluster, NULL AS host,
                    coalesce(vms, 0) || ' VMs in an Org VDC with fast provisioning' AS detail, vms AS value
             FROM cd_vdc WHERE fast_provisioning""",
          "VCF Automation deploys VMs from OVA images; linked clones and fast provisioning have no equivalent.",
          "Plan storage for full copies and an image pipeline into content libraries.", V, "review", ref("migration")),
        R("VCFA-LOCAL-USERS", "Organization with local users only", "Cloud Director migration", "low",
          f"""SELECT {org_cols}, local_users || ' local user(s), no external identity provider' AS detail, local_users AS value
              FROM cd_org_x WHERE local_users > 0 AND groups = 0 AND len(list_filter(idps, x -> x NOT IN ('INTEGRATED', 'LOCAL'))) = 0""",
          "VCF Automation organizations are designed around the tenant's own identity provider (OIDC, LDAP or SAML), with roles given to groups.",
          "Agree an identity provider with the tenant and map its groups to roles before the cut-over; confirm how local users carry over.",
          V, "review", ref("migration")),
        R("VCFA-SUB-PROVIDER", "Sub-provider organization", "Cloud Director migration", "low",
          f"""SELECT {org_cols}, 'This organization can manage other organizations' AS detail, NULL AS value FROM cd_org_x WHERE can_manage_orgs""",
          "Cloud Director 10.6 lets an organization administer others (sub-provider); VCF Automation has no three-tier tenancy.",
          "Model it as provider-side delegation plus organization roles and record the deviation.", V, "review", ref("migration")),
        R("VCFA-NAMED-DISKS", "Named disks", "Cloud Director migration", "info",
          f"""SELECT {org_cols}, named_disks || ' named (independent) disk(s)' AS detail, named_disks AS value FROM cd_org_x WHERE named_disks > 0""",
          "Independent disks are not covered by the published migration pages.",
          "Confirm in the migration guide; otherwise plan to move their data to VM disks.", V, "review", ref("migration")),
    ]
