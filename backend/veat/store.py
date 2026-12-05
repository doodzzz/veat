"""Per-project DuckDB stores.

One process owns each database file. A single connection per project is cached;
every request works on its own cursor (DuckDB cursors are independent, MVCC
snapshots), and writers (import / analyse) serialise on a per-project lock.
"""

from __future__ import annotations

import shutil
import threading
from collections import OrderedDict
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import duckdb

from .config import get_config

_MAX_OPEN = 8
_open: OrderedDict[str, duckdb.DuckDBPyConnection] = OrderedDict()
_write_locks: dict[str, threading.RLock] = {}
_guard = threading.Lock()


def project_dir(pid: str) -> Path:
    return get_config().projects_dir / pid


def _connect(pid: str) -> duckdb.DuckDBPyConnection:
    cfg = get_config()
    path = project_dir(pid)
    path.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path / "data.duckdb"))
    if cfg.duckdb_threads:
        con.execute(f"SET threads = {cfg.duckdb_threads}")
    if cfg.duckdb_memory:
        con.execute(f"SET memory_limit = '{cfg.duckdb_memory}'")
    con.execute(f"SET temp_directory = '{cfg.tmp_dir}'")
    return con


def connection(pid: str) -> duckdb.DuckDBPyConnection:
    with _guard:
        con = _open.get(pid)
        if con is None:
            con = _connect(pid)
            _open[pid] = con
            while len(_open) > _MAX_OPEN:
                _, old = _open.popitem(last=False)
                old.close()
        else:
            _open.move_to_end(pid)
        return con


def cursor(pid: str) -> duckdb.DuckDBPyConnection:
    return connection(pid).cursor()


@contextmanager
def writer(pid: str) -> Iterator[duckdb.DuckDBPyConnection]:
    """Exclusive, transactional cursor for imports and analysis runs."""
    with _guard:
        lock = _write_locks.setdefault(pid, threading.RLock())
    with lock:
        cur = cursor(pid)
        cur.execute("BEGIN")
        try:
            yield cur
            cur.execute("COMMIT")
        except BaseException:
            cur.execute("ROLLBACK")
            raise
        finally:
            cur.close()


def close(pid: str) -> None:
    with _guard:
        con = _open.pop(pid, None)
    if con is not None:
        con.close()


def drop(pid: str) -> None:
    close(pid)
    shutil.rmtree(project_dir(pid), ignore_errors=True)


def close_all() -> None:
    with _guard:
        for con in _open.values():
            con.close()
        _open.clear()


def rows(cur: duckdb.DuckDBPyConnection, sql: str, params: Sequence[Any] | dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Run a query and return a list of dicts."""
    res = cur.execute(sql, params or [])
    names = [d[0] for d in res.description]
    return [dict(zip(names, r)) for r in res.fetchall()]


def one(cur: duckdb.DuckDBPyConnection, sql: str, params: Sequence[Any] | None = None) -> dict[str, Any]:
    res = cur.execute(sql, params or [])
    names = [d[0] for d in res.description]
    row = res.fetchone()
    return dict(zip(names, row)) if row else {}
