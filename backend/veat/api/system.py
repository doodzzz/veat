from __future__ import annotations

import platform
import shutil
import sys

import duckdb
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import __version__, auth, meta
from ..analysis import refdata
from ..config import get_config
from .common import Json

router = APIRouter(prefix="/api/system", tags=["system"], dependencies=[Depends(auth.require_auth)])


def _mode() -> str:
    return meta.get_setting("mode", get_config().mode)


@router.get("/info")
def info() -> Json:
    cfg = get_config()
    usage = shutil.disk_usage(cfg.data_dir)
    return Json({
        "version": __version__, "python": sys.version.split()[0], "duckdb": duckdb.__version__,
        "platform": platform.platform(), "mode": _mode(), "refdata_url": meta.get_setting("refdata_url", ""),
        "data_dir": str(cfg.data_dir), "disk_free_gb": round(usage.free / 1e9, 1), "disk_total_gb": round(usage.total / 1e9, 1),
        "projects": len(meta.list_projects()), "refdata": refdata.info(), "bundled_refdata": refdata.bundled_version(),
        "max_upload_mb": cfg.max_upload_mb,
    })


class SettingsIn(BaseModel):
    mode: str = Field(pattern="^(online|offline)$")
    refdata_url: str = Field(default="", max_length=500)


@router.put("/settings")
def put_settings(body: SettingsIn) -> Json:
    meta.set_setting("mode", body.mode)
    meta.set_setting("refdata_url", body.refdata_url.strip())
    return Json({"ok": True})


@router.post("/refdata")
def upload_refdata(file: UploadFile = File(...)) -> Json:
    """Offline update: import a reference data pack (.json)."""
    try:
        pack = refdata.install(file.file.read(8 * 1024 * 1024))
    except refdata.RefPackError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Json({"version": pack["version"]})


@router.post("/refdata/refresh")
def refresh_refdata() -> Json:
    """Online update: download the pack from the configured URL."""
    if _mode() != "online":
        raise HTTPException(409, "The appliance is in offline mode. Import a reference data pack file instead.")
    url = meta.get_setting("refdata_url", "")
    if not url:
        raise HTTPException(409, "No reference data URL is configured.")
    try:
        pack = refdata.install(refdata.fetch(url))
    except refdata.RefPackError as exc:
        raise HTTPException(502, str(exc)) from exc
    return Json({"version": pack["version"]})


@router.delete("/refdata")
def reset_refdata() -> Json:
    refdata.reset_to_bundled()
    return Json({"version": refdata.load()["version"]})


@router.get("/refdata/pack")
def download_refdata() -> Json:
    """The active pack, to edit and re-import or to carry to another appliance."""
    return Json(refdata.load(), headers={"Content-Disposition": 'attachment; filename="veat-refpack.json"'})
