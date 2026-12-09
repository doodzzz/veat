"""VCF 9.1 management component sizing: can a cluster host the management components?

The requirement comes from the reference pack (Broadcom's fleet sizing models plus optional add-ons and
workload-domain appliances). Every cluster is then checked twice:

* **alongside** today's VMs: capacity after losing the largest host(s), at the configured vCPU:pCore and
  vRAM:RAM ratios, minus what powered-on VMs already allocate (VMs of detected VMware components the user
  marks as replaced are taken out of the load);
* **dedicated**: the same cluster emptied for management, so only the components count.

Only clusters tagged *management* in Plan › Cluster roles are evaluated.

Both use allocations, not the single usage sample RVTools records, so the verdict is stable.
GB in Broadcom's tables are treated as vSphere allocates them (1 GB = 1,024 MB), like every other figure here.
"""

from __future__ import annotations

from typing import Any

import duckdb

from ..store import rows
from . import refdata, roles, supervisor

Cur = duckdb.DuckDBPyConnection

ORDER = {"pass": 0, "warn": 1, "fail": 2}
VERDICT = {"pass": "fits", "warn": "fits_with_warnings", "fail": "does_not_fit"}


# ---- requirement --------------------------------------------------------------------------------------------

def catalog() -> dict[str, Any]:
    """What the UI needs to render the form: models, add-ons and appliance sizes."""
    m = refdata.mgmt_sizing()
    sup = refdata.supervisor_sizing()
    return {
        "release": m["release"], "source": m["source"], "confidence": m["confidence"], "note": m["note"],
        "applies_from": m.get("applies_from"), "release_note": m.get("release_note"),
        "models": [{k: x.get(k) for k in ("id", "label", "ha", "description", "min_release")} for x in m["models"]],
        "vsan_policy": {k: v for k, v in mgmt_vsan_policy().items() if k in ("source", "confidence", "note", "default_arch", "esa", "osa")},
        "optional": [{k: o.get(k) for k in ("id", "label", "description", "confidence", "source", "default_size")}
                     | {"sizes": sorted(o.get("sizes", {}))} for o in m["optional"]],
        "appliances": {k: {"label": v["label"], "sizes": list(v["sizes"])} for k, v in m["appliances"].items()},
        "workload_domain": m["workload_domain"],
        "supervisor": {k: sup[k] for k in ("label", "description", "default_size", "nodes", "sizes", "source", "note")},
    }


def _spread(entry: dict[str, Any], ha: bool) -> int:
    s = entry.get("spread", 1)
    return int(s.get("ha" if ha else "simple", 1)) if isinstance(s, dict) else int(s)


