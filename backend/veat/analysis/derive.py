"""Derived (enriched) tables built from the raw RVTools tables.

``vm_x``, ``host_x``, ``cluster_x`` and ``datastore_x`` (and the device tables ``host_nic_x``,
``host_hba_x``, ``host_gpu_x``, ``vm_gpu_x``, ``host_disk_x``) are what the rules, the capacity views and the inventory grids read. They are rebuilt on every analysis
run, entirely in SQL, so the cost is a handful of vectorised scans.
"""

from __future__ import annotations

import duckdb

STANDALONE = "(standalone)"

# Regex classification is done once per *distinct* string (a few dozen CPU models,
# OS names and drivers) and then joined by equality.
_CLASSIFY = """
CREATE OR REPLACE TABLE x_cpu AS
SELECT m.cpu_model, arg_min(r.id, r.prio) AS ref_id
FROM (SELECT DISTINCT cpu_model FROM host WHERE cpu_model IS NOT NULL) m
LEFT JOIN ref_cpu r ON regexp_matches(lower(m.cpu_model), r.pattern)
GROUP BY m.cpu_model;

CREATE OR REPLACE TABLE x_os AS
SELECT m.os, min(r.prio) AS ref_prio
FROM (SELECT DISTINCT coalesce(os_tools, os_config) AS os FROM vm) m
LEFT JOIN ref_guest r ON regexp_matches(lower(m.os), r.pattern)
WHERE m.os IS NOT NULL
GROUP BY m.os;

CREATE OR REPLACE TABLE x_driver AS
SELECT m.driver, min(r.prio) AS ref_prio
FROM (SELECT driver FROM host_nic UNION SELECT driver FROM host_hba) m
JOIN ref_driver r ON regexp_matches(lower(m.driver), r.pattern)
WHERE m.driver IS NOT NULL
GROUP BY m.driver;

CREATE OR REPLACE TABLE src_x AS
SELECT s.id AS source_id, s.vcenter,
       coalesce(try_strptime(s.exported_at, ['%Y/%m/%d %H:%M:%S', '%m/%d/%Y %H:%M:%S', '%Y-%m-%d %H:%M:%S',
                                              '%d/%m/%Y %H:%M:%S', '%m/%d/%Y %I:%M:%S %p']),
                s.imported_at) AS as_of,
       try_cast(regexp_extract(coalesce(v.version, ''), '^(\\d+)', 1) AS INTEGER) * 10000
         + coalesce(try_cast(regexp_extract(v.version, '^\\d+\\.(\\d+)', 1) AS INTEGER), 0) * 100
         + coalesce(try_cast(regexp_extract(v.version, '^\\d+\\.\\d+\\.(\\d+)', 1) AS INTEGER), 0) AS vc_num,
       v.version AS vc_version, v.build AS vc_build
FROM source s
LEFT JOIN (SELECT source_id, max(version) AS version, max(build) AS build FROM vsource GROUP BY 1) v
       ON v.source_id = s.id
WHERE coalesce(s.kind, 'vcenter') = 'vcenter';

CREATE OR REPLACE TABLE ds_host AS
SELECT d.source_id, d.name AS datastore, trim(h.host) AS host
FROM datastore d, unnest(string_split(d.hosts, ',')) AS h(host)
WHERE trim(h.host) <> '';

CREATE OR REPLACE TABLE dvs_host AS
SELECT d.source_id, d.switch, trim(h.host) AS host
FROM dvswitch d, unnest(string_split(d.host_members, ',')) AS h(host)
WHERE trim(h.host) <> '';
"""

