"""Match a project's hardware against the uploaded Broadcom Compatibility Guide (HCL) data.

The HCL decides where it has an entry: a matched CPU sets the host's CPU status (``host_x.cpu_status`` /
``cpu_status_vcf``), a matched server model + CPU series or IO device gets its own status, and anything the
uploaded lists do not cover is reported as "No HCL Match" (the built-in reference rules still apply to it).

Derived tables (always created, empty when nothing is uploaded):

* ``hcl_host``   one row per host: server and CPU matches and their status for the compatibility target and
                 for the VCF 9.1 ESXi release.
* ``hcl_device`` one row per host adapter with a model (HBAs; NICs from VEAT Collector 1.6+, which adds the
                 vendor and PCI IDs). The verdict is copied to ``host_nic_x`` / ``host_hba_x`` (hcl_* columns).
* ``hcl_gpu``    one row per vGPU profile used by a VM class (VEAT Collector exports).

The physical GPUs (``host_gpu_x``, VEAT Collector 1.6+) are matched by PCI device ID against the GPUs list's
"Device ID" column, else by model name; the VM GPU devices (``vm_gpu_x``) by device ID or vGPU profile. Their
verdict goes into their own hcl_* columns.

The host disks (``host_disk_x``: local disks and NVMe devices) are matched by model against the vSAN SSD list
(``ssd_*`` columns) and the Memory Tiering list (``mt_*`` columns, NVMe devices only), for the VCF ESXi release.

Statuses: ``listed``, ``confirm`` (listed, "confirm with vendor": KB 428874), ``not_listed`` (in the list but not
for that release), ``no_match`` (not in the uploaded list) and NULL (that category is not uploaded).
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

import duckdb

from . import hcl

Cur = duckdb.DuckDBPyConnection

# ---- shared helpers ---------------------------------------------------------------------------------------------

def release_status(releases: list[str], target: str) -> str:
    return "listed" if any(hcl.release_key(r) == target for r in releases) else "not_listed"


def _rel_text(releases: list[str]) -> str:
    return ", ".join(sorted(releases, key=hcl._release_sort, reverse=True))


# ---- servers -----------------------------------------------------------------------------------------------------

# First word of a vendor name -> vendor group (several names for one company, or a successor brand).
_VENDOR = {
    "dell": "dell", "emc": "dell", "hpe": "hpe", "hp": "hpe", "hewlett": "hpe", "lenovo": "lenovo", "ibm": "lenovo",
    "cisco": "cisco", "supermicro": "supermicro", "super": "supermicro", "fujitsu": "fujitsu", "fsas": "fujitsu",
    "huawei": "huawei", "xfusion": "huawei", "inspur": "ieit", "ieit": "ieit", "kaytus": "ieit", "quanta": "quanta",
    "qct": "quanta", "giga": "gigabyte", "gigabyte": "gigabyte", "new": "h3c", "h3c": "h3c", "hitachi": "hitachi",
    "nec": "nec", "asustek": "asus", "asus": "asus", "zte": "zte", "oracle": "oracle", "intel": "intel",
}
_VENDOR_WORDS = {"dell", "emc", "hpe", "hp", "lenovo", "cisco", "supermicro", "fujitsu", "huawei", "xfusion", "inspur",
                 "quanta", "gigabyte", "nec", "asus", "oracle", "inc"}


def vendor_group(name: str | None) -> str | None:
    words = re.findall(r"[a-z0-9]+", (name or "").lower())
    return _VENDOR.get(words[0], words[0]) if words else None


def model_key(model: str | None) -> str:
    """"ThinkSystem SR650 V3 -[7D76CTO1WW]-" -> "thinksystemsr650v3"; "Cisco UCSC-C240-M5SX" -> "ucsc240m5sx"."""
    s = re.sub(r"-?\[[^\]]*\]-?", " ", (model or "").lower())
    words = re.findall(r"[a-z0-9]+", s)
    while words and words[0] in _VENDOR_WORDS:
        words = words[1:]
    k = "".join(words)
    return re.sub(r"^ucs([a-z])\1", r"ucs\1", k)      # Cisco reports UCSC-C240-M5SX / UCSB-B200-M5, the guide UCS-C240-M5SX / UCS B200 M5


# ---- CPU series --------------------------------------------------------------------------------------------------

def _num_pattern(num: str) -> tuple[str, int]:
    """Intel "6200" -> ("62", 4): the trailing zeros are any digits."""
    digits = re.match(r"\d+", num).group(0)
    return digits.rstrip("0") or digits[0], len(digits)


@lru_cache(maxsize=512)
def series_patterns(name: str) -> tuple[tuple[Any, ...], ...]:
    """What a CPU Series name covers: (family, number prefix, digits, suffix letter, version) tuples."""
    s = name.lower().replace("™", "").replace("®", "")
    out: list[tuple[Any, ...]] = []
    if "epyc" in s:
        for code in re.findall(r"\b(\d[0-9a-z]{3})x?\b", s.split("epyc", 1)[1]):
            out.append(("epyc", code, 4, "", ""))
        return tuple(out)
    for tier, nums in re.findall(r"\b(platinum|gold|silver|bronze)\s+((?:\d{4}[a-z]?)(?:\s*/\s*\d{4}[a-z]?)*)", s):
        for n in re.findall(r"\d{4}[a-z]?", nums):
            p, ln = _num_pattern(n)
            out.append((tier, p, ln, "", ""))
    for fam, nums, ver in re.findall(r"\b(e[357])-((?:\d{4})(?:/\d{4})*)(?:-?\s*(v\d))?", s):
        for n in nums.split("/"):
            p, ln = _num_pattern(n)
            out.append((fam, p, ln, "", ver))
    for fam, n in re.findall(r"\b([edw])-(\d{4,5})", s):
        p, ln = _num_pattern(n)
        out.append((fam, p, ln, "", ""))
    m = re.search(r"\bmax\s+(\d{4})", s)
    if m:
        p, ln = _num_pattern(m.group(1))
        out.append(("max", p, ln, "", ""))
    m = re.search(r"\batom\b.*?\bc(\d{4})", s)
    if m:
        p, ln = _num_pattern(m.group(1))
        out.append(("atom", p, ln, "", ""))
    # Xeon 6 (Granite Rapids / Sierra Forest / Xeon 6300): "Xeon 6500P/6700P", "Xeon 6900P", "Xeon 6300"
    for n in re.findall(r"(?:xeon\s+|/)(6\d00[pe]?)\b", s):
        if not re.search(r"\b(platinum|gold|silver|bronze)\s+" + n[:4], s):
            p, ln = _num_pattern(n)
            out.append(("xeon6", p, ln, n[4:] if len(n) > 4 else "", ""))
    return tuple(dict.fromkeys(out))


@lru_cache(maxsize=4096)
def cpu_code(model: str | None) -> tuple[str, str, str, str] | None:
    """Host "CPU Model" -> (family, number, suffix, version), e.g. ("gold", "6338", "", "")."""
    s = re.sub(r"\((r|tm)\)|®|™", "", (model or "").lower())
    s = re.sub(r"@.*$", "", s)
    m = re.search(r"\bepyc\s+(\d[0-9a-z]{3})([a-z]*)\b", s)
    if m:
        return ("epyc", m.group(1), m.group(2), "")
    m = re.search(r"\b(platinum|gold|silver|bronze)\s+(\d{4})([a-z+]*)", s)
    if m:
        return (m.group(1), m.group(2), m.group(3), "")
    m = re.search(r"\bmax\s+(\d{4})", s)
    if m:
        return ("max", m.group(1), "", "")
    m = re.search(r"\b(e[357])-(\d{4})[a-z]*\s*(v\d)?", s)
    if m:
        return (m.group(1), m.group(2), "", m.group(3) or "")
    m = re.search(r"\b([edw])-(\d{4,5})([a-z]*)", s)
    if m:
        return (m.group(1), m.group(2), m.group(3), "")
    m = re.search(r"\batom\b.*?\bc(\d{4})", s)
    if m:
        return ("atom", m.group(1), "", "")
    m = re.search(r"\bxeon\s+(6\d{3})([a-z]*)\b", s)
    if m:
        return ("xeon6", m.group(1), m.group(2), "")
    return None


def _covers(pat: tuple[Any, ...], code: tuple[str, str, str, str]) -> bool:
    fam, prefix, digits, suffix, ver = pat
    cfam, num, csuffix, cver = code
    if fam != cfam:
        return False
    if fam == "epyc":           # "7003" = 7xx3, "7Fx2" = 7F?2: first and last character, letters in between must match
        return len(num) == 4 and all(p in "0x" or p == c for p, c in zip(prefix, num)) and prefix[0] == num[0] and prefix[3] == num[3]
    if len(num) != digits or not num.startswith(prefix):
        return False
    if suffix and not csuffix.startswith(suffix):
        return False
    if fam in ("e5", "e7", "e3"):
        return ver == cver
    return True


def _series_rank(name: str, code: tuple[str, str, str, str], cores: int | None) -> int:
    n = name.lower()
    r = 0
    if "cooper" in n:
        r += 0 if code[2].startswith("h") else 5         # Cooper Lake SKUs end in H/HL
    if "4-socket" in n or "ee lcc" in n:
        r += 3
    m = re.search(r"\(([\d\s,or]+)-core\)", n)
    if m and cores:
        allowed = {int(x) for x in re.findall(r"\d+", m.group(1))}
        r += 0 if cores in allowed else 4
    return r


def match_series(cpu_model: str | None, cores: int | None, names: list[str]) -> str | None:
    """The CPU Series (out of ``names``) that covers a host CPU model."""
    code = cpu_code(cpu_model)
    if not code:
        return None
    hits = [n for n in names if any(_covers(p, code) for p in series_patterns(n))]
    if not hits:
        return None
    return min(hits, key=lambda n: (_series_rank(n, code, cores), names.index(n)))


# ---- IO devices --------------------------------------------------------------------------------------------------

_GENERIC = re.compile(r"^(\d+(g|gb|gbe|gbps|gt|gbit|m|mb|tb|w)|x\d{1,2}|pcie\d*|gen\d+|ocp\d*|sfp\d*|qsfp\d*|rj45|v\d+|\d+x\d+g?|"
                      r"\d+p|\d{1,3}|m2|nvme\d*|sas\d*|sata\d*|ddr\d*|\d+i|\d+e)$")


def io_codes(text: str | None) -> frozenset[str]:
    """Distinctive model codes ("x710", "e810", "h755", "lpe32000", "3108"), without speeds, port counts, bus names."""
    s = (text or "").lower().replace("(r)", " ").replace("®", " ")
    s = re.sub(r"([a-z])-(\d)", r"\1\2", s)          # ConnectX-6 -> connectx6
    out = set()
    for t in re.findall(r"[a-z0-9]+", s):
        if len(t) < 3 or _GENERIC.match(t):
            continue
        if re.search(r"\d", t) and (re.search(r"[a-z]", t) or len(t) >= 4):
            out.add(t)
    return frozenset(out)


_NIC_TYPES = ("network", "fcoe", "dpu")


def _kind_ok(kind: str, types: list[str]) -> bool:
    t = " ".join(types).lower()
    nic = any(x in t for x in _NIC_TYPES)
    return nic if kind == "NIC" else (not nic or "fcoe" in t)


# First word of an adapter vendor (as vSphere names it, or the guide's brand) -> company.
_IO_VENDOR = {
    "intel": "intel", "mellanox": "nvidia", "nvidia": "nvidia", "broadcom": "broadcom", "emulex": "broadcom",
    "lsi": "broadcom", "avago": "broadcom", "qlogic": "marvell", "marvell": "marvell", "cavium": "marvell",
    "cisco": "cisco", "amd": "amd", "advanced": "amd", "xilinx": "amd", "pensando": "amd", "solarflare": "amd",
    "chelsio": "chelsio", "microchip": "microchip", "adaptec": "microchip", "pmc": "microchip", "microsemi": "microchip",
    "hewlett": "hpe", "hpe": "hpe", "hp": "hpe", "dell": "dell", "lenovo": "lenovo", "huawei": "huawei",
    "samsung": "samsung", "kioxia": "kioxia", "toshiba": "kioxia", "micron": "micron", "western": "wdc", "wdc": "wdc",
}


def io_vendor(name: str | None) -> str | None:
    words = re.findall(r"[a-z]+", (name or "").lower().replace("(r)", " "))
    return _IO_VENDOR.get(words[0], words[0]) if words else None


def io_key(model: str | None) -> str:
    """Adapter name for exact matching, without the trademark signs and a leading vendor word:
    "Intel(R) Ethernet Controller X710 for 10GbE SFP+" and vSphere's "Ethernet Controller X710 for 10GbE SFP+"
    -> "ethernetcontrollerx710for10gbesfp"."""
    t = re.sub(r"\(r\)|\(tm\)|®|™", " ", (model or "").lower())
    words = re.findall(r"[a-z0-9]+", t)
    while len(words) > 1 and words[0] in _IO_VENDOR:
        words = words[1:]
    return "".join(words)


def _prefer_vendor(hit: list[dict[str, Any]], vendor: str | None) -> list[dict[str, Any]]:
    vg = io_vendor(vendor)
    same = [r for r in hit if io_vendor(r["brand"]) == vg] if vg else []
    return same or hit                         # the chip vendor's own entries before OEM-branded ones


class IoIndex:
    def __init__(self, rows: list[dict[str, Any]]):
        self.rows = rows
        self.exact: dict[str, list[int]] = {}
        self.by_code: dict[str, list[int]] = {}
        self.by_ids: dict[str, list[int]] = {}
        for i, r in enumerate(rows):
            self.exact.setdefault(io_key(r["model"]), []).append(i)
            for c in io_codes(r["model"]):
                self.by_code.setdefault(c, []).append(i)
            for ids in r.get("ids") or ():
                self.by_ids.setdefault(ids, []).append(i)
                self.by_ids.setdefault(ids.rsplit(":", 1)[0], []).append(i)

    def match(self, model: str | None, kind: str, vendor: str | None = None,
              ids: tuple[str | None, ...] | None = None) -> tuple[list[dict[str, Any]], str] | None:
        """Rows for one adapter: by PCI IDs (when the uploaded list has them), else by model name, else by model code.
        ``ids`` = (vid, did, svid, ssid) as 4 hex digits."""
        if ids and self.by_ids and ids[0] and ids[1]:
            vid, did, svid, ssid = (x or "" for x in ids)
            for key, how in ((f"{vid}:{did}:{svid}:{ssid}", f"PCI IDs {vid}:{did} {svid}:{ssid}"),
                             (f"{vid}:{did}:{svid}", f"PCI IDs {vid}:{did} {svid} (any subsystem)")):
                hit = [self.rows[i] for i in dict.fromkeys(self.by_ids.get(key, ()))]
                if hit and svid:
                    return hit, how
        if not model:
            return None
        ex = [self.rows[i] for i in self.exact.get(io_key(model), []) if _kind_ok(kind, self.rows[i]["device_type"])]
        if ex:
            return _prefer_vendor(ex, vendor), "model name"
        codes = io_codes(model)
        score: dict[int, int] = {}
        for c in codes:
            for i in self.by_code.get(c, ()):
                if _kind_ok(kind, self.rows[i]["device_type"]):
                    score[i] = score.get(i, 0) + 1
        if not score:
            return None
        best = max(score.values())
        hit = _prefer_vendor([self.rows[i] for i, v in score.items() if v == best], vendor)
        shared = sorted(codes & io_codes(hit[0]["model"]))
        return hit, "model code " + ", ".join(x.upper() for x in shared)


@lru_cache(maxsize=2)
def io_index(sha: str) -> IoIndex:
    return IoIndex(hcl.rows("io"))


# ---- GPUs ----------------------------------------------------------------------------------------------------------

def gpu_token(profile: str | None) -> str | None:
    """vGPU profile -> GPU model token: "grid_a100-8c" -> "a100", "nvidia_l40s-48q" -> "l40s"."""
    m = re.match(r"\s*(?:grid|nvidia)_([a-z0-9]+?)d?-\d", (profile or "").lower())
    if m:
        return m.group(1)
    m = re.match(r"\s*(?:grid|nvidia)_([a-z0-9]+)", (profile or "").lower())
    return m.group(1) if m else None


def match_gpu(token: str | None, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not token:
        return []
    return [r for r in rows if token in _gpu_words(r["model"])]


def _gpu_words(model: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", re.sub(r"tesla\s+|nvidia", " ", model.lower()))


_GPU_VENDOR = {"10de": "nvidia", "1002": "amd", "8086": "intel"}


def _gpu_vendor_ok(vid: str | None, partner: str) -> bool:
    want = _GPU_VENDOR.get(vid or "")
    p = partner.lower()
    return not want or want in p or (want == "amd" and "advanced micro" in p)


def gpu_model_tokens(model: str | None) -> list[str]:
    """GPU model tokens from vSphere's device name: "GA100 [A100 PCIe 80GB]" -> ["a100"], "TU104GL [Tesla T4]" -> ["t4"],
    "NVIDIAA100-PCIE-80GB" -> ["a100"]. The bracketed marketing name comes first when there is one."""
    m = (model or "").lower()
    inner = re.findall(r"\[([^\]]+)\]", m)
    out = []
    for part in inner + [re.sub(r"\[[^\]]*\]", " ", m)]:
        for t in _gpu_words(part):
            if re.search(r"\d", t) and not re.fullmatch(r"\d+(gb|g|mb)?|pcie\d*|gen\d+|sxm\d*|x\d+", t) and t not in out:
                out.append(t)
    return out


def match_host_gpu(model: str | None, vid: str | None, did: str | None,
                   rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str] | None:
    """A physical GPU against the GPUs list: by PCI device ID ("Device ID" column), else by model name."""
    toks = gpu_model_tokens(model)
    if did:
        hit = [r for r in rows if did in re.split(r"[,\s]+", (r.get("device_id") or "").lower()) and _gpu_vendor_ok(vid, r.get("partner", ""))]
        if hit:
            narrowed = [r for r in hit if set(toks) & set(_gpu_words(r["model"]))]
            return (narrowed or hit), f"device ID {did}"
    for t in toks:
        hit = [r for r in match_gpu(t, rows) if _gpu_vendor_ok(vid, r.get("partner", ""))]
        if hit:
            return hit, "model name"
    return None


# ---- host disks (vSAN SSD and Memory Tiering lists) ----------------------------------------------------------------

# Words that differ between vSphere's device model and the guide's entry for the same drive: brand words, the
# self-encrypting / FIPS variants (same drive, same class), form factors and bus names.
_DISK_NOISE = {
    "sed", "fips", "ise", "sie", "tcg", "opal", "nvme", "ssd", "ent", "enterprise", "dc", "ec", "dn", "express", "flash",
    "drive", "solid", "state", "pcie", "pci", "hot", "swap", "plug", "sff", "lff", "u2", "u3", "e3s", "e1s", "e3l", "m2",
    "aic", "hhhl", "fhhl", "lp", "x4", "x8", "gen3", "gen4", "gen5", "nand", "tlc", "qlc", "mainstream", "perf", "main",
    "dell", "hpe", "hp", "lenovo", "thinksystem", "cisco", "intel", "samsung", "kioxia", "micron", "solidigm", "fujitsu",
    "huawei", "xfusion", "supermicro", "inspur", "the", "and", "with", "adapter",
}
_DUTY = {"mu": "mu", "ri": "ri", "wi": "wi", "vi": "wi", "mi": "mu"}
_CAP = re.compile(r"(\d+(?:\.\d+)?)\s*(tb|gb)\b")


def _disk_words(model: str | None) -> list[str]:
    t = re.sub(r"\(r\)|\(tm\)|®|™", " ", (model or "").lower())
    t = re.sub(r"(?<=[a-z0-9])\.(?=[a-z0-9])", "", t)          # U.2 -> u2, 3.2TB -> 32tb, E3.S -> e3s
    t = re.sub(r"([a-z])-(\d)", r"\1\2", t)                   # CM6-V -> cm6v
    return re.findall(r"[a-z0-9]+", t)


def disk_key(model: str | None) -> str:
    """Model for near-exact matching: "Dell Ent NVMe SED P5600 MU U.2 3.2TB" and vSphere's "Dell Ent NVMe P5600 MU U.2
    3.2TB" -> "p5600mu32tb"."""
    return "".join(w for w in _disk_words(model) if w not in _DISK_NOISE)


