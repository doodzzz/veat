import { useQuery } from "@tanstack/react-query";
import { Fragment, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { Row } from "../api";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, Drawer, ErrorBox, Loading, PageHead, Tabs, Tile, useStored } from "../components/ui";
import { gib, int, pct, plural } from "../format";
import { usePid, useProject } from "../hooks";

interface Check { level: "fail" | "warn" | "info"; text: string }
interface Issue extends Check { hosts: number }
interface MtData {
  release: string;
  release_note?: string;
  ratio_pct: number;
  ha_failures: number;
  rules: Row;
  sources: Record<string, string>;
  lists: Record<"memtier" | "ssd", { loaded: boolean; count?: number; title: string; bcg_url: string }>;
  data: { disk_sheet: boolean; hosts_from_hba: number };
  summary: Row;
  clusters: Row[];
  hosts: Row[];
  devices: Row[];
  dram_only: Row[];
}

type TabId = "clusters" | "hosts" | "devices" | "vms" | "method";
const RATIOS = [25, 50, 75, 100, 125, 150, 200, 300, 400];
const short = (fqdn: unknown) => String(fqdn ?? "").split(".")[0];
const dash = <span className="muted">–</span>;
const VERDICT_ORDER = ["not_ready", "partial", "review", "ready", "active"];
const USE_TONE: Record<string, string> = { free: "ready", tier: "ready", other: "review", unknown: "na", vsan: "not_ready", vmfs: "not_ready", system: "na", fabric: "not_ready" };
const LEVEL: Record<string, string> = { fail: "not_ready", warn: "review", info: "na" };
const CLASS_TEXT: Record<string, string> = { listed: "Listed", not_listed: "Not listed", no_match: "No HCL Match" };

function Verdict({ v }: { v: unknown }) {
  return <Badge status={String(v)} text={v === "active" ? "Active" : undefined} />;
}

function Klass({ r, prefix = "mt" }: { r: Row; prefix?: "mt" | "ssd" }) {
  const st = r[`${prefix}_status`];
  if (!st) return dash;
  const tip = prefix === "mt"
    ? [r.mt_model, r.mt_releases && `listed for ${r.mt_releases}`, r.mt_match && `by ${r.mt_match}`].filter(Boolean).join(" · ")
    : [r.ssd_model, r.ssd_tiers].filter(Boolean).join(" · ");
  return <span title={tip || undefined}><Badge status={st} text={CLASS_TEXT[st]} /></span>;
}

