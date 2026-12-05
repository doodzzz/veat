"""Per-project analysis settings with defaults and validation."""

from __future__ import annotations

import functools
import re
from typing import Any

import duckdb

from . import refdata

# key: (default, minimum, maximum, label, unit, group)
NUMERIC: dict[str, tuple[float, float, float, str, str, str]] = {
    "cpu_ratio_warn": (4.0, 0.5, 50, "vCPU : pCore ratio - warning", ": 1", "Capacity"),
    "cpu_ratio_crit": (6.0, 0.5, 50, "vCPU : pCore ratio - critical", ": 1", "Capacity"),
    "mem_ratio_warn": (1.0, 0.1, 10, "Allocated vRAM : physical RAM - warning", ": 1", "Capacity"),
    "mem_ratio_crit": (1.25, 0.1, 10, "Allocated vRAM : physical RAM - critical", ": 1", "Capacity"),
    "host_cpu_warn": (70, 1, 100, "Host CPU usage - warning", "%", "Capacity"),
    "host_cpu_crit": (85, 1, 100, "Host CPU usage - critical", "%", "Capacity"),
    "host_mem_warn": (80, 1, 100, "Host memory usage - warning", "%", "Capacity"),
    "host_mem_crit": (90, 1, 100, "Host memory usage - critical", "%", "Capacity"),
    "ha_failures": (1, 0, 4, "Host failures to tolerate (N+x)", "hosts", "Capacity"),
    "ds_used_warn": (80, 1, 100, "Datastore used - warning", "%", "Storage"),
    "ds_used_crit": (90, 1, 100, "Datastore used - critical", "%", "Storage"),
    "ds_overprov_ratio": (2.0, 1, 20, "Thin over-provisioning ratio - warning", ": 1", "Storage"),
    "snapshot_age_warn": (3, 0, 3650, "Snapshot age - warning", "days", "Storage"),
    "snapshot_age_crit": (14, 0, 3650, "Snapshot age - critical", "days", "Storage"),
    "snapshot_size_gib": (50, 1, 100000, "Snapshot size - warning", "GiB", "Storage"),
    "guest_free_pct": (10, 1, 50, "Guest file system free space - warning", "%", "Virtual machines"),
    "oversize_cpu_pct": (10, 1, 50, "CPU right-sizing: usage below", "%", "Virtual machines"),
    "oversize_mem_pct": (15, 1, 50, "Memory right-sizing: active below", "%", "Virtual machines"),
    "min_hw_version": (13, 4, 30, "Oldest acceptable VM hardware version", "", "Virtual machines"),
    "uptime_days": (365, 30, 3650, "Host uptime without reboot - warning", "days", "Hosts"),
    "cert_days": (60, 1, 730, "Host certificate expiry - warning", "days", "Hosts"),
}


# Thresholds that count things (hosts, days, a hardware version): whole numbers only.
INTEGER = {"ha_failures", "snapshot_age_warn", "snapshot_age_crit", "min_hw_version", "uptime_days", "cert_days"}

# Optional analysis features, switched per project. They are evaluated when a page is read, so changing them
# never re-runs the analysis.
FEATURES: dict[str, dict[str, Any]] = {
    "vcd_enabled": {"default": False, "label": "VMware Cloud Director tenants",
                    "description": "Tenant view of VCD-managed VMs: organisations, Org VDCs, vApps, networks and capacity, "
                                   "read from the resource pool and folder names VCD leaves in vCenter."},
}
TENANT_MODES = {"auto": "Organisation folder, else Org VDC", "vdc": "Every Org VDC is a tenant",
                "prefix": "Part of the Org VDC name (regular expression)"}
DEFAULT_PATTERN = r"^([A-Za-z0-9]+)[-_ ]"
QUERY_TIME = {"vcd_enabled", "vcd_tenant_mode", "vcd_tenant_pattern", "report_prepared_by"}


@functools.lru_cache(maxsize=64)
def pattern_error(pattern: str) -> str | None:
    """Why a tenant pattern is unusable (None when it is fine). It must compile in Python and in DuckDB (RE2)."""
    if not isinstance(pattern, str) or not pattern or len(pattern) > 200:
        return "Enter a regular expression of up to 200 characters."
    try:
        if re.compile(pattern).groups < 1:
            return "The expression needs a capture group, for example ^([A-Za-z0-9]+)- ."
    except re.error as exc:
        return f"Not a valid regular expression: {exc}."
    try:
        duckdb.connect().execute("SELECT regexp_extract('x', ?, 1)", [pattern]).fetchone()
    except duckdb.Error as exc:
        return f"Not supported by the query engine (RE2): {str(exc).splitlines()[0]}"
    return None


def defaults() -> dict[str, Any]:
    pack = refdata.load()
    out: dict[str, Any] = {k: v[0] for k, v in NUMERIC.items()}
    out["target_version"] = pack["versions"][-1]
    out["vcf_release"] = pack["vcf"]["default_release"]
    out.update({k: v["default"] for k, v in FEATURES.items()})
    out["vcd_tenant_mode"] = "auto"
    out["vcd_tenant_pattern"] = DEFAULT_PATTERN
    out["report_prepared_by"] = ""
    return out


def resolve(stored: dict[str, Any] | None) -> dict[str, Any]:
    """Merge stored settings over defaults, discarding anything invalid."""
    pack = refdata.load()
    out = defaults()
    for key, value in (stored or {}).items():
        if key in NUMERIC:
            try:
                num = float(value)
            except (TypeError, ValueError):
                continue
            if num != num or num in (float("inf"), float("-inf")):      # NaN or infinite: keep the default
                continue
            _, lo, hi, *_ = NUMERIC[key]
            num = min(max(num, lo), hi)
            out[key] = round(num) if key in INTEGER else num
        elif _valid(key, value, pack):
            out[key] = value
    return out


def _valid(key: str, value: Any, pack: dict[str, Any]) -> bool:
    if key == "target_version":
        return value in pack["versions"]
    if key == "vcf_release":
        return value in {r["id"] for r in pack["vcf"]["releases"]}
    if key in FEATURES:
        return isinstance(value, bool)
    if key == "vcd_tenant_mode":
        return value in TENANT_MODES
    if key == "vcd_tenant_pattern":
        return isinstance(value, str) and pattern_error(value) is None
    if key == "report_prepared_by":
        return isinstance(value, str) and len(value) <= 120 and not any(ch in value for ch in "\r\n")
    return False


def analysis_part(s: dict[str, Any]) -> dict[str, Any]:
    """The settings the stored analysis depends on (a change re-runs it)."""
    return {k: v for k, v in s.items() if k not in QUERY_TIME}


def describe_features() -> dict[str, Any]:
    return {"features": [{"key": k, **v} for k, v in FEATURES.items()],
            "tenant_modes": [{"id": k, "label": v} for k, v in TENANT_MODES.items()], "default_pattern": DEFAULT_PATTERN}


def describe() -> list[dict[str, Any]]:
    return [{"key": k, "default": v[0], "min": v[1], "max": v[2], "label": v[3], "unit": v[4], "group": v[5], "integer": k in INTEGER}
            for k, v in NUMERIC.items()]
