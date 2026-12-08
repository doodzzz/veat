import { useState } from "react";
import { api } from "../api";
import type { Row } from "../api";
import { BarList, CPU_STATUSES, StackBar, segmentsOf } from "../components/charts";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, ErrorBox, Loading, PageHead, Segmented, Spinner, Tabs, Tile } from "../components/ui";
import { Link } from "react-router-dom";
import { date, int, speed } from "../format";
import { usePid, useProject, useRefreshProject, useView } from "../hooks";
import { FindingsGrid } from "./Findings";

type Tab = "hcl" | "cpu" | "devices" | "esx" | "guests" | "hw" | "findings";

interface Compat {
  target: string;
  versions: string[];
  max_hw: Record<string, number>;
  summary: { hosts: Record<string, number>; cores: Record<string, number>; vms_on_unsupported: number; device_hosts: number; guests: Record<string, number> };
  cpus: Row[];
  devices: Row[];
  guests: Row[];
  esx: Row[];
  hw_versions: Row[];
  sources: Record<string, string>;
  hcl: HclView;
}

interface HclView {
  lists: { category: string; title: string; loaded: boolean; file_name?: string; uploaded_at?: number; count?: number; releases?: string[] }[];
  servers: Row[]; cpus: Row[]; devices: Row[]; gpus: Row[]; host_gpus: Row[];
  summary: Record<string, Record<string, number>>;
}

type HclPart = "servers" | "cpus" | "devices" | "host_gpus" | "gpus";
const HCL_ORDER = ["not_listed", "no_match", "confirm", "listed"];

