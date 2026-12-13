"""VCF 9.1 import and convergence: can each vCenter become part of a VCF 9.1 fleet as it is?

Two paths, both taking a vCenter with **all** of its clusters:

* **Converge** - the VCF Installer turns the vCenter into the management domain of a new VCF instance;
* **Import** - VCF Operations adds the vCenter to an existing VCF fleet as a workload domain.

Every vCenter is checked against the 9.1 requirements in the reference pack (``vcf.converge_import``) with what
RVTools shows: versions and back-in-time builds, distributed switches and where the VMkernel adapters live,
static addressing, host naming, DRS, shared storage, where the vCenter VM runs, the appliances present and, for
convergence, whether the management cluster can host the VCF management components. What an export cannot show
(Enhanced Linked Mode, vLCM images, VCHA, DNS, NSX versions …) is a manual checklist shared by the project.

Evaluated when the page is read, from the derived tables; nothing is stored except the checklist answers.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from typing import Any

import duckdb

from ..store import rows
from . import mgmt, refdata, supervisor, vcfops

Cur = duckdb.DuckDBPyConnection

PATHS = ("converge", "import")
RANK = {"fail": 0, "warn": 1, "manual": 2, "info": 3, "pass": 4, "na": 5}
CORE_MGMT = ("vcenter", "nsx_manager", "sddc_manager", "vcf_operations", "vcfms", "license_server", "lifecycle",
             "identity", "automation", "ops_logs", "cloud_proxy", "vcf_installer", "cloud_builder")
_IP = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def _check(cid: str, label: str, area: str, converge: str, imp: str, detail: str, *, objects: list[str] | None = None,
           remediation: str = "", ref: str | None = None, detail_import: str | None = None) -> dict[str, Any]:
    objs = list(objects or [])
    return {"id": cid, "label": label, "area": area, "converge": converge, "import": imp, "detail": detail,
            "detail_import": detail_import, "objects": objs[:60], "count": len(objs), "remediation": remediation, "ref": ref}


def _ver_num(v: str | None) -> int:
    return refdata.version_num(v) if v else 0


def _vc_release(vc: dict[str, Any], builds: list[list[Any]]) -> tuple[str | None, date | None]:
    """Label and release date of a vCenter build, by build number or by version + patch level."""
    by_build = {int(b[0]): b for b in builds}
    by_version = {b[2]: b for b in builds}
    hit = None
    try:
        hit = by_build.get(int(str(vc.get("vc_build") or "").strip() or 0))
    except ValueError:
        hit = None
    if hit is None and vc.get("vc_version") and vc.get("patch_level"):
        hit = by_version.get(f"{vc['vc_version']}.{str(vc['patch_level']).strip()}")
    if hit is None:
        return None, None
    return hit[1], date.fromisoformat(hit[3])


def _path_status(label: str | None, released: date | None, num: int, minimum: dict[str, int], ga: date,
                 rel: dict[str, list[str]]) -> dict[str, tuple[str, str]]:
    """(status, reason) per path for one component release (vCenter or ESX)."""
    out = {}
    for path in PATHS:
        if num and num < minimum[path]:
            out[path] = ("fail", "below the minimum source release")
        elif label and label in rel.get(f"{path}_unsupported", []):
            out[path] = ("fail", f"{label} cannot be used with this VCF release (KB 450972)")
        elif label and label in rel.get(f"{path}_unconfirmed", []):
            out[path] = ("warn", f"{label}: support not confirmed for this VCF release (KB 450972)")
        elif path == "import" and num and num < 90000:
            # Import onboards vCenter and hosts on their 8.0 U3 builds without upgrading them, so the back-in-time
            # rule does not apply: every 8.0 U3a+ build can be imported (KB 450972).
            out[path] = ("pass", "imported as is: back-in-time does not apply (KB 450972)" if released and released > ga else "")
        elif released and released > ga:
            out[path] = ("fail", f"{label} was released after the target VCF release (back-in-time)")
        elif not label:
            out[path] = ("warn", "build not in the reference data: back-in-time status unknown")
        else:
            out[path] = ("pass", "")
    return out


# ---- facts ----------------------------------------------------------------------------------------------------

def _facts(cur: Cur) -> dict[str, Any]:
    vcs = rows(cur, """
        SELECT x.source_id, x.vcenter, x.vc_version, x.vc_build, x.vc_num, x.as_of, v.patch_level, v.fullname
        FROM src_x x LEFT JOIN (SELECT source_id, any_value(patch_level) AS patch_level, any_value(fullname) AS fullname
                                FROM vsource GROUP BY 1) v ON v.source_id = x.source_id
        ORDER BY x.source_id""")
    hosts = rows(cur, """
        SELECT h.source_id, h.host, h.cluster, h.datacenter, h.standalone, h.esx_num, h.esx_build, h.esx_label,
               b.released AS esx_released, h.nics_10g, h.vds_count
        FROM host_x h LEFT JOIN ref_build b ON b.build = h.esx_build ORDER BY h.source_id, h.cluster, h.host""")
    clusters = rows(cur, """
        WITH ds AS (
            SELECT h.source_id, h.cluster, d.name, any_value(d.type) AS type, count(DISTINCT dh.host) AS n
            FROM ds_host dh JOIN host_x h ON h.source_id = dh.source_id AND h.host = dh.host
            JOIN datastore_x d ON d.source_id = dh.source_id AND d.name = dh.datastore
            WHERE NOT coalesce(d.is_local, false) AND coalesce(d.accessible, true) GROUP BY 1, 2, 3)
        SELECT c.source_id, c.vcenter, c.datacenter, c.cluster, c.hosts, c.drs_enabled, c.drs_behavior, c.ha_enabled,
               count(ds.name) FILTER (WHERE ds.n = c.hosts) AS shared_ds,
               string_agg(DISTINCT ds.type, ', ' ORDER BY ds.type) FILTER (WHERE ds.n = c.hosts) AS shared_types,
               count(ds.name) FILTER (WHERE ds.type = 'VVOL') AS vvols,
               coalesce(bool_or(ds.type = 'VSAN'), false) AS has_vsan,
               any_value(r.verdict) AS readiness, any_value(coalesce(ct.tags, []::VARCHAR[])) AS tags
        FROM cluster_x c
        LEFT JOIN ds ON ds.source_id = c.source_id AND ds.cluster = c.cluster
        LEFT JOIN cluster_readiness r ON r.source_id = c.source_id AND r.cluster = c.cluster
        LEFT JOIN cluster_tag ct ON ct.vcenter = coalesce(c.vcenter, '') AND ct.cluster = c.cluster
        WHERE NOT c.standalone
        GROUP BY c.source_id, c.vcenter, c.datacenter, c.cluster, c.hosts, c.drs_enabled, c.drs_behavior, c.ha_enabled
        ORDER BY c.source_id, c.datacenter, c.cluster""")
    vmks = rows(cur, """
        SELECT source_id, host, cluster, device, port_group, traffic, switch_type, dhcp, ip, vlan_id, vlan_label FROM vmk_x
        ORDER BY source_id, host, device""")
    switches = rows(cur, "SELECT source_id, switch, version, vendor, datacenter FROM dvswitch ORDER BY source_id, switch")
    dup_names = rows(cur, """
        SELECT source_id, datacenter, port_group, list(DISTINCT switch_type || ' ' || switch ORDER BY switch_type || ' ' || switch) AS where_
        FROM pg_x WHERE NOT is_uplink
        GROUP BY 1, 2, 3
        HAVING count(DISTINCT switch) FILTER (WHERE switch_type = 'VDS') > 1
            OR (count(*) FILTER (WHERE switch_type = 'VDS') > 0 AND count(*) FILTER (WHERE switch_type = 'VSS') > 0)
        ORDER BY 1, 2, 3""")
    appliances = rows(cur, f"""
        SELECT v.source_id, v.vm, v.dns_name, v.cluster, v.vmw_id, v.vmw_confidence, coalesce(ct.tags, []::VARCHAR[]) AS tags
        FROM vm_x v
        LEFT JOIN (SELECT DISTINCT source_id, cluster, vcenter FROM cluster_x) c ON c.source_id = v.source_id AND c.cluster = v.cluster
        LEFT JOIN cluster_tag ct ON ct.vcenter = coalesce(c.vcenter, '') AND ct.cluster = v.cluster
        WHERE v.vmw_id IN ('vcenter', 'nsx_manager', 'nsx_edge', 'sddc_manager', 'supervisor', {", ".join(f"'{x}'" for x in CORE_MGMT)})
          AND NOT v.template""")
    return {"vcs": vcs, "hosts": hosts, "clusters": clusters, "vmks": vmks, "switches": switches, "dup_names": dup_names,
            "appliances": appliances}


def _by_source(items: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for i in items:
        out[i["source_id"]].append(i)
    return out


def _vc_vm(vc_name: str, appliances: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The VM running this vCenter, wherever it is in the project (matched on FQDN or short name)."""
    fq = (vc_name or "").lower()
    short = fq.split(".")[0]
    best = None
    for a in appliances:
        if a["vmw_id"] != "vcenter":
            continue
        name, dns = (a["vm"] or "").lower(), (a["dns_name"] or "").lower()
        if fq and (dns == fq or name == fq):
            return a
        if short and (dns.split(".")[0] == short or name == short) and best is None:
            best = a
    return best


