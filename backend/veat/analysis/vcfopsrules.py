"""Checks over a VEAT Collector VCF Operations export (the vo_* tables and vcfops.py's derived tables).

Health checks (track ``health``, category "VCF Operations") follow the collector's vcfopsHealth conditions with a
severity each, using the warning windows of the run (vcfopsMetaData). The version check (``VCFOPS-VERSION-BEHIND``,
tracks health and vcf) compares every fleet and instance component with the target release's bill of materials.
Every row names the VCF instance in the ``datacenter`` column (NULL for fleet-level checks) and leaves the cluster
empty, so these findings never change a vCenter cluster's VCF 9.1 readiness.
"""

from __future__ import annotations

from typing import Any

import duckdb

Cur = duckdb.DuckDBPyConnection

HEALTH = ("health",)


def build(rule, release: str, pack: dict[str, Any], src: dict[str, str]) -> list[Any]:
    """``rule`` is the Rule class; ``release`` the project's target VCF release; ``pack`` the reference pack's
    vcf.vcf_operations section."""
    R = rule
    paths = pack.get("paths", {})
    cert_path = paths.get("certificates", "VCF Operations › Manage › Fleet Management › Certificates")
    pw_path = paths.get("passwords", "VCF Operations › Manage › Fleet Management › Passwords")
    lc_path = paths.get("lifecycle", "VCF Operations › Manage › Fleet Management › Lifecycle")
    ref = lambda key: src.get(pack.get("sources", {}).get(key, ""))  # noqa: E731
    warn = "(SELECT coalesce(max(cert_warn_days), 30) FROM vo_fleet f WHERE f.source_id = c.source_id)"
    pwarn = "(SELECT coalesce(max(password_warn_days), 14) FROM vo_fleet f WHERE f.source_id = p.source_id)"
    where_dom = "coalesce(nullif(c.domain, ''), nullif(c.instance, ''), 'fleet')"
    cert_obj = ("c.source_id, 'vcf_certificate' AS object_type, c.appliance_fqdn AS object, nullif(c.instance, '') AS datacenter, "
                "NULL AS cluster, CASE WHEN upper(c.appliance) LIKE 'ESX%' THEN c.appliance_fqdn END AS host")
    pw_obj = ("p.source_id, 'vcf_password' AS object_type, p.appliance_fqdn || ' · ' || p.\"user\" AS object, nullif(p.instance, '') AS datacenter, "
              "NULL AS cluster, CASE WHEN upper(p.appliance) LIKE 'ESX%' THEN p.appliance_fqdn END AS host")
    comp_obj = ("c.source_id, 'vcf_component' AS object_type, c.component AS object, nullif(c.instance, '') AS datacenter, "
                "NULL AS cluster, NULL AS host")
    inst_obj = "i.source_id, 'vcf_instance' AS object_type, i.instance AS object, i.instance AS datacenter, NULL AS cluster, NULL AS host"
    return [
        R("VCFOPS-CERT-EXPIRED", "VCF certificate expired", "VCF Operations", "critical",
          f"""SELECT {cert_obj},
                     coalesce(c.appliance, '') || ' certificate ' || coalesce(c.issued_to_cn, c.appliance_fqdn) || ' expired '
                     || (-c.days) || ' day' || CASE WHEN c.days = -1 THEN '' ELSE 's' END || ' ago (' || {where_dom} || ')' AS detail,
                     c.days AS value
              FROM vo_certificate c WHERE c.days < 0""",
          "A fleet-managed certificate has expired: connections to the appliance fail or warn, and VCF workflows that talk to "
          "it (upgrades, password rotation, backups) stop.",
          f"Replace or renew it from {cert_path} (generate a CSR or renew with the configured CA), then check the "
          "dependent services.", HEALTH, reference=ref("certificates")),
        R("VCFOPS-CERT-EXPIRING", "VCF certificate expiring soon", "VCF Operations", "high",
          f"""SELECT {cert_obj},
                     coalesce(c.appliance, '') || ' certificate ' || coalesce(c.issued_to_cn, c.appliance_fqdn) || ' expires in '
                     || c.days || ' day' || CASE WHEN c.days = 1 THEN '' ELSE 's' END || ' (' || {where_dom} || ')'
                     || CASE WHEN lower(coalesce(c.auto_renew, '')) LIKE 'enabled%' THEN ', auto renew on' ELSE '' END AS detail,
                     c.days AS value,
                     CASE WHEN c.days <= 7 THEN 'high' WHEN lower(coalesce(c.auto_renew, '')) LIKE 'enabled%' THEN 'low' ELSE 'medium' END AS severity
              FROM vo_certificate c WHERE c.days BETWEEN 0 AND {warn}""",
          "A fleet-managed certificate expires within the warning window of the export.",
          f"Renew it before it expires ({cert_path}), or check that auto renewal works.",
          HEALTH, reference=ref("certificates")),
        R("VCFOPS-CERT-RENEW-FAILED", "Certificate auto renewal failed", "VCF Operations", "medium",
          f"""SELECT {cert_obj},
                     'Auto renewal of ' || coalesce(c.issued_to_cn, c.appliance_fqdn) || ' failed: ' || c.auto_renew_failure AS detail, NULL AS value
              FROM vo_certificate c WHERE nullif(c.auto_renew_failure, '') IS NOT NULL""",
          "VCF Operations tried to renew the certificate automatically and failed; it will expire unless someone acts.",
          "Fix the cause (certificate authority reachable, template and credentials valid) and renew it manually once.", HEALTH,
          reference=ref("csr")),
        R("VCFOPS-PASSWORD-EXPIRED", "VCF account password expired", "VCF Operations", "high",
          f"""SELECT {pw_obj},
                     'Password of ' || p."user" || ' on ' || p.appliance_fqdn || ' expired'
                     || CASE WHEN p.days < 0 THEN ' ' || (-p.days) || ' day' || CASE WHEN p.days = -1 THEN '' ELSE 's' END || ' ago' ELSE '' END
                     || coalesce(' (' || nullif(p.domain, '') || ')', '') AS detail, p.days AS value,
                     CASE WHEN upper(p.appliance) LIKE 'ESX%' OR lower(p."user") IN ('root', 'admin', 'vcf') THEN 'high' ELSE 'medium' END AS severity
              FROM vo_password p WHERE p.expiry_state = 'Expired' OR upper(coalesce(p.status, '')) = 'EXPIRED'""",
          "A fleet-managed account's password has expired: VCF can no longer use it for lifecycle tasks, and people "
          "cannot sign in with it.",
          f"Update or remediate the password from {pw_path}.", HEALTH, reference=ref("passwords")),
        R("VCFOPS-PASSWORD-EXPIRING", "VCF account password expiring soon", "VCF Operations", "medium",
          f"""SELECT {pw_obj},
                     'Password of ' || p."user" || ' on ' || p.appliance_fqdn || ' expires in ' || p.days || ' day'
                     || CASE WHEN p.days = 1 THEN '' ELSE 's' END || coalesce(' (' || nullif(p.domain, '') || ')', '') AS detail,
                     p.days AS value, CASE WHEN p.days <= 3 THEN 'high' ELSE 'medium' END AS severity
              FROM vo_password p WHERE p.expiry_state = 'Expiring' AND upper(coalesce(p.status, '')) <> 'EXPIRED' AND p.days <= {pwarn}""",
          "A fleet-managed password expires within the warning window of the export.",
          f"Update it before it expires ({pw_path}), or schedule its rotation.", HEALTH, reference=ref("passwords")),
        R("VCFOPS-PASSWORD-POLICY", "Not compliant with the password policy", "VCF Operations", "medium",
          """SELECT source_id, 'vcf_password_policy' AS object_type, component_group AS object, NULL AS datacenter, NULL AS cluster,
                    NULL AS host, level || ' ' || component_group || ' is ' || lower(replace(compliance, '_', '-'))
                    || ' with policy ' || coalesce(policy, '?') AS detail, NULL AS value
             FROM vo_pw_compliance WHERE upper(compliance) IN ('NON_COMPLIANT', 'FAILED')
             UNION ALL
             SELECT source_id, 'vcf_password_policy', coalesce(fqdn, resource), NULL, NULL, NULL,
                    component || ' ' || coalesce(fqdn, resource) || ' is ' || lower(replace(compliance, '_', '-'))
                    || coalesce(' (current ' || current || ', desired ' || desired || ')', ''), NULL
             FROM vo_pw_component WHERE upper(compliance) IN ('NON_COMPLIANT', 'FAILED')""",
          "Accounts do not meet the fleet's password policy (length, complexity, expiry): audits flag them and rotation "
          "may produce passwords the appliance refuses.",
          f"Remediate the component group from {pw_path} (password policies).", HEALTH, reference=ref("passwords")),
        R("VCFOPS-COMPONENT-STATUS", "VCF component not running", "VCF Operations", "high",
          f"""SELECT {comp_obj},
                     c.component || ': ' || concat_ws('; ', CASE WHEN coalesce(c.status, 'Running') <> 'Running' THEN 'status ' || c.status END,
                               CASE WHEN c.import_status = 'IMPORT_FAILED' THEN 'import failed' END)
                     || coalesce(' (' || c.fqdn || ')', '') AS detail, NULL AS value
              FROM vo_component c WHERE coalesce(c.status, 'Running') <> 'Running' OR c.import_status = 'IMPORT_FAILED'""",
          "Fleet Lifecycle does not report the component as running (or its import into the fleet failed): the "
          "service it provides is down or unmanaged.",
          f"Check the component in {lc_path} and retry the import or the failed task.", HEALTH),
        R("VCFOPS-NODE-STATUS", "VCF component node not running", "VCF Operations", "medium",
          """SELECT source_id, 'vcf_component_node' AS object_type, node AS object, nullif(instance, '') AS datacenter, NULL AS cluster,
                    NULL AS host, component || ' node ' || node || ': status ' || status AS detail, NULL AS value
             FROM vo_component_node
             WHERE nullif(status, '') IS NOT NULL AND lower(status) NOT IN ('running', 'healthy', 'ok', 'ready', 'active')""",
          "One node of a clustered component is not running: the component works with less redundancy.",
          "Restart or redeploy the node from Fleet Lifecycle.", HEALTH),
        R("VCFOPS-SERVICE-CERT", "Management service certificate expiring", "VCF Operations", "medium",
          """WITH w AS (SELECT source_id, coalesce(max(cert_warn_days), 30) AS days FROM vo_fleet GROUP BY 1)
             SELECT m.source_id, 'vcf_service' AS object_type, m.service AS object, nullif(m.instance, '') AS datacenter, NULL AS cluster,
                    NULL AS host, 'Certificate of ' || m.service || coalesce(' (' || nullif(m.fqdn, '') || ')', '')
                    || CASE WHEN m.cert_days < 0 THEN ' expired ' || (-m.cert_days) || ' days ago' ELSE ' expires in ' || m.cert_days || ' days' END AS detail,
                    m.cert_days AS value, CASE WHEN m.cert_days < 0 THEN 'critical' WHEN m.cert_days <= 7 THEN 'high' ELSE 'medium' END AS severity
             FROM vo_mgmt_service m JOIN w ON w.source_id = m.source_id WHERE m.cert_days <= w.days
             UNION ALL
             SELECT i.source_id, 'vcf_instance', i.instance, i.instance, NULL, NULL,
                    x.what || ' certificate of ' || i.instance || CASE WHEN x.days < 0 THEN ' expired ' || (-x.days) || ' days ago'
                    ELSE ' expires in ' || x.days || ' days' END, x.days,
                    CASE WHEN x.days < 0 THEN 'critical' WHEN x.days <= 7 THEN 'high' ELSE 'medium' END
             FROM (SELECT i.source_id, i.instance, 'SDDC group' AS what, date_diff('day', f.exported_at, i.group_cert_expires) AS days,
                          f.cert_warn_days FROM vo_instance i JOIN vo_fleet f ON f.source_id = i.source_id
                   UNION ALL
                   SELECT i.source_id, i.instance, 'Software depot', date_diff('day', f.exported_at, i.depot_cert_expires), f.cert_warn_days
                   FROM vo_instance i JOIN vo_fleet f ON f.source_id = i.source_id) x
             JOIN vo_instance i ON i.source_id = x.source_id AND i.instance = x.instance
             WHERE x.days IS NOT NULL AND x.days <= x.cert_warn_days""",
          "A management service's own certificate (the endpoint VCF Operations talks to) has expired or expires soon.",
          "Renew it through Fleet Lifecycle before it expires.", HEALTH),
        R("VCFOPS-NODE-SERVICE", "VCF Operations service not healthy", "VCF Operations", "medium",
          """SELECT source_id, 'vcf_operations' AS object_type, service AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                    'VCF Operations service ' || service || ': health ' || health || coalesce(' - ' || nullif(details, ''), '') AS detail,
                    NULL AS value, CASE WHEN upper(health) IN ('ERROR', 'CRITICAL', 'DOWN') THEN 'high' ELSE 'medium' END AS severity
             FROM vo_node_service WHERE nullif(health, '') IS NOT NULL AND upper(health) <> 'OK'
             UNION ALL
             SELECT source_id, 'vcf_operations', ops_server, NULL, NULL, NULL, 'VCF Operations node status ' || node_status, NULL, 'high'
             FROM vo_site WHERE nullif(node_status, '') IS NOT NULL AND upper(node_status) <> 'ONLINE'""",
          "A service of the VCF Operations node reports a problem: collection, analytics or the fleet management pages "
          "may be degraded.",
          "Check the service in VCF Operations › Administration › Cluster Management.", HEALTH),
        R("VCFOPS-FLEET-DOWN", "Fleet Lifecycle down", "VCF Operations", "critical",
          """SELECT source_id, 'vcf_fleet' AS object_type, coalesce(fleet_address, ops_server) AS object, NULL AS datacenter, NULL AS cluster,
                    NULL AS host, 'Fleet Lifecycle reports it is down' AS detail, NULL AS value
             FROM vo_site WHERE fleet_up = false""",
          "Fleet Lifecycle runs fleet-level lifecycle, certificates and passwords: while it is down none of these work.",
          "Check the VCF Services Runtime and the Fleet Lifecycle service.", HEALTH),
        R("VCFOPS-SDDC-LIFECYCLE", "SDDC Lifecycle not healthy", "VCF Operations", "high",
          f"""SELECT {inst_obj}, 'SDDC Lifecycle ' || coalesce(i.sddc_lcm, '') || ' status ' || i.status AS detail, NULL AS value
              FROM vo_instance i WHERE nullif(i.status, '') IS NOT NULL AND upper(i.status) <> 'HEALTHY'""",
          "The instance's SDDC Lifecycle (SDDC Manager) is not healthy: domain lifecycle, host commissioning and "
          "upgrades of the instance are at risk.",
          "Check the SDDC Lifecycle service and its last failed tasks before running any lifecycle operation.", HEALTH),
        R("VCFOPS-NO-BACKUP", "No scheduled backup of the instance", "VCF Operations", "high",
          f"""SELECT {inst_obj}, 'No scheduled full backup of the management components of ' || i.instance AS detail, NULL AS value
              FROM vo_instance i WHERE i.full_backup = 'Off'""",
          "The instance has backup settings but no scheduled full backup: SDDC Lifecycle, vCenter and NSX configuration "
          "could not be restored to a recent state.",
          "Schedule full (and incremental) backups to the SFTP target in the instance's backup settings.", HEALTH),
        R("VCFOPS-INTEGRATION-STALE", "VCF integration not collecting", "VCF Operations", "medium",
          f"""SELECT {inst_obj}, 'VCF integration ' || coalesce(i.integration, '?') || ' last collected '
                     || (i.hours_since_collect // 24) || ' day' || CASE WHEN i.hours_since_collect // 24 = 1 THEN '' ELSE 's' END
                     || ' before the export' || coalesce(' (' || nullif(i.integration_message, '') || ')', '') AS detail,
                     i.hours_since_collect AS value
              FROM vo_instance_x i WHERE i.hours_since_collect > 24""",
          "VCF Operations has not collected the instance for more than a day: its domains, health and inventory are stale.",
          "Check the VCF integration's credentials and its cloud proxy in VCF Operations › Integrations.", HEALTH),
        R("VCFOPS-DOMAIN-STATE", "Domain not configured in VCF Operations", "VCF Operations", "low",
          """SELECT source_id, 'vcf_domain' AS object_type, label AS object, instance AS datacenter, NULL AS cluster, NULL AS host,
                    label || CASE WHEN label <> coalesce(vcenter, '') THEN ' (' || coalesce(vcenter, '?') || ')' ELSE '' END
                    || ' is ' || lower(state) || ' in VCF Operations' AS detail, NULL AS value,
                    CASE WHEN state = 'Removed' THEN 'low' ELSE 'medium' END AS severity
             FROM vo_domain_x WHERE NOT configured""",
          "VCF Operations knows the domain but does not collect it (not configured) or it was removed: it is not "
          "monitored, and its certificates and passwords may not be managed.",
          "Configure the domain in the VCF integration, or confirm it was decommissioned on purpose.", HEALTH),
        R("VCFOPS-DOMAIN-NO-EXPORT", "Domain without a vCenter export", "VCF Operations", "info",
          """SELECT source_id, 'vcf_domain' AS object_type, label AS object, instance AS datacenter, NULL AS cluster, NULL AS host,
                    type || ' domain ' || label || ': no export of ' || coalesce(vcenter, 'its vCenter') || ' in this project' AS detail,
                    NULL AS value
             FROM vo_domain_x WHERE configured AND vc_source IS NULL""",
          "The project has no vCenter export of this domain: its clusters, hosts and VMs are missing from the topology, "
          "capacity and readiness views.",
          "Collect the domain's vCenter with VEAT Collector and import the export into this project.", HEALTH),
        R("VCFOPS-VERSION-BEHIND", f"VCF component behind VCF {release}", "VCF Operations", "medium",
          f"""SELECT {comp_obj},
                     c.component || ' ' || coalesce(c.version, '?') || ' is behind VCF ' || c.target_release
                     || coalesce(' (' || c.bom_version || ')', '') AS detail, NULL AS value,
                     CASE WHEN c.scope = 'Fleet' THEN 'medium' ELSE 'low' END AS severity
              FROM vo_component_x c WHERE c.behind""",
          f"The component runs an older version than the bill of materials of VCF {release}, the project's target release. "
          "Fleet components are upgraded first, then each instance.",
          f"Plan the upgrade in {lc_path}. {pack.get('upgrade_order', 'Fleet first, then the instances.')}",
          ("health", "vcf"), readiness="review", reference=ref("upgrade_order")),
    ]


def findings(cur: Cur, instance: str | None = None) -> list[dict[str, Any]]:
    """The VCFOPS-* findings, worst first."""
    args: list[Any] = []
    where = "f.rule_id LIKE 'VCFOPS-%'"
    if instance is not None:
        where += " AND (f.datacenter = ? OR f.datacenter IS NULL)"
        args.append(instance)
    try:
        res = cur.execute(f"""
            SELECT f.rule_id, f.title, f.severity, f.readiness, f.object_type, f.object, f.datacenter AS instance, f.host, f.detail,
                   f.value, r.description, r.recommendation, r.reference, f.source_id
            FROM finding_v f JOIN rule r ON r.id = f.rule_id WHERE {where}
            ORDER BY f.severity_rank, f.rule_id, f.object""", args)
    except duckdb.Error:
        return []
    cols = [d[0] for d in res.description]
    return [dict(zip(cols, r)) for r in res.fetchall()]
