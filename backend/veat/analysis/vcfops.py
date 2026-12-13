"""VCF Operations exports (VEAT Collector 1.10+, ``collect --source vcfops``; the vo_* tables).

A VCF Operations export describes a VCF 9 fleet: VCF Operations and Fleet Lifecycle, the VCF instances with their
management and workload domains, the deployed fleet and instance components with their versions, the management
services, and every fleet-managed certificate and password account with its expiry.

What VEAT adds:

* **The vCenter link.** Each domain names its vCenter; when that vCenter's export is in the project (same name,
  else the same short name), the domain gets its clusters, hosts and VMs, so the fleet topology reaches down to the
  hosts and the convergence page knows which vCenters already belong to a VCF instance.
* **Versions.** Every component, appliance and ESX host is compared with the bill of materials of the project's
  target VCF release, taken from Fleet Lifecycle's own release list (vcfopsReleaseVersion), else with the release
  number itself (VCF 9 components share the release's version; products with their own numbering are not compared).
* **Fleet Lifecycle not needed.** Since VEAT Collector 1.10.1 the instances, domains, components and ESX hosts come
  from VCF Operations' own inventory, so the topology reaches the hosts even when Fleet Lifecycle does not answer and
  the project has no vCenter export of a domain.
* **Rules** (``vcfopsrules.py``) and the read models for the VCF Operations page and the fleet topology.
"""

from __future__ import annotations

import re
from typing import Any

import duckdb

Cur = duckdb.DuckDBPyConnection

# DuckDB expression: the numeric parts of a version string as an integer list ('9.1.1.0.25714478' -> [9,1,1,0,25714478]).
def vnum(col: str) -> str:
    return (f"list_transform(string_split(coalesce(nullif(regexp_extract(coalesce({col}, ''), '^[0-9]+(\\.[0-9]+)*'), ''), '0'), '.'), "
            f"x -> coalesce(try_cast(x AS BIGINT), 0))")


