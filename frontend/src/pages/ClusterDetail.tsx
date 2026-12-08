import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Row } from "../api";
import { BarList, Meter } from "../components/charts";
import { DataTable } from "../components/Table";
import { RoleTags } from "../components/roles";
import { SupervisorChips } from "../components/supervisor";
import { Badge, Card, ErrorBox, Loading, PageHead, Tile, tone, toneColor } from "../components/ui";
import { gib, int, mib, pct, plural, ratio, speed, tib } from "../format";
import { usePid, useProject, useView } from "../hooks";

interface Detail {
  cluster: Row;
  hosts: Row[];
  datastores: Row[];
  switches: Row[];
  findings: Row[];
  vm_summary: Row;
  os: Row[];
  /** Physical NICs and HBAs (VEAT Collector 1.6+ adds the NIC model, vendor and PCI IDs). */
  adapters: Row[];
  /** Physical GPUs (VEAT Collector 1.6+). */
  gpus: Row[];
}

const short = (fqdn: string) => fqdn.split(".")[0];
const dash = <span className="muted">–</span>;
const hclBadge = (status: unknown, r: Row) => (status
  ? <span title={r.hcl_model ? `${r.hcl_model}${r.hcl_releases ? ` · listed for ${r.hcl_releases}` : ""}${r.hcl_match ? ` · by ${r.hcl_match}` : ""}` : undefined}>
      <Badge status={status} /></span>
  : dash);

