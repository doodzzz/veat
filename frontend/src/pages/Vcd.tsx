import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import type { Project, Row } from "../api";
import { BarList } from "../components/charts";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, Empty, ErrorBox, Loading, PageHead, Spinner, Tabs, Tile } from "../components/ui";
import { gib, int } from "../format";
import { usePid, useRefreshProject, useView } from "../hooks";

interface VcdOverview {
  enabled: boolean;
  mode: "auto" | "vdc" | "prefix";
  pattern: string;
  detected: { vms: number; vdcs: number; orgs: number; pvdcs: number };
  tenants?: Row[];
  vdcs?: Row[];
  unmatched?: number;
  totals?: Row;
}

const MODE: Record<string, string> = {
  auto: "organisation folder, else Org VDC", vdc: "one tenant per Org VDC", prefix: "regular expression on the Org VDC name",
};

const list = (v: unknown, max = 4) => {
  const a = (Array.isArray(v) ? v : []).filter(Boolean);
  if (!a.length) return <span className="muted">–</span>;
  return <div className="list-cell">{a.slice(0, max).join(", ")}{a.length > max && <span className="muted"> +{a.length - max}</span>}</div>;
};
const tenantLink = (pid: string, name: string) => `/p/${pid}/vcd/tenant/${encodeURIComponent(name)}`;
const unlimited = (v: unknown, flag: boolean, unit: string) => (flag ? <span className="muted">Unlimited</span> : v === null || v === undefined ? "–" : `${int(v)} ${unit}`);

function Enable({ data }: { data: VcdOverview }) {
  const pid = usePid();
  const refresh = useRefreshProject();
  const [busy, setBusy] = useState(false);
  const enable = async () => {
    setBusy(true);
    try {
      await api.patch<Project>(`/projects/${pid}`, { settings: { vcd_enabled: true } });
      await refresh();
    } finally {
      setBusy(false);
    }
  };
  const d = data.detected;
  return (
    <div className="page" style={{ maxWidth: 900 }}>
      <PageHead title="VMware Cloud Director tenants" />
      <Card title="This view is switched off for the project">
        <p style={{ marginBottom: 12 }}>
          The tenant view groups VCD-managed VMs by organisation and Org VDC, using the names VCD leaves in vCenter: the
          {" "}<span className="mono">System vDC (…)</span> and <span className="mono">&lt;Org VDC&gt; (…)</span> resource pools, the organisation and vApp
          folders and the VM names. It shows each tenant's capacity, vApps, networks, IP ranges, clusters and VCF 9.1 readiness.
        </p>
        {d.vms ? (
          <Banner>
            Found in this project: <b>{int(d.vms)}</b> VMs in <b>{int(d.vdcs)}</b> Org VDC{d.vdcs !== 1 ? "s" : ""} of <b>{int(d.orgs)}</b>
            {" "}organisation{d.orgs !== 1 ? "s" : ""}, on {int(d.pvdcs)} Provider VDC resource pool{d.pvdcs !== 1 ? "s" : ""}.
          </Banner>
        ) : (
          <Banner kind="warn">No VCD-managed VMs were recognised in this project's exports. You can switch the view on anyway.</Banner>
        )}
        <div className="row" style={{ marginTop: 14 }}>
          <button className="btn primary" disabled={busy} onClick={() => void enable()}>Switch on the VCD tenant view</button>
          {busy && <Spinner />}
          <Link className="btn ghost" to={`/p/${pid}/settings`}>Project settings</Link>
        </div>
      </Card>
    </div>
  );
}

