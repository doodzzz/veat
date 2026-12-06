import { Fragment, useState } from "react";
import { ApiError, api } from "../api";
import type { Row, RuleSummary } from "../api";
import { SEVERITIES, StackBar, VERDICTS, segmentsOf } from "../components/charts";
import { Icon } from "../components/icons";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import { Badge, Banner, Card, ErrorBox, Loading, PageHead, Spinner, Tile } from "../components/ui";
import { date, gib, int, pct, ratio, tib } from "../format";
import { usePid, useProject, useRefreshProject, useView } from "../hooks";

/** Download a generated file, keeping the server's file name and showing errors in the page instead of navigating away. */
async function fetchFile(url: string): Promise<void> {
  const res = await fetch(url, { credentials: "same-origin" });
  if (!res.ok) {
    let message = res.statusText;
    try {
      message = (await res.json()).detail ?? message;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, String(message));
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? url.split("/").pop() ?? "download";
  const href = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 10_000);
}

const BUNDLE_PARTS: [string, string][] = [
  ["Executive presentation (.pptx)", "Current state, findings and next steps on about a dozen slides, with an appendix of detail tables. Native charts and tables, editable in PowerPoint."],
  ["Excel workbook (.xlsx)", "Every analysis on its own formatted sheet."],
  ["CSV files, one per area", "Health findings, VCF 9.1 readiness, import and convergence, hardware and guest OS compatibility, capacity, right-sizing, licensing, cluster roles, management sizing, networking, VCD tenants (when enabled), Supervisors, vSphere Namespaces and NSX VPCs (VEAT Collector exports) and the host and VM inventory."],
  ["README.txt", "Index of every file, the data sources, the targets and how to read the figures."],
];

