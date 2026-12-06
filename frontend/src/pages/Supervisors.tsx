import { Fragment, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Row } from "../api";
import { Meter } from "../components/charts";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, Drawer, Empty, ErrorBox, Loading, PageHead, Tabs, Tile } from "../components/ui";
import { int, mhz, mib, pct, plural } from "../format";
import { usePid, useView } from "../hooks";

interface SvData {
  present: boolean;
  summary: Row;
  window: { release: string; lowest: string; highest: string } | null;
  notes: { haproxy?: string; nsx_segments?: string };
  supervisors: Row[]; networks: Row[]; namespaces: Row[]; services: Row[]; vm_classes: Row[]; zones: Row[];
  projects: Row[]; vpcs: Row[]; subnets: Row[]; profiles: Row[]; ip_blocks: Row[]; ranges: Row[];
}

type TabId = "supervisors" | "networks" | "namespaces" | "services" | "classes" | "zones" | "vpcs" | "blocks" | "ranges";

const list = (v: unknown, max = 4): ReactNode => {
  const a = (Array.isArray(v) ? v : String(v ?? "").split(",").map((x) => x.trim())).filter(Boolean);
  if (!a.length) return <span className="muted">–</span>;
  return <div className="list-cell">{a.slice(0, max).join(", ")}{a.length > max && <span className="muted"> +{a.length - max}</span>}</div>;
};
const text = (v: unknown) => (v === null || v === undefined || v === "" ? <span className="muted">–</span> : String(v));
const yes = (v: unknown) => (v === null || v === undefined ? "–" : v ? "Yes" : "No");

// Statuses as vCenter reports them, mapped onto VEAT's badge tones.
const STATE: Record<string, string> = {
  RUNNING: "ready", READY: "ready", CONFIGURED: "ready", ACTIVATED: "ready", ERROR: "blocked", WARNING: "review",
  CONFIGURING: "remediate", REMOVING: "remediate", DEACTIVATED: "na",
};
const State = ({ v }: { v: unknown }) => {
  const s = String(v ?? "").toUpperCase();
  if (!s) return <span className="muted">–</span>;
  return <Badge status={STATE[s] ?? "na"} text={s.charAt(0) + s.slice(1).toLowerCase()} />;
};

function svState(r: Row): { status: string; text: string } {
  if (r.config_status && r.config_status !== "RUNNING") return { status: r.config_status === "ERROR" ? "blocked" : "remediate", text: cap(r.config_status) };
  if (r.k8s_status && r.k8s_status !== "READY") return { status: r.k8s_status === "ERROR" ? "blocked" : "review", text: `Kubernetes ${r.k8s_status.toLowerCase()}` };
  return { status: "ready", text: "Running" };
}
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1).toLowerCase();
const k8s = (r: Row) => String(r.k8s_label ?? "?").split(".").slice(0, 2).join(".");

