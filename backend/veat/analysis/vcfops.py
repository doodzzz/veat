"""VCF Operations exports (VEAT Collector 1.10+, ``collect --source vcfops``; the vo_* tables).

A VCF Operations export describes a VCF 9 fleet: VCF Operations and Fleet Lifecycle, the VCF instances with their
management and workload domains, the deployed fleet and instance components with their versions, the management
services, and every fleet-managed certificate and password account with its expiry.

What VEAT adds:

* **The vCenter link.** Each domain names its vCenter; when that vCenter's export is in the project (same name,
  else the same short name), the domain gets its clusters, hosts and VMs, so the fleet topology reaches down to the
  hosts and the convergence page knows which vCenters already belong to a VCF instance.
* **Versions.** Every component is compared with the bill of materials of the project's target VCF release, taken
  from Fleet Lifecycle's own release list (vcfopsReleaseVersion), else with the release number itself (VCF 9
  components share the release's version).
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


def build(cur: Cur, release: str) -> None:
    """Derived tables. ``release`` is the project's target VCF release ('9.1.2')."""
    target = release_parts(release)
    tlist = "[" + ", ".join(str(x) for x in target) + "]"
    tpat = ".".join(str(x) for x in target)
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
               s.fleet_up, s.fleet_address, s.roles, m.created AS exported_at, m.collector_version,
               coalesce(m.cert_warn_days, 30) AS cert_warn_days, coalesce(m.password_warn_days, 14) AS password_warn_days,
               coalesce(m.anonymized, false) AS anonymized
        FROM vo_site s LEFT JOIN vo_meta m ON m.source_id = s.source_id;

        -- the target release's bill of materials, by component type (Fleet Lifecycle's own release list)
        CREATE OR REPLACE TABLE vo_bom AS
        SELECT source_id, type, max(release) AS release,
               max(trim(string_split(versions, ',')[1])) AS version
        FROM vo_release
        WHERE {vnum('release')}[1:{len(target)}] = {tlist}
        GROUP BY 1, 2;

        CREATE OR REPLACE TABLE vo_component_x AS
        SELECT c.*, coalesce(nullif(c.instance, ''), 'Fleet') AS owner,
               b.version AS bom_version, coalesce(b.release, '{tpat}') AS target_release,
               CASE WHEN nullif(c.version, '') IS NULL THEN NULL
                    WHEN b.version IS NOT NULL THEN {vnum('c.version')}[1:4] < {vnum('b.version')}[1:4]
                    ELSE {vnum('c.version')}[1:{len(target)}] < {tlist} END AS behind,
               CASE WHEN nullif(c.version, '') IS NULL THEN NULL
                    WHEN b.version IS NOT NULL THEN {vnum('c.version')}[1:4] > {vnum('b.version')}[1:4]
                    ELSE {vnum('c.version')}[1:{len(target)}] > {tlist} END AS ahead
        FROM vo_component c LEFT JOIN vo_bom b ON b.source_id = c.source_id AND b.type = c.type;

        CREATE OR REPLACE TABLE vo_esx AS
        SELECT DISTINCT source_id, instance, domain, lower(appliance_fqdn) AS host FROM vo_certificate
        WHERE upper(appliance) LIKE 'ESX%' AND nullif(domain, '') IS NOT NULL
        UNION SELECT DISTINCT source_id, instance, domain, lower(appliance_fqdn) FROM vo_password
        WHERE upper(appliance) LIKE 'ESX%' AND nullif(domain, '') IS NOT NULL;

        CREATE OR REPLACE TABLE vo_domain_x AS
        WITH c AS (SELECT source_id, count(*) FILTER (WHERE NOT standalone) AS clusters FROM cluster_x GROUP BY 1),
        h AS (SELECT source_id, count(*) AS hosts, list(DISTINCT esx_version ORDER BY esx_version) AS esx_versions FROM host_x GROUP BY 1),
        v AS (SELECT source_id, count(*) FILTER (WHERE NOT template) AS vms, count(*) FILTER (WHERE is_on AND NOT template) AS vms_on
              FROM vm_x GROUP BY 1),
        e AS (SELECT source_id, domain, count(*) AS esx FROM vo_esx GROUP BY 1, 2)
        SELECT d.*, coalesce(nullif(d.domain, ''), d.vcenter, d.domain_id) AS label,
               m.vc_source, m.matched_by, s.vcenter AS vc_export, x.vc_version AS vc_export_version,
               coalesce(c.clusters, 0) AS clusters, coalesce(h.hosts, 0) AS hosts_vc, h.esx_versions,
               coalesce(v.vms, 0) AS vms, coalesce(v.vms_on, 0) AS vms_on, coalesce(e.esx, 0) AS esx_ops,
               d.state = 'Configured' AS configured
        FROM vo_domain d
        LEFT JOIN vo_vc_map m ON m.ops_source = d.source_id AND m.vc = lower(d.vcenter)
        LEFT JOIN source s ON s.id = m.vc_source
        LEFT JOIN src_x x ON x.source_id = m.vc_source
        LEFT JOIN c ON c.source_id = m.vc_source LEFT JOIN h ON h.source_id = m.vc_source LEFT JOIN v ON v.source_id = m.vc_source
        LEFT JOIN e ON e.source_id = d.source_id AND e.domain = d.domain;

        CREATE OR REPLACE TABLE vo_instance_x AS
        WITH lcm AS (SELECT source_id, instance, max(version) AS version FROM vo_component
                     WHERE type = 'VCF_SDDC_LCM' AND nullif(instance, '') IS NOT NULL GROUP BY 1, 2),
        cmp AS (SELECT source_id, instance, count(*) AS components, count(*) FILTER (WHERE behind) AS behind,
                       count(*) FILTER (WHERE coalesce(status, 'Running') <> 'Running') AS not_running,
                       min(version) AS min_version
                FROM vo_component_x WHERE nullif(instance, '') IS NOT NULL GROUP BY 1, 2),
        dm AS (SELECT source_id, instance, count(*) AS domains, count(*) FILTER (WHERE configured) AS configured,
                      count(*) FILTER (WHERE configured AND vc_source IS NOT NULL) AS linked,
                      sum(clusters) FILTER (WHERE configured) AS clusters, sum(hosts_vc) FILTER (WHERE configured) AS hosts_vc,
                      sum(esx_ops) AS esx_ops, sum(vms) FILTER (WHERE configured) AS vms,
                      max(domain) FILTER (WHERE type = 'Management') AS mgmt_domain
               FROM vo_domain_x GROUP BY 1, 2)
        SELECT i.*, coalesce(regexp_extract(lcm.version, '^[0-9]+\\.[0-9]+\\.[0-9]+(\\.[0-9]+)?'), regexp_extract(cmp.min_version, '^[0-9]+\\.[0-9]+\\.[0-9]+(\\.[0-9]+)?')) AS release,
               coalesce(cmp.components, 0) AS components, coalesce(cmp.behind, 0) AS components_behind,
               coalesce(cmp.not_running, 0) AS components_not_running,
               coalesce(dm.configured, 0) AS domains_configured, coalesce(dm.linked, 0) AS domains_linked,
               coalesce(dm.clusters, 0) AS clusters, coalesce(dm.hosts_vc, 0) AS hosts_vc, coalesce(dm.esx_ops, 0) AS esx_ops,
               coalesce(dm.vms, 0) AS vms, dm.mgmt_domain, m.vc_source AS mgmt_vc_source,
               CASE WHEN i.full_backup = 'Off' THEN false WHEN nullif(i.full_backup, '') IS NULL THEN NULL ELSE true END AS backup_on,
               date_diff('hour', i.last_collected, f.exported_at) AS hours_since_collect
        FROM vo_instance i
        LEFT JOIN lcm ON lcm.source_id = i.source_id AND lcm.instance = i.instance
        LEFT JOIN cmp ON cmp.source_id = i.source_id AND cmp.instance = i.instance
        LEFT JOIN dm ON dm.source_id = i.source_id AND dm.instance = i.instance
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
        "components": q("SELECT * FROM vo_component_x ORDER BY source_id, nullif(instance, '') NULLS FIRST, component"),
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
    r = _rows(cur, """SELECT
        (SELECT count(*) FROM vo_instance) AS instances,
        (SELECT count(*) FROM vo_domain) AS domains,
        (SELECT count(*) FROM vo_domain_x WHERE configured) AS domains_configured,
        (SELECT count(*) FROM vo_domain_x WHERE configured AND vc_source IS NOT NULL) AS domains_linked,
        (SELECT count(*) FROM vo_domain_x WHERE type = 'Management') AS mgmt_domains,
        (SELECT count(*) FROM vo_domain_x WHERE type = 'Workload') AS workload_domains,
        (SELECT count(*) FROM vo_component) AS components,
        (SELECT count(*) FROM vo_component_x WHERE behind) AS components_behind,
        (SELECT count(*) FROM vo_component WHERE coalesce(status, 'Running') <> 'Running') AS components_not_running,
        (SELECT count(*) FROM vo_mgmt_service) AS services,
        (SELECT count(*) FROM vo_certificate) AS certificates,
        (SELECT count(*) FROM vo_certificate WHERE days < 0) AS certs_expired,
        (SELECT count(*) FROM vo_certificate c JOIN vo_fleet f USING (source_id) WHERE c.days BETWEEN 0 AND f.cert_warn_days) AS certs_expiring,
        (SELECT count(*) FROM vo_password) AS passwords,
        (SELECT count(*) FROM vo_password WHERE expiry_state = 'Expired' OR upper(status) = 'EXPIRED') AS pw_expired,
        (SELECT count(*) FROM vo_password WHERE expiry_state = 'Expiring' AND upper(coalesce(status, '')) <> 'EXPIRED') AS pw_expiring,
        (SELECT sum(clusters) FROM vo_domain_x WHERE configured) AS clusters,
        (SELECT sum(hosts_vc) FROM vo_domain_x WHERE configured) AS hosts_vc,
        (SELECT sum(esx_ops) FROM vo_domain_x) AS esx_ops""")[0]
    if checks is not None:
        r["findings"] = len(checks)
        r["findings_high"] = sum(1 for c in checks if c["severity"] in ("critical", "high"))
    return r


