"""VCF 9.1 readiness roll-up: per-host and per-cluster verdicts from the vcf-track findings.

A finding lands on a cluster when it names that cluster directly, or indirectly
through an object the cluster depends on (its distributed switch, a datastore
mounted by its hosts, its vCenter, or a vSphere Supervisor running on it).
"""

from __future__ import annotations

import duckdb

_SQL = """
CREATE OR REPLACE TABLE readiness_hit AS
WITH f AS (SELECT * FROM finding_v WHERE readiness IS NOT NULL)
SELECT source_id, cluster, host, object_type, object, rule_id, readiness FROM f
WHERE cluster IS NOT NULL AND object_type NOT IN ('dvswitch', 'datastore', 'vcenter', 'supervisor')
UNION ALL
SELECT DISTINCT f.source_id, c.cluster, NULL, f.object_type, f.object, f.rule_id, f.readiness
FROM f JOIN sv_cluster c ON c.source_id = f.source_id AND c.supervisor = f.object WHERE f.object_type = 'supervisor'
UNION ALL
SELECT DISTINCT f.source_id, h.cluster, NULL, f.object_type, f.object, f.rule_id, f.readiness
FROM f JOIN dvs_host d ON d.source_id = f.source_id AND d.switch = f.object
JOIN host_x h ON h.source_id = d.source_id AND h.host = d.host WHERE f.object_type = 'dvswitch'
UNION ALL
SELECT DISTINCT f.source_id, h.cluster, NULL, f.object_type, f.object, f.rule_id, f.readiness
FROM f JOIN ds_host d ON d.source_id = f.source_id AND d.datastore = f.object
JOIN host_x h ON h.source_id = d.source_id AND h.host = d.host WHERE f.object_type = 'datastore'
UNION ALL
SELECT f.source_id, c.cluster, NULL, f.object_type, f.object, f.rule_id, f.readiness
FROM f JOIN cluster_x c ON c.source_id = f.source_id WHERE f.object_type = 'vcenter';

CREATE OR REPLACE TABLE host_readiness AS
SELECT h.source_id, h.host,
       count(r.rule_id) FILTER (WHERE r.readiness = 'blocker') AS blockers,
       count(r.rule_id) FILTER (WHERE r.readiness = 'remediate') AS remediations,
       count(r.rule_id) FILTER (WHERE r.readiness = 'review') AS reviews,
       CASE WHEN count(r.rule_id) FILTER (WHERE r.readiness = 'blocker') > 0 THEN 'blocked'
            WHEN count(r.rule_id) FILTER (WHERE r.readiness = 'remediate') > 0 THEN 'remediate'
            WHEN count(r.rule_id) FILTER (WHERE r.readiness = 'review') > 0 THEN 'review' ELSE 'ready' END AS verdict
FROM host_x h
LEFT JOIN readiness_hit r ON r.source_id = h.source_id AND r.host = h.host AND r.object_type = 'host'
GROUP BY h.source_id, h.host;

CREATE OR REPLACE TABLE cluster_readiness AS
WITH n AS (
    SELECT c.source_id, c.cluster,
           -- VM-level blockers stop that workload, not the cluster: they count as remediation here.
           count(r.rule_id) FILTER (WHERE r.readiness = 'blocker' AND r.object_type <> 'vm') AS blockers,
           count(r.rule_id) FILTER (WHERE r.readiness = 'blocker' AND r.object_type = 'vm') AS vm_blockers,
           count(r.rule_id) FILTER (WHERE r.readiness = 'remediate') AS remediations,
           count(r.rule_id) FILTER (WHERE r.readiness = 'review') AS reviews
    FROM cluster_x c
    LEFT JOIN readiness_hit r ON r.source_id = c.source_id AND r.cluster = c.cluster
    GROUP BY c.source_id, c.cluster)
SELECT *, CASE WHEN blockers > 0 THEN 'blocked' WHEN remediations + vm_blockers > 0 THEN 'remediate'
               WHEN reviews > 0 THEN 'review' ELSE 'ready' END AS verdict
FROM n;
"""


def build(cur: duckdb.DuckDBPyConnection) -> None:
    cur.execute(_SQL)
