import { useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useParams } from "react-router-dom";
import type { Project, Row } from "../api";
import { int } from "../format";
import { Icon } from "./icons";

/** One column of a client-side table. `value` is the raw value used for sorting, searching and CSV export. */
export interface Col<T = Row> {
  key: string;
  label: string;
  num?: boolean;
  render?: (r: T) => ReactNode;
  value?: (r: T) => unknown;
  /** CSV cell (defaults to `value`); `false` leaves the column out of the export. */
  csv?: ((r: T) => unknown) | false;
  className?: string | ((r: T) => string | undefined);
  thClass?: string;
  title?: (r: T) => string | undefined;
  sort?: boolean;
  /** Exported (and searched) but not shown. */
  hidden?: boolean;
}

const raw = <T,>(c: Col<T>, r: T): unknown => (c.value ? c.value(r) : (r as Row)[c.key]);

function compare(a: unknown, b: unknown): number {
  const na = a === null || a === undefined || a === "";
  const nb = b === null || b === undefined || b === "";
  if (na || nb) return na === nb ? 0 : na ? 1 : -1;
  if (typeof a === "number" && typeof b === "number") return a - b;
  if (typeof a === "boolean" && typeof b === "boolean") return Number(a) - Number(b);
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
}

// ---- CSV ----------------------------------------------------------------------------------------------------