def requirement(p: dict[str, Any]) -> dict[str, Any]:
    """Total vCPU, memory, disk, VM count, largest VM and minimum host spread for the chosen deployment."""
    m = refdata.mgmt_sizing()
    models = {x["id"]: x for x in m["models"]}
    model = models.get(p.get("model") or "", m["models"][0])
    inst = "additional" if p.get("instance") == "additional" else "first"
    ha = bool(model["ha"])
    base = model[inst]

    components = [{"name": c["name"], "deployment": c[inst], "vms": c[f"vms_{inst}"], "node": c.get("node"),
                   "source": m["node_sources"].get(c["name"])} for c in model["components"] if c.get(inst)]
    extras: list[dict[str, Any]] = []
    spread = int(model["spread"])
    largest = dict(model["largest_vm"])

    def grow(name: str, vcpu: float, ram: float) -> None:
        if vcpu > largest["vcpu"] or ram > largest["ram_gb"]:
            largest.update(name=name, vcpu=max(vcpu, largest["vcpu"]), ram_gb=max(ram, largest["ram_gb"]))

    # Supervisor control plane: part of the management components, on top of Broadcom's model totals
    sup = refdata.supervisor_sizing()
    sup_size = p.get("supervisor_size") or sup["default_size"]
    if sup_size != "none":
        sup_size = sup_size if sup_size in sup["sizes"] else sup["default_size"]
        node = sup["sizes"][sup_size]
        n = int(sup["nodes"]["ha" if ha else "simple"])
        extras.append({"id": "supervisor", "name": sup["label"], "kind": "component", "deployment": f"{n}× {sup_size.capitalize()}",
                       "vms": n, "vcpu": node["vcpu"] * n, "ram_gb": node["ram_gb"] * n, "disk_gb": node["disk_gb"] * n,
                       "node": f"{node['vcpu']} vCPU / {node['ram_gb']} GB", "confidence": sup.get("confidence"), "source": sup.get("source")})
        grow(f"Supervisor control plane VM ({sup_size})", node["vcpu"], node["ram_gb"])
        spread = max(spread, _spread(sup, ha))

    picked = p.get("optional") or {}
    for o in m["optional"]:
        if not picked.get(o["id"]):
            continue
        if "sizes" in o:
            size = p.get("edge_size") if p.get("edge_size") in o["sizes"] else o.get("default_size")
            node = o["sizes"][size]
            n = int(node["nodes"])
            line = {"vcpu": node["vcpu"] * n, "ram_gb": node["ram_gb"] * n, "disk_gb": node["disk_gb"] * n, "vms": n,
                    "deployment": f"{n}× {size.capitalize()}"}
            grow(f"{o['label']} node ({size})", node["vcpu"], node["ram_gb"])
        else:
            b = o["by_model"]["ha" if ha else "simple"]
            n = int(b["nodes"])
            line = {"vcpu": b["vcpu"], "ram_gb": b["ram_gb"], "disk_gb": b["disk_gb"], "vms": n,
                    "deployment": f"{n} node{'s' if n != 1 else ''}"}
            grow(f"{o['label']} node", b["vcpu"] / n, b["ram_gb"] / n)
        spread = max(spread, _spread(o, ha))
        extras.append({"id": o["id"], "name": o["label"], "kind": "add-on", "confidence": o.get("confidence"),
                       "source": o.get("source"), **line})

    wlds = max(0, int(p.get("workload_domains") or 0))
    if wlds:
        apps = m["appliances"]
        vc_size = p.get("wld_vcenter_size") if p.get("wld_vcenter_size") in apps["vcenter"]["sizes"] else m["workload_domain"]["vcenter_size"]
        vc = apps["vcenter"]["sizes"][vc_size]
        extras.append({"id": "wld_vcenter", "name": "Workload domain vCenter", "kind": "workload domain",
                       "deployment": f"{wlds}× {vc_size.capitalize()}", "vms": wlds, "vcpu": vc["vcpu"] * wlds,
                       "ram_gb": vc["ram_gb"] * wlds, "disk_gb": vc["disk_gb"] * wlds,
                       "confidence": apps["vcenter"]["confidence"], "source": apps["vcenter"]["source"]})
        grow(f"Workload domain vCenter ({vc_size})", vc["vcpu"], vc["ram_gb"])
        if p.get("wld_nsx") != "shared":
            nsx_size = p.get("wld_nsx_size") if p.get("wld_nsx_size") in apps["nsx_manager"]["sizes"] else m["workload_domain"]["nsx_size"]
            nsx = apps["nsx_manager"]["sizes"][nsx_size]
            nodes = 3 if ha else 1
            extras.append({"id": "wld_nsx", "name": "Workload domain NSX Manager", "kind": "workload domain",
                           "deployment": f"{wlds}× ({nodes}× {nsx_size.capitalize()})", "vms": wlds * nodes,
                           "vcpu": nsx["vcpu"] * nodes * wlds, "ram_gb": nsx["ram_gb"] * nodes * wlds,
                           "disk_gb": nsx["disk_gb"] * nodes * wlds,
                           "confidence": apps["nsx_manager"]["confidence"], "source": apps["nsx_manager"]["source"]})
            grow(f"Workload domain NSX Manager ({nsx_size})", nsx["vcpu"], nsx["ram_gb"])

    vms_base = sum(c["vms"] for c in components)
    total = {k: base[k] + sum(e[k] for e in extras) for k in ("vcpu", "ram_gb", "disk_gb")}
    return {
        "model": {k: model.get(k) for k in ("id", "label", "ha", "description", "min_release")}, "instance": inst,
        "base": {**base, "vms": vms_base}, "components": components, "extras": extras,
        "total": {**total, "vms": vms_base + sum(e["vms"] for e in extras)},
        "largest_vm": largest, "spread": spread,
        "source": m["source"], "confidence": m["confidence"], "note": m["note"],
    }


