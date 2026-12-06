import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { Row } from "../api";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, ErrorBox, Loading, PageHead, Segmented, Spinner, Tabs, Tile, useStored } from "../components/ui";
import { int, pct } from "../format";
import { usePid } from "../hooks";

const PREFIXES = [16, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28];

type Tab = "vlans" | "portgroups" | "ranges" | "vmkernel" | "conflicts";

interface NetData {
  prefix: number;
  summary: Record<string, number>;
  vlans: Row[];
  port_groups: Row[];
  subnets: Row[];
  vmkernel: { networks: Row[]; adapters: Row[] };
  conflicts: Row[];
}

interface Filters { q: string; vcenter: string; datacenter: string }
const NONE: Filters = { q: "", vcenter: "", datacenter: "" };

const SEVERITY_TONE: Record<string, string> = { conflict: "blocked", warning: "review", info: "neutral" };
const SEVERITY_RANK: Record<string, number> = { conflict: 0, warning: 1, info: 2 };
const VLAN_TYPE: Record<string, string> = {
  access: "VLAN", untagged: "Untagged", trunk: "Trunk", none: "No VLAN", pvlan: "Private VLAN", uplink: "Uplinks", other: "Other",
};

const list = (v: unknown, max = 6): ReactNode => {
  const a = (Array.isArray(v) ? v : []).filter((x) => x !== null && x !== undefined && x !== "");
  if (!a.length) return <span className="muted">–</span>;
  return <div className="list-cell">{a.slice(0, max).join(", ")}{a.length > max && <span className="muted"> +{a.length - max} more</span>}</div>;
};
const subnets = (v: unknown, max = 6): ReactNode => {
  const a = (Array.isArray(v) ? v : []) as string[];
  if (!a.length) return <span className="muted">–</span>;
  return <div className="subnet-list">{a.slice(0, max).map((s) => <span key={s}>{s}</span>)}{a.length > max && <span className="muted">+{a.length - max}</span>}</div>;
};

function useMatch(f: Filters) {
  return useMemo(() => {
    const q = f.q.trim().toLowerCase();
    return (r: Row, names: unknown[]) => {
      if (f.vcenter && r.vcenter !== undefined && r.vcenter !== f.vcenter) return false;
      if (f.datacenter) {
        const dcs = Array.isArray(r.datacenters) ? r.datacenters : String(r.datacenter ?? "").split(", ");
        if (!dcs.includes(f.datacenter)) return false;
      }
      return !q || names.some((n) => {
        if (n === null || n === undefined) return false;
        return (Array.isArray(n) ? n.join(" ") : String(n)).toLowerCase().includes(q);
      });
    };
  }, [f]);
}

// ---- tabs -----------------------------------------------------------------------------------------------------

function Vlans({ rows, multiVc }: { rows: Row[]; multiVc: boolean }) {
  const cols: Col[] = [
    { key: "vlan_id", label: "VLAN", num: true, render: (v) => <b>{v.vlan_id}</b> },
    { key: "datacenter", label: "Datacenter", className: "nowrap" },
    { key: "vcenter", label: "vCenter", hidden: !multiVc },
    { key: "port_groups", label: "Port groups", className: "", render: (v) => list(v.port_groups, 4) },
    { key: "switches", label: "Switches", className: "", render: (v) => list(v.switches, 3) },
    { key: "clusters", label: "Clusters", className: "", render: (v) => list(v.clusters, 4) },
    { key: "vms", label: "VMs", num: true, render: (v) => (v.vms ? <>{int(v.vms)}{v.vms_on !== v.vms && <span className="muted"> ({int(v.vms_on)} on)</span>}</> : "–") },
    { key: "vm_nics", label: "VM NICs", num: true, render: (v) => (v.vm_nics ? int(v.vm_nics) : "–") },
    { key: "vmks", label: "VMkernel", num: true, render: (v) => (v.vmks ? int(v.vmks) : "–") },
    { key: "ips", label: "IPs", num: true, render: (v) => (v.ips ? int(v.ips) : "–") },
    { key: "subnets", label: "Subnets", className: "", render: (v) => subnets(v.subnets, 4) },
    { key: "in_use", label: "In use", value: (v) => (v.in_use ? "Yes" : "No"), render: (v) => (v.in_use ? "" : <Badge status="neutral" text="Not in use" />) },
  ];
  return (
    <Card title="VLANs in use" flush
      hint="Access VLANs of distributed and standard port groups, per datacenter (the same VLAN id in two sites is two networks). Subnets: VM addresses at the chosen prefix, VMkernel subnets as configured.">
      <DataTable rows={rows} cols={cols} rowKey={(v) => `${v.vcenter}|${v.datacenter}|${v.vlan_id}`} csv="network-vlans" search maxHeight="calc(100vh - 400px)" />
    </Card>
  );
}

