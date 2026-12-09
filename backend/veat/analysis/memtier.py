"""NVMe Memory Tiering: can a cluster turn it on with the NVMe devices its hosts already have?

Built at query time from ``host_x``, ``host_disk_x`` (VEAT Collector 1.7+ vHostDisk, or NVMe adapters from vHBA for
other exports), ``vm_x`` and ``vm_gpu_x``, with the rules in the reference pack (``vcf.memory_tiering``, from
Broadcom's vSphere 9.1 Resource Management documentation) and, when uploaded, the Compatibility Guide's Memory
Tiering and vSAN SSD lists (``host_disk_x.mt_*`` / ``ssd_*``).

Three parts, per host and per cluster:

* **hardware**: a local NVMe device that nothing else uses (vSAN, VMFS, ESX itself) or whose partitions can be
  deleted, on the Memory Tiering list for the VCF release, at least DRAM x ratio in size (the tier is capped at
  4 TB); no persistent memory; a second device for mirroring (9.1) is recommended;
* **workload fit**: active memory at most 50% of DRAM; the VMs that stay in DRAM (Fault Tolerance, low latency,
  PCI passthrough / vGPU, large VMs) and their memory;
* **capacity gain**: DRAM + NVMe tier at the chosen ratio, the vRAM the cluster could run (bounded by the
  active-memory guideline and by no overcommit) and how much more that is than today.
"""

from __future__ import annotations

from typing import Any

import duckdb

from ..store import rows
from . import hcl, refdata
from .hclmatch import disk_capacity_gb

Cur = duckdb.DuckDBPyConnection
GIB = 1024.0

_USE_LABEL = {
    "free": "Free", "tier": "Memory tier (active)", "other": "Other partitions", "unknown": "Not known",
    "vsan": "vSAN", "vmfs": "VMFS datastore", "system": "ESX boot / system", "fabric": "NVMe over fabric",
    "not_nvme": "Not NVMe",
}
# Device states that can carry the tier, best first.
_CAN = {"tier": 0, "free": 1, "other": 2, "unknown": 3}
_CLASS = {"listed": 0, None: 1, "no_match": 2, "not_listed": 3}


