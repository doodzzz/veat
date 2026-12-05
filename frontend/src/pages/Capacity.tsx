import { useMemo, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Row } from "../api";
import { Meter } from "../components/charts";
import { NeedsData } from "../components/Layout";
import { ROLES, RoleTags } from "../components/roles";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, ErrorBox, Loading, PageHead, Tabs, Tile } from "../components/ui";
import { gib, int, num, pct, ratio, tib } from "../format";
import { usePid, useView } from "../hooks";

type Tab = "clusters" | "hosts" | "storage" | "rightsizing" | "licensing";

interface CapacityData {
  settings: Row;
  clusters: Row[];
  hosts: Row[];
  storage_by_type: Row[];
  datastores: Row[];
}

// ---- filters (shared by every tab) ---------------------------------------------------------------------------

interface Filters { q: string; vcenter: string; datacenter: string; cluster: string; role: string; flagged: boolean }
const NO_FILTERS: Filters = { q: "", vcenter: "", datacenter: "", cluster: "", role: "", flagged: false };

/** Location + role + free-text filter. `names` are the row's searchable names; `clusters` is a comma list (datastores). */
function useMatcher(f: Filters, clusterRows: Row[] | undefined) {
  return useMemo(() => {
    const q = f.q.trim().toLowerCase();
    // clusters carrying the chosen role ("none" = untagged), by vCenter + name
    const roleSet = f.role ? new Set((clusterRows ?? []).filter((c) => !c.standalone && (f.role === "none" ? !(c.tags ?? []).length : (c.tags ?? []).includes(f.role)))
      .map((c) => `${c.vcenter}|${c.cluster}`)) : null;
    return (r: Row, names: unknown[]) => {
      if (f.vcenter && r.vcenter !== f.vcenter) return false;
      if (f.datacenter && r.datacenter !== f.datacenter) return false;
      if (f.cluster) {
        const list = typeof r.clusters === "string" ? r.clusters.split(", ") : [r.cluster];
        if (!list.includes(f.cluster)) return false;
      }
      if (roleSet) {
        const list = typeof r.clusters === "string" ? r.clusters.split(", ") : [r.cluster];
        if (!list.some((c: string) => roleSet.has(`${r.vcenter}|${c}`))) return false;
      }
      return !q || names.some((n) => n !== null && n !== undefined && String(n).toLowerCase().includes(q));
    };
  }, [f, clusterRows]);
}

function FilterBar({ f, set, clusters, flaggedLabel }: {
  f: Filters; set: (f: Filters) => void; clusters: Row[]; flaggedLabel: string | null;
}) {
  const vcenters = [...new Set(clusters.map((c) => c.vcenter))].sort();
  const dcs = [...new Set(clusters.filter((c) => !f.vcenter || c.vcenter === f.vcenter).map((c) => c.datacenter))].sort();
  const names = clusters.filter((c) => (!f.vcenter || c.vcenter === f.vcenter) && (!f.datacenter || c.datacenter === f.datacenter))
    .map((c) => c.cluster as string).sort();
  const active = f.q || f.vcenter || f.datacenter || f.cluster || f.role || f.flagged;
  return (
    <div className="filterbar no-print" role="search">
      <input className="input sm" style={{ width: 270 }} placeholder="Search cluster, host, datastore, VM…" value={f.q}
        onChange={(e) => set({ ...f, q: e.target.value })} aria-label="Search" />
      {vcenters.length > 1 && (
        <label>vCenter
          <select className="input sm" value={f.vcenter} onChange={(e) => set({ ...f, vcenter: e.target.value, datacenter: "", cluster: "" })}>
            <option value="">All</option>{vcenters.map((v) => <option key={v} value={v}>{v}</option>)}
          </select></label>
      )}
      <label>Datacenter
        <select className="input sm" value={f.datacenter} onChange={(e) => set({ ...f, datacenter: e.target.value, cluster: "" })}>
          <option value="">All</option>{dcs.map((v) => <option key={v} value={v}>{v}</option>)}
        </select></label>
      <label>Cluster
        <select className="input sm" value={f.cluster} onChange={(e) => set({ ...f, cluster: e.target.value })}>
          <option value="">All</option>{names.map((v) => <option key={v} value={v}>{v}</option>)}
        </select></label>
      <label>Role
        <select className="input sm" value={f.role} onChange={(e) => set({ ...f, role: e.target.value })}>
          <option value="">All</option>{ROLES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}<option value="none">No role</option>
        </select></label>
      {flaggedLabel && (
        <label style={{ cursor: "pointer" }}>
          <input type="checkbox" checked={f.flagged} onChange={(e) => set({ ...f, flagged: e.target.checked })} /> {flaggedLabel}
        </label>
      )}
      {active && <button className="btn ghost sm" onClick={() => set(NO_FILTERS)}>Clear filters</button>}
      <span style={{ flex: 1 }} />
      <span className="muted" style={{ fontSize: 12 }}>Filters apply to every tab</span>
    </div>
  );
}