function PortGroups({ rows, multiVc }: { rows: Row[]; multiVc: boolean }) {
  const [show, setShow] = useState<"all" | "used" | "unused" | "trunk" | "none">("all");
  const shown = rows.filter((p) => show === "all" ? !p.is_uplink : show === "used" ? p.vm_nics || p.vmks
    : show === "unused" ? !p.is_uplink && !p.vm_nics && !p.vmks : show === "trunk" ? p.vlan_type === "trunk" || p.is_uplink : p.vlan_type === "none");
  const security = (p: Row) => [p.promiscuous && "Promiscuous", p.forged_transmits && "Forged transmits", p.mac_changes && "MAC changes"].filter(Boolean).join(", ");
  const cols: Col[] = [
    { key: "port_group", label: "Port group", render: (p) => <b>{p.port_group}</b> },
    { key: "switch", label: "Switch", className: "nowrap", render: (p) => <>{p.switch} <span className="muted">· {p.switch_type}</span></> },
    { key: "vlan_label", label: "VLAN", className: "nowrap", value: (p) => p.vlan_id ?? p.vlan_label,
      render: (p) => (p.vlan_variants > 1 ? <span title={p.vlan_values.join(", ")}><Badge status="review" text={p.vlan_values.join(" / ")} /></span> : p.vlan_label) },
    { key: "vlan_type", label: "Type", render: (p) => VLAN_TYPE[p.vlan_type] ?? p.vlan_type },
    { key: "clusters", label: "Clusters", className: "", render: (p) => list(p.clusters, 3) },
    { key: "hosts", label: "Hosts", num: true, render: (p) => int(p.hosts) },
    { key: "vms", label: "VMs", num: true, render: (p) => (p.vms ? int(p.vms) : "–") },
    { key: "vm_nics", label: "VM NICs", num: true, render: (p) => (p.vm_nics ? int(p.vm_nics) : "–") },
    { key: "vmks", label: "VMkernel", num: true, render: (p) => (p.vmks ? <>{int(p.vmks)} <span className="muted">{(p.traffic ?? []).join(", ")}</span></> : "–") },
    { key: "ips", label: "IPs", num: true, render: (p) => (p.ips ? int(p.ips) : "–") },
    { key: "subnets", label: "Subnets", className: "", render: (p) => subnets(p.subnets, 3) },
    { key: "security", label: "Security exceptions", value: (p) => security(p) || null, className: "nowrap",
      render: (p) => (security(p) ? <span className="tone-serious" style={{ fontSize: 12 }}>{security(p)}</span> : "") },
    { key: "switch_mtu", label: "Switch MTU", num: true, render: (p) => int(p.switch_mtu) },
    { key: "datacenter", label: "Datacenter", className: "nowrap" },
    { key: "vcenter", label: "vCenter", hidden: !multiVc },
    { key: "active_uplink", label: "Active uplinks", hidden: true }, { key: "standby_uplink", label: "Standby uplinks", hidden: true },
    { key: "policy", label: "Teaming policy", hidden: true },
  ];
  return (
    <Card title="Port groups" flush
      hint="Distributed port groups once per switch; standard port groups once per cluster (they are defined host by host, so a VLAN that differs between hosts is flagged).">
      <DataTable rows={shown} cols={cols} rowKey={(p) => p.pg_key} csv="network-port-groups" search maxHeight="calc(100vh - 400px)"
        toolbar={<select className="input sm" value={show} onChange={(e) => setShow(e.target.value as typeof show)} aria-label="Show">
          <option value="all">All port groups</option><option value="used">In use</option><option value="unused">Unused</option>
          <option value="trunk">Trunks and uplinks</option><option value="none">No VLAN (overlay / NSX)</option>
        </select>} />
    </Card>
  );
}

const SV_KINDS = new Set(["Supervisor", "VPC", "IP block"]);
const REACH: Record<string, string> = { internal: "internal", routed: "routed", workload: "workload network", control: "control plane" };

