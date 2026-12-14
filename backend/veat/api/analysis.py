from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from starlette.responses import Response, StreamingResponse

from .. import auth, store
from ..analysis import asbuilt, bundle, clouddir, converge, grid, memtier, mgmt, network, queries, report, roles, supervisor, vcd, vcfops
from ..analysis import settings as settings_mod
from .common import Json, get_project, reader

router = APIRouter(prefix="/api/projects/{pid}", tags=["analysis"], dependencies=[Depends(auth.require_auth)])

TRACKS = ("health", "compat", "vcf")


@router.get("/overview")
def overview(pid: str) -> Json:
    cur, _ = reader(pid)
    return Json(queries.overview(cur))


@router.get("/topology")
def topology(pid: str) -> Json:
    cur, _ = reader(pid)
    return Json(queries.topology(cur))


@router.get("/clusters/{source_id}/{cluster:path}")
def cluster_detail(pid: str, source_id: int, cluster: str) -> Json:
    cur, _ = reader(pid)
    detail = queries.cluster_detail(cur, source_id, cluster)
    if detail is None:
        raise HTTPException(404, "Cluster not found.")
    return Json(detail)


@router.get("/capacity")
def capacity(pid: str) -> Json:
    cur, s = reader(pid)
    return Json(queries.capacity(cur, s))


@router.get("/rightsizing")
def rightsizing(pid: str) -> Json:
    cur, s = reader(pid)
    return Json(queries.rightsizing(cur, s))


@router.get("/licensing")
def licensing(pid: str) -> Json:
    cur, _ = reader(pid)
    return Json(queries.licensing(cur))


class ClusterRef(BaseModel):
    source_id: int
    cluster: str = Field(max_length=512)


def _lim(key: str) -> tuple[float, float]:
    return settings_mod.NUMERIC[key][1], settings_mod.NUMERIC[key][2]


# Ranges of the sizing overrides: the same as the project settings they override, so a project default is always a
# valid override too. Returned with every sizing result so the UI never offers a value the API refuses.
SIZING_LIMITS: dict[str, dict[str, float | bool]] = {
    "cpu_ratio": {"min": _lim("cpu_ratio_warn")[0], "max": _lim("cpu_ratio_warn")[1], "step": 0.5, "integer": False},
    "mem_ratio": {"min": _lim("mem_ratio_warn")[0], "max": _lim("mem_ratio_warn")[1], "step": 0.05, "integer": False},
    "ha_failures": {"min": _lim("ha_failures")[0], "max": _lim("ha_failures")[1], "step": 1, "integer": True},
    "ds_fill_pct": {"min": _lim("ds_used_warn")[0], "max": _lim("ds_used_warn")[1], "step": 1, "integer": False},
    "vsan_overhead": {"min": 1, "max": 4, "step": 0.05, "integer": False},
    "workload_domains": {"min": 0, "max": 50, "step": 1, "integer": True},
}


def _f(key: str) -> dict[str, float]:
    return {"ge": SIZING_LIMITS[key]["min"], "le": SIZING_LIMITS[key]["max"]}


class SizingIn(BaseModel):
    """VCF 9.1 management components against the project's clusters (ratios etc. default to project settings)."""
    model: str = Field(default="ha_small", pattern="^[a-z0-9_]{1,32}$")
    instance: str = Field(default="first", pattern="^(first|additional)$")
    optional: dict[str, bool] = Field(default_factory=dict)
    edge_size: str = Field(default="large", pattern="^[a-z]{1,16}$")
    workload_domains: int = Field(default=0, **_f("workload_domains"))
    wld_vcenter_size: str = Field(default="medium", pattern="^[a-z]{1,16}$")
    wld_nsx: str = Field(default="dedicated", pattern="^(dedicated|shared)$")
    wld_nsx_size: str = Field(default="large", pattern="^[a-z]{1,16}$")
    cpu_ratio: float | None = Field(default=None, **_f("cpu_ratio"))
    mem_ratio: float | None = Field(default=None, **_f("mem_ratio"))
    ha_failures: int | None = Field(default=None, **_f("ha_failures"))
    ds_fill_pct: float | None = Field(default=None, **_f("ds_fill_pct"))
    # None: by cluster size and vSAN architecture (the vSAN default policy, as the 9.1.2 planning workbook sizes it)
    vsan_overhead: float | None = Field(default=None, **_f("vsan_overhead"))
    vsan_arch: str = Field(default="esa", pattern="^(esa|osa)$")
    supervisor_size: str = Field(default="detected", pattern="^(detected|none|tiny|small|medium|large)$")
    replace: list[str] = Field(default_factory=list, max_length=64)
    cluster: ClusterRef | None = None