def _rows(cur: Cur, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
    res = cur.execute(sql, params or [])
    cols = [d[0] for d in res.description]
    return [dict(zip(cols, r)) for r in res.fetchall()]


def present(cur: Cur) -> bool:
    try:
        return bool(cur.execute("SELECT count(*) FROM source WHERE kind = 'vcfops'").fetchone()[0])
    except duckdb.Error:
        return False


def release_parts(release: str) -> list[int]:
    """'9.1.2' -> [9, 1, 2]."""
    return [int(x) for x in re.findall(r"\d+", release or "")][:3] or [0]


# What VEAT Collector 1.10.1 adds to vcfopsComponent besides Fleet Lifecycle's own list: the applications
# Infrastructure Health monitors (SDDC Manager, vCenter, NSX Manager, vSAN are the instance's appliances) and every
# ESX host of the vCenter adapters. Their types, mapped to the component types of Fleet Lifecycle's release list.
APPLIANCE_TYPES = ("SDDC_MANAGER_APP", "VC_APP", "NSX_T_APP", "VSAN_APP")
BOM_TYPE = {
    "HostSystem": "ESX_HOST", "VC_APP": "VCENTER", "NSX_T_APP": "NSX_T_MANAGER", "SDDC_MANAGER_APP": "SDDC_MANAGER",
    "ARIA_OPS_APP": "OPS", "ARIA_LOGS_APP": "OPS_LOGS", "ARIA_NETWORKS_APP": "OPS_NETWORKS", "ARIA_AUTO_APP": "VCFA",
    # registered management services
    "VCF_FDS": "VCF_FLEET_DEPOT", "VCF_SALT_RAAS": "SALT_RAAS", "VCF_OPS_LI": "OPS_LOGS", "VCF_OPS_NI": "OPS_NETWORKS",
    "VCF_VODAP": "VCFMS_METRICS_STORE", "VCF_VSP": "VSP",
}
# Component types that carry the VCF release's own version, so they can be compared with the release number when
# Fleet Lifecycle gives no release list (Workspace ONE Access, Aria Suite Lifecycle and the like do not).
VCF_VERSIONED = (
    "OPS", "OPS_DATA_PLATFORM", "VCFA", "OPS_NETWORKS", "OPS_NETWORKS_COLLECTOR", "VIDB", "VSP", "VCF_FLEET_LCM",
    "VCF_SDDC_LCM", "VCF_FLEET_DEPOT", "OPS_LOGS", "SALT_RAAS", "SALT", "TELEMETRY_ACCEPTOR", "VCFMS_METRICS_STORE",
    "VCF_OPS_CLOUD_PROXY", "VCF_VSP_IS", "VCENTER", "NSX_T_MANAGER", "SDDC_MANAGER", "ESX_HOST",
)
_FLEET_LCM = "coalesce(nullif(c.source, ''), 'Fleet Lifecycle') = 'Fleet Lifecycle'"


def _sql_list(xs: tuple[str, ...] | list[str]) -> str:
    return "(" + ", ".join(f"'{x}'" for x in xs) + ")"


def _short(col: str) -> str:
    """SQL: the release part of a version ('9.1.1.0.25714478' -> '9.1.1.0')."""
    return f"nullif(regexp_extract(coalesce({col}, ''), '^[0-9]+\\.[0-9]+\\.[0-9]+(\\.[0-9]+)?'), '')"


def build(cur: Cur, release: str) -> None:
    """Derived tables. ``release`` is the project's target VCF release ('9.1.2')."""
    target = release_parts(release)
    tlist = "[" + ", ".join(str(x) for x in target) + "]"
    tpat = ".".join(str(x) for x in target)
    bom_case = "CASE c.type " + " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in BOM_TYPE.items()) + " ELSE c.type END"
    cur.execute(f"""
        -- every vCenter a VCF Operations export names (domains and management vCenters) and the vCenter export it matches
        CREATE OR REPLACE TABLE vo_vc_map AS
        WITH v AS (SELECT id AS vc_source, lower(vcenter) AS vc, split_part(lower(vcenter), '.', 1) AS short
                   FROM source WHERE kind = 'vcenter'),
        d AS (SELECT DISTINCT source_id, lower(vcenter) AS vc FROM vo_domain WHERE nullif(vcenter, '') IS NOT NULL
              UNION SELECT DISTINCT source_id, lower(mgmt_vcenter) FROM vo_instance WHERE nullif(mgmt_vcenter, '') IS NOT NULL),
        m AS (SELECT d.source_id AS ops_source, d.vc, v.vc_source, CASE WHEN v.vc = d.vc THEN 'name' ELSE 'short name' END AS matched_by,
                     row_number() OVER (PARTITION BY d.source_id, d.vc ORDER BY (v.vc = d.vc) DESC, v.vc_source DESC) AS rn
              FROM d JOIN v ON v.vc = d.vc OR (v.short = split_part(d.vc, '.', 1) AND length(v.short) > 2))
        SELECT d.source_id AS ops_source, d.vc, m.vc_source, m.matched_by
        FROM d LEFT JOIN m ON m.ops_source = d.source_id AND m.vc = d.vc AND m.rn = 1;

        CREATE OR REPLACE TABLE vo_fleet AS
        SELECT s.source_id, s.ops_server, s.version, s.node_status, s.fleet_version, s.fleet_target, s.available_targets,
               s.fleet_up, s.fleet_address, nullif(s.fleet_errors, '') AS fleet_errors, s.integrations, s.adapters,
               s.adapter_problems, s.esx_hosts, s.roles, m.created AS exported_at, m.collector_version,
               coalesce(m.cert_warn_days, 30) AS cert_warn_days, coalesce(m.password_warn_days, 14) AS password_warn_days,
               coalesce(m.anonymized, false) AS anonymized,
               (SELECT count(*) FROM vo_release r WHERE r.source_id = s.source_id) AS release_rows
        FROM vo_site s LEFT JOIN vo_meta m ON m.source_id = s.source_id;

        -- the target release's bill of materials, by component type (Fleet Lifecycle's own release list)
        CREATE OR REPLACE TABLE vo_bom AS
        SELECT source_id, type, max(release) AS release,
               max(trim(string_split(versions, ',')[1])) AS version
        FROM vo_release
        WHERE {vnum('release')}[1:{len(target)}] = {tlist}
        GROUP BY 1, 2;

        -- every component with its role (component, appliance or ESX host) and its version against the target release:
        -- the release list's version when Fleet Lifecycle gave one, else the release number for VCF-versioned types
        CREATE OR REPLACE TABLE vo_component_x AS
        WITH c0 AS (
            SELECT c.*, CASE WHEN c.type = 'HostSystem' OR (upper(c.component) = 'ESX' AND c.source ILIKE '%vCenter adapter%') THEN 'host'
                             WHEN c.type IN {_sql_list(APPLIANCE_TYPES)} THEN 'appliance' ELSE 'component' END AS role,
                   {bom_case} AS bom_type, {_FLEET_LCM} AS from_fleet_lcm
            FROM vo_component c),
        c1 AS (
            SELECT c.*, coalesce(nullif(c.instance, ''), 'Fleet') AS owner, b.version AS bom_version,
                   coalesce(b.release, '{tpat}') AS target_release,
                   nullif(c.version, '') IS NOT NULL AND (b.version IS NOT NULL OR c.from_fleet_lcm OR c.bom_type IN {_sql_list(VCF_VERSIONED)}) AS comparable
            FROM c0 c LEFT JOIN vo_bom b ON b.source_id = c.source_id AND b.type = c.bom_type)
        SELECT c.*,
               CASE WHEN NOT c.comparable THEN NULL
                    WHEN c.bom_version IS NOT NULL THEN {vnum('c.version')}[1:4] < {vnum('c.bom_version')}[1:4]
                    ELSE {vnum('c.version')}[1:{len(target)}] < {tlist} END AS behind,
               CASE WHEN NOT c.comparable THEN NULL
                    WHEN c.bom_version IS NOT NULL THEN {vnum('c.version')}[1:4] > {vnum('c.bom_version')}[1:4]
                    ELSE {vnum('c.version')}[1:{len(target)}] > {tlist} END AS ahead,
               CASE WHEN c.role = 'host' THEN
                        CASE WHEN lower(coalesce(c.status, '')) NOT LIKE 'connected%' AND nullif(c.status, '') IS NOT NULL THEN 'bad'
                             WHEN upper(coalesce(c.health, '')) = 'RED' THEN 'bad'
                             WHEN upper(coalesce(c.health, '')) = 'ORANGE' OR c.status ILIKE '%inmaintenance%' THEN 'warn' ELSE 'ok' END
                    WHEN c.from_fleet_lcm AND (coalesce(c.status, 'Running') <> 'Running' OR c.import_status = 'IMPORT_FAILED') THEN 'bad'
                    WHEN upper(coalesce(c.health, '')) = 'RED' THEN 'bad'
                    WHEN upper(coalesce(c.health, '')) IN ('ORANGE', 'YELLOW') THEN 'warn' ELSE 'ok' END AS state
        FROM c1 c;

        -- ESX hosts: VCF Operations' own host list (1.10.1), else the ESX certificates and password accounts (1.10.0)
        CREATE OR REPLACE TABLE vo_esx AS
        SELECT source_id, instance, domain, lower(fqdn) AS host, cluster, version, behind, state, health, status
        FROM vo_component_x WHERE role = 'host' AND nullif(fqdn, '') IS NOT NULL
        UNION ALL
        SELECT source_id, instance, domain, host, NULL, NULL, NULL, NULL, NULL, NULL FROM (
            SELECT DISTINCT source_id, instance, domain, lower(appliance_fqdn) AS host FROM vo_certificate
            WHERE upper(appliance) LIKE 'ESX%' AND nullif(domain, '') IS NOT NULL
            UNION SELECT DISTINCT source_id, instance, domain, lower(appliance_fqdn) FROM vo_password
            WHERE upper(appliance) LIKE 'ESX%' AND nullif(domain, '') IS NOT NULL) x
        WHERE NOT EXISTS (SELECT 1 FROM vo_component_x c WHERE c.source_id = x.source_id AND c.role = 'host');

        CREATE OR REPLACE TABLE vo_adapter_x AS
        SELECT a.*, nullif(a.message, '') IS NOT NULL AS problem,
               coalesce(a.minutes_since, date_diff('minute', a.last_collected, f.exported_at)) AS minutes,
               nullif(a.message, '') IS NULL AND coalesce(a.minutes_since, date_diff('minute', a.last_collected, f.exported_at)) > 1440 AS stale
        FROM vo_adapter a LEFT JOIN vo_fleet f ON f.source_id = a.source_id;

        CREATE OR REPLACE TABLE vo_domain_x AS
        WITH c AS (SELECT source_id, count(*) FILTER (WHERE NOT standalone) AS clusters FROM cluster_x GROUP BY 1),
        h AS (SELECT source_id, count(*) AS hosts, list(DISTINCT esx_version ORDER BY esx_version) AS esx_versions FROM host_x GROUP BY 1),
        v AS (SELECT source_id, count(*) FILTER (WHERE NOT template) AS vms, count(*) FILTER (WHERE is_on AND NOT template) AS vms_on
              FROM vm_x GROUP BY 1),
        e AS (SELECT source_id, domain, count(*) AS esx, count(DISTINCT cluster) FILTER (WHERE nullif(cluster, '') IS NOT NULL) AS clusters,
                     count(*) FILTER (WHERE behind) AS behind, count(*) FILTER (WHERE state <> 'ok') AS attention,
                     string_agg(DISTINCT {_short('version')}, ', ' ORDER BY {_short('version')}) AS versions
              FROM vo_esx GROUP BY 1, 2)
        SELECT d.*, coalesce(nullif(d.domain, ''), d.vcenter, d.domain_id) AS label,
               m.vc_source, m.matched_by, s.vcenter AS vc_export, x.vc_version AS vc_export_version,
               coalesce(c.clusters, 0) AS clusters, coalesce(h.hosts, 0) AS hosts_vc, h.esx_versions,
               coalesce(v.vms, 0) AS vms, coalesce(v.vms_on, 0) AS vms_on,
               coalesce(d.esx_hosts, e.esx, 0) AS esx_ops,
               coalesce(e.clusters, CASE WHEN nullif(d.cluster_names, '') IS NOT NULL THEN len(string_split(d.cluster_names, ', ')) END, 0) AS clusters_ops,
               coalesce(nullif(d.esx_version_list, ''), e.versions) AS esx_versions_ops,
               coalesce(e.behind, 0) AS hosts_behind, coalesce(e.attention, 0) AS hosts_attention,
               d.state = 'Configured' OR (nullif(d.state, '') IS NULL AND nullif(d.domain, '') IS NOT NULL) AS configured
        FROM vo_domain d
        LEFT JOIN vo_vc_map m ON m.ops_source = d.source_id AND m.vc = lower(d.vcenter)
        LEFT JOIN source s ON s.id = m.vc_source
        LEFT JOIN src_x x ON x.source_id = m.vc_source
        LEFT JOIN c ON c.source_id = m.vc_source LEFT JOIN h ON h.source_id = m.vc_source LEFT JOIN v ON v.source_id = m.vc_source
        LEFT JOIN e ON e.source_id = d.source_id AND e.domain IS NOT DISTINCT FROM d.domain;

        CREATE OR REPLACE TABLE vo_instance_x AS
        WITH ver AS (SELECT source_id, instance,
                            max(version) FILTER (WHERE type = 'VCF_SDDC_LCM') AS lcm,
                            max(version) FILTER (WHERE type = 'SDDC_MANAGER_APP') AS sddc
                     FROM vo_component WHERE nullif(instance, '') IS NOT NULL GROUP BY 1, 2),
        cmp AS (SELECT source_id, instance, count(*) FILTER (WHERE role <> 'host') AS components,
                       count(*) FILTER (WHERE behind AND role <> 'host') AS behind,
                       count(*) FILTER (WHERE state = 'bad' AND role <> 'host') AS not_running,
                       count(*) FILTER (WHERE state <> 'ok' AND role <> 'host') AS attention,
                       count(*) FILTER (WHERE role = 'host') AS hosts, count(*) FILTER (WHERE role = 'host' AND behind) AS hosts_behind,
                       min(version) FILTER (WHERE role <> 'host' AND comparable) AS min_version
                FROM vo_component_x WHERE nullif(instance, '') IS NOT NULL GROUP BY 1, 2),
        dm AS (SELECT source_id, instance, count(*) AS domains, count(*) FILTER (WHERE configured) AS configured,
                      count(*) FILTER (WHERE configured AND vc_source IS NOT NULL) AS linked,
                      sum(clusters) FILTER (WHERE configured) AS clusters, sum(hosts_vc) FILTER (WHERE configured) AS hosts_vc,
                      sum(esx_ops) AS esx_ops, sum(clusters_ops) AS clusters_ops, sum(vms) FILTER (WHERE configured) AS vms,
                      max(label) FILTER (WHERE type = 'Management') AS mgmt_domain
               FROM vo_domain_x GROUP BY 1, 2),
        ad AS (SELECT source_id, instance, count(*) FILTER (WHERE problem) AS problems, count(*) FILTER (WHERE stale) AS stale
               FROM vo_adapter_x WHERE nullif(instance, '') IS NOT NULL GROUP BY 1, 2)
        SELECT i.*, coalesce({_short('i.vcf_version')}, {_short('ver.lcm')}, {_short('ver.sddc')}, {_short('cmp.min_version')}) AS release,
               coalesce(cmp.components, 0) AS components, coalesce(cmp.behind, 0) AS components_behind,
               coalesce(cmp.not_running, 0) AS components_not_running, coalesce(cmp.attention, 0) AS components_attention,
               coalesce(cmp.hosts_behind, 0) AS hosts_behind,
               coalesce(dm.configured, 0) AS domains_configured, coalesce(dm.linked, 0) AS domains_linked,
               coalesce(dm.clusters, 0) AS clusters, coalesce(dm.hosts_vc, 0) AS hosts_vc,
               greatest(coalesce(dm.esx_ops, 0), coalesce(cmp.hosts, 0)) AS esx_ops, coalesce(dm.clusters_ops, 0) AS clusters_ops,
               coalesce(dm.vms, 0) AS vms, dm.mgmt_domain, m.vc_source AS mgmt_vc_source,
               coalesce(ad.problems, 0) AS adapter_problems, coalesce(ad.stale, 0) AS adapters_stale,
               CASE WHEN i.full_backup = 'Off' THEN false WHEN nullif(i.full_backup, '') IS NULL THEN NULL ELSE true END AS backup_on,
               date_diff('hour', i.last_collected, f.exported_at) AS hours_since_collect
        FROM vo_instance i
        LEFT JOIN ver ON ver.source_id = i.source_id AND ver.instance = i.instance
        LEFT JOIN cmp ON cmp.source_id = i.source_id AND cmp.instance = i.instance
        LEFT JOIN dm ON dm.source_id = i.source_id AND dm.instance = i.instance
        LEFT JOIN ad ON ad.source_id = i.source_id AND ad.instance = i.instance
        LEFT JOIN vo_vc_map m ON m.ops_source = i.source_id AND m.vc = lower(i.mgmt_vcenter)
        LEFT JOIN vo_fleet f ON f.source_id = i.source_id;
    """)


# ---------------------------------------------------------------- read models

def stats(cur: Cur) -> dict[str, Any]:
    if not present(cur):
        return {"vcfops_sites": 0, "vcfops_instances": 0, "vcfops_domains": 0}
    r = cur.execute("SELECT (SELECT count(*) FROM source WHERE kind = 'vcfops'), (SELECT count(*) FROM vo_instance), "
                    "(SELECT count(*) FROM vo_domain)").fetchone()
    return {"vcfops_sites": r[0], "vcfops_instances": r[1], "vcfops_domains": r[2]}


def vcenter_membership(cur: Cur) -> dict[int, dict[str, Any]]:
    """vCenter export source id -> the VCF domain it is (configured domains only)."""
    if not present(cur):
        return {}
    out: dict[int, dict[str, Any]] = {}
    for r in _rows(cur, """SELECT vc_source, instance, label AS domain, type, state, ops_server FROM vo_domain_x
                           WHERE vc_source IS NOT NULL ORDER BY configured DESC, type"""):
        out.setdefault(r["vc_source"], r)
    return out


def cluster_roles(cur: Cur) -> dict[tuple[int, str], dict[str, Any]]:
    """(vCenter source, cluster) -> the VCF domain facts the cluster roles page uses: the domain, its type, and
    whether the cluster runs the instance's SDDC Lifecycle appliance (found by its VM name)."""
    if not present(cur):
        return {}
    out: dict[tuple[int, str], dict[str, Any]] = {}
    doms = _rows(cur, """SELECT d.vc_source, d.instance, d.label AS domain, d.type, split_part(lower(i.sddc_lcm), '.', 1) AS lcm_vm
                         FROM vo_domain_x d LEFT JOIN vo_instance i ON i.source_id = d.source_id AND i.instance = d.instance
                         WHERE d.vc_source IS NOT NULL AND d.configured""")
    for d in doms:
        lcm_cluster = cur.execute("SELECT any_value(cluster) FROM vm_x WHERE source_id = ? AND lower(split_part(vm, '.', 1)) = ?",
                                  [d["vc_source"], d["lcm_vm"] or ""]).fetchone()[0] if d["lcm_vm"] else None
        for (cl,) in cur.execute("SELECT cluster FROM cluster_x WHERE source_id = ? AND NOT standalone", [d["vc_source"]]).fetchall():
            out.setdefault((d["vc_source"], cl), {**d, "runs_lcm": cl == lcm_cluster})
    return out


def overview(cur: Cur) -> dict[str, Any]:
    q = lambda sql: _rows(cur, sql)  # noqa: E731
    from . import vcfopsrules  # noqa: PLC0415
    fleets = q("""SELECT f.*, x.filename, x.vcenter AS server FROM vo_fleet f LEFT JOIN source x ON x.id = f.source_id ORDER BY f.source_id""")
    checks = vcfopsrules.findings(cur)
    return {
        "fleets": fleets,
        "node_services": q("SELECT * FROM vo_node_service ORDER BY source_id, service"),
        "instances": q("SELECT * FROM vo_instance_x ORDER BY source_id, NOT coalesce(is_primary, false), instance"),
        "domains": q("SELECT * FROM vo_domain_x ORDER BY source_id, instance, type, label"),
        "components": q("SELECT * FROM vo_component_x WHERE role <> 'host' ORDER BY source_id, nullif(instance, '') NULLS FIRST, role DESC, component"),
        "hosts": q("SELECT * FROM vo_component_x WHERE role = 'host' ORDER BY source_id, instance, domain, cluster, fqdn"),
        "adapters": q("SELECT * FROM vo_adapter_x ORDER BY source_id, NOT problem, NOT stale, adapter_type, name"),
        "nodes": q("SELECT * FROM vo_component_node ORDER BY source_id, component, node"),
        "services": q("SELECT * FROM vo_mgmt_service ORDER BY source_id, nullif(instance, '') NULLS FIRST, service"),
        "releases": q("SELECT * FROM vo_release ORDER BY source_id"),
        "certificates": q("SELECT * FROM vo_certificate ORDER BY source_id, days NULLS LAST, appliance_fqdn"),
        "authorities": q("SELECT * FROM vo_ca ORDER BY source_id, type"),
        "passwords": q("SELECT * FROM vo_password ORDER BY source_id, days NULLS LAST, appliance_fqdn, \"user\""),
        "policies": q("SELECT * FROM vo_pw_policy ORDER BY source_id, policy"),
        "compliance": q("SELECT * FROM vo_pw_compliance ORDER BY source_id, level, component_group"),
        "policy_components": q("SELECT * FROM vo_pw_component ORDER BY source_id, component, resource"),
        "inventory": q("SELECT * FROM vo_inventory ORDER BY source_id, resource_kind, name"),
        "health": q("SELECT * FROM vo_health ORDER BY source_id, kind, name"),
        "checks": checks,
        "summary": summary(cur, checks),
    }


def summary(cur: Cur, checks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    r = _rows(cur, f"""SELECT
        (SELECT count(*) FROM vo_instance) AS instances,
        (SELECT count(*) FROM vo_domain) AS domains,
        (SELECT count(*) FROM vo_domain_x WHERE configured) AS domains_configured,
        (SELECT count(*) FROM vo_domain_x WHERE configured AND vc_source IS NOT NULL) AS domains_linked,
        (SELECT count(*) FROM vo_domain_x WHERE type = 'Management') AS mgmt_domains,
        (SELECT count(*) FROM vo_domain_x WHERE type = 'Workload') AS workload_domains,
        (SELECT count(*) FROM vo_component_x WHERE role <> 'host') AS components,
        (SELECT count(*) FROM vo_component_x WHERE behind AND role <> 'host') AS components_behind,
        (SELECT count(*) FROM vo_component_x WHERE state = 'bad' AND role <> 'host') AS components_not_running,
        (SELECT count(*) FROM vo_component_x WHERE role = 'host') AS hosts,
        (SELECT count(*) FROM vo_component_x WHERE role = 'host' AND behind) AS hosts_behind,
        (SELECT count(*) FROM vo_adapter) AS adapters,
        (SELECT count(*) FROM vo_adapter_x WHERE problem) AS adapter_problems,
        (SELECT count(*) FROM vo_fleet WHERE fleet_errors IS NOT NULL) AS fleet_errors,
        (SELECT count(*) FROM vo_fleet WHERE release_rows = 0) AS no_release_list,
        -- a VEAT Collector 1.10.1+ export imported by VEAT 1.12.0, which dropped the columns it did not know yet
        (SELECT count(*) FROM vo_site s JOIN vo_meta m ON m.source_id = s.source_id
         WHERE {vnum('m.collector_version')}[1:3] >= [1, 10, 1] AND s.adapters IS NULL AND s.esx_hosts IS NULL
           AND s.integrations IS NULL) AS stale_import,
        (SELECT count(*) FROM vo_mgmt_service) AS services,
        (SELECT count(*) FROM vo_certificate) AS certificates,
        (SELECT count(*) FROM vo_certificate WHERE days < 0) AS certs_expired,
        (SELECT count(*) FROM vo_certificate c JOIN vo_fleet f USING (source_id) WHERE c.days BETWEEN 0 AND f.cert_warn_days) AS certs_expiring,
        (SELECT count(*) FROM vo_password) AS passwords,
        (SELECT count(*) FROM vo_password WHERE expiry_state = 'Expired' OR upper(status) = 'EXPIRED') AS pw_expired,
        (SELECT count(*) FROM vo_password WHERE expiry_state = 'Expiring' AND upper(coalesce(status, '')) <> 'EXPIRED') AS pw_expiring,
        (SELECT sum(clusters) FROM vo_domain_x WHERE configured) AS clusters,
        (SELECT sum(hosts_vc) FROM vo_domain_x WHERE configured) AS hosts_vc,
        (SELECT sum(esx_ops) FROM vo_domain_x) AS esx_ops,
        (SELECT sum(clusters_ops) FROM vo_domain_x WHERE configured) AS clusters_ops""")[0]
    if checks is not None:
        r["findings"] = len(checks)
        r["findings_high"] = sum(1 for c in checks if c["severity"] in ("critical", "high"))
    return r


# ---------------------------------------------------------------- fleet topology

TONE = {"bad": "crit", "warn": "warn", "ok": None, "off": "neutral"}


def short_version(v: str | None, parts: int = 4) -> str:
    """'9.1.1.0.25714478' -> '9.1.1.0'."""
    m = re.match(r"\d+(\.\d+)*", v or "")
    return ".".join(m.group(0).split(".")[:parts]) if m else (v or "")


def _comp_node(c: dict[str, Any], col: int, parent: str, sid: int, nid: str) -> dict[str, Any]:
    badges = []
    if c["behind"]:
        badges.append(f"behind · {short_version(c['bom_version'] or c['target_release'])}")
    if c["from_fleet_lcm"] and (c["status"] or "Running") != "Running":
        badges.append(c["status"])
    if c["import_status"] == "IMPORT_FAILED":
        badges.append("import failed")
    if (c["health"] or "").upper() in ("RED", "ORANGE", "YELLOW"):
        badges.append(f"health {c['health'].lower()}")
    sub = " · ".join(x for x in (short_version(c["version"]), c["deployment"] or (c["fqdn"] if c["role"] == "appliance" else None)) if x)
    return {"id": nid, "col": col, "kind": "component", "label": c["component"], "sub": sub, "badges": badges,
            "tone": TONE[c["state"]], "parents": [parent], "detail": c}


def _n(n: int | None, word: str) -> str:
    """'1 host', '3 hosts'."""
    return f"{n or 0} {word}{'' if n == 1 else 's'}"


def _component_id(c: dict[str, Any], sid: int, i: int) -> str:
    return f"c{sid}-{c['component_id'] or (c['component'] or '') + '@' + (c['fqdn'] or str(i))}"


def topology(cur: Cur) -> dict[str, Any]:
    """The fleet as a graph in columns: VCF Operations fleet -> VCF instances -> domains -> clusters -> hosts.
    Fleet and instance components (with the instance's SDDC Manager) hang off the fleet and the instances and show
    when those are expanded. Clusters and hosts come from the domain's vCenter export when the project has it, else
    from the ESX hosts VCF Operations reports (VEAT Collector 1.10.1); hosts show when their cluster is expanded."""
    nodes: list[dict[str, Any]] = []
    links: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(n: dict[str, Any]) -> None:
        if n["id"] not in seen:
            seen.add(n["id"])
            nodes.append(n)

    for f in _rows(cur, "SELECT * FROM vo_fleet ORDER BY source_id"):
        sid = f["source_id"]
        fid = f"f{sid}"
        comps = _rows(cur, """SELECT * FROM vo_component_x WHERE source_id = ? AND role <> 'host'
                              ORDER BY role DESC, component, fqdn""", [sid])
        fcomps = [c for c in comps if not c["instance"]]
        upgrade = (f["available_targets"] or "").strip()
        bad = f["fleet_up"] is False or (f["node_status"] or "ONLINE") != "ONLINE"
        add({"id": fid, "col": 0, "kind": "fleet", "label": f["ops_server"],
             "sub": f"VCF Operations {short_version(f['version']) or '?'}" + (f" · Fleet Lifecycle {short_version(f['fleet_version'])}" if f["fleet_version"] else ""),
             "badges": [f"{len(fcomps)} components"] + ([f"{sum(1 for c in fcomps if c['behind'])} behind"] if any(c["behind"] for c in fcomps) else [])
             + ([f"upgrade to {upgrade}"] if upgrade else []) + (["Fleet Lifecycle down"] if f["fleet_up"] is False else [])
             + (["Fleet Lifecycle errors"] if f["fleet_errors"] and f["fleet_up"] is not False else []),
             "tone": "crit" if bad else ("warn" if f["fleet_errors"] or any(c["state"] != "ok" for c in fcomps) else None),
             "expandable": bool(fcomps), "detail": {**f, "kind": "fleet"}})
        for i, c in enumerate(comps):
            if not c["instance"]:
                nid = _component_id(c, sid, i)
                add(_comp_node(c, 1, fid, sid, nid))
                links.append((fid, nid))
        for inst in _rows(cur, "SELECT * FROM vo_instance_x WHERE source_id = ? ORDER BY NOT coalesce(is_primary, false), instance", [sid]):
            iid = f"i{sid}-{inst['instance']}"
            # the instance's own components; a domain's vCenter, NSX Manager and vSAN are shown on the domain
            icomps = [(i, c) for i, c in enumerate(comps) if c["instance"] == inst["instance"] and not (c["role"] == "appliance" and c["domain"])]
            lc_bad = (inst["status"] or "HEALTHY").upper() != "HEALTHY"
            health = (inst["health"] or "").upper()
            st = ("bad" if lc_bad or health == "RED"
                  else "warn" if inst["backup_on"] is False or health in ("ORANGE", "YELLOW") or inst["adapter_problems"]
                  or any(c["state"] != "ok" for _, c in icomps) else "ok")
            badges = [f"{len(icomps)} components"] if icomps else []
            if inst["components_behind"]:
                badges.append(f"{inst['components_behind']} behind")
            if inst["backup_on"] is False:
                badges.append("no full backup")
            if lc_bad:
                badges.append(inst["status"])
            if health in ("RED", "ORANGE", "YELLOW"):
                badges.append(f"health {health.lower()}")
            if inst["adapter_problems"]:
                badges.append(f"{inst['adapter_problems']} adapter problem{'s' if inst['adapter_problems'] != 1 else ''}")
            add({"id": iid, "col": 1, "kind": "instance", "label": inst["instance"],
                 "sub": f"VCF {short_version(inst['release'], 3) or '?'}" + (" · primary" if inst["is_primary"] else "") + f" · {inst['domains'] or 0} domains",
                 "badges": badges, "tone": TONE[st], "expandable": bool(icomps), "detail": {**inst, "kind": "instance"}})
            links.append((fid, iid))
            for i, c in icomps:
                nid = _component_id(c, sid, i)
                add(_comp_node(c, 2, iid, sid, nid))
                links.append((iid, nid))
            for d in _rows(cur, "SELECT * FROM vo_domain_x WHERE source_id = ? AND instance = ? ORDER BY type, label", [sid, inst["instance"]]):
                did = f"d{sid}-{d['domain_id'] or d['label']}"
                bad_n = (d["certs_bad"] or 0) + (d["pw_bad"] or 0)
                apps = [c for c in comps if c["instance"] == inst["instance"] and c["role"] == "appliance" and c["domain"] == d["domain"] and d["domain"]]
                h = (d["health"] or "").upper()
                st = ("off" if not d["configured"] else "bad" if h in ("RED", "ORANGE") or any(c["state"] == "bad" for c in apps)
                      else "warn" if bad_n or h == "YELLOW" or d["hosts_attention"] or any(c["state"] != "ok" for c in apps) else "ok")
                linked = d["vc_source"] is not None and d["configured"]
                ops_hosts = (not linked) and d["configured"] and bool(d["esx_ops"])
                badges = []
                if not d["configured"]:
                    badges.append((d["state"] or "").lower())
                elif linked:
                    badges += [_n(d["clusters"], "cluster"), _n(d["hosts_vc"], "host")]
                elif ops_hosts:
                    badges += [_n(d["clusters_ops"], "cluster"), _n(d["esx_ops"], "host"), "no vCenter export"]
                else:
                    badges.append("no vCenter export")
                if bad_n:
                    badges.append(f"{bad_n} expiring")
                vers = [x for x in (f"vCenter {short_version(d['vcenter_version'])}" if d["vcenter_version"] else None,
                                    f"NSX {short_version(d['nsx_version'])}" if d["nsx_version"] else None) if x]
                add({"id": did, "col": 2, "kind": f"domain_{(d['type'] or 'workload').lower()}", "label": d["label"],
                     "sub": " · ".join(x for x in (f"{d['type']} domain" if d["type"] else None, *(vers or [d["vcenter"]])) if x),
                     "badges": badges, "tone": TONE[st], "detail": {**d, "kind": "domain", "appliances": apps}})
                links.append((iid, did))
                if linked:
                    _vcenter_clusters(cur, d, did, add, links)
                elif ops_hosts:
                    _ops_clusters(cur, sid, d, did, add, links)
    return {"columns": ["Fleet", "VCF instances & fleet components", "Domains & instance components", "Clusters", "Hosts"], "nodes": nodes,
            "links": [{"from": a, "to": b} for a, b in dict.fromkeys(links)],
            "counts": {k: sum(1 for n in nodes if n["kind"].startswith(k)) for k in ("fleet", "instance", "domain", "component", "cluster", "host")}}


def _vcenter_clusters(cur: Cur, d: dict[str, Any], did: str, add, links: list[tuple[str, str]]) -> None:
    """Clusters and hosts of a domain from its vCenter export."""
    for cl in _rows(cur, """SELECT c.source_id, c.vcenter, c.datacenter, c.cluster, c.hosts, c.vms_on, c.cores, c.memory_gib,
                                   c.esx_versions, r.verdict
                            FROM cluster_x c LEFT JOIN cluster_readiness r ON r.source_id = c.source_id AND r.cluster = c.cluster
                            WHERE c.source_id = ? AND NOT c.standalone ORDER BY c.datacenter, c.cluster""", [d["vc_source"]]):
        clid = f"k{d['vc_source']}-{cl['cluster']}"
        links.append((did, clid))
        vers = cl["esx_versions"]
        vtxt = ", ".join(sorted({m.group(0) for m in re.finditer(r"\d+\.\d+\.\d+", str(vers))})) if vers else ""
        add({"id": clid, "col": 3, "kind": "cluster", "label": cl["cluster"],
             "sub": " · ".join(x for x in (cl["datacenter"], f"ESX {vtxt}" if vtxt else None) if x),
             "badges": [_n(cl["hosts"], "host"), f"{cl['vms_on']} VMs on"] + ([f"9.1 {cl['verdict']}"] if cl["verdict"] and cl["verdict"] != "ready" else []),
             "tone": {"blocked": "crit", "remediate": "warn"}.get(cl["verdict"] or ""), "expandable": bool(cl["hosts"]),
             "detail": {**cl, "kind": "cluster"}})
        for h in _rows(cur, """SELECT source_id, host, cluster, esx_version, num_cores, memory_mib, vms, maintenance_mode, model
                               FROM host_x WHERE source_id = ? AND cluster = ? ORDER BY host""", [d["vc_source"], cl["cluster"]]):
            hid = f"h{d['vc_source']}-{h['host']}"
            ver = re.search(r"\d+\.\d+\.\d+", h["esx_version"] or "")
            add({"id": hid, "col": 4, "kind": "host", "label": h["host"],
                 "sub": " · ".join(x for x in (f"ESX {ver.group(0)}" if ver else None, f"{h['vms'] or 0} VMs") if x),
                 "tone": "warn" if h["maintenance_mode"] else None, "parents": [clid], "detail": {**h, "kind": "host"}})
            links.append((clid, hid))


def _ops_clusters(cur: Cur, sid: int, d: dict[str, Any], did: str, add, links: list[tuple[str, str]]) -> None:
    """Clusters and hosts of a domain from the ESX hosts VCF Operations reports (no vCenter export in the project)."""
    hosts = _rows(cur, """SELECT component, fqdn, cluster, version, health, status, state, behind, bom_version, target_release, instance, domain
                          FROM vo_component_x WHERE source_id = ? AND role = 'host' AND domain IS NOT DISTINCT FROM ?
                          ORDER BY cluster NULLS LAST, fqdn""", [sid, d["domain"]])
    by: dict[str, list[dict[str, Any]]] = {}
    for h in hosts:
        by.setdefault(h["cluster"] or "Standalone hosts", []).append(h)
    for name, hs in by.items():
        clid = f"q{sid}-{d['domain_id'] or d['label']}-{name}"
        links.append((did, clid))
        vers = sorted({short_version(h["version"]) for h in hs if h["version"]})
        behind = sum(1 for h in hs if h["behind"])
        tone = "crit" if any(h["state"] == "bad" for h in hs) else "warn" if any(h["state"] != "ok" for h in hs) else None
        add({"id": clid, "col": 3, "kind": "cluster", "label": name,
             "sub": " · ".join(x for x in (f"ESX {', '.join(vers)}" if vers else None, "from VCF Operations") if x),
             "badges": [_n(len(hs), "host")] + ([f"{behind} behind"] if behind else []),
             "tone": tone, "expandable": True,
             "detail": {"kind": "cluster", "cluster": name, "domain": d["label"], "hosts": len(hs), "esx_versions": ", ".join(vers),
                        "hosts_behind": behind, "source": "VCF Operations"}})
        for h in hs:
            hid = f"p{sid}-{h['fqdn']}"
            status = h["status"] or ""
            conn = status.split(",")[0].strip()
            badges = []
            if conn and conn.lower() != "connected":
                badges.append(conn)
            if "inmaintenance" in status.lower():
                badges.append("maintenance mode")
            if (h["health"] or "").upper() in ("RED", "ORANGE"):
                badges.append(f"health {h['health'].lower()}")
            if h["behind"]:
                badges.append(f"behind · {short_version(h['bom_version'] or h['target_release'])}")
            add({"id": hid, "col": 4, "kind": "host", "label": h["fqdn"],
                 "sub": " · ".join(x for x in (f"ESX {short_version(h['version'])}" if h["version"] else None, conn or None) if x),
                 "badges": badges, "tone": TONE[h["state"]], "parents": [clid], "detail": {**h, "kind": "host"}})
            links.append((clid, hid))
