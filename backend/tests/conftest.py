"""Shared fixtures: an isolated data directory and one small synthetic estate per test session."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

_DATA = tempfile.mkdtemp(prefix="veat-test-")
os.environ["VEAT_DEV"] = "1"
os.environ["VEAT_DATA_DIR"] = _DATA
os.environ["VEAT_STATIC_DIR"] = str(Path(_DATA) / "no-ui")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import duckdb  # noqa: E402
import gen_rvtools  # noqa: E402

from veat.analysis import engine  # noqa: E402
from veat.rvtools import importer  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session")
def export(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("rv") / "estate.xlsx"
    gen_rvtools.build(str(path), n_vms=400, seed=42, vcenter="vcsa01.corp.example")
    return path


@pytest.fixture(scope="session")
def _analysed(export):
    con = duckdb.connect()
    con.execute("BEGIN")
    result = importer.import_file(con, export, export.name)
    stats = engine.analyze(con, {})
    con.execute("COMMIT")
    return con, result, stats


@pytest.fixture(scope="session")
def db(_analysed):
    """In-memory project: imported and analysed with default settings."""
    return _analysed[0]


@pytest.fixture(scope="session")
def import_result(_analysed):
    return _analysed[1]


@pytest.fixture(scope="session")
def stats(_analysed):
    return _analysed[2]


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from veat.app import app
    c = TestClient(app, base_url="https://testserver")
    assert c.post("/api/auth/setup", json={"password": PASSWORD}).status_code == 200
    return c


@pytest.fixture(scope="session")
def project(client, export) -> str:
    pid = client.post("/api/projects", json={"name": "pytest estate", "customer": "QA"}).json()["id"]
    with export.open("rb") as fh:
        r = client.post(f"/api/projects/{pid}/imports", files={"file": (export.name, fh)})
    assert r.status_code == 200, r.text
    return pid


# ---- VEAT Collector exports with Supervisor and VPC sheets ---------------------------------------------------------

def _analyse(path: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("BEGIN")
    importer.import_file(con, path, path.name)
    engine.analyze(con, {})
    con.execute("COMMIT")
    return con


@pytest.fixture(scope="session")
def collector_export(tmp_path_factory) -> Path:
    """vCenter 8.0 U3: two Supervisors (NSX segments + VDS behind HAProxy), no VPCs."""
    path = tmp_path_factory.mktemp("vc") / "VEAT-Collector_export_all_2026-12-06_10.00.00.xlsx"
    gen_rvtools.build(str(path), n_vms=300, seed=7, vcenter="vcsa01.corp.example", collector=True)
    return path


@pytest.fixture(scope="session")
def vpc_export(tmp_path_factory) -> Path:
    """vCenter 9.0: a Supervisor on NSX VPC networking with projects, VPCs, subnets, a profile and IP blocks."""
    path = tmp_path_factory.mktemp("vpc") / "VEAT-Collector_export_all_2026-12-06_11.00.00.xlsx"
    gen_rvtools.build(str(path), n_vms=300, seed=8, vcenter="vcsa09.corp.example", vpc=True)
    return path


@pytest.fixture(scope="session")
def sv_db(collector_export):
    return _analyse(collector_export)


@pytest.fixture(scope="session")
def vpc_db(vpc_export):
    return _analyse(vpc_export)