/** What the uploaded Broadcom Compatibility Guide lists say about this project's hardware. */
function HclTab({ h, target }: { h: HclView; target: string }) {
  const lists = Object.fromEntries(h.lists.map((l) => [l.category, l]));
  const parts: { key: HclPart; label: string; cat: string; rows: Row[] }[] = [
    { key: "servers", label: "Servers", cat: "server", rows: h.servers },
    { key: "cpus", label: "CPUs", cat: "cpu", rows: h.cpus },
    { key: "devices", label: "I/O devices", cat: "io", rows: h.devices },
    { key: "host_gpus", label: "GPUs", cat: "gpu", rows: h.host_gpus ?? [] },
    ...(h.gpus.length ? [{ key: "gpus" as HclPart, label: "VM class vGPU profiles", cat: "gpu", rows: h.gpus }] : []),
  ];
  const [part, setPart] = useState<HclPart>("servers");
  const cur = parts.find((p) => p.key === part)!;
  const statusCols: Col[] = [
    { key: "status", label: `vSphere ${target}`, value: (r) => HCL_ORDER.indexOf(r.status), csv: (r) => r.status, render: (r) => <Badge status={r.status} /> },
    { key: "status_vcf", label: "VCF 9.1", value: (r) => HCL_ORDER.indexOf(r.status_vcf), csv: (r) => r.status_vcf, render: (r) => <Badge status={r.status_vcf} /> },
  ];
  const cols: Record<HclPart, Col[]> = {
    servers: [
      { key: "model", label: "Server", render: (r) => <div style={{ minWidth: 200 }}><b style={{ fontWeight: 600 }}>{r.vendor} {r.model}</b><div className="muted" style={{ fontSize: 12 }}>{r.cpu_model}</div></div> },
      { key: "vendor", label: "Vendor", hidden: true }, { key: "cpu_model", label: "CPU", hidden: true },
      { key: "hosts", label: "Hosts", num: true, render: (r) => int(r.hosts) },
      ...statusCols,
      { key: "hcl_model", label: "Compatibility Guide entry", className: "wrap",
        render: (r) => (r.hcl_model ? <>{r.hcl_partner} {r.hcl_model}<div className="muted" style={{ fontSize: 12 }}>{r.cpu_series}</div></> : <span className="muted">–</span>) },
      { key: "releases", label: "Listed for" },
      { key: "detail", label: "Note", className: "wrap sub", value: (r) => r.note || r.detail },
      { key: "clusters", label: "Clusters", className: "clip", title: (r) => r.clusters },
    ],
    cpus: [
      { key: "cpu_model", label: "CPU model", render: (r) => <b style={{ fontWeight: 600 }}>{r.cpu_model}</b> },
      { key: "hosts", label: "Hosts", num: true, render: (r) => int(r.hosts) },
      ...statusCols,
      { key: "cpu_series", label: "CPU series", className: "wrap", render: (r) => r.cpu_series ?? <span className="muted">–</span> },
      { key: "basis", label: "Decided by", value: (r) => (r.basis === "server" ? "Systems / Servers" : r.basis === "cpu" ? "CPU Series" : "") },
      { key: "releases", label: "Listed for" },
      { key: "clusters", label: "Clusters", className: "clip", title: (r) => r.clusters },
    ],
    devices: [
      { key: "model", label: "Adapter", render: (r) => (
        <div style={{ minWidth: 220 }}><b style={{ fontWeight: 600 }}>{r.model}</b>
          <div className="muted" style={{ fontSize: 12 }}>{[r.kind, r.vendor, r.drivers].filter(Boolean).join(" · ")}</div>
          {r.pci_ids && <div className="muted mono" style={{ fontSize: 11.5 }} title="VID:DID SVID:SSID">{r.pci_ids}</div>}</div>) },
      { key: "kind", label: "Kind", hidden: true }, { key: "vendor", label: "Vendor", hidden: true },
      { key: "pci_ids", label: "PCI IDs", hidden: true }, { key: "drivers", label: "Drivers", hidden: true },
      { key: "devices", label: "Devices", num: true, render: (r) => int(r.devices) },
      { key: "hosts", label: "Hosts", num: true, render: (r) => int(r.hosts) },
      ...statusCols,
      { key: "hcl_model", label: "Compatibility Guide entry", className: "wrap",
        render: (r) => (r.hcl_model ? <>{String(r.hcl_model).toLowerCase().startsWith(String(r.hcl_brand ?? "").toLowerCase()) ? r.hcl_model : `${r.hcl_brand} ${r.hcl_model}`}{r.restricted && <> <Badge status="review" text="Restricted" /></>}
          <div className="muted" style={{ fontSize: 12 }}>{r.hcl_type} · by {r.match}{r.candidates > 1 ? ` · ${r.candidates} entries` : ""}</div></> : <span className="muted">–</span>) },
      { key: "releases", label: "Listed for" },
      { key: "clusters", label: "Clusters", className: "clip", title: (r) => r.clusters },
    ],
    host_gpus: [
      { key: "model", label: "GPU", render: (r) => (
        <div style={{ minWidth: 200 }}><b style={{ fontWeight: 600 }}>{r.model}</b>
          <div className="muted" style={{ fontSize: 12 }}>{[r.vendor, r.modes].filter(Boolean).join(" · ")}</div>
          {r.pci_ids && <div className="muted mono" style={{ fontSize: 11.5 }} title="VID:DID SVID:SSID">{r.pci_ids}</div>}</div>) },
      { key: "vendor", label: "Vendor", hidden: true }, { key: "pci_ids", label: "PCI IDs", hidden: true }, { key: "modes", label: "Used as", hidden: true },
      { key: "gpus", label: "GPUs", num: true, render: (r) => int(r.gpus) },
      { key: "hosts", label: "Hosts", num: true, render: (r) => int(r.hosts) },
      ...statusCols,
      { key: "hcl_model", label: "Compatibility Guide entry", className: "wrap",
        render: (r) => (r.hcl_model ? <>{r.hcl_model}<div className="muted" style={{ fontSize: 12 }}>by {r.match}</div></> : <span className="muted">–</span>) },
      { key: "releases", label: "Listed for" },
      { key: "clusters", label: "Clusters", className: "clip", title: (r) => r.clusters },
    ],
    gpus: [
      { key: "profile", label: "vGPU profile", className: "mono", render: (r) => <b>{r.profile}</b> },
      { key: "gpu", label: "GPU" }, { key: "vm_classes", label: "VM classes" },
      { key: "supervisors", label: "Supervisors", value: (r) => (r.supervisors ?? []).join(", ") },
      ...statusCols,
      { key: "hcl_model", label: "Compatibility Guide entry", className: "wrap" },
      { key: "releases", label: "Listed for" },
    ],
  };
  const loaded = lists[cur.cat]?.loaded || (part === "cpus" && lists.server?.loaded);
  return (
    <div className="card">
      <DataTable rows={cur.rows} cols={cols[part]} rowKey={(_r, i) => `${part}-${i}`} csv={`compatibility-hcl-${part}`} search maxHeight={MAX_H}
        initialSort={{ key: "status_vcf", dir: "asc" }}
        empty={loaded ? "Nothing in this project to match." : <>No {lists[cur.cat]?.title ?? cur.label} list uploaded: <Link to="/hcl">Administration › Update HCL</Link>.</>}
        toolbar={<Segmented label="Category" value={part} onChange={setPart}
          options={parts.map((p) => ({ key: p.key, label: `${p.label} ${p.rows.length || ""}`.trim() }))} />} />
    </div>
  );
}

