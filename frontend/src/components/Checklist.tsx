import { useState } from "react";
import type { ReactNode } from "react";
import { api } from "../api";
import type { Row } from "../api";
import { CsvButton } from "./Table";
import type { Col } from "./Table";
import { Badge, Banner, Spinner } from "./ui";

/** Manual prerequisites RVTools cannot see: a result and a note per item, stored with the project. */
export function Checklist({ items, pid, onSaved, csv, intro, extra }: {
  items: Row[]; pid: string; onSaved: () => Promise<void>; csv: string; intro?: ReactNode;
  extra?: { label: string; render: (i: Row) => ReactNode; csv: (i: Row) => string };
}) {
  const [saving, setSaving] = useState<string | null>(null);
  const save = async (item: Row, patch: Partial<{ status: string; note: string }>) => {
    setSaving(item.id);
    try {
      await api.put(`/projects/${pid}/checklist`, { item_id: item.id, status: patch.status ?? item.status, note: patch.note ?? item.note });
      await onSaved();
    } finally {
      setSaving(null);
    }
  };
  const done = items.filter((i) => i.status !== "open").length;
  const csvCols: Col[] = [
    { key: "area", label: "Area" }, { key: "title", label: "Prerequisite" }, { key: "impact", label: "If not met" },
    { key: "status", label: "Result", value: (i) => ({ open: "Not checked", pass: "Met", fail: "Not met", na: "Not applicable" } as Record<string, string>)[i.status] ?? i.status },
    { key: "note", label: "Note" }, { key: "why", label: "Why it matters" }, { key: "verify", label: "How to verify" },
    { key: "reference", label: "Reference" },
    ...(extra ? [{ key: "extra", label: extra.label, value: extra.csv }] : []),
  ];
  return (
    <div className="stack">
      <Banner>
        {intro ?? "RVTools cannot see these prerequisites. Record the result of each manual check here; the answers are stored with the project and included in the report."}
        {" "}{done} of {items.length} answered.
      </Banner>
      <div className="card">
        <div className="tbar no-print">
          <span style={{ flex: 1 }} />
          <span className="muted" style={{ fontSize: 12 }}>{items.length} rows</span>
          <CsvButton name={csv} cols={csvCols} rows={items} />
        </div>
        <div className="table-wrap">
          <table className="t">
            <thead><tr><th>Area</th><th>Prerequisite</th>{extra && <th>{extra.label}</th>}<th>If not met</th><th>Result</th><th>Note</th></tr></thead>
            <tbody>
              {items.map((i) => (
                <tr key={i.id}>
                  <td className="nowrap">{i.area}</td>
                  <td className="wrap"><b style={{ fontWeight: 600 }}>{i.title}</b><div className="sub">{i.why}</div>
                    <div className="muted" style={{ marginTop: 4 }}>How to verify: {i.verify}
                      {i.reference && <>{" "}<a href={i.reference} target="_blank" rel="noreferrer">Reference</a></>}</div></td>
                  {extra && <td className="nowrap">{extra.render(i)}</td>}
                  <td><Badge status={i.impact} /></td>
                  <td>
                    <div className="row" style={{ flexWrap: "nowrap" }}>
                      <select className="input" value={i.status} onChange={(e) => void save(i, { status: e.target.value })} aria-label={`Result for ${i.title}`}>
                        <option value="open">Not checked</option><option value="pass">Met</option><option value="fail">Not met</option><option value="na">Not applicable</option>
                      </select>
                      {saving === i.id ? <Spinner /> : i.status !== "open" && <Badge status={i.status} />}
                    </div>
                  </td>
                  <td><input className="input" style={{ width: 220 }} defaultValue={i.note} placeholder="Evidence, owner, ticket…"
                    onBlur={(e) => e.target.value !== i.note && void save(i, { note: e.target.value })} aria-label={`Note for ${i.title}`} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