function SupervisorDrawer({ s, data, onClose }: { s: Row; data: SvData; onClose: () => void }) {
  const nets = data.networks.filter((n) => n.supervisor === s.supervisor && n.source_id === s.source_id);
  const nss = data.namespaces.filter((n) => n.supervisor === s.supervisor && n.source_id === s.source_id);
  const svcs = data.services.filter((n) => n.supervisor === s.supervisor && n.source_id === s.source_id);
  const st = svState(s);
  const facts: [string, ReactNode][] = [
    ["vCenter", s.vcenter], ["Clusters", list(s.clusters, 8)], ["Zones", text(s.zones)], ["Size", s.size ? cap(s.size) : "–"],
    ["Kubernetes", <>{text(s.k8s_version)}{s.available?.length ? <div className="sub">vCenter offers {s.available.join(", ")}</div> : null}</>],
    ["Last upgraded", text(s.last_upgraded)], ["Networking", text(s.networking)], ["Load balancer", text(s.load_balancers || s.lb)],
    ["API endpoint", <span className="mono">{text(s.api_endpoint)}</span>], ["API DNS names", list(s.api_dns_names, 4)],
    ["Control plane", <span className="mono">{s.cp_network ?? "?"} · {s.cp_start_ip ?? "?"} (+{int(s.cp_ip_count)}) · gw {s.cp_gateway ?? "?"}</span>],
    ["Service CIDR", <span className="mono">{text(s.service_cidr)}</span>],
    ...(s.pod_cidrs ? [["Pod CIDRs", <span className="mono">{s.pod_cidrs}</span>] as [string, ReactNode]] : []),
    ...(s.ingress_cidrs ? [["Ingress / egress", <span className="mono">{s.ingress_cidrs} / {text(s.egress_cidrs)}</span>] as [string, ReactNode]] : []),
    ...(s.nsx_project ? [["NSX project / profile", `${s.nsx_project} / ${s.vpc_profile ?? "?"}`] as [string, ReactNode]] : []),
    ...(s.default_private_cidrs ? [["Default private CIDRs", <span className="mono">{s.default_private_cidrs}</span>] as [string, ReactNode]] : []),
    ...(s.nsx_t0 ? [["NSX edge cluster / tier-0", `${s.nsx_edge_cluster ?? "?"} / ${s.nsx_t0}`] as [string, ReactNode]] : []),
    ...(s.dvs ? [["Distributed switch", s.dvs] as [string, ReactNode]] : []),
    ["Storage policy", text(s.cp_storage_policy)], ["Content libraries", list(s.content_libraries, 4)],
    ["vSphere Pods", yes(s.vsphere_pods)],
    ["Usage", <>CPU {pct(s.cpu_pct)} of {mhz(s.cpu_capacity_mhz)} · memory {pct(s.mem_pct)} of {mib(s.mem_capacity_mib)} · storage {pct(s.storage_pct)} of {mib(s.storage_capacity_mib)}</>],
  ];
  return (
    <Drawer title={s.supervisor} sub={<><Badge status={st.status} text={st.text} /> <span className="muted">Kubernetes {k8s(s)}</span></>} onClose={onClose}>
      <div className="stack" style={{ gap: 16 }}>
        {s.messages && <Banner kind={st.status === "ready" ? "info" : "warn"}>{s.messages}</Banner>}
        <dl className="facts">{facts.map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>)}</dl>
        {nets.length > 0 && <div><h3>Workload networks</h3><ul className="objlist">{nets.map((n) => (
          <li key={n.network}>{n.network}{n.is_primary ? " (primary)" : ""}: {n.port_group ?? n.network_provider} {n.address_ranges ?? n.ns_cidrs ?? ""}</li>))}</ul></div>}
        {nss.length > 0 && <div><h3>{plural(nss.length, "namespace")}</h3><ul className="objlist">{nss.map((n) => (
          <li key={n.namespace}>{n.namespace} · {n.config_status.toLowerCase()}{n.no_limits?.length ? ` · no ${n.no_limits.join(", ")} limit` : ""}</li>))}</ul></div>}
        {svcs.length > 0 && <div><h3>Supervisor Services</h3><ul className="objlist">{svcs.map((v) => (
          <li key={v.service_id}>{v.service} {v.installed_version}{v.pending ? ` → ${v.desired_version}` : ""}</li>))}</ul></div>}
      </div>
    </Drawer>
  );
}

