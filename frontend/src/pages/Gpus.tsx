import { Fragment, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Row } from "../api";
import { BarList } from "../components/charts";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, Drawer, ErrorBox, Loading, PageHead, Tabs, Tile } from "../components/ui";
import { gib, int, mib, plural } from "../format";
import { usePid, useProject, useView } from "../hooks";

interface GpuData {
  summary: Row;
  models: Row[];
  hosts: Row[];
  vms: Row[];
  types: Row[];
  profiles: Row[];
  hcl_loaded: boolean;
}

type TabId = "models" | "hosts" | "vms" | "profiles";

const short = (fqdn: string) => String(fqdn ?? "").split(".")[0];
const dash = <span className="muted">–</span>;
const text = (v: unknown) => (v === null || v === undefined || v === "" ? dash : String(v));
const yes = (v: unknown) => (v === null || v === undefined ? dash : v ? "Yes" : "No");
const HCL_ORDER = ["not_listed", "no_match", "listed"];

function hcl(status: unknown, r: Row): ReactNode {
  if (!status) return dash;
  const tip = r.hcl_model ? `${r.hcl_model}${r.hcl_releases ? ` · listed for ${r.hcl_releases}` : ""}${r.hcl_match ? ` · by ${r.hcl_match}` : ""}` : undefined;
  return <span title={tip}><Badge status={status} /></span>;
}

// How a GPU is shared, in the tones the rest of VEAT uses: dedicated passthrough pins its VM to the host.
const MODE_TONE: Record<string, string> = { vGPU: "ready", "Shared graphics (vSGA)": "ready", "DirectPath I/O": "review", "Not in use": "na" };
const Mode = ({ v }: { v: unknown }) => (v ? <Badge status={MODE_TONE[String(v)] ?? "na"} text={String(v)} /> : dash);

function GpuDrawer({ g, data, onClose }: { g: Row; data: GpuData; onClose: () => void }) {
  const pid = usePid();
  const vms = data.vms.filter((v) => v.source_id === g.source_id && v.host === g.host && (!v.pci || v.pci === g.pci));
  const facts: [string, ReactNode][] = [
    ["Host", <Link to={`/p/${pid}/clusters/${g.source_id}/${encodeURIComponent(g.cluster)}`}>{g.host}</Link>],
    ["Cluster", g.cluster], ["PCI address", <span className="mono">{g.pci}</span>],
    ["Vendor", text(g.vendor)], ["PCI IDs", <span className="mono" title="VID:DID SVID:SSID">{text(g.pci_ids)}</span>],
    ["Used as", <Mode v={g.mode} />], ["Graphics type", <>{text(g.graphics_type)}{g.configured_type && g.configured_type !== g.graphics_type ? <span className="muted"> (configured: {g.configured_type})</span> : null}</>],
    ["GPU memory", mib(g.memory_mib)],
    ["Passthrough", <>capable {yes(g.pt_capable)} · enabled {yes(g.pt_enabled)} · active {yes(g.pt_active)}</>],
    ["SR-IOV VFs", int(g.sriov_vfs)], ["Assignment policy", text(g.assignment_policy)],
    ["Host vGPU profiles", <div className="list-cell mono">{text(g.host_vgpu_profiles)}</div>],
    ["Compatibility Guide", g.hcl_status ? <>{hcl(g.hcl_status, g)} <span className="muted">VCF 9.1:</span> {hcl(g.hcl_status_vcf, g)}
      {g.hcl_model && <div className="sub">{g.hcl_model}{g.hcl_releases ? `, listed for ${g.hcl_releases}` : ""}{g.hcl_match ? ` (by ${g.hcl_match})` : ""}</div>}</>
      : data.hcl_loaded ? dash : <span className="muted">GPUs list not uploaded</span>],
  ];
  return (
    <Drawer title={g.model} sub={<><span className="mono">{g.pci}</span> · {short(g.host)}</>} onClose={onClose}>
      <div className="stack" style={{ gap: 16 }}>
        <dl className="facts">{facts.map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>)}</dl>
        <div>
          <h3>{plural(g.num_vms ?? 0, "VM")} on this GPU</h3>
          {vms.length ? (
            <ul className="objlist">{vms.map((v) => (
              <li key={`${v.vm}|${v.device}`}>{v.vm} <span className="muted">· {v.gpu_type}{v.vgpu_profile ? ` ${v.vgpu_profile}` : ""}{v.is_on ? "" : " · powered off"}</span></li>))}
            </ul>
          ) : g.vms ? <div className="list-cell">{g.vms}</div> : <div className="muted">None.</div>}
        </div>
      </div>
    </Drawer>
  );
}

