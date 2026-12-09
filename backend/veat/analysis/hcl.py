"""Broadcom Compatibility Guide (HCL) data: parse the site's CSV exports and keep them for every project.

Administration › Update HCL takes one CSV per category, exactly as the Broadcom Compatibility Guide's
"Export to CSV" writes it (compatibilityguide.broadcom.com, Systems / Servers, CPU Series, IO Devices, GPUs,
vSAN SSD and Memory Tiering).
That export has quirks the parser must undo:

* the header line is not quoted, every value is;
* quotes inside a value are not escaped;
* lists are written one item per line inside the quotes, and *every comma in a value* also becomes a line
  break ("Gold 6100/5100, Silver 4100" arrives as two lines). Single-valued columns are therefore re-joined
  with ", "; list columns (releases, device types, GPU lists) are split on the line breaks;
* empty values appear as "", "-" or " ".

A file re-saved by a spreadsheet (escaped quotes, CRLF, BOM) parses the same way. Each category is stored as
normalised JSON in ``<data_dir>/hcl/<category>.json``; an upload replaces that category.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..config import get_config


class HclError(ValueError):
    """An upload that is not a usable Compatibility Guide export (message shown to the user)."""


# key, title (as the site names the program), Broadcom program id, fields: header -> (field, kind)
# kind: "one" = single value (lines re-joined with ", "), "list" = one item per line, "flag" = non-blank text.
CATEGORIES: dict[str, dict[str, Any]] = {
    "server": {
        "title": "Systems / Servers", "program": "server",
        "required": ("partner name", "model", "cpu series", "supported releases"),
        "fields": {"partner name": ("partner", "one"), "model": ("model", "one"), "cpu series": ("cpu_series", "one"),
                   "supported releases": ("releases", "list"), "gpu partner name": ("gpu_partner", "list"),
                   "gpu device model": ("gpu_model", "list"), "vcf supported. confirm w/vendor": ("vcf_note", "one")},
        "key": ("partner", "model", "cpu_series"),
    },
    "cpu": {
        "title": "CPU Series", "program": "cpu",
        "required": ("cpu series", "supported releases"),
        "fields": {"cpu series": ("series", "one"), "cores/threads": ("cores_threads", "one"), "cpuid info": ("cpuid_info", "one"),
                   "cpuids": ("cpuids", "list"), "supported releases": ("releases", "list")},
        "key": ("series",),
    },
    "io": {
        "title": "IO Devices", "program": "io",
        "required": ("brand name", "model", "device type", "supported releases"),
        "fields": {"brand name": ("brand", "one"), "model": ("model", "one"), "device type": ("device_type", "list"),
                   "supported releases": ("releases", "list"), "_": ("restricted", "flag"),
                   # Optional: the site's export has no PCI IDs, but a file that adds them is matched by ID.
                   **{h: ("vid", "one") for h in ("vid", "vendor id")},
                   **{h: ("did", "one") for h in ("did", "device id")},
                   **{h: ("svid", "one") for h in ("svid", "subvendor id", "sub vendor id", "subsystem vendor id")},
                   **{h: ("ssid", "one") for h in ("ssid", "subsystem id", "subdevice id", "sub device id", "subsystem device id")}},
        "key": ("brand", "model"),
    },
    "gpu": {
        "title": "GPUs", "program": "gpu",
        "required": ("gpu model", "partner", "supported releases"),
        "fields": {"gpu model": ("model", "one"), "partner": ("partner", "one"), "device id": ("device_id", "one"),
                   "supported releases": ("releases", "list")},
        "key": ("partner", "model", "device_id"),
    },
    # The vSAN SSD program (flash devices certified for vSAN, by tier).
    "ssd": {
        "title": "vSAN SSD", "program": "ssd",
        "required": ("partner name", "model", "tier", "supported releases"),
        "fields": {"partner name": ("partner", "one"), "model": ("model", "one"), "tier": ("tiers", "list"),
                   "supported releases": ("releases", "list")},
        "key": ("partner", "model"),
    },
    # The Memory Tiering program: NVMe devices certified as the NVMe tier of ESX memory tiering.
    "memtier": {
        "title": "Memory Tiering", "program": "memorytier",
        "required": ("partner name", "model", "supported releases"),
        "fields": {"partner name": ("partner", "one"), "model": ("model", "one"), "supported releases": ("releases", "list")},
        "key": ("partner", "model"),
    },
}
ORDER = ("server", "cpu", "io", "gpu", "ssd", "memtier")
BCG_URL = "https://compatibilityguide.broadcom.com/search?program={program}&persona=live"
_BLANK = {"", "-", "–", "n/a", "na", "none"}
_RELEASE = re.compile(r"(?:esxi?\s*)?(\d+)\.(\d+)(?:\.\d+)?(?:\s*(u\d+[a-z]?|update\s*\d+))?", re.I)


# ---- parsing ----------------------------------------------------------------------------------------------------

def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise HclError("The file is not text.")


def records(text: str) -> list[list[str]]:
    """CSV records, tolerant of the site's unescaped quotes; standard CSV (doubled quotes, CRLF) also works."""
    out: list[list[str]] = []
    row: list[str] = []
    i, n = 0, len(text)
    while i < n:
        if text[i] == '"':
            i += 1
            buf: list[str] = []
            while i < n:
                c = text[i]
                if c == '"':
                    nxt = text[i + 1] if i + 1 < n else ""
                    if nxt == '"':
                        buf.append('"')
                        i += 2
                        continue
                    if nxt in (",", "\n", "\r", ""):
                        i += 1
                        break
                    buf.append('"')            # a stray quote inside a value (the site does not escape them)
                    i += 1
                    continue
                buf.append(c)
                i += 1
            field = "".join(buf)
        else:
            j = i
            while j < n and text[j] not in ",\r\n":
                j += 1
            field = text[i:j]
            i = j
        row.append(field)
        if i < n and text[i] == ",":
            i += 1
            if i >= n or text[i] in "\r\n":
                row.append("")
        if i >= n or text[i] in "\r\n":
            if i < n and text[i] == "\r":
                i += 1
            if i < n and text[i] == "\n":
                i += 1
            if any(c.strip() for c in row):
                out.append(row)
            row = []
    if row and any(c.strip() for c in row):
        out.append(row)
    return out