@router.post("/sizing")
def sizing(pid: str, body: SizingIn) -> Json:
    cur, s = reader(pid)
    return Json({**mgmt.sizing(cur, body.model_dump(), s), "limits": SIZING_LIMITS})


@router.get("/vmware-components")
def vmware_components(pid: str) -> Json:
    cur, _ = reader(pid)
    return Json(mgmt.components(cur))


# --- cluster roles --------------------------------------------------------------------------

@router.get("/cluster-roles")
def cluster_roles(pid: str) -> Json:
    cur, _ = reader(pid)
    return Json({"tags": [{"id": t, "label": roles.LABELS[t]} for t in roles.TAGS], "clusters": roles.listing(cur),
                 "summary": roles.summary(cur)})


class RoleIn(BaseModel):
    vcenter: str | None = Field(default=None, max_length=512)
    cluster: str = Field(max_length=512)
    tags: list[str] = Field(default_factory=list, max_length=3)


class RolesIn(BaseModel):
    items: list[RoleIn] = Field(min_length=1, max_length=5000)


@router.put("/cluster-roles")
def set_cluster_roles(pid: str, body: RolesIn) -> Json:
    reader(pid)
    for it in body.items:
        bad = set(it.tags) - set(roles.TAGS)
        if bad:
            raise HTTPException(422, f"Unknown role: {', '.join(sorted(bad))}.")
    with store.writer(pid) as cur:
        try:
            n = roles.set_tags(cur, [it.model_dump() for it in body.items])
        except KeyError as exc:
            raise HTTPException(404, f"Cluster not found: {exc.args[0]}.") from exc
    return Json({"ok": True, "updated": n})


# --- networking -----------------------------------------------------------------------------

@router.get("/networking")
def networking(pid: str, prefix: int = Query(24, ge=8, le=30)) -> Json:
    cur, _ = reader(pid)
    return Json(network.overview(cur, prefix))


@router.get("/gpus")
def gpus(pid: str) -> Json:
    """Physical GPUs of the hosts and GPU devices of the VMs (VEAT Collector 1.6+)."""
    cur, _ = reader(pid)
    return Json(queries.gpus(cur))


@router.get("/memory-tiering")
def memory_tiering(pid: str, ratio: int = Query(0, ge=0, le=400)) -> Json:
    """NVMe Memory Tiering per cluster and host: hardware, workload fit and capacity gain (0 = the default ratio)."""
    cur, s = reader(pid)
    return Json(memtier.analysis(cur, s, ratio or None))


# --- VMware Cloud Director tenants ----------------------------------------------------------------

@router.get("/supervisors")
def supervisors(pid: str) -> Json:
    """vSphere Supervisors, namespaces, services, VM classes, zones, NSX projects, VPCs and IP blocks (VEAT Collector)."""
    cur, s = reader(pid)
    return Json(supervisor.overview(cur, s["vcf_release"]))


@router.get("/cloud-director")
def cloud_director(pid: str) -> Json:
    """VMware Cloud Director from VEAT Collector Cloud Director exports: provider, organizations, migration checks."""
    cur, _ = reader(pid)
    if not clouddir.present(cur):
        raise HTTPException(404, "No Cloud Director export in this project.")
    return Json(clouddir.overview(cur))