# ---- cluster facts --------------------------------------------------------------------------------------------

_FACTS = """
WITH hosts AS (
    SELECT source_id, cluster, any_value(source_vcenter) AS vcenter, any_value(datacenter) AS datacenter,
           count(*) AS hosts, sum(num_cores) AS cores, sum(memory_mib) / 1024 AS mem_gb,
           min(num_cores) AS min_host_cores, min(memory_mib) / 1024 AS min_host_mem_gb,
           list(num_cores ORDER BY num_cores DESC) AS cores_desc, list(memory_mib / 1024 ORDER BY memory_mib DESC) AS mem_desc
    FROM host_x WHERE cluster <> '(standalone)' GROUP BY 1, 2),
load AS (
    SELECT source_id, cluster,
           coalesce(sum(cpus) FILTER (WHERE is_on), 0) AS vcpu_on,
           coalesce(sum(memory_mib) FILTER (WHERE is_on), 0) / 1024 AS vram_on_gb,
           coalesce(sum(in_use_mib), 0) / 1024 AS vm_used_gb,
           coalesce(sum(cpus) FILTER (WHERE is_on AND list_contains($replace::VARCHAR[], vmw_id)), 0) AS replaced_vcpu,
           coalesce(sum(memory_mib) FILTER (WHERE is_on AND list_contains($replace::VARCHAR[], vmw_id)), 0) / 1024 AS replaced_vram_gb,
           coalesce(sum(in_use_mib) FILTER (WHERE list_contains($replace::VARCHAR[], vmw_id)), 0) / 1024 AS replaced_used_gb,
           count(*) FILTER (WHERE list_contains($replace::VARCHAR[], vmw_id) AND NOT template) AS replaced_vms,
           count(*) FILTER (WHERE vmw_id IS NOT NULL AND NOT template) AS detected,
           count(*) FILTER (WHERE vmw_replaceable AND NOT template) AS detected_mgmt
    FROM vm_x GROUP BY 1, 2),
ds AS (
    SELECT h.source_id, h.cluster, d.name, any_value(d.type) AS type, any_value(d.capacity_mib) AS cap,
           any_value(d.in_use_mib) AS used, count(DISTINCT dh.host) AS n
    FROM ds_host dh JOIN host_x h ON h.source_id = dh.source_id AND h.host = dh.host
    JOIN datastore_x d ON d.source_id = dh.source_id AND d.name = dh.datastore
    WHERE NOT coalesce(d.is_local, false) AND coalesce(d.accessible, true) GROUP BY 1, 2, 3),
st AS (
    -- only datastores every host of the cluster mounts: vSphere HA must be able to restart the VMs anywhere
    SELECT ds.source_id, ds.cluster, count(*) AS datastores, coalesce(sum(cap), 0) / 1024 AS ds_cap_gb,
           coalesce(sum(used), 0) / 1024 AS ds_used_gb, bool_and(type = 'VSAN') AS all_vsan,
           bool_or(type = 'VSAN') AS has_vsan, string_agg(DISTINCT type, ', ' ORDER BY type) AS ds_types
    FROM ds JOIN hosts h ON h.source_id = ds.source_id AND h.cluster = ds.cluster
    WHERE ds.n = h.hosts GROUP BY 1, 2)
SELECT h.*, coalesce(l.vcpu_on, 0) AS vcpu_on, coalesce(l.vram_on_gb, 0) AS vram_on_gb, coalesce(l.vm_used_gb, 0) AS vm_used_gb,
       coalesce(l.replaced_vcpu, 0) AS replaced_vcpu, coalesce(l.replaced_vram_gb, 0) AS replaced_vram_gb,
       coalesce(l.replaced_used_gb, 0) AS replaced_used_gb, coalesce(l.replaced_vms, 0) AS replaced_vms,
       coalesce(l.detected, 0) AS detected, coalesce(l.detected_mgmt, 0) AS detected_mgmt,
       coalesce(st.datastores, 0) AS datastores, coalesce(st.ds_cap_gb, 0) AS ds_cap_gb, coalesce(st.ds_used_gb, 0) AS ds_used_gb,
       coalesce(st.all_vsan, false) AS all_vsan, coalesce(st.has_vsan, false) AS has_vsan, st.ds_types, r.verdict AS readiness,
       coalesce(ct.tags, []::VARCHAR[]) AS tags
FROM hosts h
LEFT JOIN load l ON l.source_id = h.source_id AND l.cluster = h.cluster
LEFT JOIN st ON st.source_id = h.source_id AND st.cluster = h.cluster
LEFT JOIN cluster_readiness r ON r.source_id = h.source_id AND r.cluster = h.cluster
LEFT JOIN cluster_tag ct ON ct.vcenter = coalesce(h.vcenter, '') AND ct.cluster = h.cluster
WHERE NOT $management_only OR coalesce(list_contains(ct.tags, 'management'), false)
ORDER BY h.datacenter, h.cluster
"""