_VM = f"""
CREATE OR REPLACE TABLE vm_x AS
WITH snap AS (
    SELECT s.source_id, coalesce(s.vm_id, s.vm) AS k, count(*) AS n, sum(s.size_total_mib) AS mib,
           max(date_diff('day', s.taken, x.as_of)) AS oldest_days
    FROM vm_snapshot s JOIN src_x x USING (source_id) GROUP BY 1, 2),
part AS (
    SELECT source_id, coalesce(vm_id, vm) AS k, min(free_pct) AS min_free_pct,
           sum(capacity_mib) AS guest_cap_mib, sum(consumed_mib) AS guest_used_mib
    FROM vm_partition GROUP BY 1, 2),
disk AS (
    SELECT source_id, coalesce(vm_id, vm) AS k, count(*) FILTER (WHERE raw) AS rdms,
           count(*) FILTER (WHERE NOT coalesce(thin, false) AND NOT coalesce(raw, false)) AS thick_disks,
           count(*) FILTER (WHERE lower(shared_bus) NOT IN ('nosharing', '')) AS shared_bus_disks
    FROM vm_disk GROUP BY 1, 2),
nic AS (
    SELECT source_id, coalesce(vm_id, vm) AS k, string_agg(DISTINCT adapter, ', ') AS adapters,
           string_agg(DISTINCT network, ', ') AS networks
    FROM vm_nic GROUP BY 1, 2),
c AS (SELECT * EXCLUDE (vm, datacenter, cluster, host, vm_uuid), coalesce(vm_id, vm) AS k FROM vm_cpu
      QUALIFY row_number() OVER (PARTITION BY source_id, coalesce(vm_id, vm)) = 1),
m AS (SELECT * EXCLUDE (vm, datacenter, cluster, host, vm_uuid), coalesce(vm_id, vm) AS k FROM vm_mem
      QUALIFY row_number() OVER (PARTITION BY source_id, coalesce(vm_id, vm)) = 1),
t AS (SELECT * EXCLUDE (vm, datacenter, cluster, host, vm_uuid), coalesce(vm_id, vm) AS k FROM vm_tools
      QUALIFY row_number() OVER (PARTITION BY source_id, coalesce(vm_id, vm)) = 1),
gpu AS (
    SELECT source_id, coalesce(vm_id, vm) AS k, count(*) AS gpus,
           string_agg(DISTINCT gpu_type || coalesce(' ' || nullif(vgpu_profile, ''), ''), ', ') AS gpu
    FROM vm_gpu GROUP BY 1, 2)
SELECT
    v.* EXCLUDE (cluster, template, hw_version),
    coalesce(v.cluster, '{STANDALONE}') AS cluster,
    coalesce(v.template, false) AS template,
    try_cast(regexp_extract(v.hw_version, '(\\d+)', 1) AS INTEGER) AS hw_version,
    lower(v.powerstate) = 'poweredon' AND NOT coalesce(v.template, false) AS is_on,
    CASE WHEN v.os ILIKE '%windows server%' OR v.os ILIKE '%windows 2000%' THEN 'Windows Server'
         WHEN v.os ILIKE '%windows%' THEN 'Windows Client'
         WHEN v.os ILIKE '%red hat%' THEN 'RHEL' WHEN v.os ILIKE '%centos%' THEN 'CentOS'
         WHEN v.os ILIKE '%ubuntu%' THEN 'Ubuntu' WHEN v.os ILIKE '%suse%' THEN 'SUSE'
         WHEN v.os ILIKE '%oracle linux%' THEN 'Oracle Linux' WHEN v.os ILIKE '%debian%' THEN 'Debian'
         WHEN v.os ILIKE '%photon%' THEN 'Photon OS' WHEN v.os ILIKE '%linux%' THEN 'Other Linux'
         WHEN v.os IS NULL THEN 'Unknown' ELSE 'Other' END AS os_family,
    g.family AS guest_ref, coalesce(g.status, 'supported') AS guest_status,
    coalesce(g.status_vcf, 'supported') AS guest_status_vcf, g.vendor_eol AS guest_vendor_eol,
    regexp_extract(v.path, '^\\[(.+?)\\]', 1) AS datastore,
    c.sockets, c.cores_per_socket, c.max_mhz, c.overall_mhz, c.cpu_reservation, c.cpu_limit, c.cpu_hot_add,
    round(100 * c.overall_mhz / nullif(c.max_mhz, 0), 1) AS cpu_usage_pct,
    m.consumed_mib, m.active_mib, m.ballooned_mib, m.swapped_mib, m.mem_reservation, m.mem_limit, m.mem_hot_add,
    round(100 * m.active_mib / nullif(v.memory_mib, 0), 1) AS mem_active_pct,
    t.tools_status, t.tools_version, t.tools_upgradeable,
    coalesce(s.n, 0) AS snapshots, coalesce(s.mib, 0) AS snapshot_mib, s.oldest_days AS snapshot_oldest_days,
    p.min_free_pct AS guest_min_free_pct, p.guest_cap_mib, p.guest_used_mib,
    coalesce(d.rdms, 0) AS rdms, coalesce(d.thick_disks, 0) AS thick_disks,
    coalesce(d.shared_bus_disks, 0) AS shared_bus_disks,
    n.adapters, n.networks, coalesce(gp.gpus, 0) AS gpus, gp.gpu,
    w.vmw_id, rw.label AS vmw_component, rw.grp AS vmw_group, rw.replaceable AS vmw_replaceable,
    CASE w.score WHEN 3 THEN 'high' WHEN 2 THEN 'medium' WHEN 1 THEN 'low' END AS vmw_confidence, w.evidence AS vmw_evidence
FROM (SELECT *, coalesce(os_tools, os_config) AS os FROM vm) v
LEFT JOIN (SELECT x.os, r.family, r.status, r.status_vcf, r.vendor_eol FROM x_os x JOIN ref_guest r ON r.prio = x.ref_prio) g
       ON g.os = v.os
LEFT JOIN c ON c.source_id = v.source_id AND c.k = coalesce(v.vm_id, v.vm)
LEFT JOIN m ON m.source_id = v.source_id AND m.k = coalesce(v.vm_id, v.vm)
LEFT JOIN t ON t.source_id = v.source_id AND t.k = coalesce(v.vm_id, v.vm)
LEFT JOIN snap s ON s.source_id = v.source_id AND s.k = coalesce(v.vm_id, v.vm)
LEFT JOIN part p ON p.source_id = v.source_id AND p.k = coalesce(v.vm_id, v.vm)
LEFT JOIN disk d ON d.source_id = v.source_id AND d.k = coalesce(v.vm_id, v.vm)
LEFT JOIN nic n ON n.source_id = v.source_id AND n.k = coalesce(v.vm_id, v.vm)
LEFT JOIN gpu gp ON gp.source_id = v.source_id AND gp.k = coalesce(v.vm_id, v.vm)
LEFT JOIN vm_vmw w ON w.source_id = v.source_id AND w.k = coalesce(v.vm_id, v.vm)
LEFT JOIN ref_vmw rw ON rw.id = w.vmw_id;
"""