function Ranges({ rows, prefix }: { rows: Row[]; prefix: number }) {
  const hasSv = rows.some((r) => SV_KINDS.has(r.kind));
  const [kind, setKind] = useState<"all" | "VMs" | "VMkernel" | "sv">("all");
  const shown = rows.filter((r) => kind === "all" || (kind === "sv" ? SV_KINDS.has(r.kind) : r.kind === kind));
  const seen = (r: Row) => (r.kind === "VMs" ? <>VMs <span className="muted" title="Inferred from the VM addresses">/{prefix}</span></>
    : SV_KINDS.has(r.kind) ? <span title={`${r.detail} (${REACH[r.role] ?? r.role})`}>{r.kind} <b>{r.owner}</b></span> : "VMkernel");
  const cols: Col[] = [
    { key: "subnet", label: "Subnet", value: (r) => r.net_int, csv: (r) => r.subnet, render: (r) => <b className="mono">{r.subnet}</b> },
    { key: "kind", label: "Seen on", className: "nowrap", csv: (r) => (r.owner ? `${r.kind} ${r.owner}` : r.kind), render: seen },
    { key: "scope", label: "Scope", render: (r) => (r.scope === "public" ? <Badge status="review" text="Public" /> : <span className="sub">{r.scope.charAt(0).toUpperCase() + r.scope.slice(1)}</span>) },
    { key: "ips", label: "Addresses used", num: true, render: (r) => int(r.ips) },
    { key: "used_pct", label: "Of usable", num: true, render: (r) => <span title={`${int(r.ips)} of ${int(r.usable)} usable addresses`}>{pct(r.used_pct)}</span> },
    { key: "first", label: "First", className: "mono" }, { key: "last", label: "Last", className: "mono" },
    { key: "vlans", label: "VLANs", className: "",
      render: (r) => ((r.vlan_ids ?? []).length > 1 ? <Badge status="review" text={(r.vlans ?? []).join(", ")} /> : list(r.vlans, 4)) },
    { key: "port_groups", label: "Port groups", className: "", render: (r) => list(r.port_groups, 3) },
    { key: "vms", label: "VMs / hosts", num: true, value: (r) => r.vms ?? r.hosts,
      render: (r) => (r.kind === "VMs" ? int(r.vms) : r.kind === "VMkernel" ? `${int(r.hosts)} hosts` : "–") },
    { key: "gateways", label: "Gateway", className: "mono", render: (r) => list(r.gateways, 2) },
    { key: "traffic", label: "Traffic", render: (r) => (SV_KINDS.has(r.kind)
      ? <div className="list-cell">{r.detail}{r.role === "internal" || r.role === "routed" ? <span className="muted"> · {r.role}</span> : null}</div>
      : list(r.traffic, 3)),
      csv: (r) => (SV_KINDS.has(r.kind) ? `${r.detail} (${REACH[r.role] ?? r.role})` : (r.traffic ?? []).join("; ")) },
    { key: "datacenters", label: "Datacenters", className: "", render: (r) => list(r.datacenters, 3) },
    { key: "clusters", label: "Clusters", className: "", render: (r) => list(r.clusters, 3) },
  ];
  const options: { key: "all" | "VMs" | "VMkernel" | "sv"; label: string }[] = [
    { key: "all", label: "All" }, { key: "VMs", label: "VMs" }, { key: "VMkernel", label: "VMkernel" },
    ...(hasSv ? [{ key: "sv" as const, label: "Supervisors & VPCs" }] : []),
  ];
  return (
    <Card title="IP ranges in use" flush
      hint={`VM subnets are inferred from the addresses VMware Tools reports, at /${prefix} (RVTools has no VM netmask: change the prefix above to match your addressing plan). VMkernel subnets use the configured mask.${hasSv ? " Supervisor and VPC ranges are as vCenter reports them." : ""}`}>
      <DataTable rows={shown} cols={cols} rowKey={(r, i) => `${r.kind}|${r.owner ?? ""}|${r.detail ?? ""}|${r.subnet}|${i}`} csv={`network-ip-ranges-${prefix}`} search maxHeight="calc(100vh - 400px)"
        toolbar={<Segmented label="Seen on" value={kind} onChange={setKind} options={options} />} />
    </Card>
  );
}

