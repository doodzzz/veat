"""Analysis run: reference data -> derived tables -> rules -> findings."""

from __future__ import annotations

import logging
import time
from typing import Any

import duckdb

from ..rvtools.importer import ensure_schema
from . import clouddir, derive, hcl, hclmatch, network, readiness, refdata, roles, rules, supervisor, vcd, vcfops
from . import settings as settings_mod

log = logging.getLogger("veat.analysis")

# Bump when derived tables or rules change shape, so stored projects are re-analysed on open.
ENGINE_VERSION = 11

_FINDING_DDL = """
CREATE OR REPLACE TABLE finding (
    rule_id VARCHAR, source_id INTEGER, object_type VARCHAR, object VARCHAR, datacenter VARCHAR,
    cluster VARCHAR, host VARCHAR, detail VARCHAR, value DOUBLE, severity VARCHAR
);
CREATE OR REPLACE TABLE rule (
    id VARCHAR, title VARCHAR, category VARCHAR, severity VARCHAR, description VARCHAR,
    recommendation VARCHAR, readiness VARCHAR, reference VARCHAR, tracks VARCHAR[], ms DOUBLE, error VARCHAR
);
CREATE TABLE IF NOT EXISTS checklist_state (item_id VARCHAR PRIMARY KEY, status VARCHAR, note VARCHAR);
"""

# One denormalised view carries everything the findings grid, exports and summaries need.
_FINDING_VIEW = """
CREATE OR REPLACE VIEW finding_v AS
SELECT f.rule_id, r.title, r.category, coalesce(f.severity, r.severity) AS severity, r.readiness, r.tracks,
       f.object_type, f.object, f.datacenter, f.cluster, f.host, f.detail, f.value, f.source_id, s.vcenter,
       CASE coalesce(f.severity, r.severity) WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2
            WHEN 'low' THEN 3 ELSE 4 END AS severity_rank,
       CASE r.readiness WHEN 'blocker' THEN 0 WHEN 'remediate' THEN 1 WHEN 'review' THEN 2 ELSE 3 END AS readiness_rank
FROM finding f JOIN rule r ON r.id = f.rule_id LEFT JOIN source s ON s.id = f.source_id
"""


def analyze(cur: duckdb.DuckDBPyConnection, stored_settings: dict[str, Any] | None) -> dict[str, Any]:
    """Rebuild every derived table and finding for the project open on ``cur``."""
    started = time.perf_counter()
    s = settings_mod.resolve(stored_settings)
    ensure_schema(cur)
    refdata.register(cur, s["target_version"])
    derive.build(cur, int(s["ha_failures"]))
    network.build(cur)
    vcd.build(cur)
    clouddir.build(cur)
    supervisor.build(cur)
    vcfops.build(cur, s["vcf_release"])
    hcl_info = hclmatch.build(cur, s["target_version"], hcl.release_key(s["vcf_release"]) or "9.1")
    cur.execute(_FINDING_DDL)
    roles.ensure(cur)

    catalogue = rules.build(s)
    for rule in catalogue:
        t0 = time.perf_counter()
        error = None
        try:
            cur.execute(f"INSERT INTO finding BY NAME SELECT '{rule.id}' AS rule_id, q.* FROM ({rule.sql}) q")
        except duckdb.Error as exc:  # a broken rule must never take the whole analysis down
            error = str(exc).splitlines()[0]
            log.error("rule %s failed: %s", rule.id, exc)
        cur.execute("INSERT INTO rule VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            rule.id, rule.title, rule.category, rule.severity, rule.description, rule.recommendation,
            rule.readiness, rule.reference, list(rule.tracks), round((time.perf_counter() - t0) * 1000, 2), error])
    cur.execute(_FINDING_VIEW)
    readiness.build(cur)
    stats = project_stats(cur)
    stats["analysis_seconds"] = round(time.perf_counter() - started, 3)
    stats["rules"] = len(catalogue)
    stats["refpack"] = refdata.load()["version"]
    stats["target_version"] = s["target_version"]
    stats["engine"] = ENGINE_VERSION
    stats["hcl"] = hcl.stamp()
    stats["hcl_loaded"] = hcl_info["loaded"]
    stats["analysed_at"] = round(time.time(), 3)        # identifies this run (core calculation snapshots)
    return stats


def project_stats(cur: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Headline numbers cached on the project record for the project list."""
    row = cur.execute("""
        SELECT (SELECT count(*) FROM source WHERE kind = 'vcenter'), (SELECT count(*) FROM vm_x WHERE NOT template),
               (SELECT count(*) FROM host_x), (SELECT count(*) FROM cluster_x WHERE NOT standalone),
               (SELECT count(*) FROM datastore_x),
               (SELECT count(*) FROM finding_v WHERE list_contains(tracks, 'health') AND severity IN ('critical', 'high')),
               (SELECT count(*) FROM finding_v WHERE readiness = 'blocker'),
               (SELECT count(*) FROM sv), (SELECT count(*) FROM nsx_vpc),
               (SELECT count(*) FROM host_gpu), (SELECT count(*) FROM vm_gpu),
               (SELECT count(*) FROM host_disk_x WHERE nvme),
               (SELECT count(*) FROM source WHERE kind = 'vcd'), (SELECT count(*) FROM cd_org_x), (SELECT count(*) FROM cd_vm),
               (SELECT count(*) FROM source WHERE kind = 'vcfops'), (SELECT count(*) FROM vo_instance), (SELECT count(*) FROM vo_domain)
    """).fetchone()
    keys = ("vcenters", "vms", "hosts", "clusters", "datastores", "high_findings", "vcf_blockers", "supervisors", "vpcs",
            "gpus", "vm_gpus", "nvme_devices", "vcd_sites", "vcd_orgs", "vcd_vms", "vcfops_sites", "vcf_instances", "vcf_domains")
    out = dict(zip(keys, row))
    # imported exports per source kind (vcenter, vcd, vcfops and the as-built sources of VEAT Collector 1.11+)
    out["kinds"] = dict(cur.execute("SELECT kind, count(*) FROM source GROUP BY kind ORDER BY kind").fetchall())
    out["sources"] = sum(out["kinds"].values())
    out["asbuilt_sources"] = sum(n for k, n in out["kinds"].items() if k not in ("vcenter", "vcd", "vcfops"))
    # vCenter exports with the configuration sheets (VEAT Collector 1.11+)
    out["config_vcenters"] = cur.execute("SELECT count(DISTINCT source_id) FROM cfg_host").fetchone()[0]
    return out


def is_analyzed(cur: duckdb.DuckDBPyConnection) -> bool:
    return bool(cur.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = 'cluster_x'").fetchone()[0])