def cluster_facts(cur: Cur, replace: list[str], management_only: bool = False) -> list[dict[str, Any]]:
    """Capacity facts per cluster; ``management_only`` keeps the clusters tagged for management."""
    return rows(cur, _FACTS, {"replace": list(replace), "management_only": bool(management_only)})


# ---- evaluation ------------------------------------------------------------------------------------------------

def _check(cid: str, label: str, status: str, need: Any, have: Any, detail: str) -> dict[str, Any]:
    return {"id": cid, "label": label, "status": status, "need": need, "have": have, "detail": detail}


def _fmt(n: float) -> str:
    return f"{round(n):,}"


def vsan_factor(rules: dict[str, Any], hosts: int) -> tuple[float, str]:
    """vSAN storage-policy capacity overhead: the fixed factor of the rules, or by cluster size ('auto')."""
    fixed = rules.get("vsan_overhead")
    if fixed:
        return float(fixed), f"× {float(fixed):g} vSAN policy overhead"
    pol = mgmt_vsan_policy()
    arch = rules.get("vsan_arch") or pol.get("default_arch", "esa")
    for step in pol.get(arch, []):
        if step.get("max_hosts") is None or hosts <= int(step["max_hosts"]):
            return float(step["factor"]), f"× {float(step['factor']):g} vSAN {arch.upper()} {step['layout']} for {hosts} host{'s' if hosts != 1 else ''}"
    return 1.5, "× 1.5 vSAN policy overhead"


def mgmt_vsan_policy() -> dict[str, Any]:
    return refdata.mgmt_sizing().get("vsan_policy") or refdata.bundled()["vcf"]["mgmt_sizing"].get("vsan_policy") or {}


def model_unavailable(model: dict[str, Any], release_id: str | None) -> str | None:
    """Why a sizing model cannot be deployed with the target VCF release, or None."""
    need = model.get("min_release")
    if need and release_id and refdata.version_num(release_id) < refdata.version_num(need):
        return f"the {model['label']} model needs VCF {need} or later (KB 452952): choose another model for VCF {release_id}"
    return None