// ---- tabs ------------------------------------------------------------------------------------------------------

function Clusters({ rows, s, pid }: { rows: Row[]; s: Row; pid: string }) {
  const name: Col = {
    key: "cluster", label: "Cluster",
    render: (c) => <Link to={`/p/${pid}/clusters/${c.source_id}/${encodeURIComponent(c.cluster)}`}><b>{c.cluster}</b></Link>,
  };
  const alloc: Col[] = [
    name, { key: "datacenter", label: "Datacenter" },
    { key: "tags", label: "Roles", value: (c) => (c.tags ?? []).join(", ") || null, render: (c) => <RoleTags tags={c.tags} empty={<span className="muted">–</span>} /> },
    { key: "hosts", label: "Hosts", num: true, render: (c) => int(c.hosts) },
    { key: "cores", label: "Cores", num: true, render: (c) => int(c.cores) },
    { key: "memory_gib", label: "Memory GiB", num: true, render: (c) => gib(c.memory_gib) },
    { key: "vms_on", label: "VMs on", num: true, render: (c) => int(c.vms_on) },
    { key: "vcpus_on", label: "vCPU", num: true, render: (c) => int(c.vcpus_on) },
    { key: "vram_on_gib", label: "vRAM GiB", num: true, render: (c) => gib(c.vram_on_gib) },
    { key: "vcpu_ratio", label: "vCPU : pCore", render: (c) => <Meter value={c.vcpu_ratio} max={s.cpu_ratio_crit * 1.25} warn={s.cpu_ratio_warn} crit={s.cpu_ratio_crit} text={ratio(c.vcpu_ratio)} /> },
    { key: "mem_ratio", label: "vRAM : RAM", render: (c) => <Meter value={c.mem_ratio} max={s.mem_ratio_crit * 1.25} warn={s.mem_ratio_warn} crit={s.mem_ratio_crit} text={ratio(c.mem_ratio)} /> },
    { key: "cpu_used_pct", label: "CPU used %", render: (c) => <Meter value={c.cpu_used_pct} warn={s.host_cpu_warn} crit={s.host_cpu_crit} /> },
    { key: "mem_used_pct", label: "Memory used %", render: (c) => <Meter value={c.mem_used_pct} warn={s.host_mem_warn} crit={s.host_mem_crit} /> },
  ];
  const single = (c: Row) => c.standalone || c.hosts < 2;
  const na = (fn: (c: Row) => ReactNode) => (c: Row) => (single(c) ? <span className="muted">n/a</span> : fn(c));
  const loss: Col[] = [
    name,
    { key: "usable_cores", label: "Cores after loss", num: true, value: (c) => (single(c) ? null : c.usable_cores), render: na((c) => int(c.usable_cores)) },
    { key: "usable_mem_gib", label: "Memory after loss GiB", num: true, value: (c) => (single(c) ? null : c.usable_mem_gib), render: na((c) => gib(c.usable_mem_gib)) },
    { key: "n1_cpu_pct", label: "CPU demand after loss %", value: (c) => (single(c) ? null : c.n1_cpu_pct), render: na((c) => <Meter value={c.n1_cpu_pct} warn={90} crit={100} />) },
    { key: "n1_mem_pct", label: "Memory demand after loss %", value: (c) => (single(c) ? null : c.n1_mem_pct), render: na((c) => <Meter value={c.n1_mem_pct} warn={90} crit={100} />) },
    { key: "vcpu_headroom", label: "vCPU headroom", num: true, value: (c) => (single(c) ? null : c.vcpu_headroom), render: na((c) => int(c.vcpu_headroom)) },
    { key: "vram_headroom_gib", label: "vRAM headroom GiB", num: true, value: (c) => (single(c) ? null : c.vram_headroom_gib), render: na((c) => gib(c.vram_headroom_gib)) },
    { key: "avg_vcpu", label: "Average VM vCPU", num: true, render: (c) => (c.avg_vcpu ? num(c.avg_vcpu) : "–") },
    { key: "avg_vram_gib", label: "Average VM GiB", num: true, render: (c) => (c.avg_vram_gib ? gib(c.avg_vram_gib) : "–") },
    { key: "vm_slots", label: "Additional VMs", num: true, value: (c) => (single(c) ? null : c.vm_slots),
      render: na((c) => (c.vm_slots < 0 ? <Badge status="high" text={`Over by ${int(-c.vm_slots)}`} /> : int(c.vm_slots))) },
    { key: "constraint", label: "Limited by", value: (c) => (single(c) ? null : c.constraint) },
  ];
  const key = (c: Row) => `${c.source_id}/${c.cluster}`;
  return (
    <div className="stack">
      <Card title="Allocation and utilisation" hint="Ratios count powered-on VMs against all hosts in the cluster" flush>
        <DataTable rows={rows} cols={alloc} rowKey={key} csv="capacity-clusters" />
      </Card>
      <Card title="Failure tolerance and headroom" flush
        hint={`What is left after losing the ${s.ha_failures} largest host(s), measured against the warning ratios (${ratio(s.cpu_ratio_warn)} vCPU : pCore, ${ratio(s.mem_ratio_warn)} vRAM : RAM). “Additional VMs” uses the cluster’s own average VM size.`}>
        <DataTable rows={rows} cols={loss} rowKey={key} csv="capacity-failure-tolerance" />
      </Card>
    </div>
  );
}

