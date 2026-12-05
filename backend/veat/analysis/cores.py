"""vSphere core calculation across every project.

Physical cores are what the hosts have; licensed cores apply Broadcom's per-core subscription minimum of 16 cores
per CPU (reference pack ``vcf.min_cores_per_cpu_license``), so a host with two 12-core CPUs counts 32. Both are
summed per project and per customer, split by ESX major version (6.7, 7.0, 8.0, 9.0 …).

A customer's total counts each host (vCenter + host name, case-insensitive) once, from its most recent export, so
the same vCenter imported into two projects of one customer is not counted twice. Project totals count every host
of the project.

The per-host facts are copied from each project's last analysis into the appliance database
(``meta.host_cores``), so this page reads one small table instead of opening every project.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any

import duckdb

from . import refdata

UNKNOWN = "Unknown"
NO_CUSTOMER = "No customer"

SNAPSHOT_SQL = """
    SELECT h.source_id, coalesce(h.source_vcenter, '') AS vcenter, h.datacenter, h.cluster, h.host,
           h.esx_major, h.esx_label, h.num_cpu, h.cores_per_cpu, h.num_cores,
           CAST(coalesce(h.maintenance_mode, false) AS INTEGER) AS maintenance, h.cpu_model, h.vendor, h.model,
           strftime(h.as_of, '%Y-%m-%d %H:%M') AS as_of
    FROM host_x h
    ORDER BY h.source_id, h.host
