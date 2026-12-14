"""The rule catalogue.

Every rule is one SQL query over the derived tables that returns the offending
objects. Rules are data: adding a check means adding one ``Rule`` here.

Query contract - columns are matched by name:
    source_id, object_type, object, datacenter, cluster, host, detail, value
plus an optional ``severity`` column when the severity depends on the row.

Tracks decide where a rule is shown:
    health - general estate hygiene and risk
    compat - hardware/software compatibility with the project's target vSphere release
    vcf    - VMware Cloud Foundation 9.1 readiness (``readiness`` gives the weight)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import asbuiltrules, hcl, refdata, supervisor, vcdrules, vcfopsrules
from .derive import STANDALONE

SEVERITIES = ("critical", "high", "medium", "low", "info")
READINESS = ("blocker", "remediate", "review")


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    category: str
    severity: str
    sql: str
    description: str
    recommendation: str
    tracks: tuple[str, ...] = ("health",)
    readiness: str | None = None
    reference: str | None = None


# Column preambles for the common object types.
HOST = "source_id, 'host' AS object_type, host AS object, datacenter, cluster, host"
VM = "source_id, 'vm' AS object_type, vm AS object, datacenter, cluster, host"
CLUSTER = "source_id, 'cluster' AS object_type, cluster AS object, datacenter, cluster, NULL AS host"
DS = "source_id, 'datastore' AS object_type, name AS object, datacenter, clusters AS cluster, NULL AS host"
SV = "source_id, 'supervisor' AS object_type, supervisor AS object, datacenter, array_to_string(cluster_list, ', ') AS cluster, NULL AS host"
BAD_CPU = "('discontinued', 'not_supported')"
LEGACY_NIC = "regexp_matches(lower(n.adapter), 'vlance|vmxnet ?2|flexible|pcnet')"


def _two_level(expr: str, warn: float, crit: float) -> str:
    return f"CASE WHEN {expr} >= {crit} THEN 'critical' ELSE 'medium' END AS severity"


def build(s: dict[str, Any]) -> list[Rule]:
    """Instantiate the catalogue for a project's settings ``s``."""
    pack = refdata.load()
    src = pack.get("sources", {})
    vcf = pack["vcf"]
    target = s["target_version"]
    target_num = refdata.version_num(target)
    min_direct = refdata.version_num(pack["upgrade_paths"].get(target, {}).get("min_direct", "0"))
    vcf_min_esx = refdata.version_num(vcf["min_source_esx"])
    release = next((r for r in vcf["releases"] if r["id"] == s["vcf_release"]), vcf["releases"][-1])
    max_hw = pack.get("virtual_hardware", {}).get(target, 99)
    svr = refdata.supervisor_rules()
    win = supervisor.k8s_window(release["id"])
    win_lo, win_hi = win or (0, 9999)
    win_text = f"{supervisor.minor_label(win_lo)}–{supervisor.minor_label(win_hi)}" if win else "?"
    ipb_warn, ipb_crit = svr.get("ipblock_warn_pct", 80), svr.get("ipblock_crit_pct", 95)
    driver_join = """
        FROM (SELECT source_id, host, datacenter, cluster, device, driver, 'NIC' AS kind, NULL AS model FROM host_nic
              UNION ALL
              SELECT source_id, host, datacenter, cluster, device, driver, 'HBA', model FROM host_hba) d
        JOIN x_driver x ON x.driver = d.driver JOIN ref_driver r ON r.prio = x.ref_prio"""
    drv_cols = ("d.source_id, 'host' AS object_type, d.host AS object, d.datacenter, "
                f"coalesce(d.cluster, '{STANDALONE}') AS cluster, d.host")
    # The Compatibility Guide decides for adapters it matched (Administration › Update HCL).
    hcl_decided = """ AND NOT EXISTS (SELECT 1 FROM hcl_device hd WHERE hd.source_id = d.source_id AND hd.host = d.host
                      AND hd.device = d.device AND hd.kind = d.kind AND hd.status IN ('listed', 'not_listed'))"""
    vcf_esx = hcl.release_key(release["id"]) or "9.1"
    bcg = src.get("bcg")
    hcl_host = f"h.source_id, 'host' AS object_type, h.host AS object, h.datacenter, coalesce(h.cluster, '{STANDALONE}') AS cluster, h.host"
    hcl_dev = f"d.source_id, 'host' AS object_type, d.host AS object, d.datacenter, coalesce(d.cluster, '{STANDALONE}') AS cluster, d.host"
    dev_detail = ("d.kind || ' ' || d.device || ': ' || d.model || coalesce(' (driver ' || d.driver || ')', '') || ' matches ' || "
                  "CASE WHEN starts_with(lower(d.hcl_model), lower(d.hcl_brand)) THEN d.hcl_model ELSE d.hcl_brand || ' ' || d.hcl_model END || ' by ' || d.match || ', listed for ' || coalesce(d.releases, 'no release')")
    # VM classes' vGPU profiles (Supervisor) and the hosts' physical GPUs (VEAT Collector 1.6+) in one shape.
    gpu_from = f"""FROM (
        SELECT source_id, CASE WHEN sv IS NULL THEN 'vm_class' ELSE 'supervisor' END AS object_type, coalesce(sv, vm_class) AS object,
               NULL AS datacenter, NULL AS cluster, NULL AS host,
               'VM class ' || vm_class || ' uses vGPU profile ' || profile || coalesce(' (' || gpu || ')', '') AS what,
               hcl_model, releases, status, status_vcf
        FROM (SELECT *, unnest(CASE WHEN len(supervisors) = 0 THEN [NULL::VARCHAR] ELSE supervisors END) AS sv FROM hcl_gpu)
        UNION ALL
        SELECT source_id, 'host', host, datacenter, coalesce(cluster, '{STANDALONE}'), host,
               'GPU ' || coalesce(pci, '?') || ': ' || coalesce(model, '?') || coalesce(' (' || pci_ids || ')', '') || ', ' || mode,
               hcl_model, hcl_releases, hcl_status, hcl_status_vcf
        FROM host_gpu_x) g"""
    gpu_cols = "g.source_id, g.object_type, g.object, g.datacenter, g.cluster, g.host"
    gpu_detail = "g.what"
    drv_detail = ("d.kind || ' ' || d.device || ' uses driver ' || d.driver || ' (' || r.family || '). ' || r.note"
                  " || CASE WHEN r.confidence = 'indicative' THEN ' [indicative - confirm in the Broadcom Compatibility Guide]' ELSE '' END")

    R = Rule
    rules: list[Rule] = [
        # ------------------------------------------------------------------ hardware compatibility (target)
        R("HW-CPU-UNSUPPORTED", f"CPU not supported by vSphere {target}", "Hardware", "critical",
          f"""SELECT {HOST}, cpu_model || ' - ' || coalesce(cpu_family, 'unclassified') || ' (' || coalesce(cpu_codename, '?') || '). '
                     || coalesce(cpu_note, '') AS detail, num_cores AS value
              FROM host_x WHERE cpu_status IN {BAD_CPU}""",
          f"The host CPU generation is discontinued or was never supported in vSphere {target}. The ESX installer stops on these processors.",
          "Plan a hardware refresh for these hosts, or keep them on a release that still supports the CPU until they are retired.",
          ("compat",), reference=src.get("kb318697")),
        R("HW-CPU-DEPRECATED", f"CPU deprecated in vSphere {target}", "Hardware", "medium",
          f"""SELECT {HOST}, cpu_model || ' - ' || cpu_family || ' (' || cpu_codename || '). ' || coalesce(cpu_note, '') AS detail,
                     num_cores AS value FROM host_x WHERE cpu_status = 'deprecated'""",
          f"The CPU is still supported in vSphere {target} but the installer warns and support is planned to end in the next major release.",
          "Usable for this release. Include these hosts in the next hardware refresh cycle and confirm OEM support for the server model.",
          ("compat",), reference=src.get("kb318697")),
        R("HW-CPU-UNKNOWN", "CPU model not recognised by the reference data", "Hardware", "low",
          f"SELECT {HOST}, coalesce(cpu_model, 'no CPU model reported') AS detail, num_cores AS value FROM host_x WHERE cpu_status = 'unknown'",
          "VEAT could not map this CPU model to a known processor family, so its compatibility is not assessed.",
          "Check the model in the Broadcom Compatibility Guide and extend the reference data pack if it recurs.",
          ("compat", "vcf"), "review", src.get("bcg")),
        R("HW-DRV-UNSUPPORTED", f"I/O device driver removed in vSphere {target}", "Hardware", "critical",
          f"SELECT {drv_cols}, {drv_detail} AS detail, NULL AS value {driver_join} WHERE r.status IN {BAD_CPU}{hcl_decided}",
          f"The device is claimed by a driver that no longer exists in vSphere {target}; the device will not be recognised after the upgrade.",
          "Replace the adapter with a supported model, or confirm a native replacement driver exists for the exact device.",
          ("compat",), reference=src.get("kb391170")),
        R("HW-DRV-DEPRECATED", f"I/O device deprecated in vSphere {target}", "Hardware", "medium",
          f"SELECT {drv_cols}, {drv_detail} AS detail, NULL AS value {driver_join} WHERE r.status IN ('deprecated', 'review'){hcl_decided}",
          f"The device family is deprecated (or partly deprecated) in vSphere {target}: it still works but receives no new features and will be removed later.",
          "Verify the exact adapter model and plan its replacement with the next hardware change.",
          ("compat",), reference=src.get("vcf91psn")),
        R("LC-UPGRADE-HOP", f"No direct upgrade path to vSphere {target}", "Lifecycle", "high",
          f"""SELECT {HOST}, 'Running ESXi ' || esx_label || '; direct upgrade to {target} needs ' ||
                     '{pack["upgrade_paths"].get(target, {}).get("min_direct", "?")} or later.' AS detail, esx_num AS value
              FROM host_x WHERE esx_num < {min_direct}""",
          f"The installed ESXi release is older than the minimum source release for a direct upgrade to {target}.",
          "Add an intermediate upgrade (and its own compatibility check) to the plan, or rebuild the host on the target release.",
          ("compat",), reference=src.get("kb450972")),
        R("LC-VM-HW-ABOVE-TARGET", f"VM hardware version newer than vSphere {target} supports", "Lifecycle", "high",
          f"SELECT {VM}, 'Virtual hardware version ' || hw_version || ' exceeds vmx-{max_hw}.' AS detail, hw_version AS value FROM vm_x WHERE hw_version > {max_hw}",
          "The VM cannot run on a host of the target release because its virtual hardware is newer than the release supports.",
          "This only occurs when the target is older than the current platform. Recreate or convert the VM for the older release.",
          ("compat",)),
        R("GUEST-TERMINATED", f"Guest OS no longer supported on vSphere {target}", "Guest OS", "high",
          f"SELECT {VM}, os || ' (' || guest_ref || ')' AS detail, NULL AS value FROM vm_x WHERE guest_status = 'terminated' AND NOT template",
          f"Support for this guest operating system is terminated in vSphere {target}. The VM may keep running but is unsupported.",
          "Migrate the workload to a supported operating system or isolate and retire it before the upgrade.",
          ("compat",), reference=src.get("vsphere90new")),
        R("GUEST-DEPRECATED", f"Guest OS deprecated on vSphere {target}", "Guest OS", "low",
          f"SELECT {VM}, os || ' (' || guest_ref || ')' AS detail, NULL AS value FROM vm_x WHERE guest_status = 'deprecated' AND NOT template",
          f"The guest operating system is deprecated in vSphere {target} and will lose support in a future release.",
          "Add these VMs to the OS modernisation backlog.",
          ("compat",), reference=src.get("vsphere90new")),

        # ------------------------------------------------------------------ VCF 9.1 readiness
        R("VCF-CPU-UNSUPPORTED", "Host CPU discontinued in VCF 9.x", "Hardware", "critical",
          f"""SELECT {HOST}, cpu_model || ' - ' || coalesce(cpu_family, 'unclassified') || ' (' || coalesce(cpu_codename, '?') || '). '
                     || coalesce(cpu_note, '') AS detail, num_cores AS value
              FROM host_x WHERE cpu_status_vcf IN {BAD_CPU}""",
          "ESX 9.x halts installation on this processor generation, so the host cannot be upgraded or brought into a VCF 9.1 domain.",
          "Replace the host. Size the replacement with the Sizing page; do not include these hosts in the VCF 9.1 target design.",
          ("vcf",), "blocker", src.get("kb318697")),
        R("VCF-CPU-DEPRECATED", "Host CPU deprecated in VCF 9.x", "Hardware", "medium",
          f"""SELECT {HOST}, cpu_model || ' - ' || cpu_family || ' (' || cpu_codename || '). ' || coalesce(cpu_note, '') AS detail,
                     num_cores AS value FROM host_x WHERE cpu_status_vcf = 'deprecated'""",
          "The CPU is accepted by ESX 9.x with an installer warning and is planned to be discontinued in the next major release. Skylake-SP additionally requires OEM confirmation (KB 428874).",
          "Supported for VCF 9.1. Confirm OEM support for the server model and schedule replacement before the next major release.",
          ("vcf",), "review", src.get("kb428874")),
        R("VCF-DRV-UNSUPPORTED", "I/O device driver not present in ESX 9.1", "Hardware", "critical",
          f"SELECT {drv_cols}, {drv_detail} AS detail, NULL AS value {driver_join} WHERE r.status_vcf IN {BAD_CPU}{hcl_decided}",
          "The adapter depends on a driver that is not part of ESX 9.1. After the upgrade the device disappears, which can remove storage or network connectivity.",
          "Replace the adapter before the upgrade and re-run the assessment.",
          ("vcf",), "blocker", src.get("kb391170")),
        R("VCF-DRV-DEPRECATED", "I/O device deprecated in ESX 9.1", "Hardware", "medium",
          f"SELECT {drv_cols}, {drv_detail} AS detail, NULL AS value {driver_join} WHERE r.status_vcf IN ('deprecated', 'review'){hcl_decided}",
          "The device family is on the ESX 9.1 deprecation list. It keeps working in 9.1 without new features (for example no Enhanced Data Path).",
          "Confirm the exact adapter model against the release notes and plan replacement.",
          ("vcf",), "review", src.get("vcf91psn")),
        # ------------------------------------------------------------------ Broadcom Compatibility Guide (uploaded HCL)
        R("HCL-SERVER-NOT-LISTED", f"Server not listed for ESXi {target} in the Compatibility Guide", "Hardware", "critical",
          f"""SELECT {hcl_host}, h.vendor || ' ' || h.model || ' with ' || h.server_series || ' is listed for ' || h.server_releases
                     || ', not for ESXi {target}.' AS detail, NULL AS value FROM hcl_host h WHERE h.server_status = 'not_listed'""",
          f"The uploaded Systems / Servers list has this server model with this CPU series, but not for ESXi {target}: the combination is not certified for that release.",
          "Check the server vendor's support statement; plan a refresh or stay on a certified release.",
          ("compat",), reference=bcg),
        R("VCF-HCL-SERVER-NOT-LISTED", f"Server not listed for ESXi {vcf_esx} in the Compatibility Guide", "Hardware", "critical",
          f"""SELECT {hcl_host}, h.vendor || ' ' || h.model || ' with ' || h.server_series || ' is listed for ' || h.server_releases
                     || ', not for ESXi {vcf_esx}.' AS detail, NULL AS value FROM hcl_host h WHERE h.server_status_vcf = 'not_listed'""",
          f"The uploaded Systems / Servers list has this server model with this CPU series, but not for ESXi {vcf_esx}: it is not a supported host for {release['label']}.",
          "Replace the host or confirm certification with the vendor before including it in the VCF design.",
          ("vcf",), "blocker", bcg),
        R("VCF-HCL-SERVER-CONFIRM", "Server certified for ESXi 9.x with a confirm-with-vendor note", "Hardware", "medium",
          f"""SELECT {hcl_host}, h.vendor || ' ' || h.model || ' with ' || h.server_series || ': ' || h.server_note AS detail,
                     NULL AS value FROM hcl_host h WHERE h.server_status_vcf = 'confirm'""",
          "The Compatibility Guide lists this server for ESXi 9.x with \"VCF Supported. Confirm w/Vendor\": the CPU generation is deprecated (KB 428874) and the server vendor must confirm support.",
          "Get the vendor's written support statement for VCF 9.x on this model, and plan its replacement.",
          ("vcf",), "review", src.get("kb428874")),
        R("HCL-SERVER-NO-MATCH", "No HCL Match: server", "Hardware", "low",
          f"""SELECT {hcl_host}, coalesce(h.server_detail, h.vendor || ' ' || h.model || ' (' || coalesce(h.cpu_model, '?')
                     || ') is not in the uploaded Systems / Servers list.') AS detail, NULL AS value FROM hcl_host h WHERE h.server_status = 'no_match'""",
          "The server model (with its CPU series) was not found in the uploaded Systems / Servers list, so its certification is not assessed.",
          "Look the model up in the Broadcom Compatibility Guide; upload an export that covers it, or record the result in the manual checklist.",
          ("compat", "vcf"), "review", bcg),
        R("HCL-CPU-NO-MATCH", "No HCL Match: CPU", "Hardware", "low",
          f"""SELECT {hcl_host}, coalesce(h.cpu_model, 'no CPU model reported') || ' is not covered by the uploaded CPU Series list.' AS detail,
                     NULL AS value FROM hcl_host h WHERE h.cpu_hcl_status = 'no_match'""",
          "The CPU was not found in the uploaded CPU Series list; VEAT falls back to its built-in CPU rules for this host.",
          "Check the processor in the Broadcom Compatibility Guide.",
          ("compat", "vcf"), "review", bcg),
        R("HCL-IO-NOT-LISTED", f"I/O device not listed for ESXi {target} in the Compatibility Guide", "Hardware", "high",
          f"SELECT {hcl_dev}, {dev_detail} || ', not ESXi {target}.' AS detail, NULL AS value FROM hcl_device d WHERE d.status = 'not_listed'",
          f"The adapter is in the uploaded IO Devices list, but not for ESXi {target}.",
          "Replace the adapter or confirm a certified driver for the exact device before the upgrade.",
          ("compat",), reference=bcg),
        R("VCF-HCL-IO-NOT-LISTED", f"I/O device not listed for ESXi {vcf_esx} in the Compatibility Guide", "Hardware", "high",
          f"SELECT {hcl_dev}, {dev_detail} || ', not ESXi {vcf_esx}.' AS detail, NULL AS value FROM hcl_device d WHERE d.status_vcf = 'not_listed'",
          f"The adapter is in the uploaded IO Devices list, but not for ESXi {vcf_esx}: it is not supported in {release['label']}.",
          "Replace the adapter before the upgrade and re-run the assessment.",
          ("vcf",), "blocker", bcg),
        R("HCL-IO-NO-MATCH", "No HCL Match: I/O device", "Hardware", "low",
          f"""SELECT {hcl_dev}, d.kind || ' ' || d.device || ': ' || d.model || coalesce(' (driver ' || d.driver || ')', '')
                     || ' is not in the uploaded IO Devices list.' AS detail, NULL AS value FROM hcl_device d WHERE d.status = 'no_match'""",
          "The adapter model was not found in the uploaded IO Devices list; the built-in driver rules still apply to it.",
          "Look the adapter up in the Broadcom Compatibility Guide (by vendor and device ID if the name differs).",
          ("compat", "vcf"), "review", bcg),
        R("HCL-GPU-NOT-LISTED", f"GPU not listed for ESXi {target} in the Compatibility Guide", "Hardware", "medium",
          f"SELECT {gpu_cols}, {gpu_detail} || ': ' || g.hcl_model || ' is listed for ' || g.releases || ', not ESXi {target}.' AS detail, NULL AS value {gpu_from} WHERE g.status = 'not_listed'",
          f"The GPU (a host's physical GPU, or the one behind a VM class's vGPU profile) is in the uploaded GPUs list, but not for ESXi {target}.",
          "Plan a GPU refresh, or keep GPU workloads on a certified release.",
          ("compat",), reference=bcg),
        R("VCF-HCL-GPU-NOT-LISTED", f"GPU not listed for ESXi {vcf_esx} in the Compatibility Guide", "Hardware", "medium",
          f"SELECT {gpu_cols}, {gpu_detail} || ': ' || g.hcl_model || ' is listed for ' || g.releases || ', not ESXi {vcf_esx}.' AS detail, NULL AS value {gpu_from} WHERE g.status_vcf = 'not_listed'",
          f"The GPU is not listed for ESXi {vcf_esx}: GPU workloads on it (vGPU, DirectPath I/O or VM classes using its profiles) are not supported on {release['label']}.",
          "Replace the GPUs or move the GPU workloads before the upgrade.",
          ("vcf",), "remediate", bcg),
        R("HCL-GPU-NO-MATCH", "No HCL Match: GPU", "Hardware", "low",
          f"SELECT {gpu_cols}, {gpu_detail} || ' is not in the uploaded GPUs list.' AS detail, NULL AS value {gpu_from} WHERE g.status = 'no_match'",
          "The GPU (matched by PCI device ID, model name or vGPU profile) was not found in the uploaded GPUs list.",
          "Check the GPU model in the Broadcom Compatibility Guide; GPUs used only for the console are not listed there.",
          ("compat", "vcf"), "review", bcg),
        R("VCF-ESX-MIN", f"ESXi below the minimum source release ({vcf['min_source_esx']})", "Lifecycle", "high",
          f"""SELECT {HOST}, 'Running ESXi ' || esx_label || ' (build ' || coalesce(esx_build::VARCHAR, '?') || '). Upgrade to 8.0 U3 before upgrade, converge or import.' AS detail,
                     esx_num AS value FROM host_x WHERE esx_num < {vcf_min_esx}""",
          "vSphere 8.0 U3 is the minimum source for upgrading, converging or importing into VCF 9.1.",
          "Upgrade vCenter and then these hosts to an 8.0 U3 build that pre-dates your VCF target release, after checking CPU and device support for 8.0.",
          ("vcf",), "remediate", src.get("kb450972")),
        R("VCF-ESX-BACK-IN-TIME", f"ESXi build is newer than {release['label']} (back-in-time)", "Lifecycle", "high",
          f"""SELECT {HOST}, 'ESXi ' || esx_label || ' was released ' || strftime(esx_released, '%Y-%m-%d') || ', after {release["label"]} GA ({release["ga"]}).' AS detail,
                     esx_build AS value
              FROM host_x WHERE esx_num >= {vcf_min_esx} AND esx_num < 90100 AND esx_released > DATE '{release["ga"]}'""",
          "Upgrading from a source build released after the target build would regress security fixes, so upgrade and converge are not supported. Import is still allowed.",
          f"Either target a later VCF 9.1.x release than {release['label']} (change it in project settings), or import the environment first and upgrade afterwards.",
          ("vcf",), "remediate", src.get("kb450972")),
        R("VCF-ESX-BUILD-UNKNOWN", "ESXi build missing from the reference data", "Lifecycle", "low",
          f"""SELECT {HOST}, 'Build ' || coalesce(esx_build::VARCHAR, 'not reported') || ' (' || coalesce(esx_version, '?') || ') is not in the build table; back-in-time status cannot be determined.' AS detail,
                     esx_build AS value FROM host_x WHERE NOT esx_build_known AND esx_num >= {vcf_min_esx}""",
          "The back-in-time check compares build release dates. This build is not in the reference pack.",
          "Update the reference data pack, or check the build date manually against KB 2143832.",
          ("vcf",), "review", src.get("kb2143832")),
        R("VCF-VC-MIN", "vCenter below the minimum source release (8.0 U3)", "Lifecycle", "high",
          f"""SELECT source_id, 'vcenter' AS object_type, vcenter AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                     'vCenter ' || coalesce(vc_version, '?') || ' build ' || coalesce(vc_build, '?') AS detail, vc_num AS value
              FROM src_x WHERE vc_num < {vcf_min_esx}""",
          "vCenter must be at 8.0 U3 before it can be upgraded, converged or imported into VCF 9.1.",
          "Upgrade vCenter to 8.0 U3 first. Use a build that is not back-in-time relative to your VCF target.",
          ("vcf",), "remediate", src.get("kb450972")),
        R("VCF-HOST-STANDALONE", "Standalone host (not in a cluster)", "Compute", "medium",
          f"SELECT {HOST}, 'Host is attached directly to the datacenter with ' || vms_all || ' VM(s).' AS detail, vms_all AS value FROM host_x WHERE standalone",
          "VCF manages hosts through clusters with lifecycle images. Standalone hosts cannot be imported or lifecycle-managed.",
          "Move the host into a cluster with compatible hardware, or evacuate and remove it from this vCenter before import.",
          ("vcf", "health"), "remediate", src.get("vcf91converge")),
        R("VCF-CLUSTER-SIZE", "Cluster below the VCF minimum host count", "Compute", "high",
          f"""SELECT {CLUSTER}, hosts || ' host(s). vSAN clusters need {vcf["min_cluster_hosts_vsan"]}+, externally-stored clusters {vcf["min_cluster_hosts_external"]}+; '
                     || '{vcf["recommended_mgmt_hosts"]} recommended for a management domain.' AS detail, hosts AS value,
                     CASE WHEN hosts < {vcf["min_cluster_hosts_external"]} THEN 'critical' ELSE 'medium' END AS severity
              FROM cluster_x WHERE NOT standalone AND hosts < {vcf["min_cluster_hosts_vsan"]}""",
          "The cluster has fewer hosts than a VCF cluster needs for availability during lifecycle operations.",
          "Add hosts or consolidate the workload into a larger cluster. Two-host clusters are only valid with external (FC/NFS) storage.",
          ("vcf",), "remediate", src.get("vcf91converge")),
        R("VCF-NO-VDS", "Hosts not connected to a vSphere Distributed Switch", "Network", "critical",
          f"""SELECT {HOST}, 'Host uses ' || vss_count || ' standard switch(es) and no distributed switch.' AS detail, vss_count AS value
              FROM host_x WHERE vds_count = 0""",
          "VCF 9 requires a vSphere Distributed Switch; NSX and the VCF network model do not run on standard switches.",
          "Create a VDS (7.0 or later), migrate VMkernel adapters, uplinks and VM port groups, then remove the standard switches.",
          ("vcf",), "blocker", src.get("kb430625")),
        R("VCF-VSS-RESIDUAL", "Standard switch still present alongside the VDS", "Network", "low",
          f"SELECT {HOST}, vss_count || ' standard switch(es) remain on a VDS-connected host.' AS detail, vss_count AS value FROM host_x WHERE vds_count > 0 AND vss_count > 0",
          "Leftover standard switches usually still carry a VMkernel adapter or port group that VCF will not manage.",
          "Migrate anything remaining to the VDS and delete the standard switch.",
          ("vcf",), "review"),
        R("VCF-VDS-VERSION", "Distributed switch version too old", "Network", "high",
          """SELECT source_id, 'dvswitch' AS object_type, switch AS object, datacenter, NULL AS cluster, NULL AS host,
                    'VDS version ' || coalesce(version, '?') || '. NSX on VDS needs 7.0.0 or later.' AS detail, NULL AS value
             FROM dvswitch WHERE try_cast(regexp_extract(version, '^(\\d+)', 1) AS INTEGER) < 7""",
          "NSX host preparation requires VDS 7.0 or later, and the converge validation rejects older switch versions.",
          "Upgrade the distributed switch (a non-disruptive, one-way operation) before converging.",
          ("vcf",), "remediate", src.get("vcf91converge")),
        R("VCF-VDS-MTU", "Distributed switch MTU below 1600", "Network", "medium",
          """SELECT source_id, 'dvswitch' AS object_type, switch AS object, datacenter, NULL AS cluster, NULL AS host,
                    'Max MTU ' || max_mtu || '. NSX overlay needs at least 1600; 9000 is recommended.' AS detail, max_mtu AS value
             FROM dvswitch WHERE max_mtu < 1600""",
          "NSX Geneve overlay traffic needs an MTU of at least 1600 end to end. VCF recommends jumbo frames for vMotion, vSAN and overlay.",
          "Raise the VDS MTU (and the physical network MTU) before deploying NSX overlay networking.",
          ("vcf",), "remediate"),
        R("VCF-VDS-LACP", "Distributed switch uses LACP", "Network", "info",
          """SELECT source_id, 'dvswitch' AS object_type, switch AS object, datacenter, NULL AS cluster, NULL AS host,
                    'LAG ' || lacp_name || ' (' || coalesce(lacp_mode, '?') || ')' AS detail, NULL AS value
             FROM dvswitch WHERE lacp_name IS NOT NULL""",
          "Link aggregation groups need matching teaming configuration in the VCF network profile and add steps to host commissioning.",
          "Document the LAG design and validate it in the converge pre-check, or move to load-based teaming.",
          ("vcf",), "review"),
        R("VCF-VMK-DHCP", "VMkernel adapter uses DHCP", "Network", "medium",
          f"""SELECT source_id, 'host' AS object_type, host AS object, datacenter, coalesce(cluster, '{STANDALONE}') AS cluster, host,
                     device || ' on ' || coalesce(port_group, '?') || ' obtains ' || coalesce(ip, 'its address') || ' by DHCP.' AS detail, NULL AS value
              FROM vmk WHERE dhcp""",
          "VCF expects static, DNS-registered addresses on management VMkernel adapters. DHCP is only valid for NSX host TEPs.",
          "Assign a static address with matching forward and reverse DNS records.",
          ("vcf", "health"), "remediate"),
        R("VCF-NIC-10G", "Fewer than two 10 GbE (or faster) uplinks", "Network", "high",
          f"""SELECT {HOST}, nics_10g || ' of ' || nics || ' physical NIC(s) at 10 GbE or faster (fastest: ' ||
                     coalesce((max_nic_mbps // 1000)::VARCHAR, '?') || ' GbE).' AS detail, nics_10g AS value
              FROM host_x WHERE nics_10g + (nics - nics_up) < 2""",
          f"VCF hosts need at least two uplinks of {vcf['min_nic_speed_mbps'] // 1000} GbE for redundancy; {vcf['recommended_nic_speed_mbps'] // 1000} GbE is recommended, and required in practice for vSAN ESA. NICs without link are not counted against the host because their speed is unknown.",
          "Add or replace network adapters so that every host has two or more 10 GbE+ uplinks on the distributed switch.",
          ("vcf",), "blocker"),
        R("VCF-NIC-25G", "Uplinks slower than the recommended 25 GbE", "Network", "info",
          f"""SELECT {HOST}, 'Fastest uplink is ' || (max_nic_mbps // 1000) || ' GbE.' AS detail, max_nic_mbps AS value
              FROM host_x WHERE nics_10g >= 2 AND max_nic_mbps < {vcf['recommended_nic_speed_mbps']}""",
          "10 GbE meets the minimum but limits vSAN ESA, vMotion of large VMs and NSX overlay throughput.",
          "Acceptable for existing clusters; specify 25 GbE for any new VCF hardware.",
          ("vcf",), "review"),
        R("VCF-NTP", "NTP not configured or not running", "Compute", "medium",
          f"""SELECT {HOST}, CASE WHEN ntp_servers IS NULL THEN 'No NTP servers configured.' ELSE 'NTP service is not running (servers: ' || ntp_servers || ').' END AS detail,
                     NULL AS value FROM host_x WHERE ntp_servers IS NULL OR NOT coalesce(ntpd_running, false)""",
          "Time drift breaks authentication, vSAN and certificate validation, and the VCF installer validates time synchronisation.",
          "Configure at least two NTP sources and start the service with the 'start and stop with host' policy.",
          ("vcf", "health"), "remediate"),
        R("VCF-DRS-OFF", "DRS is disabled", "Availability", "medium",
          f"SELECT {CLUSTER}, 'DRS disabled on a ' || hosts || '-host cluster.' AS detail, hosts AS value FROM cluster_x WHERE NOT standalone AND hosts > 1 AND NOT coalesce(drs_enabled, false)",
          "Rolling lifecycle remediation relies on DRS to evacuate hosts automatically. Without it every host upgrade needs manual vMotion.",
          "Enable DRS in fully automated mode before the upgrade.",
          ("vcf", "health"), "remediate"),
        R("VCF-DRS-MANUAL", "DRS is not fully automated", "Availability", "low",
          f"""SELECT {CLUSTER}, 'DRS automation level: ' || drs_behavior AS detail, NULL AS value
              FROM cluster_x WHERE coalesce(drs_enabled, false) AND lower(drs_behavior) <> 'fullyautomated'""",
          "With manual or partially automated DRS, entering maintenance mode waits for an operator to approve migrations.",
          "Set DRS to fully automated at least for the duration of the upgrade.",
          ("vcf", "health"), "review"),
        R("VCF-LEGACY-VNIC", "VM uses a virtual NIC type removed in 9.x", "VM configuration", "high",
          f"""SELECT n.source_id, 'vm' AS object_type, n.vm AS object, n.datacenter, coalesce(n.cluster, '{STANDALONE}') AS cluster, n.host,
                     n.nic_label || ' is ' || n.adapter || ' on ' || coalesce(n.network, '?') AS detail, NULL AS value
              FROM vm_nic n WHERE {LEGACY_NIC} AND NOT coalesce(n.template, false)""",
          "VLANCE and VMXNET2 (and the Flexible adapter that resolves to them) are removed in vSphere 9. The VM loses that network adapter after the host upgrade.",
          "Replace the adapter with VMXNET3 (or E1000e where the guest lacks a VMXNET3 driver) during a maintenance window before the upgrade.",
          ("vcf", "health") if target_num < 90000 else ("vcf", "health", "compat"), "blocker", src.get("vcf91psn")),
        R("VCF-GUEST-TERMINATED", "Guest OS support terminated in 9.x", "Guest OS", "high",
          f"SELECT {VM}, os || ' (' || guest_ref || ')' AS detail, NULL AS value FROM vm_x WHERE guest_status_vcf = 'terminated' AND NOT template",
          "The guest operating system is no longer supported on ESX 9.x.",
          "Migrate, replace or retire the workload before the upgrade; record a risk acceptance if it must stay.",
          ("vcf",), "remediate", src.get("vsphere90new")),
        R("VCF-GUEST-DEPRECATED", "Guest OS deprecated in 9.x", "Guest OS", "low",
          f"SELECT {VM}, os || ' (' || guest_ref || ')' AS detail, NULL AS value FROM vm_x WHERE guest_status_vcf = 'deprecated' AND NOT template",
          "The guest operating system is deprecated on ESX 9.x and will lose support in a later release.",
          "No action needed for the upgrade; add to the OS modernisation backlog.",
          ("vcf",), "review", src.get("vsphere90new")),
        R("VCF-VVOL", "vVols datastore in use", "Storage", "low",
          f"SELECT {DS}, 'vVols datastore with ' || coalesce(vms_total, 0) || ' VM(s), ' || capacity_gib || ' GiB.' AS detail, vms_total AS value FROM datastore_x WHERE type = 'VVOL'",
          "vSphere Virtual Volumes is deprecated in VCF 9.1 and cannot be used as principal storage for VCF domains.",
          "Plan migration of these VMs to vSAN, VMFS or NFS as part of the VCF design.",
          ("vcf",), "review", src.get("vcf91psn")),
        R("VCF-SIOC", "Storage I/O Control enabled", "Storage", "info",
          f"SELECT {DS}, 'SIOC enabled.' AS detail, NULL AS value FROM datastore_x WHERE sioc_enabled",
          "SIOC and Storage DRS balancing on I/O latency are removed in 9.x.",
          "Disable SIOC latency thresholds and rely on storage policy or array QoS instead.",
          ("vcf",), "review", src.get("vcf91psn")),
        R("VCF-LOCAL-DS-VMS", "VMs stored on host-local datastores", "Storage", "medium",
          """SELECT v.source_id, 'vm' AS object_type, v.vm AS object, v.datacenter, v.cluster, v.host,
                     'Stored on local datastore ' || v.datastore AS detail, v.in_use_mib / 1024.0 AS value
              FROM vm_x v JOIN datastore_x d ON d.source_id = v.source_id AND d.name = v.datastore
              WHERE d.is_local AND NOT v.template""",
          "A VM on local storage cannot be migrated off its host, so the host cannot enter maintenance mode for a rolling upgrade without downtime.",
          "Storage vMotion these VMs to shared storage before the upgrade.",
          ("vcf", "health"), "remediate"),
        R("VCF-BUS-SHARING", "VM with SCSI bus sharing or RDM (clustered workload)", "Storage", "low",
          f"""SELECT {VM}, rdms || ' RDM(s), ' || shared_bus_disks || ' disk(s) on a shared SCSI bus.' AS detail, rdms AS value
              FROM vm_x WHERE (rdms > 0 OR shared_bus_disks > 0) AND NOT template""",
          "Guest clusters with physical bus sharing or RDMs need planned handling during host remediation and are not supported on every storage type.",
          "Confirm the clustering design is supported on the target storage and coordinate failover with the application owner.",
          ("vcf", "health"), "review"),
        R("VM-GPU-PINNED", "GPU VM cannot be live-migrated", "Availability", "low",
          """SELECT source_id, 'vm' AS object_type, vm AS object, any_value(datacenter) AS datacenter, any_value(cluster) AS cluster,
                     any_value(host) AS host,
                     string_agg(gpu_type || coalesce(' ' || nullif(vgpu_profile, ''), '') || coalesce(' on ' || nullif(model, ''), '')
                                || CASE WHEN gpu_type = 'vGPU' THEN ' (vGPU vMotion not supported)' ELSE '' END, '; ' ORDER BY device) AS detail,
                     count(*) AS value
              FROM vm_gpu_x
              WHERE NOT coalesce(template, false)
                AND (gpu_type IN ('DirectPath I/O', 'Dynamic DirectPath I/O') OR (gpu_type = 'vGPU' AND NOT coalesce(vmotion_supported, false)))
              GROUP BY source_id, vm, coalesce(vm_uuid, vm)""",
          "A VM holding a GPU through DirectPath I/O, or a vGPU without vMotion support, cannot be vMotioned: every host remediation, "
          "maintenance or migration needs the VM shut down (or suspended), and DRS cannot balance it.",
          "Plan downtime windows with the owners, or move to vGPU with vMotion support (enable it on vCenter and use a supported vGPU release).",
          ("vcf", "health"), "review"),
        R("VCF-FT", "Fault Tolerance protected VM", "Availability", "info",
          f"SELECT {VM}, 'FT state: ' || ft_state AS detail, NULL AS value FROM vm_x WHERE lower(ft_state) NOT IN ('notconfigured', '') AND ft_state IS NOT NULL",
          "FT pairs must be turned off or relocated while hosts are remediated.",
          "Include FT VMs explicitly in the upgrade runbook.",
          ("vcf", "health"), "review"),

        # ------------------------------------------------------------------ lifecycle
        R("LC-ESX-EOGS", "ESXi release is past End of General Support", "Lifecycle", "critical",
          f"""SELECT {HOST}, 'ESXi ' || esx_label || ' - general support ended ' || strftime(esx_eogs, '%Y-%m-%d') || '.' AS detail,
                     date_diff('day', esx_eogs, as_of::DATE) AS value FROM host_x WHERE esx_eogs < as_of::DATE""",
          "The installed major release no longer receives security patches or support.",
          "Upgrade to a supported release. Check the Compatibility page first: older hardware may not support it.",
          reference=src.get("kb2143832")),
        R("LC-ESX-MIXED", "Mixed ESXi builds in one cluster", "Lifecycle", "medium",
          f"SELECT {CLUSTER}, esx_builds || ' different builds: ' || esx_versions AS detail, esx_builds AS value FROM cluster_x WHERE NOT standalone AND esx_builds > 1",
          "Hosts in the cluster run different ESXi builds, which points to an unfinished upgrade or a missing lifecycle image.",
          "Bring all hosts to one build using a single vLCM image.",
          ("health", "vcf"), "review"),
        R("LC-VM-HW-OLD", "Outdated virtual hardware version", "Lifecycle", "low",
          f"SELECT {VM}, 'Virtual hardware vmx-' || hw_version AS detail, hw_version AS value FROM vm_x WHERE hw_version < {int(s['min_hw_version'])} AND NOT template",
          "Old virtual hardware lacks CPU features, security mitigations and device support available on the current platform.",
          "Schedule a virtual hardware upgrade with the next guest reboot (take a snapshot first).",
          ),
        R("LC-TOOLS-MISSING", "VMware Tools not installed", "Lifecycle", "medium",
          f"SELECT {VM}, 'Tools status: ' || tools_status AS detail, NULL AS value FROM vm_x WHERE is_on AND lower(tools_status) = 'toolsnotinstalled'",
          "Without VMware Tools there is no graceful shutdown, quiesced snapshot, guest heartbeat or optimised driver set.",
          "Install VMware Tools or open-vm-tools.",
          ),
        R("LC-TOOLS-OLD", "VMware Tools out of date", "Lifecycle", "low",
          f"SELECT {VM}, 'Tools version ' || coalesce(tools_version, '?') AS detail, NULL AS value FROM vm_x WHERE is_on AND lower(tools_status) = 'toolsold'",
          "The installed VMware Tools version is older than the host recommends.",
          "Upgrade VMware Tools at the next maintenance window.",
          ),
        R("LC-TOOLS-NOT-RUNNING", "VMware Tools not running", "Lifecycle", "low",
          f"SELECT {VM}, 'Tools installed but not running.' AS detail, NULL AS value FROM vm_x WHERE is_on AND lower(tools_status) = 'toolsnotrunning'",
          "Tools are installed but the service is stopped, so guest operations and heartbeats are unavailable.",
          "Start the VMware Tools service in the guest.",
          ),
        R("LC-GUEST-EOL", "Guest OS past vendor end of support", "Guest OS", "medium",
          """SELECT v.source_id, 'vm' AS object_type, v.vm AS object, v.datacenter, v.cluster, v.host,
                     v.os || ' - vendor support ended ' || strftime(v.guest_vendor_eol, '%Y-%m-%d') AS detail, NULL AS value
              FROM vm_x v JOIN src_x x USING (source_id) WHERE v.guest_vendor_eol < x.as_of::DATE AND NOT v.template""",
          "The operating system vendor no longer ships security updates for this release (extended paid support is not visible to VEAT).",
          "Upgrade or replace the operating system, or record the extended-support contract.",
          ),
        R("LC-CERT-EXPIRY", "Host certificate expired or expiring", "Lifecycle", "high",
          f"""SELECT {HOST}, 'Certificate expires ' || strftime(cert_expiry, '%Y-%m-%d') AS detail, date_diff('day', as_of, cert_expiry) AS value,
                     CASE WHEN cert_expiry < as_of THEN 'critical' ELSE 'high' END AS severity
              FROM host_x WHERE cert_expiry < as_of + INTERVAL {int(s['cert_days'])} DAY""",
          "An expired host certificate disconnects the host from vCenter and blocks lifecycle operations.",
          "Renew the certificate from vCenter before it expires.",
          ("health", "vcf"), "remediate"),
        R("LC-BIOS-OLD", "Server BIOS older than three years", "Lifecycle", "low",
          f"SELECT {HOST}, 'BIOS ' || coalesce(bios_version, '?') || ' dated ' || strftime(bios_date, '%Y-%m-%d') AS detail, date_diff('day', bios_date, as_of) AS value FROM host_x WHERE bios_date < as_of - INTERVAL 3 YEAR",
          "Old firmware misses CPU microcode and security fixes, and vLCM images with a hardware support manager expect current firmware.",
          "Update BIOS and firmware to the level in the OEM's supported recipe for the target release.",
          ("health", "vcf"), "review"),

        # ------------------------------------------------------------------ compute
        R("CMP-HOST-MAINTENANCE", "Host in maintenance mode", "Compute", "low",
          f"SELECT {HOST}, 'In maintenance mode; its capacity is not available to the cluster.' AS detail, NULL AS value FROM host_x WHERE maintenance_mode",
          "The host contributes no capacity while in maintenance mode.",
          "Confirm the reason and return the host to service or remove it.",
          ),
        R("CMP-HOST-STATUS", "Host reports a configuration issue", "Compute", "medium",
          f"SELECT {HOST}, 'Config status: ' || config_status AS detail, NULL AS value FROM host_x WHERE lower(config_status) IN ('red', 'yellow')",
          "vCenter flags a configuration problem on the host.",
          "Review the host's Summary and Monitor > Issues tabs in vCenter.",
          ),
        R("CMP-HT-OFF", "Hyper-threading available but inactive", "Compute", "low",
          f"SELECT {HOST}, 'Hyper-threading is supported by the CPU but not active.' AS detail, NULL AS value FROM host_x WHERE ht_available AND NOT ht_active",
          "Logical processor count is halved, reducing scheduling headroom.",
          "Enable hyper-threading in BIOS/ESXi unless it was disabled deliberately as a side-channel mitigation.",
          ),
        R("CMP-NTP-SINGLE", "Only one NTP source", "Compute", "low",
          f"SELECT {HOST}, 'NTP servers: ' || ntp_servers AS detail, NULL AS value FROM host_x WHERE ntp_servers IS NOT NULL AND NOT contains(ntp_servers, ',')",
          "A single time source is a single point of failure and cannot be cross-checked.",
          "Configure two or more NTP sources.",
          ),
        R("CMP-DNS-SINGLE", "Only one DNS server", "Compute", "low",
          f"SELECT {HOST}, 'DNS servers: ' || coalesce(dns_servers, 'none') AS detail, NULL AS value FROM host_x WHERE dns_servers IS NULL OR NOT contains(dns_servers, ',')",
          "Name resolution for the host depends on a single server.",
          "Configure a second DNS server.",
          ),
        R("CMP-UPTIME", "Host not rebooted for a long time", "Compute", "low",
          f"SELECT {HOST}, 'Uptime ' || uptime_days || ' days.' AS detail, uptime_days AS value FROM host_x WHERE uptime_days > {int(s['uptime_days'])}",
          "Very long uptime usually means the host has not been patched.",
          "Include the host in the next patch cycle.",
          ),
        R("CMP-EVAL-LICENSE", "Host running on an evaluation license", "Compute", "high",
          f"SELECT {HOST}, 'License: ' || license AS detail, NULL AS value FROM host_x WHERE license ILIKE '%evaluation%'",
          "When the evaluation period ends the host disconnects from vCenter and VMs cannot be powered on.",
          "Assign a production license.",
          ),
        R("CMP-MIXED-CPU", "Mixed CPU models in one cluster", "Compute", "low",
          f"SELECT {CLUSTER}, cpu_models || ' CPU models: ' || coalesce(cpu_families, '?') AS detail, cpu_models AS value FROM cluster_x WHERE NOT standalone AND cpu_models > 1",
          "Different CPU generations force an EVC baseline at the oldest generation and complicate lifecycle images.",
          "Keep clusters hardware-homogeneous where possible; verify the EVC mode.",
          ),
        R("AV-HA-OFF", "vSphere HA is disabled", "Availability", "high",
          f"SELECT {CLUSTER}, 'HA disabled on a cluster running ' || vms_on || ' VM(s).' AS detail, vms_on AS value FROM cluster_x WHERE NOT standalone AND NOT coalesce(ha_enabled, false)",
          "VMs are not restarted automatically after a host failure.",
          "Enable vSphere HA with admission control.",
          ),
        R("AV-HA-ADMISSION", "HA admission control is disabled", "Availability", "medium",
          f"SELECT {CLUSTER}, 'HA is on but admission control is off.' AS detail, NULL AS value FROM cluster_x WHERE coalesce(ha_enabled, false) AND NOT coalesce(admission_control, false)",
          "Without admission control the cluster can be filled beyond what it could restart after a host failure.",
          "Enable admission control with a cluster-resource-percentage policy matching the failures to tolerate.",
          ),

        # ------------------------------------------------------------------ capacity
        R("CAP-CPU-RATIO", "High vCPU to physical core ratio", "Capacity", "medium",
          f"""SELECT {CLUSTER}, vcpus_on || ' vCPU on ' || cores || ' cores = ' || vcpu_ratio || ' : 1' AS detail, vcpu_ratio AS value,
                     {_two_level('vcpu_ratio', s['cpu_ratio_warn'], s['cpu_ratio_crit'])}
              FROM cluster_x WHERE vcpu_ratio >= {s['cpu_ratio_warn']}""",
          "CPU over-commitment is above the project threshold; expect CPU ready time under load.",
          "Right-size oversized VMs (see Capacity > Right-sizing), rebalance, or add hosts.",
          ),
        R("CAP-MEM-RATIO", "Memory over-committed", "Capacity", "medium",
          f"""SELECT {CLUSTER}, round(vram_on_mib / 1024) || ' GiB vRAM on ' || memory_gib || ' GiB physical = ' || mem_ratio || ' : 1' AS detail, mem_ratio AS value,
                     {_two_level('mem_ratio', s['mem_ratio_warn'], s['mem_ratio_crit'])}
              FROM cluster_x WHERE mem_ratio >= {s['mem_ratio_warn']}""",
          "More memory is allocated to running VMs than physically exists in the cluster.",
          "Reduce allocations of oversized VMs or add memory/hosts.",
          ),
        R("CAP-HOST-CPU", "Host CPU usage high", "Capacity", "medium",
          f"""SELECT {HOST}, 'CPU usage ' || cpu_usage_pct || '%' AS detail, cpu_usage_pct AS value,
                     {_two_level('cpu_usage_pct', s['host_cpu_warn'], s['host_cpu_crit'])}
              FROM host_x WHERE cpu_usage_pct >= {s['host_cpu_warn']}""",
          "Point-in-time CPU usage at export time is above the project threshold.",
          "Confirm with historical data (VCF Operations) and rebalance or add capacity.",
          ),
        R("CAP-HOST-MEM", "Host memory usage high", "Capacity", "medium",
          f"""SELECT {HOST}, 'Memory usage ' || memory_usage_pct || '%' AS detail, memory_usage_pct AS value,
                     {_two_level('memory_usage_pct', s['host_mem_warn'], s['host_mem_crit'])}
              FROM host_x WHERE memory_usage_pct >= {s['host_mem_warn']}""",
          "Point-in-time memory usage at export time is above the project threshold.",
          "Rebalance the cluster or add memory.",
          ),
        R("CAP-N1-CPU", f"Cluster cannot absorb {int(s['ha_failures'])} host failure(s) - CPU", "Capacity", "high",
          f"""SELECT {CLUSTER}, 'CPU demand would be ' || n1_cpu_pct || '% of remaining capacity after losing the largest host(s).' AS detail, n1_cpu_pct AS value,
                     CASE WHEN n1_cpu_pct >= 100 THEN 'critical' ELSE 'high' END AS severity
              FROM cluster_x WHERE NOT standalone AND hosts > 1 AND n1_cpu_pct >= 90""",
          "After the configured number of host failures, current CPU demand would exhaust or nearly exhaust the surviving hosts.",
          "Add hosts or move workload out before maintenance; this cluster has no safe room for a rolling upgrade.",
          ("health", "vcf"), "remediate"),
        R("CAP-N1-MEM", f"Cluster cannot absorb {int(s['ha_failures'])} host failure(s) - memory", "Capacity", "high",
          f"""SELECT {CLUSTER}, 'Memory demand would be ' || n1_mem_pct || '% of remaining capacity after losing the largest host(s).' AS detail, n1_mem_pct AS value,
                     CASE WHEN n1_mem_pct >= 100 THEN 'critical' ELSE 'high' END AS severity
              FROM cluster_x WHERE NOT standalone AND hosts > 1 AND n1_mem_pct >= 90""",
          "After the configured number of host failures, current memory demand would exhaust or nearly exhaust the surviving hosts.",
          "Add hosts or memory. A rolling upgrade takes one host out at a time, so this also blocks non-disruptive remediation.",
          ("health", "vcf"), "remediate"),
        R("CAP-HOST-BALLOON", "Host is reclaiming memory (ballooning or swapping)", "Capacity", "high",
          f"""SELECT {HOST}, round(coalesce(vm_ballooned_mib, 0) / 1024, 1) || ' GiB ballooned, ' || round(coalesce(vm_swapped_mib, 0) / 1024, 1) || ' GiB swapped.' AS detail,
                     coalesce(vm_ballooned_mib, 0) + coalesce(vm_swapped_mib, 0) AS value
              FROM host_x WHERE coalesce(vm_ballooned_mib, 0) + coalesce(vm_swapped_mib, 0) > 0""",
          "The host is short of physical memory and is reclaiming it from VMs, which degrades guest performance.",
          "Migrate VMs off the host or add memory; check for memory limits on the affected VMs.",
          ),
        R("CAP-VM-LIMIT", "VM has a CPU or memory limit", "Capacity", "medium",
          f"""SELECT {VM}, concat_ws(', ', CASE WHEN cpu_limit > 0 THEN 'CPU limit ' || cpu_limit::BIGINT || ' MHz' END,
                                         CASE WHEN mem_limit > 0 THEN 'memory limit ' || mem_limit::BIGINT || ' MiB of ' || memory_mib END) AS detail, NULL AS value
              FROM vm_x WHERE (cpu_limit > 0 OR (mem_limit > 0 AND mem_limit < memory_mib)) AND NOT template""",
          "Limits cap the VM below its configured size and cause ballooning, swapping or CPU throttling that the guest cannot see.",
          "Remove the limit and size the VM correctly instead.",
          ),
        R("CAP-VM-OVERSIZED", "VM appears oversized (point-in-time)", "Capacity", "info",
          f"""SELECT {VM}, cpus || ' vCPU at ' || cpu_usage_pct || '% CPU, ' || round(memory_mib / 1024) || ' GiB with ' || mem_active_pct || '% active.' AS detail, cpus AS value
              FROM vm_x WHERE is_on AND cpus >= 4 AND cpu_usage_pct < {s['oversize_cpu_pct']} AND mem_active_pct < {s['oversize_mem_pct']}""",
          "CPU usage and active memory at export time are far below the allocation. RVTools is a single sample, so treat this as a candidate list.",
          "Validate against 30+ days of history before reclaiming resources.",
          ),
        R("CAP-VM-WIDE", "VM wider than a physical NUMA node", "Capacity", "low",
          """SELECT v.source_id, 'vm' AS object_type, v.vm AS object, v.datacenter, v.cluster, v.host,
                     v.cpus || ' vCPU on a host with ' || h.cores_per_cpu || ' cores per socket' ||
                     CASE WHEN v.cpu_hot_add THEN '; CPU hot-add is enabled, which disables vNUMA.' ELSE '.' END AS detail, v.cpus AS value,
                     CASE WHEN v.cpus > h.num_cores THEN 'high' WHEN v.cpu_hot_add THEN 'medium' ELSE 'low' END AS severity
              FROM vm_x v JOIN host_x h ON h.source_id = v.source_id AND h.host = v.host
              WHERE v.is_on AND v.cpus > h.cores_per_cpu""",
          "The VM spans NUMA nodes. That is fine when vNUMA is exposed, but hot-add hides the topology and a VM wider than the host cannot be scheduled efficiently.",
          "Disable CPU hot-add on wide VMs and keep vCPU counts within the host's physical core count.",
          ),
        R("CAP-DS-USED", "Datastore nearly full", "Capacity", "medium",
          f"""SELECT {DS}, used_pct || '% used, ' || free_gib || ' GiB free of ' || capacity_gib || ' GiB.' AS detail, used_pct AS value,
                     {_two_level('used_pct', s['ds_used_warn'], s['ds_used_crit'])}
              FROM datastore_x WHERE used_pct >= {s['ds_used_warn']} AND coalesce(accessible, true)""",
          "Free space is below the project threshold. A full datastore stops every thin-provisioned VM and snapshot on it.",
          "Free space (snapshots, powered-off VMs, orphaned files) or extend the datastore.",
          ),
        R("CAP-DS-OVERPROV", "Datastore heavily over-provisioned", "Capacity", "low",
          f"SELECT {DS}, 'Provisioned ' || prov_ratio || ' x capacity.' AS detail, prov_ratio AS value FROM datastore_x WHERE prov_ratio >= {s['ds_overprov_ratio']}",
          "Thin-provisioned commitments far exceed physical capacity; growth in the guests can fill the datastore quickly.",
          "Monitor growth and set datastore usage alarms; rebalance if growth is expected.",
          ),
        R("CAP-GUEST-DISK", "Guest file system almost full", "Capacity", "medium",
          f"""SELECT p.source_id, 'vm' AS object_type, p.vm AS object, p.datacenter, coalesce(p.cluster, '{STANDALONE}') AS cluster, p.host,
                     p.disk || ' has ' || p.free_pct || '% free (' || round(p.free_mib / 1024, 1) || ' GiB of ' || round(p.capacity_mib / 1024, 1) || ' GiB).' AS detail, p.free_pct AS value
              FROM vm_partition p WHERE p.free_pct < {s['guest_free_pct']} AND p.capacity_mib > 1024""",
          "A guest volume is close to full, which leads to application or OS failure.",
          "Clean up or extend the volume.",
          ),

        # ------------------------------------------------------------------ storage
        R("STO-DS-INACCESSIBLE", "Datastore inaccessible", "Storage", "critical",
          f"SELECT {DS}, 'Datastore is not accessible.' AS detail, NULL AS value FROM datastore_x WHERE NOT accessible",
          "The datastore is reported inaccessible: a path, LUN or NFS export is down, or it is a stale entry.",
          "Restore connectivity or unmount and remove the stale datastore.",
          ("health", "vcf"), "remediate"),
        R("STO-VMFS-OLD", "Datastore on VMFS 5 or earlier", "Storage", "low",
          f"SELECT {DS}, 'VMFS ' || coalesce(version, major_version::VARCHAR) AS detail, major_version AS value FROM datastore_x WHERE type = 'VMFS' AND major_version < 6",
          "VMFS 5 lacks automatic space reclamation and 4Kn support, and cannot be upgraded in place.",
          "Create VMFS 6 datastores and Storage vMotion the VMs across.",
          ("health", "vcf"), "review"),
        R("STO-PATH-DEAD", "Storage device with dead paths", "Storage", "high",
          f"""SELECT source_id, 'host' AS object_type, host AS object, datacenter, coalesce(cluster, '{STANDALONE}') AS cluster, host,
                     coalesce(datastore, disk) || ': one or more paths are dead.' AS detail, NULL AS value
              FROM multipath WHERE 'dead' IN (lower(path_1_state), lower(path_2_state), lower(path_3_state), lower(path_4_state),
                                              lower(path_5_state), lower(path_6_state), lower(path_7_state), lower(path_8_state))""",
          "Path redundancy to the LUN is degraded.",
          "Check HBA, zoning, cabling and array ports.",
          ),
        R("STO-PATH-SINGLE", "Storage device with a single path", "Storage", "high",
          f"""SELECT source_id, 'host' AS object_type, host AS object, datacenter, coalesce(cluster, '{STANDALONE}') AS cluster, host,
                     coalesce(datastore, disk) || ' has only one path.' AS detail, NULL AS value
              FROM multipath WHERE path_1_state IS NOT NULL AND path_2_state IS NULL AND datastore IS NOT NULL""",
          "A single path failure makes the datastore unavailable to this host.",
          "Add a second path through an independent HBA/fabric.",
          ),
        R("STO-SNAP-AGE", "Old snapshot", "Storage", "medium",
          f"""SELECT s.source_id, 'vm' AS object_type, s.vm AS object, s.datacenter, coalesce(s.cluster, '{STANDALONE}') AS cluster, s.host,
                     'Snapshot "' || s.name || '" is ' || date_diff('day', s.taken, x.as_of) || ' days old (' || round(s.size_total_mib / 1024, 1) || ' GiB).' AS detail,
                     date_diff('day', s.taken, x.as_of) AS value,
                     CASE WHEN date_diff('day', s.taken, x.as_of) >= {s['snapshot_age_crit']} THEN 'high' ELSE 'medium' END AS severity
              FROM vm_snapshot s JOIN src_x x USING (source_id) WHERE date_diff('day', s.taken, x.as_of) >= {s['snapshot_age_warn']}""",
          "Snapshots are not backups. Old snapshots grow, slow the VM down and make consolidation risky.",
          "Delete (consolidate) the snapshot after confirming it is no longer needed.",
          ),
        R("STO-SNAP-SIZE", "Large snapshot", "Storage", "medium",
          f"""SELECT source_id, 'vm' AS object_type, vm AS object, datacenter, coalesce(cluster, '{STANDALONE}') AS cluster, host,
                     'Snapshot "' || name || '" is ' || round(size_total_mib / 1024, 1) || ' GiB.' AS detail, size_total_mib / 1024 AS value
              FROM vm_snapshot WHERE size_total_mib / 1024 >= {s['snapshot_size_gib']}""",
          "A large delta takes a long time to consolidate and can stun the VM while it does.",
          "Consolidate during a low-activity window and make sure the datastore has enough free space.",
          ),
        R("STO-CONSOLIDATE", "VM disks need consolidation", "Storage", "high",
          f"SELECT {VM}, 'Consolidation needed.' AS detail, NULL AS value FROM vm_x WHERE consolidation_needed",
          "A snapshot removal left delta disks behind; they keep growing until consolidated.",
          "Run Snapshots > Consolidate on the VM.",
          ),
        R("STO-INDEPENDENT-DISK", "Independent disk (excluded from snapshots)", "Storage", "low",
          f"""SELECT source_id, 'vm' AS object_type, vm AS object, datacenter, coalesce(cluster, '{STANDALONE}') AS cluster, host,
                     label || ' is ' || disk_mode AS detail, NULL AS value FROM vm_disk WHERE disk_mode ILIKE 'independent%'""",
          "Independent disks are skipped by snapshots, so image-level backups do not protect them.",
          "Confirm the disk is protected by another method or change the mode.",
          ),
        R("STO-MULTIWRITER", "Disk shared with multi-writer", "Storage", "info",
          f"""SELECT source_id, 'vm' AS object_type, vm AS object, datacenter, coalesce(cluster, '{STANDALONE}') AS cluster, host,
                     label || ' uses multi-writer sharing.' AS detail, NULL AS value FROM vm_disk WHERE sharing_mode ILIKE '%multiwriter%'""",
          "Multi-writer disks (Oracle RAC, shared-disk clusters) restrict snapshots, Storage vMotion and some backup methods.",
          "Make sure the application cluster design is documented and included in migration planning.",
          ),
        R("STO-ZOMBIE", "Possible orphaned (zombie) file", "Storage", "low",
          """SELECT source_id, 'file' AS object_type, name AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                    message AS detail, NULL AS value FROM health WHERE message_type ILIKE 'zombie%' OR message ILIKE '%zombie%'""",
          "RVTools found a virtual disk file that is not attached to any registered VM.",
          "Verify the file is not used by an unregistered VM or replication product, then delete it to reclaim space.",
          ),

        # ------------------------------------------------------------------ network
        R("NET-UPLINK-REDUNDANCY", "Host has fewer than two active uplinks", "Network", "high",
          f"SELECT {HOST}, nics_up || ' of ' || nics || ' physical NIC(s) have link.' AS detail, nics_up AS value FROM host_x WHERE nics > 0 AND nics_up < 2",
          "With a single connected uplink, one cable, port or switch failure isolates the host.",
          "Restore or add a second uplink.",
          ("health", "vcf"), "remediate"),
        R("NET-NIC-DOWN", "Physical NIC without link", "Network", "low",
          f"""SELECT source_id, 'host' AS object_type, host AS object, datacenter, coalesce(cluster, '{STANDALONE}') AS cluster, host,
                     device || ' (' || coalesce(driver, '?') || ') has no link.' AS detail, NULL AS value FROM host_nic WHERE coalesce(speed_mbps, 0) = 0""",
          "The NIC is present but down. It may be unused, or it may be a failed redundant uplink.",
          "Confirm whether the port is expected to be connected.",
          ),
        R("NET-PROMISCUOUS", "Port group accepts promiscuous mode", "Security", "medium",
          f"""SELECT source_id, 'portgroup' AS object_type, port_group AS object, any_value(datacenter) AS datacenter,
                     coalesce(cluster, '{STANDALONE}') AS cluster, NULL AS host,
                     'Promiscuous mode: Accept on ' || switch || ' (' || count(*) || ' host(s))' AS detail, count(*) AS value
              FROM vport WHERE promiscuous GROUP BY source_id, cluster, switch, port_group
              UNION ALL
              SELECT source_id, 'portgroup', port, NULL, NULL, NULL, 'Promiscuous mode: Accept (VDS ' || switch || ')', NULL FROM dvport WHERE promiscuous""",
          "VMs on the port group can see all traffic on the VLAN.",
          "Set promiscuous mode to Reject unless a documented appliance (IDS, nested ESXi) needs it.",
          ),
        R("NET-FORGED", "Port group accepts forged transmits or MAC changes", "Security", "low",
          f"""SELECT source_id, 'portgroup' AS object_type, port_group AS object, any_value(datacenter) AS datacenter,
                     coalesce(cluster, '{STANDALONE}') AS cluster, NULL AS host,
                     concat_ws(', ', CASE WHEN bool_or(forged_transmits) THEN 'forged transmits' END, CASE WHEN bool_or(mac_changes) THEN 'MAC changes' END)
                       || ' accepted on ' || switch || ' (' || count(*) || ' host(s))' AS detail, count(*) AS value
              FROM vport WHERE forged_transmits OR mac_changes GROUP BY source_id, cluster, switch, port_group
              UNION ALL
              SELECT source_id, 'portgroup', port, NULL, NULL, NULL,
                     concat_ws(', ', CASE WHEN forged_transmits THEN 'forged transmits' END, CASE WHEN mac_changes THEN 'MAC changes' END) || ' accepted (VDS ' || switch || ')', NULL
              FROM dvport WHERE forged_transmits OR mac_changes""",
          "Guests can impersonate other MAC addresses on these port groups (the standard-switch default).",
          "Set both policies to Reject unless clustering or nested virtualisation requires them.",
          ),
        R("NET-VNIC-E1000", "Emulated E1000/E1000e adapter", "VM configuration", "info",
          f"""SELECT source_id, 'vm' AS object_type, vm AS object, datacenter, coalesce(cluster, '{STANDALONE}') AS cluster, host,
                     nic_label || ' is ' || adapter AS detail, NULL AS value FROM vm_nic WHERE lower(adapter) IN ('e1000', 'e1000e') AND NOT coalesce(template, false)""",
          "Emulated adapters use more CPU and have lower throughput than VMXNET3.",
          "Switch to VMXNET3 where the guest supports it.",
          ),
        R("NET-VNIC-DISCONNECTED", "Powered-on VM with a disconnected NIC", "VM configuration", "low",
          f"""SELECT source_id, 'vm' AS object_type, vm AS object, datacenter, coalesce(cluster, '{STANDALONE}') AS cluster, host,
                     nic_label || ' on ' || coalesce(network, '?') || ' is not connected.' AS detail, NULL AS value
              FROM vm_nic WHERE lower(powerstate) = 'poweredon' AND NOT connected""",
          "The adapter is disconnected at the virtual hardware level.",
          "Reconnect it or remove the unused adapter.",
          ),

        # ------------------------------------------------------------------ VM configuration
        R("VM-STATE-INVALID", "VM is orphaned, inaccessible or invalid", "VM configuration", "high",
          f"SELECT {VM}, 'Connection state: ' || connection_state AS detail, NULL AS value FROM vm_x WHERE lower(connection_state) NOT IN ('connected', '')",
          "vCenter cannot manage the VM: its files or its host registration are missing.",
          "Re-register the VM from its datastore or remove the stale inventory entry.",
          ("health", "vcf"), "remediate"),
        R("VM-CD-CONNECTED", "CD/DVD drive connected", "VM configuration", "low",
          f"""SELECT source_id, 'vm' AS object_type, vm AS object, datacenter, coalesce(cluster, '{STANDALONE}') AS cluster, host,
                     device_node || ': ' || coalesce(device_type, '?') AS detail, NULL AS value,
                     CASE WHEN device_type ILIKE '%host device%' OR device_type ILIKE 'ISO [datastore1%' THEN 'medium' ELSE 'low' END AS severity
              FROM vm_cd WHERE connected""",
          "A connected ISO or host device can block vMotion and therefore host maintenance mode.",
          "Disconnect the device.",
          ("health", "vcf"), "review"),
        R("VM-USB", "USB device attached", "VM configuration", "low",
          f"""SELECT source_id, 'vm' AS object_type, vm AS object, datacenter, coalesce(cluster, '{STANDALONE}') AS cluster, host,
                     device_node || ': ' || coalesce(device_type, '?') AS detail, NULL AS value FROM vm_usb WHERE connected""",
          "A host-attached USB device (often a license dongle) pins the VM to its host.",
          "Move the dongle to a network USB hub or plan downtime for host maintenance.",
          ("health", "vcf"), "review"),
        R("VM-CPU-HOTADD", "CPU hot-add enabled on a large VM", "VM configuration", "low",
          f"SELECT {VM}, cpus || ' vCPU with CPU hot-add (vNUMA disabled).' AS detail, cpus AS value FROM vm_x WHERE cpu_hot_add AND cpus >= 8 AND NOT template",
          "CPU hot-add turns off vNUMA, so the guest sees a flat topology and can schedule poorly on large VMs.",
          "Disable CPU hot-add unless it is actually used.",
          ),
        R("VM-LATENCY-HIGH", "Latency sensitivity set to high", "VM configuration", "info",
          f"SELECT {VM}, 'Latency sensitivity: ' || latency_sensitivity AS detail, NULL AS value FROM vm_x WHERE lower(latency_sensitivity) = 'high'",
          "High latency sensitivity needs full CPU and memory reservations and reduces consolidation.",
          "Confirm the setting is intentional and reservations are in place.",
          ),
        R("VM-SUSPENDED", "Suspended VM", "VM configuration", "low",
          f"SELECT {VM}, 'VM is suspended.' AS detail, NULL AS value FROM vm_x WHERE lower(powerstate) = 'suspended'",
          "Suspended VMs hold a memory state file tied to the CPU feature set and cannot always resume after a host upgrade.",
          "Resume or power off before host maintenance.",
          ("health", "vcf"), "review"),
        R("VM-POWERED-OFF", "Powered-off VM", "VM configuration", "info",
          f"SELECT {VM}, round(in_use_mib / 1024, 1) || ' GiB in use on ' || coalesce(datastore, '?') AS detail, in_use_mib / 1024 AS value FROM vm_x WHERE lower(powerstate) = 'poweredoff' AND NOT template AND lower(connection_state) = 'connected'",
          "Powered-off VMs still consume storage and licences in some models.",
          "Review with owners; archive or delete what is no longer needed.",
          ),
        R("VM-DUP-UUID", "Duplicate BIOS UUID", "VM configuration", "medium",
          f"""SELECT {VM}, 'BIOS UUID ' || vm_uuid || ' is shared by ' || n || ' VMs.' AS detail, n AS value
              FROM (SELECT *, count(*) OVER (PARTITION BY vm_uuid) AS n FROM vm_x WHERE vm_uuid IS NOT NULL AND NOT template) WHERE n > 1""",
          "Cloned VMs share a BIOS UUID, which confuses backup, monitoring and licensing tools that key on it.",
          "Regenerate the UUID on the copies.",
          ),

        # ------------------------------------------------------------------ vSphere Supervisor (VEAT Collector exports)
        R("SV-CONFIG-STATUS", "Supervisor is not running", "Supervisor", "high",
          f"""SELECT {SV}, 'Configuration status ' || config_status || coalesce(': ' || nullif(messages, ''), '') AS detail, NULL AS value,
                     CASE WHEN config_status = 'ERROR' THEN 'critical' ELSE 'high' END AS severity
              FROM sv_x WHERE config_status NOT IN ('', 'RUNNING')""",
          "vCenter reports the Supervisor as configuring, removing or in error: its Kubernetes control plane is not fully available.",
          "Check Workload Management / Supervisor Management in the vSphere Client and resolve the reported condition before any upgrade, converge or import.",
          ("health", "vcf"), "remediate"),
        R("SV-K8S-STATUS", "Supervisor Kubernetes is not ready", "Supervisor", "high",
          f"""SELECT {SV}, 'Kubernetes status ' || k8s_status || coalesce(': ' || nullif(messages, ''), '') AS detail, NULL AS value,
                     CASE WHEN k8s_status = 'ERROR' THEN 'critical' ELSE 'high' END AS severity
              FROM sv_x WHERE k8s_status NOT IN ('', 'READY')""",
          "The Supervisor's Kubernetes control plane reports a warning or an error (for example a control plane node not ready).",
          "Fix the control plane nodes (the Messages column names them) before upgrading vCenter or the Supervisor.",
          ("health", "vcf"), "remediate"),
        R("SV-HAPROXY", "Supervisor behind an HAProxy load balancer", "Supervisor", "medium",
          f"""SELECT {SV}, 'VDS networking with ' || coalesce(load_balancers, 'HAProxy') AS detail, NULL AS value
              FROM sv_x WHERE lb = 'HAProxy'""",
          "vDS + HAProxy is deprecated in VCF 9.0 (KB 420255), and Broadcom's VCF Upgrade Planner asks to redeploy such a Supervisor "
          "with a supported load balancer before upgrading to 9.x. VCF 9.1 converge and import list Supervisor clusters with Avi as supported.",
          "Plan to redeploy the Supervisor with Avi Load Balancer, NSX (VPC) or the Foundation Load Balancer (vCenter 9.x) and move its workloads.",
          ("health", "vcf"), "remediate", src.get("kb420255")),
        R("SV-K8S-BELOW", f"Supervisor Kubernetes below what {release['label']} supports", "Supervisor", "high",
          f"""SELECT {SV}, 'Kubernetes ' || coalesce(k8s_label, k8s_version) || ': vCenter {release['id']} supports Supervisor Kubernetes {win_text}. '
                     || 'Upgrade the Supervisor one minor version at a time to at least {supervisor.minor_label(win_lo)} before the vCenter upgrade'
                     || CASE WHEN k8s_minor < {win_lo} - 1 THEN ' (a later Kubernetes version may first need an intermediate vCenter release)' ELSE '' END
                     || '.' AS detail, k8s_minor / 100.0 AS value
              FROM sv_x WHERE k8s_minor IS NOT NULL AND k8s_minor < {win_lo}""",
          f"Each vCenter release supports three Supervisor Kubernetes minor versions; the vCenter of {release['label']} supports {win_text}. "
          "A Supervisor below that window blocks the vCenter upgrade (KB 428824), and since vCenter 9.0 the Supervisor is no longer upgraded automatically.",
          "Upgrade the Supervisor's Kubernetes version in vCenter before upgrading vCenter; use the VKS Upgrade Planner for the exact path.",
          ("vcf",), "remediate", src.get("supervisor91rn")),
        R("SV-K8S-ABOVE", f"Supervisor Kubernetes newer than {release['label']} supports", "Supervisor", "high",
          f"""SELECT {SV}, 'Kubernetes ' || coalesce(k8s_label, k8s_version) || ': vCenter {release['id']} supports only {win_text}; '
                     || 'a Supervisor cannot be downgraded, so choose a later VCF 9.1 release.' AS detail, k8s_minor / 100.0 AS value
              FROM sv_x WHERE k8s_minor IS NOT NULL AND k8s_minor > {win_hi}""",
          f"The Supervisor already runs a Kubernetes version newer than the vCenter of {release['label']} supports.",
          "Target a later VCF 9.1 release whose vCenter supports this Kubernetes version.",
          ("vcf",), "blocker", src.get("supervisor91rn")),
        R("SV-NSX-SEGMENTS", "Supervisor on classic NSX segment networking", "Supervisor", "info",
          f"""SELECT {SV}, 'NSX segment networking (NCP)' || coalesce(', tier-0 ' || nsx_t0, '') AS detail, NULL AS value
              FROM sv_x WHERE network_provider = 'NSXT_CONTAINER_PLUGIN'""",
          svr.get("nsx_segments") or "The vSphere Client in 9.1 no longer deploys Supervisors on classic NSX segment networking.",
          "Keep running it as it is; design new Supervisors on NSX VPC (or VDS) networking.",
          ("health", "vcf"), "review", src.get("supervisor91rn")),
        R("SV-UPDATE-AVAILABLE", "Supervisor Kubernetes update available", "Supervisor", "info",
          f"""SELECT {SV}, 'Running ' || coalesce(k8s_label, k8s_version) || '; vCenter offers '
                     || array_to_string(list_transform(string_split(available_versions, ','),
                                                       v -> coalesce(nullif(regexp_extract(trim(v), 'v?(\\d+\\.\\d+(\\.\\d+)?)', 1), ''), trim(v))), ', ')
                     AS detail, NULL AS value
              FROM sv_x WHERE available_versions IS NOT NULL""",
          "vCenter already holds a newer Supervisor Kubernetes version for this Supervisor.",
          "Upgrade one minor version at a time, after checking the VKS and ClusterClass prerequisites in the release notes.",
          ),
        R("SV-NS-ERROR", "vSphere Namespace in error", "Supervisor", "high",
          """SELECT n.source_id, 'namespace' AS object_type, n.namespace AS object, s.datacenter, n.clusters AS cluster, NULL AS host,
                     'Namespace on ' || n.supervisor || coalesce(': ' || nullif(n.messages, ''), '') AS detail, NULL AS value
              FROM sv_ns_x n LEFT JOIN sv_x s USING (source_id, supervisor) WHERE n.config_status = 'ERROR'""",
          "vCenter reports the vSphere Namespace's configuration in error: its workloads, network or storage may not be provisioned.",
          "Open the namespace in the vSphere Client and resolve the reported condition (network, storage policy or quota).",
          ),
        R("SV-NS-NO-LIMITS", "vSphere Namespace without resource limits", "Supervisor", "low",
          """SELECT n.source_id, 'namespace' AS object_type, n.namespace AS object, s.datacenter, n.clusters AS cluster, NULL AS host,
                     'No ' || concat_ws(', ', CASE WHEN n.cpu_limit_mhz IS NULL THEN 'CPU' END, CASE WHEN n.mem_limit_mib IS NULL THEN 'memory' END,
                                        CASE WHEN n.storage_limit_mib IS NULL THEN 'storage' END) || ' limit on ' || n.supervisor AS detail,
                     NULL AS value
              FROM sv_ns_x n LEFT JOIN sv_x s USING (source_id, supervisor)
              WHERE n.cpu_limit_mhz IS NULL OR n.mem_limit_mib IS NULL OR n.storage_limit_mib IS NULL""",
          "Without limits one namespace can consume the whole Supervisor's CPU, memory or storage.",
          "Set CPU, memory and storage limits that match what the team was promised.",
          ),
        R("SV-SERVICE-PENDING", "Supervisor Service not at its desired version", "Supervisor", "medium",
          """SELECT v.source_id, 'supervisor_service' AS object_type, v.service || ' on ' || v.supervisor AS object, s.datacenter,
                     array_to_string(s.cluster_list, ', ') AS cluster, NULL AS host,
                     'Installed ' || coalesce(nullif(v.installed_version, ''), '?') || ', desired ' || coalesce(nullif(v.desired_version, ''), '?')
                     || coalesce(' (' || nullif(v.config_status, '') || ')', '') AS detail, NULL AS value,
                     CASE WHEN v.config_status = 'ERROR' THEN 'high' ELSE 'medium' END AS severity
              FROM sv_svc_x v LEFT JOIN sv_x s USING (source_id, supervisor)
              WHERE v.supervisor IS NOT NULL AND (v.pending OR v.config_status = 'ERROR')""",
          "An installation or upgrade of the Supervisor Service did not finish, or it is in error.",
          "Check the service under Supervisor Services and finish or roll back the upgrade.",
          ),
        R("SV-IPBLOCK-USAGE", "NSX IP block running out of addresses", "Network", "medium",
          f"""SELECT source_id, 'ip_block' AS object_type, ip_block AS object, NULL AS datacenter, NULL AS cluster, NULL AS host,
                     kind || ' block of project ' || coalesce(project, '?') || ': ' || used_ips || ' of ' || total_ips || ' addresses used ('
                     || used_pct || ' %)' AS detail, used_pct AS value,
                     CASE WHEN used_pct >= {ipb_crit} THEN 'high' ELSE 'medium' END AS severity
              FROM ipblock_x WHERE used_pct >= {ipb_warn}""",
          f"VPCs, public subnets and NAT addresses come out of this block; at {ipb_warn} % used new VPCs or load balancers may soon fail to get addresses.",
          "Add a CIDR to the block, or free addresses that are no longer needed.",
          ),
    ]
    # VMware Cloud Director (VEAT Collector 1.8+ Cloud Director exports): health and VCF Automation migration checks.
    rules += vcdrules.build(Rule, refdata.vcfa_migration(), src)
    rules += vcfopsrules.build(Rule, release["id"], refdata.vcf_operations(), src)
    # As-built sources (VEAT Collector 1.11+): product health sheets and the vCenter configuration sheets.
    rules += asbuiltrules.build(Rule, src)
    return rules


def catalogue(s: dict[str, Any]) -> list[dict[str, Any]]:
    """Rule metadata without SQL, for the UI and exports."""
    return [{k: getattr(r, k) for k in ("id", "title", "category", "severity", "description", "recommendation",
                                         "readiness", "reference")} | {"tracks": list(r.tracks)}
            for r in build(s)]