# ---- evaluation ---------------------------------------------------------------------------------------------

def _verdict(path: str, checks: list[dict[str, Any]], manual: list[dict[str, Any]]) -> dict[str, Any]:
    """fix_first: a check failed (or a manual item was answered 'fail'); review: warnings or open manual items."""
    fails = [c["label"] for c in checks if c[path] == "fail"] + \
            [m["title"] for m in manual if path in m["paths"] and m["status"] == "fail"]
    warns = [c["label"] for c in checks if c[path] == "warn"]
    open_ = [m["title"] for m in manual if path in m["paths"] and m["status"] == "manual"] + \
            [c["label"] for c in checks if c[path] == "manual"]
    return {"verdict": "fix_first" if fails else "review" if warns or open_ else "ready",
            "fails": fails, "warnings": warns, "manual_open": len(open_)}


def analysis(cur: Cur, s: dict[str, Any], model: str = "ha_small", supervisor_size: str | None = "detected") -> dict[str, Any]:
    pack = refdata.load()
    ci = refdata.converge_import()
    vcf = pack["vcf"]
    release = next((r for r in vcf["releases"] if r["id"] == s["vcf_release"]), vcf["releases"][-1])
    rel = ci["releases"].get(release["id"], {})
    ga = date.fromisoformat(release["ga"])
    builds = refdata.vcenter_builds()
    min_vc = {p: _ver_num(ci["min_vcenter"][p].replace(" U", ".").replace("U", "")) for p in PATHS}
    min_vc_build = ci["min_vcenter_build"]
    min_esx = {p: _ver_num(ci["min_esx"][p]) for p in PATHS}
    min_vds = _ver_num(ci["min_vds"])
    sv_size, sv_detected = supervisor.resolve_size(cur, supervisor_size, supervisor.management_clusters(cur))
    req = mgmt.requirement({"model": model, "supervisor_size": sv_size})
    sv_rules = refdata.supervisor_rules()
    window = supervisor.k8s_window(release["id"])
    sv_by = supervisor.by_source(cur)
    ha = bool(req["model"]["ha"])
    rules = mgmt._rules({}, s)
    facts_by_cluster = {(f["source_id"], f["cluster"]): f for f in mgmt.cluster_facts(cur, [])}

    f = _facts(cur)
    hosts_by, clusters_by, vmks_by = _by_source(f["hosts"]), _by_source(f["clusters"]), _by_source(f["vmks"])
    sw_by, dup_by = _by_source(f["switches"]), _by_source(f["dup_names"])
    apps_by = _by_source(f["appliances"])
    vc_names = {v["source_id"]: v["vcenter"] for v in f["vcs"]}

    # Which vCenter becomes the management domain? The one with clusters tagged Management, else the one with the
    # most management appliances; every other vCenter is an import candidate.
    def score(v: dict[str, Any]) -> tuple[int, int, int]:
        cl = clusters_by.get(v["source_id"], [])
        tagged = sum(1 for c in cl if "management" in (c["tags"] or []))
        apps = sum(1 for a in apps_by.get(v["source_id"], []) if a["vmw_id"] in CORE_MGMT)
        return tagged, apps, len(hosts_by.get(v["source_id"], []))
    candidate = max(f["vcs"], key=score)["source_id"] if f["vcs"] else None

    # manual answers (shared with the readiness checklist storage)
    state = {r["item_id"]: r for r in rows(cur, "SELECT item_id, status, note FROM checklist_state WHERE item_id LIKE 'conv-%'")}
    manual = [{**m, "status": state.get(m["id"], {}).get("status", "open"), "note": state.get(m["id"], {}).get("note", "")}
              for m in ci["manual"]]

    vcenters, cluster_rows = [], []
    in_vcf = vcfops.vcenter_membership(cur)     # vCenters that already are a domain of a VCF instance (VCF Operations export)
    for v in f["vcs"]:
        sid, name = v["source_id"], v["vcenter"] or f"source {v['source_id']}"
        hs, cls, vk = hosts_by.get(sid, []), clusters_by.get(sid, []), vmks_by.get(sid, [])
        apps = apps_by.get(sid, [])
        checks: list[dict[str, Any]] = []
        issues: dict[str, list[str]] = defaultdict(list)       # cluster -> labels of failing checks
        warn_clusters: set[str] = set()

        # 1. vCenter release
        label, released = _vc_release(v, builds)
        vnum = int(v["vc_num"] or 0)
        st = _path_status(label, released, vnum, min_vc, ga, rel)
        try:
            bnum = int(str(v["vc_build"] or "0").strip())
        except ValueError:
            bnum = 0
        if vnum == min_vc["import"] and bnum and bnum < int(min_vc_build["import"]):     # 8.0 U3 GA converges, imports need U3a
            st["import"] = ("fail", f"import needs vCenter {ci['min_vcenter']['import']} or later")
        vc_text = f"vCenter {label or v['vc_version'] or '?'} (build {v['vc_build'] or '?'})"
        checks.append(_check(
            "vcenter_version", "vCenter release", "Lifecycle", st["converge"][0], st["import"][0],
            f"{vc_text}: {st['converge'][1] or 'supported'} for convergence",
            detail_import=f"{vc_text}: {st['import'][1] or 'supported'} for import",
            remediation=f"Converge needs vCenter {ci['min_vcenter']['converge']}+ on a build released before {release['label']} "
                        f"(back-in-time, KB 450972), or a later VCF 9.1.x target; import needs {ci['min_vcenter']['import']}+.",
            ref=ci["sources"]["back_in_time"]))

        # 2. ESX releases
        below = [h for h in hs if (h["esx_num"] or 0) < min_esx["converge"]]
        bit: dict[str, list[str]] = {p: [] for p in PATHS}
        warn_bit: dict[str, list[str]] = {p: [] for p in PATHS}
        for h in hs:
            if (h["esx_num"] or 0) < min_esx["converge"]:
                continue
            hst = _path_status(h["esx_label"] if h["esx_released"] else None, h["esx_released"], h["esx_num"] or 0, min_esx, ga, rel)
            for p in PATHS:
                if hst[p][0] == "fail":
                    bit[p].append(f"{h['host']} ({h['esx_label']})")
                elif hst[p][0] == "warn" and h["esx_released"]:
                    warn_bit[p].append(f"{h['host']} ({h['esx_label']})")
        for h in below:
            issues[h["cluster"]].append("ESX release")
        late = {h["host"] for p in PATHS for h in hs if f"{h['host']} ({h['esx_label']})" in bit[p]}
        unsure = {h["host"] for p in PATHS for h in hs if f"{h['host']} ({h['esx_label']})" in warn_bit[p]}
        for h in hs:
            if h["host"] in late:
                issues[h["cluster"]].append("ESX build not supported for the target release")
            elif h["host"] in unsure:
                warn_clusters.add(h["cluster"])
        esx_st = {p: "fail" if below or bit[p] else "warn" if warn_bit[p] else "pass" for p in PATHS}
        labels = sorted({h["esx_label"] or "?" for h in hs})

        esx_detail = {p: ((f"{len(below)} host(s) below ESX {ci['min_esx'][p]}" if below else "Every host runs ESX 8.0 U3 or later")
                          + (f"; {len(bit[p])} on a build not supported for {'convergence' if p == 'converge' else 'import'} "
                             f"with {release['label']}" if bit[p] else "")
                          + (f"; {len(warn_bit[p])} on a build whose support is not confirmed for {release['label']} "
                             "(KB 450972)" if warn_bit[p] else "")
                          + f". Releases: {', '.join(labels)}") for p in PATHS}
        checks.append(_check(
            "esx_version", "ESX release", "Lifecycle", esx_st["converge"], esx_st["import"], esx_detail["converge"],
            detail_import=esx_detail["import"],
            objects=[f"{h['host']} ({h['esx_label']})" for h in below] + sorted(set(bit["converge"]) | set(bit["import"])
                                                                              | set(warn_bit["converge"]) | set(warn_bit["import"])),
            remediation="Upgrade the hosts to ESX 8.0 U3 or later, on a build released before the target VCF release.",
            ref=ci["sources"]["back_in_time"]))

        # 3. distributed switches
        sws = sw_by.get(sid, [])
        old_sw = [f"{w['switch']} ({w['version']})" for w in sws if w["version"] and _ver_num(w["version"]) < min_vds]
        foreign = [f"{w['switch']} ({w['vendor']})" for w in sws if w["vendor"] and "vmware" not in w["vendor"].lower()]
        no_vds_hosts = [h["host"] for h in hs if not h["vds_count"]]
        for h in hs:
            if not h["vds_count"]:
                issues[h["cluster"]].append("No distributed switch")
        vds_fail = (not sws) or bool(old_sw or foreign or no_vds_hosts)
        detail = ("No vSphere Distributed Switch: vCenter instances without a VDS are not supported" if not sws else
                  "; ".join(x for x in (
                      f"{len(old_sw)} switch(es) older than VDS {ci['min_vds'][:3]}" if old_sw else "",
                      f"{len(foreign)} third-party switch(es)" if foreign else "",
                      f"{len(no_vds_hosts)} host(s) on no distributed switch" if no_vds_hosts else "") if x)
                  or f"{len(sws)} VMware distributed switch(es), version {ci['min_vds'][:3]} or later")
        checks.append(_check("vds", "Distributed switches", "Network", "fail" if vds_fail else "pass", "fail" if vds_fail else "pass", detail,
                             objects=old_sw + foreign + no_vds_hosts,
                             remediation="Upgrade distributed switches to 8.0 or later and connect every host to one; third-party (Cisco) virtual switches are not supported.",
                             ref=ci["sources"]["converge"]))

        # 4. VMkernel adapters on standard switches, DHCP, several adapters for one traffic type
        on_vss = [k for k in vk if k["switch_type"] == "VSS"]
        for k in on_vss:
            issues[k["cluster"]].append("VMkernel on a standard switch")
        checks.append(_check(
            "vmk_vds", "VMkernel adapters on the distributed switch", "Network", "fail" if on_vss else "pass", "fail" if on_vss else "pass",
            f"{len(on_vss)} VMkernel adapter(s) on standard switches on {len({k['host'] for k in on_vss})} host(s): mixed standard and distributed switches are supported only when the VMkernel adapters are on the VDS"
            if on_vss else "Every VMkernel adapter is on a distributed switch",
            objects=[f"{k['host']} · {k['device']} · {k['port_group']}" for k in on_vss],
            remediation="Migrate the VMkernel adapters (management first) to distributed port groups.", ref=ci["sources"]["converge"]))
        dhcp = [k for k in vk if k["dhcp"] and k["traffic"] != "NSX TEP"]
        for k in dhcp:
            issues[k["cluster"]].append("VMkernel DHCP")
        checks.append(_check(
            "vmk_static", "Static VMkernel addresses", "Network", "fail" if dhcp else "pass", "fail" if dhcp else "pass",
            f"{len(dhcp)} VMkernel adapter(s) use DHCP: dynamically allocated VMkernel addresses are not supported (NSX TEPs excepted)"
            if dhcp else "Every VMkernel adapter has a static address",
            objects=[f"{k['host']} · {k['device']} ({k['traffic']})" for k in dhcp],
            remediation="Give the VMkernel adapters static addresses.", ref=ci["sources"]["import"]))
        per_traffic: dict[tuple[str, str], list[str]] = defaultdict(list)
        for k in vk:
            if k["traffic"] in ("vMotion", "Management"):
                per_traffic[(k["host"], k["traffic"])].append(k["device"])
        multi_vm = [f"{h} · {t}: {', '.join(d)}" for (h, t), d in per_traffic.items() if len(d) > 1 and t == "vMotion"]
        multi_mg = [f"{h} · {t}: {', '.join(d)}" for (h, t), d in per_traffic.items() if len(d) > 1 and t == "Management"]
        if rel.get("multi_vmk"):
            st_multi = "pass"
            multi_text = ((f"{len(multi_vm) + len(multi_mg)} host(s) with several management or vMotion VMkernel adapters: "
                           f"supported from VCF 9.1.2 (IPv4 and IPv6)") if multi_vm or multi_mg
                          else "One vMotion and one management VMkernel adapter per host")
        else:
            st_multi = "fail" if multi_vm else "warn" if multi_mg else "pass"
            multi_text = ((f"{len(multi_vm)} host(s) with several vMotion VMkernel adapters" if multi_vm else "")
                          + ("; " if multi_vm and multi_mg else "")
                          + (f"{len(multi_mg)} host(s) with several management VMkernel adapters (traffic read from port group names)" if multi_mg else "")
                          or "One vMotion and one management VMkernel adapter per host")
            if multi_vm or multi_mg:
                multi_text += f"; {release['label']} does not support this, VCF 9.1.2 does"
        checks.append(_check(
            "vmk_single", "VMkernel adapters per traffic type", "Network", st_multi, st_multi, multi_text,
            objects=multi_vm + multi_mg,
            remediation=("Several management and vMotion adapters are supported from 9.1.2; each host still needs at least one of each."
                         if rel.get("multi_vmk") else
                         "Keep one VMkernel adapter per traffic type (a dedicated vMotion network is supported), or target VCF 9.1.2."),
            ref=ci["sources"].get("installer_912") if rel.get("multi_vmk") else ci["sources"]["import"]))
        # every host needs at least one management and one vMotion adapter (traffic inferred from port group names)
        hosts_with = {t: {k["host"] for k in vk if k["traffic"] == t} for t in ("Management", "vMotion")}
        no_vmo = [h["host"] for h in hs if h["host"] not in hosts_with["vMotion"]] if vk else []
        no_mgmt = [h["host"] for h in hs if h["host"] not in hosts_with["Management"]] if vk else []
        st_req = "warn" if no_vmo or no_mgmt else "pass"
        checks.append(_check(
            "vmk_required", "Management and vMotion VMkernel adapters", "Network", st_req, st_req,
            ("; ".join(x for x in (f"{len(no_mgmt)} host(s) without a management VMkernel adapter" if no_mgmt else "",
                                   f"{len(no_vmo)} host(s) without a vMotion VMkernel adapter" if no_vmo else "") if x)
             + " (traffic read from port group names: check the hosts)") if no_vmo or no_mgmt
            else "Every host has a management and a vMotion VMkernel adapter",
            objects=[f"{h} (no management)" for h in no_mgmt] + [f"{h} (no vMotion)" for h in no_vmo],
            remediation="Each host needs at least one management and at least one vMotion VMkernel adapter.",
            ref=ci["sources"].get("installer_912") or ci["sources"]["converge"]))

        # management VLAN: from 9.1.2 the vCenter may sit on a VLAN other than the VCF management VLAN
        mg_vlans = sorted({str(k["vlan_label"] or k["vlan_id"] or "none") for k in vk if k["traffic"] == "Management"})
        vlan_txt = ", ".join(mg_vlans) if mg_vlans else "not found"
        if rel.get("mgmt_vlan_any"):
            checks.append(_check(
                "mgmt_vlan", "Management VLAN", "Network", "info", "info",
                f"Management VMkernel VLAN(s): {vlan_txt}. From VCF 9.1.2 the vCenter can stay on a management VLAN other than the "
                "VCF management VLAN, on a distributed port group for that VLAN",
                objects=mg_vlans, ref=ci["sources"].get("installer_912")))
        else:
            checks.append(_check(
                "mgmt_vlan", "Management VLAN", "Network", "info", "info",
                f"Management VMkernel VLAN(s): {vlan_txt}. With {release['label']} the existing vCenter must be on the VLAN chosen as "
                "the VCF management VLAN; another management VLAN is supported from VCF 9.1.2",
                objects=mg_vlans, remediation="Use this VLAN as the VCF management VLAN, or target VCF 9.1.2.",
                ref=ci["sources"]["converge"]))

        # 5. names: hosts by FQDN, vCenter FQDN in lower case
        short = [h["host"] for h in hs if "." not in (h["host"] or "") or _IP.match(h["host"] or "")]
        for h in hs:
            if h["host"] in short:
                issues[h["cluster"]].append("Host not named by FQDN")
        checks.append(_check(
            "host_fqdn", "Hosts named by FQDN", "Naming", "fail" if short else "pass", "fail" if short else "pass",
            f"{len(short)} host(s) are in the inventory by short name or IP address ('Host name is not a FQDN', KB 425102)"
            if short else "Every host is in the inventory by FQDN",
            objects=short, remediation="Rename the hosts to their FQDN in vCenter (Rename Host).",
            ref="https://knowledge.broadcom.com/external/article/425102/vcf-900-deployment-validation-fails-with.html"))
        upper = any(ch.isupper() for ch in name)
        ip_name = bool(_IP.match(name))
        checks.append(_check(
            "vcenter_fqdn", "vCenter FQDN", "Naming", "warn" if upper or ip_name else "pass",
            "fail" if upper else "warn" if ip_name else "pass",
            (f"'{name}' contains capital letters" if upper else f"'{name}' is an IP address, not an FQDN" if ip_name else f"'{name}'"),
            detail_import=(f"'{name}' contains capital letters: do not use capital letters in the vCenter FQDN" if upper else
                           f"'{name}' is an IP address, not an FQDN" if ip_name else f"'{name}'"),
            remediation="Use a lower-case FQDN for vCenter (and NSX).", ref=ci["sources"]["import"]))

        # 6. clusters: DRS fully automated, shared datastore, vVols
        drs_bad = [c for c in cls if not c["drs_enabled"] or str(c["drs_behavior"] or "").lower() != "fullyautomated"]
        for c in drs_bad:
            issues[c["cluster"]].append("DRS not fully automated")
        checks.append(_check(
            "drs", "DRS fully automated", "Compute", "fail" if drs_bad else "pass", "fail" if drs_bad else "pass",
            f"{len(drs_bad)} of {len(cls)} cluster(s) with DRS off, manual or partially automated: every cluster of the vCenter is taken together"
            if drs_bad else f"All {len(cls)} cluster(s) use fully automated DRS",
            objects=[f"{c['cluster']} ({'off' if not c['drs_enabled'] else c['drs_behavior']})" for c in drs_bad],
            remediation="Enable DRS in fully automated mode on every cluster.", ref=ci["sources"]["converge"]))
        no_shared = [c for c in cls if not c["shared_ds"]]
        for c in no_shared:
            issues[c["cluster"]].append("No shared datastore")
        checks.append(_check(
            "shared_storage", "Datastore shared by every host", "Storage", "fail" if no_shared else "pass", "fail" if no_shared else "pass",
            f"{len(no_shared)} cluster(s) have no datastore mounted and writable by all of their hosts" if no_shared
            else "Every cluster has at least one datastore all of its hosts mount",
            objects=[c["cluster"] for c in no_shared], remediation="Present a shared datastore (vSAN, NFS, VMFS on FC/iSCSI) to every host of each cluster.",
            ref=ci["sources"]["converge"]))
        vv = [c for c in cls if c["vvols"]]
        checks.append(_check(
            "vvols", "No vVols", "Storage", "warn" if vv else "pass", "warn" if vv else "pass",
            f"{len(vv)} cluster(s) use vVols datastores: the vVols framework is deprecated in 9.x and not recommended" if vv
            else "No vVols datastores", objects=[c["cluster"] for c in vv],
            remediation="Plan to move workloads off vVols; do not use vVols as primary storage.", ref=ci["sources"]["converge"]))

        # 7. where the vCenter VM runs
        hosting = _vc_vm(name, f["appliances"])
        if hosting is None:
            loc = ("manual", "manual", "The vCenter VM was not found in the imported exports: it may run on a vCenter not imported here",
                   "The vCenter VM was not found in the imported exports")
        elif hosting["source_id"] == sid:
            loc = ("pass", "pass", f"The vCenter VM ({hosting['vm']}) runs on {hosting['cluster']}, managed by this vCenter",
                   f"The vCenter VM ({hosting['vm']}) runs on {hosting['cluster']}, managed by this vCenter")
        else:
            other = vc_names.get(hosting["source_id"], "another vCenter")
            in_mgmt = "management" in (hosting["tags"] or [])
            loc = ("fail", "pass" if in_mgmt else "warn",
                   f"The vCenter VM ({hosting['vm']}) runs on {hosting['cluster']}, managed by {other}: not supported for convergence",
                   f"The vCenter VM ({hosting['vm']}) runs on {hosting['cluster']} of {other}"
                   + (", tagged Management: supported when that cluster is the management domain" if in_mgmt
                      else ": it must run on a cluster it manages or on the management domain"))
        checks.append(_check("vcenter_location", "Where the vCenter VM runs", "vCenter", loc[0], loc[1], loc[2], detail_import=loc[3],
                             remediation="Move the vCenter VM to a cluster it manages (convergence) or to the management domain (import).",
                             ref=ci["sources"]["converge"]))

        # 8. appliances: VCHA, SDDC Manager, NSX, Edges, Supervisor
        vcha = [a["vm"] for a in apps if a["vmw_id"] == "vcenter" and re.search(r"[-_ ](peer|passive|witness)$", (a["vm"] or "").lower())]
        if vcha:
            checks.append(_check("vcha", "vCenter HA", "vCenter", "fail", "fail",
                                 f"{len(vcha)} VM(s) look like vCenter HA peer or witness nodes: VCHA is not supported",
                                 objects=vcha, remediation="Remove vCenter HA and any residual VCHA adapter (KB 442355).",
                                 ref="https://knowledge.broadcom.com/external/article/442355/vcfvvf-91-brownfield-installation-fails.html"))
        sddc = [a["vm"] for a in apps if a["vmw_id"] == "sddc_manager"]
        member = in_vcf.get(sid)
        if member and member["state"] == "Configured":
            # VCF Operations knows this vCenter as a domain of one of its instances: it is a VCF instance already.
            checks.append(_check(
                "sddc_manager", "Not already a VCF instance", "vCenter", "fail", "fail",
                f"VCF Operations ({member['ops_server']}) lists this vCenter as the {member['type'].lower()} domain {member['domain']} of VCF "
                f"instance {member['instance']}: it is upgraded with its instance, not converged or imported",
                objects=sddc, remediation="Plan the upgrade of the instance from VCF Operations (fleet first, then the instance).",
                ref=ci["sources"]["converge"]))
        else:
            checks.append(_check(
                "sddc_manager", "Not already a VCF instance", "vCenter", "warn" if sddc else "pass", "warn" if sddc else "pass",
                f"SDDC Manager VM(s) found ({', '.join(sddc[:3])}): if this vCenter is registered with it (VCF 5.x), follow the VCF upgrade path instead"
                if sddc else "No SDDC Manager in this vCenter's inventory", objects=sddc,
                remediation="Confirm the vCenter is not connected to an SDDC Manager.", ref=ci["sources"]["converge"]))
        nsx = [a["vm"] for a in apps if a["vmw_id"] == "nsx_manager"]
        edges = [a["vm"] for a in apps if a["vmw_id"] == "nsx_edge"]
        vc9 = vnum >= 90000
        checks.append(_check(
            "nsx", "NSX", "NSX", "info", "info",
            (f"{len(nsx)} NSX Manager VM(s) found: an existing NSX (4.2.1 or later, one NSX cluster per vCenter) is converged as it is"
             if nsx else "No NSX Manager found: the VCF Installer deploys NSX (one node in the simple model, three in high availability)"),
            detail_import=(f"{len(nsx)} NSX Manager VM(s) found: imported as they are (4.2.1 or later)" if nsx else
                           "No NSX Manager found: the import deploys a new NSX Manager cluster"
                           + (" (one or three nodes)" if vc9 else " of three nodes (vCenter 8.x); it is the latest NSX compatible with this vCenter, check its upgrade path")),
            objects=nsx + [f"{e} (edge)" for e in edges],
            remediation="Check the NSX version (4.2.1+) and lower-case NSX FQDNs; upgrading vCenter to 9.1 first gives the newest NSX.",
            ref="https://williamlam.com/2026/08/vcf-9-1-understanding-vcf-converge-import-scenarios-for-vcenter-server-without-nsx.html"))
        sup = [a["vm"] for a in apps if a["vmw_id"] == "supervisor"]
        svs = sv_by.get(sid, [])
        if svs:      # VEAT Collector export: the Supervisors themselves, not just their control plane VMs
            def one(x: dict[str, Any]) -> str:
                return (f"{x['supervisor']} ({', '.join(x['cluster_list'] or []) or '?'}; {x['networking'] or '?'}"
                        + (f", {x['lb']}" if x["lb"] and x["lb"] != "NSX" else "") + f"; Kubernetes {supervisor.minor_label(x['k8s_minor'])})")
            checks.append(_check("supervisor", "vSphere Supervisor", "Supervisor", "info", "info",
                                 f"{len(svs)} Supervisor(s): clusters with vSphere Supervisor (and Avi Load Balancer) are supported for convergence",
                                 detail_import=f"{len(svs)} Supervisor(s): clusters with vSphere Supervisor (and Avi Load Balancer) are supported for import",
                                 objects=[one(x) for x in svs], ref=ci["sources"]["converge"]))
            bad = [x for x in svs if (x["config_status"] and x["config_status"] != "RUNNING") or (x["k8s_status"] and x["k8s_status"] != "READY")]
            checks.append(_check(
                "supervisor_health", "Supervisors running and ready", "Supervisor", "warn" if bad else "pass", "warn" if bad else "pass",
                f"{len(bad)} Supervisor(s) not running or not ready: fix them before moving the vCenter" if bad
                else "Every Supervisor is running and its Kubernetes control plane is ready",
                objects=[f"{x['supervisor']}: {x['config_status'] or '?'} / {x['k8s_status'] or '?'}" for x in bad],
                remediation="Resolve the conditions in Supervisor Management (see Explore › Supervisors & VPCs)."))
            hap = [x for x in svs if x["lb"] == "HAProxy"]
            if hap:
                checks.append(_check(
                    "supervisor_lb", "Supervisor load balancer", "Supervisor", "warn", "warn",
                    f"{len(hap)} Supervisor(s) behind HAProxy: {sv_rules.get('haproxy') or 'deprecated in VCF 9.0'}",
                    objects=[x["supervisor"] for x in hap],
                    remediation="Plan to redeploy these Supervisors with Avi, NSX (VPC) or the Foundation Load Balancer.",
                    ref=refdata.load().get("sources", {}).get("kb420255")))
            if window:
                out = [x for x in svs if x["k8s_minor"] and not window[0] <= x["k8s_minor"] <= window[1]]
                text = f"{supervisor.minor_label(window[0])}–{supervisor.minor_label(window[1])}"
                checks.append(_check(
                    "supervisor_k8s", "Supervisor Kubernetes for the vCenter upgrade", "Supervisor", "warn" if out else "pass",
                    "warn" if out else "pass",
                    (f"{len(out)} Supervisor(s) outside Kubernetes {text}, the window of vCenter {release['id']}: not needed to converge, "
                     "but the later vCenter upgrade is blocked until the Supervisor is upgraded (KB 428824)") if out
                    else f"Every Supervisor is within Kubernetes {text}, the window of vCenter {release['id']}",
                    detail_import=(f"{len(out)} Supervisor(s) outside Kubernetes {text}, the window of vCenter {release['id']}: not needed to import, "
                                   "but the later vCenter upgrade is blocked until the Supervisor is upgraded (KB 428824)") if out else None,
                    objects=[f"{x['supervisor']} (Kubernetes {supervisor.minor_label(x['k8s_minor'])})" for x in out],
                    remediation="Upgrade the Supervisors one Kubernetes minor version at a time (VKS Upgrade Planner).",
                    ref=refdata.load().get("sources", {}).get("supervisor91rn")))
            for x in svs:
                if x in bad or x in hap:
                    warn_clusters.update(x["cluster_list"] or [])
        elif sup:
            checks.append(_check("supervisor", "vSphere Supervisor", "Compute", "info", "info",
                                 f"{len(sup)} Supervisor control plane VM(s): clusters with vSphere Supervisor (and Avi) are supported",
                                 objects=sup, ref=ci["sources"]["converge"]))

        # 9. standalone hosts, uplinks, duplicate network names, two-node vSAN
        alone = [h["host"] for h in hs if h["standalone"]]
        if alone:
            checks.append(_check("standalone", "Standalone hosts", "Compute", "info", "info",
                                 f"{len(alone)} standalone host(s): supported when the vCenter also has a qualifying cluster; their lifecycle stays in the vSphere Client",
                                 objects=alone, ref=ci["sources"]["converge"]))
        slow = [h["host"] for h in hs if not h["nics_10g"]]
        checks.append(_check(
            "uplinks", "10 GbE uplinks", "Network", "warn" if slow else "pass", "warn" if slow else "pass",
            f"{len(slow)} host(s) without a 10 GbE (or faster) uplink: 1 GbE is supported for management traffic only" if slow
            else "Every host has 10 GbE or faster uplinks", objects=slow, ref=ci["sources"]["converge"]))
        dups = dup_by.get(sid, [])
        checks.append(_check(
            "network_names", "Unique network names per datacenter", "Network", "warn" if dups else "pass", "info" if dups else "pass",
            f"{len(dups)} network name(s) used by several port groups in one datacenter: the VCF services runtime bootstrap fails if its network name is not unique (KB 448501)"
            if dups else "Every network name is unique within its datacenter",
            detail_import=f"{len(dups)} network name(s) used by several port groups in one datacenter" if dups else None,
            objects=[f"{d['datacenter']} · {d['port_group']} ({', '.join(d['where_'])})" for d in dups],
            remediation="Rename duplicate distributed port groups (at least the one chosen for VCF Management Services).",
            ref="https://knowledge.broadcom.com/external/article/448501/vcf-91-deployment-fails-to-bootstrap-vcf.html"))

        # 10. management domain (convergence only): host count and capacity of the management cluster
        tagged = [c for c in cls if "management" in (c["tags"] or [])]
        host_cl = next((c for c in cls if hosting and hosting["source_id"] == sid and c["cluster"] == hosting["cluster"]), None)
        mgmt_cl = (tagged[0] if tagged else host_cl or (max(cls, key=lambda c: c["hosts"]) if cls else None))
        why_cl = ("tagged Management" if tagged else "runs the vCenter VM" if host_cl else "largest cluster") if mgmt_cl else None
        mgmt_eval = None
        # 'detected': the Supervisor already running on this vCenter's management cluster sets the size it needs
        vc_size, vc_sv = (supervisor.resolve_size(cur, supervisor_size, [(sid, mgmt_cl["cluster"])]) if mgmt_cl
                          else (sv_size, None))
        vc_req = req if vc_size == sv_size else mgmt.requirement({"model": model, "supervisor_size": vc_size})
        if mgmt_cl:
            mins = ci["mgmt_min_hosts"]
            need = mins["ha"] if ha else (mins["simple_vsan"] if mgmt_cl["has_vsan"] else mins["simple_external"])
            ok = mgmt_cl["hosts"] >= need
            checks.append(_check(
                "mgmt_hosts", "Management cluster hosts", "Management domain", "pass" if ok else "fail", "na",
                f"{mgmt_cl['cluster']} ({why_cl}) has {mgmt_cl['hosts']} host(s); the {req['model']['label']} model needs at least {need} "
                + ("(high availability)" if ha else "with vSAN" if mgmt_cl["has_vsan"] else "with external storage"),
                objects=[mgmt_cl["cluster"]], remediation="Add hosts to the management cluster or choose another cluster.",
                ref=ci["sources"]["converge"]))
            fx = facts_by_cluster.get((sid, mgmt_cl["cluster"]))
            if fx:
                reserve = float(ci.get("capacity_reserve_pct") or 0)
                ev = mgmt.evaluate(fx, vc_req, rules, dedicated=False, reserve_pct=reserve)
                stc = {"fits": "pass", "fits_with_warnings": "warn", "does_not_fit": "fail"}[ev["verdict"]]
                too_new = mgmt.model_unavailable(vc_req["model"], release["id"])
                if too_new and stc == "pass":
                    stc = "warn"
                mgmt_eval = {"cluster": mgmt_cl["cluster"], "why": why_cl, "verdict": ev["verdict"], "limits": ev["limits"],
                             "warnings": ev["warnings"]}
                checks.append(_check(
                    "mgmt_capacity", "Room for the VCF management components", "Management domain", stc, "na",
                    f"{vc_req['model']['label']} ({vc_req['total']['vcpu']} vCPU, {vc_req['total']['ram_gb']:,} GB, {vc_req['total']['disk_gb']:,} GB) "
                    f"alongside today's VMs on {mgmt_cl['cluster']}: "
                    + ({"pass": "fits", "warn": "fits with warnings", "fail": "does not fit"}[stc])
                    + (f" (limited by {', '.join(ev['limits'])})" if ev["limits"] else "")
                    + (f" (warnings: {', '.join(ev['warnings'])})" if ev["warnings"] and not ev["limits"] else "")
                    + (f"; {ci.get('capacity_reserve_note')}" if reserve and "reserve" in " ".join(ev["warnings"]).lower() else "")
                    + (f"; {too_new}" if too_new else ""),
                    objects=[mgmt_cl["cluster"]], remediation="See Plan › Sizing for the full checks, other models and the dedicated scenario.",
                    ref=refdata.mgmt_sizing()["source"]))

        # 11. later upgrade to ESX 9.1 (not a blocker for the move itself)
        blocked = [c["cluster"] for c in cls if c["readiness"] == "blocked"]
        checks.append(_check(
            "upgrade_later", "Hosts can run ESX 9.1 afterwards", "Lifecycle", "warn" if blocked else "pass", "warn" if blocked else "pass",
            f"{len(blocked)} cluster(s) are blocked for VCF 9.1 (CPU, devices or uplinks): they can be converged or imported on ESX 8.0 U3 "
            "but not upgraded to ESX 9.1 afterwards" if blocked else "No cluster is blocked for an upgrade to ESX 9.1",
            objects=blocked, remediation="See Analyse › VCF 9.1 readiness for the blockers and the hardware refresh they need."))

        # manual items for this vCenter
        manual_v = []
        for m in manual:
            st_m = {"pass": "pass", "fail": "fail", "na": "na"}.get(m["status"], "manual")
            manual_v.append({"id": m["id"], "title": m["title"], "status": st_m, "paths": m["paths"], "impact": m["impact"]})

        conv, imp = _verdict("converge", checks, manual_v), _verdict("import", checks, manual_v)
        recommended = "converge" if sid == candidate else "import"
        if recommended == "import":
            reason = f"{vc_names.get(candidate, 'another vCenter')} is the management domain candidate"
        elif tagged:
            reason = "has the cluster tagged Management" + (" (only vCenter in the project)" if len(f["vcs"]) == 1 else "")
        elif len(f["vcs"]) == 1:
            reason = "the only vCenter in the project"
        else:
            reason = "runs the most VMware management appliances"
        checks.sort(key=lambda c: (min(RANK[c["converge"]], RANK[c["import"]]), c["area"]))
        vcenters.append({
            "source_id": sid, "vcenter": name, "version": v["vc_version"], "build": v["vc_build"], "label": label,
            "released": released.isoformat() if released else None, "hosts": len(hs), "clusters": len(cls),
            "standalone_hosts": len(alone), "nsx_managers": len(nsx), "edges": len(edges), "recommended": recommended,
            "reason": reason, "converge": conv, "import": imp, "mgmt": mgmt_eval, "checks": checks, "vc_vm": hosting["vm"] if hosting else None,
            "requirement": vc_req["total"], "supervisor": {"size": vc_size, "detected": vc_sv},
            "vc_vm_location": (vc_names.get(hosting["source_id"]) + " · " + str(hosting["cluster"])) if hosting else None,
            "vcf": in_vcf.get(sid),
        })
        for c in cls:
            iss = sorted(set(issues.get(c["cluster"], [])))
            cluster_rows.append({
                "source_id": sid, "vcenter": name, "datacenter": c["datacenter"], "cluster": c["cluster"], "hosts": c["hosts"],
                "drs": "off" if not c["drs_enabled"] else c["drs_behavior"], "shared_ds": c["shared_ds"], "shared_types": c["shared_types"],
                "vvols": c["vvols"], "readiness": c["readiness"], "tags": c["tags"] or [],
                "esx": ", ".join(sorted({h["esx_label"] or "?" for h in hs if h["cluster"] == c["cluster"]})),
                "issues": iss, "status": "fix_first" if iss else "review" if c["vvols"] or c["readiness"] == "blocked"
                or c["cluster"] in warn_clusters else "ready",
                "mgmt_candidate": bool(mgmt_cl and c["cluster"] == mgmt_cl["cluster"]),
            })

    return {
        "release": release, "releases": vcf["releases"], "model": req["model"], "requirement": req["total"],
        "models": [{"id": m["id"], "label": m["label"], "ha": m["ha"], "unavailable": mgmt.model_unavailable(m, release["id"])}
                   for m in refdata.mgmt_sizing()["models"]],
        "supervisor_size": sv_size, "supervisor_requested": supervisor_size or "detected",
        "supervisor_detected": sv_detected or next((v["supervisor"]["detected"] for v in vcenters if v["supervisor"]["detected"]), None),
        "supervisor_sizes": ["detected", "none", *refdata.supervisor_sizing()["sizes"]],
        "note": ci["note"], "release_note": rel.get("note"), "sources": ci["sources"], "min_vcenter": ci["min_vcenter"], "min_esx": ci["min_esx"],
        "vcenters": vcenters, "clusters": cluster_rows, "manual": manual,
        "summary": {
            "vcenters": len(vcenters),
            "converge_ready": sum(1 for v in vcenters if v["converge"]["verdict"] == "ready"),
            "import_ready": sum(1 for v in vcenters if v["import"]["verdict"] == "ready"),
            "fix_first": sum(1 for v in vcenters if v[v["recommended"]]["verdict"] == "fix_first" and not v["vcf"]),
            "in_vcf": sum(1 for v in vcenters if v["vcf"] and v["vcf"]["state"] == "Configured"),
            "candidate": vc_names.get(candidate) if candidate is not None else None,
            "manual_open": sum(1 for m in manual if m["status"] == "open"),
        },
    }