function Hosts({ rows, s }: { rows: Row[]; s: Row }) {
  const cols: Col[] = [
    { key: "host", label: "Host", render: (h) => <><b>{h.host}</b>{h.maintenance_mode && <span className="muted"> · maintenance</span>}</> },
    { key: "cluster", label: "Cluster" }, { key: "datacenter", label: "Datacenter" },
    { key: "cores", label: "Cores", num: true, render: (h) => int(h.cores) },
    { key: "memory_gib", label: "Memory GiB", num: true, render: (h) => gib(h.memory_gib) },
    { key: "cpu_usage_pct", label: "CPU used %", render: (h) => <Meter value={h.cpu_usage_pct} warn={s.host_cpu_warn} crit={s.host_cpu_crit} /> },
    { key: "memory_usage_pct", label: "Memory used %", render: (h) => <Meter value={h.memory_usage_pct} warn={s.host_mem_warn} crit={s.host_mem_crit} /> },
    { key: "vms_on", label: "VMs on", num: true, render: (h) => int(h.vms_on) },
    { key: "vcpu_ratio", label: "vCPU : pCore", num: true, render: (h) => ratio(h.vcpu_ratio) },
    { key: "mem_ratio", label: "vRAM : RAM", num: true, render: (h) => ratio(h.mem_ratio) },
    { key: "ballooned_gib", label: "Ballooned GiB", num: true, render: (h) => (h.ballooned_gib > 0 ? gib(h.ballooned_gib) : "–") },
    { key: "swapped_gib", label: "Swapped GiB", num: true, render: (h) => (h.swapped_gib > 0 ? gib(h.swapped_gib) : "–") },
    { key: "maintenance_mode", label: "Maintenance", sort: true, render: (h) => (h.maintenance_mode ? "Yes" : "–") },
  ];
  return (
    <div className="card">
      <DataTable rows={rows} cols={cols} rowKey={(h) => `${h.source_id}/${h.host}`} csv="capacity-hosts" maxHeight="calc(100vh - 290px)"
        empty="No hosts match the filters." />
    </div>
  );
}