function Vmkernel({ data, multiVc, pid }: { data: NetData["vmkernel"]; multiVc: boolean; pid: string }) {
  const [view, setView] = useState<"networks" | "adapters">("networks");
  const mtuCell = (mtus: number[], sw: number | null) => {
    const over = sw && mtus.some((m) => m > sw);
    const text = mtus.join(" / ") || "–";
    return over ? <Badge status="blocked" text={`${text} > switch ${sw}`} /> : mtus.length > 1 ? <Badge status="review" text={text} /> : text;
  };
  const netCols: Col[] = [
    { key: "cluster", label: "Cluster", render: (g) => (g.cluster === "(standalone)" ? <span className="muted">Standalone hosts</span>
      : <Link to={`/p/${pid}/clusters/${g.source_id}/${encodeURIComponent(g.cluster)}`}><b>{g.cluster}</b></Link>) },
    { key: "port_group", label: "Port group" },
    { key: "traffic", label: "Traffic", render: (g) => (g.traffic ?? []).join(", ") },
    { key: "hosts", label: "Hosts", num: true, render: (g) => int(g.hosts) },
    { key: "devices", label: "Adapters", render: (g) => (g.devices ?? []).join(", ") },
    { key: "subnets", label: "Subnet", className: "", render: (g) => ((g.subnets ?? []).length > 1 ? <Badge status="review" text={g.subnets.join(", ")} /> : subnets(g.subnets)) },
    { key: "range", label: "Addresses", className: "mono" },
    { key: "gateways", label: "Gateway", className: "mono", render: (g) => ((g.gateways ?? []).length > 1 ? <Badge status="review" text={g.gateways.join(", ")} /> : list(g.gateways)) },
    { key: "mtus", label: "MTU", value: (g) => (g.mtus ?? []).join(" / "), render: (g) => mtuCell(g.mtus ?? [], g.switch_mtu) },
    { key: "switch_mtu", label: "Switch MTU", num: true, render: (g) => int(g.switch_mtu) },
    { key: "vlans", label: "VLAN", render: (g) => list(g.vlans, 3) },
    { key: "dhcp", label: "DHCP", num: true, render: (g) => (g.dhcp ? int(g.dhcp) : "–") },
    { key: "switch", label: "Switch", render: (g) => (g.switch ? <>{g.switch} <span className="muted">· {g.switch_type}</span></> : "–") },
    { key: "datacenter", label: "Datacenter", className: "nowrap" },
    { key: "vcenter", label: "vCenter", hidden: !multiVc },
  ];
  const adCols: Col[] = [
    { key: "host", label: "Host", render: (a) => <b>{a.host}</b> },
    { key: "device", label: "Adapter" }, { key: "cluster", label: "Cluster" }, { key: "port_group", label: "Port group" },
    { key: "traffic", label: "Traffic" }, { key: "ip", label: "IP", className: "mono" }, { key: "network", label: "Subnet", className: "mono" },
    { key: "gateway", label: "Gateway", className: "mono" },
    { key: "mtu", label: "MTU", num: true, render: (a) => (a.switch_mtu && a.mtu > a.switch_mtu ? <Badge status="blocked" text={`${a.mtu} > ${a.switch_mtu}`} /> : int(a.mtu)) },
    { key: "vlan_label", label: "VLAN" }, { key: "dhcp", label: "DHCP", value: (a) => (a.dhcp ? "Yes" : "No") },
    { key: "switch", label: "Switch" }, { key: "mac", label: "MAC", hidden: true }, { key: "subnet_mask", label: "Mask", hidden: true },
    { key: "datacenter", label: "Datacenter", className: "nowrap" },
  ];
  return (
    <Card title="VMkernel networks" flush
      hint="One row per cluster and port group. Traffic type is read from the port group name (RVTools does not export the enabled services).">
      {view === "networks"
        ? <DataTable rows={data.networks} cols={netCols} rowKey={(g) => `${g.source_id}|${g.cluster}|${g.port_group}`} csv="network-vmkernel" search
            maxHeight="calc(100vh - 400px)" toolbar={<Segmented label="View" value={view} onChange={setView}
              options={[{ key: "networks", label: "Networks" }, { key: "adapters", label: "Adapters" }]} />} />
        : <DataTable rows={data.adapters} cols={adCols} rowKey={(a) => `${a.source_id}|${a.host}|${a.device}`} csv="network-vmkernel-adapters" search
            maxHeight="calc(100vh - 400px)" toolbar={<Segmented label="View" value={view} onChange={setView}
              options={[{ key: "networks", label: "Networks" }, { key: "adapters", label: "Adapters" }]} />} />}
    </Card>
  );
}

