import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { Row, RuleSummary } from "../api";
import { StackBar, VERDICTS, segmentsOf } from "../components/charts";
import { FINDING_COLUMNS } from "../components/DataGrid";
import { NeedsData } from "../components/Layout";
import { RuleList } from "../components/RuleList";
import { Checklist } from "../components/Checklist";
import { DataTable } from "../components/Table";
import { Badge, Banner, Card, ErrorBox, Loading, PageHead, Segmented, Spinner, Tabs, Tile, label } from "../components/ui";
import { int, speed } from "../format";
import { usePid, useRefreshProject, useView } from "../hooks";
import { FindingsGrid } from "./Findings";

type Tab = "clusters" | "checks" | "objects" | "checklist";

interface ReadinessData {
  release: { id: string; label: string; ga: string };
  releases: { id: string; label: string; ga: string }[];
  requirements: Row;
  clusters: Row[];
  hosts: Record<string, Row>;
  vms_by_cluster_verdict: Record<string, number>;
  rules: RuleSummary[];
  checklist: Row[];
}

const VCF_COLUMNS = FINDING_COLUMNS.map((c) => (c.key === "readiness" ? { ...c, default: true } : c.key === "severity" || c.key === "category" ? { ...c, default: false } : c));

function ReadinessBody() {
  const pid = usePid();
  const refresh = useRefreshProject();
  const { data, error, isLoading } = useView<ReadinessData>("readiness");
  const [tab, setTab] = useState<Tab>("clusters");
  const [rule, setRule] = useState<RuleSummary | null>(null);
  const [switching, setSwitching] = useState(false);
  if (isLoading) return <Loading />;
  if (error || !data) return <div className="page"><ErrorBox error={error} /></div>;
  // standalone hosts are listed as a pseudo-cluster in the table but are not counted as a cluster
  const real = data.clusters.filter((c) => !c.standalone);
  const counts = Object.fromEntries(VERDICTS.map((v) => [v, real.filter((c) => c.verdict === v).length]));
  const hostCounts = Object.fromEntries(VERDICTS.map((v) => [v, data.hosts[v]?.hosts ?? 0]));
  const hostTotal = Object.values(hostCounts).reduce((a, b) => a + b, 0);
  const carry = (data.hosts.ready?.hosts ?? 0) + (data.hosts.review?.hosts ?? 0) + (data.hosts.remediate?.hosts ?? 0);
  const failed = data.checklist.filter((c) => c.status === "fail").length;
  const hits = data.rules.filter((r) => r.n > 0);
  const req = data.requirements;
  const setRelease = async (id: string) => {
    setSwitching(true);
    try {
      await api.patch(`/projects/${pid}`, { settings: { vcf_release: id } });
      await refresh();
    } finally {
      setSwitching(false);
    }
  };

  return (
    <div className="page">
      <PageHead title="VCF 9.1 readiness"
        sub="What stops each cluster from being upgraded, converged or imported into VMware Cloud Foundation 9.1, what must be remediated first, and what to review.">
        {switching && <Spinner />}
        <Segmented label="VCF target release" value={data.release.id} onChange={(v) => void setRelease(v)}
          options={data.releases.map((r) => ({ key: r.id, label: `${r.label} · ${r.ga}` }))} />
      </PageHead>
      <div className="stack">
        <div className="grid g4">
          <Tile label="Clusters blocked" value={int(counts.blocked)} foot={`of ${int(real.length)} · need hardware or network change`} />
          <Tile label="Clusters needing remediation" value={int(counts.remediate)} foot="Fixable in place before the upgrade" />
          <Tile label="Hosts that can be carried to 9.1" value={int(carry)} foot={`${int(data.hosts.blocked?.hosts ?? 0)} of ${int(hostTotal)} must be replaced or re-cabled`} />
          <Tile label="Powered-on VMs on blocked clusters" value={int(data.vms_by_cluster_verdict.blocked ?? 0)} foot="Need a supported landing zone" />
        </div>
        <div className="grid g2">
          <Card title="Clusters by verdict">
            <StackBar segments={segmentsOf(counts, VERDICTS)} unit="clusters" />
          </Card>
          <Card title="Hosts by verdict" hint="Host-level checks only: CPU, devices, uplinks, ESXi build, switches">
            <StackBar segments={segmentsOf(hostCounts, VERDICTS)} unit="hosts" />
          </Card>
        </div>
        {failed > 0 && <Banner kind="crit">{failed} manual prerequisite{failed === 1 ? " is" : "s are"} recorded as not met. See the Manual checklist tab.</Banner>}
        <Card title="How to read the verdicts">
          <div className="grid g4" style={{ gap: 12 }}>
            <div><Badge status="blocked" /> <div className="sub" style={{ marginTop: 4 }}>Cannot proceed as it is: unsupported CPU, a removed device driver, no distributed switch or too few 10 GbE uplinks.</div></div>
            <div><Badge status="remediate" /> <div className="sub" style={{ marginTop: 4 }}>Must be fixed first, in place: ESXi below {req.min_source_esx}, back-in-time builds, DHCP, NTP, DRS, old VDS, local-only VMs.</div></div>
            <div><Badge status="review" /> <div className="sub" style={{ marginTop: 4 }}>Works on 9.1 but is deprecated or needs a decision: deprecated CPUs and NICs, vVols, LACP, FT, guest clusters.</div></div>
            <div><Badge status="ready" /> <div className="sub" style={{ marginTop: 4 }}>Nothing found by the automated checks. Complete the manual checklist before committing a date.</div></div>
          </div>
          <p className="muted" style={{ marginTop: 12, fontSize: 12.5 }}>
            Minimums applied: source vSphere {req.min_source_esx}, NSX {req.min_nsx}+ or absent, two uplinks of {speed(req.min_nic_speed_mbps)} ({speed(req.recommended_nic_speed_mbps)} recommended),
            {" "}{req.min_cluster_hosts_vsan} hosts per vSAN cluster ({req.min_cluster_hosts_external} with external storage), {req.min_boot_device_gb} GB boot device.
            VM-level blockers count as remediation at cluster level because they stop the workload, not the cluster.
          </p>
        </Card>

        <div>
          <Tabs value={tab} onChange={setTab} tabs={[
            { key: "clusters", label: "Clusters", count: data.clusters.length },
            { key: "checks", label: "Automated checks", count: hits.length },
            { key: "objects", label: "Affected objects", count: hits.reduce((a, r) => a + r.n, 0) },
            { key: "checklist", label: "Manual checklist", count: data.checklist.length }]} />
          {tab === "clusters" && (
            <div className="card">
              <DataTable rows={data.clusters} rowKey={(c) => `${c.source_id}/${c.cluster}`} csv="vcf-readiness-clusters" search cols={[
                { key: "cluster", label: "Cluster", className: "", render: (c) => <><Link to={`/p/${pid}/clusters/${c.source_id}/${encodeURIComponent(c.cluster)}`}><b>{c.cluster}</b></Link>
                  <div className="muted" style={{ fontSize: 12 }}>{c.datacenter} · {c.cpu_families}</div></> },
                { key: "datacenter", label: "Datacenter", hidden: true }, { key: "cpu_families", label: "CPU families", hidden: true },
                { key: "verdict", label: "Verdict", value: (c) => VERDICTS.indexOf(c.verdict), csv: (c) => c.verdict, render: (c) => <Badge status={c.verdict} /> },
                { key: "hosts", label: "Hosts", num: true, render: (c) => int(c.hosts) },
                { key: "vms_on", label: "VMs on", num: true, render: (c) => int(c.vms_on) },
                { key: "esx_versions", label: "Running", className: "nowrap", render: (c) => `ESXi ${c.esx_versions}` },
                { key: "path", label: "Path to 9.1", value: (c) => (c.verdict === "blocked" ? "Replace or re-platform first" : (c.path as string[]).join(" > ")),
                  render: (c) => (c.verdict === "blocked" ? <span className="muted">Replace or re-platform first</span> : (
                    <span className="path">{(c.path as string[]).map((p, i) => <span key={p} className="path">{i > 0 && "›"}<span className="step">{p}</span></span>)}</span>)) },
                { key: "blockers", label: "Blockers", num: true, render: (c) => int(c.blockers) },
                { key: "remediate", label: "Remediate", num: true, value: (c) => c.remediations + c.vm_blockers, render: (c) => int(c.remediations + c.vm_blockers) },
                { key: "reviews", label: "Review", num: true, render: (c) => int(c.reviews) },
                { key: "reasons", label: "Main reasons", className: "wrap sub", value: (c) => [...(c.blocker_titles ?? []), ...(c.remediate_titles ?? [])].join(" · "),
                  render: (c) => {
                    const reasons: string[] = [...(c.blocker_titles ?? []), ...(c.remediate_titles ?? [])];
                    return reasons.length ? reasons.slice(0, 4).join(" · ") + (reasons.length > 4 ? ` · +${reasons.length - 4} more` : "") : "–";
                  } },
              ]} />
            </div>
          )}
          {tab === "checks" && (
            <div className="card">
              <RuleList rules={data.rules} by="readiness" showZero onShow={(r) => { setRule(r); setTab("objects"); }} />
            </div>
          )}
          {tab === "objects" && (
            <FindingsGrid key={rule?.id ?? "all"} pid={pid} track="vcf" rule={rule} onClearRule={() => setRule(null)} columns={VCF_COLUMNS}
              facets={["readiness", "title", "cluster", "object_type"]} colsKey="findings.vcf" sort="readiness_rank" />
          )}
          {tab === "checklist" && <Checklist items={data.checklist} pid={pid} onSaved={refresh} csv="vcf-manual-checklist" />}
        </div>
        <p className="muted" style={{ fontSize: 12.5 }}>
          Verdict vocabulary: {VERDICTS.map((v) => label(v)).join(", ")}. Whether a cluster can host the VCF 9.1 management components is on the Sizing page.
        </p>
      </div>
    </div>
  );
}

export default function Readiness() {
  return <NeedsData><ReadinessBody /></NeedsData>;
}
