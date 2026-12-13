"""Executive presentation (.pptx): current state, findings and next steps, with an appendix of detail tables.

Built with python-pptx on a 16:9 canvas. Charts are native PowerPoint charts (editable, data inside), tables
are real tables, and every number comes from the bundle's data (see ``bundle.collect``). Slide titles carry the
message ("3 of 8 clusters are blocked for VCF 9.1") rather than a topic label.
"""

from __future__ import annotations

import io
import re
from typing import Any

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_MARK
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from ..rvtools.schema import tool_label

# ---- design tokens -----------------------------------------------------------------------------------------------

INK = RGBColor(0x1B, 0x24, 0x30)        # titles, dark slides
BODY = RGBColor(0x2C, 0x36, 0x42)
MUTED = RGBColor(0x5B, 0x65, 0x73)
TEAL = RGBColor(0x0F, 0x6E, 0x74)       # primary
TEAL_SOFT = RGBColor(0x8C, 0xC3, 0xC0)
LINE = RGBColor(0xD9, 0xDE, 0xE3)
PANEL = RGBColor(0xF1, 0xF4, 0xF6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
ON_DARK_MUTED = RGBColor(0xA9, 0xB4, 0xC2)
TONE = {
    "crit": RGBColor(0xC2, 0x38, 0x3B), "serious": RGBColor(0xE0, 0x7B, 0x4F), "warn": RGBColor(0xE0, 0xA0, 0x30),
    "good": RGBColor(0x2E, 0x8B, 0x57), "low": RGBColor(0x5B, 0x8F, 0xC9), "neutral": RGBColor(0xA3, 0xAB, 0xB5),
}
GLYPH = {"crit": "✕", "serious": "!", "warn": "!", "good": "✓", "low": "i", "neutral": "i"}
TONE_OF = {
    "blocked": "crit", "remediate": "serious", "review": "warn", "ready": "good",
    "critical": "crit", "high": "serious", "medium": "warn", "low": "low", "info": "neutral",
    "fix_first": "serious", "fits": "good", "fits_with_warnings": "warn", "does_not_fit": "crit",
    "supported": "good", "deprecated": "warn", "not_supported": "crit", "discontinued": "crit", "unknown": "neutral",
    "conflict": "crit", "warning": "warn", "fail": "crit", "pass": "good", "manual": "neutral", "na": "neutral",
    "blocker": "crit",
}
LABEL = {
    "blocked": "Blocked", "remediate": "Remediate", "review": "Review", "ready": "Ready", "fix_first": "Fix first",
    "fits": "Fits", "fits_with_warnings": "Fits with warnings", "does_not_fit": "Does not fit", "not_supported": "Not supported",
    "converge": "Converge", "import": "Import", "fail": "Fail", "pass": "Pass", "warn": "Warning", "manual": "Manual",
    "na": "n/a", "info": "Info", "blocker": "Blocker",
}
FONT = "Calibri"
W, H = 13.333, 7.5
LEFT, RIGHT = 0.6, 0.6
TOP = 1.65              # content top on standard slides
BOTTOM = 6.9            # content bottom (footer below)


def tone(v: Any) -> str:
    return TONE_OF.get(str(v or "").lower(), "neutral")


def label(v: Any) -> str:
    s = str(v or "")
    return LABEL.get(s.lower(), s.replace("_", " ").capitalize() if s else "–")


def num(v: Any, digits: int = 0) -> str:
    if v is None or v == "":
        return "–"
    try:
        return f"{float(v):,.{digits}f}"
    except (TypeError, ValueError):
        return str(v)


def plural(n: Any, word: str, many: str | None = None) -> str:
    n = int(n or 0)
    return f"{n:,} {word if n == 1 else many or word + 's'}"


def clip(text: Any, n: int) -> str:
    s = "" if text is None else str(text)
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def tib(gib: Any) -> str:
    v = float(gib or 0)
    return f"{v / 1024:,.1f} TiB" if v >= 1024 else f"{v:,.0f} GiB"


def pages(items: list[Any], per: int) -> list[list[Any]]:
    """Split rows over the fewest pages, evenly (20 rows at 9 per page: 7, 7, 6 rather than 9, 9, 2)."""
    if not items:
        return [[]]
    n = (len(items) + per - 1) // per
    size = (len(items) + n - 1) // n
    return [items[i:i + size] for i in range(0, len(items), size)]


def iso(v: Any, n: int = 10) -> str:
    """A date or timestamp as ISO text (RVTools writes 2026/10/05 09:30)."""
    if v is None or v == "":
        return ""
    if hasattr(v, "isoformat"):
        v = v.isoformat(sep=" ") if hasattr(v, "hour") else v.isoformat()
    return str(v).replace("/", "-").replace("T", " ")[:n]


def short_model(name: str) -> str:
    return str(name).replace("High availability · ", "HA ").replace("High availability", "HA")


def short_vc(name: Any) -> str:
    s = str(name or "")
    return s if s.replace(".", "").isdigit() else s.split(".")[0]


# ---- canvas helpers ---------------------------------------------------------------------------------------------

class Canvas:
    def __init__(self, d: dict[str, Any]):
        self.d = d
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        self.blank = self.prs.slide_layouts[6]
        self.count = 0
        p = d["project"]
        cust = p.get("customer") or ""
        if cust and cust.lower() in p["name"].lower():
            cust = ""
        self.foot = " · ".join(x for x in (p["name"], cust, d["generated"].strftime("%d %b %Y")) if x)

    # slides
    def slide(self, title: str, overline: str | None = None, *, dark: bool = False, notes: str | None = None) -> Any:
        s = self.prs.slides.add_slide(self.blank)
        self.count += 1
        if dark:
            bg = s.background.fill
            bg.solid()
            bg.fore_color.rgb = INK
        if overline:
            self.text(s, LEFT, 0.42, W - LEFT - RIGHT, 0.3, [overline.upper()], size=11, bold=True,
                      color=TEAL_SOFT if dark else TEAL, spacing=1.5)
        if title:
            size = 28 if len(title) <= 60 else 24 if len(title) <= 72 else 21
            self.text(s, LEFT, 0.68, W - LEFT - RIGHT, 0.85, [clip(title, 84)], size=size, bold=True, color=WHITE if dark else INK,
                      anchor=MSO_ANCHOR.TOP)
        self.text(s, LEFT, 7.05, 9, 0.25, [self.foot], size=9, color=ON_DARK_MUTED if dark else MUTED)
        self.text(s, W - RIGHT - 1, 7.05, 1, 0.25, [str(self.count)], size=9, color=ON_DARK_MUTED if dark else MUTED, align=PP_ALIGN.RIGHT)
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        return s

    def text(self, s: Any, x: float, y: float, w: float, h: float, paras: list[Any], *, size: float = 14, bold: bool = False,
             color: RGBColor = BODY, align: Any = None, anchor: Any = None, spacing: float | None = None,
             space_after: float | None = None, name: str | None = None) -> Any:
        """paras: each a str, a (text, opts) run, or a list of runs. opts: size, bold, color, italic."""
        tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        if name:
            tb.name = name
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        if anchor is not None:
            tf.vertical_anchor = anchor
        for i, para in enumerate(paras):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            runs = para if isinstance(para, list) else [para]
            for r in runs:
                txt, o = (r, {}) if isinstance(r, str) else r
                run = p.add_run()
                run.text = txt
                f = run.font
                f.name = FONT
                f.size = Pt(o.get("size", size))
                f.bold = o.get("bold", bold)
                f.italic = o.get("italic", False)
                f.color.rgb = o.get("color", color)
                if spacing:
                    run.font._element.set("spc", str(int(spacing * 100)))  # noqa: SLF001 - character spacing (rPr)
            if align is not None:
                p.alignment = align
            if space_after is not None:
                p.space_after = Pt(space_after)
        return tb

    def box(self, s: Any, x: float, y: float, w: float, h: float, *, fill: RGBColor = PANEL, line: RGBColor | None = None,
            radius: float = 0.06, shape: Any = MSO_SHAPE.ROUNDED_RECTANGLE) -> Any:
        b = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
        if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
            b.adjustments[0] = radius
        b.fill.solid()
        b.fill.fore_color.rgb = fill
        if line is None:
            b.line.fill.background()
        else:
            b.line.color.rgb = line
            b.line.width = Pt(0.75)
        b.shadow.inherit = False
        b.text_frame.text = ""
        return b

    def dot(self, s: Any, x: float, y: float, t: str, d: float = 0.34) -> None:
        """Status glyph: a filled circle with a symbol, so status never relies on colour alone."""
        c = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
        c.fill.solid()
        c.fill.fore_color.rgb = TONE[t]
        c.line.fill.background()
        c.shadow.inherit = False
        tf = c.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = GLYPH[t]
        r.font.size = Pt(d * 34)
        r.font.bold = True
        r.font.name = FONT
        r.font.color.rgb = INK if t == "warn" else WHITE

    def stat(self, s: Any, x: float, y: float, w: float, h: float, value: str, caption: str, foot: str | None = None,
             t: str | None = None) -> None:
        self.box(s, x, y, w, h)
        if t:
            self.dot(s, x + w - 0.42, y + 0.16, t, 0.26)
        self.text(s, x + 0.2, y + 0.16, w - (0.7 if t else 0.35), 0.3, [caption], size=11, color=MUTED, bold=True)
        self.text(s, x + 0.2, y + 0.44, w - 0.35, 0.6, [value], size=26, bold=True, color=INK)
        if foot:
            self.text(s, x + 0.2, y + 1.0, w - 0.35, h - 1.08, [clip(foot, 48)], size=10.5, color=MUTED)

    def table(self, s: Any, x: float, y: float, cols: list[tuple[str, float, str]], data: list[list[Any]], *,
              size: float = 11, row_h: float = 0.34, max_rows: int | None = None) -> float:
        """cols: (header, width in inches, 'l'|'r'|'c'). A cell may be a str or {'text', 'tone', 'bold'}. Returns the bottom y."""
        data = data[:max_rows] if max_rows else data
        shp = s.shapes.add_table(len(data) + 1, len(cols), Inches(x), Inches(y), Inches(sum(c[1] for c in cols)),
                                 Inches(row_h * (len(data) + 1)))
        tbl = shp.table
        tbl.first_row = True
        tbl.horz_banding = False
        tbl.vert_banding = False
        # no theme table style: every cell is styled explicitly below
        tbl_pr = shp._element.graphic.graphicData.tbl.tblPr  # noqa: SLF001
        style = tbl_pr.find(qn("a:tableStyleId"))
        if style is not None:
            style.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"   # 'No Style, Table Grid'
        aligns = {"l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT, "c": PP_ALIGN.CENTER}
        for j, (_, cw, _) in enumerate(cols):
            tbl.columns[j].width = Inches(cw)
        for i in range(len(data) + 1):
            tbl.rows[i].height = Inches(row_h)
        for i, row in enumerate([[c[0] for c in cols], *data]):
            for j, value in enumerate(row):
                cell = tbl.cell(i, j)
                cell.margin_left = cell.margin_right = Inches(0.08)
                cell.margin_top = cell.margin_bottom = Inches(0.03)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.fill.solid()
                cell.fill.fore_color.rgb = INK if i == 0 else (WHITE if i % 2 else PANEL)
                tf = cell.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                p.alignment = aligns[cols[j][2]] if i else (PP_ALIGN.RIGHT if cols[j][2] == "r" else PP_ALIGN.LEFT)
                v = value if isinstance(value, dict) else {"text": value}
                if i and v.get("tone"):
                    r = p.add_run()
                    r.text = GLYPH[v["tone"]] + " "
                    r.font.size, r.font.bold, r.font.name = Pt(size), True, FONT
                    r.font.color.rgb = TONE[v["tone"]]
                r = p.add_run()
                r.text = "" if v.get("text") is None else str(v.get("text"))
                r.font.name = FONT
                r.font.size = Pt(size)
                r.font.bold = True if i == 0 else bool(v.get("bold"))
                r.font.color.rgb = WHITE if i == 0 else BODY
        return y + row_h * (len(data) + 1)

    def bars(self, s: Any, x: float, y: float, w: float, h: float, cats: list[str], series: list[tuple[str, list[float]]], *,
             horizontal: bool = True, colors: list[RGBColor] | None = None, point_colors: list[RGBColor] | None = None,
             fmt: str = "#,##0", legend: bool = False) -> Any:
        if not cats:
            # nothing to chart (a project with no vCenter export, say): a note instead of an empty chart
            self.text(s, x + 0.1, y + 0.1, w - 0.2, 0.4, ["No data in this project."], size=11, color=MUTED)
            return None
        cd = CategoryChartData(number_format=fmt)
        cd.categories = [clip(c, 28) for c in cats]
        for name, vals in series:
            cd.add_series(name, [float(v or 0) for v in vals])
        kind = XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED
        ch = s.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), cd).chart
        ch.font.name = FONT
        ch.font.size = Pt(11)
        ch.font.color.rgb = MUTED
        ch.has_title = False
        ch.has_legend = legend
        if legend:
            ch.legend.position = XL_LEGEND_POSITION.TOP
            ch.legend.include_in_layout = False
            ch.legend.font.size = Pt(11)
        plot = ch.plots[0]
        plot.gap_width = 45 if len(series) == 1 else 70
        if len(series) > 1:
            plot.overlap = -5
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.font.size = Pt(10.5)
        dl.font.color.rgb = BODY
        dl.number_format = fmt
        dl.number_format_is_linked = False
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        va = ch.value_axis
        va.has_major_gridlines = False
        va.visible = False
        top = max([float(v or 0) for _, vals in series for v in vals] or [1])
        va.maximum_scale = top * 1.18 if top > 0 else 1
        va.minimum_scale = 0
        ca = ch.category_axis
        ca.has_major_gridlines = False
        ca.major_tick_mark = XL_TICK_MARK.NONE
        ca.format.line.color.rgb = LINE
        ca.tick_labels.font.size = Pt(11)
        ca.tick_labels.font.color.rgb = BODY
        if horizontal:
            ca.reverse_order = True
        palette = colors or [TEAL, TEAL_SOFT, TONE["warn"]]
        for i, ser in enumerate(plot.series):
            ser.format.fill.solid()
            ser.format.fill.fore_color.rgb = palette[i % len(palette)]
            ser.invert_if_negative = False
        if point_colors and plot.series:
            for j, pt in enumerate(plot.series[0].points):
                if j < len(point_colors):
                    pt.format.fill.solid()
                    pt.format.fill.fore_color.rgb = point_colors[j]
        return ch

    def doughnut(self, s: Any, x: float, y: float, w: float, h: float, cats: list[str], values: list[float],
                 colors: list[RGBColor]) -> Any:
        cd = CategoryChartData(number_format="#,##0")
        cd.categories = cats
        cd.add_series("Hosts", [float(v or 0) for v in values])
        ch = s.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, Inches(x), Inches(y), Inches(w), Inches(h), cd).chart
        ch.font.name = FONT
        ch.font.size = Pt(11)
        ch.font.color.rgb = BODY
        ch.has_title = False
        ch.has_legend = True
        ch.legend.position = XL_LEGEND_POSITION.RIGHT
        ch.legend.include_in_layout = False
        plot = ch.plots[0]
        hole = plot._element.find(qn("c:holeSize"))  # noqa: SLF001
        if hole is not None:
            hole.set("val", "58")
        plot.has_data_labels = True
        plot.data_labels.font.size = Pt(11)
        plot.data_labels.font.bold = True
        plot.data_labels.font.color.rgb = WHITE
        plot.data_labels.number_format = "#,##0;;"         # hide zero slices' labels
        plot.data_labels.number_format_is_linked = False
        for j, pt in enumerate(plot.series[0].points):
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = colors[j % len(colors)]
        return ch

    def save(self) -> bytes:
        p = self.d["project"]
        cp = self.prs.core_properties
        cp.title = f"{p['name']} - virtual estate assessment"
        cp.author = self.d["settings"].get("report_prepared_by") or "VEAT"
        cp.subject = "Current state, VCF 9.1 readiness, findings and next steps"
        cp.keywords = "VEAT; RVTools; VCF 9.1"
        buf = io.BytesIO()
        self.prs.save(buf)
        return buf.getvalue()