/** Three-column relationship diagram: virtual switches - hosts - datastores. Hover a node to trace its links. */
function Relationships({ d }: { d: Detail }) {
  const [hover, setHover] = useState<string | null>(null);
  const layout = useMemo(() => {
    const rowH = d.hosts.length > 28 ? 22 : 34;
    const gap = d.hosts.length > 28 ? 4 : 8;
    const W = 1120, colW = 280, top = 34;
    const xs = { sw: 0, host: (W - colW) / 2, ds: W - colW };
    const heightOf = (n: number) => n * rowH + Math.max(0, n - 1) * gap;
    const H = Math.max(heightOf(d.hosts.length), heightOf(d.datastores.length), heightOf(d.switches.length), rowH) + top + 8;
    const place = (n: number) => {
      const start = top + (H - top - 8 - heightOf(n)) / 2;
      return (i: number) => start + i * (rowH + gap);
    };
    const yHost = place(d.hosts.length), ySw = place(d.switches.length), yDs = place(d.datastores.length);
    const hostY = new Map(d.hosts.map((h, i) => [h.host as string, yHost(i) + rowH / 2]));
    const links: { id: string; a: string; b: string; path: string }[] = [];
    const curve = (x1: number, y1: number, x2: number, y2: number) => {
      const mx = (x1 + x2) / 2;
      return `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`;
    };
    d.switches.forEach((s, i) => (s.hosts as string[]).forEach((h) => {
      const y = hostY.get(h);
      if (y !== undefined) links.push({ id: `s${i}-${h}`, a: `sw:${s.name}`, b: `host:${h}`, path: curve(xs.sw + colW, ySw(i) + rowH / 2, xs.host, y) });
    }));
    d.datastores.forEach((s, i) => (s.hosts as string[]).forEach((h) => {
      const y = hostY.get(h);
      if (y !== undefined) links.push({ id: `d${i}-${h}`, a: `host:${h}`, b: `ds:${s.name}`, path: curve(xs.host + colW, y, xs.ds, yDs(i) + rowH / 2) });
    }));
    return { W, H, colW, rowH, xs, yHost, ySw, yDs, links };
  }, [d]);

  const { W, H, colW, rowH, xs, links } = layout;
  const linked = useMemo(() => {
    if (!hover) return null;
    const set = new Set<string>([hover]);
    for (const l of links) {
      if (l.a === hover) set.add(l.b);
      if (l.b === hover) set.add(l.a);
    }
    return set;
  }, [hover, links]);
  const cls = (id: string) => (linked ? (linked.has(id) ? " hl" : " fade") : "");
  const compact = rowH < 30;
  const clip = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

  return (
    <div className="rel table-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} style={{ minWidth: 760 }} role="img"
        aria-label={`${d.switches.length} virtual switches, ${d.hosts.length} hosts and ${d.datastores.length} datastores with their connections`}>
        <text className="col" x={xs.sw} y={14}>Virtual switches</text>
        <text className="col" x={xs.host} y={14}>Hosts</text>
        <text className="col" x={xs.ds} y={14}>Datastores</text>
        <g>
          {links.map((l) => (
            <path key={l.id} d={l.path} className={`link${hover ? (l.a === hover || l.b === hover ? " hl" : " fade") : ""}`} />
          ))}
        </g>
        {d.switches.map((s, i) => {
          const id = `sw:${s.name}`, y = layout.ySw(i);
          return (
            <g key={id} className={`node${cls(id)}`} onMouseEnter={() => setHover(id)} onMouseLeave={() => setHover(null)}>
              <rect x={xs.sw} y={y} width={colW} height={rowH} />
              <rect x={xs.sw} y={y} width={5} height={rowH} style={{ fill: s.kind === "VDS" ? "var(--accent)" : "var(--warn)", stroke: "none" }} />
              <text x={xs.sw + 14} y={y + (compact ? 15 : 14)}>{clip(s.name, 30)}</text>
              {!compact && <text className="small" x={xs.sw + 14} y={y + 27}>
                {s.kind === "VDS" ? `Distributed · v${s.version ?? "?"}` : "Standard switch"} · MTU {s.mtu ?? "?"} · {s.hosts.length} hosts</text>}
            </g>
          );
        })}
        {d.hosts.map((h, i) => {
          const id = `host:${h.host}`, y = layout.yHost(i);
          return (
            <g key={id} className={`node${cls(id)}`} onMouseEnter={() => setHover(id)} onMouseLeave={() => setHover(null)}>
              <rect x={xs.host} y={y} width={colW} height={rowH} />
              <circle cx={xs.host + 14} cy={y + rowH / 2} r={5} style={{ fill: toneColor(tone(h.verdict)) }} />
              <text x={xs.host + 26} y={y + (compact ? 15 : 14)}>{clip(short(h.host), 30)}</text>
              {!compact && <text className="small" x={xs.host + 26} y={y + 27}>
                {h.cores} cores · {gib(h.memory_gib)} · {int(h.vms_on)} VMs · {h.esx_label}</text>}
            </g>
          );
        })}
        {d.datastores.map((s, i) => {
          const id = `ds:${s.name}`, y = layout.yDs(i);
          const used = Math.max(0, Math.min(100, s.used_pct ?? 0));
          return (
            <g key={id} className={`node${cls(id)}`} onMouseEnter={() => setHover(id)} onMouseLeave={() => setHover(null)}>
              <rect x={xs.ds} y={y} width={colW} height={rowH} />
              <text x={xs.ds + 10} y={y + (compact ? 15 : 14)}>{clip(s.name, 24)}</text>
              {!compact && <>
                <text className="small" x={xs.ds + 10} y={y + 27}>{s.type}{s.is_local ? " · local" : ""} · {gib(s.capacity_gib)} · {pct(s.used_pct)}</text>
                <rect x={xs.ds + colW - 58} y={y + 9} width={48} height={6} style={{ fill: "var(--surface-3)", stroke: "none" }} />
                <rect x={xs.ds + colW - 58} y={y + 9} width={(48 * used) / 100} height={6}
                  style={{ fill: used >= 90 ? "var(--crit)" : used >= 80 ? "var(--warn)" : "var(--accent)", stroke: "none" }} />
              </>}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export default function ClusterDetail() {
  const pid = usePid();
  const { sourceId, cluster } = useParams();
  const { data: project } = useProject();
  const { data, error, isLoading } = useView<Detail>(`clusters/${sourceId}/${encodeURIComponent(cluster ?? "")}`);
  if (isLoading) return <Loading />;
  if (error || !data || !project) return <div className="page"><ErrorBox error={error} /></div>;
  const c = data.cluster, s = project.settings, base = `/p/${pid}`;
  return (
    <div className="page">
      <PageHead title={c.cluster}
        sub={<><Link to={`${base}/topology`}>Topology</Link> › {c.vcenter} › {c.datacenter} · {c.hardware}</>}>
        {!c.standalone && (
          <Link to={`${base}/roles`} title="Cluster roles (Plan)" style={{ textDecoration: "none" }}>
            <RoleTags tags={c.tags} empty={<span className="role-tag">No role</span>} />
          </Link>
        )}
        <SupervisorChips items={c.supervisors} pid={pid} />
        <Badge status={c.verdict} text={`VCF 9.1: ${c.verdict}`} />
        <Link className="btn" to={`${base}/inventory/vms?cluster=${encodeURIComponent(c.cluster)}`}>VMs</Link>
        <Link className="btn" to={`${base}/findings?cluster=${encodeURIComponent(c.cluster)}`}>Findings</Link>
      </PageHead>
      <div className="stack">
        <div className="grid gauto">
          <Tile label="Hosts" value={int(c.hosts)} foot={`${int(c.sockets)} sockets · ${int(c.cores)} cores`} />
          <Tile label="Memory" value={gib(c.memory_gib)} foot={`${pct(c.mem_used_pct)} in use`} />
          <Tile label="VMs powered on" value={int(c.vms_on)} foot={`${int(c.vms_all)} total · ${int(c.vcpus_on)} vCPU`} />
          <Tile label="vCPU : pCore" value={ratio(c.vcpu_ratio)} foot={`vRAM : RAM ${ratio(c.mem_ratio)}`} />
          <Tile label="Shared + local storage" value={tib(c.ds_capacity_tib)} foot={`${pct(c.ds_used_pct)} used · ${c.ds_types ?? "none"}`} />
          <Tile label="Availability" value={c.standalone ? "n/a" : c.ha_enabled ? "HA on" : "HA off"}
            foot={c.standalone ? "Standalone hosts" : `DRS ${c.drs_enabled ? c.drs_behavior : "off"} · admission control ${c.admission_control ? "on" : "off"}`} />
        </div>

        <Card title="Relationships" hint="Which hosts attach to which switches and datastores. Hover any box to trace its connections; the dot on a host is its VCF 9.1 verdict.">
          <Relationships d={data} />
        </Card>

        <Card title="Hosts" hint={plural(data.hosts.length, "host")} flush>
          <DataTable rows={data.hosts} rowKey={(h) => h.host} csv={`${c.cluster}-hosts`} cols={[
            { key: "host", label: "Host", className: "nowrap", render: (h) => <><b>{short(h.host)}</b>{h.maintenance_mode && <span className="muted"> · maintenance</span>}</> },
            { key: "model", label: "Model", className: "clip", value: (h) => `${h.vendor} ${h.model}` },
            { key: "cpu", label: "CPU", className: "clip", value: (h) => h.cpu_family ?? h.cpu_model, title: (h) => h.cpu_model },
            { key: "cores", label: "Cores", num: true, render: (h) => int(h.cores) },
            { key: "memory_gib", label: "Memory GiB", num: true, render: (h) => gib(h.memory_gib) },
            { key: "cpu_usage_pct", label: "CPU used %", render: (h) => <Meter value={h.cpu_usage_pct} warn={s.host_cpu_warn} crit={s.host_cpu_crit} /> },
            { key: "memory_usage_pct", label: "Memory used %", render: (h) => <Meter value={h.memory_usage_pct} warn={s.host_mem_warn} crit={s.host_mem_crit} /> },
            { key: "vms_on", label: "VMs", num: true, render: (h) => int(h.vms_on) },
            { key: "esx_label", label: "ESXi", className: "nowrap" },
            { key: "uplinks", label: "Uplinks", className: "nowrap", value: (h) => `${h.nics} × ${h.nic_drivers} · ${speed(h.max_nic_mbps)}`,
              title: (h) => h.nic_models ?? undefined },
            ...(c.gpus ? [{ key: "gpus", label: "GPUs", className: "nowrap", value: (h: Row) => (h.gpus ? `${h.gpus} × ${h.gpu_models}` : ""),
              render: (h: Row) => (h.gpus ? <span title={h.gpu_modes ?? undefined}>{h.gpus} × {h.gpu_models}</span> : dash) }] : []),
            { key: "cpu_status", label: `CPU on ${s.target_version}`, render: (h) => <Badge status={h.cpu_status} /> },
            { key: "verdict", label: "VCF 9.1", render: (h) => <Badge status={h.verdict} /> },
          ]} />
        </Card>

        <Card title="Physical adapters" hint={`${plural(data.adapters.filter((a) => a.kind === "NIC").length, "NIC")} and ${plural(data.adapters.filter((a) => a.kind === "HBA").length, "storage adapter")}; model, vendor and PCI IDs come from VEAT Collector 1.6+`} flush>
          <DataTable rows={data.adapters} rowKey={(a) => `${a.host}|${a.kind}|${a.device}`} csv={`${c.cluster}-adapters`} search maxHeight={420} cols={[
            { key: "host", label: "Host", className: "nowrap", render: (a) => short(a.host), value: (a) => a.host },
            { key: "device", label: "Device", className: "nowrap", render: (a) => <><b>{a.device}</b> <span className="muted">{a.kind}</span></> },
            { key: "model", label: "Model", className: "clip", title: (a) => a.model ?? undefined,
              render: (a) => (a.model ? <>{a.model}{a.vendor && <div className="muted" style={{ fontSize: 12 }}>{a.vendor}</div>}</> : dash) },
            { key: "vendor", label: "Vendor", hidden: true },
            { key: "pci_ids", label: "PCI IDs", className: "mono nowrap", title: () => "VID:DID SVID:SSID", render: (a) => a.pci_ids ?? dash },
            { key: "driver", label: "Driver", className: "nowrap" },
            { key: "speed_mbps", label: "Speed / type", className: "nowrap", value: (a) => a.speed_mbps ?? a.switch,
              render: (a) => (a.kind === "NIC"
                ? <>{speed(a.speed_mbps)}{a.switch && <div className="muted" style={{ fontSize: 12 }}>{a.switch}</div>}</>
                : a.switch ?? dash) },
            { key: "switch", label: "Switch", hidden: true, value: (a) => (a.kind === "NIC" ? a.switch : null) },
            { key: "pci", label: "PCI address", className: "mono", hidden: true },
            { key: "hcl_status", label: `HCL ${s.target_version}`, render: (a) => hclBadge(a.hcl_status, a) },
            { key: "hcl_status_vcf", label: "HCL VCF 9.1", render: (a) => hclBadge(a.hcl_status_vcf, a) },
            { key: "hcl_model", label: "HCL entry", hidden: true },
          ]} />
        </Card>

        {data.gpus.length > 0 && (
          <Card title="GPUs" hint={`${plural(data.gpus.length, "GPU")} in ${plural(new Set(data.gpus.map((g) => g.host)).size, "host")}`} flush
            actions={<Link to={`${base}/gpus`}>All GPUs</Link>}>
            <DataTable rows={data.gpus} rowKey={(g) => `${g.host}|${g.pci}`} csv={`${c.cluster}-gpus`} maxHeight={420} cols={[
              { key: "host", label: "Host", className: "nowrap", render: (g) => short(g.host), value: (g) => g.host },
              { key: "pci", label: "PCI address", className: "mono nowrap" },
              { key: "model", label: "Model", className: "clip", title: (g) => g.model ?? undefined,
                render: (g) => <>{g.model}{g.pci_ids && <div className="muted mono" style={{ fontSize: 11.5 }}>{g.pci_ids}</div>}</> },
              { key: "pci_ids", label: "PCI IDs", hidden: true },
              { key: "mode", label: "Used as", className: "nowrap" },
              { key: "memory_mib", label: "Memory", num: true, render: (g) => mib(g.memory_mib) },
              { key: "num_vms", label: "VMs", num: true, render: (g) => int(g.num_vms) },
              { key: "vms", label: "VM names", className: "clip", title: (g) => g.vms ?? undefined, render: (g) => g.vms || dash },
              { key: "hcl_status", label: `HCL ${s.target_version}`, render: (g) => hclBadge(g.hcl_status, g) },
              { key: "hcl_status_vcf", label: "HCL VCF 9.1", render: (g) => hclBadge(g.hcl_status_vcf, g) },
            ]} />
          </Card>
        )}

        <div className="grid g2">
          <Card title="Findings in this cluster" hint="All tracks, most severe first" flush>
            <DataTable rows={data.findings} rowKey={(f) => f.rule_id + f.severity} csv={`${c.cluster}-findings`} maxHeight={420} empty="No findings." cols={[
              { key: "severity", label: "Severity", value: (f) => f.severity_rank, csv: (f) => f.severity, render: (f) => <Badge status={f.severity} /> },
              { key: "title", label: "Finding", render: (f) => <Link to={`${base}/findings?rule=${f.rule_id}&cluster=${encodeURIComponent(c.cluster)}`}>{f.title}</Link> },
              { key: "readiness", label: "VCF 9.1", render: (f) => (f.readiness ? <Badge status={f.readiness} /> : <span className="muted">–</span>) },
              { key: "n", label: "Objects", num: true, render: (f) => int(f.n) },
            ]} />
          </Card>
          <Card title="Workload" hint={`${int(data.vm_summary.vms)} VMs · ${gib(data.vm_summary.vram_gib)} vRAM · ${tib(data.vm_summary.in_use_tib)} in use`}>
            <BarList items={data.os.map((o) => ({ name: o.name, value: o.n }))} limit={8} />
          </Card>
        </div>
      </div>
    </div>
  );
}