function ClusterDrawer({ c, data, onClose }: { c: Row; data: MtData; onClose: () => void }) {
  const pid = usePid();
  const hosts = data.hosts.filter((h) => h.source_id === c.source_id && h.cluster === c.cluster);
  const vms = data.dram_only.filter((v) => v.source_id === c.source_id && v.cluster === c.cluster);
  const facts: [string, ReactNode][] = [
    ["Verdict", <Verdict v={c.verdict} />],
    ["Hosts", <>{int(c.ready + c.active)} ready{c.active ? ` (${int(c.active)} already tiering)` : ""} · {int(c.review)} to review · {int(c.not_ready)} not ready</>],
    ["DRAM", gib(c.dram_gib)],
    ["NVMe tier", <>{gib(c.tier_gib)} <span className="muted">at {data.ratio_pct}% of DRAM, up to {int(data.rules.max_tier_gib / 1024)} TB per host</span></>],
    ["Memory with tiering", <>{gib(c.logical_gib)}{c.ha_hosts ? <span className="muted"> · {gib(c.logical_ha_gib)} with {plural(c.ha_hosts, "host")} down</span> : null}</>],
    ["Active memory", <>{gib(c.active_gib)} <span className="muted">({pct(c.active_pct)} of DRAM; Broadcom: at most {int(data.rules.active_dram_max_pct)}%)</span></>],
    ["vRAM of running VMs", gib(c.vram_gib)],
    ["vRAM it can run", <>{gib(c.supported_vram_gib)} <span className="muted">(without tiering {gib(c.today_vram_gib)}; limited by {c.limited_by})</span></>],
    ["Gain", <b>{c.gain_gib ? `+${gib(c.gain_gib)}` : "–"}</b>],
    ["VMs kept in DRAM", <>{int(c.dram_only_vms)} <span className="muted">({gib(c.dram_only_gib)})</span></>],
  ];
  return (
    <Drawer title={c.cluster} sub={<>{c.datacenter} · {c.vcenter}</>} onClose={onClose}>
      <div className="stack" style={{ gap: 16 }}>
        <dl className="facts">{facts.map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>)}</dl>
        {(c.issues.length > 0 || c.notes.length > 0) && (
          <div>
            <h3>What to address</h3>
            <ul className="objlist">
              {(c.issues as Issue[]).map((i) => <li key={i.text}><Badge status={LEVEL[i.level]} text={i.level === "fail" ? "Blocks" : "Review"} /> {i.text} <span className="muted">· {plural(i.hosts, "host")}</span></li>)}
              {(c.notes as Check[]).map((n) => <li key={n.text}><Badge status={LEVEL[n.level]} text="Review" /> {n.text}</li>)}
            </ul>
          </div>
        )}
        <div>
          <h3>Hosts</h3>
          <ul className="objlist">
            {hosts.map((h) => (
              <li key={h.host}>
                <Verdict v={h.verdict} /> <b>{short(h.host)}</b>
                <span className="muted"> · DRAM {gib(h.dram_gib)}{h.device ? ` · ${h.device.model ?? h.device.device}${h.device.capacity_gib ? ` ${gib(h.device.capacity_gib)}` : ""}` : " · no usable NVMe device"}{h.tier_gib ? ` → tier ${gib(h.tier_gib)}` : ""}</span>
                {(h.checks as Check[]).filter((x) => x.level !== "info").map((x) => <div key={x.text} className="sub">{x.text}</div>)}
              </li>
            ))}
          </ul>
        </div>
        {vms.length > 0 && (
          <div>
            <h3>{plural(vms.length, "VM")} kept in DRAM</h3>
            <ul className="objlist">{vms.slice(0, 50).map((v) => <li key={v.vm}>{v.vm} <span className="muted">· {gib(v.memory_gib)} · {(v.reasons as string[]).join(", ")}</span></li>)}</ul>
            {vms.length > 50 && <div className="muted">… and {int(vms.length - 50)} more under VMs kept in DRAM.</div>}
          </div>
        )}
        <div className="muted small"><Link to={`/p/${pid}/clusters/${c.source_id}/${encodeURIComponent(c.cluster)}`}>Open the cluster page</Link></div>
      </div>
    </Drawer>
  );
}