function byType(ds: Row[]): Row[] {
  const m = new Map<string, Row>();
  for (const d of ds) {
    if (d.accessible === false) continue;
    const t = m.get(d.type) ?? { type: d.type, datastores: 0, capacity_gib: 0, used_gib: 0, provisioned_gib: 0, vms: 0 };
    t.datastores += 1;
    t.capacity_gib += d.capacity_gib ?? 0;
    t.used_gib += (d.capacity_gib ?? 0) - (d.free_gib ?? 0);
    t.provisioned_gib += d.provisioned_gib ?? 0;
    t.vms += d.vms_total ?? 0;
    m.set(d.type, t);
  }
  return [...m.values()].map((t) => ({
    type: t.type, datastores: t.datastores, vms: t.vms,
    capacity_tib: t.capacity_gib / 1024, used_tib: t.used_gib / 1024, provisioned_tib: t.provisioned_gib / 1024,
    used_pct: t.capacity_gib ? (100 * t.used_gib) / t.capacity_gib : null,
  })).sort((a, b) => b.capacity_tib - a.capacity_tib);
}

function Storage({ types, datastores, s }: { types: Row[]; datastores: Row[]; s: Row }) {
  const typeCols: Col[] = [
    { key: "type", label: "Type", render: (t) => <b>{t.type}</b> },
    { key: "datastores", label: "Datastores", num: true, render: (t) => int(t.datastores) },
    { key: "capacity_tib", label: "Capacity TiB", num: true, render: (t) => tib(t.capacity_tib) },
    { key: "used_tib", label: "Used TiB", num: true, render: (t) => tib(t.used_tib) },
    { key: "used_pct", label: "Used %", render: (t) => <Meter value={t.used_pct} warn={s.ds_used_warn} crit={s.ds_used_crit} /> },
    { key: "provisioned_tib", label: "Provisioned TiB", num: true, render: (t) => tib(t.provisioned_tib) },
    { key: "overprov", label: "Over-provisioning", num: true, value: (t) => (t.capacity_tib ? t.provisioned_tib / t.capacity_tib : null),
      render: (t) => (t.capacity_tib ? `${num(t.provisioned_tib / t.capacity_tib, 2)} : 1` : "–") },
    { key: "vms", label: "VMs", num: true, render: (t) => int(t.vms) },
  ];
  const dsCols: Col[] = [
    { key: "name", label: "Datastore", render: (x) => <><b>{x.name}</b>{x.accessible === false && <> <Badge status="critical" text="Inaccessible" /></>}{x.is_local && <span className="muted"> · local</span>}</> },
    { key: "type", label: "Type" },
    { key: "clusters", label: "Clusters", className: "clip", title: (x) => x.clusters },
    { key: "datacenter", label: "Datacenter" },
    { key: "capacity_gib", label: "Capacity GiB", num: true, render: (x) => gib(x.capacity_gib) },
    { key: "free_gib", label: "Free GiB", num: true, render: (x) => gib(x.free_gib) },
    { key: "used_pct", label: "Used %", render: (x) => <Meter value={x.used_pct} warn={s.ds_used_warn} crit={s.ds_used_crit} /> },
    { key: "prov_ratio", label: "Over-provisioning", num: true, render: (x) => (x.prov_ratio === null ? "–" : `${num(x.prov_ratio, 2)} : 1`) },
    { key: "vms_total", label: "VMs", num: true, render: (x) => int(x.vms_total) },
    { key: "num_hosts", label: "Hosts", num: true, render: (x) => int(x.num_hosts) },
    { key: "is_local", label: "Local", render: (x) => (x.is_local ? "Yes" : "–") },
    { key: "accessible", label: "Accessible", render: (x) => (x.accessible === false ? "No" : "Yes") },
  ];
  return (
    <div className="stack">
      <Card title="By datastore type" flush>
        <DataTable rows={types} cols={typeCols} rowKey={(t) => t.type} csv="capacity-storage-by-type" />
      </Card>
      <Card title="Datastores" hint="Fullest first" flush>
        <DataTable rows={datastores} cols={dsCols} rowKey={(x) => `${x.source_id}/${x.name}`} csv="capacity-datastores" maxHeight={560}
          empty="No datastores match the filters." />
      </Card>
    </div>
  );
}