function ReportBody() {
  const pid = usePid();
  const { data: project } = useProject();
  const refresh = useRefreshProject();
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const get = async (what: string) => {
    setBusy(what);
    setFailed(null);
    try {
      await fetchFile(`/api/projects/${pid}/${what}`);
    } catch (e) {
      setFailed(e);
    } finally {
      setBusy(null);
    }
  };
  const savePreparedBy = async (value: string) => {
    setFailed(null);
    try {
      await api.patch(`/projects/${pid}`, { settings: { report_prepared_by: value.trim() } });
      await refresh();
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (e) {
      setFailed(e);
    }
  };
  const ov = useView<Row>("overview");
  const rd = useView<{ release: Row; clusters: Row[]; rules: RuleSummary[]; checklist: Row[] }>("readiness");
  if (ov.isLoading || rd.isLoading) return <Loading />;
  if (!ov.data || !rd.data || !project) return <div className="page"><ErrorBox error={ov.error ?? rd.error} /></div>;
  const t = ov.data.totals as Row;
  const blockers = rd.data.rules.filter((r) => r.n > 0 && r.readiness === "blocker");
  const remediate = rd.data.rules.filter((r) => r.n > 0 && r.readiness === "remediate");
  return (
    <div className="page">
      <PageHead title="Assessment report"
        sub="Export the reporting bundle for hand-over, download the presentation or workbook on their own, or print this page as a summary (use the browser’s Save as PDF).">
        <button className="btn primary" onClick={() => void get("report-bundle.zip")} disabled={busy !== null}>
          {busy === "report-bundle.zip" ? <Spinner /> : <Icon name="download" />} Reporting bundle (.zip)</button>
        <button className="btn" onClick={() => void get("report-deck.pptx")} disabled={busy !== null}>
          {busy === "report-deck.pptx" ? <Spinner /> : <Icon name="download" />} Presentation (.pptx)</button>
        <button className="btn" onClick={() => void get("report.xlsx")} disabled={busy !== null}>
          {busy === "report.xlsx" ? <Spinner /> : <Icon name="download" />} Excel workbook</button>
        <button className="btn" onClick={() => window.print()}><Icon name="print" /> Print summary</button>
      </PageHead>

      <div className="stack">
        {failed !== null && <ErrorBox error={failed} />}
        <Card title="Reporting bundle" hint="One ZIP for hand-over: generated from the current analysis, the recorded manual checks and the project settings" >
          <div className="grid g2" style={{ gap: 18, alignItems: "start" }}>
            <dl className="facts">
              {BUNDLE_PARTS.map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>)}
            </dl>
            <div className="stack" style={{ gap: 10 }}>
              <label className="field">
                <span>Prepared by</span>
                <input className="input" maxLength={120} defaultValue={project.settings.report_prepared_by ?? ""} placeholder="Your name, team or company"
                  onBlur={(e) => e.target.value.trim() !== (project.settings.report_prepared_by ?? "") && void savePreparedBy(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />
                <span className="help">{saved ? "Saved." : "Shown on the title slide and in the README. Also under Settings."}</span>
              </label>
              <div className="sub">
                Customer: <b style={{ fontWeight: 600 }}>{project.customer || "not set"}</b> (from the project details). The presentation uses a neutral design with the
                project and customer names; it has no logo.
              </div>
              <Banner>Tag the management cluster (Plan › Cluster roles) and record the manual checks before exporting: the sizing, convergence and next-step slides use them.</Banner>
            </div>
          </div>
        </Card>
        <div className="card" style={{ padding: "18px 20px" }}>
          <h1 style={{ fontSize: 24 }}>{project.name}</h1>
          <p className="sub">{project.customer && `${project.customer} · `}Virtual estate assessment · generated {date(Date.now() / 1000)} ·
            target vSphere {project.settings.target_version} · {rd.data.release.label} · reference data {project.stats.refpack}</p>
          {project.description && <p style={{ marginTop: 8 }}>{project.description}</p>}
        </div>
        <div className="grid gauto">
          <Tile label="vCenter Servers" value={int(t.vcenters)} foot={`${int(t.clusters)} clusters`} />
          <Tile label="Hosts" value={int(t.hosts)} foot={`${int(t.cores)} cores · ${gib(t.memory_gib)}`} />
          <Tile label="Virtual machines" value={int(t.vms)} foot={`${int(t.vms_on)} powered on`} />
          <Tile label="vCPU : pCore" value={ratio(t.vcpu_ratio)} foot={`vRAM : RAM ${ratio(t.mem_ratio)}`} />
          <Tile label="Storage" value={tib(t.ds_capacity_tib)} foot={`${pct(t.ds_used_pct)} used`} />
        </div>
        <div className="grid g2">
          <Card title="VCF 9.1 readiness" hint="Clusters by verdict">
            <StackBar segments={segmentsOf(ov.data.readiness.clusters, VERDICTS)} unit="clusters" />
          </Card>
          <Card title="Health findings" hint="By severity">
            <StackBar segments={segmentsOf(ov.data.severity, SEVERITIES)} unit="findings" />
          </Card>
        </div>
        <Card title="Cluster verdicts" flush>
          <DataTable rows={rd.data.clusters} rowKey={(c) => `${c.source_id}/${c.cluster}`} csv="report-cluster-verdicts" cols={[
            { key: "cluster", label: "Cluster", render: (c) => <><b>{c.cluster}</b><div className="muted" style={{ fontSize: 12 }}>{c.datacenter}</div></> },
            { key: "datacenter", label: "Datacenter", hidden: true },
            { key: "verdict", label: "Verdict", render: (c) => <Badge status={c.verdict} /> },
            { key: "hosts", label: "Hosts", num: true, render: (c) => int(c.hosts) },
            { key: "vms_on", label: "VMs on", num: true, render: (c) => int(c.vms_on) },
            { key: "esx_versions", label: "ESXi", className: "nowrap" }, { key: "cpu_families", label: "CPU" },
            { key: "reasons", label: "Main reasons", className: "wrap sub",
              value: (c) => [...(c.blocker_titles ?? []), ...(c.remediate_titles ?? [])].slice(0, 5).join(" · ") || null },
          ]} />
        </Card>
        {[["Blockers", blockers], ["Required remediation", remediate]].map(([title, list]) => (
          <Card key={title as string} title={title as string} hint={`${(list as RuleSummary[]).length} checks with findings`} flush>
            <DataTable rows={list as RuleSummary[]} rowKey={(r) => r.id} csv={`report-${title}`} empty="None." cols={[
              { key: "title", label: "Check", render: (r) => <b style={{ fontWeight: 600 }}>{r.title}</b> },
              { key: "n", label: "Objects", num: true, render: (r) => int(r.n) },
              { key: "description", label: "Why it matters", className: "wrap sub" },
              { key: "recommendation", label: "Recommendation", className: "wrap sub" },
              { key: "id", label: "Rule", hidden: true },
            ]} />
          </Card>
        ))}
        <Card title="Top health risks" flush>
          <DataTable rows={ov.data.top_rules as Row[]} rowKey={(r) => r.rule_id} csv="report-top-health-risks" cols={[
            { key: "severity", label: "Severity", value: (r) => r.severity_rank, csv: (r) => r.severity, render: (r) => <Badge status={r.severity} /> },
            { key: "title", label: "Finding" }, { key: "category", label: "Area" },
            { key: "n", label: "Objects", num: true, render: (r) => int(r.n) },
          ]} />
        </Card>
        <Card title="Manual prerequisites" hint="Recorded on the VCF 9.1 readiness page" flush>
          <DataTable rows={rd.data.checklist} rowKey={(c) => c.id} csv="report-manual-prerequisites" cols={[
            { key: "area", label: "Area" }, { key: "title", label: "Prerequisite", className: "wrap" },
            { key: "status", label: "Result", render: (c) => <Badge status={c.status} text={c.status === "open" ? "Not checked" : undefined} /> },
            { key: "note", label: "Note", className: "wrap sub" },
          ]} />
        </Card>
        <p className="muted" style={{ fontSize: 12.5 }}>
          Scope: analysis of RVTools exports only. Utilisation is one sample at export time. Compatibility entries marked indicative must be confirmed in the
          Broadcom Compatibility Guide. Server firmware, boot devices, vLCM mode, NSX and vCenter topology are covered by the manual prerequisites.
        </p>
      </div>
    </div>
  );
}

export default function Report() {
  return <NeedsData><ReportBody /></NeedsData>;
}
