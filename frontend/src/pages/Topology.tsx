import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { Row } from "../api";
import { Icon } from "../components/icons";
import { NeedsData } from "../components/Layout";
import { RoleTags } from "../components/roles";
import { SupervisorChips } from "../components/supervisor";
import { Badge, Drawer, ErrorBox, Loading, PageHead, Segmented, Tabs, label, tone, toneColor, useTip } from "../components/ui";
import { VcfTopology } from "../components/VcfTopology";
import { date, gib, int, mib, pct, plural, ratio, speed } from "../format";
import { usePid, useProject, useView } from "../hooks";

type Mode = "readiness" | "compat" | "cpu" | "mem" | "esx";

// Sequential blue ramp for magnitude; fixed categorical slots for identity.
const RAMP = ["#cde2fb", "#9ec5f4", "#5598e7", "#256abf", "#0d366b"];
const SLOTS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"];
const bin = (v: number | null) => (v === null || v === undefined ? -1 : Math.min(4, Math.floor(v / 20)));

function useColouring(mode: Mode, hosts: Row[], target: string) {
  return useMemo(() => {
    const majors = [...new Set(hosts.map((h) => h.esx_major as string))].sort((a, b) => parseFloat(b) - parseFloat(a));
    const colour = (h: Row): string => {
      if (mode === "readiness") return toneColor(tone(h.verdict));
      if (mode === "compat") return toneColor(tone(h.cpu_status));
      if (mode === "esx") return SLOTS[Math.min(majors.indexOf(h.esx_major), SLOTS.length - 1)] ?? "var(--neutral)";
      const b = bin(mode === "cpu" ? h.cpu_usage_pct : h.memory_usage_pct);
      return b < 0 ? "var(--neutral)" : RAMP[b];
    };
    const legend: { colour: string; text: string }[] =
      mode === "readiness" ? ["blocked", "remediate", "review", "ready"].map((v) => ({ colour: toneColor(tone(v)), text: label(v) }))
      : mode === "compat" ? ["discontinued", "deprecated", "supported", "unknown"].map((v) => ({ colour: toneColor(tone(v)), text: `${label(v)} on ${target}` }))
      : mode === "esx" ? majors.map((m, i) => ({ colour: SLOTS[Math.min(i, SLOTS.length - 1)], text: `ESXi ${m}` }))
      : RAMP.map((c, i) => ({ colour: c, text: i === 4 ? "80%+" : `${i * 20}–${i * 20 + 20}%` }));
    return { colour, legend };
  }, [mode, hosts, target]);
}

function HostDetail({ host, pid, onClose }: { host: Row; pid: string; onClose: () => void }) {
  return (
    <Drawer title={host.host} sub={`${host.vendor ?? ""} ${host.model ?? ""}`} onClose={onClose}>
      <div className="row" style={{ marginBottom: 14 }}>
        <Badge status={host.verdict} text={`VCF 9.1: ${label(host.verdict)}`} />
        <Badge status={host.cpu_status} text={`CPU: ${label(host.cpu_status)}`} />
        {host.maintenance_mode && <Badge status="review" text="Maintenance mode" />}
      </div>
      <div className="kv">
        <div>Cluster</div><div><Link to={`/p/${pid}/clusters/${host.source_id}/${encodeURIComponent(host.cluster)}`}>{host.cluster}</Link></div>
        <div>Datacenter</div><div>{host.datacenter}</div>
        <div>vCenter</div><div>{host.vcenter}</div>
        <div>CPU</div><div>{host.cpu_model}<div className="muted">{host.cpu_family} · {host.cpu_codename}</div></div>
        <div>Sockets × cores</div><div>{host.sockets} sockets · {host.cores} cores</div>
        <div>Memory</div><div>{gib(host.memory_gib)}</div>
        <div>CPU / memory usage</div><div>{pct(host.cpu_usage_pct)} / {pct(host.memory_usage_pct)}</div>
        <div>VMs powered on</div><div>{int(host.vms_on)} of {int(host.vms_all)} · {int(host.vcpus_on)} vCPU ({ratio(host.vcpu_ratio)})</div>
        <div>ESXi</div><div>{host.esx_label} <span className="muted">build {host.esx_build}</span>
          {host.esx_eogs && <div className="muted">End of general support {date(host.esx_eogs)}</div>}</div>
        <div>Uplinks</div><div>{host.nics} NICs · {host.nics_10g} at 10 GbE+ · fastest {speed(host.max_nic_mbps)}
          <div className="muted">{host.nic_models || host.nic_drivers}</div></div>
        {host.gpus > 0 && <><div>GPUs</div><div>{host.gpus} × {host.gpu_models}
          <div className="muted">{host.gpu_modes} · {mib(host.gpu_memory_mib)} · {int(host.gpu_vms)} VMs</div></div></>}
        <div>Virtual switches</div><div>{host.vds_count} distributed · {host.vss_count} standard</div>
        <div>Uptime</div><div>{int(host.uptime_days)} days</div>
        <div>Findings</div><div>{int(host.critical)} critical · {int(host.high)} high · {int(host.blockers)} VCF blockers</div>
      </div>
      <div className="row" style={{ marginTop: 16 }}>
        <Link className="btn" to={`/p/${pid}/inventory/vms?host=${encodeURIComponent(host.host)}`}>VMs on this host</Link>
        <Link className="btn" to={`/p/${pid}/findings?q=${encodeURIComponent(host.host)}`}>Findings</Link>
      </div>
    </Drawer>
  );
}

