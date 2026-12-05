import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { api, qs } from "../api";
import type { ColumnDef, Filter, Row } from "../api";
import { cell, int } from "../format";
import { Icon } from "./icons";
import { Badge, Drawer, Empty, ErrorBox, Popover, Spinner, label, useDebounced, useStored } from "./ui";

const PAGE = 100;
const NUMERIC = new Set(["int", "num", "pct", "mib", "mhz"]);

export interface GridProps {
  pid: string;
  entity: string;
  columns: ColumnDef[];
  /** Filters that are always applied and not shown as chips. */
  fixed?: Filter[];
  /** Columns offered as multi-select value filters. */
  facets?: string[];
  track?: string;
  initialSort?: { col: string; dir: "asc" | "desc" };
  /** Preset facet selection, e.g. from a link on another page. */
  preset?: Record<string, unknown[]>;
  onRow?: (row: Row) => void;
  title?: (row: Row) => string;
  detail?: (row: Row) => ReactNode;
  /** Storage key for the column selection; defaults to the entity. */
  colsKey?: string;
  initialSearch?: string;
  /** Extra controls rendered at the start of the toolbar. */
  toolbar?: ReactNode;
}

export function renderCell(value: unknown, fmt: string): ReactNode {
  if (value === null || value === undefined || value === "") return <span className="muted">–</span>;
  if (fmt === "status" || fmt === "sev") return <Badge status={value} />;
  return cell(value, fmt);
}

function FacetFilter({ pid, entity, col, track, q, filters, selected, onChange }: {
  pid: string; entity: string; col: ColumnDef; track?: string; q: string; filters: Filter[];
  selected: unknown[]; onChange: (v: unknown[]) => void;
}) {
  return (
    <Popover
      trigger={(open, toggle) => (
        <button className="btn sm" onClick={toggle} aria-expanded={open}>
          {col.label}
          {selected.length > 0 && <b>· {selected.length}</b>}
          <Icon name="down" size={12} />
        </button>
      )}>
      {() => <FacetOptions {...{ pid, entity, col, track, q, filters, selected, onChange }} />}
    </Popover>
  );
}

function FacetOptions({ pid, entity, col, track, q, filters, selected, onChange }: Parameters<typeof FacetFilter>[0]) {
  const { data, isLoading } = useQuery({
    queryKey: ["facets", pid, entity, col.key, track, q, filters],
    queryFn: () => api.get<{ value: unknown; n: number }[]>(`/projects/${pid}/grid/${entity}/facets${qs({ col: col.key, q, filters, track })}`),
  });
  if (isLoading) return <div style={{ padding: 10 }}><Spinner /></div>;
  const has = (v: unknown) => selected.some((s) => s === v);
  return (
    <>
      {selected.length > 0 && <button className="opt muted" onClick={() => onChange([])}>Clear filter</button>}
      {(data ?? []).map((o) => (
        <label key={String(o.value)}>
          <input type="checkbox" checked={has(o.value)}
            onChange={() => onChange(has(o.value) ? selected.filter((s) => s !== o.value) : [...selected, o.value])} />
          <span className="truncate" style={{ maxWidth: 260 }}>
            {o.value === null ? <i className="muted">empty</i> : col.fmt === "bool" ? (o.value ? "Yes" : "No") : label(o.value)}
          </span>
          <span className="n">{int(o.n)}</span>
        </label>
      ))}
      {!data?.length && <div className="muted" style={{ padding: 8 }}>No values</div>}
    </>
  );
}

