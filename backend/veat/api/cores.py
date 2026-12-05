"""Cross-project vSphere core calculation (Projects › Core calculation)."""

from __future__ import annotations

import logging
from typing import Any

import duckdb
from fastapi import APIRouter, Depends, Query

from .. import auth, meta, store
from ..analysis import cores as cores_mod
from .common import Json, run_analysis

log = logging.getLogger("veat.cores")
router = APIRouter(prefix="/api/cores", tags=["cores"], dependencies=[Depends(auth.require_auth)])


def _refresh() -> list[dict[str, Any]]:
    """Bring the per-host snapshots up to date with each project's last analysis; returns the current projects."""
    projects = meta.list_projects()
    have = meta.host_cores_signatures()
    changed = False
    for p in projects:
        sig = cores_mod.signature(p)
        if have.get(p["id"]) == sig:
            continue
        rows: list[dict[str, Any]] = []
        if (p.get("stats") or {}).get("sources"):
            try:
                rows = cores_mod.snapshot(store.cursor(p["id"]))
            except duckdb.Error:
                # analysed by an older engine, or the analysis never finished: analyse now, then read again
                try:
                    run_analysis(p["id"])
                    p = meta.get_project(p["id"]) or p
                    sig = cores_mod.signature(p)
                    rows = cores_mod.snapshot(store.cursor(p["id"]))
                    changed = True
                except Exception:  # one broken project must not take the page down
                    log.exception("core calculation: cannot read project %s", p["id"])
                    continue
        meta.replace_host_cores(p["id"], sig, rows)
    return meta.list_projects() if changed else projects


def _calculate() -> dict[str, Any]:
    projects = _refresh()
    return cores_mod.calculate(projects, meta.host_cores([p["id"] for p in projects]))


@router.get("")
def summary() -> Json:
    """Customer and project totals by ESX major version (physical and licensed cores)."""
    out = _calculate()
    out.pop("hosts")
    return Json(out)


@router.get("/hosts")
def hosts(customer: str | None = Query(None, max_length=200), project: str | None = Query(None, pattern="^[a-f0-9]{1,32}$")) -> Json:
    """Every host behind the totals; `customer` is a customer key from the summary ('' = projects without a customer)."""
    rows = _calculate()["hosts"]
    if customer is not None:
        rows = [h for h in rows if h["customer_key"] == cores_mod.customer_key(customer)]
    if project:
        rows = [h for h in rows if h["project_id"] == project]
    return Json(rows)
