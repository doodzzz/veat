"""Administration › Update HCL: upload the Broadcom Compatibility Guide CSV exports (offline)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from .. import auth
from ..analysis import hcl
from .common import Json

router = APIRouter(prefix="/api/hcl", tags=["hcl"], dependencies=[Depends(auth.require_auth)])

MAX_BYTES = 64 * 1024 * 1024


def _category(category: str) -> str:
    if category not in hcl.CATEGORIES:
        raise HTTPException(404, f"Unknown category {category!r}: use one of {', '.join(hcl.ORDER)}.")
    return category


@router.get("")
def overview() -> Json:
    return Json({"categories": hcl.summaries(), "stamp": hcl.stamp()})


@router.post("/{category}")
def upload(category: str, file: UploadFile = File(...)) -> Json:
    """Replace one category with an uploaded Compatibility Guide export. Projects re-analyse when next opened."""
    _category(category)
    raw = file.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    try:
        summary = hcl.save(category, raw, file.filename or "")
    except hcl.HclError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Json(summary)


@router.delete("/{category}")
def remove(category: str) -> Json:
    return Json({"deleted": hcl.delete(_category(category)), "summary": hcl.summary(category)})


@router.get("/{category}/rows")
def rows(category: str, q: str = Query("", max_length=200), release: str = Query("", max_length=40),
         limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)) -> Json:
    """Browse an uploaded list: free-text search over every field, optional release filter."""
    data = hcl.rows(_category(category))
    words = [w for w in q.lower().split() if w]

    def text(r: dict[str, Any]) -> str:
        return " ".join(" ".join(v) if isinstance(v, list) else str(v) for v in r.values()).lower()

    hits = [r for r in data if all(w in text(r) for w in words)] if words else data
    if release:
        hits = [r for r in hits if release in r.get("releases", [])]
    return Json({"total": len(hits), "rows": hits[offset:offset + limit], "count": len(data)})