# ---------------------------------------------------------------- fleet topology

TONE = {"bad": "crit", "warn": "warn", "ok": None, "off": "neutral"}


def _comp_state(c: dict[str, Any]) -> str:
    if (c["status"] or "Running") != "Running" or c["import_status"] == "IMPORT_FAILED":
        return "bad"
    return "ok"


def short_version(v: str | None, parts: int = 4) -> str:
    """'9.1.1.0.25714478' -> '9.1.1.0'."""
    m = re.match(r"\d+(\.\d+)*", v or "")
    return ".".join(m.group(0).split(".")[:parts]) if m else (v or "")


def _comp_node(c: dict[str, Any], col: int, parent: str, sid: int) -> dict[str, Any]:
    badges = []
    if c["behind"]:
        badges.append(f"behind · {short_version(c['bom_version'] or c['target_release'])}")
    if (c["status"] or "Running") != "Running":
        badges.append(c["status"])
    if c["import_status"] == "IMPORT_FAILED":
        badges.append("import failed")
    return {"id": f"c{sid}-{c['component_id']}", "col": col, "kind": "component", "label": c["component"],
            "sub": " · ".join(x for x in (short_version(c["version"]), c["deployment"]) if x), "badges": badges,
            "tone": TONE[_comp_state(c)], "parents": [parent], "detail": c}