function VcdBody() {
  const pid = usePid();
  const { data, error } = useView<VcdOverview>("vcd");
  const [tab, setTab] = useState<"tenants" | "vdcs" | "vms">("tenants");
  const vms = useView<Row[]>("vcd/vms", Boolean(data?.enabled) && tab === "vms");
  if (error) return <div className="page"><ErrorBox error={error} /></div>;
  if (!data) return <Loading what="VCD tenants" />;
  if (!data.enabled) return <Enable data={data} />;
  const t = data.totals!;
  const tenants = data.tenants ?? [];

  const tenantCols: Col[] = [
    { key: "tenant", label: "Tenant", render: (r) => <Link to={tenantLink(pid, r.tenant)}><b>{r.tenant}</b></Link> },
    { key: "orgs", label: "Organisation", className: "", render: (r) => list(r.orgs, 2) },
    { key: "vdcs", label: "Org VDCs", num: true, render: (r) => <span title={(r.vdc_names ?? []).join(", ")}>{int(r.vdcs)}</span> },
    { key: "vapps", label: "vApps", num: true, render: (r) => (r.vapps ? int(r.vapps) : "–") },
    { key: "vms", label: "VMs", num: true, render: (r) => int(r.vms) },
    { key: "vms_on", label: "Powered on", num: true, render: (r) => int(r.vms_on) },
    { key: "vcpu_on", label: "vCPU on", num: true, render: (r) => int(r.vcpu_on) },
    { key: "vram_on_gb", label: "vRAM on", num: true, render: (r) => gib(r.vram_on_gb) },
    { key: "used_gb", label: "Storage used", num: true, render: (r) => gib(r.used_gb) },
    { key: "networks", label: "Networks", num: true, render: (r) => int(r.networks) },
    { key: "ips", label: "IPs", num: true, render: (r) => int(r.ips) },
    { key: "clusters", label: "Clusters", className: "", render: (r) => list(r.clusters, 3) },
    { key: "vms_blocked", label: "VCF 9.1", value: (r) => r.vms_blocked * 1000 + r.vms_remediate,
      csv: (r) => (r.vms_blocked ? `${r.vms_blocked} VMs on blocked clusters` : r.vms_remediate ? `${r.vms_remediate} VMs on clusters to remediate` : "ready or review"),
      render: (r) => (r.vms_blocked ? <Badge status="blocked" text={`${int(r.vms_blocked)} VMs blocked`} />
        : r.vms_remediate ? <Badge status="remediate" text={`${int(r.vms_remediate)} VMs remediate`} /> : <Badge status="ready" text="No blockers" />) },
    { key: "vdc_names", label: "Org VDC names", hidden: true }, { key: "vcenters", label: "vCenter", hidden: true },
    { key: "matched", label: "Pattern matched", hidden: true, value: (r) => (r.matched ? "Yes" : "No") },
  ];
  const vdcCols: Col[] = [
    { key: "vdc", label: "Org VDC", render: (r) => <b>{r.vdc}</b> },
    { key: "tenant", label: "Tenant", render: (r) => <Link to={tenantLink(pid, r.tenant)}>{r.tenant}</Link> },
    { key: "allocation_model", label: "Allocation model", render: (r) => <span title="Inferred from the Org VDC resource pool's reservations and limits">{r.allocation_model}</span> },
    { key: "cpu_reservation_ghz", label: "CPU reserved / limit", value: (r) => r.cpu_reservation_ghz,
      render: (r) => <>{int(r.cpu_reservation_ghz)} GHz / {unlimited(r.cpu_limit_ghz, r.cpu_unlimited, "GHz")}</> },
    { key: "mem_reservation_gb", label: "Memory reserved / limit", value: (r) => r.mem_reservation_gb,
      render: (r) => <>{int(r.mem_reservation_gb)} GB / {unlimited(r.mem_limit_gb, r.mem_unlimited, "GB")}</> },
    { key: "vapps", label: "vApps", num: true, render: (r) => (r.vapps ? int(r.vapps) : "–") },
    { key: "vms", label: "VMs", num: true, render: (r) => int(r.vms) },
    { key: "vcpu_on", label: "vCPU on", num: true, render: (r) => int(r.vcpu_on) },
    { key: "vram_on_gb", label: "vRAM on", num: true, render: (r) => gib(r.vram_on_gb) },
    { key: "used_gb", label: "Storage used", num: true, render: (r) => gib(r.used_gb) },
    { key: "clusters", label: "Clusters", className: "", render: (r) => list(r.clusters, 3) },
    { key: "pvdc_uuid", label: "Provider VDC pool", className: "mono", render: (r) => <span title={r.pvdc_uuid}>{String(r.pvdc_uuid ?? "").slice(0, 8)}…</span> },
    { key: "vdc_uuid", label: "Org VDC UUID", hidden: true }, { key: "cpu_limit_ghz", label: "CPU limit GHz", hidden: true },
    { key: "mem_limit_gb", label: "Memory limit GB", hidden: true }, { key: "org", label: "Organisation", hidden: true },
  ];
  const vmCols: Col[] = [
    { key: "vcd_name", label: "VM", render: (r) => <><b>{r.vcd_name}</b>{r.vcd_name !== r.vm && <div className="muted mono" style={{ fontSize: 11 }}>{r.vm}</div>}</> },
    { key: "tenant", label: "Tenant", render: (r) => <Link to={tenantLink(pid, r.tenant)}>{r.tenant}</Link> },
    { key: "vdc", label: "Org VDC", className: "nowrap" }, { key: "vapp", label: "vApp", className: "nowrap" },
    { key: "powerstate", label: "Power", render: (r) => <Badge status={String(r.powerstate).toLowerCase()} /> },
    { key: "cpus", label: "vCPU", num: true }, { key: "memory_gb", label: "Memory GB", num: true },
    { key: "used_gb", label: "Used GB", num: true, render: (r) => int(r.used_gb) },
    { key: "os", label: "Guest OS", className: "clip" },
    { key: "ips", label: "IPs", className: "mono", render: (r) => list(r.ips, 2) },
    { key: "networks", label: "Networks", className: "", render: (r) => list(r.networks, 2) },
    { key: "cluster", label: "Cluster" }, { key: "readiness", label: "VCF 9.1", render: (r) => <Badge status={r.readiness} /> },
    { key: "vm", label: "vCenter name", hidden: true }, { key: "host", label: "Host", hidden: true }, { key: "org", label: "Organisation", hidden: true },
  ];

  return (
    <div className="page">
      <PageHead title="VMware Cloud Director tenants"
        sub={<>Tenants by {MODE[data.mode]}{data.mode === "prefix" && <> (<span className="mono">{data.pattern}</span>)</>}, read from the names VCD leaves in vCenter. <Link to={`/p/${pid}/settings`}>Change in settings</Link>.</>} />
      <div className="stack">
        <div className="grid gauto">
          <Tile label="Tenants" value={int(t.tenants)} foot={`${int(t.vdcs)} Org VDCs · ${int(t.vapps)} vApps`} />
          <Tile label="VMs" value={int(t.vms)} foot={`${int(t.vms_on)} powered on`} />
          <Tile label="vCPU on" value={int(t.vcpu_on)} />
          <Tile label="vRAM on" value={gib(t.vram_on_gb)} />
          <Tile label="Storage used" value={gib(t.used_gb)} />
        </div>
        {data.unmatched ? (
          <Banner kind="warn">{int(data.unmatched)} Org VDC name{data.unmatched !== 1 ? "s do" : " does"} not match the tenant pattern and {data.unmatched !== 1 ? "are" : "is"} listed as {data.unmatched !== 1 ? "their own tenants" : "its own tenant"}.</Banner>
        ) : null}
        {!tenants.length && <Empty title="No VCD-managed VMs found">No resource pool named like an Org VDC (<span className="mono">name (uuid)</span>) holds a VM in these exports.</Empty>}
        {tenants.length > 0 && <>
          <div className="grid g2">
            <Card title="VMs by tenant"><BarList items={tenants.map((r) => ({ name: r.tenant, value: r.vms }))} /></Card>
            <Card title="vCPU powered on by tenant"><BarList items={tenants.map((r) => ({ name: r.tenant, value: r.vcpu_on })).sort((a, b) => b.value - a.value)} /></Card>
          </div>
          <Tabs value={tab} onChange={setTab} tabs={[
            { key: "tenants", label: "Tenants", count: tenants.length }, { key: "vdcs", label: "Org VDCs", count: data.vdcs?.length ?? 0 },
            { key: "vms", label: "Virtual machines", count: t.vms },
          ]} />
          {tab === "tenants" && (
            <Card title="Tenants" hint="Click a tenant for its Org VDCs, vApps, networks and VMs" flush>
              <DataTable rows={tenants} cols={tenantCols} rowKey={(r) => r.tenant} csv="vcd-tenants" search />
            </Card>
          )}
          {tab === "vdcs" && (
            <Card title="Org VDCs" hint="Allocation model inferred from the Org VDC resource pool: reservation = limit → Reservation pool; a reservation below the limit (or with no limit) → Allocation pool; no reservation → Pay-As-You-Go or Flex" flush>
              <DataTable rows={data.vdcs ?? []} cols={vdcCols} rowKey={(r) => `${r.tenant}|${r.vdc_uuid}`} csv="vcd-org-vdcs" search />
            </Card>
          )}
          {tab === "vms" && (
            <Card title="Virtual machines" flush>
              {vms.data ? <DataTable rows={vms.data} cols={vmCols} rowKey={(r) => `${r.source_id}|${r.vm}`} csv="vcd-vms" search maxHeight="calc(100vh - 360px)" />
                : vms.error ? <ErrorBox error={vms.error} /> : <Loading what="VMs" />}
            </Card>
          )}
        </>}
      </div>
    </div>
  );
}