function Body() {
  const pid = usePid();
  const { data: project } = useProject();
  const { data, error, isLoading } = useView<GpuData>("gpus");
  const [tab, setTab] = useState<TabId>("models");
  const [open, setOpen] = useState<Row | null>(null);
  if (isLoading) return <Loading />;
  if (error || !data || !project) return <div className="page"><ErrorBox error={error} /></div>;
  const s = data.summary;
  const target = project.settings.target_version;
  const hclCols = (data.hcl_loaded ? [
    { key: "hcl_status", label: `HCL ${target}`, value: (r: Row) => HCL_ORDER.indexOf(r.hcl_status), csv: (r: Row) => r.hcl_status,
      render: (r: Row) => hcl(r.hcl_status, r) },
    { key: "hcl_status_vcf", label: "HCL VCF 9.1", value: (r: Row) => HCL_ORDER.indexOf(r.hcl_status_vcf), csv: (r: Row) => r.hcl_status_vcf,
      render: (r: Row) => hcl(r.hcl_status_vcf, r) },
    { key: "hcl_model", label: "Compatibility Guide entry", hidden: true },
  ] : []) as Col[];
  const hclListed = data.models.filter((m) => m.hcl_status_vcf === "listed").reduce((a, m) => a + m.gpus, 0);
  const hclOther = data.models.filter((m) => m.hcl_status_vcf && m.hcl_status_vcf !== "listed");

  const modelCols: Col[] = [
    { key: "model", label: "GPU model", render: (r) => <div style={{ minWidth: 200 }}><b style={{ fontWeight: 600 }}>{r.model}</b><div className="muted" style={{ fontSize: 12 }}>{r.vendor}</div></div> },
    { key: "vendor", label: "Vendor", hidden: true },
    { key: "ids", label: "VID:DID", className: "mono" },
    { key: "gpus", label: "GPUs", num: true, render: (r) => int(r.gpus) },
    { key: "hosts", label: "Hosts", num: true, render: (r) => int(r.hosts) },
    { key: "memory_gib", label: "Memory", num: true, render: (r) => gib(r.memory_gib) },
    { key: "modes", label: "Used as", className: "nowrap" },
    { key: "vms", label: "VMs", num: true, render: (r) => int(r.vms) },
    ...hclCols,
    { key: "clusters", label: "Clusters", className: "clip", title: (r) => r.clusters },
  ];
  const hostCols: Col[] = [
    { key: "host", label: "Host", className: "nowrap", value: (r) => r.host,
      render: (r) => <><b style={{ fontWeight: 600 }}>{short(r.host)}</b><div className="muted" style={{ fontSize: 12 }}>{r.cluster}</div></> },
    { key: "cluster", label: "Cluster", hidden: true },
    { key: "pci", label: "PCI address", className: "mono nowrap" },
    { key: "model", label: "Model", className: "clip", title: (r) => r.model },
    { key: "pci_ids", label: "PCI IDs", className: "mono nowrap", title: () => "VID:DID SVID:SSID" },
    { key: "mode", label: "Used as", render: (r) => <Mode v={r.mode} /> },
    { key: "memory_mib", label: "Memory", num: true, render: (r) => mib(r.memory_mib) },
    { key: "num_vms", label: "VMs", num: true, render: (r) => int(r.num_vms) },
    { key: "vms", label: "VM names", className: "clip", title: (r) => r.vms ?? undefined, render: (r) => r.vms || dash },
    { key: "pt_active", label: "Passthrough active", hidden: true }, { key: "sriov_vfs", label: "SR-IOV VFs", hidden: true },
    { key: "assignment_policy", label: "Assignment policy", hidden: true }, { key: "host_vgpu_profiles", label: "Host vGPU profiles", hidden: true },
    ...hclCols,
  ];
  const vmCols: Col[] = [
    { key: "vm", label: "VM", render: (r) => <><b style={{ fontWeight: 600 }}>{r.vm}</b>{!r.is_on && <span className="muted"> · {String(r.powerstate ?? "").replace(/^powered/, "powered ").toLowerCase()}</span>}</> },
    { key: "powerstate", label: "Power", hidden: true },
    { key: "gpu_type", label: "Type", className: "nowrap" },
    { key: "vgpu_profile", label: "vGPU profile", className: "mono", render: (r) => text(r.vgpu_profile) },
    { key: "model", label: "GPU", className: "clip", title: (r) => r.model ?? undefined, render: (r) => text(r.model) },
    { key: "vmotion", label: "vMotion", value: (r) => (r.gpu_type === "vGPU" ? r.vmotion_supported : r.gpu_type === "Shared graphics (vSGA)" ? true : false),
      render: (r) => (r.gpu_type === "vGPU" ? (r.vmotion_supported ? "Yes" : <Badge status="review" text="No" />)
        : r.gpu_type === "Shared graphics (vSGA)" ? "Yes" : <Badge status="review" text="No (passthrough)" />) },
    { key: "graphics_memory_mib", label: "3D memory", num: true, render: (r) => (r.graphics_memory_mib ? mib(r.graphics_memory_mib) : dash) },
    { key: "host", label: "Host", className: "nowrap", render: (r) => text(r.host && short(r.host)), value: (r) => r.host },
    { key: "cluster", label: "Cluster", className: "nowrap" },
    { key: "pci", label: "Host PCI address", hidden: true }, { key: "vid", label: "VID", hidden: true }, { key: "did", label: "DID", hidden: true },
    { key: "custom_label", label: "Custom label", hidden: true }, { key: "os", label: "Guest OS", hidden: true },
    ...(data.hcl_loaded ? [{ key: "hcl_status_vcf", label: "HCL VCF 9.1", render: (r: Row) => hcl(r.hcl_status_vcf, r) }] as Col[] : []),
  ];
  const profileCols: Col[] = [
    { key: "profile", label: "vGPU profile", className: "mono", render: (r) => <b>{r.profile}</b> },
    { key: "vms", label: "VMs", num: true, render: (r) => int(r.vms) },
    { key: "running", label: "Running", num: true, render: (r) => int(r.running) },
    { key: "vmotion", label: "vMotion", render: (r) => (r.vmotion ? "Yes" : <Badge status="review" text="Not on every VM" />) },
    { key: "clusters", label: "Clusters", className: "clip", title: (r) => r.clusters },
  ];
  const tabs: { key: TabId; label: string; count?: number }[] = [
    { key: "models", label: "GPU models", count: data.models.length },
    { key: "hosts", label: "Host GPUs", count: data.hosts.length },
    { key: "vms", label: "VM GPUs", count: data.vms.length },
    ...(data.profiles.length ? [{ key: "profiles" as TabId, label: "vGPU profiles", count: data.profiles.length }] : []),
  ];

  return (
    <div className="page">
      <PageHead title="GPUs"
        sub="The physical GPUs of the hosts and the GPU devices of the VMs (vGPU, DirectPath I/O, Dynamic DirectPath I/O and shared graphics), from the VEAT Collector export." />
      <div className="stack">
        <div className="grid gauto">
          <Tile label="Physical GPUs" value={int(s.gpus)} foot={`${plural(s.hosts, "host")} · ${plural(s.clusters, "cluster")}`} />
          <Tile label="GPU memory" value={gib(s.memory_gib)}
            foot={`${int(s.vgpu_gpus)} shared as vGPU · ${int(s.passthrough_gpus)} passthrough · ${int(s.idle_gpus)} not in use`} />
          <Tile label="VMs with a GPU" value={int(s.vms)} foot={`${int(s.vms_on)} powered on · ${plural(s.vm_devices, "device")}`} />
          <Tile label="Cannot be live-migrated" value={int(s.vms_pinned)}
            foot={s.vms_pinned ? <Link to={`/p/${pid}/findings?rule=VM-GPU-PINNED`}>DirectPath I/O or vGPU without vMotion</Link> : "Every GPU VM can be vMotioned"} />
          {data.hcl_loaded && (
            <Tile label="Listed for VCF 9.1" value={`${int(hclListed)} / ${int(s.gpus)}`}
              foot={hclOther.length ? `${hclOther.map((m) => m.model).slice(0, 2).join(", ")}${hclOther.length > 2 ? ` +${hclOther.length - 2}` : ""} not listed or no match` : "Every GPU model is listed"} />
          )}
        </div>
        {!data.hcl_loaded && (
          <Banner>
            Upload the Broadcom Compatibility Guide's GPUs export under <Link to="/hcl">Administration › Update HCL</Link> to check these GPUs:
            VEAT matches them by PCI device ID, then by model name, and VM vGPU profiles by the GPU they name.
          </Banner>
        )}
        <div className="grid g2">
          <Card title="GPUs by use" hint="How each physical GPU is shared">
            <BarList items={Object.entries(data.hosts.reduce<Record<string, number>>((a, g) => ({ ...a, [g.mode]: (a[g.mode] ?? 0) + 1 }), {}))
              .map(([name, value]) => ({ name, value }))} />
          </Card>
          <Card title="VM GPU devices by type" hint="vGPU and shared graphics can be vMotioned; passthrough devices pin the VM to its host">
            <BarList items={data.types.map((t) => ({ name: t.name, value: t.devices, detail: plural(t.vms, "VM") }))} />
          </Card>
        </div>
        <Tabs value={tab} onChange={setTab} tabs={tabs} />
        {tab === "models" && (
          <Card title="GPU models" hint="Grouped by vSphere's device name; the Compatibility Guide status is by PCI device ID where the list has one" flush>
            <DataTable rows={data.models} cols={modelCols} rowKey={(r) => r.model} csv="gpu-models" />
          </Card>
        )}
        {tab === "hosts" && (
          <Card title="Host GPUs" hint="One row per physical GPU; SR-IOV virtual functions are folded into their GPU. Click a GPU for its details and VMs." flush>
            <DataTable rows={data.hosts} cols={hostCols} rowKey={(r) => `${r.source_id}|${r.host}|${r.pci}`} csv="host-gpus" search
              onRow={setOpen} isSelected={(r) => r === open} />
          </Card>
        )}
        {tab === "vms" && (
          <Card title="VM GPUs" hint="One row per GPU device of a VM. A powered-off vGPU VM has no GPU assigned, so its model is empty." flush>
            <DataTable rows={data.vms} cols={vmCols} rowKey={(r, i) => `${r.source_id}|${r.vm}|${r.device}|${i}`} csv="vm-gpus" search />
          </Card>
        )}
        {tab === "profiles" && (
          <Card title="vGPU profiles in use" hint="Profiles of the VMs' vGPU devices (VM classes of Supervisors are under Supervisors & VPCs)" flush>
            <DataTable rows={data.profiles} cols={profileCols} rowKey={(r) => r.profile} csv="vgpu-profiles" />
          </Card>
        )}
      </div>
      {open && <GpuDrawer g={open} data={data} onClose={() => setOpen(null)} />}
    </div>
  );
}

export default function Gpus() {
  return <NeedsData><Body /></NeedsData>;
}
