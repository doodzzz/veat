import type { ReactNode } from "react";
import { int, pct as fmtPct } from "../format";
import { label, tone, toneColor, useTip } from "./ui";

export interface Segment {
  key: string;
  label?: string;
  value: number;
  color?: string;
}

/** Part-to-whole bar: 2px surface gaps between segments, legend always present, hover detail. */
export function StackBar({ segments, unit = "", legend = true, height = 14, onSelect }: {
  segments: Segment[]; unit?: string; legend?: boolean; height?: number; onSelect?: (key: string) => void;
}) {
  const tip = useTip();
  const shown = segments.filter((s) => s.value > 0);
  const total = shown.reduce((a, s) => a + s.value, 0);
  const color = (s: Segment) => s.color ?? toneColor(tone(s.key));
  if (!total) return <div className="muted">No data</div>;
  return (
    <div>
      <div className="stackbar" style={{ height }} role="img"
        aria-label={shown.map((s) => `${s.label ?? label(s.key)}: ${s.value}`).join(", ")}>
        {shown.map((s) => (
          <span key={s.key} style={{ flex: s.value, background: color(s), cursor: onSelect ? "pointer" : undefined }}
            onClick={onSelect ? () => onSelect(s.key) : undefined}
            {...tip(<><b>{s.label ?? label(s.key)}</b><br />{int(s.value)} {unit} · {fmtPct((100 * s.value) / total)}</>)} />
        ))}
      </div>
      {legend && (
        <div className="legend" style={{ marginTop: 10 }}>
          {segments.map((s) => (
            <span className="key" key={s.key}>
              <i className="swatch" style={{ background: color(s) }} />
              {s.label ?? label(s.key)} <b>{int(s.value)}</b>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

export interface BarItem {
  name: string;
  value: number;
  note?: ReactNode;
  color?: string;
  detail?: ReactNode;
}

/** Ranked horizontal bars for one measure; the value is labelled at the end of every row. */
export function BarList({ items, format = int, max, limit = 12 }: {
  items: BarItem[]; format?: (v: number) => string; max?: number; limit?: number;
}) {
  const tip = useTip();
  const shown = items.slice(0, limit);
  const rest = items.slice(limit);
  if (rest.length) shown.push({ name: `Other (${rest.length})`, value: rest.reduce((a, i) => a + i.value, 0), color: "var(--neutral)" });
  const top = max ?? Math.max(1, ...shown.map((i) => i.value));
  if (!shown.length) return <div className="muted">No data</div>;
  return (
    <div className="barlist">
      {shown.map((i) => (
        <div key={i.name} style={{ display: "contents" }} {...tip(<><b>{i.name}</b><br />{format(i.value)}{i.detail && <><br />{i.detail}</>}</>)}>
          <div className="name" title={i.name}>{i.name}{i.note && <> {i.note}</>}</div>
          <div className="track"><div className="fill" style={{ width: `${(100 * i.value) / top}%`, background: i.color }} /></div>
          <div className="val">{format(i.value)}</div>
        </div>
      ))}
    </div>
  );
}

/** Utilisation meter whose fill carries severity against the given thresholds. */
export function Meter({ value, max = 100, warn, crit, text }: {
  value: number | null | undefined; max?: number; warn?: number; crit?: number; text?: string;
}) {
  if (value === null || value === undefined) return <span className="muted">–</span>;
  const level = crit !== undefined && value >= crit ? "crit" : warn !== undefined && value >= warn ? "warn" : "";
  return (
    <div className="meter" title={level === "crit" ? "Above the critical threshold" : level === "warn" ? "Above the warning threshold" : undefined}>
      <div className="track"><div className={`fill ${level}`} style={{ width: `${Math.max(0, Math.min(100, (100 * value) / max))}%` }} /></div>
      <span className="val">{text ?? fmtPct(value)}{level === "crit" ? " ▲" : ""}</span>
    </div>
  );
}

export const SEVERITIES = ["critical", "high", "medium", "low", "info"] as const;
export const VERDICTS = ["blocked", "remediate", "review", "ready"] as const;
export const CPU_STATUSES = ["discontinued", "not_supported", "deprecated", "unknown", "supported"] as const;

export const segmentsOf = (counts: Record<string, number> | undefined, order: readonly string[]): Segment[] =>
  order.map((k) => ({ key: k, value: counts?.[k] ?? 0 }));
