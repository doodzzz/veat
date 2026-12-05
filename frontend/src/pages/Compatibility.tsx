import { useState } from "react";
import { api } from "../api";
import type { Row } from "../api";
import { BarList, CPU_STATUSES, StackBar, segmentsOf } from "../components/charts";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, ErrorBox, Loading, PageHead, Segmented, Spinner, Tabs, Tile } from "../components/ui";
import { date, int, speed } from "../format";
import { usePid, useProject, useRefreshProject, useView } from "../hooks";
import { FindingsGrid } from "./Findings";

type Tab = "cpu" | "devices" | "esx" | "guests" | "hw" | "findings";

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
}

/** One status column per vSphere release; the project's target release is highlighted. */
function versionCols(versions: string[], target: string, basis = true): Col[] {
  return [
    ...versions.map((v): Col => ({
      key: `v${v}`, label: `vSphere ${v}${v === target ? " · target" : ""}`, value: (r) => r.status[v],
      thClass: v === target ? "target" : undefined, className: v === target ? "target" : undefined, render: (r) => <Badge status={r.status[v]} />,
    })),
    ...(basis ? [
      { key: "confidence", label: "Basis", render: (r: Row) => (r.confidence ? <Badge status={r.confidence === "verified" ? "verified" : "indicative"} text={r.confidence} /> : <span className="muted">–</span>) },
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
        <Banner>
          <b>Verified</b> entries were checked against the cited Broadcom source when the reference pack was built; <b>indicative</b> entries are
          best knowledge and must be confirmed in the{" "}
          <a href={data.sources.bcg} target="_blank" rel="noreferrer">Broadcom Compatibility Guide</a> before a design decision. Server model,
          firmware and exact adapter certification are not in RVTools and are not assessed here.
        </Banner>
        <div>
          <Tabs value={tab} onChange={setTab} tabs={[
            { key: "cpu", label: "CPUs", count: data.cpus.length }, { key: "devices", label: "I/O devices", count: data.devices.length },
            { key: "esx", label: "ESXi upgrade path", count: data.esx.length }, { key: "guests", label: "Guest OS", count: data.guests.length },
            { key: "hw", label: "Virtual hardware" }, { key: "findings", label: "Findings" }]} />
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