function VsphereTopology() {
  const pid = usePid();
  const { data: project } = useProject();
  const { data, error, isLoading } = useView<{ clusters: Row[]; hosts: Row[] }>("topology");
  const [mode, setMode] = useState<Mode>("readiness");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<Row | null>(null);
  const tip = useTip();
  const target = project?.settings.target_version ?? "";
  const { colour, legend } = useColouring(mode, data?.hosts ?? [], target);

  const tree = useMemo(() => {
    const byCluster = new Map<string, Row[]>();
    for (const h of data?.hosts ?? []) {
      const k = `${h.source_id}/${h.cluster}`;
      (byCluster.get(k) ?? byCluster.set(k, []).get(k)!).push(h);
    }
    const dcs = new Map<string, { vcenter: string; datacenter: string; clusters: Row[] }>();
    for (const c of data?.clusters ?? []) {
      const k = `${c.vcenter} / ${c.datacenter}`;
      (dcs.get(k) ?? dcs.set(k, { vcenter: c.vcenter, datacenter: c.datacenter, clusters: [] }).get(k)!).clusters.push(c);
    }
    return { byCluster, dcs: [...dcs.values()] };
  }, [data]);

  if (isLoading) return <Loading />;
  if (error || !data) return <ErrorBox error={error} />;
  const needle = search.trim().toLowerCase();
  const match = (h: Row) => !needle || [h.host, h.model, h.cpu_model, h.esx_label, h.cluster].some((v) => String(v ?? "").toLowerCase().includes(needle));

  return (
    <>
      <div className="row" style={{ marginBottom: 12 }}>
        <Segmented label="Colour hosts by" value={mode} onChange={setMode} options={[
          { key: "readiness", label: "VCF 9.1 readiness" }, { key: "compat", label: `CPU support (${target})` },
          { key: "cpu", label: "CPU usage" }, { key: "mem", label: "Memory usage" }, { key: "esx", label: "ESXi release" }]} />
        <div style={{ position: "relative" }}>
          <span style={{ position: "absolute", left: 9, top: 8, color: "var(--muted)" }}><Icon name="search" size={15} /></span>
          <input className="input" style={{ paddingLeft: 30, width: 230 }} placeholder="Find host, model, CPU…" value={search}
            onChange={(e) => setSearch(e.target.value)} aria-label="Find host" />
        </div>
      </div>
      <div className="legend" style={{ marginBottom: 18 }}>
        {legend.map((l) => <span className="key" key={l.text}><i className="swatch" style={{ background: l.colour }} />{l.text}</span>)}
        <span className="key"><i className="swatch" style={{ background: "repeating-linear-gradient(135deg, var(--neutral) 0 3px, var(--ink-2) 3px 5px)" }} />Maintenance mode</span>
      </div>

      {tree.dcs.map((dc) => (
        <section className="topo-dc" key={`${dc.vcenter}/${dc.datacenter}`}>
          <div className="topo-dc-head">
            <h2 style={{ fontSize: 15 }}>{dc.datacenter}</h2>
            <span className="muted">{dc.vcenter} · {plural(dc.clusters.length, "cluster")} · {plural(dc.clusters.reduce((a, c) => a + c.hosts, 0), "host")}</span>
          </div>
          <div className="topo-clusters">
            {dc.clusters.map((c) => {
              const hosts = tree.byCluster.get(`${c.source_id}/${c.cluster}`) ?? [];
              const any = hosts.some(match);
              return (
                <div className={`topo-cluster${needle && !any ? " dim" : ""}`} key={`${c.source_id}/${c.cluster}`}>
                  <div className="topo-cluster-head">
                    <Link to={`/p/${pid}/clusters/${c.source_id}/${encodeURIComponent(c.cluster)}`}>{c.cluster}</Link>
                    <Badge status={c.verdict} />
                  </div>
                  <div className="topo-meta">
                    {plural(c.hosts, "host")} · {int(c.vms_on)} VMs · {int(c.cores)} cores · {gib(c.memory_gib)}
                    {!c.standalone && <> · HA {c.ha_enabled ? "on" : "off"} · DRS {c.drs_enabled ? "on" : "off"}</>}
                  </div>
                  {((c.tags ?? []).length > 0 || (c.supervisors ?? []).length > 0) && (
                    <div className="role-tags" style={{ margin: "2px 0 6px" }}>
                      <RoleTags tags={c.tags ?? []} />
                      <SupervisorChips items={c.supervisors} pid={pid} />
                    </div>
                  )}
                  <div className="topo-hosts">
                    {hosts.map((h) => (
                      <button key={h.host} aria-label={h.host}
                        className={`topo-host${h.maintenance_mode ? " maint" : ""}${needle && !match(h) ? " dim" : ""}${selected?.host === h.host ? " sel" : ""}`}
                        style={{ background: colour(h) }} onClick={() => setSelected(h)}
                        {...tip(<>
                          <b>{h.host}</b><br />{h.vendor} {h.model}<br />{h.cpu_family ?? h.cpu_model} · {h.cores} cores · {gib(h.memory_gib)}<br />
                          CPU {pct(h.cpu_usage_pct)} · memory {pct(h.memory_usage_pct)} · {int(h.vms_on)} VMs<br />
                          ESXi {h.esx_label} · VCF 9.1: {label(h.verdict)}
                        </>)} />
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      ))}
      {selected && <HostDetail host={selected} pid={pid} onClose={() => setSelected(null)} />}
    </>
  );
}

type View = "vsphere" | "vcf";

function TopologyBody() {
  const { data: project } = useProject();
  const [params, setParams] = useSearchParams();
  const hasVcf = Boolean(project?.stats.vcfops_sites);
  const hasVc = Boolean(project?.stats.vcenters);
  const view: View = hasVcf && (params.get("view") === "vcf" || !hasVc) ? "vcf" : "vsphere";
  const setView = (v: View) => setParams(v === "vcf" ? { view: "vcf" } : {}, { replace: true });
  return (
    <div className="page">
      <PageHead title="Topology" sub={view === "vcf"
        ? "VCF fleet › VCF instances › management and workload domains › clusters › hosts, from VCF Operations and the domains' vCenter exports."
        : "vCenter › datacenter › cluster › host. Each square is one host; choose what its colour means."} />
      {hasVcf && (
        <div style={{ marginBottom: 12 }}>
          <Tabs<View> value={view} onChange={setView} tabs={[
            { key: "vsphere", label: "vSphere", count: project?.stats.clusters ?? null },
            { key: "vcf", label: "VCF Operations", count: project?.stats.vcf_instances ?? null }]} />
        </div>
      )}
      {view === "vcf" ? <VcfTopology /> : <VsphereTopology />}
    </div>
  );
}

export default function Topology() {
  return <NeedsData><TopologyBody /></NeedsData>;
}