def _classify_vmware(cur: duckdb.DuckDBPyConnection) -> None:
    """Tag VMs that are VMware appliances (vCenter, NSX, VCD, Aria/VCF Operations, ...).

    One combined regular expression selects the few candidate VMs; only those are scored against every
    signature: annotation match = 3 (high), name + guest OS = 2 (medium), distinctive name alone = 1 (low).
    Every pattern is a SQL literal, so each one is compiled once rather than once per row.
    """
    refs = cur.execute("SELECT prio, id, ann, name, os, name_only FROM ref_vmw ORDER BY prio").fetchall()

    def lit(text: str) -> str:
        return "'" + text.replace("'", "''") + "'"

    combined = "|".join(f"(?:{p})" for r in refs for p in (r[2], r[3]) if p) or "$^"
    cur.execute(f"""
CREATE OR REPLACE TEMP TABLE vmw_cand AS
SELECT source_id, coalesce(vm_id, vm) AS k, lower(vm) AS n, lower(split_part(coalesce(dns_name, ''), '.', 1)) AS d,
       lower(coalesce(annotation, '')) AS a, lower(coalesce(os_tools, os_config, '')) AS o
FROM vm WHERE regexp_matches(lower(concat_ws(' ', vm, dns_name, annotation)), {lit(combined)})""")
    scored = []
    for prio, rid, ann, name, os_, name_only in refs:
        ann_m = f"regexp_matches(a, {lit(ann)})" if ann else "false"
        name_m = f"(regexp_matches(n, {lit(name)}) OR (d <> '' AND regexp_matches(d, {lit(name)})))" if name else "false"
        os_m = f"regexp_matches(o, {lit(os_)})" if os_ else "true"
        evidence = "'Name'" if not os_ else "'Name and guest OS'"
        scored.append(
            f"SELECT source_id, k, {lit(rid)} AS vmw_id, {int(prio)} AS prio, "
            f"CASE WHEN {ann_m} THEN 3 WHEN {name_m} THEN CASE WHEN {os_m} THEN 2 WHEN {'true' if name_only else 'false'} THEN 1 "
            f"ELSE 0 END ELSE 0 END AS score, {evidence} AS name_evidence FROM vmw_cand")
    union = "\nUNION ALL\n".join(scored) or "SELECT NULL::INTEGER AS source_id, NULL AS k, NULL AS vmw_id, 0 AS prio, 0 AS score, '' AS name_evidence WHERE false"
    cur.execute(f"""
CREATE OR REPLACE TABLE vm_vmw AS
SELECT source_id, k, vmw_id, score,
       CASE score WHEN 3 THEN 'Annotation' WHEN 2 THEN name_evidence ELSE 'Name only (guest OS does not match)' END AS evidence
FROM ({union}) s
WHERE score > 0
QUALIFY row_number() OVER (PARTITION BY source_id, k ORDER BY score DESC, prio) = 1""")
    cur.execute("DROP TABLE IF EXISTS vmw_cand")