def _lines(value: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"[\r\n]+|;\s", value or "")]
    return [p for p in parts if p.lower() not in _BLANK]


def _one(value: str) -> str:
    return re.sub(r"\s+", " ", ", ".join(_lines(value))).strip()


def pci_id(value: str | None) -> str:
    """A PCI vendor/device ID as 4 lower-case hex digits ("0x8086" -> "8086", "A54" -> "0a54"); "" when not one."""
    v = re.sub(r"^0x", "", (value or "").strip().lower())
    return v.zfill(4) if re.fullmatch(r"[0-9a-f]{1,4}", v) else ""


def release_key(label: str) -> str | None:
    """"ESXi 8.0 U3" -> "8.0"."""
    m = _RELEASE.search(label or "")
    return f"{int(m.group(1))}.{int(m.group(2))}" if m else None


def detect(headers: list[str]) -> str | None:
    h = {x.strip().lower() for x in headers}
    for cat in ("io", "gpu", "server", "ssd", "memtier", "cpu"):
        if not all(r in h for r in CATEGORIES[cat]["required"]):
            continue
        if cat == "cpu" and "partner name" in h:
            continue
        # Memory Tiering has only Partner Name, Model and Supported Releases: anything more is another program.
        if cat == "memtier" and h & {"cpu series", "tier", "brand name", "device type", "gpu model"}:
            continue
        return cat
    return None