def evaluate(f: dict[str, Any], req: dict[str, Any], rules: dict[str, Any], dedicated: bool,
             reserve_pct: float = 0.0) -> dict[str, Any]:
    """Checks for one cluster and one scenario; the worst check is the verdict. ``reserve_pct``: free capacity to keep
    beyond the requirement (convergence: Broadcom asks for 20%; falling short is a warning, as in the VCF Installer)."""
    vcf = refdata.load()["vcf"]
    failures = int(rules["ha_failures"])
    hosts = int(f["hosts"])
    cores_after = sum(f["cores_desc"][failures:])
    mem_after = sum(f["mem_desc"][failures:])
    t = req["total"]
    checks = []

    # hosts: one node of each clustered component per host, plus the hosts the cluster must be able to lose
    vcf_min = vcf["min_cluster_hosts_vsan"] if f["has_vsan"] else vcf["min_cluster_hosts_external"]
    need_hosts = max(req["spread"] + failures, vcf_min)
    rec = vcf["recommended_mgmt_hosts"]
    status = "fail" if hosts < need_hosts else "warn" if hosts < rec else "pass"
    detail = (f"{req['spread']} host(s) to keep clustered nodes apart + {failures} for failures"
              + (f"; VCF needs {vcf_min} hosts with {'vSAN' if f['has_vsan'] else 'external storage'}" if vcf_min >= req["spread"] + failures else "")
              + (f". Broadcom recommends {rec} hosts for a management domain" if status == "warn" else ""))
    checks.append(_check("hosts", "Hosts", status, need_hosts, hosts, detail))

    reserve = max(0.0, float(reserve_pct)) / 100

    def resource(cid: str, label: str, need: float, existing: float, cap: float, unit: str, ratio: float) -> dict[str, Any]:
        load = need + existing
        short_reserve = bool(reserve) and load <= cap < load + need * reserve
        st = "fail" if load > cap else "warn" if (cap and load > 0.9 * cap) or short_reserve else "pass"
        head = cap - load
        return {**_check(cid, label, st, round(load), round(cap), (
            f"{_fmt(need)} {unit} for management" + (f" + {_fmt(existing)} {unit} already allocated" if existing else "")
            + f" against {_fmt(cap)} {unit} ({ratio:g}:1 after losing {failures} host{'s' if failures != 1 else ''})"
            + (f"; short by {_fmt(-head)} {unit}" if head < 0 else f"; {_fmt(head)} {unit} left")
            + (f", less than the {reserve_pct:g}% free-capacity reserve Broadcom asks for" if short_reserve else ""))),
            "headroom": round(head), "pct": round(100 * load / cap, 1) if cap else None, "reserve_short": short_reserve}

    if dedicated:
        cpu_existing = mem_existing = 0.0
    else:
        cpu_existing = max(0.0, f["vcpu_on"] - f["replaced_vcpu"])
        mem_existing = max(0.0, f["vram_on_gb"] - f["replaced_vram_gb"])
    cpu = resource("cpu", "CPU", t["vcpu"], cpu_existing, cores_after * rules["cpu_ratio"], "vCPU", rules["cpu_ratio"])
    mem = resource("memory", "Memory", t["ram_gb"], mem_existing, mem_after * rules["mem_ratio"], "GB", rules["mem_ratio"])
    checks += [cpu, mem]

    # storage: datastores every host mounts, up to the fill limit
    factor, factor_text = vsan_factor(rules, hosts) if f["all_vsan"] else (1.0, "")
    need_disk = t["disk_gb"] * factor
    usable = f["ds_cap_gb"] * rules["ds_fill_pct"] / 100
    used = f["ds_used_gb"] - (f["vm_used_gb"] if dedicated else f["replaced_used_gb"])
    free = usable - max(0.0, used)
    if not f["datastores"]:
        sto = _check("storage", "Storage", "fail", round(need_disk), 0, "No datastore is mounted by every host of the cluster")
        sto.update(headroom=None, pct=None)
    else:
        short_reserve = bool(reserve) and need_disk <= free < need_disk * (1 + reserve)
        st = "fail" if need_disk > free else "warn" if need_disk > 0.9 * free or short_reserve else "pass"
        sto = _check("storage", "Storage", st, round(need_disk), round(max(free, 0)), (
            f"{_fmt(t['disk_gb'])} GB" + (f" {factor_text}" if factor != 1 else "")
            + f" against {_fmt(max(free, 0))} GB free below the {rules['ds_fill_pct']:g}% fill limit on {f['datastores']} shared "
            + f"datastore{'s' if f['datastores'] != 1 else ''} ({f['ds_types']})"
            + (" with this cluster's VMs moved off" if dedicated else "")
            + (f", less than the {reserve_pct:g}% free-capacity reserve Broadcom asks for" if short_reserve else "")))
        sto.update(headroom=round(free - need_disk), pct=round(100 * need_disk / free, 1) if free > 0 else None, reserve_short=short_reserve,
                   vsan_factor=factor)
    checks.append(sto)

    lv = req["largest_vm"]
    fits = lv["vcpu"] <= f["min_host_cores"] and lv["ram_gb"] <= f["min_host_mem_gb"]
    checks.append(_check("largest_vm", "Largest VM", "pass" if fits else "fail", f"{lv['vcpu']} vCPU · {round(lv['ram_gb'])} GB",
                         f"{f['min_host_cores']} cores · {_fmt(f['min_host_mem_gb'])} GB",
                         f"{lv['name']} must fit on the smallest host without overcommitting its cores"))

    verdict = f["readiness"]
    rd = {"ready": "pass", "review": "warn", "remediate": "warn", "blocked": "fail"}.get(verdict or "", "warn")
    checks.append(_check("readiness", "VCF 9.1 readiness", rd, "ready", verdict or "not assessed", {
        "ready": "No automated readiness check failed for these hosts",
        "review": "Hosts carry review items (deprecated hardware or features): see VCF 9.1 readiness",
        "remediate": "Hosts need remediation before they can run VCF 9.1 (ESX version, builds, switches)",
        "blocked": "Hosts cannot run VCF 9.1 as they are (CPU, devices or uplinks): management components cannot land here",
    }.get(verdict or "", "Readiness not assessed")))

    worst = max((c["status"] for c in checks), key=ORDER.__getitem__)
    return {
        "verdict": VERDICT[worst], "checks": checks,
        "limits": [c["label"] for c in checks if c["status"] == "fail"],
        "warnings": [c["label"] + (" (below the free-capacity reserve)" if c.get("reserve_short") else "") for c in checks if c["status"] == "warn"],
        "cpu_headroom": cpu["headroom"], "mem_headroom_gb": mem["headroom"], "storage_headroom_gb": sto["headroom"],
    }


