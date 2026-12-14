"""Checks over the as-built sources (VEAT Collector 1.11+): the health sheets of the six product workbooks and the
vCenter configuration sheets (cfg_* tables).

Each product workbook ends with a health sheet (Name, Kind, Severity, Message) that the collector fills from what it
read; one rule per product turns those rows into findings (Critical -> high, Warning -> medium, anything else -> low).
The configuration rules read the cfg_* tables and add what RVTools-shaped sheets cannot show: SSH, ESXi Shell, remote
syslog and lockdown mode per cluster, vLCM images and their compliance, vSAN health, DNS lookups, the vCenter backup
schedule and certificate, and Network I/O Control.
"""

from __future__ import annotations

from typing import Any

from ..rvtools.schema import ASBUILT_SITE, KIND_LABEL

HEALTH = ("health",)

# kind -> (rule id prefix, category, what to open in the product)
_PRODUCTS = {
    "nsx": ("NSX", "NSX", "NSX Manager › System › Fleet and the alarm dashboard"),
    "sddcm": ("SDDCM", "SDDC Manager", "SDDC Manager › Inventory and Security › Certificate Management"),
    "vcfa": ("VCFA", "VCF Automation", "VCF Automation › Provider management"),
    "avi": ("AVI", "Avi Load Balancer", "the Avi Controller › Operations › Alerts"),
    "recovery": ("DR", "Protection and Recovery", "VCF Protection and Recovery › Protection groups and Replications"),
    "logs": ("LOGS", "Operations for logs", "VCF Operations for logs › Administration"),
}


def _health_table(kind: str) -> str:
    return ASBUILT_SITE[kind][0].split("_", 1)[0] + "_health"