function Rightsizing({ match }: { match: (r: Row, names: unknown[]) => boolean }) {
  const { data, error, isLoading } = useView<{ oversized: Row[]; undersized: Row[]; summary: Row; reclaim: Row }>("rightsizing");
  if (isLoading) return <Loading />;
  if (error || !data) return <ErrorBox error={error} />;
  const r = data.reclaim;
  const over = data.oversized.filter((v) => match(v, [v.vm, v.cluster, v.host, v.os_family]));
  const under = data.undersized.filter((v) => match(v, [v.vm, v.cluster, v.host]));
  const overCols: Col[] = [
    { key: "vm", label: "VM", render: (v) => <b>{v.vm}</b> }, { key: "cluster", label: "Cluster" }, { key: "os_family", label: "OS" },
    { key: "cpus", label: "vCPU", num: true, render: (v) => int(v.cpus) },
    { key: "cpu_usage_pct", label: "CPU usage %", num: true, render: (v) => pct(v.cpu_usage_pct) },
    { key: "suggested_vcpu", label: "Suggested vCPU", num: true, value: (v) => (v.reclaim_vcpu > 0 ? Math.min(v.suggested_vcpu, v.cpus) : null),
      render: (v) => (v.reclaim_vcpu > 0 ? int(Math.min(v.suggested_vcpu, v.cpus)) : "–") },
    { key: "memory_gib", label: "Memory GiB", num: true, render: (v) => gib(v.memory_gib) },
    { key: "mem_active_pct", label: "Active memory %", num: true, render: (v) => pct(v.mem_active_pct) },
    { key: "suggested_mem_gib", label: "Suggested memory GiB", num: true, value: (v) => (v.reclaim_mem_gib > 0 ? Math.min(v.suggested_mem_gib, v.memory_gib) : null),
      render: (v) => (v.reclaim_mem_gib > 0 ? gib(Math.min(v.suggested_mem_gib, v.memory_gib)) : "–") },
    { key: "reclaim_vcpu", label: "Reclaim vCPU", num: true, render: (v) => (v.reclaim_vcpu > 0 ? int(v.reclaim_vcpu) : "–") },
    { key: "reclaim_mem_gib", label: "Reclaim GiB", num: true, render: (v) => (v.reclaim_mem_gib > 0 ? gib(v.reclaim_mem_gib) : "–") },
  ];
  const underCols: Col[] = [
    { key: "vm", label: "VM", render: (v) => <b>{v.vm}</b> }, { key: "cluster", label: "Cluster" },
    { key: "host", label: "Host", className: "clip" },
    { key: "cpus", label: "vCPU", num: true, render: (v) => int(v.cpus) },
    { key: "cpu_usage_pct", label: "CPU usage %", num: true, render: (v) => pct(v.cpu_usage_pct) },
    { key: "memory_gib", label: "Memory GiB", num: true, render: (v) => gib(v.memory_gib) },
    { key: "ballooned_gib", label: "Ballooned GiB", num: true, render: (v) => (v.ballooned_gib > 0 ? gib(v.ballooned_gib) : "–") },
    { key: "swapped_gib", label: "Swapped GiB", num: true, render: (v) => (v.swapped_gib > 0 ? gib(v.swapped_gib) : "–") },
    { key: "reason", label: "Reason" },
  ];
  return (
    <div className="stack">
      <Banner kind="warn">
        RVTools records one usage sample per VM. Treat these as candidates and confirm against at least 30 days of history before changing any VM.
        Suggestions never go below 2 vCPU / 2 GiB or a quarter of the current allocation.
      </Banner>
      <div className="grid gauto">
        <Tile label="Oversized candidates" value={int(data.summary.vms)} foot="Powered-on VMs, whole estate" />
        <Tile label="Reclaimable vCPU" value={int(data.summary.reclaim_vcpu)} foot="Whole estate" />
        <Tile label="Reclaimable memory" value={gib(data.summary.reclaim_mem_gib)} foot="Whole estate" />
        <Tile label="Powered-off VMs" value={int(r.powered_off_vms)} foot={`${gib(r.powered_off_gib)} on disk`} />
        <Tile label="Snapshots" value={int(r.snapshots)} foot={`${gib(r.snapshot_gib)} of delta files`} />
        <Tile label="Possible orphaned files" value={int(r.zombie_files)} foot="From the RVTools vHealth tab" />
      </div>
      <Card title="Oversized VMs" hint="Largest saving first (top 1,000 for the estate)" flush>
        <DataTable rows={over} cols={overCols} rowKey={(v) => `${v.source_id}/${v.vm}`} csv="rightsizing-oversized" maxHeight={480}
          empty="No oversized VMs match the filters." />
      </Card>
      <Card title="Under pressure" hint="VMs that are CPU-saturated, ballooning or swapping" flush>
        <DataTable rows={under} cols={underCols} rowKey={(v) => `${v.source_id}/${v.vm}`} csv="rightsizing-under-pressure" maxHeight={420}
          empty="No VMs under resource pressure." />
      </Card>
    </div>
  );
}

