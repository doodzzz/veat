"""Reference data pack: versioned compatibility and lifecycle knowledge.

The pack is plain JSON so it can be reviewed, diffed and replaced without code
changes. The bundled baseline is used until an administrator imports a newer
pack (offline) or refreshes it from a configured URL (online).
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Any

import duckdb

from ..config import PACKAGE_DIR, get_config

REQUIRED_KEYS = ("schema", "version", "versions", "cpu", "drivers", "guest_os", "lifecycle", "esx_builds", "vcf")
SUPPORTED_SCHEMA = 1


class RefPackError(ValueError):
    pass


def validate(pack: Any) -> dict[str, Any]:
    if not isinstance(pack, dict):
        raise RefPackError("Reference pack must be a JSON object.")
    missing = [k for k in REQUIRED_KEYS if k not in pack]
    if missing:
        raise RefPackError(f"Reference pack is missing: {', '.join(missing)}.")
    if pack["schema"] != SUPPORTED_SCHEMA:
        raise RefPackError(f"Unsupported reference pack schema {pack['schema']} (this build reads schema {SUPPORTED_SCHEMA}).")
    for section in ("cpu", "drivers", "guest_os"):
        for entry in pack[section]:
            try:
                re.compile(entry["match"])
            except (KeyError, re.error) as exc:
                raise RefPackError(f"Invalid 'match' pattern in {section}: {exc}") from exc
    for entry in pack.get("vmware_components", []):
        for key in ("annotation", "name", "os"):
            try:
                re.compile(entry.get(key) or "")
            except re.error as exc:
                raise RefPackError(f"Invalid '{key}' pattern in vmware_components ({entry.get('id')}): {exc}") from exc
    ci = pack["vcf"].get("converge_import")
    if ci is not None and not (isinstance(ci, dict) and isinstance(ci.get("releases"), dict) and isinstance(ci.get("manual"), list)):
        raise RefPackError("vcf.converge_import needs 'releases' (object) and 'manual' (list).")
    for b in pack.get("vcenter_builds", []):
        if not (isinstance(b, list) and len(b) == 4):
            raise RefPackError(f"vcenter_builds entries are [build, label, version, released]: {b!r}")
    return pack


@lru_cache(maxsize=1)
def _load(path: str, mtime: float) -> dict[str, Any]:
    return validate(json.loads(Path(path).read_text(encoding="utf-8")))


def load() -> dict[str, Any]:
    path = get_config().refpack_path
    return _load(str(path), path.stat().st_mtime)


@lru_cache(maxsize=1)
def bundled() -> dict[str, Any]:
    return json.loads((PACKAGE_DIR / "data" / "refpack.json").read_text(encoding="utf-8"))


def vmware_components() -> list[dict[str, Any]]:
    """Appliance signatures; packs older than 2026.10.2 do not carry them, so fall back to the bundled ones."""
    return load().get("vmware_components") or bundled()["vmware_components"]


def mgmt_sizing() -> dict[str, Any]:
    """VCF management component sizing (same fallback rule as :func:`vmware_components`)."""
    return load()["vcf"].get("mgmt_sizing") or bundled()["vcf"]["mgmt_sizing"]


def supervisor_sizing() -> dict[str, Any]:
    """Supervisor control plane sizes (packs before 2026.10.3 lack them)."""
    return mgmt_sizing().get("supervisor") or bundled()["vcf"]["mgmt_sizing"]["supervisor"]


def converge_import() -> dict[str, Any]:
    """VCF 9.1 import / convergence requirements (packs before 2026.10.3 lack them)."""
    return load()["vcf"].get("converge_import") or bundled()["vcf"]["converge_import"]


def supervisor_rules() -> dict[str, Any]:
    """vSphere Supervisor rules for VCF 9.1 (Kubernetes window per release, notes); packs before 2026.12.1 lack them."""
    return load()["vcf"].get("supervisor") or bundled()["vcf"]["supervisor"]


def vcenter_builds() -> list[list[Any]]:
    """[build, label, version, released] per vCenter release (packs before 2026.10.3 lack them)."""
    return load().get("vcenter_builds") or bundled()["vcenter_builds"]


def info() -> dict[str, Any]:
    cfg = get_config()
    pack = load()
    path = cfg.refpack_path
    return {
        "version": pack["version"], "released": pack.get("released"), "notes": pack.get("notes", ""),
        "origin": "imported" if path.parent == cfg.data_dir else "bundled",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest()[:16],
        "versions": pack["versions"], "vcf_releases": pack["vcf"]["releases"],
        "counts": {k: len(pack[k]) for k in ("cpu", "drivers", "guest_os", "esx_builds", "lifecycle")},
        "sources": pack.get("sources", {}),
    }


def install(raw: bytes) -> dict[str, Any]:
    """Validate and activate an uploaded or downloaded pack."""
    try:
        pack = validate(json.loads(raw.decode("utf-8")))
    except json.JSONDecodeError as exc:
        raise RefPackError(f"Not valid JSON: {exc}") from exc
    target = get_config().data_dir / "refpack.json"
    tmp = target.with_suffix(".tmp")
    tmp.write_bytes(raw)
    tmp.replace(target)
    _load.cache_clear()
    return pack


def reset_to_bundled() -> None:
    (get_config().data_dir / "refpack.json").unlink(missing_ok=True)
    _load.cache_clear()


def fetch(url: str, timeout: int = 20) -> bytes:
    """Online mode: download a pack. Only http(s) URLs are accepted."""
    if not url.lower().startswith(("https://", "http://")):
        raise RefPackError("Reference data URL must start with https:// or http://.")
    req = urllib.request.Request(url, headers={"User-Agent": "VEAT"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - scheme checked above
            return resp.read(8 * 1024 * 1024)
    except OSError as exc:
        raise RefPackError(f"Download failed: {exc}") from exc


def bundled_version() -> str:
    return bundled()["version"]


def register(cur: duckdb.DuckDBPyConnection, target: str, vcf_target: str = "9.1") -> None:
    """Materialise the pack as small lookup tables for the rule SQL to join against."""
    pack = load()

    def st(entry: dict, version: str, default: str) -> str:
        return entry.get("status", {}).get(version, default)

    cur.execute("CREATE OR REPLACE TABLE ref_cpu (prio INTEGER, id VARCHAR, vendor VARCHAR, family VARCHAR, "
                "codename VARCHAR, pattern VARCHAR, status VARCHAR, status_vcf VARCHAR, confidence VARCHAR, "
                "source VARCHAR, note VARCHAR)")
    cur.executemany("INSERT INTO ref_cpu VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        [i, e["id"], e["vendor"], e["family"], e["codename"], e["match"], st(e, target, "unknown"),
         st(e, vcf_target, "unknown"), e.get("confidence", "indicative"), e.get("source", ""), e.get("note", "")]
        for i, e in enumerate(pack["cpu"])])

    cur.execute("CREATE OR REPLACE TABLE ref_driver (prio INTEGER, pattern VARCHAR, kind VARCHAR, family VARCHAR, "
                "status VARCHAR, status_vcf VARCHAR, confidence VARCHAR, source VARCHAR, note VARCHAR)")
    cur.executemany("INSERT INTO ref_driver VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        [i, e["match"], e.get("kind", "any"), e["family"], st(e, target, "supported"), st(e, vcf_target, "supported"),
         e.get("confidence", "indicative"), e.get("source", ""), e.get("note", "")]
        for i, e in enumerate(pack["drivers"])])

    cur.execute("CREATE OR REPLACE TABLE ref_guest (prio INTEGER, pattern VARCHAR, family VARCHAR, status VARCHAR, "
                "status_vcf VARCHAR, vendor_eol DATE, confidence VARCHAR)")
    cur.executemany("INSERT INTO ref_guest VALUES (?, ?, ?, ?, ?, ?, ?)", [
        [i, e["match"], e["family"], st(e, target, "supported"), st(e, vcf_target, "supported"),
         e.get("vendor_eol"), e.get("confidence", "indicative")]
        for i, e in enumerate(pack["guest_os"])])

    cur.execute("CREATE OR REPLACE TABLE ref_vmw (prio INTEGER, id VARCHAR, label VARCHAR, grp VARCHAR, replaceable BOOLEAN, "
                "ann VARCHAR, name VARCHAR, os VARCHAR, name_only BOOLEAN)")
    cur.executemany("INSERT INTO ref_vmw VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        [i, e["id"], e["label"], e.get("group", "Other"), bool(e.get("replaceable")), e.get("annotation") or "",
         e.get("name") or "", e.get("os") or "", bool(e.get("name_only"))]
        for i, e in enumerate(vmware_components())])

    cur.execute("CREATE OR REPLACE TABLE ref_build (build BIGINT, label VARCHAR, released DATE)")
    cur.executemany("INSERT INTO ref_build VALUES (?, ?, ?)", [list(b) for b in pack["esx_builds"]])

    cur.execute("CREATE OR REPLACE TABLE ref_vc_build (build BIGINT, label VARCHAR, version VARCHAR, released DATE)")
    cur.executemany("INSERT INTO ref_vc_build VALUES (?, ?, ?, ?)", [list(b) for b in vcenter_builds()])

    cur.execute("CREATE OR REPLACE TABLE ref_lifecycle (product VARCHAR, major VARCHAR, ga DATE, eogs DATE)")
    cur.executemany("INSERT INTO ref_lifecycle VALUES (?, ?, ?, ?)",
                    [[e["product"], e["major"], e.get("ga"), e.get("eogs")] for e in pack["lifecycle"]])


def version_num(version: str) -> int:
    """'8.0.3' -> 80003, comparable with the esx_num column."""
    parts = [int(p) for p in re.findall(r"\d+", version)][:3]
    parts += [0] * (3 - len(parts))
    return parts[0] * 10000 + parts[1] * 100 + parts[2]


def memory_tiering() -> dict[str, Any]:
    """NVMe memory tiering rules (packs before 2026.12.3 lack them)."""
    return load()["vcf"].get("memory_tiering") or bundled()["vcf"]["memory_tiering"]


def vcfa_migration() -> dict[str, Any]:
    """Cloud Director to VCF Automation 9.1 migration facts, mapping and gap texts (packs before 2026.12.4 lack them)."""
    return load()["vcf"].get("vcfa_migration") or bundled()["vcf"]["vcfa_migration"]


def vcf_operations() -> dict[str, Any]:
    """VCF Operations facts: minimum release, upgrade order, console paths and sources (packs before 2026.12.5 lack them)."""
    return load()["vcf"].get("vcf_operations") or bundled()["vcf"]["vcf_operations"]


def source_url(key: str | None) -> str | None:
    """A reference pack source id (e.g. 'kb451182') as its URL."""
    return load().get("sources", {}).get(key or "") or bundled().get("sources", {}).get(key or "")