def _release(s: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    rules = refdata.memory_tiering()
    rel = str(s.get("vcf_release") or "9.1")
    key = "9.0" if rel.startswith("9.0") else "9.1"
    return rel, rules["releases"].get(key, {})


def _gib(mib: float | None) -> float | None:
    return None if mib is None else round(mib / GIB, 1)


def analysis(cur: Cur, s: dict[str, Any], ratio_pct: int | None = None) -> dict[str, Any]:
    rules = refdata.memory_tiering()
    pack = refdata.load()
    ratio = int(ratio_pct or rules["default_ratio_pct"])
    cap_mib = rules["max_tier_gib"] * GIB
    act_max = float(rules["active_dram_max_pct"])
    big_mem, big_cpu = rules["large_vm"]["memory_gib"] * GIB, rules["large_vm"]["vcpus"]
    release_id, rel = _release(s)
    ha_failures = int(s.get("ha_failures") or 1)
    lists = {c: hcl.summary(c) for c in ("memtier", "ssd")}

    hosts = rows(cur, """
        SELECT h.source_id, h.host, h.datacenter, h.cluster, h.standalone, h.source_vcenter AS vcenter, h.vendor, h.model,
               h.memory_mib, h.memory_tiering, h.tier_nvme_mib, h.tier_nvme_pct, h.pmem_mib, h.esx_label, h.esx_num,
               h.maintenance_mode, h.vms_on, h.vram_on_mib,
               coalesce(a.active_mib, 0) AS active_mib, coalesce(a.consumed_mib, 0) AS consumed_mib
        FROM host_x h
        LEFT JOIN (SELECT source_id, host, sum(active_mib) AS active_mib, sum(consumed_mib) AS consumed_mib
                   FROM vm_x WHERE is_on GROUP BY 1, 2) a ON a.source_id = h.source_id AND a.host = h.host
        ORDER BY h.standalone, h.datacenter, h.cluster, h.host""")
    devices = rows(cur, """
        SELECT source_id, host, cluster, device, display_name, nvme, local, transport, adapter, driver, vendor, model,
               capacity_mib, capacity_gib, used_by, datastores, vsan, memory_tier, use, data_source,
               ssd_status, ssd_model, ssd_tiers, mt_status, mt_model, mt_releases, mt_match
        FROM host_disk_x ORDER BY source_id, host, NOT coalesce(nvme, false), device""")
    disk_sheet = cur.execute("SELECT count(*) FROM host_disk").fetchone()[0] > 0
    vsan_hosts = {(r[0], r[1]) for r in cur.execute("""
        SELECT DISTINCT dh.source_id, dh.host FROM ds_host dh
        JOIN datastore_x d ON d.source_id = dh.source_id AND d.name = dh.datastore WHERE upper(d.ds_type) = 'VSAN'""").fetchall()}

    # VMs that stay in DRAM on a tiering host (the ones an export can show).
    dram_only = rows(cur, f"""
        SELECT v.source_id, v.vm, v.datacenter, v.cluster, v.host, v.cpus, v.memory_mib, v.active_mib, v.latency_sensitivity,
               v.ft_state, coalesce(v.gpu, '') ILIKE '%DirectPath%' AS passthrough, coalesce(v.gpu, '') ILIKE '%vGPU%' AS vgpu
        FROM vm_x v
        WHERE v.is_on AND (
              lower(coalesce(v.ft_state, '')) NOT IN ('', 'notconfigured', 'not configured')
           OR lower(coalesce(v.latency_sensitivity, '')) LIKE 'high%'
           OR coalesce(v.gpu, '') ILIKE '%DirectPath%' OR coalesce(v.gpu, '') ILIKE '%vGPU%'
           OR (v.memory_mib > {big_mem} AND v.cpus > {big_cpu}))
        ORDER BY v.memory_mib DESC, v.vm""")
    for v in dram_only:
        why = []
        if (v["ft_state"] or "").lower() not in ("", "notconfigured", "not configured"):
            why.append("Fault Tolerance")
        if (v["latency_sensitivity"] or "").lower().startswith("high"):
            why.append("Low latency (latency sensitivity high)")
        if v["passthrough"]:
            why.append("PCI passthrough (DirectPath I/O)")
        if v["vgpu"]:
            why.append("vGPU (PCI passthrough device)")
        if (v["memory_mib"] or 0) > big_mem and (v["cpus"] or 0) > big_cpu:
            why.append(f"Large VM (more than {rules['large_vm']['memory_gib']} GB and {big_cpu} vCPUs)")
        v["reasons"] = why
        v["memory_gib"] = _gib(v["memory_mib"])
    dram_by_host: dict[tuple[int, str], float] = {}
    for v in dram_only:
        k = (v["source_id"], v["host"])
        dram_by_host[k] = dram_by_host.get(k, 0.0) + float(v["memory_mib"] or 0)

    by_host: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for d in devices:
        d["use_label"] = _USE_LABEL.get(d["use"], d["use"])
        if d["capacity_mib"] is None and d["data_source"] == "vHBA":
            gb = disk_capacity_gb(d["model"])
            if gb:
                d["capacity_mib"] = gb * 1e9 / 1048576
                d["capacity_gib"] = _gib(d["capacity_mib"])
                d["capacity_from_model"] = True
        by_host.setdefault((d["source_id"], d["host"]), []).append(d)

    out_hosts: list[dict[str, Any]] = []
    for h in hosts:
        dram = float(h["memory_mib"] or 0)
        want = min(dram * ratio / 100.0, cap_mib)
        nv = [d for d in by_host.get((h["source_id"], h["host"]), []) if d["nvme"]]
        cand = sorted((d for d in nv if d["use"] in _CAN),
                      key=lambda d: (_CAN[d["use"]], _CLASS.get(d["mt_status"], 2), -(d["capacity_mib"] or 0)))
        usable = [d for d in cand if d["mt_status"] != "not_listed"]
        best = usable[0] if usable else (cand[0] if cand else None)
        checks: list[dict[str, str]] = []

        def add(level: str, text: str, checks: list[dict[str, str]] = checks) -> None:
            checks.append({"level": level, "text": text})

        active_now = bool(h["tier_nvme_mib"]) or (h["memory_tiering"] or "") == "softwareTiering" or any(d["use"] == "tier" for d in nv)
        if (h["pmem_mib"] or 0) > 0 or (h["memory_tiering"] or "") == "hardwareTiering":
            add("fail", "Persistent memory is installed (Intel Optane PMem or NVDIMM-N): it must be removed before Memory Tiering")
        if not nv:
            add("fail", "No NVMe device" + ("" if disk_sheet else " found (this export lists NVMe adapters only)"))
        elif not cand:
            used = sorted({d["use_label"] for d in nv})
            add("fail", "Every NVMe device is in use: " + ", ".join(used))
        if best:
            name = best["model"] or best["device"]
            if best["use"] == "other":
                add("warn", f"{name} has partitions: they must be deleted before it can be the tier")
            elif best["use"] == "unknown":
                if best["data_source"] == "vHBA" and (h["source_id"], h["host"]) in vsan_hosts:
                    add("warn", f"Whether {name} is free is not known: the host has a vSAN datastore, so its NVMe devices are "
                                "probably vSAN disks")
                else:
                    add("warn", f"Whether {name} is free is not known" + (": RVTools exports do not list partitions" if best["data_source"] == "vHBA" else ""))
            st = best["mt_status"]
            if st == "not_listed":
                add("fail", f"{name} is not on the Memory Tiering list for VCF {release_id}" + (f" ({best['mt_match']})" if best.get("mt_match") else ""))
            elif st == "no_match":
                add("warn", f"{name}: No HCL Match in the Memory Tiering list; confirm it in the Compatibility Guide")
            elif st is None:
                add("warn", "Memory Tiering list not uploaded: confirm the device is listed (Endurance Class D, Performance Class F or G)")
            size = best["capacity_mib"]
            if size is None:
                add("warn", f"Size of {name} not known")
            elif size < want * 0.995:
                add("warn", f"{name} ({_gib(size):,.0f} GiB) is smaller than DRAM x {ratio}% ({_gib(want):,.0f} GiB): the tier is limited to the device")
            n_ok = len([d for d in usable if d["use"] in ("free", "tier", "other")])
            if n_ok < 2:
                add("info", "One device: no redundancy for the NVMe tier" + (" (VCF 9.1 mirrors two devices in software)" if rel.get("mirroring") == "software"
                                                                              else " (use a RAID controller)"))
        if (h["esx_num"] or 0) < 90000:
            add("info", f"ESX {h['esx_label'] or '?'} today: Memory Tiering needs ESX {rules['min_esx']} or later")
        if active_now:
            extra = []
            if h["tier_nvme_mib"]:
                extra.append(f"NVMe tier {_gib(h['tier_nvme_mib']):,.0f} GiB")
            if h["tier_nvme_pct"]:
                extra.append(f"Mem.TierNvmePct {h['tier_nvme_pct']:.0f}%")
            add("info", "Memory Tiering is already active" + (f" ({', '.join(extra)})" if extra else ""))
        act_pct = 100.0 * float(h["active_mib"] or 0) / dram if dram else None
        if act_pct is not None and act_pct > act_max:
            add("warn", f"Active memory is {act_pct:.0f}% of DRAM (Broadcom: at most {act_max:.0f}%)")
        fails = [c for c in checks if c["level"] == "fail"]
        hw_ok = best is not None and not fails
        tier = 0.0
        if hw_ok and best["capacity_mib"]:
            tier = min(want, float(best["capacity_mib"]), cap_mib)
        verdict = "not_ready" if fails else "review" if any(c["level"] == "warn" for c in checks) else "active" if active_now else "ready"
        out_hosts.append({
            **{k: h[k] for k in ("source_id", "host", "datacenter", "cluster", "standalone", "vcenter", "vendor", "model",
                                 "memory_tiering", "esx_label", "vms_on")},
            "dram_gib": _gib(dram), "tier_gib": _gib(tier), "logical_gib": _gib(dram + tier), "want_gib": _gib(want),
            "active_gib": _gib(h["active_mib"]), "active_pct": None if act_pct is None else round(act_pct, 1),
            "vram_gib": _gib(h["vram_on_mib"]), "dram_only_gib": _gib(dram_by_host.get((h["source_id"], h["host"]), 0.0)),
            "nvme": len(nv), "nvme_usable": len(usable), "active_now": active_now, "verdict": verdict, "checks": checks,
            "device": None if not best else {k: best.get(k) for k in ("device", "model", "capacity_gib", "use", "use_label", "mt_status",
                                                                       "mt_model", "mt_match", "capacity_from_model")},
            "_dram": dram, "_tier": tier, "_active": float(h["active_mib"] or 0), "_vram": float(h["vram_on_mib"] or 0),
        })

    clusters: dict[tuple[int, str], dict[str, Any]] = {}
    for h in out_hosts:
        c = clusters.setdefault((h["source_id"], h["cluster"]), {
            "source_id": h["source_id"], "vcenter": h["vcenter"], "datacenter": h["datacenter"], "cluster": h["cluster"],
            "standalone": h["standalone"], "hosts": 0, "ready": 0, "review": 0, "not_ready": 0, "active": 0,
            "_dram": 0.0, "_tier": 0.0, "_active": 0.0, "_vram": 0.0, "_logical": [], "issues": {}})
        c["hosts"] += 1
        c[h["verdict"]] += 1
        c["_dram"] += h["_dram"]
        c["_tier"] += h["_tier"]
        c["_active"] += h["_active"]
        c["_vram"] += h["_vram"]
        c["_logical"].append(h["_dram"] + h["_tier"])
        for ch in h["checks"]:
            if ch["level"] in ("fail", "warn"):
                key = _issue_key(ch["text"])
                c["issues"].setdefault(key, {"level": ch["level"], "text": key, "hosts": 0})["hosts"] += 1
    dram_only_cl: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for v in dram_only:
        dram_only_cl.setdefault((v["source_id"], v["cluster"]), []).append(v)

    out_clusters = []
    for key, c in clusters.items():
        dram, tier, active, vram = c["_dram"], c["_tier"], c["_active"], c["_vram"]
        logical = dram + tier
        n_fail = min(ha_failures, max(len(c["_logical"]) - 1, 0)) if not c["standalone"] else 0
        logical_ha = logical - sum(sorted(c["_logical"], reverse=True)[:n_fail])
        dram_ha = dram - sum(sorted((h["_dram"] for h in out_hosts if (h["source_id"], h["cluster"]) == key), reverse=True)[:n_fail])
        ratio_act = active / vram if vram else 0.0
        ceiling = (act_max / 100.0) * dram_ha / ratio_act if ratio_act > 0 else None
        supported = min(logical_ha, ceiling) if ceiling is not None else logical_ha
        today = min(dram_ha, ceiling) if ceiling is not None else dram_ha
        vms = dram_only_cl.get(key, [])
        dram_only_mib = sum(float(v["memory_mib"] or 0) for v in vms)
        act_pct = 100.0 * active / dram if dram else None
        notes = []
        if act_pct is not None and act_pct > act_max:
            notes.append({"level": "warn", "text": f"Active memory is {act_pct:.0f}% of DRAM: Broadcom advises at most {act_max:.0f}%"})
        if vram > logical_ha and tier > 0:
            notes.append({"level": "warn", "text": "Running VMs' vRAM exceeds DRAM + NVMe tier: Broadcom advises no memory overcommit with Memory Tiering"})
        if dram_only_mib > dram_ha * 0.9 and vms:
            notes.append({"level": "warn", "text": "VMs that stay in DRAM use most of the cluster's DRAM"})
        if c["not_ready"] == 0 and c["review"] == 0:
            verdict = "active" if c["active"] == c["hosts"] else "ready"
        elif c["ready"] + c["active"] + c["review"] == 0:
            verdict = "not_ready"
        elif c["not_ready"] and (c["ready"] + c["active"]):
            verdict = "partial"
        else:
            verdict = "review" if not c["not_ready"] else "not_ready"
        if verdict in ("ready", "active") and any(n["level"] == "warn" for n in notes):
            verdict = "review"
        out_clusters.append({
            **{k: c[k] for k in ("source_id", "vcenter", "datacenter", "cluster", "standalone", "hosts", "ready", "review", "not_ready", "active")},
            "verdict": verdict, "dram_gib": _gib(dram), "tier_gib": _gib(tier), "logical_gib": _gib(logical),
            "logical_ha_gib": _gib(logical_ha), "ha_hosts": n_fail, "active_gib": _gib(active),
            "active_pct": None if act_pct is None else round(act_pct, 1), "vram_gib": _gib(vram),
            "supported_vram_gib": _gib(supported), "today_vram_gib": _gib(today),
            "gain_gib": _gib(supported - today) if tier > 0 else 0.0, "headroom_gib": _gib(supported - vram),
            "limited_by": "active memory" if ceiling is not None and ceiling < logical_ha else "capacity",
            "dram_only_vms": len(vms), "dram_only_gib": _gib(dram_only_mib),
            "issues": sorted(c["issues"].values(), key=lambda i: (i["level"] != "fail", -i["hosts"])), "notes": notes,
        })
    order = {"ready": 0, "active": 1, "review": 2, "partial": 3, "not_ready": 4}
    out_clusters.sort(key=lambda c: (c["standalone"], order[c["verdict"]], c["datacenter"] or "", c["cluster"]))
    for h in out_hosts:
        for k in ("_dram", "_tier", "_active", "_vram"):
            h.pop(k)

    nvme = [d for d in devices if d["nvme"]]
    summary = {
        "clusters": len([c for c in out_clusters if not c["standalone"]]),
        "clusters_ready": len([c for c in out_clusters if not c["standalone"] and c["verdict"] in ("ready", "active")]),
        "clusters_review": len([c for c in out_clusters if not c["standalone"] and c["verdict"] in ("review", "partial")]),
        "clusters_not_ready": len([c for c in out_clusters if not c["standalone"] and c["verdict"] == "not_ready"]),
        "hosts": len(out_hosts), "hosts_ready": len([h for h in out_hosts if h["verdict"] in ("ready", "active")]),
        "hosts_active": len([h for h in out_hosts if h["active_now"]]),
        "nvme_devices": len(nvme), "nvme_free": len([d for d in nvme if d["use"] == "free"]),
        "nvme_listed": len([d for d in nvme if d["mt_status"] == "listed"]),
        "dram_gib": round(sum(c["dram_gib"] or 0 for c in out_clusters), 1), "tier_gib": round(sum(c["tier_gib"] or 0 for c in out_clusters), 1),
        "gain_gib": round(sum(c["gain_gib"] or 0 for c in out_clusters), 1),
        "dram_only_vms": len(dram_only),
    }
    src = pack.get("sources", {})
    return {
        "release": release_id, "release_note": rel.get("note"), "ratio_pct": ratio,
        "rules": {k: rules[k] for k in ("note", "min_esx", "default_ratio_pct", "min_ratio_pct", "max_ratio_pct", "max_tier_gib",
                                         "active_dram_max_pct", "tiering_starts_pct", "large_vm", "device", "unsupported",
                                         "dram_only", "workload", "checked", "confidence")},
        "sources": {k: src.get(v, v) for k, v in rules["sources"].items()},
        "lists": {k: {"loaded": v["loaded"], "count": v.get("count"), "title": v["title"], "bcg_url": v["bcg_url"]} for k, v in lists.items()},
        "data": {"disk_sheet": disk_sheet, "hosts_from_hba": len({(d["source_id"], d["host"]) for d in devices if d["data_source"] == "vHBA"})},
        "summary": summary, "clusters": out_clusters, "hosts": out_hosts, "devices": nvme, "dram_only": dram_only,
        "ha_failures": ha_failures,
    }


def _issue_key(text: str) -> str:
    """Group the same check across hosts: drop the device name in front of ':' / ' is ' / ' has '."""
    for marker in (" is not on the Memory Tiering list", ": No HCL Match", " has partitions", " is smaller than DRAM"):
        if marker in text:
            rest = text.split(marker, 1)[1]
            return {" is not on the Memory Tiering list": "Device not on the Memory Tiering list" + rest.split(" (", 1)[0],
                    ": No HCL Match": "No HCL Match in the Memory Tiering list",
                    " has partitions": "Device has partitions to delete",
                    " is smaller than DRAM": "Device smaller than DRAM x ratio"}[marker]
    if text.startswith("Whether ") and "probably vSAN disks" in text:
        return "vSAN host: the NVMe devices are probably vSAN disks"
    if text.startswith("Whether ") and "is free is not known" in text:
        return "Device use not known (no partitions in the export)"
    if text.startswith("Size of "):
        return "Device size not known"
    if text.startswith("Active memory is "):
        return "Active memory above the guideline"
    return text
