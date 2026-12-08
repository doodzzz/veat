"""Shared API helpers: JSON response, project access, automatic re-analysis."""

from __future__ import annotations

import json
import math
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import duckdb
from fastapi import HTTPException
from starlette.responses import Response

from .. import meta, store
from ..analysis import engine, hcl, refdata
from ..analysis import settings as settings_mod


def _default(o: Any) -> Any:
    if isinstance(o, (datetime, date, time)):
        return o.isoformat()
    if isinstance(o, Decimal):
        return float(o)
    if isinstance(o, timedelta):
        return o.total_seconds()
    if isinstance(o, (set, tuple)):
        return list(o)
    return str(o)


def _clean(o: Any) -> Any:
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


class Json(Response):
    """Fast JSON response for query results (skips pydantic and jsonable_encoder)."""

    media_type = "application/json"

    def render(self, content: Any) -> bytes:
        try:
            return json.dumps(content, default=_default, separators=(",", ":"), allow_nan=False).encode()
        except ValueError:  # NaN / infinity somewhere in the payload
            return json.dumps(_clean(content), default=_default, separators=(",", ":")).encode()


def get_project(pid: str) -> dict[str, Any]:
    project = meta.get_project(pid)
    if project is None:
        raise HTTPException(404, "Project not found.")
    return project


def project_settings(project: dict[str, Any]) -> dict[str, Any]:
    return settings_mod.resolve(project["settings"])


def run_analysis(pid: str, cur: duckdb.DuckDBPyConnection | None = None) -> dict[str, Any]:
    """(Re)analyse a project and cache its headline stats on the project record."""
    project = get_project(pid)
    if cur is not None:
        stats = engine.analyze(cur, project["settings"])
    else:
        with store.writer(pid) as wcur:
            stats = engine.analyze(wcur, project["settings"])
    meta.update_project(pid, stats=stats)
    return stats


def reader(pid: str) -> tuple[duckdb.DuckDBPyConnection, dict[str, Any]]:
    """Cursor on an analysed project plus its resolved settings.

    A project is re-analysed transparently when the reference pack or the rule
    engine changed since its last run, so views never show stale conclusions.
    """
    project = get_project(pid)
    stats = project["stats"]
    if not stats.get("sources"):
        raise HTTPException(409, "No data yet. Import an RVTools export first.")
    if (stats.get("refpack") != refdata.load()["version"] or stats.get("engine") != engine.ENGINE_VERSION
            or stats.get("hcl") != hcl.stamp()):
        run_analysis(pid)
    return store.cursor(pid), project_settings(project)