function Conflicts({ rows }: { rows: Row[] }) {
  const [sev, setSev] = useState<"all" | "conflict" | "warning" | "info">("all");
  const shown = rows.filter((c) => sev === "all" || c.severity === sev);
  const cols: Col[] = [
    { key: "severity", label: "Severity", value: (c) => SEVERITY_RANK[c.severity], csv: (c) => c.severity,
      render: (c) => <Badge status={SEVERITY_TONE[c.severity]} text={c.severity.charAt(0).toUpperCase() + c.severity.slice(1)} /> },
    { key: "title", label: "Issue", render: (c) => <b>{c.title}</b> },
    { key: "object", label: "Object", className: "mono" },
    { key: "detail", label: "Detail", className: "", render: (c) => <div className="list-cell" style={{ maxWidth: 560, minWidth: 320 }}>{c.detail}</div> },
    { key: "datacenter", label: "Datacenter", className: "nowrap" },
    { key: "cluster", label: "Cluster", className: "nowrap" },
    { key: "kind", label: "Check", hidden: true }, { key: "port_groups", label: "Port groups", hidden: true }, { key: "vlans", label: "VLANs", hidden: true },
  ];
  const n = (s: string) => rows.filter((c) => c.severity === s).length;
  return (
    <Card title="Overlaps and conflicts" flush
      hint="Duplicate addresses, subnets on several VLANs, addresses in another VLAN's range, link-local addresses, port groups whose VLAN differs between hosts, VMkernel MTU, gateway and subnet mismatches, and Supervisor or VPC ranges that overlap each other or the networks in use.">
      <DataTable rows={shown} cols={cols} rowKey={(c, i) => `${c.kind}|${c.object}|${i}`} csv="network-conflicts" search maxHeight="calc(100vh - 400px)"
        initialSort={{ key: "severity", dir: "asc" }} empty="No conflicts found."
        toolbar={<Segmented label="Severity" value={sev} onChange={setSev} options={[
          { key: "all", label: `All ${rows.length}` }, { key: "conflict", label: `Conflicts ${n("conflict")}` },
          { key: "warning", label: `Warnings ${n("warning")}` }, { key: "info", label: `Info ${n("info")}` }]} />} />
    </Card>
  );
}

// ---- page -----------------------------------------------------------------------------------------------------