/** One status column per vSphere release; the project's target release is highlighted. */
function versionCols(versions: string[], target: string, basis = true): Col[] {
  return [
    ...versions.map((v): Col => ({
      key: `v${v}`, label: `vSphere ${v}${v === target ? " · target" : ""}`, value: (r) => r.status[v],
      thClass: v === target ? "target" : undefined, className: v === target ? "target" : undefined, render: (r) => <Badge status={r.status[v]} />,
    })),
    ...(basis ? [
      { key: "confidence", label: "Basis", render: (r: Row) => (r.confidence === "hcl" ? <Badge status="hcl" text="Compatibility Guide" />
        : r.confidence ? <Badge status={r.confidence === "verified" ? "verified" : "indicative"} text={r.confidence} /> : <span className="muted">–</span>) },
      { key: "note", label: "Note", className: "wrap sub" },
    ] : []),
  ];
}

const MAX_H = "calc(100vh - 360px)";

function CompatibilityBody() {
  const pid = usePid();
  const { data: project } = useProject();
  const refresh = useRefreshProject();
  const { data, error, isLoading } = useView<Compat>("compatibility");
  const [tab, setTab] = useState<Tab>("cpu");
  const [switching, setSwitching] = useState(false);
  if (isLoading) return <Loading />;
  if (error || !data || !project) return <div className="page"><ErrorBox error={error} /></div>;
  const { target, versions, summary } = data;
  const hclLoaded = (data.hcl?.lists ?? []).filter((l) => l.loaded);
  const bad = (summary.hosts.discontinued ?? 0) + (summary.hosts.not_supported ?? 0);
  const setTarget = async (v: string) => {
    setSwitching(true);
    try {
      await api.patch(`/projects/${pid}`, { settings: { target_version: v } });
      await refresh();
    } finally {
      setSwitching(false);
    }
  };

  return (
    <div className="page">
      <PageHead title="Hardware and software compatibility"
        sub="CPU generations, I/O device drivers, ESXi upgrade paths and guest operating systems against each vSphere release. Changing the target re-runs the analysis for the whole project.">
        {switching && <Spinner />}
        <Segmented label="Target vSphere release" value={target} onChange={(v) => void setTarget(v)}
          options={versions.map((v) => ({ key: v, label: `vSphere ${v}` }))} />
      </PageHead>
      <div className="stack">
        <div className="grid g4">
          <Tile label={`Hosts with a CPU supported on ${target}`} value={int((summary.hosts.supported ?? 0) + (summary.hosts.deprecated ?? 0))}
            foot={`${int(summary.hosts.deprecated ?? 0)} of them deprecated`} />
          <Tile label="Hosts that cannot run the target" value={int(bad)} foot={`${int((summary.cores.discontinued ?? 0) + (summary.cores.not_supported ?? 0))} cores to replace`} />
          <Tile label="VMs on those hosts" value={int(summary.vms_on_unsupported)} foot="Powered on, need a new home" />
          <Tile label="Hosts with removed I/O devices" value={int(summary.device_hosts)} foot="Driver not present in the target" />
        </div>
        <Card title={`Hosts by CPU support on vSphere ${target}`}>
          <StackBar segments={segmentsOf(summary.hosts, CPU_STATUSES).filter((s) => s.value > 0 || s.key === "supported")} unit="hosts" />
        </Card>
        {hclLoaded.length > 0 ? (
          <Banner>
            The Broadcom Compatibility Guide lists uploaded under <Link to="/hcl">Administration › Update HCL</Link> ({hclLoaded.map((l) => `${l.title}, ${date(l.uploaded_at)}`).join("; ")})
            decide the status of every server, CPU, adapter and GPU they match; anything they do not cover shows <b>No HCL Match</b> and keeps
            VEAT's built-in rules. See the <a href="#" onClick={(e) => { e.preventDefault(); setTab("hcl"); }}>Compatibility Guide</a> tab.
          </Banner>
        ) : (
          <Banner>
            <b>Verified</b> entries were checked against the cited Broadcom source when the reference pack was built; <b>indicative</b> entries are
            best knowledge and must be confirmed in the{" "}
            <a href={data.sources.bcg} target="_blank" rel="noreferrer">Broadcom Compatibility Guide</a> before a design decision. Upload the guide's
            Servers, CPU Series, IO Devices and GPUs exports under <Link to="/hcl">Administration › Update HCL</Link> to check server models and
            adapters too.
          </Banner>
        )}
        <div>
          <Tabs value={tab} onChange={setTab} tabs={[
            ...(hclLoaded.length ? [{ key: "hcl" as Tab, label: "Compatibility Guide", count: data.hcl.servers.length + data.hcl.devices.length + (data.hcl.host_gpus?.length ?? 0) + data.hcl.gpus.length }] : []),
            { key: "cpu", label: "CPUs", count: data.cpus.length }, { key: "devices", label: "I/O devices", count: data.devices.length },
            { key: "esx", label: "ESXi upgrade path", count: data.esx.length }, { key: "guests", label: "Guest OS", count: data.guests.length },
            { key: "hw", label: "Virtual hardware" }, { key: "findings", label: "Findings" }]} />
          {tab === "hcl" && <HclTab h={data.hcl} target={target} />}
          {tab === "cpu" && (
            <div className="card">
              <DataTable rows={data.cpus} rowKey={(r) => r.cpu_model} csv="compatibility-cpus" search maxHeight={MAX_H} cols={[
                { key: "cpu_model", label: "CPU model", render: (r) => <div style={{ minWidth: 260 }}><b style={{ fontWeight: 600 }}>{r.cpu_model}</b><div className="muted" style={{ fontSize: 12 }}>{r.hardware}</div></div> },
                { key: "hardware", label: "Hardware", hidden: true },
                { key: "family", label: "Family", render: (r) => <div style={{ minWidth: 180 }}>{r.family ?? <span className="muted">Unclassified</span>}<div className="muted" style={{ fontSize: 12 }}>{r.codename}</div></div> },
                { key: "codename", label: "Codename", hidden: true },
                { key: "hosts", label: "Hosts", num: true, render: (r) => int(r.hosts) },
                { key: "cores", label: "Cores", num: true, render: (r) => int(r.cores) },
                { key: "clusters", label: "Clusters", className: "clip", title: (r) => r.clusters },
                ...(hclLoaded.length ? [{ key: "hcl", label: "HCL", value: (r: Row) => r.hcl ?? "", render: (r: Row) => (r.hcl ? <Badge status={r.hcl} /> : <span className="muted">–</span>) }] : []),
                ...versionCols(versions, target),
              ]} />
            </div>
          )}
          {tab === "devices" && (
            <div className="card">
              <DataTable rows={data.devices} rowKey={(r) => `${r.kind}/${r.driver}`} csv="compatibility-devices" search maxHeight={MAX_H} cols={[
                { key: "driver", label: "Driver", className: "mono" }, { key: "kind", label: "Kind" },
                { key: "device", label: "Device", className: "clip", value: (r) => r.family ?? r.models, title: (r) => r.family ?? r.models,
                  render: (r) => <>{r.family ?? r.models ?? <span className="muted">–</span>}{r.max_speed_mbps ? <span className="muted"> · {speed(r.max_speed_mbps)}</span> : null}</> },
                { key: "max_speed_mbps", label: "Max speed Mb/s", num: true, render: (r) => (r.max_speed_mbps ? speed(r.max_speed_mbps) : "–") },
                { key: "devices", label: "Devices", num: true, render: (r) => int(r.devices) },
                { key: "hosts", label: "Hosts", num: true, render: (r) => int(r.hosts) },
                { key: "clusters", label: "Clusters", className: "clip", title: (r) => r.clusters },
                ...versionCols(versions, target),
              ]} />
            </div>
          )}
          {tab === "esx" && (
            <div className="card">
              <DataTable rows={data.esx} rowKey={(e) => e.label} csv="compatibility-esxi" cols={[
                { key: "label", label: "Installed release", value: (e) => e.num, csv: (e) => `ESXi ${e.label}`, render: (e) => <b>ESXi {e.label}</b> },
                { key: "hosts", label: "Hosts", num: true, render: (e) => int(e.hosts) },
                { key: "vms", label: "VMs on", num: true, render: (e) => int(e.vms) },
                { key: "clusters", label: "Clusters", className: "clip", title: (e) => e.clusters },
                { key: "eogs", label: "End of general support", render: (e) => (e.eogs
                  ? <>{date(e.eogs)} {new Date(e.eogs) < new Date() && <Badge status="critical" text="Ended" />}</> : <span className="muted">Not announced</span>) },
                { key: "path", label: `Path to vSphere ${target}`,
                  render: (e) => <Badge status={e.path.startsWith("intermediate") ? "remediate" : e.path.startsWith("direct") ? "ready" : "info"} text={e.path} /> },
              ]} />
            </div>
          )}
          {tab === "guests" && (
            <div className="card">
              <DataTable rows={data.guests} rowKey={(g) => g.os} csv="compatibility-guest-os" search maxHeight={MAX_H} cols={[
                { key: "os", label: "Guest OS (as reported by Tools or configuration)" },
                { key: "vms", label: "VMs", num: true, render: (g) => int(g.vms) },
                { key: "vms_on", label: "Powered on", num: true, render: (g) => int(g.vms_on) },
                { key: "vendor_eol", label: "Vendor end of support", render: (g) => (g.vendor_eol
                  ? <>{date(g.vendor_eol)} {new Date(g.vendor_eol) < new Date() && <Badge status="medium" text="Ended" />}</> : <span className="muted">–</span>) },
                ...versionCols(versions, target, false),
              ]} />
            </div>
          )}
          {tab === "hw" && (
            <Card title="VMs by virtual hardware version"
              hint={`vSphere ${target} creates VMs up to vmx-${data.max_hw[target] ?? "?"}. Older versions keep running; upgrade them to gain new CPU and device features.`}>
              <BarList items={data.hw_versions.map((h) => ({
                name: `vmx-${h.hw}`, value: h.vms,
                color: h.hw > (data.max_hw[target] ?? 99) ? "var(--crit)" : h.hw < project.settings.min_hw_version ? "var(--warn)" : undefined,
                note: h.hw > (data.max_hw[target] ?? 99) ? <span className="muted">· newer than target</span> : h.hw < project.settings.min_hw_version ? <span className="muted">· outdated</span> : undefined,
              }))} limit={20} />
            </Card>
          )}
          {tab === "findings" && <FindingsGrid pid={pid} track="compat" rule={null} onClearRule={() => {}} facets={["severity", "title", "cluster", "object_type"]} />}
        </div>
      </div>
    </div>
  );
}

export default function Compatibility() {
  return <NeedsData><CompatibilityBody /></NeedsData>;
}