_HOST = f"""
CREATE OR REPLACE TABLE host_x AS
WITH load AS (
    SELECT source_id, host, count(*) AS vms_all, count(*) FILTER (WHERE is_on) AS vms_on,
           coalesce(sum(cpus) FILTER (WHERE is_on), 0) AS vcpus_on,
           coalesce(sum(memory_mib) FILTER (WHERE is_on), 0) AS vram_on_mib
    FROM vm_x GROUP BY 1, 2),
nic AS (
    SELECT source_id, host, count(*) AS nics, count(*) FILTER (WHERE coalesce(speed_mbps, 0) > 0) AS nics_up,
           count(*) FILTER (WHERE speed_mbps >= 10000) AS nics_10g, max(speed_mbps) AS max_nic_mbps,
           string_agg(DISTINCT driver, ', ') AS nic_drivers, string_agg(DISTINCT nullif(model, ''), ', ') AS nic_models
    FROM host_nic GROUP BY 1, 2),
gpu AS (
    SELECT source_id, host, count(*) AS gpus, string_agg(DISTINCT model, ', ' ORDER BY model) AS gpu_models,
           sum(memory_mib) AS gpu_memory_mib, string_agg(DISTINCT mode, ', ' ORDER BY mode) AS gpu_modes,
           sum(coalesce(num_vms, 0)) AS gpu_vms
    FROM host_gpu_x GROUP BY 1, 2),
hba AS (SELECT source_id, host, string_agg(DISTINCT driver, ', ') AS hba_drivers FROM host_hba GROUP BY 1, 2),
vds AS (SELECT source_id, host, count(DISTINCT switch) AS vds_count FROM dvs_host GROUP BY 1, 2),
vss AS (SELECT source_id, host, count(DISTINCT switch) AS vss_count FROM vswitch GROUP BY 1, 2),
ver AS (
    SELECT source_id, host,
           try_cast(regexp_extract(esx_version, '(\\d+)\\.(\\d+)\\.(\\d+)', 1) AS INTEGER) AS v1,
           try_cast(regexp_extract(esx_version, '(\\d+)\\.(\\d+)\\.(\\d+)', 2) AS INTEGER) AS v2,
           try_cast(regexp_extract(esx_version, '(\\d+)\\.(\\d+)\\.(\\d+)', 3) AS INTEGER) AS v3,
           try_cast(regexp_extract(esx_version, 'build-(\\d+)', 1) AS BIGINT) AS esx_build
    FROM host)
SELECT
    h.* EXCLUDE (cluster), coalesce(h.cluster, '{STANDALONE}') AS cluster, h.cluster IS NULL AS standalone,
    x.vcenter AS source_vcenter, x.as_of,
    v.v1 || '.' || v.v2 AS esx_major, v.v1 || '.' || v.v2 || '.' || v.v3 AS esx_ver,
    v.v1 * 10000 + v.v2 * 100 + v.v3 AS esx_num, v.esx_build,
    coalesce(b.label, v.v1 || '.' || v.v2 || CASE WHEN v.v3 > 0 THEN ' U' || v.v3 ELSE '' END) AS esx_label,
    b.released AS esx_released, b.build IS NOT NULL AS esx_build_known, lc.eogs AS esx_eogs,
    r.vendor AS cpu_vendor, r.family AS cpu_family, r.codename AS cpu_codename,
    coalesce(r.status, 'unknown') AS cpu_status, coalesce(r.status_vcf, 'unknown') AS cpu_status_vcf,
    r.confidence AS cpu_confidence, r.note AS cpu_note,
    h.num_cpu * greatest(h.cores_per_cpu, 16) AS licensed_cores,
    round(h.memory_mib / 1024.0, 1) AS memory_gib,
    h.num_cores * h.speed_mhz AS cpu_mhz, h.num_cores * h.speed_mhz * h.cpu_usage_pct / 100.0 AS cpu_used_mhz,
    h.memory_mib * h.memory_usage_pct / 100.0 AS mem_used_mib,
    coalesce(l.vms_all, 0) AS vms_all, coalesce(l.vms_on, 0) AS vms_on, coalesce(l.vcpus_on, 0) AS vcpus_on,
    coalesce(l.vram_on_mib, 0) AS vram_on_mib,
    round(coalesce(l.vcpus_on, 0) / nullif(h.num_cores, 0), 2) AS vcpu_ratio,
    round(coalesce(l.vram_on_mib, 0) / nullif(h.memory_mib, 0), 2) AS mem_ratio,
    coalesce(n.nics, h.num_nics, 0) AS nics, coalesce(n.nics_up, 0) AS nics_up, coalesce(n.nics_10g, 0) AS nics_10g,
    n.max_nic_mbps, n.nic_drivers, n.nic_models, a.hba_drivers,
    coalesce(g.gpus, 0) AS gpus, g.gpu_models, g.gpu_memory_mib, g.gpu_modes, coalesce(g.gpu_vms, 0) AS gpu_vms,
    coalesce(d.vds_count, 0) AS vds_count, coalesce(s.vss_count, 0) AS vss_count,
    date_diff('day', h.boot_time, x.as_of) AS uptime_days
FROM host h
JOIN src_x x USING (source_id)
LEFT JOIN ver v ON v.source_id = h.source_id AND v.host = h.host
LEFT JOIN ref_build b ON b.build = v.esx_build
LEFT JOIN ref_lifecycle lc ON lc.product = 'esxi' AND lc.major = v.v1 || '.' || v.v2
LEFT JOIN x_cpu c ON c.cpu_model = h.cpu_model
LEFT JOIN ref_cpu r ON r.id = c.ref_id
LEFT JOIN load l ON l.source_id = h.source_id AND l.host = h.host
LEFT JOIN nic n ON n.source_id = h.source_id AND n.host = h.host
LEFT JOIN hba a ON a.source_id = h.source_id AND a.host = h.host
LEFT JOIN gpu g ON g.source_id = h.source_id AND g.host = h.host
LEFT JOIN vds d ON d.source_id = h.source_id AND d.host = h.host
LEFT JOIN vss s ON s.source_id = h.source_id AND s.host = h.host;
"""

