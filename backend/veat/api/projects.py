from __future__ import annotations

import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import auth, meta, store
from ..analysis import engine
from ..analysis import settings as settings_mod
from ..config import get_config
from ..rvtools import importer
from .common import Json, get_project, project_settings, run_analysis

router = APIRouter(prefix="/api/projects", tags=["projects"], dependencies=[Depends(auth.require_auth)])


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    customer: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=2000)


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    customer: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    settings: dict[str, Any] | None = None


def _view(project: dict[str, Any]) -> dict[str, Any]:
    return {**project, "settings": settings_mod.resolve(project["settings"])}


@router.get("")
def list_projects() -> Json:
    return Json([_view(p) for p in meta.list_projects()])


@router.post("", status_code=201)
def create_project(body: ProjectIn) -> Json:
    try:
        project = meta.create_project(body.name.strip(), body.customer.strip(), body.description.strip(), {})
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "A project with this name already exists.") from exc
    return Json(_view(project), status_code=201)


@router.get("/settings-schema")
def settings_schema() -> Json:
    from ..analysis import refdata
    pack = refdata.load()
    return Json({"numeric": settings_mod.describe(), "versions": pack["versions"], "vcf_releases": pack["vcf"]["releases"],
                 "defaults": settings_mod.defaults(), **settings_mod.describe_features()})


@router.get("/{pid}")
def read_project(pid: str) -> Json:
    return Json(_view(get_project(pid)))


@router.patch("/{pid}")
def patch_project(pid: str, body: ProjectPatch) -> Json:
    project = get_project(pid)
    new_settings = None
    if body.settings is not None:
        pattern = body.settings.get("vcd_tenant_pattern")
        if pattern is not None and (err := settings_mod.pattern_error(pattern)):
            raise HTTPException(422, err)
        by = body.settings.get("report_prepared_by")
        if by is not None and not settings_mod._valid("report_prepared_by", by, {}):  # noqa: SLF001
            raise HTTPException(422, "'Prepared by' takes up to 120 characters on one line.")
        # Store only validated overrides of the defaults.
        resolved = settings_mod.resolve({**project["settings"], **body.settings})
        defaults = settings_mod.defaults()
        new_settings = {k: v for k, v in resolved.items() if v != defaults[k]}
    try:
        meta.update_project(pid, name=body.name and body.name.strip(), customer=body.customer,
                            description=body.description, settings=new_settings)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "A project with this name already exists.") from exc
    if (new_settings is not None and project["stats"].get("sources")
            and settings_mod.analysis_part(new_settings) != settings_mod.analysis_part(project["settings"])):
        run_analysis(pid)
    return Json(_view(get_project(pid)))


@router.delete("/{pid}")
def delete_project(pid: str) -> Json:
    get_project(pid)
    store.drop(pid)
    meta.delete_project(pid)
    return Json({"ok": True})


@router.get("/{pid}/sources")
def list_sources(pid: str) -> Json:
    get_project(pid)
    cur = store.cursor(pid)
    # Read-only: creating the schema here would race with a first import that creates it in its own transaction.
    if not cur.execute("SELECT count(*) FROM duckdb_tables() WHERE schema_name = 'main' AND table_name = 'source'").fetchone()[0]:
        return Json([])
    return Json(store.rows(cur, "SELECT * FROM source ORDER BY id"))


@router.post("/{pid}/imports")
def import_rvtools(pid: str, file: UploadFile = File(...)) -> Json:
    """Upload one RVTools export. Import and analysis run in a single transaction."""
    get_project(pid)
    cfg = get_config()
    filename = Path(file.filename or "upload.xlsx").name
    suffix = Path(filename).suffix.lower()
    if suffix not in (".xlsx", ".xlsm", ".xls", ".zip"):
        raise HTTPException(415, "Upload an RVTools .xlsx export (or a .zip of its CSV exports).")
    with tempfile.NamedTemporaryFile(dir=cfg.tmp_dir, suffix=suffix, delete=False) as tmp:
        tmp_path = Path(tmp.name)
        shutil.copyfileobj(file.file, tmp, length=1 << 20)
    try:
        if tmp_path.stat().st_size > cfg.max_upload_mb * 1024 * 1024:
            raise HTTPException(413, f"File exceeds the {cfg.max_upload_mb} MB upload limit.")
        with store.writer(pid) as cur:
            try:
                result = importer.import_file(cur, tmp_path, filename)
            except importer.ImportError_ as exc:
                raise HTTPException(422, str(exc)) from exc
            stats = run_analysis(pid, cur)
    finally:
        tmp_path.unlink(missing_ok=True)
    return Json({"import": result.__dict__, "stats": stats})


@router.delete("/{pid}/sources/{source_id}")
def delete_source(pid: str, source_id: int) -> Json:
    get_project(pid)
    with store.writer(pid) as cur:
        importer.delete_source(cur, source_id)
        stats = run_analysis(pid, cur)
    return Json({"ok": True, "stats": stats})


@router.post("/{pid}/analyze")
def analyze(pid: str) -> Json:
    project = get_project(pid)
    if not project["stats"].get("sources"):
        raise HTTPException(409, "No data yet. Import an RVTools export first.")
    return Json(run_analysis(pid))


@router.get("/{pid}/rules")
def rules(pid: str) -> Json:
    from ..analysis import rules as rules_mod
    return Json(rules_mod.catalogue(project_settings(get_project(pid))))


__all__ = ["router", "engine"]