@router.get("/cloud-director/org")
def cloud_director_org(pid: str, source: int = Query(ge=1), name: str = Query(min_length=1, max_length=512)) -> Json:
    """One organization: its objects, tenant topology, VCF Automation counterpart and migration checks."""
    cur, s = reader(pid)
    detail = clouddir.org_detail(cur, s, source, name)
    if detail is None:
        raise HTTPException(404, "Organization not found.")
    return Json(detail)


@router.get("/vcf-operations")
def vcf_operations(pid: str) -> Json:
    """VCF Operations from VEAT Collector VCF Operations exports: fleet, instances, domains, components, certificates,
    passwords and the findings."""
    cur, _ = reader(pid)
    if not vcfops.present(cur):
        raise HTTPException(404, "No VCF Operations export in this project.")
    return Json(vcfops.overview(cur))


@router.get("/vcf-operations/topology")
def vcf_operations_topology(pid: str) -> Json:
    """The fleet topology: fleet, VCF instances, domains, clusters and hosts (from the domains' vCenter exports)."""
    cur, _ = reader(pid)
    if not vcfops.present(cur):
        raise HTTPException(404, "No VCF Operations export in this project.")
    return Json(vcfops.topology(cur))


@router.get("/vcd")
def vcd_overview(pid: str) -> Json:
    cur, s = reader(pid)
    return Json(vcd.overview(cur, s))


def _vcd_on(s: dict) -> None:
    if not s.get("vcd_enabled"):
        raise HTTPException(409, "The VMware Cloud Director view is switched off for this project.")


@router.get("/vcd/tenant")
def vcd_tenant(pid: str, name: str = Query(max_length=512), prefix: int = Query(24, ge=8, le=30)) -> Json:
    cur, s = reader(pid)
    _vcd_on(s)
    detail = vcd.tenant(cur, s, name, prefix)
    if detail is None:
        raise HTTPException(404, "Tenant not found.")
    return Json(detail)


@router.get("/vcd/vms")
def vcd_vms(pid: str) -> Json:
    cur, s = reader(pid)
    _vcd_on(s)
    return Json(vcd.vms(cur, s))


@router.get("/converge")
def converge_analysis(pid: str, model: str = Query("ha_small", pattern="^[a-z0-9_]{1,32}$"),
                      supervisor_size: str = Query("detected", pattern="^(detected|none|tiny|small|medium|large)$")) -> Json:
    """VCF 9.1 import and convergence: every vCenter against both paths."""
    cur, s = reader(pid)
    return Json(converge.analysis(cur, s, model, supervisor_size))


@router.get("/compatibility")
def compatibility(pid: str) -> Json:
    cur, s = reader(pid)
    return Json(queries.compatibility(cur, s))


@router.get("/readiness")
def readiness(pid: str) -> Json:
    cur, s = reader(pid)
    return Json(queries.readiness(cur, s))


class ChecklistIn(BaseModel):
    item_id: str = Field(max_length=64, pattern="^[a-z0-9-]{1,64}$")
    status: str = Field(pattern="^(open|pass|fail|na)$")
    note: str = Field(default="", max_length=2000)


@router.put("/checklist")
def checklist(pid: str, body: ChecklistIn) -> Json:
    reader(pid)
    with store.writer(pid) as cur:
        cur.execute("INSERT OR REPLACE INTO checklist_state VALUES (?, ?, ?)", [body.item_id, body.status, body.note])
    return Json({"ok": True})


@router.get("/findings/summary")
def findings_summary(pid: str, track: str = "health") -> Json:
    if track not in TRACKS:
        raise HTTPException(422, "Unknown track.")
    cur, _ = reader(pid)
    return Json(queries.findings_summary(cur, track))


# --- generic grid ---------------------------------------------------------------------------