def _hex(col: str) -> str:
    """A PCI ID as 4 lower-case hex digits ('8086', '0a54'), NULL when empty (CSV readers may have made it a number)."""
    v = f"lower(regexp_replace(regexp_replace(trim(CAST({col} AS VARCHAR)), '^0[xX]', ''), '\\.0+$', ''))"
    return f"CASE WHEN coalesce({v}, '') = '' THEN NULL ELSE lpad({v}, 4, '0') END"


def _ids(t: str) -> str:
    return (f"{_hex(t + '.vid')} AS vid, {_hex(t + '.did')} AS did, {_hex(t + '.svid')} AS svid, {_hex(t + '.ssid')} AS ssid")


_PCI_IDS = ("CASE WHEN vid IS NOT NULL THEN vid || ':' || coalesce(did, '????') "
            "|| coalesce(' ' || svid || ':' || coalesce(ssid, '????'), '') END")
_HCL_COLS = ("NULL::VARCHAR AS hcl_status, NULL::VARCHAR AS hcl_status_vcf, NULL::VARCHAR AS hcl_model, "
             "NULL::VARCHAR AS hcl_releases, NULL::VARCHAR AS hcl_match")

# Physical adapters and GPUs, one row each, with the Compatibility Guide verdict filled in by hclmatch.build.
_DEVICES = f"""
CREATE OR REPLACE TABLE host_nic_x AS
WITH n AS (SELECT n.* EXCLUDE (cluster, vid, did, svid, ssid), coalesce(n.cluster, '{STANDALONE}') AS cluster, {_ids('n')} FROM host_nic n)
SELECT *, {_PCI_IDS} AS pci_ids, {_HCL_COLS} FROM n;
CREATE OR REPLACE TABLE host_hba_x AS
SELECT b.* EXCLUDE (cluster), coalesce(b.cluster, '{STANDALONE}') AS cluster, {_HCL_COLS}
FROM host_hba b;
CREATE OR REPLACE TABLE host_gpu_x AS
WITH g AS (SELECT g.* EXCLUDE (cluster, vid, did, svid, ssid), coalesce(g.cluster, '{STANDALONE}') AS cluster, {_ids('g')} FROM host_gpu g)
SELECT *, {_PCI_IDS} AS pci_ids,
       CASE WHEN graphics_type = 'Shared Direct' THEN 'vGPU'
            WHEN graphics_type = 'Shared' THEN 'Shared graphics (vSGA)'
            WHEN coalesce(pt_active, false) THEN 'DirectPath I/O'
            WHEN coalesce(pt_enabled, false) THEN 'Passthrough enabled'
            WHEN graphics_type = 'Basic' THEN 'Basic'
            WHEN graphics_type = 'Direct' THEN 'Direct'
            ELSE 'Not in use' END AS mode,
       {_HCL_COLS}
FROM g;
CREATE OR REPLACE TABLE vm_gpu_x AS
SELECT g.* EXCLUDE (cluster, vid, did), coalesce(g.cluster, '{STANDALONE}') AS cluster, {_hex('g.vid')} AS vid, {_hex('g.did')} AS did,
       lower(g.powerstate) = 'poweredon' AND NOT coalesce(g.template, false) AS is_on,
       {_HCL_COLS}
FROM vm_gpu g;
"""