# ---- facts shared by several slides ---------------------------------------------------------------------------------

def _facts(d: dict[str, Any]) -> dict[str, Any]:
    ov, s = d["overview"], d["settings"]
    t = ov["totals"]
    real = [x for x in d["readiness"]["clusters"] if not x.get("standalone") and x["cluster"] != "(standalone)"]
    rc: dict[str, int] = {}
    for x in real:
        rc[x["verdict"]] = rc.get(x["verdict"], 0) + 1
    clusters_total = len(real)
    cap = d["capacity"]
    hot = [c for c in cap["clusters"] if not c["standalone"] and (
        (c["vcpu_ratio"] or 0) >= s["cpu_ratio_warn"] or (c["mem_ratio"] or 0) >= s["mem_ratio_warn"]
        or (c["cpu_used_pct"] or 0) >= s["host_cpu_warn"] or (c["mem_used_pct"] or 0) >= s["host_mem_warn"]
        or (c["n1_cpu_pct"] or 0) >= 100 or (c["n1_mem_pct"] or 0) >= 100)]
    blockers = [r for r in d["readiness"]["rules"] if r["n"] and r["readiness"] == "blocker"]
    remediations = [r for r in d["readiness"]["rules"] if r["n"] and r["readiness"] == "remediate"]
    sev = ov["severity"]
    cv = d["converge"]
    cand = next((v for v in cv["vcenters"] if v["recommended"] == "converge"), None)
    imports = [v for v in cv["vcenters"] if v["recommended"] == "import"]
    mgmt_clusters = d["sizing"][d["models"][0]["id"]]["clusters"] if d["models"] else []
    return {
        "t": t, "rc": rc, "clusters_total": clusters_total, "hot": hot, "blockers": blockers, "remediations": remediations,
        "sev": sev, "crit_high": sev.get("critical", 0) + sev.get("high", 0), "cand": cand, "imports": imports,
        "mgmt_clusters": mgmt_clusters, "net": d["network"]["summary"], "dcs": len(d["datacenters"]),
        "reclaim": d["rightsizing"]["summary"], "release": d["readiness"]["release"]["label"],
    }