def disk_capacity_gb(model: str | None) -> int | None:
    """Capacity written in a model name ("3.2TB" -> 3200, "960GB" -> 960, "1.92 TB" -> 1920)."""
    m = _CAP.findall((model or "").lower())
    if not m:
        return None
    v, unit = m[-1]
    return round(float(v) * (1000 if unit == "tb" else 1))


def disk_codes(model: str | None) -> frozenset[str]:
    """Distinctive product codes ("p5600", "cm6", "pm1735a", "7450", "mtfdkcc3t2tfs"): no capacities or form factors."""
    out = set()
    for w in _disk_words(model):
        if w in _DISK_NOISE or w in _DUTY or re.fullmatch(r"\d+(tb|gb)|\d{1,3}|x\d+|gen\d", w):
            continue
        if re.search(r"\d", w) and (re.search(r"[a-z]", w) or len(w) >= 4):
            out.add(w)
    return frozenset(out)


def _duty(model: str | None) -> str | None:
    ws = set(_disk_words(model))
    hit = {_DUTY[w] for w in ws if w in _DUTY}
    if "mixed" in ws:
        hit.add("mu")
    if "read" in ws and "intensive" in ws:
        hit.add("ri")
    return next(iter(hit)) if len(hit) == 1 else None


class DiskIndex:
    """Guide entries of the vSAN SSD or Memory Tiering list, by model key and by product code."""

    def __init__(self, rows: list[dict[str, Any]]):
        self.rows = rows
        self.exact: dict[str, list[int]] = {}
        self.by_code: dict[str, list[int]] = {}
        self.cap = [disk_capacity_gb(r["model"]) for r in rows]
        self.duty = [_duty(r["model"]) for r in rows]
        for i, r in enumerate(rows):
            self.exact.setdefault(disk_key(r["model"]), []).append(i)
            for c in disk_codes(r["model"]):
                self.by_code.setdefault(c, []).append(i)

    def match(self, model: str | None, vendor: str | None = None, capacity_gb: float | None = None,
              strict: bool = False) -> tuple[list[dict[str, Any]], str] | None:
        """Entries for one device: by model name, else by product code (same capacity and duty when both say).
        ``strict``: an adapter's PCI name rather than the drive's model (RVTools vHBA): a code needs the capacity."""
        if not model or not model.strip():
            return None
        vg = vendor_group(vendor)

        def prefer(idx: list[int]) -> list[dict[str, Any]]:
            hit = [self.rows[i] for i in dict.fromkeys(idx)]
            same = [r for r in hit if vendor_group(r["partner"]) == vg] if vg else []
            return same or hit

        k = disk_key(model)
        if k and self.exact.get(k):
            return prefer(self.exact[k]), "model name"
        codes = disk_codes(model)
        cap = disk_capacity_gb(model)
        if cap is None and capacity_gb:
            cap = capacity_gb
        duty = _duty(model)
        score: dict[int, int] = {}
        for c in codes:
            for i in self.by_code.get(c, ()):
                score[i] = score.get(i, 0) + 1
        ok = []
        for i, n in score.items():
            rc = self.cap[i]
            if cap and rc and abs(rc - cap) > 0.06 * max(rc, cap):     # 3.2 TB vs 3.84 TB: another drive
                continue
            if duty and self.duty[i] and duty != self.duty[i]:
                continue
            if (cap and rc) or (not strict and (len(codes) == 1 or n >= 2 or any(len(c) >= 8 for c in codes))):
                ok.append((n, i))
        if not ok:
            return None
        best = max(n for n, _ in ok)
        idx = [i for n, i in ok if n == best]
        hit = prefer(idx)
        shared = sorted(codes & disk_codes(hit[0]["model"]))
        how = "model code " + ", ".join(x.upper() for x in shared)
        if cap and self.cap[idx[0]]:
            how += f" + {cap / 1000:g} TB" if cap >= 1000 else f" + {cap:g} GB"
        return hit, how