def _rules(p: dict[str, Any], s: dict[str, Any]) -> dict[str, Any]:
    def pick(key: str, default: Any) -> Any:
        v = p.get(key)
        return default if v is None else v
    return {"cpu_ratio": float(pick("cpu_ratio", s["cpu_ratio_warn"])), "mem_ratio": float(pick("mem_ratio", s["mem_ratio_warn"])),
            "ha_failures": int(pick("ha_failures", s["ha_failures"])), "ds_fill_pct": float(pick("ds_fill_pct", s["ds_used_warn"])),
            "vsan_overhead": (float(p["vsan_overhead"]) if p.get("vsan_overhead") else None),
            "vsan_arch": p.get("vsan_arch") if p.get("vsan_arch") in ("esa", "osa") else mgmt_vsan_policy().get("default_arch", "esa")}


def sizing(cur: Cur, p: dict[str, Any], s: dict[str, Any]) -> dict[str, Any]:
    rules = _rules(p, s)
    replace = [str(x) for x in p.get("replace") or []]
    # Only clusters the user tagged for management are candidates (Plan › Cluster roles).
    facts = cluster_facts(cur, replace, management_only=True)
    want = p.get("cluster") or {}
    chosen = next((f for f in facts if f["source_id"] == want.get("source_id") and f["cluster"] == want.get("cluster")), None)
    if chosen is None and facts:
        chosen = max(facts, key=lambda f: (f["detected_mgmt"], f["hosts"]))
    # 'detected': the size of the Supervisor already running on the chosen cluster (VEAT Collector exports), else the default
    size, detected = supervisor.resolve_size(cur, p.get("supervisor_size"),
                                             [(chosen["source_id"], chosen["cluster"])] if chosen else [])
    p = {**p, "supervisor_size": size}
    req = requirement(p)

    summary = []
    for f in facts:
        a, d = evaluate(f, req, rules, False), evaluate(f, req, rules, True)
        summary.append({
            **{k: f[k] for k in ("source_id", "vcenter", "datacenter", "cluster", "hosts", "cores", "detected", "detected_mgmt",
                                 "readiness", "ds_types", "tags")},
            "mem_gb": round(f["mem_gb"]), "ds_cap_gb": round(f["ds_cap_gb"]),
            "alongside": {k: a[k] for k in ("verdict", "limits", "warnings", "cpu_headroom", "mem_headroom_gb", "storage_headroom_gb")},
            "dedicated": {k: d[k] for k in ("verdict", "limits", "warnings", "cpu_headroom", "mem_headroom_gb", "storage_headroom_gb")},
        })

    selected = None
    if chosen:
        models = []
        for m in refdata.mgmt_sizing()["models"]:
            r = requirement({**p, "model": m["id"]})
            models.append({"id": m["id"], "label": m["label"], "total": r["total"],
                           "unavailable": model_unavailable(m, s.get("vcf_release")),
                           "alongside": evaluate(chosen, r, rules, False)["verdict"],
                           "dedicated": evaluate(chosen, r, rules, True)["verdict"]})
        selected = {
            "cluster": {k: chosen[k] for k in ("source_id", "vcenter", "datacenter", "cluster", "hosts", "cores", "min_host_cores",
                                                "readiness", "datastores", "ds_types", "all_vsan", "replaced_vms")}
            | {k: round(chosen[k]) for k in ("mem_gb", "min_host_mem_gb", "vcpu_on", "vram_on_gb", "ds_cap_gb", "ds_used_gb",
                                              "replaced_vcpu", "replaced_vram_gb")},
            "alongside": evaluate(chosen, req, rules, False),
            "dedicated": evaluate(chosen, req, rules, True),
            "detected": rows(cur, """
                SELECT vm, vmw_id AS component_id, vmw_component AS component, vmw_group AS "group", vmw_replaceable AS replaceable,
                       vmw_confidence AS confidence, vmw_evidence AS evidence, powerstate, cpus, round(memory_mib / 1024, 1) AS memory_gb,
                       round(coalesce(in_use_mib, 0) / 1024) AS used_gb, host, os, annotation
                FROM vm_x WHERE source_id = ? AND cluster = ? AND vmw_id IS NOT NULL AND NOT template
                ORDER BY vmw_group, vmw_component, vm""", [chosen["source_id"], chosen["cluster"]]),
            "models": models,
        }
    roles_summary = roles.summary(cur)
    suggestions = [] if facts else [
        {k: r[k] for k in ("source_id", "vcenter", "datacenter", "cluster", "hosts", "reason", "tags")}
        for r in roles.listing(cur) if "management" in r["suggested"]]
    return {"catalog": catalog(), "requirement": req, "rules": rules, "replace": replace, "clusters": summary, "selected": selected,
            "roles": roles_summary, "suggested_management": suggestions,
            "target": {"release": s.get("vcf_release"), "unavailable": model_unavailable(req["model"], s.get("vcf_release"))},
            "supervisor": {"size": size, "detected": detected}}