/** Server-driven table: search, value filters, sort, paging, column chooser and CSV export. */
export function DataGrid({ pid, entity, columns, fixed, facets = [], track, initialSort, preset, onRow, title, detail, colsKey, initialSearch, toolbar }: GridProps) {
  const [search, setSearch] = useState(initialSearch ?? "");
  const q = useDebounced(search.trim());
  const [sort, setSort] = useState(initialSort ?? null);
  const [page, setPage] = useState(0);
  const [picked, setPicked] = useState<Record<string, unknown[]>>(preset ?? {});
  const [open, setOpen] = useState<Row | null>(null);
  const defaults = useMemo(() => columns.filter((c) => c.default).map((c) => c.key), [columns]);
  const [storedKeys, setVisibleKeys] = useStored<unknown>(`veat.cols.${colsKey ?? entity}`, defaults);
  const visibleKeys = Array.isArray(storedKeys) ? (storedKeys as string[]) : defaults;
  const visible = useMemo(() => {
    const cols = columns.filter((c) => visibleKeys.includes(c.key));
    return cols.length ? cols : columns.filter((c) => c.default);
  }, [columns, visibleKeys]);

  const presetKey = JSON.stringify(preset ?? {});
  useEffect(() => {
    setPicked(preset ?? {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presetKey]);

  const filters = useMemo<Filter[]>(() => [
    ...(fixed ?? []),
    ...Object.entries(picked).filter(([, v]) => v.length).map(([col, val]) => ({ col, op: "in" as const, val })),
  ], [fixed, picked]);
  const filterKey = JSON.stringify(filters);
  useEffect(() => setPage(0), [q, filterKey, sort, entity]);

  const params = { q, filters, track, sort: sort?.col, dir: sort?.dir };
  const { data, error, isFetching } = useQuery({
    queryKey: ["grid", pid, entity, params, page],
    queryFn: () => api.get<{ total: number; rows: Row[] }>(`/projects/${pid}/grid/${entity}${qs({ ...params, offset: page * PAGE, limit: PAGE })}`),
    placeholderData: keepPreviousData,
  });

  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));
  const facetCols = facets.map((k) => columns.find((c) => c.key === k)).filter(Boolean) as ColumnDef[];
  const clickable = Boolean(onRow || detail);
  const toggleSort = (col: string) =>
    setSort((s) => (s?.col !== col ? { col, dir: "asc" } : s.dir === "asc" ? { col, dir: "desc" } : null));

  return (
    <div className="card">
      <div className="row" style={{ padding: "10px 12px", borderBottom: "1px solid var(--line)" }}>
        <div style={{ position: "relative" }}>
          <span style={{ position: "absolute", left: 9, top: 8, color: "var(--muted)" }}><Icon name="search" size={15} /></span>
          <input className="input" style={{ paddingLeft: 30, width: 240 }} placeholder="Search…" value={search}
            onChange={(e) => setSearch(e.target.value)} aria-label="Search" />
        </div>
        {toolbar}
        {facetCols.map((c) => (
          <FacetFilter key={c.key} pid={pid} entity={entity} col={c} track={track} q={q}
            filters={filters} selected={picked[c.key] ?? []} onChange={(v) => setPicked((p) => ({ ...p, [c.key]: v }))} />
        ))}
        {Object.values(picked).some((v) => v.length) && (
          <button className="btn ghost sm" onClick={() => setPicked({})}>Clear filters</button>
        )}
        <span style={{ flex: 1 }} />
        {isFetching && <Spinner />}
        <span className="muted nowrap">{int(total)} {total === 1 ? "row" : "rows"}</span>
        <Popover align="right" trigger={(o, toggle) => (
          <button className="btn sm" onClick={toggle} aria-expanded={o} title="Choose columns"><Icon name="columns" /> Columns</button>
        )}>
          {() => (
            <>
              <button className="opt muted" onClick={() => setVisibleKeys(defaults)}>Reset to default</button>
              {columns.map((c) => (
                <label key={c.key}>
                  <input type="checkbox" checked={visibleKeys.includes(c.key)}
                    onChange={() => setVisibleKeys(visibleKeys.includes(c.key) ? visibleKeys.filter((k) => k !== c.key) : [...visibleKeys, c.key])} />
                  {c.label}
                </label>
              ))}
            </>
          )}
        </Popover>
        <a className="btn sm" href={`/api/projects/${pid}/grid/${entity}/export.csv${qs(params)}`} title="Export every matching row, all columns">
          <Icon name="download" /> CSV
        </a>
      </div>

      {error ? <div style={{ padding: 14 }}><ErrorBox error={error} /></div> : (
        <div className="table-wrap" style={{ maxHeight: "calc(100vh - 250px)", minHeight: 160 }}>
          <table className="t">
            <thead>
              <tr>
                {visible.map((c) => (
                  <th key={c.key} className={`sortable${NUMERIC.has(c.fmt) ? " num" : ""}`} onClick={() => toggleSort(c.key)}
                    aria-sort={sort?.col === c.key ? (sort.dir === "asc" ? "ascending" : "descending") : undefined}>
                    {c.label}{sort?.col === c.key ? (sort.dir === "asc" ? " ↑" : " ↓") : ""}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(data?.rows ?? []).map((r, i) => (
                <tr key={i} className={clickable ? "click" : undefined}
                  onClick={clickable ? () => (onRow ? onRow(r) : setOpen(r)) : undefined}>
                  {visible.map((c) => (
                    <td key={c.key} className={NUMERIC.has(c.fmt) ? "num" : c.key === "detail" || c.key === "message" ? "wrap" : "clip"}
                      title={typeof r[c.key] === "string" && r[c.key].length > 36 ? r[c.key] : undefined}>
                      {renderCell(r[c.key], c.fmt)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {data && !data.rows.length && <Empty title="Nothing matches">Adjust the search or filters.</Empty>}
        </div>
      )}

      {pages > 1 && (
        <div className="spread" style={{ padding: "8px 12px", borderTop: "1px solid var(--line)" }}>
          <span className="muted">{int(page * PAGE + 1)}–{int(Math.min(total, (page + 1) * PAGE))} of {int(total)}</span>
          <div className="row">
            <button className="btn sm" disabled={page === 0} onClick={() => setPage(0)}>First</button>
            <button className="btn sm" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
            <span className="muted">Page {page + 1} of {int(pages)}</span>
            <button className="btn sm" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>Next</button>
          </div>
        </div>
      )}

      {open && detail && (
        <Drawer title={title?.(open) ?? String(open[columns[0].key] ?? "Details")} onClose={() => setOpen(null)}>
          {detail(open)}
        </Drawer>
      )}
    </div>
  );
}

/** All fields of one row as a key/value list. */
export function RowFields({ row, columns }: { row: Row; columns: ColumnDef[] }) {
  return (
    <div className="kv">
      {columns.filter((c) => row[c.key] !== null && row[c.key] !== undefined && row[c.key] !== "").map((c) => (
        <div key={c.key} style={{ display: "contents" }}>
          <div>{c.label}</div>
          <div>{renderCell(row[c.key], c.fmt)}</div>
        </div>
      ))}
    </div>
  );
}

export const FINDING_COLUMNS: ColumnDef[] = [
  { key: "severity", label: "Severity", fmt: "sev", default: true },
  { key: "readiness", label: "VCF 9.1 impact", fmt: "status", default: false },
  { key: "title", label: "Finding", fmt: "text", default: true },
  { key: "object", label: "Object", fmt: "text", default: true },
  { key: "object_type", label: "Type", fmt: "text", default: true },
  { key: "detail", label: "Detail", fmt: "text", default: true },
  { key: "cluster", label: "Cluster", fmt: "text", default: true },
  { key: "host", label: "Host", fmt: "text", default: false },
  { key: "datacenter", label: "Datacenter", fmt: "text", default: false },
  { key: "category", label: "Category", fmt: "text", default: true },
  { key: "rule_id", label: "Rule", fmt: "text", default: false },
  { key: "vcenter", label: "vCenter", fmt: "text", default: false },
];