@lru_cache(maxsize=4)
def disk_index(category: str, sha: str) -> DiskIndex:
    return DiskIndex(hcl.rows(category))


def _match_disks(cur: Cur, have: set[str], vcf_target: str) -> dict[str, int]:
    """Fill host_disk_x's ssd_* (vSAN SSD list) and mt_* (Memory Tiering list, NVMe devices) columns."""
    if not have & {"ssd", "memtier"}:
        return {}
    ssd = disk_index("ssd", (hcl.load("ssd") or {}).get("sha256", "")) if "ssd" in have else None
    mt = disk_index("memtier", (hcl.load("memtier") or {}).get("sha256", "")) if "memtier" in have else None
    rows = cur.execute("""
        SELECT d.source_id, d.host, d.device, d.model, d.nvme, d.capacity_mib, h.vendor, d.data_source = 'vHBA'
        FROM host_disk_x d LEFT JOIN host_x h ON h.source_id = d.source_id AND h.host = d.host""").fetchall()
    memo: dict[tuple[Any, ...], dict[str, Any]] = {}
    res = []
    for sid, host, device, model, nvme, cap_mib, vendor, strict in rows:
        cap_gb = round(cap_mib * 1.048576) if cap_mib else None            # MiB -> GB (the guide's unit)
        key = (model, bool(nvme), vendor, cap_gb, strict)
        if key not in memo:
            v: dict[str, Any] = {}
            sm = ssd.match(model, vendor, cap_gb, strict) if ssd and model else None
            if ssd:
                if sm:
                    hit, how = sm
                    rel = sorted({x for r in hit for x in r["releases"]}, key=hcl._release_sort, reverse=True)
                    v.update(ssd_status=release_status(rel, vcf_target), ssd_model=hit[0]["model"],
                             ssd_tiers=", ".join(dict.fromkeys(t for r in hit for t in r.get("tiers", []))), ssd_releases=_rel_text(rel))
                else:
                    v["ssd_status"] = "no_match"
            if mt and nvme:
                mm = mt.match(model, vendor, cap_gb, strict) if model else None
                if mm:
                    hit, how = mm
                    rel = sorted({x for r in hit for x in r["releases"]}, key=hcl._release_sort, reverse=True)
                    v.update(mt_status=release_status(rel, vcf_target), mt_model=hit[0]["model"], mt_releases=_rel_text(rel),
                             mt_match=how + (f" ({len(hit)} entries)" if len(hit) > 1 else ""))
                elif sm:
                    v.update(mt_status="not_listed", mt_match=f"Not in the Memory Tiering list (vSAN SSD: {sm[0][0]['model']})")
                else:
                    v["mt_status"] = "no_match"
            memo[key] = v
        if memo[key]:
            res.append({"source_id": sid, "host": host, "device": device, **memo[key]})
    cols = ("ssd_status", "ssd_model", "ssd_tiers", "ssd_releases", "mt_status", "mt_model", "mt_releases", "mt_match")
    cur.execute("CREATE OR REPLACE TEMP TABLE _hcl_d AS SELECT source_id, host, device, " + ", ".join(cols) + " FROM host_disk_x LIMIT 0")
    _insert(cur, "_hcl_d", res)
    cur.execute("UPDATE host_disk_x SET " + ", ".join(f"{c} = g.{c}" for c in cols) + """ FROM _hcl_d g
                 WHERE g.source_id = host_disk_x.source_id AND g.host = host_disk_x.host AND g.device = host_disk_x.device""")
    cur.execute("DROP TABLE _hcl_d")
    return {"disks": len(res)}