def components(cur: Cur) -> dict[str, Any]:
    """Every detected VMware appliance in the project, and a count per component."""
    return {
        "vms": rows(cur, """
            SELECT source_id, vcenter, datacenter, cluster, host, vm, vmw_id AS component_id, vmw_component AS component,
                   vmw_group AS "group", vmw_replaceable AS replaceable, vmw_confidence AS confidence, vmw_evidence AS evidence,
                   powerstate, cpus, round(memory_mib / 1024, 1) AS memory_gb, round(coalesce(in_use_mib, 0) / 1024) AS used_gb,
                   os, dns_name, annotation
            FROM vm_x WHERE vmw_id IS NOT NULL AND NOT template ORDER BY vmw_group, vmw_component, cluster, vm"""),
        "summary": rows(cur, """
            SELECT vmw_id AS component_id, vmw_component AS component, vmw_group AS "group", count(*) AS vms,
                   count(*) FILTER (WHERE is_on) AS vms_on, count(DISTINCT (source_id, cluster)) AS clusters,
                   sum(cpus) FILTER (WHERE is_on) AS vcpu_on, round(sum(memory_mib) FILTER (WHERE is_on) / 1024) AS vram_on_gb
            FROM vm_x WHERE vmw_id IS NOT NULL AND NOT template GROUP BY ALL ORDER BY "group", component"""),
    }
