import { useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { Filter, RuleSummary } from "../api";
import { SEVERITIES, StackBar, segmentsOf } from "../components/charts";
import { DataGrid, FINDING_COLUMNS, RowFields } from "../components/DataGrid";
import { NeedsData } from "../components/Layout";
import { RuleList } from "../components/RuleList";
import { Card, ErrorBox, Loading, PageHead, Tabs } from "../components/ui";
import { int } from "../format";
import { usePid, useView } from "../hooks";

interface Summary {
  rules: RuleSummary[];
  severity: Record<string, number>;
  categories: Record<string, number>;
}

/** Findings grid with an optional single-rule filter shown as a removable chip. */
export function FindingsGrid({ pid, track, rule, onClearRule, preset, initialSearch, facets, colsKey, columns = FINDING_COLUMNS, sort = "severity_rank" }: {
  pid: string; track?: string; rule: RuleSummary | { id: string; title: string } | null; onClearRule: () => void;
  preset?: Record<string, unknown[]>; initialSearch?: string; facets?: string[]; colsKey?: string; columns?: typeof FINDING_COLUMNS; sort?: string;
}) {
  const fixed = useMemo<Filter[]>(() => (rule ? [{ col: "rule_id", op: "eq", val: rule.id }] : []), [rule]);
  return (
    <DataGrid pid={pid} entity="findings" track={track} columns={columns} fixed={fixed} preset={preset} initialSearch={initialSearch}
      facets={facets ?? ["severity", "category", "object_type", "cluster"]} colsKey={colsKey ?? `findings.${track ?? "all"}`}
      initialSort={{ col: sort, dir: "asc" }} title={(r) => r.title}
      toolbar={rule && (
        <span className="chip"><b>Check:</b> <span className="truncate" style={{ maxWidth: 280 }}>{rule.title}</span>
          <button onClick={onClearRule} aria-label="Remove check filter">✕</button></span>
      )}
      detail={(r) => <RowFields row={r} columns={columns} />} />
  );
}

function FindingsBody() {
  const pid = usePid();
  const [params, setParams] = useSearchParams();
  const { data, error, isLoading } = useView<Summary>("findings/summary?track=health");
  const [tab, setTab] = useState<"objects" | "checks">(params.get("rule") || params.get("cluster") || params.get("q") ? "objects" : "checks");
  const gridRef = useRef<HTMLDivElement>(null);
  if (isLoading) return <Loading />;
  if (error || !data) return <div className="page"><ErrorBox error={error} /></div>;
  const ruleId = params.get("rule");
  const known = data.rules.find((r) => r.id === ruleId);
  const rule = ruleId ? (known ?? { id: ruleId, title: ruleId }) : null;
  // A link may point at a check from another track (compatibility, VCF): then show it unfiltered by track.
  const track = ruleId && !known ? undefined : "health";
  const cluster = params.get("cluster");
  const total = Object.values(data.severity).reduce((a, b) => a + b, 0);
  const setRule = (id: string | null) => {
    const next = new URLSearchParams(params);
    if (id) next.set("rule", id);
    else next.delete("rule");
    setParams(next, { replace: true });
  };
  return (
    <div className="page">
      <PageHead title="Health findings"
        sub="Configuration, capacity, lifecycle and hygiene checks across the estate. Thresholds come from the project settings." />
      <div className="stack">
        <div className="grid g2">
          <Card title="By severity" hint={`${int(total)} findings from ${data.rules.filter((r) => r.n > 0).length} of ${data.rules.length} checks`}>
            <StackBar segments={segmentsOf(data.severity, SEVERITIES)} unit="findings" />
          </Card>
          <Card title="By area">
            <div className="row">
              {Object.entries(data.categories).map(([k, v]) => <span className="chip" key={k}>{k} <b>{int(v)}</b></span>)}
            </div>
          </Card>
        </div>
        <div ref={gridRef}>
          <Tabs value={tab} onChange={setTab} tabs={[
            { key: "checks", label: "Checks", count: data.rules.filter((r) => r.n > 0).length },
            { key: "objects", label: "Affected objects", count: total }]} />
          {tab === "checks" ? (
            <div className="card">
              <RuleList rules={data.rules} by="severity" showZero onShow={(r) => { setRule(r.id); setTab("objects"); }} />
            </div>
          ) : (
            <FindingsGrid key={`${ruleId}-${cluster}`} pid={pid} track={track} rule={rule} onClearRule={() => setRule(null)}
              preset={cluster ? { cluster: [cluster] } : undefined} initialSearch={params.get("q") ?? undefined} />
          )}
        </div>
      </div>
    </div>
  );
}

export default function Findings() {
  return <NeedsData><FindingsBody /></NeedsData>;
}