function Licensing({ match, flagged }: { match: (r: Row, names: unknown[]) => boolean; flagged: boolean }) {
  const { data, error, isLoading } = useView<{ clusters: Row[]; totals: Row; installed: Row[]; min_cores_per_cpu: number; vsan_tib_per_core: number }>("licensing");
  if (isLoading) return <Loading />;
  if (error || !data) return <ErrorBox error={error} />;
  const list = data.clusters.filter((c) => match(c, [c.cluster, c.datacenter, c.current_licenses]) && (!flagged || c.hosts_below_min > 0));
  const filtered = list.length !== data.clusters.length;
  const sum = (k: string) => list.reduce((a, c) => a + (c[k] ?? 0), 0);
  const t = filtered
    ? { cores: sum("cores"), sockets: sum("sockets"), hosts: sum("hosts"), licensed_cores: sum("licensed_cores"), eligible_cores: sum("eligible_cores"),
        vsan_entitlement_eligible_tib: sum("eligible_cores") * data.vsan_tib_per_core, vsan_capacity_tib: null }
    : data.totals;
  const cols: Col[] = [
    { key: "cluster", label: "Cluster", render: (c) => <b>{c.cluster}</b> }, { key: "datacenter", label: "Datacenter" },
    { key: "hosts", label: "Hosts", num: true, render: (c) => int(c.hosts) },
    { key: "sockets", label: "Sockets", num: true, render: (c) => int(c.sockets) },
    { key: "cores", label: "Cores", num: true, render: (c) => int(c.cores) },
    { key: "licensed_cores", label: "Licensed cores", num: true, render: (c) => int(c.licensed_cores) },
    { key: "eligible_cores", label: "Eligible cores", num: true, render: (c) => int(c.eligible_cores ?? 0) },
    { key: "hosts_below_min", label: `Hosts under ${data.min_cores_per_cpu} cores/CPU`, num: true, render: (c) => int(c.hosts_below_min) },
    { key: "current_licenses", label: "Current license", className: "clip", title: (c) => c.current_licenses },
  ];
  const licCols: Col[] = [
    { key: "name", label: "License" }, { key: "cost_unit", label: "Unit" }, { key: "total", label: "Total", num: true },
    { key: "used", label: "Used", num: true }, { key: "expiration", label: "Expires" },
  ];
  return (
    <div className="stack">
      <Banner>
        VCF is licensed per physical core with a minimum of {data.min_cores_per_cpu} cores per CPU, and includes {data.vsan_tib_per_core} TiB of vSAN capacity
        per licensed core. “Eligible” counts only hosts whose CPU is still accepted by ESX 9.x. This is an estimate, not a quote.
      </Banner>
      <div className="grid gauto">
        <Tile label="Physical cores" value={int(t.cores)} foot={`${int(t.sockets)} sockets in ${int(t.hosts)} hosts${filtered ? " (filtered)" : ""}`} />
        <Tile label="Licensed cores (all hosts)" value={int(t.licensed_cores)} foot={`${int(t.licensed_cores - t.cores)} added by the ${data.min_cores_per_cpu}-core minimum`} />
        <Tile label="Licensed cores (eligible hosts)" value={int(t.eligible_cores)} foot="Hosts with a CPU supported in 9.x" />
        <Tile label="Included vSAN entitlement" value={tib(t.vsan_entitlement_eligible_tib)}
          foot={t.vsan_capacity_tib === null ? "For the filtered clusters" : `vSAN capacity today: ${tib(t.vsan_capacity_tib)}`} />
      </div>
      <Card title="By cluster" flush>
        <DataTable rows={list} cols={cols} rowKey={(c) => `${c.source_id}/${c.cluster}`} csv="licensing-by-cluster" empty="No clusters match the filters." />
      </Card>
      {data.installed.length > 0 && (
        <Card title="Licenses installed in vCenter" flush>
          <DataTable rows={data.installed} cols={licCols} rowKey={(_, i) => `${i}`} csv="licenses-installed" />
        </Card>
      )}
    </div>
  );
}