def _filters(raw: str | None) -> list[dict]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(422, "filters must be JSON.") from exc
    return parsed if isinstance(parsed, list) else []


def _grid_args(entity: str, track: str | None) -> tuple[str, list] | None:
    if entity not in grid.ENTITIES:
        raise HTTPException(404, "Unknown inventory type.")
    if entity == "findings" and track:
        if track not in TRACKS:
            raise HTTPException(422, "Unknown track.")
        return "list_contains(tracks, ?)", [track]
    return None


@router.get("/inventory")
def inventory_types(pid: str) -> Json:
    stats = get_project(pid)["stats"]
    kinds = stats.get("kinds") or {"vcenter": stats.get("vcenters", 0), "vcd": stats.get("vcd_sites", 0),
                                   "vcfops": stats.get("vcfops_sites", 0)}   # projects analysed before 1.13
    return Json(grid.describe(kinds, gpus=bool(stats.get("gpus") or stats.get("vm_gpus")), config=bool(stats.get("config_vcenters"))))


@router.get("/grid/{entity}")
def grid_rows(pid: str, entity: str, offset: int = 0, limit: int = Query(100, le=1000), sort: str | None = None,
              dir: str = "asc", q: str | None = None, filters: str | None = None, track: str | None = None) -> Json:
    extra = _grid_args(entity, track)
    cur, _ = reader(pid)
    return Json(grid.query(cur, entity, offset=offset, limit=limit, sort=sort, direction=dir, q=q,
                           filters=_filters(filters), extra=extra))


@router.get("/grid/{entity}/facets")
def grid_facets(pid: str, entity: str, col: str, q: str | None = None, filters: str | None = None,
                track: str | None = None) -> Json:
    extra = _grid_args(entity, track)
    cur, _ = reader(pid)
    return Json(grid.facets(cur, entity, col, q, _filters(filters), extra))


@router.get("/grid/{entity}/export.csv")
def grid_export(pid: str, entity: str, sort: str | None = None, dir: str = "asc", q: str | None = None,
                filters: str | None = None, track: str | None = None) -> StreamingResponse:
    extra = _grid_args(entity, track)
    cur, _ = reader(pid)
    name = f"veat-{get_project(pid)['name']}-{entity}.csv".replace(" ", "_").replace('"', "")
    return StreamingResponse(
        grid.export_csv(cur, entity, sort=sort, direction=dir, q=q, filters=_filters(filters), extra=extra),
        media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/report.xlsx")
def report_xlsx(pid: str) -> Response:
    cur, s = reader(pid)
    project = get_project(pid)
    name = f"VEAT-{project['name']}-assessment.xlsx".replace(" ", "_").replace('"', "")
    return Response(report.build(cur, project, s),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/report-bundle.zip")
def report_bundle(pid: str) -> Response:
    """Reporting bundle: CSV per area, executive presentation, Excel workbook and a README, in one ZIP."""
    cur, s = reader(pid)
    name, data = bundle.build(cur, get_project(pid), s)
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/report-deck.pptx")
def report_deck(pid: str) -> Response:
    cur, s = reader(pid)
    name, data = bundle.presentation(cur, get_project(pid), s)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/asbuilt")
def asbuilt_outline(pid: str) -> Json:
    """The VCF instances found in the exports, their domains and sources, and the outline of each as-built document."""
    cur, s = reader(pid)
    return Json(asbuilt.outline(cur, get_project(pid), s))


@router.get("/asbuilt/{instance}.docx")
def asbuilt_document(pid: str, instance: str) -> Response:
    """The as-built (low-level design) Word document of one VCF instance."""
    cur, s = reader(pid)
    project = get_project(pid)
    try:
        data = asbuilt.docx(cur, project, s, instance)
    except KeyError:
        raise HTTPException(404, "No such instance in this project.") from None
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{asbuilt.filename(project, instance)}"'})