def topology(cur: Cur) -> dict[str, Any]:
    """The fleet as a graph in columns: VCF Operations fleet -> VCF instances -> domains -> clusters -> hosts.
    Fleet and instance components hang off the fleet and the instances and show when those are expanded; clusters
    and hosts come from the vCenter exports of the domains (hosts show when their cluster is expanded)."""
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
        fcomps = _rows(cur, "SELECT * FROM vo_component_x WHERE source_id = ? AND nullif(instance, '') IS NULL ORDER BY component", [sid])
        upgrade = (f["available_targets"] or "").strip()
        bad = f["fleet_up"] is False or (f["node_status"] or "ONLINE") != "ONLINE"
        add({"id": fid, "col": 0, "kind": "fleet", "label": f["ops_server"],
             "sub": f"VCF Operations {f['version'] or '?'}" + (f" · Fleet Lifecycle {f['fleet_version']}" if f["fleet_version"] else ""),
             "badges": [f"{len(fcomps)} components"] + ([f"{sum(1 for c in fcomps if c['behind'])} behind"] if any(c["behind"] for c in fcomps) else [])
             + ([f"upgrade to {upgrade}"] if upgrade else []) + (["Fleet Lifecycle down"] if f["fleet_up"] is False else []),
             "tone": "crit" if bad else ("warn" if any(_comp_state(c) != "ok" for c in fcomps) else None),
             "expandable": bool(fcomps), "detail": {**f, "kind": "fleet"}})
        for c in fcomps:
            add(_comp_node(c, 1, fid, sid))
            links.append((fid, f"c{sid}-{c['component_id']}"))
        for i in _rows(cur, "SELECT * FROM vo_instance_x WHERE source_id = ? ORDER BY NOT coalesce(is_primary, false), instance", [sid]):
            iid = f"i{sid}-{i['instance']}"
            icomps = _rows(cur, "SELECT * FROM vo_component_x WHERE source_id = ? AND instance = ? ORDER BY component", [sid, i["instance"]])
            st = ("bad" if (i["status"] or "HEALTHY") != "HEALTHY"
                  else "warn" if i["backup_on"] is False or any(_comp_state(c) == "bad" for c in icomps) else "ok")
            badges = [f"{len(icomps)} components"] if icomps else []
            if i["components_behind"]:
                badges.append(f"{i['components_behind']} behind")
            if i["backup_on"] is False:
                badges.append("no full backup")
            if (i["status"] or "HEALTHY") != "HEALTHY":
                badges.append(i["status"])
            add({"id": iid, "col": 1, "kind": "instance", "label": i["instance"],
                 "sub": f"VCF {short_version(i['release'], 3) or '?'}" + (" · primary" if i["is_primary"] else "") + f" · {i['domains']} domains",
                 "badges": badges, "tone": TONE[st], "expandable": bool(icomps), "detail": {**i, "kind": "instance"}})
            links.append((fid, iid))
            for c in icomps:
                add(_comp_node(c, 2, iid, sid))
                links.append((iid, f"c{sid}-{c['component_id']}"))
            for d in _rows(cur, "SELECT * FROM vo_domain_x WHERE source_id = ? AND instance = ? ORDER BY type, label", [sid, i["instance"]]):
                did = f"d{sid}-{d['domain_id']}"
                bad_n = (d["certs_bad"] or 0) + (d["pw_bad"] or 0)
                st = ("off" if not d["configured"] else "bad" if (d["health"] or "") in ("RED", "ORANGE")
                      else "warn" if bad_n or (d["health"] or "") == "YELLOW" else "ok")
                badges = []
                if not d["configured"]:
                    badges.append((d["state"] or "").lower())
                elif d["vc_source"] is None:
                    badges.append("no vCenter export")
                else:
                    badges += [f"{d['clusters']} clusters", f"{d['hosts_vc']} hosts"]
                if bad_n:
                    badges.append(f"{bad_n} expiring")
                add({"id": did, "col": 2, "kind": f"domain_{(d['type'] or 'workload').lower()}", "label": d["label"],
                     "sub": " · ".join(x for x in (f"{d['type']} domain" if d["type"] else None, d["vcenter"]) if x),
                     "badges": badges, "tone": TONE[st], "detail": {**d, "kind": "domain"}})
                links.append((iid, did))
                if d["vc_source"] is None or not d["configured"]:
                    continue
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
                         "badges": [f"{cl['hosts']} hosts", f"{cl['vms_on']} VMs on"] + ([f"9.1 {cl['verdict']}"] if cl["verdict"] and cl["verdict"] != "ready" else []),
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
    return {"columns": ["Fleet", "VCF instances & fleet components", "Domains & instance components", "Clusters", "Hosts"], "nodes": nodes,
            "links": [{"from": a, "to": b} for a, b in dict.fromkeys(links)],
            "counts": {k: sum(1 for n in nodes if n["kind"].startswith(k)) for k in ("fleet", "instance", "domain", "component", "cluster", "host")}}