function NetworkingBody() {
  const pid = usePid();
  const [tab, setTab] = useStored<Tab>(`veat.net.tab.${pid}`, "vlans");
  const [stored, setPrefix] = useStored<unknown>(`veat.net.prefix.${pid}`, 24);
  const prefix = PREFIXES.includes(stored as number) ? (stored as number) : 24;   // a stored value the API refuses falls back to /24
  const [f, setF] = useState<Filters>(NONE);
  const match = useMatch(f);
  const { data, error, isFetching } = useQuery({
    queryKey: ["view", pid, `networking?prefix=${prefix}`],
    queryFn: () => api.get<NetData>(`/projects/${pid}/networking?prefix=${prefix}`),
    placeholderData: keepPreviousData,
  });

  const v = useMemo(() => {
    if (!data) return null;
    return {
      vlans: data.vlans.filter((r) => match(r, [r.vlan_id, r.port_groups, r.switches, r.clusters, r.subnets])),
      port_groups: data.port_groups.filter((r) => match(r, [r.port_group, r.switch, r.vlan_label, r.clusters, r.subnets])),
      subnets: data.subnets.filter((r) => match(r, [r.subnet, r.vlans, r.port_groups, r.clusters, r.gateways, r.traffic, r.owner])),
      vmkernel: {
        networks: data.vmkernel.networks.filter((r) => match(r, [r.cluster, r.port_group, r.traffic, r.subnets, r.gateways, r.switch])),
        adapters: data.vmkernel.adapters.filter((r) => match(r, [r.host, r.cluster, r.port_group, r.ip, r.network, r.traffic])),
      },
      conflicts: data.conflicts.filter((r) => match(r, [r.title, r.object, r.detail, r.cluster, r.port_groups])),
    };
  }, [data, match]);

  if (error) return <div className="page"><ErrorBox error={error} /></div>;
  if (!data || !v) return <Loading what="Networking" />;
  const s = data.summary;
  const vcenters = [...new Set(data.port_groups.map((p) => p.vcenter as string))].filter(Boolean).sort();
  const dcs = [...new Set(data.port_groups.filter((p) => !f.vcenter || p.vcenter === f.vcenter).map((p) => p.datacenter as string))].filter(Boolean).sort();
  const multiVc = vcenters.length > 1;
  const active = f.q || f.vcenter || f.datacenter;

  return (
    <div className="page">
      <PageHead title="Networking"
        sub="VLANs, port groups, IP ranges and VMkernel networks in use, from the vNetwork, dvPort, vPort and vSC_VMK tabs (and the Supervisor and VPC tabs of VEAT Collector exports), with the overlaps and conflicts between them.">
        {isFetching && <Spinner />}
      </PageHead>
      <div className="stack">
        <div className="grid gauto">
          <Tile label="VLANs in use" value={int(s.vlans_in_use)}
            foot={`${s.vlans_in_use !== s.vlans ? `${int(s.vlans)} configured · ` : ""}${int(data.vlans.length)} across datacenters`} />
          <Tile label="Port groups" value={int(s.port_groups)} foot={`${int(s.port_groups_unused)} unused · ${int(s.trunks)} trunk · ${int(s.no_vlan)} without VLAN`} />
          <Tile label="IP ranges" value={int(s.subnets + s.vmk_subnets + (s.sv_ranges ?? 0))}
            foot={`${int(s.subnets)} VM subnets at /${data.prefix} · ${int(s.vmk_subnets)} VMkernel${s.sv_ranges ? ` · ${int(s.sv_ranges)} Supervisor/VPC` : ""}`} />
          <Tile label="IP addresses" value={int(s.ips)} foot={`on ${int(s.vms_with_ip)} VMs · ${int(s.vmks)} VMkernel adapters`} />
          <Tile label="Conflicts" value={int(s.conflict)} foot={`${int(s.warning)} warnings · ${int(s.info)} info`} />
        </div>
        {s.conflict > 0 && tab !== "conflicts" && (
          <Banner kind="crit">
            {int(s.conflict)} network conflict{s.conflict !== 1 ? "s" : ""} (duplicate addresses, MTU mismatches or overlapping Supervisor ranges).{" "}
            <a href="#" onClick={(e) => { e.preventDefault(); setTab("conflicts"); }}>Review them</a>.
          </Banner>
        )}
        <div className="filterbar no-print" role="search" style={{ marginBottom: 0 }}>
          <input className="input sm" style={{ width: 260 }} placeholder="Search VLAN, port group, subnet, cluster…" value={f.q}
            onChange={(e) => setF({ ...f, q: e.target.value })} aria-label="Search" />
          {multiVc && (
            <label>vCenter
              <select className="input sm" value={f.vcenter} onChange={(e) => setF({ ...f, vcenter: e.target.value, datacenter: "" })}>
                <option value="">All</option>{vcenters.map((x) => <option key={x} value={x}>{x}</option>)}
              </select></label>
          )}
          <label>Datacenter
            <select className="input sm" value={f.datacenter} onChange={(e) => setF({ ...f, datacenter: e.target.value })}>
              <option value="">All</option>{dcs.map((x) => <option key={x} value={x}>{x}</option>)}
            </select></label>
          <label title="RVTools records no netmask for VM addresses; VM subnets are grouped at this prefix length">VM subnet prefix
            <select className="input sm" value={prefix} onChange={(e) => setPrefix(Number(e.target.value))}>
              {PREFIXES.map((p) => <option key={p} value={p}>/{p}</option>)}
            </select></label>
          {active && <button className="btn ghost sm" onClick={() => setF(NONE)}>Clear filters</button>}
          <span style={{ flex: 1 }} />
          <span className="muted" style={{ fontSize: 12 }}>Filters apply to every tab</span>
        </div>
        <Tabs value={tab} onChange={setTab} tabs={[
          { key: "vlans", label: "VLANs", count: v.vlans.length },
          { key: "portgroups", label: "Port groups", count: v.port_groups.filter((p) => !p.is_uplink).length },
          { key: "ranges", label: "IP ranges", count: v.subnets.length },
          { key: "vmkernel", label: "VMkernel", count: v.vmkernel.networks.length },
          { key: "conflicts", label: "Conflicts", count: v.conflicts.filter((c) => c.severity !== "info").length },
        ]} />
        {tab === "vlans" ? <Vlans rows={v.vlans} multiVc={multiVc} />
          : tab === "portgroups" ? <PortGroups rows={v.port_groups} multiVc={multiVc} />
          : tab === "ranges" ? <Ranges rows={v.subnets} prefix={data.prefix} />
          : tab === "vmkernel" ? <Vmkernel data={v.vmkernel} multiVc={multiVc} pid={pid} />
          : <Conflicts rows={v.conflicts} />}
      </div>
    </div>
  );
}

export default function Networking() {
  return <NeedsData><NetworkingBody /></NeedsData>;
}