# Host disks: every local disk and NVMe device from VEAT Collector 1.7+ (vHostDisk). Exports without that sheet
# (RVTools, older collector exports) get one row per NVMe adapter from vHBA, which is one per local NVMe drive: model
# only, no size or use. ``use`` says what holds the device today; the hcl columns are filled by hclmatch.build.
_DISKS = f"""
CREATE OR REPLACE TABLE host_disk_x AS
WITH d AS (
    SELECT d.* EXCLUDE (cluster), coalesce(d.cluster, '{STANDALONE}') AS cluster, 'vHostDisk' AS data_source FROM host_disk d),
b AS (
    SELECT b.source_id, b.host, b.datacenter, coalesce(b.cluster, '{STANDALONE}') AS cluster, b.device, true AS nvme,
           'PCIe' AS transport, b.device AS adapter, b.model AS adapter_model, b.driver, b.model, 'vHBA' AS data_source
    FROM host_hba b
    WHERE regexp_matches(lower(coalesce(b.driver, '')), '^(nvme|nvme_pcie|nvme-pcie|vmw_nvme|intel-nvme-vmd)$')
      AND NOT EXISTS (SELECT 1 FROM host_disk h WHERE h.source_id = b.source_id AND h.host = b.host)),
u AS (SELECT * FROM d UNION ALL BY NAME SELECT * FROM b)
SELECT u.*,
       round(u.capacity_mib / 1024.0, 1) AS capacity_gib,
       CASE WHEN NOT coalesce(u.nvme, false) THEN 'not_nvme'
            WHEN u.transport IN ('RDMA', 'TCP', 'Fibre Channel', 'FCoE', 'Loopback') OR u.local = false THEN 'fabric'
            WHEN coalesce(u.memory_tier, false) OR coalesce(u.used_by, '') ILIKE '%memory tier%' THEN 'tier'
            WHEN coalesce(u.vsan, '') <> '' OR coalesce(u.used_by, '') ILIKE '%vsan%' THEN 'vsan'
            WHEN coalesce(u.datastores, '') <> '' OR coalesce(u.used_by, '') ILIKE '%vmfs%' THEN 'vmfs'
            WHEN coalesce(u.used_by, '') ILIKE '%esx system%' THEN 'system'
            WHEN u.used_by = 'Free' THEN 'free'
            WHEN coalesce(u.used_by, '') = '' THEN 'unknown'
            ELSE 'other' END AS use,
       NULL::VARCHAR AS ssd_status, NULL::VARCHAR AS ssd_model, NULL::VARCHAR AS ssd_tiers, NULL::VARCHAR AS ssd_releases,
       NULL::VARCHAR AS mt_status, NULL::VARCHAR AS mt_model, NULL::VARCHAR AS mt_releases, NULL::VARCHAR AS mt_match
FROM u;
"""

