import { Link } from "react-router-dom";
import type { Row } from "../api";
import { BarList, CPU_STATUSES, Meter, SEVERITIES, StackBar, VERDICTS, segmentsOf } from "../components/charts";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, ErrorBox, Loading, PageHead, Tile } from "../components/ui";
import { compact, date, gib, int, num, pct, ratio, tib } from "../format";
import { usePid, useProject, useView } from "../hooks";

interface OverviewData {
  totals: Row;
  sources: Row[];
  severity: Record<string, number>;
  readiness: { findings: Record<string, number>; clusters: Record<string, number>; hosts: Record<string, number> };
  compat: Record<string, number>;
  top_rules: Row[];
  categories: Row[];
  os_families: Row[];
  esx_versions: Row[];
  cpu_generations: Row[];
  hw_versions: Row[];
  power: Row[];
  tools: Row[];
  vm_sizes: Row[];
  clusters: Row[];
}

export function ClusterTable({ clusters, pid, settings }: { clusters: Row[]; pid: string; settings: Row }) {
  const cols: Col[] = [
    { key: "cluster", label: "Cluster", render: (c) => <Link to={`/p/${pid}/clusters/${c.source_id}/${encodeURIComponent(c.cluster)}`}><b>{c.cluster}</b></Link> },
    { key: "datacenter", label: "Datacenter" },
    { key: "hosts", label: "Hosts", num: true, render: (c) => int(c.hosts) },
    { key: "vms_on", label: "VMs on", num: true, render: (c) => int(c.vms_on) },
    { key: "vcpu_ratio", label: "vCPU : pCore", render: (c) => <Meter value={c.vcpu_ratio} max={settings.cpu_ratio_crit * 1.25} warn={settings.cpu_ratio_warn} crit={settings.cpu_ratio_crit} text={ratio(c.vcpu_ratio)} /> },
    { key: "cpu_used_pct", label: "CPU used %", render: (c) => <Meter value={c.cpu_used_pct} warn={settings.host_cpu_warn} crit={settings.host_cpu_crit} /> },
    { key: "mem_used_pct", label: "Memory used %", render: (c) => <Meter value={c.mem_used_pct} warn={settings.host_mem_warn} crit={settings.host_mem_crit} /> },
    { key: "n1_mem_pct", label: "Memory after host loss %", value: (c) => (c.standalone || c.hosts < 2 ? null : c.n1_mem_pct),
      render: (c) => (c.standalone || c.hosts < 2 ? <span className="muted">n/a</span> : <Meter value={c.n1_mem_pct} warn={90} crit={100} />) },
    { key: "esx_versions", label: "ESXi", className: "clip", title: (c) => c.esx_versions },
    { key: "verdict", label: "VCF 9.1", render: (c) => <Badge status={c.verdict} /> },
  ];
  return <DataTable rows={clusters} cols={cols} rowKey={(c) => `${c.source_id}/${c.cluster}`} csv="clusters" search />;
}

