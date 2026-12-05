import { useState } from "react";
import type { RuleSummary } from "../api";
import { int } from "../format";
import { Icon } from "./icons";
import { Badge } from "./ui";

/** Expandable rule catalogue: what was checked, why it matters, what to do, and how many objects it hit. */
export function RuleList({ rules, by, onShow, showZero }: {
  rules: RuleSummary[]; by: "severity" | "readiness"; onShow: (rule: RuleSummary) => void; showZero?: boolean;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const list = showZero ? rules : rules.filter((r) => r.n > 0);
  if (!list.length) return <div className="empty">Nothing found by these checks.</div>;
  return (
    <div>
      {list.map((r) => {
        const sev = r.n === 0 ? "pass" : by === "readiness" ? r.readiness : (r.critical ? "critical" : r.high ? "high" : (r.severity ?? r.default_severity));
        return (
          <div className={`rule${r.n === 0 ? " zero" : ""}`} key={r.id}>
            <button onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}>
              <span><Badge status={sev} text={r.n === 0 ? "Passed" : undefined} /></span>
              <span><b style={{ fontWeight: 600 }}>{r.title}</b> <span className="muted">· {r.category}</span></span>
              <span className="num">{r.n > 0 ? `${int(r.n)} ${r.n === 1 ? "object" : "objects"}` : ""}</span>
              <span style={{ transform: open === r.id ? "rotate(90deg)" : undefined, display: "grid" }}><Icon name="chevron" size={14} /></span>
            </button>
            {open === r.id && (
              <div className="rule-body stack" style={{ gap: 8 }}>
                <p><b>Why it matters.</b> {r.description}</p>
                <p><b>Recommendation.</b> {r.recommendation}</p>
                <div className="row">
                  {r.n > 0 && <button className="btn sm" onClick={() => onShow(r)}>Show {int(r.n)} affected {r.n === 1 ? "object" : "objects"}</button>}
                  {r.reference && <a className="btn ghost sm" href={r.reference} target="_blank" rel="noreferrer">Reference <Icon name="external" size={13} /></a>}
                  <span className="muted mono">{r.id}</span>
                </div>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