# ---- build -------------------------------------------------------------------------------------------------------

_DDL = """
CREATE OR REPLACE TABLE hcl_host (
    source_id INTEGER, host VARCHAR, datacenter VARCHAR, cluster VARCHAR, vendor VARCHAR, model VARCHAR, cpu_model VARCHAR,
    server_partner VARCHAR, server_model VARCHAR, server_series VARCHAR, server_releases VARCHAR, server_note VARCHAR,
    server_status VARCHAR, server_status_vcf VARCHAR, server_detail VARCHAR,
    cpu_series VARCHAR, cpu_releases VARCHAR, cpu_basis VARCHAR, cpu_hcl_status VARCHAR, cpu_hcl_status_vcf VARCHAR);
CREATE OR REPLACE TABLE hcl_device (
    source_id INTEGER, host VARCHAR, datacenter VARCHAR, cluster VARCHAR, kind VARCHAR, device VARCHAR, driver VARCHAR,
    model VARCHAR, vendor VARCHAR, pci_ids VARCHAR, hcl_brand VARCHAR, hcl_model VARCHAR, hcl_type VARCHAR, releases VARCHAR, match VARCHAR, candidates INTEGER,
    restricted BOOLEAN, status VARCHAR, status_vcf VARCHAR);
CREATE OR REPLACE TABLE hcl_gpu (
    source_id INTEGER, vcenter VARCHAR, vm_class VARCHAR, profile VARCHAR, gpu VARCHAR, hcl_model VARCHAR, releases VARCHAR,
    supervisors VARCHAR[], status VARCHAR, status_vcf VARCHAR);
"""