"""


def signature(project: dict[str, Any]) -> str:
    """Identifies the analysis run a snapshot was taken from (projects analysed before 1.4.0 have no stamp)."""
    stats = project.get("stats") or {}
    return f"a{stats['analysed_at']}" if stats.get("analysed_at") else f"u{project.get('updated_at')}"


def snapshot(cur: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    cols = [d[0] for d in cur.execute(SNAPSHOT_SQL).description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def min_cores_per_cpu() -> int:
    return int(refdata.load()["vcf"].get("min_cores_per_cpu_license") or 16)


def customer_key(name: str | None) -> str:
    return " ".join((name or "").split()).casefold()


def _version_key(v: str) -> tuple[int, ...]:
    if v == UNKNOWN:
        return (-1,)
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return (-1,)


def host_figures(h: dict[str, Any], minimum: int) -> dict[str, Any]:
    """CPUs, physical and licensed cores of one host; hosts without CPU data count 0 and are flagged."""
    cores = int(h.get("num_cores") or 0)
    cpus = int(h.get("num_cpu") or 0)
    per = int(h.get("cores_per_cpu") or 0)
    if cores <= 0:
        return {"sockets": cpus, "cores": 0, "licensed_cores": 0, "no_cpu_data": True}
    cpus = cpus or 1
    per = per or math.ceil(cores / cpus)
    return {"sockets": cpus, "cores": cores, "licensed_cores": cpus * max(per, minimum), "no_cpu_data": False}


def _empty() -> dict[str, Any]:
    return {"hosts": 0, "sockets": 0, "cores": 0, "licensed_cores": 0, "no_cpu_data": 0, "maintenance": 0}


def _add(acc: dict[str, Any], h: dict[str, Any]) -> None:
    acc["hosts"] += 1
    acc["sockets"] += h["sockets"]
    acc["cores"] += h["cores"]
    acc["licensed_cores"] += h["licensed_cores"]
    acc["no_cpu_data"] += int(h["no_cpu_data"])
    acc["maintenance"] += int(bool(h.get("maintenance")))


def _rollup(hosts: list[dict[str, Any]]) -> dict[str, Any]:
    total, by = _empty(), defaultdict(_empty)
    for h in hosts:
        _add(total, h)
        _add(by[h["esx_major"]], h)
    total["by_version"] = [{"esx_major": v, **by[v]} for v in sorted(by, key=_version_key, reverse=True)]
    return total


def _dedupe(hosts: list[dict[str, Any]], order: dict[str, float]) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]]]:
    """Most recent record per (vCenter, host); returns the kept rows and, for every dropped row, the row kept instead."""
    ranked = sorted(hosts, key=lambda h: (h.get("as_of") or "", order.get(h["project_id"], 0)), reverse=True)
    kept: dict[tuple[str, str], dict[str, Any]] = {}
    dropped: dict[int, dict[str, Any]] = {}
    for h in ranked:
        key = (h["vcenter"].casefold(), h["host"].casefold())
        if key in kept:
            dropped[id(h)] = kept[key]
        else:
            kept[key] = h
    return list(kept.values()), dropped


def _label(members: list[dict[str, Any]], order: dict[str, float]) -> str:
    """The customer name as most of its projects spell it; on a tie, as the most recently changed project does."""
    spelled = [" ".join((p.get("customer") or "").split()) for p in members]
    counts = Counter(spelled)
    latest = {s: max(order[p["id"]] for p, s2 in zip(members, spelled) if s2 == s) for s in counts}
    return max(counts, key=lambda s: (counts[s], latest[s]))


def calculate(projects: list[dict[str, Any]], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Customer and project totals, by ESX major version, plus every host with whether it counts for its customer."""
    minimum = min_cores_per_cpu()
    by_project: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        h = {**r, "esx_major": r.get("esx_major") or UNKNOWN, "vcenter": r.get("vcenter") or "", **host_figures(r, minimum)}
        by_project[h["project_id"]].append(h)

    order = {p["id"]: float(p.get("updated_at") or 0) for p in projects}
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in projects:
        groups[customer_key(p.get("customer"))].append(p)

    project_rows, customer_rows, host_rows = [], [], []
    for key, members in groups.items():
        label = _label(members, order) or NO_CUSTOMER
        hosts = [h for p in members for h in by_project.get(p["id"], [])]
        kept, dropped = _dedupe(hosts, order)
        names = {p["id"]: p["name"] for p in members}
        for p in sorted(members, key=lambda x: x["name"].casefold()):
            ph = by_project.get(p["id"], [])
            stats = p.get("stats") or {}
            project_rows.append({
                "id": p["id"], "name": p["name"], "customer": label, "customer_key": key, "sources": stats.get("sources") or 0,
                "exported": max((h.get("as_of") or "" for h in ph), default="") or None, **_rollup(ph),
                "vcenters": sorted({h["vcenter"] for h in ph if h["vcenter"]}),
            })
            for h in ph:
                instead = dropped.get(id(h))
                host_rows.append({
                    "project_id": p["id"], "project": p["name"], "customer": label, "customer_key": key,
                    **{k: h.get(k) for k in ("vcenter", "datacenter", "cluster", "host", "esx_major", "esx_label", "num_cpu",
                                             "cores_per_cpu", "num_cores", "cpu_model", "vendor", "model", "as_of")},
                    "maintenance": bool(h.get("maintenance")), "sockets": h["sockets"], "cores": h["cores"],
                    "licensed_cores": h["licensed_cores"], "no_cpu_data": h["no_cpu_data"],
                    "counted": instead is None, "counted_in": names.get(instead["project_id"]) if instead else None,
                })
        customer_rows.append({
            "key": key, "customer": label, "projects": [p["id"] for p in sorted(members, key=lambda x: x["name"].casefold())],
            "host_records": len(hosts), "duplicates": len(dropped), **_rollup(kept),
        })

    customer_rows.sort(key=lambda c: (c["key"] == "", c["customer"].casefold()))
    rank = {c["key"]: i for i, c in enumerate(customer_rows)}
    project_rows.sort(key=lambda p: (rank[p["customer_key"]], p["name"].casefold()))
    host_rows.sort(key=lambda h: (rank[h["customer_key"]], h["project"].casefold(), h["vcenter"], h["cluster"] or "", h["host"]))
    versions = sorted({v["esx_major"] for c in customer_rows for v in c["by_version"]}, key=_version_key, reverse=True)
    totals, by = _empty(), defaultdict(_empty)
    for c in customer_rows:
        for k in totals:
            totals[k] += c[k]
        for v in c["by_version"]:
            for k in totals:
                by[v["esx_major"]][k] += v[k]
    totals["by_version"] = [{"esx_major": v, **by[v]} for v in versions]
    totals["duplicates"] = sum(c["duplicates"] for c in customer_rows)
    return {"min_cores_per_cpu": minimum, "versions": versions, "totals": totals,
            "customers": customer_rows, "projects": project_rows, "hosts": host_rows}