function OverviewBody() {
  const pid = usePid();
  const { data: project } = useProject();
  const { data, error, isLoading } = useView<OverviewData>("overview");
  if (isLoading) return <Loading what="Analysing" />;
  if (error || !data || !project) return <ErrorBox error={error} />;
  const t = data.totals;
  const s = project.settings;
  const base = `/p/${pid}`;
  const eol = (r: Row) => r.eogs && new Date(r.eogs) < new Date();

  return (
    <div className="page">
      <PageHead title={project.name}
        sub={<>{int(t.vcenters)} vCenter Server{t.vcenters === 1 ? "" : "s"} · {int(t.datacenters)} datacenters
          {project.stats.vcd_sites ? <> · {int(project.stats.vcd_sites)} Cloud Director</> : null}
          {project.stats.vcfops_sites ? <> · {int(project.stats.vcfops_sites)} VCF Operations</> : null}
          {project.stats.asbuilt_sources ? <> · {int(project.stats.asbuilt_sources)} as-built source{project.stats.asbuilt_sources === 1 ? "" : "s"}</> : null}
          {" "}· exported {[...new Set(data.sources.map((x) => String(x.exported_at).slice(0, 10)))].sort().join(", ")}</>}>
        <Link className="btn" to={`${base}/report`}>Report</Link>
        <Link className="btn primary" to={`${base}/readiness`}>VCF 9.1 readiness</Link>
      </PageHead>

      <div className="stack">
        {Boolean(project.stats.vcfops_sites) && !t.vcenters && !project.stats.vcd_sites && (
          <Banner>This project holds only a VCF Operations export: the vCenter views stay empty until the exports of the domains' vCenters are
            imported under <Link to={`${base}/sources`}>Data sources</Link>. The fleet is under <Link to={`${base}/vcf-operations`}>VCF Operations</Link>.</Banner>
        )}
        {Boolean(project.stats.vcd_sites) && !t.vcenters && (
          <Banner>This project holds only a Cloud Director export: the vCenter views stay empty until the exports of its vCenters are
            imported under <Link to={`${base}/sources`}>Data sources</Link>. The tenants are under <Link to={`${base}/cloud-director`}>Cloud Director</Link>.</Banner>
        )}
        <div className="grid gauto">
          <Tile label="Virtual machines" value={compact(t.vms)} foot={`${int(t.vms_on)} powered on · ${int(t.templates)} templates`} />
          <Tile label="Hosts" value={int(t.hosts)} foot={`${int(t.clusters)} clusters · ${int(t.sockets)} sockets`} />
          <Tile label="Physical cores" value={compact(t.cores)} foot={`${ratio(t.vcpu_ratio)} vCPU : pCore`} />
          <Tile label="Physical memory" value={gib(t.memory_gib)} foot={`${ratio(t.mem_ratio)} vRAM : RAM`} />
          <Tile label="CPU / memory in use" value={pct(t.cpu_used_pct)} unit={`/ ${pct(t.mem_used_pct)}`} foot="At export time" />
          <Tile label="Datastore capacity" value={tib(t.ds_capacity_tib)} foot={`${pct(t.ds_used_pct)} used · ${int(t.datastores)} datastores`} />
          {Boolean(project.stats.supervisors || project.stats.vpcs) && (
            <Tile label="vSphere Supervisors" value={int(project.stats.supervisors ?? 0)}
              foot={<Link to={`${base}/supervisors`}>{int(project.stats.vpcs ?? 0)} NSX VPCs · details</Link>} />
          )}
          {Boolean(project.stats.vcd_sites) && (
            <Tile label="Cloud Director" value={int(project.stats.vcd_orgs ?? 0)} unit="organizations"
              foot={<Link to={`${base}/cloud-director`}>{int(project.stats.vcd_vms ?? 0)} tenant VMs · details</Link>} />
          )}
          {Boolean(project.stats.vcfops_sites) && (
            <Tile label="VCF fleet" value={int(project.stats.vcf_instances ?? 0)} unit="VCF instances"
              foot={<Link to={`${base}/vcf-operations`}>{int(project.stats.vcf_domains ?? 0)} domains · details</Link>} />
          )}
          {Boolean(project.stats.gpus || project.stats.vm_gpus) && (
            <Tile label="GPUs" value={int(project.stats.gpus ?? 0)}
              foot={<Link to={`${base}/gpus`}>{int(project.stats.vm_gpus ?? 0)} VM GPU devices · details</Link>} />
          )}
        </div>

        <div className="grid g3">
          <Card title="VCF 9.1 readiness" hint="Clusters by verdict" actions={<Link to={`${base}/readiness`}>Details</Link>}>
            <StackBar segments={segmentsOf(data.readiness.clusters, VERDICTS)} unit="clusters" />
            <h3 style={{ margin: "18px 0 8px" }}>Hosts</h3>
            <StackBar segments={segmentsOf(data.readiness.hosts, VERDICTS)} unit="hosts" legend={false} height={10} />
            <p className="muted" style={{ marginTop: 12, fontSize: 12.5 }}>
              {int(data.readiness.findings.blocker ?? 0)} blockers, {int(data.readiness.findings.remediate ?? 0)} remediation items
              and {int(data.readiness.findings.review ?? 0)} review items across the estate.
            </p>
          </Card>
          <Card title="Health findings" hint="By severity" actions={<Link to={`${base}/findings`}>All findings</Link>}>
            <StackBar segments={segmentsOf(data.severity, SEVERITIES)} unit="findings" />
            <h3 style={{ margin: "18px 0 8px" }}>Most affected areas</h3>
            <BarList limit={5} items={data.categories.map((c) => ({
              name: c.category, value: c.critical + c.high + c.medium,
              detail: `${c.critical} critical · ${c.high} high · ${c.medium} medium`,
            })).sort((a, b) => b.value - a.value)} />
          </Card>
          <Card title={`Hardware compatibility`} hint={`Hosts by CPU support on vSphere ${s.target_version}`}
            actions={<Link to={`${base}/compatibility`}>Matrix</Link>}>
            <StackBar segments={segmentsOf(data.compat, CPU_STATUSES).filter((x) => x.value > 0 || x.key === "supported")} unit="hosts" />
            <h3 style={{ margin: "18px 0 8px" }}>CPU generations</h3>
            <div className="table-wrap">
              <table className="t">
                <tbody>
                  {data.cpu_generations.slice(0, 6).map((g) => (
                    <tr key={g.name}>
                      <td style={{ paddingLeft: 0 }}>{g.name}<div className="muted" style={{ fontSize: 12 }}>{g.codename}</div></td>
                      <td className="num">{int(g.n)} hosts</td>
                      <td style={{ paddingRight: 0 }}><Badge status={g.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>

        <Card title="Top risks" hint="Critical, high and medium health findings, most severe first" flush
          actions={<Link to={`${base}/findings`}>Open findings</Link>}>
          <DataTable rows={data.top_rules} rowKey={(r) => r.rule_id} csv="top-risks" cols={[
            { key: "severity", label: "Severity", value: (r) => r.severity_rank, csv: (r) => r.severity, render: (r) => <Badge status={r.severity} /> },
            { key: "title", label: "Finding", render: (r) => <Link to={`${base}/findings?rule=${r.rule_id}`}>{r.title}</Link> },
            { key: "category", label: "Area" },
            { key: "n", label: "Objects", num: true, render: (r) => int(r.n) },
          ]} />
        </Card>

        <Card title="Clusters" hint="Usage is the single sample taken when RVTools ran" flush
          actions={<Link to={`${base}/topology`}>Topology</Link>}>
          <ClusterTable clusters={data.clusters} pid={pid} settings={s} />
        </Card>

        <div className="grid g3">
          <Card title="Guest operating systems" hint="VMs by OS family">
            <BarList items={data.os_families.map((o) => ({ name: o.name, value: o.n }))} limit={9} />
          </Card>
          <Card title="ESXi releases" hint="Hosts by build">
            <BarList items={data.esx_versions.map((v) => ({
              name: `ESXi ${v.name}`, value: v.n, color: eol(v) ? "var(--crit)" : undefined,
              note: eol(v) ? <span className="muted">· past EoGS</span> : undefined,
              detail: v.eogs ? `End of general support ${date(v.eogs)}` : "End of general support not announced",
            }))} />
          </Card>
          <Card title="VM sizes" hint="VMs by allocation">
            <BarList items={data.vm_sizes.map((v) => ({
              name: v.name, value: v.n, detail: `${int(v.vcpus)} vCPU · ${gib(v.vram_gib)}`,
            }))} />
          </Card>
          <Card title="Virtual hardware" hint="VMs by hardware version">
            <BarList items={data.hw_versions.map((h) => ({
              name: h.name === null ? "Unknown" : `vmx-${h.name}`, value: h.n,
              color: h.name !== null && h.name < s.min_hw_version ? "var(--warn)" : undefined,
            }))} limit={10} />
          </Card>
          <Card title="VMware Tools" hint="Powered-on VMs">
            <BarList items={data.tools.map((x) => ({
              name: String(x.name).replace(/^tools/, "").replace(/([a-z])([A-Z])/g, "$1 $2"), value: x.n,
              color: x.name === "toolsOk" ? undefined : x.name === "toolsNotInstalled" ? "var(--serious)" : "var(--warn)",
            }))} />
          </Card>
          <Card title="Storage" hint="Allocation across the estate">
            <div className="kv">
              <div>Datastore capacity</div><div className="num">{tib(t.ds_capacity_tib)}</div>
              <div>Datastore used</div><div className="num">{tib(t.ds_used_tib)}</div>
              <div>VM provisioned</div><div className="num">{tib(t.provisioned_tib)}</div>
              <div>VM in use</div><div className="num">{tib(t.in_use_tib)}</div>
              <div>Snapshots</div><div className="num">{int(t.snapshots)} · {gib(t.snapshot_gib)}</div>
              <div>Thin over-provisioning</div><div className="num">{t.ds_capacity_tib ? `${num(t.provisioned_tib / t.ds_capacity_tib, 2)} : 1` : "–"}</div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

export default function Overview() {
  return <NeedsData><OverviewBody /></NeedsData>;
}