// ---- one tenant -----------------------------------------------------------------------------------------------

interface TenantDetail {
  tenant: Row; vdcs: Row[]; vapps: Row[]; vms: Row[]; networks: Row[]; clusters: Row[]; findings: Row[]; os: Row[];
}

function TenantBody() {
  const pid = usePid();
  const name = decodeURIComponent(useParams().name ?? "");
  const qc = useQueryClient();
  const project = qc.getQueryData<Project>(["project", pid]);
  const { data, error } = useQuery({
    queryKey: ["view", pid, "vcd/tenant", name],
    queryFn: () => api.get<TenantDetail>(`/projects/${pid}/vcd/tenant?name=${encodeURIComponent(name)}`),
    enabled: project?.settings.vcd_enabled !== false,
  });
  const [tab, setTab] = useState<"vms" | "vapps" | "networks" | "findings">("vms");
  if (project && !project.settings.vcd_enabled) return <div className="page"><Banner kind="warn">The VCD tenant view is switched off. <Link to={`/p/${pid}/vcd`}>Switch it on</Link>.</Banner></div>;
  if (error) return <div className="page"><ErrorBox error={error} /><Link to={`/p/${pid}/vcd`}>Back to tenants</Link></div>;
  if (!data) return <Loading what={name} />;
  const h = data.tenant;
  const vdcCols: Col[] = [
    { key: "vdc", label: "Org VDC", render: (r) => <b>{r.vdc}</b> },
    { key: "allocation_model", label: "Allocation model" },
    { key: "cpu", label: "CPU reserved / limit", value: (r) => r.cpu_reservation_ghz, render: (r) => <>{int(r.cpu_reservation_ghz)} GHz / {unlimited(r.cpu_limit_ghz, r.cpu_unlimited, "GHz")}</> },
    { key: "mem", label: "Memory reserved / limit", value: (r) => r.mem_reservation_gb, render: (r) => <>{int(r.mem_reservation_gb)} GB / {unlimited(r.mem_limit_gb, r.mem_unlimited, "GB")}</> },
    { key: "vapps", label: "vApps", num: true }, { key: "vms", label: "VMs", num: true },
    { key: "vcpu_on", label: "vCPU on", num: true }, { key: "vram_on_gb", label: "vRAM on", num: true, render: (r) => gib(r.vram_on_gb) },
    { key: "used_gb", label: "Storage used", num: true, render: (r) => gib(r.used_gb) },
    { key: "clusters", label: "Clusters", render: (r) => list(r.clusters, 3) },
  ];
  const vappCols: Col[] = [
    { key: "vapp", label: "vApp", render: (r) => <b>{r.vapp}</b> }, { key: "vdc", label: "Org VDC", className: "nowrap" },
    { key: "vms", label: "VMs", num: true }, { key: "vms_on", label: "Powered on", num: true }, { key: "vcpu_on", label: "vCPU on", num: true },
    { key: "vram_on_gb", label: "vRAM on", num: true, render: (r) => gib(r.vram_on_gb) },
    { key: "used_gb", label: "Storage used", num: true, render: (r) => gib(r.used_gb) },
    { key: "clusters", label: "Clusters", render: (r) => list(r.clusters, 3) },
  ];
  const netCols: Col[] = [
    { key: "port_group", label: "Network (port group)", render: (r) => <b>{r.port_group}</b> },
    { key: "vlan", label: "VLAN", render: (r) => (r.vlan_type === "none" ? <span className="sub">No VLAN (overlay)</span> : r.vlan ?? "–") },
    { key: "switch", label: "Switch", render: (r) => <>{r.switch} <span className="muted">· {r.switch_type}</span></> },
    { key: "subnets", label: "Subnets", className: "", render: (r) => <div className="subnet-list">{(r.subnets ?? []).map((x: string) => <span key={x}>{x}</span>)}</div> },
    { key: "ips", label: "IPs", num: true }, { key: "vms", label: "VMs", num: true }, { key: "nics", label: "NICs", num: true },
    { key: "shared", label: "Shared", value: (r) => (r.shared ? `with ${r.other_vms} other VMs` : "No"),
      render: (r) => (r.shared ? <Badge status="review" text={`Shared with ${int(r.other_vms)} other VMs`} /> : <span className="muted">Tenant only</span>) },
  ];
  const vmCols: Col[] = [
    { key: "vcd_name", label: "VM", render: (r) => <><b>{r.vcd_name}</b>{r.vcd_name !== r.vm && <div className="muted mono" style={{ fontSize: 11 }}>{r.vm}</div>}</> },
    { key: "vdc", label: "Org VDC", className: "nowrap" }, { key: "vapp", label: "vApp", className: "nowrap" },
    { key: "powerstate", label: "Power", render: (r) => <Badge status={String(r.powerstate).toLowerCase()} /> },
    { key: "cpus", label: "vCPU", num: true }, { key: "memory_gb", label: "Memory GB", num: true },
    { key: "used_gb", label: "Used GB", num: true, render: (r) => int(r.used_gb) },
    { key: "os", label: "Guest OS", className: "clip" }, { key: "hw_version", label: "HW", num: true },
    { key: "tools_status", label: "Tools", className: "nowrap" },
    { key: "ips", label: "IPs", className: "mono", render: (r) => list(r.ips, 2) },
    { key: "networks", label: "Networks", render: (r) => list(r.networks, 2) },
    { key: "cluster", label: "Cluster" }, { key: "host", label: "Host", className: "clip" },
    { key: "readiness", label: "VCF 9.1", render: (r) => <Badge status={r.readiness} /> },
    { key: "vm", label: "vCenter name", hidden: true }, { key: "org", label: "Organisation", hidden: true },
  ];
  const findCols: Col[] = [
    { key: "severity", label: "Severity", value: (r) => r.severity_rank, csv: (r) => r.severity, render: (r) => <Badge status={r.severity} /> },
    { key: "title", label: "Finding", render: (r) => <b>{r.title}</b> },
    { key: "readiness", label: "VCF 9.1 impact", render: (r) => (r.readiness ? <Badge status={r.readiness} /> : "–") },
    { key: "vms", label: "VMs", num: true }, { key: "rule_id", label: "Rule", className: "mono" },
  ];
  const clusterCols: Col[] = [
    { key: "cluster", label: "Cluster", render: (r) => <Link to={`/p/${pid}/clusters/${r.source_id}/${encodeURIComponent(r.cluster)}`}><b>{r.cluster}</b></Link> },
    { key: "datacenter", label: "Datacenter" }, { key: "vms", label: "VMs", num: true }, { key: "vcpu_on", label: "vCPU on", num: true },
    { key: "readiness", label: "VCF 9.1", render: (r) => <Badge status={r.readiness} /> },
    { key: "blockers", label: "Blockers", num: true }, { key: "remediations", label: "Remediations", num: true },
  ];
  // Indicative mapping to VCF Automation 9.x (to confirm against the target design)
  const mapping = [
    ["Organisation", (h.orgs ?? []).length || 1, "Organization"],
    ["Org VDC", h.vdcs, "vSphere Namespace, with a Region quota"],
    ["Provider VDC", h.pvdcs, "Region"],
    ["Overlay (NSX) network", data.networks.filter((n) => n.vlan_type === "none").length, "VPC subnet"],
    ["VLAN-backed network", data.networks.filter((n) => n.vlan_type !== "none").length, "VLAN network: check VCF Automation support"],
    ["vApp", h.vapps, "No direct equivalent: group as deployments"],
  ] as const;

  return (
    <div className="page">
      <PageHead title={<>{h.tenant} <span className="muted" style={{ fontWeight: 400, fontSize: 15 }}>· VCD tenant</span></>}
        sub={<>{(h.orgs ?? []).length ? <>Organisation {(h.orgs as string[]).join(", ")} · </> : null}{int(h.vdcs)} Org VDC{h.vdcs !== 1 ? "s" : ""} on {int(h.clusters)} cluster{h.clusters !== 1 ? "s" : ""}</>}>
        <Link className="btn" to={`/p/${pid}/vcd`}>All tenants</Link>
      </PageHead>
      <div className="stack">
        <div className="grid gauto">
          <Tile label="VMs" value={int(h.vms)} foot={`${int(h.vms_on)} powered on · ${int(h.vapps)} vApps`} />
          <Tile label="vCPU on" value={int(h.vcpu_on)} />
          <Tile label="vRAM on" value={gib(h.vram_on_gb)} />
          <Tile label="Storage" value={gib(h.used_gb)} foot={`${gib(h.provisioned_gb)} provisioned`} />
          <Tile label="Networks" value={int(data.networks.length)} foot={`${int(data.networks.reduce((a, n) => a + n.ips, 0))} IP addresses`} />
        </div>
        <Card title="Org VDCs" flush><DataTable rows={data.vdcs} cols={vdcCols} rowKey={(r) => r.vdc_uuid} csv={`vcd-${h.tenant}-org-vdcs`} /></Card>
        <div className="grid g2">
          <Card title="Clusters" flush><DataTable rows={data.clusters} cols={clusterCols} rowKey={(r) => `${r.source_id}|${r.cluster}`} csv={`vcd-${h.tenant}-clusters`} /></Card>
          <Card title="Moving to VCF Automation" hint="Indicative mapping of what this tenant uses; confirm against the target design">
            <table className="t">
              <thead><tr><th>VCD</th><th className="num">Count</th><th>VCF Automation 9.x</th></tr></thead>
              <tbody>{mapping.map(([a, n, b]) => <tr key={a}><td>{a}</td><td className="num">{int(n)}</td><td className="sub">{b}</td></tr>)}</tbody>
            </table>
          </Card>
        </div>
        <Tabs value={tab} onChange={setTab} tabs={[
          { key: "vms", label: "Virtual machines", count: data.vms.length }, { key: "vapps", label: "vApps", count: data.vapps.length },
          { key: "networks", label: "Networks", count: data.networks.length }, { key: "findings", label: "Health findings", count: data.findings.length },
        ]} />
        {tab === "vms" && <Card title="Virtual machines" hint="VCD names drop the UUID that VMs created before VCD 9.5 carry in vCenter" flush><DataTable rows={data.vms} cols={vmCols} rowKey={(r) => `${r.source_id}|${r.vm}`} csv={`vcd-${h.tenant}-vms`} search maxHeight="calc(100vh - 360px)" /></Card>}
        {tab === "vapps" && <Card title="vApps" hint="From the vApp folders under each Org VDC folder" flush><DataTable rows={data.vapps} cols={vappCols} rowKey={(r) => `${r.vdc}|${r.vapp}`} csv={`vcd-${h.tenant}-vapps`} search /></Card>}
        {tab === "networks" && (
          <Card title="Networks" hint="Port groups the tenant's VMs connect to; subnets inferred at /24 from the addresses the VMs report" flush>
            <DataTable rows={data.networks} cols={netCols} rowKey={(r) => `${r.switch}|${r.port_group}`} csv={`vcd-${h.tenant}-networks`} search />
          </Card>
        )}
        {tab === "findings" && (
          <Card title="Health findings" hint="Health and readiness findings on this tenant's VMs" flush>
            <DataTable rows={data.findings} cols={findCols} rowKey={(r) => r.rule_id} csv={`vcd-${h.tenant}-findings`} search empty="No findings on this tenant's VMs." />
          </Card>
        )}
      </div>
    </div>
  );
}

export default function Vcd() {
  return <NeedsData><VcdBody /></NeedsData>;
}

export function VcdTenant() {
  return <NeedsData><TenantBody /></NeedsData>;
}