function csvCell(v: unknown): string {
  if (v === null || v === undefined) return "";
  let s: string;
  if (typeof v === "boolean") s = v ? "Yes" : "No";
  else if (typeof v === "number") s = Number.isFinite(v) ? String(v) : "";
  else if (Array.isArray(v)) s = v.map((x) => (x === null || x === undefined ? "" : String(x))).join("; ");
  else if (typeof v === "object") s = JSON.stringify(v);
  else s = String(v);
  // spreadsheet formula injection: text that starts like a formula is written as text
  if (typeof v !== "number" && /^[=+\-@\t\r]/.test(s)) s = `'${s}`;
  return /[",\r\n]/.test(s) || s !== s.trim() ? `"${s.replace(/"/g, '""')}"` : s;
}

export function toCsv<T>(cols: Col<T>[], rows: T[]): string {
  const out = cols.filter((c) => c.csv !== false);
  const lines = [out.map((c) => csvCell(c.label)).join(",")];
  for (const r of rows) lines.push(out.map((c) => csvCell(c.csv ? c.csv(r) : raw(c, r))).join(","));
  return lines.join("\r\n");
}

export function downloadText(filename: string, text: string, type = "text/csv;charset=utf-8") {
  const url = URL.createObjectURL(new Blob(["﻿", text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "veat";

/** File name prefix: the open project's name (or "veat" outside a project) and today's date. */
export function useCsvName() {
  const { pid } = useParams();
  const qc = useQueryClient();
  return (name: string) => {
    const project = pid ? qc.getQueryData<Project>(["project", pid]) : undefined;
    return `${slug(project?.name ?? "veat")}-${slug(name)}-${new Date().toISOString().slice(0, 10)}.csv`;
  };
}

export function CsvButton<T>({ name, cols, rows, label = "CSV" }: { name: string; cols: Col<T>[]; rows: T[]; label?: string }) {
  const file = useCsvName();
  return (
    <button className="btn sm" onClick={() => downloadText(file(name), toCsv(cols, rows))} disabled={!rows.length}
      title={`Download these ${int(rows.length)} rows as CSV`}>
      <Icon name="download" /> {label}
    </button>
  );
}

// ---- table --------------------------------------------------------------------------------------------------

/**
 * Client-side table: sortable headers, optional quick search and a CSV export of exactly the rows shown
 * (after search and sort), with raw values rather than formatted text.
 */
export function DataTable<T = Row>({ rows, cols, csv, rowKey, search, maxHeight, empty = "Nothing to show.", initialSort,
  onRow, isSelected, toolbar, rowClass }: {
  rows: T[];
  cols: Col<T>[];
  /** Base name of the CSV file; omit to hide the export (only for tables that are not data views). */
  csv?: string;
  rowKey: (r: T, i: number) => string;
  search?: boolean;
  maxHeight?: number | string;
  empty?: ReactNode;
  initialSort?: { key: string; dir: "asc" | "desc" };
  onRow?: (r: T) => void;
  isSelected?: (r: T) => boolean;
  toolbar?: ReactNode;
  rowClass?: (r: T) => string | undefined;
}) {
  const [q, setQ] = useState("");
  const [sort, setSort] = useState(initialSort ?? null);
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    let out = needle
      ? rows.filter((r) => cols.some((c) => {
          const v = raw(c, r);
          return v !== null && v !== undefined && String(Array.isArray(v) ? v.join(" ") : v).toLowerCase().includes(needle);
        }))
      : rows;
    const col = sort && cols.find((c) => c.key === sort.key);
    if (col) {
      const dir = sort!.dir === "asc" ? 1 : -1;
      out = [...out].sort((a, b) => {
        const va = raw(col, a), vb = raw(col, b);
        const blank = (v: unknown) => v === null || v === undefined || v === "";
        if (blank(va) || blank(vb)) return compare(va, vb);   // blanks last in both directions
        return dir * compare(va, vb);
      });
    }
    return out;
  }, [rows, cols, q, sort]);

  const visible = cols.filter((c) => !c.hidden);
  const toggle = (key: string) =>
    setSort((s) => (s?.key !== key ? { key, dir: "asc" } : s.dir === "asc" ? { key, dir: "desc" } : null));
  const hasBar = Boolean(csv || search || toolbar);

  return (
    <>
      {hasBar && (
        <div className="tbar no-print">
          {search && (
            <div style={{ position: "relative" }}>
              <span style={{ position: "absolute", left: 9, top: 7, color: "var(--muted)" }}><Icon name="search" size={14} /></span>
              <input className="input sm" style={{ paddingLeft: 28, width: 200 }} placeholder="Search…" value={q}
                onChange={(e) => setQ(e.target.value)} aria-label="Search this table" />
            </div>
          )}
          {toolbar}
          <span style={{ flex: 1 }} />
          <span className="muted nowrap" style={{ fontSize: 12 }}>
            {shown.length === rows.length ? `${int(rows.length)} ${rows.length === 1 ? "row" : "rows"}` : `${int(shown.length)} of ${int(rows.length)}`}
          </span>
          {csv && <CsvButton name={csv} cols={cols} rows={shown} />}
        </div>
      )}
      <div className="table-wrap" style={maxHeight ? { maxHeight } : undefined}>
        <table className="t">
          <thead>
            <tr>
              {visible.map((c) => {
                const sortable = c.sort !== false;
                const active = sort?.key === c.key;
                return (
                  <th key={c.key} className={[c.num ? "num" : "", sortable ? "sortable" : "", c.thClass ?? ""].join(" ").trim() || undefined}
                    onClick={sortable ? () => toggle(c.key) : undefined}
                    aria-sort={active ? (sort!.dir === "asc" ? "ascending" : "descending") : undefined}>
                    {c.label}{active ? (sort!.dir === "asc" ? " ↑" : " ↓") : ""}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {shown.map((r, i) => (
              <tr key={rowKey(r, i)} onClick={onRow ? () => onRow(r) : undefined}
                className={[onRow ? "click" : "", isSelected?.(r) ? "selected" : "", rowClass?.(r) ?? ""].join(" ").trim() || undefined}>
                {visible.map((c, ci) => {
                  // the leading (name) column never wraps unless the column says otherwise
                  const cls = (typeof c.className === "function" ? c.className(r) : c.className) ?? (ci === 0 ? "nowrap" : undefined);
                  const v = raw(c, r);
                  return (
                    <td key={c.key} className={[c.num ? "num" : "", cls ?? ""].join(" ").trim() || undefined} title={c.title?.(r)}>
                      {c.render ? c.render(r) : v === null || v === undefined || v === "" ? <span className="muted">–</span> : String(v)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        {!shown.length && <div className="empty" style={{ padding: 24 }}>{rows.length ? "Nothing matches the search." : empty}</div>}
      </div>
    </>
  );
}