def _confirm(note: str, target: str) -> bool:
    return bool(note) and any(hcl.release_key(x) == target for x in re.findall(r"esxi\s*\d+\.\d+", note.lower()))


def build(cur: Cur, target: str, vcf_target: str) -> dict[str, Any]:
    """Create the hcl_* tables and let the HCL decide host CPU statuses. Returns what was matched."""
    cur.execute(_DDL)
    have = hcl.loaded()
    if not have:
        return {"loaded": []}
    hosts = cur.execute("""SELECT source_id, host, datacenter, cluster, vendor, model, cpu_model, cores_per_cpu FROM host_x""").fetchall()
    servers = hcl.rows("server") if "server" in have else []
    cpus = hcl.rows("cpu") if "cpu" in have else []
    cpu_names = [c["series"] for c in cpus]
    srv_by_model: dict[str, list[dict[str, Any]]] = {}
    for r in servers:
        srv_by_model.setdefault(model_key(r["model"]), []).append(r)
    srv_series = list(dict.fromkeys(r["cpu_series"] for r in servers))
    out_hosts = []
    for sid, host, dc, cl, vendor, model, cpu_model, cores in hosts:
        row: dict[str, Any] = {"source_id": sid, "host": host, "datacenter": dc, "cluster": cl, "vendor": vendor, "model": model,
                               "cpu_model": cpu_model}
        cpu_rel: list[str] | None = None
        if servers:
            cands = srv_by_model.get(model_key(model), [])
            vg = vendor_group(vendor)
            same = [r for r in cands if vendor_group(r["partner"]) == vg]
            cands = same or ([] if vg in _VENDOR.values() else cands)
            if cands:
                series = match_series(cpu_model, cores, list(dict.fromkeys(r["cpu_series"] for r in cands)))
                hit = next((r for r in cands if r["cpu_series"] == series), None) if series else None
                if hit:
                    row.update(server_partner=hit["partner"], server_model=hit["model"], server_series=hit["cpu_series"],
                               server_releases=_rel_text(hit["releases"]), server_note=hit.get("vcf_note") or None)
                    for key, t in (("server_status", target), ("server_status_vcf", vcf_target)):
                        st = release_status(hit["releases"], t)
                        row[key] = "confirm" if st == "listed" and _confirm(hit.get("vcf_note", ""), t) else st
                    cpu_rel, row["cpu_basis"] = hit["releases"], "server"
                    row["cpu_series"] = hit["cpu_series"]
                else:
                    other = ", ".join(sorted({r["cpu_series"] for r in cands}))[:300]
                    row.update(server_status="no_match", server_status_vcf="no_match", server_partner=cands[0]["partner"],
                               server_model=cands[0]["model"],
                               server_detail=f"{cands[0]['model']} is listed, but not with this CPU ({cpu_model or '?'}); listed with: {other}")
            else:
                row.update(server_status="no_match", server_status_vcf="no_match")
                fallback = match_series(cpu_model, cores, srv_series)
                if fallback and not cpus:
                    row["cpu_series"] = fallback
        if cpus:
            series = match_series(cpu_model, cores, cpu_names)
            if series:
                c = next(x for x in cpus if x["series"] == series)
                cpu_rel = c["releases"] if cpu_rel is None else cpu_rel
                row["cpu_series"] = row.get("cpu_series") or series
                if row.get("cpu_basis") != "server":
                    row["cpu_basis"] = "cpu"
        if cpu_rel is not None:
            row["cpu_releases"] = _rel_text(cpu_rel)
            row["cpu_hcl_status"] = release_status(cpu_rel, target)
            row["cpu_hcl_status_vcf"] = release_status(cpu_rel, vcf_target)
        elif cpus:
            row["cpu_hcl_status"] = row["cpu_hcl_status_vcf"] = "no_match"
        out_hosts.append(row)
    _insert(cur, "hcl_host", out_hosts)

    devices = []
    if "io" in have:
        idx = io_index((hcl.load("io") or {}).get("sha256", ""))
        memo: dict[tuple[Any, ...], Any] = {}
        for sid, host, dc, cl, kind, device, driver, model, vendor, vid, did, svid, ssid, pci_ids in cur.execute("""
                SELECT source_id, host, datacenter, cluster, 'HBA', device, driver, model, NULL, NULL, NULL, NULL, NULL, NULL
                FROM host_hba_x
                UNION ALL
                SELECT source_id, host, datacenter, cluster, 'NIC', device, driver, model, vendor, vid, did, svid, ssid, pci_ids
                FROM host_nic_x""").fetchall():
            if not model and not vid:
                continue
            d: dict[str, Any] = {"source_id": sid, "host": host, "datacenter": dc, "cluster": cl, "kind": kind, "device": device,
                                 "driver": driver, "model": model or pci_ids, "vendor": vendor, "pci_ids": pci_ids}
            key = (model, kind, vendor, vid, did, svid, ssid)
            m = memo[key] if key in memo else memo.setdefault(key, idx.match(model, kind, vendor, (vid, did, svid, ssid)))
            if m:
                hit, how = m
                rel = sorted({x for r in hit for x in r["releases"]}, key=hcl._release_sort, reverse=True)
                best = min(hit, key=lambda r: len(r["model"]))
                d.update(hcl_brand=best["brand"], hcl_model=best["model"], hcl_type=", ".join(best["device_type"]),
                         releases=_rel_text(rel), match=how, candidates=len(hit), restricted=any(r.get("restricted") for r in hit),
                         status=release_status(rel, target), status_vcf=release_status(rel, vcf_target))
            else:
                d.update(status="no_match", status_vcf="no_match")
            devices.append(d)
        _insert(cur, "hcl_device", devices)
        for table, kind in (("host_nic_x", "NIC"), ("host_hba_x", "HBA")):
            cur.execute(f"""
                UPDATE {table} SET hcl_status = d.status, hcl_status_vcf = d.status_vcf, hcl_releases = d.releases,
                       hcl_model = CASE WHEN starts_with(lower(d.hcl_model), lower(d.hcl_brand)) THEN d.hcl_model
                                        ELSE d.hcl_brand || ' ' || d.hcl_model END,
                       hcl_match = d.match || CASE WHEN d.candidates > 1 THEN ' (' || d.candidates || ' entries)' ELSE '' END
                FROM hcl_device d
                WHERE d.kind = '{kind}' AND d.source_id = {table}.source_id AND d.host = {table}.host AND d.device = {table}.device""")

    gpus = []
    if "gpu" in have:
        grows = hcl.rows("gpu")
        try:
            classes = cur.execute("""
                SELECT c.source_id, c.vcenter, c.vm_class, c.vgpu_profiles,
                       list(DISTINCT n.supervisor) FILTER (WHERE n.supervisor IS NOT NULL)
                FROM sv_vmclass c LEFT JOIN sv_ns_x n ON n.source_id = c.source_id
                     AND list_contains(string_split(replace(coalesce(n.vm_classes, ''), ', ', ','), ','), c.vm_class)
                WHERE coalesce(c.vgpu_profiles, '') <> '' GROUP BY ALL""").fetchall()
        except duckdb.Error:
            classes = []
        for sid, vc, cls, profiles, svs in classes:
            for prof in [p.strip() for p in re.split(r"[,;]", profiles) if p.strip()]:
                tok = gpu_token(prof)
                hit = match_gpu(tok, grows)
                g: dict[str, Any] = {"source_id": sid, "vcenter": vc, "vm_class": cls, "profile": prof, "gpu": tok.upper() if tok else None,
                                     "supervisors": svs or []}
                if hit:
                    rel = sorted({x for r in hit for x in r["releases"]}, key=hcl._release_sort, reverse=True)
                    g.update(hcl_model=", ".join(r["model"] for r in hit[:3]), releases=_rel_text(rel),
                             status=release_status(rel, target), status_vcf=release_status(rel, vcf_target))
                else:
                    g.update(status="no_match", status_vcf="no_match")
                gpus.append(g)
        _insert(cur, "hcl_gpu", gpus)
        hw = _match_gpu_devices(cur, grows, target, vcf_target)
    else:
        hw = {}
    hw.update(_match_disks(cur, have, vcf_target))

    # The HCL decides the CPU status where it matched (host_x drives topology, capacity and the CPU rules).
    cur.execute("""
        UPDATE host_x SET
            cpu_status = CASE h.cpu_hcl_status WHEN 'listed' THEN
                              CASE WHEN h.server_status = 'confirm' THEN 'deprecated' ELSE 'supported' END
                         ELSE 'not_supported' END,
            cpu_status_vcf = CASE h.cpu_hcl_status_vcf WHEN 'listed' THEN
                                  CASE WHEN h.server_status_vcf = 'confirm' THEN 'deprecated' ELSE 'supported' END
                             ELSE 'not_supported' END,
            cpu_family = h.cpu_series, cpu_codename = 'Broadcom Compatibility Guide',
            cpu_note = 'Listed for ' || h.cpu_releases || ' (' || CASE h.cpu_basis WHEN 'server' THEN 'Systems / Servers' ELSE 'CPU Series' END
                       || ' list).'
                       || CASE WHEN h.server_status_vcf = 'confirm' THEN ' ' || h.server_note || ': confirm support with the server vendor.' ELSE '' END
        FROM hcl_host h
        WHERE h.source_id = host_x.source_id AND h.host = host_x.host AND h.cpu_hcl_status IN ('listed', 'not_listed')""")
    cur.execute("""
        UPDATE cluster_x SET worst_cpu_rank = a.r, cpu_families = a.f
        FROM (SELECT source_id, cluster, string_agg(DISTINCT cpu_family, ', ') AS f,
                     min(CASE cpu_status_vcf WHEN 'discontinued' THEN 0 WHEN 'not_supported' THEN 0 WHEN 'unknown' THEN 1
                                             WHEN 'deprecated' THEN 2 ELSE 3 END) AS r
              FROM host_x GROUP BY 1, 2) a
        WHERE a.source_id = cluster_x.source_id AND a.cluster = cluster_x.cluster""")
    return {"loaded": sorted(have), "hosts": len(out_hosts), "devices": len(devices), "gpus": len(gpus), **hw}


