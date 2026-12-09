import { useEffect, useMemo, useRef, useState } from "react";
import type { Row } from "../api";
import { Icon } from "./icons";

/** One box of a tiered diagram. Nodes with `parents` appear only when one of their parents is shown and expanded. */
export interface GNode {
  id: string;
  col: number;
  kind: string;
  label: string;
  sub?: string;
  badges?: string[];
  tone?: string | null;
  parents?: string[];
  expandable?: boolean;
  detail?: Row;
}

export interface Graph {
  columns: string[];
  nodes: GNode[];
  links: { from: string; to: string }[];
}

const W = 214;
const GAP = 40;
const H = 70;
const VGAP = 10;
const HEAD = 34;

/** Which nodes show: everything without parents, plus children of shown, expanded parents (column by column). */
export function visibleNodes(graph: Graph, expanded: Set<string>): Set<string> {
  const vis = new Set<string>();
  for (const n of [...graph.nodes].sort((a, b) => a.col - b.col)) {
    if (!n.parents || n.parents.some((p) => vis.has(p) && expanded.has(p))) vis.add(n.id);
  }
  return vis;
}

/**
 * A left-to-right tiered diagram: one column per tier, boxes placed next to the boxes they hang from (each column is
 * ordered by its parents' positions), curved links between them. Hovering or selecting a box highlights its chain.
 */
export function TierGraph({ graph, expanded, onToggle, selected, onSelect, icons, ariaLabel }: {
  graph: Graph; expanded: Set<string>; onToggle: (id: string) => void; selected?: string | null;
  onSelect: (n: GNode) => void; icons: Record<string, string>; ariaLabel: string;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const lay = useMemo(() => {
    const vis = visibleNodes(graph, expanded);
    const links = graph.links.filter((l) => vis.has(l.from) && vis.has(l.to));
    const incoming = new Map<string, string[]>();
    const outgoing = new Map<string, string[]>();
    for (const l of links) {
      incoming.set(l.to, [...(incoming.get(l.to) ?? []), l.from]);
      outgoing.set(l.from, [...(outgoing.get(l.from) ?? []), l.to]);
    }
    const shown = graph.nodes.filter((n) => vis.has(n.id));
    const cols = [...new Set(shown.map((n) => n.col))].sort((a, b) => a - b);
    const colX = new Map(cols.map((c, i) => [c, i * (W + GAP)]));
    const pos = new Map<string, { x: number; y: number }>();
    let bottom = HEAD;
    for (const c of cols) {
      const keyed = shown.filter((n) => n.col === c).map((n, i) => {
        const ys = (incoming.get(n.id) ?? []).map((p) => pos.get(p)?.y).filter((y): y is number => y !== undefined);
        return { n, i, k: ys.length ? Math.min(...ys) : Number.POSITIVE_INFINITY };
      });
      keyed.sort((a, b) => a.k - b.k || a.i - b.i);
      let y = HEAD;
      for (const { n, k } of keyed) {
        y = Math.max(y, Number.isFinite(k) ? k : y);
        pos.set(n.id, { x: colX.get(c) ?? 0, y });
        y += H + VGAP;
      }
      bottom = Math.max(bottom, y);
    }
    return { shown, links, incoming, outgoing, cols, colX, pos, width: Math.max(W, cols.length * (W + GAP) - GAP), height: bottom };
  }, [graph, expanded]);

  // When a new tier opens (vApps, VMs), bring it into view.
  const wrap = useRef<HTMLDivElement>(null);
  const ncols = useRef(lay.cols.length);
  useEffect(() => {
    if (lay.cols.length > ncols.current && wrap.current) wrap.current.scrollTo({ left: wrap.current.scrollWidth, behavior: "smooth" });
    ncols.current = lay.cols.length;
  }, [lay.cols.length]);

  const focus = hover ?? selected ?? null;
  const chain = useMemo(() => {
    if (!focus || !lay.pos.has(focus)) return null;
    const seen = new Set<string>([focus]);
    const walk = (start: string, edges: Map<string, string[]>) => {
      const stack = [start];
      while (stack.length) {
        const id = stack.pop() as string;
        for (const nx of edges.get(id) ?? []) {
          if (!seen.has(nx)) {
            seen.add(nx);
            stack.push(nx);
          }
        }
      }
    };
    walk(focus, lay.incoming);
    walk(focus, lay.outgoing);
    return seen;
  }, [focus, lay]);

  const kidsOf = useMemo(() => {
    const m = new Map<string, number>();
    for (const n of graph.nodes) for (const p of n.parents ?? []) m.set(p, (m.get(p) ?? 0) + 1);
    return m;
  }, [graph]);
  return (
    <div className="tg-wrap" role="group" aria-label={ariaLabel} ref={wrap}>
      <div className="tg" style={{ width: lay.width, height: lay.height }}>
        {lay.cols.map((c) => (
          <div key={c} className="tg-col" style={{ left: lay.colX.get(c), width: W }}>{graph.columns[c]}</div>
        ))}
        <svg className="tg-links" width={lay.width} height={lay.height} aria-hidden="true">
          {lay.links.map((l) => {
            const a = lay.pos.get(l.from);
            const b = lay.pos.get(l.to);
            if (!a || !b) return null;
            const x1 = a.x + W;
            const y1 = a.y + H / 2;
            const x2 = b.x;
            const y2 = b.y + H / 2;
            const mx = (x1 + x2) / 2;
            const on = chain ? chain.has(l.from) && chain.has(l.to) : false;
            return <path key={`${l.from}>${l.to}`} d={`M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`}
              className={on ? "hl" : chain ? "fade" : undefined} />;
          })}
        </svg>
        {lay.shown.map((n) => {
          const p = lay.pos.get(n.id);
          if (!p) return null;
          const open = expanded.has(n.id);
          const kids = kidsOf.get(n.id) ?? 0;
          const cls = ["tg-node", `k-${n.kind}`, n.tone ? `t-${n.tone}` : "", selected === n.id ? "sel" : "",
            chain && !chain.has(n.id) ? "fade" : ""].filter(Boolean).join(" ");
          return (
            <div key={n.id} className={cls} style={{ left: p.x, top: p.y, width: W, height: H }} role="button" tabIndex={0}
              onClick={() => onSelect(n)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(n); } }}
              onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)} title={n.label}>
              <div className="tg-l">
                <Icon name={icons[n.kind] ?? "details"} />
                <b>{n.label}</b>
                {kids > 0 && (
                  <button className="tg-x" type="button" aria-expanded={open} aria-label={`${open ? "Collapse" : "Expand"} ${n.label}`}
                    onClick={(e) => { e.stopPropagation(); onToggle(n.id); }}>
                    <Icon name={open ? "minus" : "plus"} size={12} />{!open && <span>{kids}</span>}
                  </button>
                )}
              </div>
              {n.sub && <div className="tg-s">{n.sub}</div>}
              {n.badges && n.badges.length > 0 && <div className="tg-b">{n.badges.map((b) => <span key={b}>{b}</span>)}</div>}
            </div>
          );
        })}
      </div>
    </div>
  );
}