function CapacityBody() {
  const pid = usePid();
  const [tab, setTab] = useState<Tab>("clusters");
  const [f, setF] = useState<Filters>(NO_FILTERS);
  const { data, error, isLoading } = useView<CapacityData>("capacity");
  const match = useMatcher(f, data?.clusters);

  const view = useMemo(() => {
    if (!data) return null;
    const s = data.settings;
    const clusters = data.clusters.filter((c) => match(c, [c.cluster, c.datacenter, c.vcenter]) && (!f.flagged || (
      c.vcpu_ratio >= s.cpu_ratio_warn || c.mem_ratio >= s.mem_ratio_warn || c.cpu_used_pct >= s.host_cpu_warn ||
      c.mem_used_pct >= s.host_mem_warn || c.n1_cpu_pct >= 90 || c.n1_mem_pct >= 90 || c.vm_slots < 0)));
    const hosts = data.hosts.filter((h) => match(h, [h.host, h.cluster, h.datacenter]) && (!f.flagged || (
      h.cpu_usage_pct >= s.host_cpu_warn || h.memory_usage_pct >= s.host_mem_warn || h.ballooned_gib > 0 || h.swapped_gib > 0)));
    const datastores = data.datastores.filter((d) => match(d, [d.name, d.clusters, d.datacenter, d.type]) && (!f.flagged || (
      d.used_pct >= s.ds_used_warn || d.accessible === false)));
    const narrowed = Boolean(f.q || f.vcenter || f.datacenter || f.cluster || f.role || f.flagged);
    return { s, clusters, hosts, datastores, types: narrowed ? byType(datastores) : data.storage_by_type };
  }, [data, match, f.flagged]);

  const flaggedLabel = tab === "clusters" ? "Over a warning threshold" : tab === "hosts" ? "Over a threshold or ballooning"
    : tab === "storage" ? "Over the fill threshold" : tab === "licensing" ? "Hosts under the core minimum" : null;

  return (
    <div className="page">
      <PageHead title="Capacity" sub="Allocation, utilisation, failure tolerance and headroom. Utilisation is the sample RVTools took at export time." />
      {isLoading ? <Loading /> : error || !data || !view ? <ErrorBox error={error} /> : <>
        <FilterBar f={f} set={setF} clusters={data.clusters} flaggedLabel={flaggedLabel} />
        <Tabs value={tab} onChange={setTab} tabs={[
          { key: "clusters", label: "Clusters", count: view.clusters.length }, { key: "hosts", label: "Hosts", count: view.hosts.length },
          { key: "storage", label: "Storage", count: view.datastores.length }, { key: "rightsizing", label: "Right-sizing and reclaim" },
          { key: "licensing", label: "Licensing" }]} />
        {tab === "clusters" ? <Clusters rows={view.clusters} s={view.s} pid={pid} />
          : tab === "hosts" ? <Hosts rows={view.hosts} s={view.s} />
          : tab === "storage" ? <Storage types={view.types} datastores={view.datastores} s={view.s} />
          : tab === "rightsizing" ? <Rightsizing match={match} />
          : <Licensing match={match} flagged={f.flagged} />}
      </>}
    </div>
  );
}

export default function Capacity() {
  return <NeedsData><CapacityBody /></NeedsData>;
}