function Body() {
  const pid = usePid();
  const { data: project } = useProject();
  const [ratio, setRatio] = useStored<number>(`veat.memtier.ratio.${pid}`, 100);
  const r = RATIOS.includes(Number(ratio)) ? Number(ratio) : 100;
  const { data, error, isLoading } = useQuery({
    queryKey: ["view", pid, "memory-tiering", r],
    queryFn: () => api.get<MtData>(`/projects/${pid}/memory-tiering?ratio=${r}`),
    placeholderData: (prev) => prev,
  });
  const [tab, setTab] = useState<TabId>("clusters");
  const [open, setOpen] = useState<Row | null>(null);
  if (isLoading) return <Loading />;
  if (error || !data || !project) return <div className="page"><ErrorBox error={error} /></div>;
  const s = data.summary;

  const clusterCols: Col[] = [
    { key: "cluster", label: "Cluster", value: (c) => c.cluster,
      render: (c) => <><b style={{ fontWeight: 600 }}>{c.cluster}</b><div className="muted" style={{ fontSize: 12 }}>{c.datacenter}</div></> },
    { key: "datacenter", label: "Datacenter", hidden: true }, { key: "vcenter", label: "vCenter", hidden: true },
    { key: "verdict", label: "Verdict", value: (c) => VERDICT_ORDER.indexOf(c.verdict), csv: (c) => c.verdict, render: (c) => <Verdict v={c.verdict} /> },
    { key: "hosts_ready", label: "Hosts ready", num: true, value: (c) => c.ready + c.active, render: (c) => `${int(c.ready + c.active)} / ${int(c.hosts)}` },
    { key: "dram_gib", label: "DRAM", num: true, render: (c) => gib(c.dram_gib) },
    { key: "tier_gib", label: "NVMe tier", num: true, render: (c) => (c.tier_gib ? gib(c.tier_gib) : dash) },
    { key: "active_pct", label: "Active", num: true, render: (c) => (c.active_pct > data.rules.active_dram_max_pct ? <Badge status="review" text={pct(c.active_pct)} /> : pct(c.active_pct)) },
    { key: "vram_gib", label: "vRAM running", num: true, render: (c) => gib(c.vram_gib) },
    { key: "supported_vram_gib", label: "vRAM it can run", num: true, render: (c) => gib(c.supported_vram_gib) },
    { key: "gain_gib", label: "Gain", num: true, render: (c) => (c.gain_gib ? <b>+{gib(c.gain_gib)}</b> : dash) },
    { key: "limited_by", label: "Limited by", hidden: true },
    { key: "dram_only_vms", label: "VMs in DRAM", num: true, render: (c) => int(c.dram_only_vms) },
    { key: "issue", label: "Main point", className: "clip", value: (c) => (c.issues[0]?.text ?? c.notes[0]?.text ?? ""), title: (c) => (c.issues[0]?.text ?? c.notes[0]?.text),
      render: (c) => (c.issues[0] ? <>{c.issues[0].text}{c.issues.length > 1 ? <span className="muted"> +{c.issues.length - 1}</span> : null}</> : c.notes[0]?.text ?? dash) },
  ];
  const hostCols: Col[] = [
    { key: "host", label: "Host", className: "nowrap", value: (h) => h.host,
      render: (h) => <><b style={{ fontWeight: 600 }}>{short(h.host)}</b><div className="muted" style={{ fontSize: 12 }}>{h.cluster}</div></> },
    { key: "cluster", label: "Cluster", hidden: true },
    { key: "verdict", label: "Verdict", value: (h) => VERDICT_ORDER.indexOf(h.verdict), csv: (h) => h.verdict, render: (h) => <Verdict v={h.verdict} /> },
    { key: "dram_gib", label: "DRAM", num: true, render: (h) => gib(h.dram_gib) },
    { key: "device", label: "NVMe device", className: "clip", value: (h) => h.device?.model ?? h.device?.device ?? "", title: (h) => h.device?.model,
      render: (h) => (h.device ? h.device.model ?? h.device.device : dash) },
    { key: "size", label: "Size", num: true, value: (h) => h.device?.capacity_gib ?? null,
      render: (h) => (h.device?.capacity_gib ? <span title={h.device.capacity_from_model ? "From the model name" : undefined}>{gib(h.device.capacity_gib)}{h.device.capacity_from_model ? "*" : ""}</span> : dash) },
    { key: "class", label: "Memory Tiering list", value: (h) => h.device?.mt_status ?? "",
      render: (h) => (h.device ? <Klass r={h.device} /> : dash) },
    { key: "tier_gib", label: "Tier", num: true, render: (h) => (h.tier_gib ? gib(h.tier_gib) : dash) },
    { key: "active_pct", label: "Active", num: true, render: (h) => pct(h.active_pct) },
    { key: "nvme", label: "NVMe devices", num: true, render: (h) => `${int(h.nvme_usable)} / ${int(h.nvme)}`, value: (h) => h.nvme },
    { key: "esx_label", label: "ESX today", className: "nowrap", hidden: true },
    { key: "checks", label: "Points", className: "clip", value: (h) => (h.checks as Check[]).map((c) => c.text).join("; "),
      title: (h) => (h.checks as Check[]).map((c) => c.text).join("\n"),
      render: (h) => {
        const top = (h.checks as Check[]).find((c) => c.level === "fail") ?? (h.checks as Check[]).find((c) => c.level === "warn");
        return top ? top.text : dash;
      } },
  ];
  const devCols: Col[] = [
    { key: "host", label: "Host", className: "nowrap", value: (d) => d.host,
      render: (d) => <><b style={{ fontWeight: 600 }}>{short(d.host)}</b><div className="muted" style={{ fontSize: 12 }}>{d.cluster}</div></> },
    { key: "cluster", label: "Cluster", hidden: true },
    { key: "model", label: "Model", className: "clip", title: (d) => d.model, render: (d) => d.model ?? dash },
    { key: "capacity_gib", label: "Size", num: true, render: (d) => (d.capacity_gib ? `${gib(d.capacity_gib)}${d.capacity_from_model ? "*" : ""}` : dash) },
    { key: "use", label: "In use by", value: (d) => d.use_label, render: (d) => <Badge status={USE_TONE[d.use] ?? "na"} text={d.use_label} /> },
    { key: "mt_status", label: "Memory Tiering list", value: (d) => d.mt_status ?? "", render: (d) => <Klass r={d} /> },
    { key: "ssd_status", label: "vSAN SSD list", value: (d) => d.ssd_status ?? "", render: (d) => <Klass r={d} prefix="ssd" /> },
    { key: "transport", label: "Transport" },
    { key: "datastores", label: "Datastores", className: "clip", render: (d) => d.datastores || dash },
    { key: "device", label: "Device", hidden: true }, { key: "adapter", label: "Adapter", hidden: true }, { key: "driver", label: "Driver", hidden: true },
    { key: "mt_model", label: "Memory Tiering entry", hidden: true }, { key: "mt_match", label: "Matched by", hidden: true },
    { key: "ssd_model", label: "vSAN SSD entry", hidden: true }, { key: "ssd_tiers", label: "vSAN tiers", hidden: true },
    { key: "data_source", label: "From", hidden: true },
  ];
  const vmCols: Col[] = [
    { key: "vm", label: "VM", render: (v) => <b style={{ fontWeight: 600 }}>{v.vm}</b> },
    { key: "cluster", label: "Cluster", className: "nowrap" },
    { key: "host", label: "Host", className: "nowrap", value: (v) => v.host, render: (v) => short(v.host) },
    { key: "cpus", label: "vCPUs", num: true, render: (v) => int(v.cpus) },
    { key: "memory_gib", label: "Memory", num: true, render: (v) => gib(v.memory_gib) },
    { key: "reasons", label: "Why it stays in DRAM", className: "wrap", value: (v) => (v.reasons as string[]).join(", ") },
  ];
  const tabs: { key: TabId; label: string; count?: number }[] = [
    { key: "clusters", label: "Clusters", count: data.clusters.length },
    { key: "hosts", label: "Hosts", count: data.hosts.length },
    { key: "devices", label: "NVMe devices", count: data.devices.length },
    { key: "vms", label: "VMs kept in DRAM", count: data.dram_only.length },
    { key: "method", label: "How it is judged" },
  ];
  const lists = data.lists;

  return (
    <div className="page">
      <PageHead title="Memory tiering"
        sub={`Can each cluster turn on NVMe Memory Tiering in VCF ${data.release} with the NVMe devices its hosts already have? Hardware, workload fit and the memory it would add, from Broadcom's vSphere 9.1 guidance.`}>
        <label className="row" style={{ gap: 8 }}>
          <span className="muted">DRAM : NVMe</span>
          <select className="input sm" value={r} onChange={(e) => setRatio(Number(e.target.value))} aria-label="NVMe tier as a share of DRAM">
            {RATIOS.map((x) => <option key={x} value={x}>{x === 100 ? "1 : 1 (100%, default)" : `${x}%`}</option>)}
          </select>
        </label>
      </PageHead>
      <div className="stack">
        {!data.data.disk_sheet && (
          <Banner kind="warn">
            This export does not list the hosts' disks: RVTools shows only the NVMe adapters, so device sizes and whether vSAN or a datastore
            already uses them are not known. Collect with VEAT Collector 1.7 or later for the full assessment.
          </Banner>
        )}
        {!lists.memtier.loaded ? (
          <Banner>
            Upload the Compatibility Guide's <b>Memory Tiering</b> list under <Link to="/hcl">Administration › Update HCL</Link> to check each NVMe
            device (Broadcom asks for Endurance Class D and Performance Class F or G).{!lists.ssd.loaded && " The vSAN SSD list also tells a drive that is certified for vSAN but not for tiering."}
          </Banner>
        ) : !lists.ssd.loaded ? (
          <Banner>
            Upload the <b>vSAN SSD</b> list too (<Link to="/hcl">Administration › Update HCL</Link>): it tells a drive that is certified for vSAN
            but not for tiering apart from one the guide does not know.
          </Banner>
        ) : null}
        <div className="grid gauto">
          <Tile label="Clusters ready" value={`${int(s.clusters_ready)} / ${int(s.clusters)}`}
            foot={`${int(s.clusters_review)} to review · ${int(s.clusters_not_ready)} not ready`} />
          <Tile label="Hosts ready" value={`${int(s.hosts_ready)} / ${int(s.hosts)}`}
            foot={s.hosts_active ? `${plural(s.hosts_active, "host")} already tiering` : "No host tiers today"} />
          <Tile label="NVMe devices" value={int(s.nvme_devices)}
            foot={`${int(s.nvme_free)} free${lists.memtier.loaded ? ` · ${int(s.nvme_listed)} on the Memory Tiering list` : ""}`} />
          <Tile label="Memory with tiering" value={gib((s.dram_gib ?? 0) + (s.tier_gib ?? 0))}
            foot={s.tier_gib ? `${gib(s.dram_gib)} DRAM + ${gib(s.tier_gib)} NVMe tier` : `${gib(s.dram_gib)} DRAM, no NVMe tier yet`} />
          <Tile label="More vRAM it could run" value={s.gain_gib ? `+${gib(s.gain_gib)}` : "–"}
            foot={`Within ${int(data.rules.active_dram_max_pct)}% active memory, no overcommit, ${plural(data.ha_failures, "host")} down per cluster`} />
          <Tile label="VMs kept in DRAM" value={int(s.dram_only_vms)} foot="Fault Tolerance, low latency, passthrough, vGPU, large VMs" />
        </div>
        <Tabs value={tab} onChange={setTab} tabs={tabs} />
        {tab === "clusters" && (
          <Card title="Clusters" hint="Click a cluster for its hosts, what to address and the VMs that stay in DRAM" flush>
            <DataTable rows={data.clusters} cols={clusterCols} rowKey={(c) => `${c.source_id}|${c.cluster}`} csv="memory-tiering-clusters"
              onRow={setOpen} isSelected={(c) => c === open} />
          </Card>
        )}
        {tab === "hosts" && (
          <Card title="Hosts" hint="The NVMe device VEAT would use for the tier on each host (* size read from the model name)" flush>
            <DataTable rows={data.hosts} cols={hostCols} rowKey={(h) => `${h.source_id}|${h.host}`} csv="memory-tiering-hosts" search />
          </Card>
        )}
        {tab === "devices" && (
          <Card title="NVMe devices" hint={data.data.disk_sheet ? "Every NVMe device of every host (VEAT Collector vHostDisk)" : "NVMe adapters from vHBA: one per local NVMe drive, without size or use"} flush>
            <DataTable rows={data.devices} cols={devCols} rowKey={(d, i) => `${d.source_id}|${d.host}|${d.device}|${i}`} csv="memory-tiering-nvme-devices" search />
          </Card>
        )}
        {tab === "vms" && (
          <Card title="VMs kept in DRAM" hint="Running VMs Memory Tiering keeps in DRAM (what an export shows: confidential, 1 GB page, preallocated, nested and vQAT VMs are not visible)" flush>
            <DataTable rows={data.dram_only} cols={vmCols} rowKey={(v, i) => `${v.source_id}|${v.vm}|${i}`} csv="memory-tiering-dram-vms" search />
          </Card>
        )}
        {tab === "method" && (
          <Card title="How VEAT judges Memory Tiering" hint={`Reference pack rules checked ${data.rules.checked} (${data.rules.confidence})`}>
            <div className="stack" style={{ gap: 10 }}>
              <p style={{ margin: 0 }}>{data.rules.note}</p>
              {data.release_note && <p style={{ margin: 0 }}><b>VCF {data.release}.</b> {data.release_note}</p>}
              <p style={{ margin: 0 }}><b>Device.</b> {data.rules.device}</p>
              <p style={{ margin: 0 }}><b>Workload.</b> {data.rules.workload}</p>
              <p style={{ margin: 0 }}><b>VMs kept in DRAM.</b> {data.rules.dram_only}</p>
              <p style={{ margin: 0 }}><b>Not supported with Memory Tiering:</b> {(data.rules.unsupported as string[]).join("; ")}.</p>
              <p style={{ margin: 0 }}>
                <b>Capacity.</b> The NVMe tier is DRAM × the ratio ({data.ratio_pct}%), capped at {int(data.rules.max_tier_gib / 1024)} TB and at the
                device's size. "vRAM it can run" is DRAM + tier with the largest {data.ha_failures === 1 ? "host" : `${data.ha_failures} hosts`} down (the project's HA setting),
                and no more than keeps active memory at {int(data.rules.active_dram_max_pct)}% of DRAM at today's active/vRAM proportion; the gain
                is that against the same limits without tiering.
              </p>
              <p className="muted small" style={{ margin: 0 }}>
                Sources:{" "}
                {Object.entries(data.sources).map(([k, u], i) => (
                  <Fragment key={k}>{i ? " · " : ""}<a href={u} target="_blank" rel="noreferrer">{{
                    requirements: "Memory Tiering over NVMe (vSphere 9.1)", best_practices: "Considerations and best practices",
                    vm_profiles: "VM profiles", vcf90: "vSphere 9.0", vcf91: "VCF 9.1 enhancements", list: "Compatibility Guide: Memory Tiering",
                  }[k] ?? k}</a></Fragment>
                ))}
              </p>
            </div>
          </Card>
        )}
      </div>
      {open && <ClusterDrawer c={open} data={data} onClose={() => setOpen(null)} />}
    </div>
  );
}

export default function MemoryTiering() {
  return <NeedsData><Body /></NeedsData>;
}