def _gpu_verdict(m: tuple[list[dict[str, Any]], str] | None, target: str, vcf_target: str) -> tuple[Any, ...]:
    if not m:
        return ("no_match", "no_match", None, None, None)
    hit, how = m
    rel = sorted({x for r in hit for x in r["releases"]}, key=hcl._release_sort, reverse=True)
    return (release_status(rel, target), release_status(rel, vcf_target), ", ".join(r["model"] for r in hit[:3]),
            _rel_text(rel), how + (f" ({len(hit)} entries)" if len(hit) > 1 else ""))


def _match_gpu_devices(cur: Cur, grows: list[dict[str, Any]], target: str, vcf_target: str) -> dict[str, int]:
    """Fill the hcl_* columns of host_gpu_x (physical GPUs) and vm_gpu_x (VM GPU devices)."""
    memo: dict[tuple[Any, ...], tuple[Any, ...]] = {}

    def verdict(model: str | None, vid: str | None, did: str | None, profile: str | None) -> tuple[Any, ...] | None:
        key = (model, vid, did, profile)
        if key not in memo:
            if did or model:
                m = match_host_gpu(model, vid, did, grows)
            else:
                m = None
            if not m and profile:
                tok = gpu_token(profile)
                hit = match_gpu(tok, grows)
                m = (hit, "vGPU profile " + profile) if hit else None
            memo[key] = _gpu_verdict(m, target, vcf_target) if (did or model or profile) else None
        return memo[key]

    out = {}
    for table, cols, keys in (("host_gpu_x", "model, vid, did, NULL", ("source_id", "host", "pci")),
                              ("vm_gpu_x", "model, vid, did, vgpu_profile", ("source_id", "vm_uuid", "vm", "device"))):
        rows = cur.execute(f"SELECT {', '.join(keys)}, {cols} FROM {table}").fetchall()
        res = []
        for r in rows:
            v = verdict(*r[len(keys):])
            if v:
                res.append(dict(zip(keys, r[:len(keys)], strict=True)) | dict(zip(
                    ("hcl_status", "hcl_status_vcf", "hcl_model", "hcl_releases", "hcl_match"), v, strict=True)))
        cur.execute(f"CREATE OR REPLACE TEMP TABLE _hcl_g AS SELECT {', '.join(keys)}, hcl_status, hcl_status_vcf, hcl_model, "
                    f"hcl_releases, hcl_match FROM {table} LIMIT 0")
        _insert(cur, "_hcl_g", res)
        on = " AND ".join(f"g.{k} IS NOT DISTINCT FROM {table}.{k}" for k in keys)
        cur.execute(f"""UPDATE {table} SET hcl_status = g.hcl_status, hcl_status_vcf = g.hcl_status_vcf, hcl_model = g.hcl_model,
                               hcl_releases = g.hcl_releases, hcl_match = g.hcl_match FROM _hcl_g g WHERE {on}""")
        cur.execute("DROP TABLE _hcl_g")
        out[table.replace("_x", "s")] = len(res)
    return out


def _insert(cur: Cur, table: str, rows: list[dict[str, Any]], chunk: int = 500) -> None:
    """Multi-row INSERTs (executemany is row by row in DuckDB)."""
    if not rows:
        return
    cols = [r[1] for r in cur.execute(f"PRAGMA table_info('{table}')").fetchall()]
    one = "(" + ", ".join("?" for _ in cols) + ")"
    for i in range(0, len(rows), chunk):
        part = rows[i:i + chunk]
        cur.execute(f"INSERT INTO {table} VALUES " + ", ".join(one for _ in part), [r.get(c) for r in part for c in cols])
