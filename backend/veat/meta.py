"""Appliance metadata: projects, sessions and system settings (SQLite, stdlib only).

Project *data* lives in one DuckDB file per project (see store.py); this small
database only holds what must be listed or checked without opening a project.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from .config import get_config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS project (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    customer TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    settings TEXT NOT NULL DEFAULT '{}',
    stats TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS session (
    token TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS setting (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
-- Per-host CPU facts of every project, copied from its last analysis so the cross-project core calculation never
-- has to open every project database. 'signature' identifies the analysis run the rows were taken from.
CREATE TABLE IF NOT EXISTS host_cores (
    project_id TEXT NOT NULL,
    source_id INTEGER,
    vcenter TEXT NOT NULL DEFAULT '',
    datacenter TEXT,
    cluster TEXT,
    host TEXT NOT NULL,
    esx_major TEXT,
    esx_label TEXT,
    num_cpu INTEGER,
    cores_per_cpu INTEGER,
    num_cores INTEGER,
    maintenance INTEGER,
    cpu_model TEXT,
    vendor TEXT,
    model TEXT,
    as_of TEXT
);
CREATE INDEX IF NOT EXISTS host_cores_project ON host_cores(project_id);
CREATE TABLE IF NOT EXISTS host_cores_state (
    project_id TEXT PRIMARY KEY,
    signature TEXT NOT NULL,
    captured_at REAL NOT NULL
);
"""

_local = threading.local()


def _conn() -> sqlite3.Connection:
    con = getattr(_local, "con", None)
    if con is None:
        con = sqlite3.connect(get_config().meta_db, timeout=30, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.executescript(_SCHEMA)
        _local.con = con
    return con


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    con = _conn()
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


# --- settings -----------------------------------------------------------------

def get_setting(key: str, default: Any = None) -> Any:
    row = _conn().execute("SELECT value FROM setting WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(key: str, value: Any) -> None:
    _conn().execute(
        "INSERT INTO setting(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value)),
    )


# --- projects -----------------------------------------------------------------

def _project(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["settings"] = json.loads(d["settings"])
    d["stats"] = json.loads(d["stats"])
    return d


def list_projects() -> list[dict[str, Any]]:
    rows = _conn().execute("SELECT * FROM project ORDER BY updated_at DESC").fetchall()
    return [_project(r) for r in rows]


def get_project(pid: str) -> dict[str, Any] | None:
    row = _conn().execute("SELECT * FROM project WHERE id = ?", (pid,)).fetchone()
    return _project(row) if row else None


def create_project(name: str, customer: str, description: str, settings: dict) -> dict[str, Any]:
    pid = uuid.uuid4().hex[:12]
    now = time.time()
    _conn().execute(
        "INSERT INTO project(id, name, customer, description, settings, created_at, updated_at) "
        "VALUES(?, ?, ?, ?, ?, ?, ?)",
        (pid, name, customer, description, json.dumps(settings), now, now),
    )
    return get_project(pid)  # type: ignore[return-value]


def update_project(pid: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {"name", "customer", "description", "settings", "stats"}
    sets, args = ["updated_at = ?"], [time.time()]
    for key, value in fields.items():
        if key in allowed and value is not None:
            sets.append(f"{key} = ?")
            args.append(json.dumps(value) if key in ("settings", "stats") else value)
    _conn().execute(f"UPDATE project SET {', '.join(sets)} WHERE id = ?", (*args, pid))
    return get_project(pid)


def delete_project(pid: str) -> None:
    with tx() as con:
        con.execute("DELETE FROM host_cores WHERE project_id = ?", (pid,))
        con.execute("DELETE FROM host_cores_state WHERE project_id = ?", (pid,))
        con.execute("DELETE FROM project WHERE id = ?", (pid,))


# --- per-host core facts (cross-project core calculation) ----------------------

HOST_CORE_COLS = ("source_id", "vcenter", "datacenter", "cluster", "host", "esx_major", "esx_label", "num_cpu", "cores_per_cpu",
                  "num_cores", "maintenance", "cpu_model", "vendor", "model", "as_of")


def host_cores_signatures() -> dict[str, str]:
    return {r["project_id"]: r["signature"] for r in _conn().execute("SELECT project_id, signature FROM host_cores_state")}


def replace_host_cores(pid: str, signature: str, rows: list[dict[str, Any]]) -> None:
    with tx() as con:
        con.execute("DELETE FROM host_cores WHERE project_id = ?", (pid,))
        con.executemany(f"INSERT INTO host_cores(project_id, {', '.join(HOST_CORE_COLS)}) VALUES (?{', ?' * len(HOST_CORE_COLS)})",
                        [(pid, *(r.get(c) for c in HOST_CORE_COLS)) for r in rows])
        con.execute("INSERT OR REPLACE INTO host_cores_state(project_id, signature, captured_at) VALUES (?, ?, ?)",
                    (pid, signature, time.time()))


def host_cores(pids: list[str] | None = None) -> list[dict[str, Any]]:
    sql = f"SELECT project_id, {', '.join(HOST_CORE_COLS)} FROM host_cores"
    if pids is None:
        return [dict(r) for r in _conn().execute(sql)]
    if not pids:
        return []
    return [dict(r) for r in _conn().execute(f"{sql} WHERE project_id IN ({', '.join('?' * len(pids))})", pids)]


# --- sessions -----------------------------------------------------------------

def create_session(token: str, ttl_seconds: int) -> None:
    now = time.time()
    con = _conn()
    con.execute("DELETE FROM session WHERE expires_at < ?", (now,))
    con.execute("INSERT INTO session(token, created_at, expires_at) VALUES(?, ?, ?)",
                (token, now, now + ttl_seconds))


def session_valid(token: str) -> bool:
    row = _conn().execute("SELECT expires_at FROM session WHERE token = ?", (token,)).fetchone()
    return bool(row) and row["expires_at"] > time.time()


def delete_session(token: str) -> None:
    _conn().execute("DELETE FROM session WHERE token = ?", (token,))


def delete_all_sessions() -> None:
    _conn().execute("DELETE FROM session")