def build(rule, src: dict[str, str]) -> list[Any]:
    R = rule
    out = []
    for kind, (prefix, category, where) in _PRODUCTS.items():
        label = KIND_LABEL[kind]
        out.append(R(
            f"{prefix}-HEALTH", f"{label} reports a problem", category, "medium",
            f"""SELECT h.source_id, '{kind}' AS object_type, h.name AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                       coalesce(nullif(h.kind, '') || ': ', '') || coalesce(h.message, '') AS detail, NULL AS value,
                       CASE lower(coalesce(h.severity, '')) WHEN 'critical' THEN 'high' WHEN 'warning' THEN 'medium' ELSE 'low' END AS severity
                FROM {_health_table(kind)} h""",
            f"VEAT Collector found this while reading {label}: a component that is down or degraded, a certificate that "
            "expired or expires soon, an alarm, or a setting that needs attention.",
            f"Open {where} and resolve the item; collect again to confirm.", HEALTH))
    host_dc = "(SELECT any_value(x.datacenter) FROM host_x x WHERE x.source_id = h.source_id AND x.cluster = h.cluster)"
    per_cluster = (f"h.source_id, 'cluster' AS object_type, coalesce(h.cluster, 'standalone hosts') AS object, {host_dc} AS datacenter, "
                   "h.cluster, NULL AS host")
    out += [
        R("CFG-SSH-ON", "SSH running on ESX hosts", "Configuration", "medium",
          f"""SELECT {per_cluster}, count(*) || ' host' || CASE WHEN count(*) = 1 THEN '' ELSE 's' END || ' with SSH running: '
                     || string_agg(h.host, ', ' ORDER BY h.host) AS detail, count(*) AS value
              FROM cfg_host h WHERE lower(h.ssh) LIKE 'running%' GROUP BY h.source_id, h.cluster""",
          "SSH left running widens the attack surface of the hypervisor; the vSphere security configuration guide keeps it "
          "stopped and started only for troubleshooting.",
          "Stop the SSH service and set its policy to 'Start and stop manually' (Host › Configure › Services).", HEALTH),
        R("CFG-SHELL-ON", "ESXi Shell running on ESX hosts", "Configuration", "medium",
          f"""SELECT {per_cluster}, count(*) || ' host' || CASE WHEN count(*) = 1 THEN '' ELSE 's' END || ' with the ESXi Shell running: '
                     || string_agg(h.host, ', ' ORDER BY h.host) AS detail, count(*) AS value
              FROM cfg_host h WHERE lower(h.esxi_shell) LIKE 'running%' GROUP BY h.source_id, h.cluster""",
          "The ESXi Shell gives local root access on the console; it should only run while someone is troubleshooting.",
          "Stop the ESXi Shell service and set its policy to 'Start and stop manually'.", HEALTH),
        R("CFG-SYSLOG", "ESX hosts without remote syslog", "Configuration", "medium",
          f"""SELECT {per_cluster}, count(*) || ' host' || CASE WHEN count(*) = 1 THEN '' ELSE 's' END || ' without a remote syslog server: '
                     || string_agg(h.host, ', ' ORDER BY h.host) AS detail, count(*) AS value
              FROM cfg_host h WHERE coalesce(trim(h.syslog_servers), '') = '' GROUP BY h.source_id, h.cluster""",
          "Host logs stay on the host only, are lost when it fails and cannot be correlated; VCF expects the hosts to forward "
          "to VCF Operations for logs.",
          "Set Syslog.global.logHost on every host (or with a host profile / vLCM configuration) to the logs cluster VIP.", HEALTH),
        R("CFG-LOCKDOWN-OFF", "Lockdown mode disabled", "Configuration", "low",
          f"""SELECT {per_cluster}, count(*) || CASE WHEN count(*) = 1 THEN ' host accepts' ELSE ' hosts accept' END
                     || ' direct logins (lockdown mode disabled)' AS detail, count(*) AS value
              FROM cfg_host h WHERE lower(coalesce(h.lockdown_mode, '')) IN ('lockdowndisabled', 'disabled') GROUP BY h.source_id, h.cluster""",
          "Without lockdown mode the hosts accept logins that bypass vCenter's permissions and audit trail.",
          "Enable normal lockdown mode and keep the required service accounts in the exception users list.", HEALTH),
        R("CFG-VLCM-BASELINES", "Cluster not managed with a vLCM image", "Configuration", "medium",
          """SELECT c.source_id, 'cluster' AS object_type, c.cluster AS object, c.datacenter, c.cluster, NULL AS host,
                    'Cluster of ' || coalesce(c.hosts, 0) || ' hosts managed with baselines' AS detail, c.hosts AS value
             FROM cfg_cluster c WHERE c.image_managed_vlcm IS NOT NULL AND NOT c.image_managed_vlcm AND coalesce(c.hosts, 0) > 0""",
          "vSphere 9 manages clusters with vLCM images only; baseline-managed clusters have to be converted before they "
          "move to ESX 9 or are imported into VCF 9.",
          "Create an image from a reference host (Cluster › Updates › Image › Manage with a single image) and remediate.",
          ("health", "vcf"), "remediate"),
        R("CFG-VLCM-COMPLIANCE", "Cluster not compliant with its vLCM image", "Configuration", "medium",
          """SELECT i.source_id, 'cluster' AS object_type, i.cluster AS object,
                    (SELECT any_value(c.datacenter) FROM cfg_cluster c WHERE c.source_id = i.source_id AND c.cluster = i.cluster) AS datacenter,
                    i.cluster, NULL AS host,
                    'Image ' || coalesce(i.esx_base_image, '?') || coalesce(' + ' || nullif(i.vendor_add_on, ''), '') || ': '
                    || lower(replace(i.compliance, '_', ' ')) AS detail, NULL AS value
             FROM cfg_cluster_image i WHERE upper(coalesce(i.compliance, '')) NOT IN ('', 'COMPLIANT')""",
          "The hosts drift from the cluster's desired image (base image, vendor add-on, firmware or components), so "
          "remediation and VCF lifecycle operations will change them.",
          "Check compliance in Cluster › Updates › Image and remediate the cluster in a maintenance window.", HEALTH),
        R("CFG-VSAN-HEALTH", "vSAN health not green", "Configuration", "high",
          """SELECT v.source_id, 'cluster' AS object_type, v.cluster AS object,
                    (SELECT any_value(c.datacenter) FROM cfg_cluster c WHERE c.source_id = v.source_id AND c.cluster = v.cluster) AS datacenter,
                    v.cluster, NULL AS host,
                    'vSAN health ' || lower(v.health) || coalesce(': ' || nullif(v.health_issues, ''), '') AS detail, NULL AS value,
                    CASE WHEN lower(v.health) = 'red' THEN 'high' ELSE 'medium' END AS severity
             FROM cfg_vsan v WHERE lower(coalesce(v.health, 'green')) NOT IN ('green', '')""",
          "The vSAN health service reports failed checks: data may be at risk and VCF lifecycle pre-checks will fail.",
          "Open Cluster › Monitor › vSAN › Skyline Health and resolve the failed checks.", HEALTH),
        R("CFG-DNS-LOOKUP", "Forward and reverse DNS do not match", "Configuration", "medium",
          """SELECT d.source_id, CASE WHEN d.kind = 'ESX host' THEN 'host' ELSE 'vcenter' END AS object_type, d.name AS object,
                    (SELECT any_value(x.datacenter) FROM host_x x WHERE x.source_id = d.source_id AND x.host = d.name) AS datacenter,
                    (SELECT any_value(x.cluster) FROM host_x x WHERE x.source_id = d.source_id AND x.host = d.name) AS cluster,
                    CASE WHEN d.kind = 'ESX host' THEN d.name END AS host,
                    d.kind || ' ' || d.name || ' (' || coalesce(d.address, '?') || '): '
                    || CASE WHEN NOT coalesce(d.forward_matches, false) THEN 'forward lookup ' || coalesce(nullif(d.forward_lookup, ''), 'fails')
                            ELSE 'reverse lookup ' || coalesce(nullif(d.reverse_lookup, ''), 'fails') END AS detail, NULL AS value
             FROM cfg_dns d WHERE NOT coalesce(d.forward_matches, false) OR NOT coalesce(d.reverse_matches, false)""",
          "VCF validates forward and reverse DNS for every host and appliance; a missing or different PTR record fails "
          "the VCF installer, imports and certificate replacement.",
          "Fix the A and PTR records so that each name and address resolve to each other.", ("health", "vcf"), "remediate"),
        R("CFG-VC-BACKUP", "vCenter file-based backup not scheduled", "Configuration", "high",
          """SELECT v.source_id, 'vcenter' AS object_type, coalesce(v.host_name, v.vcenter) AS object, NULL AS datacenter, NULL AS cluster,
                    NULL AS host, 'No enabled backup schedule' || coalesce(' (location ' || nullif(v.backup_location, '') || ')', '') AS detail,
                    NULL AS value
             FROM cfg_vcenter v WHERE NOT coalesce(v.backup_schedule_enabled, false)""",
          "Without a file-based backup the vCenter configuration (inventory, permissions, distributed switches) can only be "
          "rebuilt by hand after a failure.",
          "Schedule a file-based backup in the VAMI (Backup › Configure) to an SFTP/NFS/SMB target; SDDC Manager can manage it in VCF.",
          HEALTH),
        R("CFG-VC-CERT", "vCenter certificate expired or expiring", "Configuration", "high",
          """SELECT v.source_id, 'vcenter' AS object_type, coalesce(v.host_name, v.vcenter) AS object, NULL AS datacenter, NULL AS cluster,
                    NULL AS host, CASE WHEN v.days_to_expiry < 0 THEN 'Machine SSL certificate expired ' || -v.days_to_expiry || ' days ago'
                                       ELSE 'Machine SSL certificate expires in ' || v.days_to_expiry || ' days' END AS detail,
                    v.days_to_expiry AS value, CASE WHEN v.days_to_expiry < 0 THEN 'critical' ELSE 'high' END AS severity
             FROM cfg_vcenter v WHERE v.days_to_expiry IS NOT NULL AND v.days_to_expiry <= 30""",
          "An expired Machine SSL certificate breaks the vSphere Client, solutions registered with vCenter and VCF operations.",
          "Renew the certificate (vSphere Client › Administration › Certificates, or SDDC Manager in VCF).", HEALTH),
        R("CFG-NIOC-OFF", "Network I/O Control disabled", "Configuration", "low",
          """SELECT s.source_id, 'dvswitch' AS object_type, s.switch AS object, s.datacenter, NULL AS cluster, NULL AS host,
                    'NIOC disabled on a switch with ' || coalesce(s.hosts, 0) || ' hosts' AS detail, s.hosts AS value
             FROM cfg_vds s WHERE s.network_io_control IS NOT NULL AND NOT s.network_io_control""",
          "Without NIOC, vMotion or vSAN traffic can starve management and VM traffic on shared uplinks; VCF enables it on "
          "every switch it builds.",
          "Enable Network I/O Control version 3 on the switch and set shares per traffic type.", HEALTH),
    ]
    return out