def parse(raw: bytes, category: str) -> list[dict[str, Any]]:
    """Rows of one category's export, normalised. Raises HclError with a message for the user."""
    if category not in CATEGORIES:
        raise HclError(f"Unknown category {category!r}.")
    recs = records(_decode(raw))
    if not recs:
        raise HclError("The file is empty.")
    headers = [h.strip() for h in recs[0]]
    found = detect(headers)
    spec = CATEGORIES[category]
    if found != category:
        if found:
            raise HclError(f"This is the {CATEGORIES[found]['title']} export, not {spec['title']}. Upload it under {CATEGORIES[found]['title']}.")
        missing = [r for r in spec["required"] if r not in {x.lower() for x in headers}]
        raise HclError(f"Not a {spec['title']} export from the Broadcom Compatibility Guide: missing column(s) "
                       f"{', '.join(missing)}. Use the site's Export to CSV without changing the file.")
    cols = [(i, spec["fields"].get(h.lower())) for i, h in enumerate(headers)]
    rows: list[dict[str, Any]] = []
    seen: dict[tuple[Any, ...], dict[str, Any]] = {}
    for rec in recs[1:]:
        r: dict[str, Any] = {}
        for i, f in cols:
            if not f:
                continue
            v = rec[i] if i < len(rec) else ""
            name, kind = f
            r[name] = _lines(v) if kind == "list" else bool(_one(v)) if kind == "flag" else _one(v)
        r["releases"] = [x for x in r.get("releases", []) if release_key(x)]
        if category == "io":
            ids = [pci_id(r.pop(k, "")) for k in ("vid", "did", "svid", "ssid")]
            if ids[0] and ids[1]:
                r["ids"] = [":".join(ids)]
        key = tuple(r.get(k) or "" for k in spec["key"])
        if not any(key):
            continue
        if key in seen:                       # the same entry again (another device id or variant): merge the lists
            first = seen[key]
            for name, kind in spec["fields"].values():
                if kind == "list":
                    first[name] = list(dict.fromkeys(first.get(name, []) + r.get(name, [])))
                elif kind == "flag":
                    first[name] = bool(first.get(name)) or bool(r.get(name))
            if r.get("ids"):
                first["ids"] = list(dict.fromkeys(first.get("ids", []) + r["ids"]))
            continue
        seen[key] = r
        rows.append(r)
    if not rows:
        raise HclError(f"The {spec['title']} export has a header but no rows.")
    return rows


# ---- store ---------------------------------------------------------------------------------------------------------

def _dir() -> Path:
    d = get_config().data_dir / "hcl"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path(category: str) -> Path:
    return _dir() / f"{category}.json"


@lru_cache(maxsize=8)
def _read(path: str, mtime: float) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load(category: str) -> dict[str, Any] | None:
    """The stored category (meta + rows) or None."""
    p = _path(category)
    try:
        return _read(str(p), p.stat().st_mtime)
    except FileNotFoundError:
        return None


def rows(category: str) -> list[dict[str, Any]]:
    d = load(category)
    return d["rows"] if d else []


def save(category: str, raw: bytes, file_name: str) -> dict[str, Any]:
    parsed = parse(raw, category)
    releases = sorted({x for r in parsed for x in r.get("releases", [])}, key=_release_sort, reverse=True)
    doc = {
        "category": category, "title": CATEGORIES[category]["title"], "file_name": (file_name or "")[:200],
        "uploaded_at": round(time.time(), 3), "sha256": hashlib.sha256(raw).hexdigest(), "count": len(parsed),
        "releases": releases, "rows": parsed,
    }
    p = _path(category)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(p)
    _read.cache_clear()
    return summary(category)


def delete(category: str) -> bool:
    p = _path(category)
    existed = p.exists()
    p.unlink(missing_ok=True)
    _read.cache_clear()
    return existed


def _release_sort(label: str) -> tuple[int, ...]:
    k = release_key(label) or "0.0"
    m = re.search(r"u(\d+)", label.lower())
    return (*map(int, k.split(".")), int(m.group(1)) if m else 0)


def summary(category: str) -> dict[str, Any]:
    spec = CATEGORIES[category]
    d = load(category)
    base = {"category": category, "title": spec["title"], "bcg_url": BCG_URL.format(program=spec["program"]),
            "columns": [h for h in spec["fields"] if h != "_"]}
    if not d:
        return {**base, "loaded": False}
    return {**base, "loaded": True, "file_name": d["file_name"], "uploaded_at": d["uploaded_at"], "count": d["count"],
            "releases": d["releases"], "sha256": d["sha256"][:16]}


def summaries() -> list[dict[str, Any]]:
    return [summary(c) for c in ORDER]


def stamp() -> str:
    """Identifies the loaded HCL data; a change re-analyses projects when they are next opened."""
    parts = []
    for c in ORDER:
        d = load(c)
        parts.append(f"{c}:{d['sha256'][:12]}" if d else f"{c}:-")
    return ",".join(parts)


def loaded() -> set[str]:
    return {c for c in ORDER if _path(c).exists()}