function Body() {
  const pid = usePid();
  const { data, error } = useView<SvData>("supervisors");
  const [tab, setTab] = useState<TabId>("supervisors");
  const [open, setOpen] = useState<Row | null>(null);
  if (error) return <div className="page"><ErrorBox error={error} /></div>;
  if (!data) return <Loading what="Supervisors" />;
  if (!data.present) {
    return (
      <div className="page" style={{ maxWidth: 900 }}>
        <PageHead title="vSphere Supervisors and VPCs" />
        <Empty title="No Supervisor or VPC data in this project">
          RVTools exports do not carry it. Import a VEAT Collector 1.3 (or later) export to see the Supervisors, vSphere Namespaces,
          Supervisor Services, VM classes, zones, NSX projects, VPCs and IP blocks that vCenter knows about.
        </Empty>
      </div>
    );
  }
  const s = data.summary;
  const multiVc = new Set(data.supervisors.map((r) => r.vcenter)).size > 1;
  const win = data.window;
  const below = data.supervisors.filter((r) => r.window_side === "below");
  const above = data.supervisors.filter((r) => r.window_side === "above");
  const haproxy = data.supervisors.filter((r) => r.lb === "HAProxy");
  const segments = data.supervisors.filter((r) => r.network_provider === "NSXT_CONTAINER_PLUGIN");

  const svCols: Col[] = [
    { key: "supervisor", label: "Supervisor", render: (r) => <button className="link" onClick={() => setOpen(r)}><b>{r.supervisor}</b></button> },
    ...(multiVc ? [{ key: "vcenter", label: "vCenter" } as Col] : []),
    { key: "clusters", label: "Clusters", render: (r) => list(r.clusters, 3), csv: (r) => (r.clusters ?? []).join(", ") },
    { key: "state", label: "State", value: (r) => svState(r).text, render: (r) => { const x = svState(r); return <Badge status={x.status} text={x.text} />; } },
    { key: "k8s_minor", label: "Kubernetes", value: (r) => r.k8s_minor, csv: (r) => r.k8s_label,
      render: (r) => (r.in_window === false
        ? <Badge status={r.window_side === "above" ? "blocked" : "remediate"} text={`${k8s(r)} · ${r.window_side} ${win?.lowest}–${win?.highest}`} />
        : <span title={r.k8s_version}>{k8s(r)}{r.available?.length ? <span className="muted"> · {r.available.join(", ")} offered</span> : null}</span>) },
    { key: "size", label: "Size", render: (r) => (r.size ? cap(r.size) : "–") },
    { key: "networking", label: "Networking", className: "nowrap" },
    { key: "lb", label: "Load balancer", render: (r) => (r.lb === "HAProxy" ? <Badge status="review" text="HAProxy" /> : text(r.lb)) },
    { key: "namespaces", label: "Namespaces", num: true, render: (r) => <>{int(r.namespaces)}{r.ns_errors ? <span className="muted"> · {int(r.ns_errors)} in error</span> : null}</> },
    { key: "service_count", label: "Services", num: true },
    { key: "usage", label: "CPU / memory / storage", className: "nowrap", value: (r) => Math.max(r.cpu_pct ?? 0, r.mem_pct ?? 0, r.storage_pct ?? 0), csv: false,
      render: (r) => <span title="Used, of the Supervisor's capacity">{pct(r.cpu_pct)} / {pct(r.mem_pct)} / {pct(r.storage_pct)}</span> },
    { key: "cpu_pct", label: "CPU used %", hidden: true }, { key: "mem_pct", label: "Memory used %", hidden: true },
    { key: "storage_pct", label: "Storage used %", hidden: true },
    { key: "findings", label: "Findings", num: true, render: (r) => (r.findings ? <Link to={`/p/${pid}/findings`}>{int(r.findings)}</Link> : "–") },
    { key: "api_endpoint", label: "API endpoint", hidden: true }, { key: "k8s_version", label: "Kubernetes version", hidden: true },
    { key: "load_balancers", label: "Load balancers", hidden: true }, { key: "service_cidr", label: "Service CIDR", hidden: true },
    { key: "zones", label: "Zones", hidden: true }, { key: "messages", label: "Messages", hidden: true },
  ];
  const netCols: Col[] = [
    { key: "supervisor", label: "Supervisor" }, { key: "network", label: "Network", render: (r) => <><b>{r.network}</b>{r.is_primary ? <span className="muted"> · primary</span> : null}</> },
    { key: "network_provider", label: "Provider" }, { key: "port_group", label: "Port group", render: (r) => text(r.port_group) },
    { key: "address_ranges", label: "Address ranges", className: "mono", render: (r) => text(r.address_ranges) },
    { key: "gateway", label: "Gateway", className: "mono", render: (r) => text(r.gateway) },
    { key: "ns_cidrs", label: "Namespace CIDRs", className: "mono", render: (r) => text(r.ns_cidrs) },
    { key: "ingress_cidrs", label: "Ingress", className: "mono", render: (r) => text(r.ingress_cidrs) },
    { key: "egress_cidrs", label: "Egress", className: "mono", render: (r) => text(r.egress_cidrs) },
    { key: "namespaces", label: "Namespaces", className: "", render: (r) => list(r.namespaces, 3) },
  ];
  const nsCols: Col[] = [
    { key: "namespace", label: "Namespace", render: (r) => <b>{r.namespace}</b> }, { key: "supervisor", label: "Supervisor", className: "nowrap" },
    { key: "config_status", label: "Status", render: (r) => <State v={r.config_status} /> },
    { key: "cpu_used_mhz", label: "CPU used / limit", className: "nowrap", value: (r) => r.cpu_used_mhz,
      render: (r) => <>{mhz(r.cpu_used_mhz)} / {r.cpu_limit_mhz ? mhz(r.cpu_limit_mhz) : <span className="muted">no limit</span>}</> },
    { key: "mem_used_mib", label: "Memory used / limit", className: "nowrap", value: (r) => r.mem_used_mib,
      render: (r) => <>{mib(r.mem_used_mib)} / {r.mem_limit_mib ? mib(r.mem_limit_mib) : <span className="muted">no limit</span>}</> },
    { key: "storage_used_mib", label: "Storage used / limit", className: "nowrap", value: (r) => r.storage_used_mib,
      render: (r) => <>{mib(r.storage_used_mib)} / {r.storage_limit_mib ? mib(r.storage_limit_mib) : <span className="muted">no limit</span>}</> },
    { key: "vm_classes", label: "VM classes", className: "", render: (r) => list(r.vm_classes, 2) },
    { key: "network_provider", label: "Network", className: "nowrap", csv: (r) => (r.vpc ? `VPC ${r.vpc}` : r.networks),
      render: (r) => (r.vpc ? <><span className="muted">VPC</span> {r.vpc}</> : text(r.networks)) },
    { key: "zones", label: "Zones", className: "nowrap", render: (r) => text(r.zones) },
    { key: "messages", label: "Messages", className: "clip", title: (r) => r.messages ?? undefined, render: (r) => text(r.messages) },
    { key: "storage_policies", label: "Storage policies", hidden: true }, { key: "access", label: "Access", hidden: true },
    { key: "vpc_private_cidrs", label: "VPC private CIDRs", hidden: true }, { key: "cpu_limit_mhz", label: "CPU limit MHz", hidden: true },
    { key: "mem_limit_mib", label: "Memory limit MiB", hidden: true }, { key: "storage_limit_mib", label: "Storage limit MiB", hidden: true },
  ];
  const svcCols: Col[] = [
    { key: "service", label: "Service", render: (r) => <b>{r.service}</b> }, { key: "supervisor", label: "Supervisor", render: (r) => text(r.supervisor ?? "not installed") },
    { key: "state", label: "State", render: (r) => <State v={r.state} /> },
    { key: "installed_version", label: "Installed", className: "mono", render: (r) => text(r.installed_version) },
    { key: "desired_version", label: "Desired", className: "mono", render: (r) => (r.pending ? <Badge status="review" text={r.desired_version} /> : text(r.desired_version)) },
    { key: "config_status", label: "Config status", render: (r) => <State v={r.config_status} /> },
    { key: "versions", label: "Registered versions", className: "", render: (r) => list(r.versions, 3) },
    { key: "service_id", label: "Service ID", hidden: true },
  ];
  const classCols: Col[] = [
    { key: "vm_class", label: "VM class", render: (r) => <b>{r.vm_class}</b> }, { key: "vcpus", label: "vCPU", num: true },
    { key: "memory_mib", label: "Memory", num: true, render: (r) => mib(r.memory_mib) },
    { key: "cpu_reservation_pct", label: "CPU reserved", num: true, render: (r) => pct(r.cpu_reservation_pct) },
    { key: "mem_reservation_pct", label: "Memory reserved", num: true, render: (r) => pct(r.mem_reservation_pct) },
    { key: "vgpu_profiles", label: "vGPU", render: (r) => text(r.vgpu_profiles) },
    { key: "dpio_devices", label: "DirectPath I/O", render: (r) => text(r.dpio_devices) },
    { key: "vms", label: "VMs", num: true }, { key: "namespaces", label: "Namespaces", className: "", render: (r) => list(r.namespaces, 3) },
  ];
  const zoneCols: Col[] = [
    { key: "zone", label: "Zone", render: (r) => <b>{r.zone}</b> }, { key: "clusters", label: "Clusters", className: "", render: (r) => list(r.clusters) },
    { key: "supervisors", label: "Supervisors", className: "", render: (r) => list(r.supervisors) },
    { key: "namespaces", label: "Namespaces", className: "", render: (r) => list(r.namespaces) }, { key: "description", label: "Description" },
  ];
  const projCols: Col[] = [
    { key: "project", label: "Project", render: (r) => <><b>{r.project}</b>{r.is_default ? <span className="muted"> · default</span> : null}</> },
    { key: "gateways", label: "Gateways" }, { key: "edge_clusters", label: "Edge clusters" },
    { key: "external_ip_blocks", label: "External IP blocks", className: "mono" },
    { key: "vpc_profiles", label: "Connectivity profiles" }, { key: "vpcs", label: "VPCs", className: "", render: (r) => list(r.vpcs, 4) },
    { key: "nsx_path", label: "NSX path", hidden: true },
  ];
  const vpcCols: Col[] = [
    { key: "vpc", label: "VPC", render: (r) => <b>{r.vpc}</b> }, { key: "project", label: "Project" },
    { key: "vpc_profile", label: "Connectivity profile" }, { key: "private_cidrs", label: "Private CIDRs", className: "mono" },
    { key: "subnets", label: "Subnets", className: "", render: (r) => list(r.subnets, 4) },
    { key: "namespaces", label: "Namespaces", className: "", render: (r) => list(r.namespaces, 3) }, { key: "nsx_path", label: "NSX path", hidden: true },
  ];
  const profCols: Col[] = [
    { key: "profile", label: "Profile", render: (r) => <><b>{r.profile}</b>{r.is_default ? <span className="muted"> · default</span> : null}</> },
    { key: "project", label: "Project" }, { key: "network_stack", label: "Network stack", render: (r) => text(r.network_stack && cap(r.network_stack)) },
    { key: "transit_gateway", label: "Transit gateway", className: "mono clip", title: (r) => r.transit_gateway ?? undefined },
    { key: "external_ip_blocks", label: "External IP blocks", className: "mono" }, { key: "private_tgw_ip_blocks", label: "Private TGW IP blocks", className: "mono" },
  ];
  const blockCols: Col[] = [
    { key: "ip_block", label: "IP block", render: (r) => <b>{r.ip_block}</b> }, { key: "project", label: "Project" }, { key: "kind", label: "Kind" },
    { key: "cidrs", label: "CIDRs", className: "mono", render: (r) => text(r.cidrs || r.ranges) },
    { key: "used_pct", label: "Used", render: (r) => <Meter value={r.used_pct} warn={80} crit={95} text={`${int(r.used_ips)} of ${int(r.total_ips)}`} /> },
    { key: "available_ranges", label: "Available ranges", className: "mono", render: (r) => list(r.available_ranges, 2) },
    { key: "vpc_profiles", label: "Connectivity profiles", className: "", render: (r) => list(r.vpc_profiles, 3) },
    { key: "used_ips", label: "Used IPs", hidden: true }, { key: "available_ips", label: "Available IPs", hidden: true },
  ];
  const ROLE: Record<string, string> = { internal: "Internal", routed: "Routed", workload: "Workload network", control: "Control plane" };
  const rangeCols: Col[] = [
    { key: "range", label: "Range", className: "mono", render: (r) => <b>{r.range}</b> },
    { key: "kind", label: "What" }, { key: "owner", label: "Owner", render: (r) => <>{r.owner_kind} <b>{r.owner}</b></> },
    { key: "role", label: "Reach", render: (r) => <span title="Internal ranges stay inside the Supervisor or VPC; routed ranges are reachable from the physical network">{ROLE[r.role] ?? r.role}</span> },
    { key: "size", label: "Addresses", num: true, render: (r) => int(r.size) },
    { key: "datacenter", label: "Datacenter", render: (r) => text(r.datacenter) },
  ];

  const tabs: { key: TabId; label: string; count?: number }[] = [
    { key: "supervisors", label: "Supervisors", count: data.supervisors.length },
    { key: "networks", label: "Networks", count: data.networks.length },
    { key: "namespaces", label: "Namespaces", count: data.namespaces.length },
    { key: "services", label: "Services", count: data.services.length },
    { key: "classes", label: "VM classes", count: data.vm_classes.length },
    ...(data.zones.length ? [{ key: "zones" as TabId, label: "Zones", count: data.zones.length }] : []),
    ...(data.projects.length || data.vpcs.length ? [{ key: "vpcs" as TabId, label: "NSX projects & VPCs", count: data.vpcs.length }] : []),
    ...(data.ip_blocks.length ? [{ key: "blocks" as TabId, label: "IP blocks", count: data.ip_blocks.length }] : []),
    { key: "ranges", label: "IP ranges", count: data.ranges.length },
  ];

  return (
    <div className="page">
      <PageHead title="vSphere Supervisors and VPCs"
        sub="What vCenter knows about its Supervisors and the NSX VPCs it shows, from the VEAT Collector export (vCenter's vSphere Automation API; nothing signs in to a Supervisor or to NSX)." />
      <div className="stack">
        <div className="grid gauto">
          <Tile label="Supervisors" value={int(s.supervisors)} foot={`${plural(s.clusters, "cluster")}${s.zonal ? ` · ${int(s.zonal)} zonal` : ""}${s.unhealthy ? ` · ${int(s.unhealthy)} not healthy` : ""}`} />
          <Tile label="Kubernetes" value={(s.kubernetes ?? []).join(", ") || "–"}
            foot={win ? `vCenter ${win.release} supports ${win.lowest}–${win.highest}` : undefined} />
          <Tile label="vSphere Namespaces" value={int(s.namespaces)} foot={`${int(s.namespace_errors)} in error · ${int(s.namespaces_without_limits)} without limits`} />
          <Tile label="Supervisor Services" value={int(s.services)} foot={`${int(s.services_pending)} upgrade(s) pending`} />
          <Tile label="VM classes" value={int(s.vm_classes)} foot={s.zones ? plural(s.zones, "vSphere Zone") : "No vSphere Zones"} />
          <Tile label="NSX VPCs" value={int(s.vpcs)}
            foot={s.projects || s.ip_blocks ? `${plural(s.projects, "project")} · ${plural(s.ip_blocks, "IP block")}${s.ip_block_max_pct !== null ? `, up to ${pct(s.ip_block_max_pct)} used` : ""}` : "vCenter 9.0 or later"} />
        </div>
        {below.length > 0 && win && (
          <Banner kind="warn">
            {below.map((r) => `${r.supervisor} (Kubernetes ${k8s(r)})`).join(", ")}: below Kubernetes {win.lowest}–{win.highest}, what vCenter {win.release} supports.
            The vCenter upgrade is blocked until {below.length === 1 ? "it is" : "they are"} upgraded, one minor version at a time.{" "}
            <Link to={`/p/${pid}/readiness`}>VCF 9.1 readiness</Link>
          </Banner>
        )}
        {above.length > 0 && win && (
          <Banner kind="crit">
            {above.map((r) => `${r.supervisor} (Kubernetes ${k8s(r)})`).join(", ")}: newer than vCenter {win.release} supports ({win.lowest}–{win.highest}).
            A Supervisor cannot be downgraded, so target a later VCF 9.1 release.{" "}
            <Link to={`/p/${pid}/readiness`}>VCF 9.1 readiness</Link>
          </Banner>
        )}
        {haproxy.length > 0 && <Banner kind="warn"><b>{haproxy.map((r) => r.supervisor).join(", ")}</b>: {data.notes.haproxy}</Banner>}
        {segments.length > 0 && <Banner><b>{segments.map((r) => r.supervisor).join(", ")}</b>: {data.notes.nsx_segments}</Banner>}
        <Tabs value={tab} onChange={setTab} tabs={tabs} />
        {tab === "supervisors" && (
          <Card title="Supervisors" hint="Click a Supervisor for its control plane, networks, namespaces and services" flush>
            <DataTable rows={data.supervisors} cols={svCols} rowKey={(r) => `${r.source_id}|${r.supervisor}`} csv="supervisors" search />
          </Card>
        )}
        {tab === "networks" && (
          <Card title="Workload networks" hint="VDS port groups with their address ranges, or NSX namespace networks with their CIDRs" flush>
            <DataTable rows={data.networks} cols={netCols} rowKey={(r) => `${r.source_id}|${r.supervisor}|${r.network}`} csv="supervisor-workload-networks" search
              empty="No workload networks (NSX VPC networking has none)." />
          </Card>
        )}
        {tab === "namespaces" && (
          <Card title="vSphere Namespaces" hint="Usage against the namespace's resource limits (no limit: it can take the whole Supervisor)" flush>
            <DataTable rows={data.namespaces} cols={nsCols} rowKey={(r) => `${r.source_id}|${r.namespace}`} csv="vsphere-namespaces" search />
          </Card>
        )}
        {tab === "services" && (
          <Card title="Supervisor Services" hint="Per Supervisor; a desired version that differs from the installed one is an unfinished upgrade" flush>
            <DataTable rows={data.services} cols={svcCols} rowKey={(r, i) => `${r.source_id}|${r.service_id}|${r.supervisor}|${i}`} csv="supervisor-services" search />
          </Card>
        )}
        {tab === "classes" && (
          <Card title="VM classes" flush>
            <DataTable rows={data.vm_classes} cols={classCols} rowKey={(r) => `${r.source_id}|${r.vm_class}`} csv="vm-classes" search />
          </Card>
        )}
        {tab === "zones" && (
          <Card title="vSphere Zones" flush>
            <DataTable rows={data.zones} cols={zoneCols} rowKey={(r) => `${r.source_id}|${r.zone}`} csv="vsphere-zones" />
          </Card>
        )}
        {tab === "vpcs" && (data.projects.length || data.vpcs.length ? (
          <>
            <Card title="NSX projects" flush>
              <DataTable rows={data.projects} cols={projCols} rowKey={(r) => `${r.source_id}|${r.project}`} csv="nsx-projects" />
            </Card>
            <Card title="VPCs" flush>
              <DataTable rows={data.vpcs} cols={vpcCols} rowKey={(r) => `${r.source_id}|${r.project}|${r.vpc}`} csv="nsx-vpcs" search />
            </Card>
            {data.subnets.length > 0 && (
              <Card title="VPC subnets" flush>
                <DataTable rows={data.subnets} cols={[{ key: "subnet", label: "Subnet", render: (r) => <b>{r.subnet}</b> }, { key: "vpc", label: "VPC" },
                  { key: "project", label: "Project" }, { key: "external_id", label: "NSX path", className: "mono clip", title: (r) => r.external_id ?? undefined }]}
                  rowKey={(r) => `${r.source_id}|${r.vpc_id}|${r.subnet}`} csv="nsx-vpc-subnets" />
              </Card>
            )}
            {data.profiles.length > 0 && (
              <Card title="VPC connectivity profiles" flush>
                <DataTable rows={data.profiles} cols={profCols} rowKey={(r) => `${r.source_id}|${r.project}|${r.profile}`} csv="nsx-vpc-connectivity-profiles" />
              </Card>
            )}
          </>
        ) : <Empty title="No NSX projects or VPCs">vCenter shows NSX projects and VPCs from vSphere 9.0; this export has none.</Empty>)}
        {tab === "blocks" && (
          <Card title="NSX IP blocks" hint="External and private transit gateway blocks with their usage as NSX reports it" flush>
            <DataTable rows={data.ip_blocks} cols={blockCols} rowKey={(r) => `${r.source_id}|${r.project}|${r.kind}|${r.ip_block}`} csv="nsx-ip-blocks"
              empty="No IP blocks (vSphere 9.0 or later with NSX VPCs)." />
          </Card>
        )}
        {tab === "ranges" && (
          <Card title="Address ranges" hint={<>Every IPv4 range the Supervisors and VPCs use. Overlaps with VLAN and VMkernel subnets are under <Link to={`/p/${pid}/networking`}>Networking</Link> › Conflicts.</>} flush>
            <DataTable rows={data.ranges} cols={rangeCols} rowKey={(r, i) => `${r.source_id}|${r.owner}|${r.kind}|${r.range}|${i}`} csv="supervisor-vpc-ranges" search />
          </Card>
        )}
      </div>
      {open && <SupervisorDrawer s={open} data={data} onClose={() => setOpen(null)} />}
    </div>
  );
}

export default function Supervisors() {
  return <NeedsData><Body /></NeedsData>;
}