def _messages(d: dict[str, Any], f: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(tone, headline, detail) for the executive summary, most important first."""
    t, out = f["t"], []
    out.append(("low", f"{num(t['hosts'])} hosts and {num(t['vms'])} VMs in {plural(t['clusters'], 'cluster')} across "
                f"{plural(f['dcs'], 'datacenter')}",
                f"{num(t['cores'])} cores, {tib(t['memory_gib'])} of memory and {num(t['ds_capacity_tib'], 1)} TiB of storage "
                f"({num(t['ds_used_pct'], 0)}% used); vCPU:pCore {num(t['vcpu_ratio'], 2)}, vRAM:RAM {num(t['mem_ratio'], 2)}"))
    b, r = f["rc"].get("blocked", 0), f["rc"].get("remediate", 0)
    top = ", ".join(x["title"] for x in f["blockers"][:2]) or ", ".join(x["title"] for x in f["remediations"][:2])
    out.append(("crit" if b else "serious" if r else "good",
                f"{b} of {plural(f['clusters_total'], 'cluster')} blocked for {f['release']}, {r} to remediate" if b or r
                else f"No cluster is blocked for {f['release']}",
                f"Main reasons: {top}" if top else "No blocker or remediation finding"))
    c = f["cand"]
    if c:
        v = c["converge"]
        head = {"ready": f"{c['vcenter']} can be converged into a VCF 9.1 management domain",
                "review": f"{c['vcenter']} can be converged once the open checks are confirmed",
                "fix_first": f"{c['vcenter']} needs {plural(len(v['fails']), 'fix', 'fixes')} before it can be converged"}[v["verdict"]]
        detail = ("Fix first: " + ", ".join(v["fails"][:3])) if v["fails"] else f"{v['manual_open']} manual prerequisites to confirm"
        if f["imports"]:
            ready = sum(1 for i in f["imports"] if i["import"]["verdict"] == "ready")
            detail += f"; {ready} of {plural(len(f['imports']), 'other vCenter')} ready to import"
        out.append((tone(v["verdict"]), head, detail))
    sev = f["sev"]
    cats = ", ".join(r["title"] for r in d["health"]["rules"] if r["n"] and (r["critical"] or r["high"]))
    out.append(("crit" if sev.get("critical") else "serious" if sev.get("high") else "good",
                f"{num(f['crit_high'])} critical and high health findings" if f["crit_high"] else "No critical or high health finding",
                clip(f"Top: {cats}", 150) if cats else f"{num(sum(sev.values()))} findings in total"))
    hot, rec = f["hot"], f["reclaim"]
    out.append(("warn" if hot else "good",
                f"{plural(len(hot), 'cluster')} above a capacity threshold" if hot else "Every cluster within its capacity thresholds",
                f"Right-sizing {plural(rec.get('vms'), 'oversized VM')} would return {num(rec.get('reclaim_vcpu'))} vCPU and "
                f"{num(rec.get('reclaim_mem_gib'))} GiB of memory"))
    nt = f["net"]
    if nt.get("conflict") or nt.get("warning"):
        out.append(("crit" if nt.get("conflict") else "warn",
                    f"{plural(nt.get('conflict'), 'network conflict')} and {plural(nt.get('warning'), 'warning')}",
                    f"{num(nt.get('vlans_in_use'))} VLANs and {num(nt.get('subnets'))} VM subnets in use"))
    return out[:6]


def _actions(d: dict[str, Any], f: dict[str, Any]) -> list[tuple[str, str]]:
    """(action, detail) - recommended next steps, blockers first."""
    acts: list[tuple[str, str]] = []
    for r in f["blockers"][:2]:
        acts.append((f"Fix: {r['title']}", f"{plural(r['n'], 'object')} in {plural(r.get('clusters'), 'cluster')}. {r['recommendation']}"))
    c = f["cand"]
    if c:
        for chk in [x for x in c["checks"] if x["converge"] == "fail"][:2]:
            acts.append((f"Before converging {short_vc(c['vcenter'])}: {chk['label']}", chk["remediation"] or chk["detail"]))
        if c["converge"]["manual_open"]:
            acts.append((f"Confirm {plural(c['converge']['manual_open'], 'manual prerequisite')}",
                         "Enhanced Linked Mode, vLCM images, vCenter HA, DNS, NSX version and SSH: record them in VEAT."))
    if not f["mgmt_clusters"]:
        acts.append(("Choose and tag the management cluster", "Tag it in VEAT (Plan › Cluster roles) and size it for the VCF 9.1 model."))
    for r in f["remediations"][:1]:
        acts.append((f"Remediate: {r['title']}", f"{plural(r['n'], 'object')}. {r['recommendation']}"))
    hr = [r for r in d["health"]["rules"] if r["n"] and (r["critical"] or r["high"])]
    if hr:
        acts.append((f"Fix {num(f['crit_high'])} critical and high health findings", f"Start with: {', '.join(x['title'] for x in hr[:3])}."))
    if f["net"].get("conflict"):
        tops = sorted({c_["title"] for c_ in d["network"]["conflicts"] if c_["severity"] == "conflict"})
        acts.append((f"Resolve {plural(f['net']['conflict'], 'network conflict')}", ", ".join(tops[:3]) + "."))
    rec = f["reclaim"]
    if rec.get("vms"):
        acts.append(("Right-size oversized VMs", f"{plural(rec['vms'], 'VM')}: {num(rec['reclaim_vcpu'])} vCPU and {num(rec['reclaim_mem_gib'])} GiB to reclaim."))
    return acts[:8]


# ---- slides ----------------------------------------------------------------------------------------------------

def _title(c: Canvas, d: dict[str, Any]) -> None:
    p, s = d["project"], d["settings"]
    sl = c.slide("", None, dark=True, notes="Assessment of the virtual estate from RVTools exports: current state, readiness for "
                 "VMware Cloud Foundation 9.1, findings and the recommended next steps.")
    c.text(sl, LEFT, 1.55, 11, 0.4, ["VIRTUAL ESTATE ASSESSMENT"], size=13, bold=True, color=TEAL_SOFT, spacing=2)
    c.text(sl, LEFT, 2.05, 11.5, 1.6, [clip(p["name"], 70)], size=44, bold=True, color=WHITE)
    c.text(sl, LEFT, 3.55, 11.5, 0.5, [p.get("customer") or ""], size=22, color=WHITE)
    c.text(sl, LEFT, 4.15, 11.5, 0.5, [f"Current state, {d['readiness']['release']['label']} readiness and next steps"], size=16,
           color=ON_DARK_MUTED)
    src = d["sources"]
    dates = sorted({iso(x["exported_at"]) for x in src if x["exported_at"]})
    lines = [[("Date  ", {"bold": True, "color": TEAL_SOFT}), (d["generated"].strftime("%d %B %Y"), {})]]
    if s.get("report_prepared_by"):
        lines.append([("Prepared by  ", {"bold": True, "color": TEAL_SOFT}), (s["report_prepared_by"], {})])
    lines.append([("Data  ", {"bold": True, "color": TEAL_SOFT}),
                  (f"{plural(len(src), 'vCenter export')} ({', '.join(x['vcenter'] or '?' for x in src[:3])}"
                   + (" …" if len(src) > 3 else "") + ")" + (f", exported {', '.join(dates[:2])}" if dates else ""), {})])
    c.text(sl, LEFT, 5.35, 11.5, 1.2, lines, size=13, color=WHITE, space_after=4)


def _summary(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    msgs = _messages(d, f)
    sl = c.slide("Executive summary", "Overview", notes="\n".join(f"- {h}: {x}" for _, h, x in msgs))
    y, row = TOP + 0.05, (BOTTOM - TOP) / max(len(msgs), 4)
    for t, head, detail in msgs:
        c.dot(sl, LEFT, y + 0.06, t, 0.42)
        c.text(sl, LEFT + 0.65, y, W - LEFT - RIGHT - 0.7, 0.4, [clip(head, 110)], size=18, bold=True, color=INK)
        c.text(sl, LEFT + 0.65, y + 0.42, W - LEFT - RIGHT - 0.7, 0.4, [clip(detail, 165)], size=13, color=MUTED)
        y += row


def _estate(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    t = f["t"]
    sl = c.slide(f"{num(t['vms'])} VMs on {num(t['hosts'])} hosts, {num(t['vcpu_ratio'], 1)} vCPU per physical core",
                 "Current state · estate at a glance",
                 notes="Inventory and allocation from the RVTools exports. Utilisation figures are the single sample RVTools took.")
    cards = [
        (num(t["vcenters"]), "vCenters", plural(f["dcs"], "datacenter")),
        (num(t["clusters"]), "Clusters", plural(t["hosts"], "host")),
        (num(t["cores"]), "Cores", f"{num(t['sockets'])} sockets"),
        (tib(t["memory_gib"]), "Memory", f"{num(t['mem_used_pct'], 0)}% in use"),
        (num(t["vms"]), "VMs", f"{num(t['vms_on'])} powered on"),
        (f"{num(t['vcpu_ratio'], 2)}:1", "vCPU : pCore", f"vRAM:RAM {num(t['mem_ratio'], 2)}:1"),
        (f"{num(t['ds_capacity_tib'], 1)} TiB", "Storage", f"{num(t['ds_used_pct'], 0)}% used"),
        (num(t["snapshots"]), "Snapshots", f"{num(t['snapshot_gib'])} GiB"),
    ]
    cw, ch, gap = 1.82, 1.55, 0.18
    for i, (v, cap_, foot) in enumerate(cards):
        x = LEFT + (i % 4) * (cw + gap)
        y = TOP + (i // 4) * (ch + gap)
        c.stat(sl, x, y, cw, ch, v, cap_, foot)
    os_ = [r for r in d["overview"]["os_families"]][:8]
    gx = LEFT + 4 * (cw + gap) + 0.15
    c.text(sl, gx, TOP, W - RIGHT - gx, 0.3, ["VMs by guest OS family"], size=13, bold=True, color=INK)
    c.bars(sl, gx - 0.1, TOP + 0.35, W - RIGHT - gx + 0.1, 3.0, [r["name"] for r in os_], [("VMs", [r["n"] for r in os_])])
    esx = d["overview"]["esx_versions"][:6]
    y2 = TOP + 2 * (ch + gap) + 0.15
    c.text(sl, LEFT, y2, 7.6, 0.3, ["Hosts by ESXi release"], size=13, bold=True, color=INK)
    c.bars(sl, LEFT - 0.1, y2 + 0.3, 7.7, BOTTOM - y2 - 0.3, [r["name"] for r in esx], [("Hosts", [r["n"] for r in esx])],
           horizontal=False, colors=[TEAL_SOFT])
    sizes = d["overview"]["vm_sizes"]
    c.text(sl, gx, y2 - 0.05 + 0.0, W - RIGHT - gx, 0.3, ["VM sizes"], size=13, bold=True, color=INK)
    c.bars(sl, gx - 0.1, y2 + 0.3, W - RIGHT - gx + 0.1, BOTTOM - y2 - 0.3, [r["name"].split(" (")[0] for r in sizes],
           [("VMs", [r["n"] for r in sizes])], colors=[TEAL])


def _capacity(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    s, hot = d["settings"], f["hot"]
    cl = sorted([x for x in d["capacity"]["clusters"] if not x["standalone"]], key=lambda x: -(x["hosts"] or 0))[:10]
    title = (f"{plural(len(hot), 'cluster')} of {len([x for x in d['capacity']['clusters'] if not x['standalone']])} run above a capacity threshold"
             if hot else "Every cluster runs within its capacity thresholds")
    sl = c.slide(title, "Current state · capacity and headroom",
                 notes=f"Thresholds: vCPU:pCore {s['cpu_ratio_warn']}, vRAM:RAM {s['mem_ratio_warn']}, host CPU {s['host_cpu_warn']}%, "
                       f"memory {s['host_mem_warn']}%; after losing {s['ha_failures']} host(s): demand above 100% of what is left.")
    c.text(sl, LEFT, TOP, 7.9, 0.3, ["CPU and memory in use, largest clusters (%)"], size=13, bold=True, color=INK)
    c.bars(sl, LEFT - 0.1, TOP + 0.3, 8.0, BOTTOM - TOP - 0.3, [x["cluster"] for x in cl],
           [("CPU used %", [x["cpu_used_pct"] for x in cl]), ("Memory used %", [x["mem_used_pct"] for x in cl])],
           fmt="0", legend=True)
    x0, w0 = 8.75, W - RIGHT - 8.75
    rs, rec = d["rightsizing"], f["reclaim"]
    n1 = [x["cluster"] for x in d["capacity"]["clusters"] if not x["standalone"] and ((x["n1_cpu_pct"] or 0) >= 100 or (x["n1_mem_pct"] or 0) >= 100)]
    items = [
        ("crit" if n1 else "good", f"{plural(len(n1), 'cluster')} short after losing {plural(s['ha_failures'], 'host')}",
         ", ".join(n1[:4]) or "Every cluster absorbs the loss of its largest host(s)"),
        ("warn" if hot else "good", f"{plural(len(hot), 'cluster')} over a threshold", ", ".join(x["cluster"] for x in hot[:4]) or "None"),
        ("low", f"{num(rec.get('reclaim_vcpu'))} vCPU and {num(rec.get('reclaim_mem_gib'))} GiB to reclaim",
         f"Right-sizing {plural(rec.get('vms'), 'oversized VM')}"),
        ("low", f"{plural(rs['reclaim'].get('powered_off_vms'), 'powered-off VM')} ({num(rs['reclaim'].get('powered_off_gib'))} GiB)",
         f"{plural(rs['reclaim'].get('snapshots'), 'snapshot')} hold {num(rs['reclaim'].get('snapshot_gib'))} GiB"),
    ]
    y = TOP + 0.05
    for t, head, detail in items:
        c.box(sl, x0, y, w0, 1.18)
        c.dot(sl, x0 + 0.18, y + 0.2, t, 0.32)
        c.text(sl, x0 + 0.65, y + 0.16, w0 - 0.8, 0.5, [clip(head, 60)], size=14, bold=True, color=INK)
        c.text(sl, x0 + 0.65, y + 0.62, w0 - 0.8, 0.5, [clip(detail, 90)], size=11.5, color=MUTED)
        y += 1.3


def _compat(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    cp = d["compat"]
    hosts = cp["summary"]["hosts"]
    total = sum(hosts.values()) or 1
    ok = hosts.get("supported", 0)
    order = ["supported", "deprecated", "unknown", "not_supported", "discontinued"]
    sl = c.slide(f"{round(100 * ok / total)}% of hosts run CPUs supported by vSphere {cp['target']}",
                 f"Current state · compatibility with vSphere {cp['target']}",
                 notes="CPU, device driver and guest OS status come from the reference pack; 'indicative' entries need confirmation "
                       "in the Broadcom Compatibility Guide.")
    c.text(sl, LEFT, TOP, 5.6, 0.3, ["Hosts by CPU support"], size=13, bold=True, color=INK)
    c.doughnut(sl, LEFT - 0.1, TOP + 0.3, 5.8, 3.6, [label(k) for k in order], [hosts.get(k, 0) for k in order],
               [TONE[tone(k)] for k in order])
    esx = cp["esx"][:7]
    c.text(sl, 6.6, TOP, W - RIGHT - 6.6, 0.3, [f"ESXi releases and their path to {cp['target']}"], size=13, bold=True, color=INK)
    c.table(sl, 6.6, TOP + 0.4, [("ESXi", 1.6, "l"), ("Hosts", 0.8, "r"), ("Path", 3.73, "l")],
            [[x["label"], num(x["hosts"]), {"text": _path(x["path"]),
              "tone": "good" if x["path"] == "at or above target" else "low" if x["path"] == "direct upgrade" else "warn"}] for x in esx])
    sm = cp["summary"]
    guests = sm["guests"]
    bad_g = guests.get("not_supported", 0) + guests.get("terminated", 0)
    dh, vu = sm.get("device_hosts") or 0, sm.get("vms_on_unsupported") or 0
    items = [("crit" if dh else "good", f"{plural(dh, 'host')} with unsupported I/O devices" if dh else "No host with an unsupported I/O device"),
             ("crit" if vu else "good", f"{plural(vu, 'powered-on VM')} on unsupported CPUs" if vu else "No powered-on VM on an unsupported CPU"),
             ("warn" if bad_g else "good", f"{plural(bad_g, 'VM')} with an unsupported guest OS" if bad_g else "Every guest OS is supported")]
    for i, (t, sentence) in enumerate(items):
        y = 5.62 + i * 0.44
        c.dot(sl, LEFT, y, t, 0.3)
        c.text(sl, LEFT + 0.45, y - 0.02, 5.4, 0.34, [sentence], size=13, color=BODY, anchor=MSO_ANCHOR.MIDDLE)
    c.text(sl, 6.6, 5.6, W - RIGHT - 6.6, 1.2, [
        f"{num(cp['summary']['cores'].get('supported', 0))} of {num(sum(cp['summary']['cores'].values()))} cores are on supported CPUs.",
        "Unsupported or discontinued CPUs need a hardware refresh before the upgrade; deprecated CPUs still run but should be planned out."],
        size=12, color=MUTED, space_after=6)


def _path(path: str) -> str:
    """ESXi upgrade path in a few words."""
    if path == "at or above target":
        return "At or above target"
    if path == "direct upgrade":
        return "Direct upgrade"
    m = re.search(r"direct from ([^)]+)\)", path or "")
    return f"Upgrade to {m.group(1)} first" if m else clip(path, 40)


def _readiness(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    rc = f["rc"]
    b, r = rc.get("blocked", 0), rc.get("remediate", 0)
    title = (f"{b} of {plural(f['clusters_total'], 'cluster')} are blocked and {r} need remediation before {f['release']}" if b or r
             else f"Every cluster is ready for {f['release']}")
    sl = c.slide(title, f"Findings · {f['release']} readiness",
                 notes="Blocked: hardware or devices that ESX 9.1 cannot run. Remediate: upgrades or configuration changes before the move. "
                       "Review: deprecated items to plan. The manual checklist in VEAT covers what RVTools cannot show.")
    order = ["blocked", "remediate", "review", "ready"]
    c.text(sl, LEFT, TOP, 4.6, 0.3, ["Clusters by verdict"], size=13, bold=True, color=INK)
    c.bars(sl, LEFT - 0.1, TOP + 0.3, 4.8, 3.2, [label(k) for k in order], [("Clusters", [rc.get(k, 0) for k in order])],
           horizontal=False, point_colors=[TONE[tone(k)] for k in order])
    hv = {x["verdict"]: x["hosts"] for x in d["hosts_by_verdict"]}
    c.text(sl, LEFT, 5.25, 4.6, 1.5, [
        [("Hosts: ", {"bold": True, "color": INK}), (", ".join(f"{num(hv.get(k, 0))} {label(k).lower()}" for k in order), {})],
        [("Upgrade path: ", {"bold": True, "color": INK}), ("ESX 8.0 U3 first where older; then the VCF 9.1 release", {})]],
        size=12, color=MUTED, space_after=6)
    rows_ = (f["blockers"] + f["remediations"])[:9]
    c.text(sl, 5.6, TOP, W - RIGHT - 5.6, 0.3, ["Checks with findings"], size=13, bold=True, color=INK)
    c.table(sl, 5.6, TOP + 0.4, [("Check", 4.15, "l"), ("Impact", 1.25, "l"), ("Objects", 0.9, "r"), ("Clusters", 0.83, "r")],
            [[clip(x["title"], 54), {"text": label(x["readiness"]), "tone": tone(x["readiness"])}, num(x["n"]), num(x["clusters"])]
             for x in rows_] or [["No blocker or remediation finding", "", "", ""]], size=11, row_h=0.4)


def _converge(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    cv = d["converge"]
    cand = f["cand"]
    if cand:
        v = cand["converge"]
        title = {"ready": f"{cand['vcenter']} is ready to become the VCF 9.1 management domain",
                 "review": f"{cand['vcenter']} can be converged once the open checks are confirmed",
                 "fix_first": f"{cand['vcenter']} needs {plural(len(v['fails']), 'fix', 'fixes')} before it can be converged"}[v["verdict"]]
    else:
        title = "No vCenter in the project"
    sl = c.slide(title, f"Findings · VCF 9.1 import and convergence ({cv['release']['label']})",
                 notes="Converge: the VCF Installer turns an existing vCenter and all its clusters into the management domain of a new VCF "
                       "instance. Import: an existing vCenter joins an existing VCF fleet as a workload domain. Requirements from the 9.1 "
                       "TechDocs and KB 450972.")
    rows_ = []
    for v in cv["vcenters"][:6]:
        path = v["recommended"]
        vd = v[path]
        rows_.append([clip(v["vcenter"], 30), v["label"] or v["version"] or "?", label(path),
                      {"text": label(vd["verdict"]), "tone": tone(vd["verdict"])},
                      clip(", ".join(vd["fails"][:3]) or (f"{vd['manual_open']} manual checks open" if vd["manual_open"] else "–"), 72)])
    y = c.table(sl, LEFT, TOP, [("vCenter", 2.9, "l"), ("Release", 1.15, "l"), ("Path", 1.1, "l"), ("Verdict", 1.35, "l"),
                                ("Fix first", 5.63, "l")], rows_, size=11.5, row_h=0.42)
    if cand:
        room = max(3, int((6.45 - (y + 0.75)) / 0.4) - 1)
        fails = [x for x in cand["checks"] if x["converge"] in ("fail", "warn")][:room]
        y += 0.35
        c.text(sl, LEFT, y, W - LEFT - RIGHT, 0.3, [f"Convergence checks to act on for {cand['vcenter']}"], size=13, bold=True, color=INK)
        c.table(sl, LEFT, y + 0.4, [("Check", 3.3, "l"), ("Status", 1.25, "l"), ("Detail", 7.58, "l")],
                [[x["label"], {"text": label(x["converge"]), "tone": tone(x["converge"])}, clip(x["detail"], 115)] for x in fails]
                or [["Every automated check passes", "", ""]], size=11, row_h=0.4)
        m = cand.get("mgmt")
        if m:
            c.text(sl, LEFT, 6.55, W - LEFT - RIGHT, 0.3, [
                [("Management cluster: ", {"bold": True, "color": INK}),
                 (f"{m['cluster']} ({m['why']}) · {d['converge']['model']['label']} with the Supervisor control plane alongside today's VMs: "
                  f"{label(m['verdict']).lower()}", {})]], size=12, color=MUTED)


def _health(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    sev = f["sev"]
    order = ["critical", "high", "medium", "low", "info"]
    cats = {r["category"] for r in d["health"]["rules"] if r["n"]}
    sl = c.slide(f"{num(f['crit_high'])} critical and high health findings across {plural(len(cats), 'area')}",
                 "Findings · estate health",
                 notes="Health rules cover hardware, lifecycle, compute, availability, capacity, storage, network, security, VM "
                       "configuration and guest OS. Every rule states why it matters and what to do (see the CSV files).")
    c.text(sl, LEFT, TOP, 4.6, 0.3, ["Findings by severity"], size=13, bold=True, color=INK)
    c.bars(sl, LEFT - 0.1, TOP + 0.3, 4.8, 4.6, [label(k) for k in order], [("Findings", [sev.get(k, 0) for k in order])],
           horizontal=False, point_colors=[TONE[tone(k)] for k in order])
    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    top = sorted([r for r in d["health"]["rules"] if r["n"]], key=lambda r: (rank.get(r["default_severity"], 5), -r["n"]))[:10]
    c.text(sl, 5.6, TOP, W - RIGHT - 5.6, 0.3, ["Findings to address first"], size=13, bold=True, color=INK)
    c.table(sl, 5.6, TOP + 0.4, [("Finding", 3.95, "l"), ("Area", 1.35, "l"), ("Severity", 1.13, "l"), ("Objects", 0.7, "r")],
            [[clip(r["title"], 56), clip(r["category"], 16), {"text": label(r["default_severity"]), "tone": tone(r["default_severity"])},
              num(r["n"])]
             for r in top] or [["No health finding", "", "", ""]], size=11, row_h=0.4)


def _network(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    n = d["network"]
    s = n["summary"]
    sl = c.slide(f"{num(s['vlans_in_use'])} VLANs and {num(s['subnets'] + s['vmk_subnets'])} IP ranges in use; "
                 f"{plural(s['conflict'], 'conflict')} to resolve", "Findings · networking",
                 notes="VM subnets are inferred at /24 from the addresses VMware Tools reports; VMkernel subnets use their configured mask.")
    cards = [(num(s["vlans_in_use"]), "VLANs in use", f"{num(s['vlans'])} configured", None),
             (num(s["port_groups"]), "Port groups", f"{num(s['port_groups_unused'])} unused · {num(s['no_vlan'])} without VLAN", None),
             (num(s["subnets"] + s["vmk_subnets"]), "IP ranges", f"{num(s['ips'])} addresses on {num(s['vms_with_ip'])} VMs", None),
             (num(s["conflict"]), "Conflicts", f"{num(s['warning'])} warnings · {num(s['info'])} info", "crit" if s["conflict"] else "good")]
    for i, (v, cap_, foot, t) in enumerate(cards):
        c.stat(sl, LEFT, TOP + i * 1.32, 3.3, 1.2, v, cap_, foot, t)
    rank = {"conflict": 0, "warning": 1, "info": 2}
    rows_ = sorted(n["conflicts"], key=lambda x: rank[x["severity"]])[:10]
    c.text(sl, 4.2, TOP, W - RIGHT - 4.2, 0.3, ["Overlaps and conflicts"], size=13, bold=True, color=INK)
    c.table(sl, 4.2, TOP + 0.4, [("Severity", 1.25, "l"), ("Issue", 3.4, "l"), ("Object", 3.88, "l")],
            [[{"text": label(x["severity"]), "tone": tone(x["severity"])}, clip(x["title"], 44), clip(x["object"], 52)] for x in rows_]
            or [["", "No overlap or conflict found", ""]], size=11, row_h=0.4)


def _sizing(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    models = d["models"]
    first = d["sizing"][models[0]["id"]] if models else None
    mc = f["mgmt_clusters"]
    if not mc:
        title = "No cluster is tagged for management yet"
    else:
        best = []
        for m in models:
            ok = [x["cluster"] for x in d["sizing"][m["id"]]["clusters"] if x["alongside"]["verdict"] != "does_not_fit"]
            if ok:
                best.append(short_model(m["label"]))
        name = clip(mc[0]["cluster"], 24)
        if not best:
            title = f"{name} cannot host VCF 9.1 management alongside today's VMs"
        elif len(best) == len(models):
            title = f"{name} can host every VCF 9.1 sizing model alongside today's VMs"
        else:
            title = f"{name} can host up to the {best[-1]} model alongside today's VMs"
    sl = c.slide(title, "Plan · VCF 9.1 management components",
                 notes="Requirement: Broadcom's VCF 9.1 fleet sizing model totals plus the Supervisor control plane (one VM in the simple "
                       "model, three in high availability). Checks: CPU and memory after losing the largest host(s), shared storage, "
                       "hosts for clustered nodes, largest VM, VCF 9.1 readiness.")
    rows_ = []
    for m in models:
        r = d["sizing"][m["id"]]["requirement"]
        rows_.append([short_model(m["label"]), num(r["total"]["vcpu"]), num(r["total"]["ram_gb"]), num(r["total"]["disk_gb"]), num(r["total"]["vms"]),
                      num(r["spread"] + d["sizing"][m["id"]]["rules"]["ha_failures"])])
    c.text(sl, LEFT, TOP, 6, 0.3, ["Requirement per model (first instance, with Supervisor)"], size=13, bold=True, color=INK)
    yb = c.table(sl, LEFT, TOP + 0.4, [("Model", 2.2, "l"), ("vCPU", 0.85, "r"), ("Memory GB", 1.1, "r"), ("Disk GB", 1.0, "r"),
                                       ("VMs", 0.6, "r"), ("Hosts ≥", 0.8, "r")], rows_, size=11.5, row_h=0.42)
    sup = next((x for x in (first or {}).get("requirement", {}).get("extras", []) if x.get("id") == "supervisor"), None)
    notes_ = []
    if sup:
        notes_.append([("Supervisor  ", {"bold": True, "color": INK}),
                       (f"control plane included: {sup['deployment']} ({sup['node']}) in the simple model, three in high availability", {})])
    notes_ += [[("Alongside  ", {"bold": True, "color": INK}), ("the components run next to the VMs already on the cluster", {})],
               [("Dedicated  ", {"bold": True, "color": INK}), ("the cluster runs only the management components", {})],
               [("Hosts ≥  ", {"bold": True, "color": INK}), (f"hosts for the clustered nodes plus {plural(d['settings']['ha_failures'], 'host failure')}", {})]]
    c.text(sl, LEFT, yb + 0.35, 6.55, BOTTOM - yb - 0.35, notes_, size=12, color=MUTED, space_after=6)
    x0 = 7.55
    c.text(sl, x0, TOP, W - RIGHT - x0, 0.3, ["Fit on the management cluster(s)"], size=13, bold=True, color=INK)
    if not mc:
        c.box(sl, x0, TOP + 0.4, W - RIGHT - x0, 2.2)
        sug = (first or {}).get("suggested_management") or []
        c.text(sl, x0 + 0.25, TOP + 0.6, W - RIGHT - x0 - 0.5, 1.9, [
            ("Tag the management cluster in VEAT (Plan › Cluster roles) to evaluate it.", {"bold": True, "color": INK}),
            f"Suggested: {', '.join(x['cluster'] for x in sug[:3])}" if sug else "No cluster carries management appliances."],
            size=13, space_after=8)
        return
    rows2 = []
    for x in mc[:3]:
        for m in models:
            hit = next((y for y in d["sizing"][m["id"]]["clusters"] if y["cluster"] == x["cluster"] and y["source_id"] == x["source_id"]), None)
            if hit:
                rows2.append([clip(x["cluster"], 16), clip(short_model(m["label"]), 12),
                              {"text": label(hit["alongside"]["verdict"]), "tone": tone(hit["alongside"]["verdict"])},
                              {"text": label(hit["dedicated"]["verdict"]), "tone": tone(hit["dedicated"]["verdict"])}])
    c.table(sl, x0, TOP + 0.4, [("Cluster", 1.4, "l"), ("Model", 0.95, "l"), ("Alongside", 1.4, "l"), ("Dedicated", 1.43, "l")],
            rows2[:12], size=10.5, row_h=0.36)


def _vcd(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    v = d["vcd"]
    if not v or not v.get("tenants"):
        return
    t = v["totals"]
    sl = c.slide(f"{plural(t['tenants'], 'VCD tenant')} run {num(t['vms'])} VMs in {plural(t['vdcs'], 'Org VDC')}",
                 "Current state · VMware Cloud Director tenants",
                 notes="Tenants are read from the names VCD leaves in vCenter (Org VDC resource pools, organisation and vApp folders). "
                       "Allocation models are inferred from the Org VDC resource pools.")
    ten = v["tenants"][:8]
    c.text(sl, LEFT, TOP, 5.8, 0.3, ["VMs by tenant"], size=13, bold=True, color=INK)
    c.bars(sl, LEFT - 0.1, TOP + 0.3, 6.0, 4.8, [x["tenant"] for x in ten], [("VMs", [x["vms"] for x in ten])])
    c.text(sl, 6.8, TOP, W - RIGHT - 6.8, 0.3, ["Org VDCs"], size=13, bold=True, color=INK)
    c.table(sl, 6.8, TOP + 0.4, [("Org VDC", 2.3, "l"), ("Tenant", 1.6, "l"), ("Model", 1.4, "l"), ("VMs", 0.63, "r")],
            [[clip(x["vdc"], 26), clip(x["tenant"], 18), clip(x["allocation_model"].replace("Pay-As-You-Go or Flex", "PAYG / Flex"), 18),
              num(x["vms"])] for x in v["vdcs"][:11]], size=10.5, row_h=0.36)


def _cloud(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    """Cloud Director from its VEAT Collector export, then each organization's VCF Automation counterpart."""
    cd = d.get("cloud")
    if not cd or not cd.get("orgs"):
        return
    t, site, orgs = cd["totals"], (cd["sites"] or [{}])[0], cd["orgs"]
    sl = c.slide(f"{plural(t['orgs'], 'Cloud Director organization')} run {num(t['vms'])} VMs on Cloud Director {site.get('version') or '?'}",
                 "Current state · VMware Cloud Director",
                 notes="From the VEAT Collector Cloud Director export (provider account, read only). Tenant VMs are matched to the vCenter "
                       "exports by MoRef, else by their name in vCenter.")
    cards = [(num(t["orgs"]), "Organizations", f"{plural(t['vdcs'], 'Org VDC')} on {plural(t['pvdcs'], 'Provider VDC')}", None),
             (num(t["vms"]), "Tenant VMs", f"{num(t['vms_on'])} powered on · {num(t['vapps'])} vApps", None),
             (num(t["edges"]), "Edge gateways", f"{plural(t['networks'], 'Org VDC network')} · {plural(t['provider_gateways'], 'provider gateway')}", None),
             (site.get("version") or "?", "Cloud Director", f"{plural(len(cd['cells']), 'cell')} · API {site.get('api_version') or '?'}",
              "crit" if any(x["rule_id"] == "VCFA-VCD-VERSION" for x in cd["checks"]) else "good")]
    for i, (v, cap_, foot, t_) in enumerate(cards):
        c.stat(sl, LEFT, TOP + i * 1.32, 3.3, 1.2, v, cap_, foot, t_)
    c.text(sl, 4.2, TOP, W - RIGHT - 4.2, 0.3, ["Organizations"], size=13, bold=True, color=INK)
    c.table(sl, 4.2, TOP + 0.4, [("Organization", 2.3, "l"), ("Org VDCs", 0.95, "r"), ("vApps", 0.8, "r"), ("VMs", 0.8, "r"),
                                  ("Edges", 0.75, "r"), ("Networks", 1.6, "l"), ("Identity", 1.33, "l")],
            [[clip(o["name"], 26), num(o["vdcs"]), num(o["vapps"]), num(o["vms"]), num(o["edges"]),
              clip(f"{o['networks']} ({o['isolated_nets']} iso, {o['imported_nets']} imp)", 20),
              clip(", ".join("local" if x == "INTEGRATED" else x.lower() for x in o["idps"]), 16)] for o in orgs[:11]], size=10.5, row_h=0.38)

    tg = {(x["source_id"], x["org"]["name"]): x for x in d.get("cloud_targets") or []}
    blocked = sum(1 for o in orgs if o["verdict"] == "blocked")
    title = (f"{plural(len(orgs), 'organization')} map to VCF Automation"
             + (f"; {blocked} blocked today" if blocked else " with no blocker"))
    sl = c.slide(title, "Target · VCF Automation 9.1",
                 notes="Mapping as the VCF Automation Migration Tool documents it: organization to organization, Provider VDC to region, Org VDC "
                       "to region quota, vApp to vSphere Namespace, VM to VM Service VM, edge gateway to transit gateway, the Org VDC's network "
                       "boundary to an NSX VPC. The transit gateway model and the connectivity design are suggestions from the tenant's edge services.")
    prov = [x for x in cd["checks"] if x["readiness"] == "blocker"]
    y = TOP
    if prov:
        c.text(sl, LEFT, y, W - LEFT - RIGHT, 0.5, [clip(" ".join(x["detail"] for x in prov), 220)], size=12, color=TONE["crit"], bold=True)
        y += 0.55
    rows_ = []
    for o in orgs[:12]:
        v = (tg.get((o["source_id"], o["name"])) or {}).get("vcfa") or {}
        dz = v.get("design") or {}
        gaps = ", ".join(g["title"] for g in (v.get("gaps") or []) if g["id"] != "vapps")
        rows_.append([clip(o["name"], 22), {"text": label(o["verdict"]), "tone": tone(o["verdict"])},
                      f"{len(v.get('namespaces') or [])} / {len(v.get('vpcs') or [])} / {len(v.get('transit_gateways') or [])}",
                      clip(f"{dz.get('tgw', '?')}, {dz.get('provider_gateway', '?')}", 22),
                      clip(dz.get("connectivity_label") or "–", 20), clip(gaps or "–", 110)])
    c.table(sl, LEFT, y, [("Organization", 2.0, "l"), ("Migration", 1.25, "l"), ("NS / VPC / TGW", 1.35, "c"), ("Transit gateway", 1.85, "l"),
                          ("Connectivity", 1.65, "l"), ("Gaps to plan", 4.03, "l")], rows_, size=10, row_h=0.5)


def _vcfops(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    """The VCF fleet from its VCF Operations export: instances, versions against the target, certificates and passwords."""
    vo = d.get("vcfops")
    if not vo or not vo.get("instances"):
        return
    s, fl = vo["summary"], (vo["fleets"] or [{}])[0]
    target = d["settings"].get("vcf_release", "")
    expired = s["certs_expired"] + s["pw_expired"]
    title = (f"{plural(s['instances'], 'VCF instance')}: {s['components_behind']}/{plural(s['components'], 'component')} behind {target}"
             + (f", {num(expired)} credential{'s' if expired != 1 else ''} expired" if expired else ""))
    sl = c.slide(title, "Current state · VCF Operations",
                 notes="From the VEAT Collector VCF Operations export (VCF Operations 9.1 or later, read only). Versions are compared with the "
                       f"bill of materials of VCF {target} that Fleet Lifecycle lists"
                       + (" (Fleet Lifecycle gave no release list, so with the release number)" if s.get("no_release_list") else "")
                       + "; certificates and passwords use the export's warning windows. Domains are matched to the vCenter exports by name; "
                       "ESX hosts come from VCF Operations.")
    cards = [(num(s["instances"]), "VCF instances", f"{plural(s['domains_configured'], 'domain')} configured · {num(s['mgmt_domains'])} management", None),
             (f"{num(s['domains_linked'])}/{num(s['domains_configured'])}", "Domains with a vCenter export",
              f"{plural(s['clusters'] or 0, 'cluster')} · {plural(s['hosts_vc'] or 0, 'host')}" if s["domains_linked"] else
              f"{plural(s.get('clusters_ops') or 0, 'cluster')} · {plural(s.get('hosts') or s.get('esx_ops') or 0, 'ESX host')} in VCF Operations", None),
             (num(s["components_behind"]), f"Behind VCF {target}", f"of {plural(s['components'], 'component')} · VCF Operations {fl.get('version') or '?'}",
              "warn" if s["components_behind"] else "good"),
             (num(expired), "Expired certificates and passwords",
              f"{plural(s['certs_expiring'], 'certificate')} and {plural(s['pw_expiring'], 'password')} expiring", "crit" if expired else "good")]
    for i, (v, cap_, foot, t_) in enumerate(cards):
        c.stat(sl, LEFT, TOP + i * 1.32, 3.3, 1.2, v, cap_, foot, t_)
    c.text(sl, 4.2, TOP, W - RIGHT - 4.2, 0.3, ["VCF instances"], size=13, bold=True, color=INK)
    rows_ = [[clip(i["instance"], 18), clip(str(i["release"] or "?"), 10), clip(str(i["status"] or (i.get("health") or "–").title()), 10),
              f"{i['domains_configured']} / {i['domains']}", f"{i['components_behind']} / {i['components']}",
              clip("Off" if i["full_backup"] == "Off" else str(i["full_backup"] or "–"), 22)] for i in vo["instances"][:6]]
    c.table(sl, 4.2, TOP + 0.4, [("Instance", 2.0, "l"), ("Release", 1.15, "l"), ("Status", 1.25, "l"), ("Domains", 1.1, "c"),
                                  ("Behind", 1.05, "c"), ("Full backup", 2.0, "l")], rows_, size=10.5, row_h=0.38)
    top = [x for x in vo["checks"] if x["severity"] in ("critical", "high")][:6]
    if top:
        y = TOP + 0.5 + 0.38 * (len(rows_) + 1) + 0.3
        c.text(sl, 4.2, y, W - RIGHT - 4.2, 0.3, ["Needs attention"], size=13, bold=True, color=INK)
        c.text(sl, 4.2, y + 0.35, W - RIGHT - 4.2, 2.2, [clip(x["detail"], 110) for x in top], size=10.5, color=INK)


def _supervisors(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    sv = d.get("supervisors") or {}
    if not sv.get("present") or not sv.get("supervisors"):
        return
    s, sups, win = sv["summary"], sv["supervisors"], sv.get("window")
    attention = [x for x in sups if x["in_window"] is False or x["lb"] == "HAProxy"
                 or (x["config_status"] and x["config_status"] != "RUNNING") or (x["k8s_status"] and x["k8s_status"] != "READY")]
    title = (f"{plural(s['supervisors'], 'vSphere Supervisor')} run {plural(s['namespaces'], 'namespace')}"
             + (f"; {len(attention)} need{'s' if len(attention) == 1 else ''} work before the 9.1 upgrade" if attention else
                ", ready for the 9.1 upgrade"))
    sl = c.slide(title, "Current state · vSphere Supervisors and VPCs",
                 notes="From the VEAT Collector export (vCenter's vSphere Automation API). Window: the Supervisor Kubernetes versions the "
                       "target release's vCenter supports; a Supervisor outside it blocks the vCenter upgrade (KB 428824). HAProxy: deprecated "
                       "in VCF 9.0 (KB 420255).")
    cards = [(num(s["supervisors"]), "Supervisors", f"{plural(s['clusters'], 'cluster')} · Kubernetes {', '.join(s['kubernetes']) or '–'}",
              "crit" if s["unhealthy"] else "good"),
             (num(s["namespaces"]), "vSphere Namespaces", f"{num(s['namespace_errors'])} in error · {num(s['namespaces_without_limits'])} without limits",
              "warn" if s["namespace_errors"] else None),
             (num(s["services"]), "Supervisor Services", f"{num(s['services_pending'])} upgrade(s) pending", None),
             ((num(s["vpcs"]), "NSX VPCs", f"{plural(s['projects'], 'project')} · {plural(s['ip_blocks'], 'IP block')}"
               + (f", up to {num(s['ip_block_max_pct'])}% used" if s["ip_block_max_pct"] is not None else ""), None)
              if s["vpcs"] or s["ip_blocks"] else (", ".join(s["networking"]) or "–", "Networking", ", ".join(s["load_balancers"]) or "", None))]
    for i, (v, cap_, foot, t_) in enumerate(cards):
        c.stat(sl, LEFT, TOP + i * 1.32, 3.3, 1.2, v, cap_, foot, t_)
    head = f"Supervisors (vCenter {win['release']} supports Kubernetes {win['lowest']}–{win['highest']})" if win else "Supervisors"
    c.text(sl, 4.2, TOP, W - RIGHT - 4.2, 0.3, [head], size=13, bold=True, color=INK)

    def state(x: dict[str, Any]) -> dict[str, str]:
        if x["config_status"] and x["config_status"] != "RUNNING":
            return {"text": x["config_status"].capitalize(), "tone": "crit"}
        if x["k8s_status"] and x["k8s_status"] != "READY":
            return {"text": f"Kubernetes {x['k8s_status'].lower()}", "tone": "serious"}
        return {"text": "Running", "tone": "good"}
    y = c.table(sl, 4.2, TOP + 0.4, [("Supervisor", 2.2, "l"), ("Clusters", 1.65, "l"), ("Networking", 1.9, "l"), ("Kubernetes", 1.25, "l"),
                                     ("State", 1.53, "l")],
                [[clip(x["supervisor"], 26), clip(", ".join(x["clusters"]), 20),
                  clip((x["networking"] or "?") + (f" · {x['lb']}" if x["lb"] and x["lb"] != "NSX" else ""), 24),
                  {"text": supervisor_label(x), "tone": "serious" if x["in_window"] is False else "good" if x["in_window"] else "neutral"},
                  state(x)] for x in sups[:6]], size=11, row_h=0.4)
    nss = sorted(sv["namespaces"], key=lambda n: (n["config_status"] != "ERROR", not n["no_limits"], n["namespace"]))
    room = int((BOTTOM - y - 0.8) / 0.36)
    if nss and room > 0:
        c.text(sl, 4.2, y + 0.3, W - RIGHT - 4.2, 0.3, ["vSphere Namespaces"], size=13, bold=True, color=INK)
        c.table(sl, 4.2, y + 0.7, [("Namespace", 2.2, "l"), ("Supervisor", 1.65, "l"), ("Status", 1.9, "l"), ("Without limit", 2.78, "l")],
                [[clip(n["namespace"], 26), clip(n["supervisor"], 20),
                  {"text": "Error" if n["config_status"] == "ERROR" else (n["config_status"] or "?").capitalize(),
                   "tone": "crit" if n["config_status"] == "ERROR" else "good"},
                  ", ".join(n["no_limits"]) or "–"] for n in nss[:room]], size=10.5, row_h=0.36)


def supervisor_label(x: dict[str, Any]) -> str:
    k = x.get("k8s_label") or "?"
    return ".".join(k.split(".")[:2])


def _next_steps(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    acts = _actions(d, f)
    sl = c.slide("Recommended next steps", "Next steps", notes="\n".join(f"{i + 1}. {a}: {b}" for i, (a, b) in enumerate(acts)))
    n = max(len(acts), 6)
    gap = 0.1
    rh = min(0.72, (BOTTOM - TOP - (n - 1) * gap) / n)
    hw = 4.3                                   # action column
    for i, (head, detail) in enumerate(acts):
        y = TOP + i * (rh + gap)
        c.box(sl, LEFT, y, W - LEFT - RIGHT, rh, radius=0.12)
        circ = sl.shapes.add_shape(MSO_SHAPE.OVAL, Inches(LEFT + 0.18), Inches(y + (rh - 0.4) / 2), Inches(0.4), Inches(0.4))
        circ.fill.solid()
        circ.fill.fore_color.rgb = TEAL
        circ.line.fill.background()
        circ.shadow.inherit = False
        tf = circ.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = str(i + 1)
        r.font.size, r.font.bold, r.font.name = Pt(14), True, FONT
        r.font.color.rgb = WHITE
        c.text(sl, LEFT + 0.8, y + 0.05, hw, rh - 0.1, [clip(head, 84)], size=14, bold=True, color=INK, anchor=MSO_ANCHOR.MIDDLE)
        dx = LEFT + 0.8 + hw + 0.3
        c.text(sl, dx, y + 0.05, W - RIGHT - dx - 0.25, rh - 0.1, [clip(detail, 170)], size=11.5, color=MUTED, anchor=MSO_ANCHOR.MIDDLE)


def _roadmap(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    cand, cv = f["cand"], d["converge"]
    below = 0
    if cand:
        esx = next((x for x in cand["checks"] if x["id"] == "esx_version"), None)
        below = esx["count"] if esx and esx["converge"] == "fail" else 0
    blocked = f["rc"].get("blocked", 0)
    rec = f["reclaim"]
    phases = [
        ("Prepare", [f"Fix {plural(len(cand['converge']['fails']), 'convergence prerequisite')}" if cand else "Collect the remaining exports",
                     f"Upgrade {plural(below, 'host')} to ESX 8.0 U3+" if below else "ESX 8.0 U3+ everywhere",
                     "Confirm the manual checklist", "Tag the management cluster" if not f["mgmt_clusters"] else "Management cluster tagged"]),
        ("Converge", [f"{cand['vcenter']} becomes the management domain" if cand else "Choose the management vCenter",
                      f"{cv['model']['label']} model with the Supervisor", "VCF Installer deploys the missing components"]),
        ("Import", ([f"Import {plural(len(f['imports']), 'vCenter')} as workload domains"] if f["imports"] else ["Add workload domains as needed"])
         + ["All clusters of a vCenter move together", "NSX deployed or imported per vCenter"]),
        ("Upgrade", [f"{plural(blocked, 'blocked cluster')} need new hardware" if blocked else "No hardware blocker",
                                f"{plural(f['rc'].get('remediate', 0), 'cluster')} to remediate", "vLCM images, then ESX 9.1"]),
        ("Optimise", [f"Reclaim {num(rec.get('reclaim_vcpu'))} vCPU / {num(rec.get('reclaim_mem_gib'))} GiB",
                      f"Resolve {plural(f['net'].get('conflict'), 'network conflict')}", "Clean up snapshots and powered-off VMs"]),
    ]
    outcomes = ["Prerequisites cleared", "VCF 9.1 management domain running", "Workload domains in the fleet",
                "Every cluster on ESX 9.1", "Capacity returned to the fleet"]
    sl = c.slide("A five-step path from today's estate to VCF 9.1", "Next steps · roadmap",
                 notes="Indicative sequence; each step's content comes from this assessment's findings.")
    n = len(phases)
    gap = 0.22
    cw = (W - LEFT - RIGHT - gap * (n - 1)) / n
    body_top, out_h = TOP + 1.2, 0.95
    for i, (head, items) in enumerate(phases):
        x = LEFT + i * (cw + gap)
        hd = c.box(sl, x, TOP + 0.1, cw, 0.95, fill=TEAL if i < 3 else INK, radius=0.12)
        hd.text_frame.text = ""
        c.text(sl, x + 0.2, TOP + 0.22, cw - 0.4, 0.3, [f"STEP {i + 1}"], size=10.5, bold=True, color=TEAL_SOFT if i < 3 else ON_DARK_MUTED, spacing=1)
        c.text(sl, x + 0.2, TOP + 0.5, cw - 0.4, 0.45, [head], size=18, bold=True, color=WHITE)
        c.box(sl, x, body_top, cw, BOTTOM - body_top)
        c.text(sl, x + 0.2, body_top + 0.22, cw - 0.4, BOTTOM - body_top - out_h - 0.35,
               [[("–  ", {"color": TEAL, "bold": True}), (clip(it, 70), {})] for it in items], size=13, color=BODY, space_after=10)
        ln = sl.shapes.add_connector(1, Inches(x + 0.2), Inches(BOTTOM - out_h), Inches(x + cw - 0.2), Inches(BOTTOM - out_h))
        ln.line.color.rgb = TEAL_SOFT
        ln.line.width = Pt(1)
        c.text(sl, x + 0.2, BOTTOM - out_h + 0.12, cw - 0.4, 0.25, ["OUTCOME"], size=9.5, bold=True, color=TEAL, spacing=1)
        c.text(sl, x + 0.2, BOTTOM - out_h + 0.38, cw - 0.4, 0.5, [outcomes[i]], size=12.5, bold=True, color=INK)


def _appendix(c: Canvas, d: dict[str, Any], f: dict[str, Any]) -> None:
    sl = c.slide("", None, dark=True, notes="Detail tables behind the findings. The CSV files in the bundle carry every row.")
    c.text(sl, LEFT, 2.9, 11, 0.4, ["APPENDIX"], size=13, bold=True, color=TEAL_SOFT, spacing=2)
    c.text(sl, LEFT, 3.35, 11, 1, ["Detail tables"], size=40, bold=True, color=WHITE)
    c.text(sl, LEFT, 4.3, 11, 0.5, ["Clusters, import and convergence checks, VCF 9.1 checks, method and data sources"], size=16,
           color=ON_DARK_MUTED)

    # A. clusters
    cl = [x for x in d["readiness"]["clusters"]]
    cap = {(x["source_id"], x["cluster"]): x for x in d["capacity"]["clusters"]}
    rows_ = []
    cap_rows = 48                                    # four pages of 12; every cluster is in the CSV files
    rank = {"blocked": 0, "remediate": 1, "review": 2, "ready": 3}
    if len(cl) > cap_rows:
        cl = sorted(cl, key=lambda r: (rank.get(r["verdict"], 4), str(r["datacenter"]), str(r["cluster"])))[:cap_rows]
    else:
        cl = sorted(cl, key=lambda r: (str(r["datacenter"]), str(r["cluster"])))
    for x in cl:
        k = cap.get((x["source_id"], x["cluster"]), {})
        rows_.append([clip(x["cluster"], 22), clip(x["datacenter"], 14), num(x["hosts"]), num(x["cores"]), num(k.get("memory_gib")),
                      num(x["vms_on"]), num(x["vcpu_ratio"], 2), num(x["cpu_used_pct"], 0), num(x["mem_used_pct"], 0),
                      {"text": label(x["verdict"]), "tone": tone(x["verdict"])},
                      clip(", ".join(t.replace("workload_", "").capitalize() for t in x.get("tags") or []) or "–", 22)])
    total = len(d["readiness"]["clusters"])
    chunks = pages(rows_, 12 if total > len(rows_) else 13)
    for pg, chunk in enumerate(chunks):
        sl = c.slide(f"Clusters{f' ({pg + 1} of {len(chunks)})' if len(chunks) > 1 else ''}", "Appendix · clusters")
        if total > len(rows_):
            c.text(sl, LEFT, BOTTOM - 0.35, W - LEFT - RIGHT, 0.3,
                   [f"The {len(rows_)} clusters with the most serious VCF 9.1 verdicts, of {f['clusters_total']}; every cluster is in the "
                    "vcf91-readiness-clusters CSV file."],
                   size=11, color=MUTED)
        c.table(sl, LEFT, TOP, [("Cluster", 2.2, "l"), ("Datacenter", 1.45, "l"), ("Hosts", 0.7, "r"), ("Cores", 0.75, "r"),
                                ("Memory GiB", 1.1, "r"), ("VMs on", 0.85, "r"), ("vCPU:pCore", 1.05, "r"), ("CPU %", 0.7, "r"),
                                ("Mem %", 0.75, "r"), ("VCF 9.1", 1.3, "l"), ("Roles", 1.28, "l")],
                chunk, size=10.5, row_h=0.36)

    # B. convergence checks per vCenter
    for v in d["converge"]["vcenters"][:4]:
        chunks = pages(v["checks"], 10)
        for pg, chunk in enumerate(chunks):
            sl = c.slide(f"{v['vcenter']}: import and convergence checks{f' ({pg + 1} of {len(chunks)})' if len(chunks) > 1 else ''}",
                         "Appendix · import and convergence")
            c.table(sl, LEFT, TOP, [("Check", 2.9, "l"), ("Converge", 1.25, "l"), ("Import", 1.25, "l"), ("Detail", 6.73, "l")],
                    [[x["label"], {"text": label(x["converge"]), "tone": tone(x["converge"])},
                      {"text": label(x["import"]), "tone": tone(x["import"])}, clip(x["detail"], 180)]
                     for x in chunk], size=10.5, row_h=0.47)

    # C. VCF 9.1 checks with findings
    rules = [r for r in d["readiness"]["rules"] if r["n"]]
    chunks = pages(rules, 10)
    for pg, chunk in enumerate(chunks):
        sl = c.slide(f"{f['release']} checks with findings{f' ({pg + 1} of {len(chunks)})' if len(chunks) > 1 else ''}",
                     "Appendix · VCF 9.1 readiness")
        c.table(sl, LEFT, TOP, [("Check", 3.5, "l"), ("Impact", 1.3, "l"), ("Objects", 0.85, "r"), ("Clusters", 0.85, "r"),
                                ("Recommendation", 5.63, "l")],
                [[clip(r["title"], 90), {"text": label(r["readiness"]), "tone": tone(r["readiness"])}, num(r["n"]), num(r["clusters"]),
                  clip(r["recommendation"], 150)] for r in chunk] or [["No finding", "", "", "", ""]],
                size=10.5, row_h=0.47)

    # D. method and data sources
    sl = c.slide("Method and data sources", "Appendix · method")
    rel = {v["source_id"]: v for v in d["converge"]["vcenters"]}
    y = c.table(sl, LEFT, TOP, [("vCenter", 3.0, "l"), ("Release", 1.9, "l"), ("Exported with", 1.9, "l"), ("Exported", 1.6, "l"),
                                ("File", 3.73, "l")],
                [[clip(x["vcenter"], 34), _release(x, rel.get(x["id"])), tool_label(x["rvtools_version"]) or "?",
                  iso(x["exported_at"], 16) or "?", clip(x["filename"], 44)] for x in d["sources"][:6]], size=10.5, row_h=0.36)
    s = d["settings"]
    c.text(sl, LEFT, y + 0.45, W - LEFT - RIGHT, 2.5, [
        [("Tool  ", {"bold": True, "color": INK}), (f"VEAT {d['version']}, reference pack {d['refpack']}", {})],
        [("Targets  ", {"bold": True, "color": INK}), (f"vSphere {s['target_version']} for compatibility; {f['release']} for readiness, "
                                                       "import and convergence", {})],
        [("Thresholds  ", {"bold": True, "color": INK}), (f"vCPU:pCore {s['cpu_ratio_warn']}/{s['cpu_ratio_crit']}, vRAM:RAM "
                                                          f"{s['mem_ratio_warn']}/{s['mem_ratio_crit']}, host CPU {s['host_cpu_warn']}%, memory "
                                                          f"{s['host_mem_warn']}%, datastores {s['ds_used_warn']}%, N+{s['ha_failures']}", {})],
        [("Limits  ", {"bold": True, "color": INK}), ("Usage is the single sample RVTools took at export time. Entries marked "
                                                      "'indicative' in the reference pack need confirmation in the Broadcom Compatibility Guide. "
                                                      "What RVTools cannot show (ELM, vLCM images, DNS, NSX versions) is a manual checklist.", {})],
    ], size=12.5, color=MUTED, space_after=8)


def _release(src: dict[str, Any], vc: dict[str, Any] | None) -> str:
    """vCenter release as '8.0 U3g (24853646)' rather than RVTools' full product string."""
    if vc and vc.get("label"):
        return f"{vc['label']} ({vc['build']})" if vc.get("build") else str(vc["label"])
    v = str(src.get("vcenter_version") or "?")
    return clip(v.replace("VMware vCenter Server ", "").replace(" build-", " ("), 24) + (")" if " build-" in v else "")


def build(d: dict[str, Any]) -> bytes:
    c = Canvas(d)
    f = _facts(d)
    _title(c, d)
    _summary(c, d, f)
    _estate(c, d, f)
    _capacity(c, d, f)
    _compat(c, d, f)
    _vcd(c, d, f)
    _cloud(c, d, f)
    _vcfops(c, d, f)
    _supervisors(c, d, f)
    _readiness(c, d, f)
    _converge(c, d, f)
    _health(c, d, f)
    _network(c, d, f)
    _sizing(c, d, f)
    _next_steps(c, d, f)
    _roadmap(c, d, f)
    _appendix(c, d, f)
    return c.save()