_DATASTORE = """
CREATE OR REPLACE TABLE datastore_x AS
WITH served AS (
    SELECT dh.source_id, dh.datastore, string_agg(DISTINCT h.cluster, ', ' ORDER BY h.cluster) AS clusters,
           count(DISTINCT h.cluster) AS cluster_count, any_value(h.datacenter) AS datacenter
    FROM ds_host dh JOIN host_x h ON h.source_id = dh.source_id AND h.host = dh.host GROUP BY 1, 2)
SELECT d.*, upper(d.ds_type) AS type, s.clusters, s.datacenter,
       round(100 * d.in_use_mib / nullif(d.capacity_mib, 0), 1) AS used_pct,
       round(d.provisioned_mib / nullif(d.capacity_mib, 0), 2) AS prov_ratio,
       round(d.capacity_mib / 1024.0, 1) AS capacity_gib, round(d.free_mib / 1024.0, 1) AS free_gib,
       coalesce(d.num_hosts, 0) <= 1 AND upper(d.ds_type) = 'VMFS' AS is_local
FROM datastore d
LEFT JOIN served s ON s.source_id = d.source_id AND s.datastore = d.name;
"""


def _cluster_sql(ha_failures: int) -> str:
    return f"""
CREATE OR REPLACE TABLE cluster_x AS
WITH agg AS (
    SELECT source_id, any_value(source_vcenter) AS vcenter, any_value(datacenter) AS datacenter, cluster,
           bool_or(standalone) AS standalone, count(*) AS hosts,
           count(*) FILTER (WHERE NOT coalesce(maintenance_mode, false)) AS hosts_active,
           sum(num_cpu) AS sockets, sum(num_cores) AS cores, sum(licensed_cores) AS licensed_cores,
           sum(memory_mib) AS memory_mib, sum(cpu_mhz) AS cpu_mhz,
           sum(cpu_used_mhz) AS cpu_used_mhz, sum(mem_used_mib) AS mem_used_mib,
           max(cpu_mhz) AS max_host_mhz, max(memory_mib) AS max_host_mem_mib, max(num_cores) AS max_host_cores,
           sum(vms_all) AS vms_all, sum(vms_on) AS vms_on, sum(vcpus_on) AS vcpus_on, sum(vram_on_mib) AS vram_on_mib,
           count(DISTINCT esx_build) AS esx_builds, min(esx_num) AS esx_num_min, max(esx_num) AS esx_num_max,
           string_agg(DISTINCT esx_label, ', ' ORDER BY esx_label) AS esx_versions,
           count(DISTINCT cpu_model) AS cpu_models, string_agg(DISTINCT cpu_family, ', ') AS cpu_families,
           string_agg(DISTINCT vendor || ' ' || model, ', ') AS hardware,
           min(vds_count) AS min_vds, max(vss_count) AS max_vss, min(nics_10g) AS min_nics_10g,
           max(max_nic_mbps) AS max_nic_mbps, min(cpu_status_rank) AS worst_cpu_rank,
           sum(gpus) AS gpus, count(*) FILTER (WHERE gpus > 0) AS gpu_hosts
    FROM (SELECT *, CASE cpu_status_vcf WHEN 'discontinued' THEN 0 WHEN 'not_supported' THEN 0 WHEN 'unknown' THEN 1
                                         WHEN 'deprecated' THEN 2 ELSE 3 END AS cpu_status_rank FROM host_x)
    GROUP BY source_id, cluster),
ds AS (
    SELECT h.source_id, h.cluster, sum(d.capacity_mib) AS ds_capacity_mib, sum(d.in_use_mib) AS ds_used_mib,
           string_agg(DISTINCT d.type, ', ' ORDER BY d.type) AS ds_types, count(DISTINCT d.name) AS datastores
    FROM (SELECT DISTINCT dh.source_id, dh.datastore, h.cluster FROM ds_host dh
          JOIN host_x h ON h.source_id = dh.source_id AND h.host = dh.host) h
    JOIN datastore_x d ON d.source_id = h.source_id AND d.name = h.datastore
    GROUP BY 1, 2),
gm AS (SELECT source_id, cluster, string_agg(DISTINCT model, ', ' ORDER BY model) AS gpu_models FROM host_gpu_x GROUP BY 1, 2)
SELECT a.*, gm.gpu_models, c.ha_enabled, c.admission_control, c.drs_enabled, c.drs_behavior, c.failover_level,
       round(a.memory_mib / 1024.0) AS memory_gib,
       round(a.vcpus_on / nullif(a.cores, 0), 2) AS vcpu_ratio,
       round(a.vram_on_mib / nullif(a.memory_mib, 0), 2) AS mem_ratio,
       round(100 * a.cpu_used_mhz / nullif(a.cpu_mhz, 0), 1) AS cpu_used_pct,
       round(100 * a.mem_used_mib / nullif(a.memory_mib, 0), 1) AS mem_used_pct,
       -- demand as a share of what is left after losing the {ha_failures} largest host(s)
       round(100 * a.cpu_used_mhz / nullif(a.cpu_mhz - {ha_failures} * a.max_host_mhz, 0), 1) AS n1_cpu_pct,
       round(100 * a.mem_used_mib / nullif(a.memory_mib - {ha_failures} * a.max_host_mem_mib, 0), 1) AS n1_mem_pct,
       d.ds_capacity_mib, d.ds_used_mib, d.ds_types, coalesce(d.datastores, 0) AS datastores,
       round(100 * d.ds_used_mib / nullif(d.ds_capacity_mib, 0), 1) AS ds_used_pct
FROM agg a
LEFT JOIN cluster c ON c.source_id = a.source_id AND c.name = a.cluster
LEFT JOIN ds d ON d.source_id = a.source_id AND d.cluster = a.cluster
LEFT JOIN gm ON gm.source_id = a.source_id AND gm.cluster = a.cluster;
"""


def build(cur: duckdb.DuckDBPyConnection, ha_failures: int = 1) -> None:
    cur.execute(_CLASSIFY)
    _classify_vmware(cur)
    for sql in (_VM, _DEVICES, _DISKS, _HOST, _DATASTORE, _cluster_sql(int(ha_failures))):
        cur.execute(sql)
