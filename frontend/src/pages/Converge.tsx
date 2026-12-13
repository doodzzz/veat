import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, qs } from "../api";
import type { Row } from "../api";
import { Checklist } from "../components/Checklist";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, Drawer, ErrorBox, Loading, PageHead, Segmented, Spinner, Tabs, Tile, label, useStored } from "../components/ui";
import { int, plural } from "../format";
import { usePid, useRefreshProject } from "../hooks";

type PathId = "converge" | "import";
const PATHS: PathId[] = ["converge", "import"];

interface PathVerdict { verdict: string; fails: string[]; warnings: string[]; manual_open: number }
interface ConvCheck {
  id: string; label: string; area: string; converge: string; import: string; detail: string; detail_import: string | null;
  objects: string[]; count: number; remediation: string | null; ref: string | null;
}
interface VCenter {
  source_id: number; vcenter: string; version: string | null; build: string | null; label: string | null; released: string | null;
  hosts: number; clusters: number; standalone_hosts: number; nsx_managers: number; edges: number;
  recommended: PathId; reason: string; converge: PathVerdict; import: PathVerdict;
  mgmt: { cluster: string; why: string; verdict: string; limits: string[]; warnings: string[] } | null;
  checks: ConvCheck[]; vc_vm: string | null; vc_vm_location: string | null;
  /** The VCF domain this vCenter already is (from a VCF Operations export). */
  vcf?: { instance: string; domain: string; type: string; state: string; ops_server: string } | null;
  /** Management requirement with the Supervisor size used for this vCenter ('detected': the one on its management cluster). */
  requirement?: Row; supervisor?: { size: string; detected: { size: string; supervisor: string; cluster: string } | null };
}
interface ConvergeData {
  release: { id: string; label: string; ga: string };
  releases: { id: string; label: string; ga: string }[];
  model: { id: string; label: string; ha: boolean };
  models: { id: string; label: string; ha: boolean; unavailable?: string | null }[];
  requirement: Row;
  supervisor_size: string;
  supervisor_requested: string;
  supervisor_detected: { size: string; supervisor: string; cluster: string } | null;
  supervisor_sizes: string[];
  note: string;
  /** What the target VCF release changes for convergence and import (back-in-time, newly supported layouts). */
  release_note?: string | null;
  sources: Record<string, string>;
  min_vcenter: Record<PathId, string>;
  min_esx: Record<PathId, string>;
  vcenters: VCenter[];
  clusters: Row[];
  manual: Row[];
  summary: { vcenters: number; converge_ready: number; import_ready: number; fix_first: number; candidate: string | null; manual_open: number };
}

const SUPERVISOR = ["detected", "none", "tiny", "small", "medium", "large"];
const RANK: Record<string, number> = { fail: 0, warn: 1, info: 2, na: 3, pass: 4 };
const PATH_TITLE: Record<PathId, string> = { converge: "Converge as the management domain", import: "Import as a workload domain" };
const PATH_HOW: Record<PathId, string> = {
  converge: "VCF Installer turns this vCenter and all its clusters into the management domain of a new VCF 9.1 instance and deploys the missing components.",
  import: "VCF Operations adds this vCenter and all its clusters to an existing VCF fleet as a workload domain.",
};
const DRS: Record<string, string> = { fullyAutomated: "Fully automated", partiallyAutomated: "Partially automated", manual: "Manual", off: "Off" };
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function PathBox({ vc, path, data, model, supervisor, onModel, onSupervisor }: {
  vc: VCenter; path: PathId; data: ConvergeData; model: string; supervisor: string;
  onModel: (v: string) => void; onSupervisor: (v: string) => void;
}) {
  const pv = vc[path];
  const recommended = vc.recommended === path;
  const need = vc.requirement ?? data.requirement;
  return (
    <div className={`pathbox${recommended ? " on" : ""}`}>
      <div className="spread" style={{ gap: 8, alignItems: "flex-start" }}>
        <div>
          <h3>{PATH_TITLE[path]}</h3>
          {recommended && <div className="tagline">Recommended · {vc.reason}</div>}
        </div>
        <Badge status={pv.verdict} />
      </div>
      <p className="sub" style={{ margin: "8px 0 10px" }}>{PATH_HOW[path]} vCenter {data.min_vcenter[path]} or later, ESX {data.min_esx[path]} or later.</p>
      <dl className="facts">
        <dt>Fix first</dt>
        <dd>{pv.fails.length ? pv.fails.join(" · ") : <span className="muted">Nothing: no automated check fails</span>}</dd>
        <dt>To review</dt>
        <dd>{pv.warnings.length ? pv.warnings.join(" · ") : <span className="muted">None</span>}</dd>
        <dt>Manual checks</dt>
        <dd>{pv.manual_open ? `${plural(pv.manual_open, "prerequisite")} not confirmed yet` : "All confirmed"}</dd>
        {path === "converge" && (
          <>
            <dt>Management cluster</dt>
            <dd>
              {vc.mgmt ? <>
                <b style={{ fontWeight: 600 }}>{vc.mgmt.cluster}</b> <span className="muted">({vc.mgmt.why})</span> · <Badge status={vc.mgmt.verdict} />
                {vc.mgmt.limits.length > 0 && <div className="sub">Short on: {vc.mgmt.limits.join(", ")}</div>}
              </> : <span className="muted">No cluster found</span>}
              <div className="row no-print" style={{ gap: 6, marginTop: 6 }}>
                <select className="input sm" value={model} onChange={(e) => onModel(e.target.value)} aria-label="VCF sizing model">
                  {data.models.map((m) => <option key={m.id} value={m.id}>{m.label}{m.unavailable ? ` (not in ${data.release.label})` : ""}</option>)}
                </select>
                <select className="input sm" value={supervisor} onChange={(e) => onSupervisor(e.target.value)} aria-label="Supervisor control plane size">
                  {data.supervisor_sizes.map((s) => (
                    <option key={s} value={s}>
                      {s === "detected" ? (vc.supervisor?.detected ? `Supervisor as found · ${cap(vc.supervisor.detected.size)}` : "Supervisor default size")
                        : s === "none" ? "No Supervisor" : `Supervisor ${cap(s)}`}
                    </option>))}
                </select>
              </div>
              <div className="help" style={{ marginTop: 4 }}>
                Needs {int(need.vcpu)} vCPU, {int(need.ram_gb)} GB memory and {int(need.disk_gb)} GB disk alongside today's VMs
                {vc.supervisor?.detected && supervisor === "detected" ? ` (Supervisor ${vc.supervisor.detected.supervisor} kept at ${vc.supervisor.detected.size})` : ""}.
              </div>
            </dd>
          </>
        )}
      </dl>
    </div>
  );
}

function CheckDrawer({ c, onClose }: { c: ConvCheck; onClose: () => void }) {
  const shown = c.objects.slice(0, 300);
  return (
    <Drawer title={c.label} sub={c.area} onClose={onClose}>
      <div className="stack" style={{ gap: 14 }}>
        <div className="row" style={{ gap: 18 }}>
          {PATHS.map((p) => <div key={p}><div className="muted" style={{ fontSize: 12 }}>{cap(p)}</div><Badge status={c[p]} /></div>)}
        </div>
        <div><h3>Finding</h3><p>{c.detail}</p>{c.detail_import && c.detail_import !== c.detail && <p className="sub" style={{ marginTop: 6 }}>Import: {c.detail_import}</p>}</div>
        {c.remediation && <div><h3>What to do</h3><p>{c.remediation}</p></div>}
        {c.objects.length > 0 && (
          <div>
            <h3>{plural(c.count || c.objects.length, "object")}</h3>
            <ul className="objlist">{shown.map((o) => <li key={o}>{o}</li>)}</ul>
            {c.objects.length > shown.length && <div className="muted">+{int(c.objects.length - shown.length)} more in the CSV export</div>}
          </div>
        )}
        {c.ref && <a href={c.ref} target="_blank" rel="noreferrer">Broadcom reference</a>}
      </div>
    </Drawer>
  );
}

function ConvergeBody() {
  const pid = usePid();
  const refresh = useRefreshProject();
  const [stored, setOpts] = useStored<unknown>(`veat.converge.${pid}`, { model: "ha_small", supervisor_size: "detected" });
  const opts = useMemo(() => {
    // stored choices from an older release may no longer be valid: fall back rather than fail the page
    const o = (stored && typeof stored === "object" ? stored : {}) as Record<string, unknown>;
    return {
      model: typeof o.model === "string" && /^[a-z0-9_]{1,32}$/.test(o.model) ? o.model : "ha_small",
      supervisor_size: typeof o.supervisor_size === "string" && SUPERVISOR.includes(o.supervisor_size) ? o.supervisor_size : "detected",
    };
  }, [stored]);
  const { data, error, isLoading, isFetching } = useQuery({
    queryKey: ["view", pid, "converge", opts],
    queryFn: () => api.get<ConvergeData>(`/projects/${pid}/converge${qs(opts)}`),
    placeholderData: keepPreviousData,
  });
  const [tab, setTab] = useState<"checks" | "clusters" | "manual">("checks");
  const [sel, setSel] = useState<number | null>(null);
  const [only, setOnly] = useState<"all" | "act">("all");
  const [open, setOpen] = useState<ConvCheck | null>(null);
  const [switching, setSwitching] = useState(false);
  if (isLoading) return <Loading />;
  if (error || !data) return <div className="page"><ErrorBox error={error} /></div>;
  if (!data.vcenters.length) return <div className="page"><Banner>No vCenter in this project yet.</Banner></div>;

  const vc = data.vcenters.find((v) => v.source_id === sel) ?? data.vcenters.find((v) => v.vcenter === data.summary.candidate) ?? data.vcenters[0];
  const many = data.vcenters.length > 1;
  const checks = only === "act" ? vc.checks.filter((c) => c.converge === "fail" || c.converge === "warn" || c.import === "fail" || c.import === "warn") : vc.checks;
  const clusters = data.clusters.filter((c) => c.source_id === vc.source_id);
  const hosts = data.vcenters.reduce((a, v) => a + v.hosts, 0);
  const nClusters = data.vcenters.reduce((a, v) => a + v.clusters, 0);
  const setRelease = async (id: string) => {
    setSwitching(true);
    try {
      await api.patch(`/projects/${pid}`, { settings: { vcf_release: id } });
      await refresh();
    } finally {
      setSwitching(false);
    }
  };

  const checkCols: Col<ConvCheck>[] = [
    { key: "area", label: "Area", className: "nowrap" },
    { key: "label", label: "Check", render: (c) => <b style={{ fontWeight: 600 }}>{c.label}</b> },
    ...PATHS.map((p): Col<ConvCheck> => ({ key: p, label: cap(p), value: (c) => RANK[c[p]] ?? 9, csv: (c) => c[p], render: (c) => <Badge status={c[p]} /> })),
    { key: "detail", label: "Finding", className: "wrap sub", render: (c) => <>{c.detail}{c.detail_import && c.detail_import !== c.detail && <div>Import: {c.detail_import}</div>}</> },
    { key: "detail_import", label: "Finding (import)", hidden: true },
    { key: "count", label: "Objects", num: true, render: (c) => (c.objects.length ? <button className="link" onClick={(e) => { e.stopPropagation(); setOpen(c); }}>{int(c.count || c.objects.length)}</button> : "–") },
    { key: "objects", label: "Object list", hidden: true },
    { key: "remediation", label: "What to do", hidden: true },
    { key: "ref", label: "Reference", hidden: true },
  ];
  const clusterCols: Col[] = [
    { key: "cluster", label: "Cluster", render: (c) => <><Link to={`/p/${pid}/clusters/${c.source_id}/${encodeURIComponent(c.cluster)}`}><b>{c.cluster}</b></Link>
      <div className="muted" style={{ fontSize: 12 }}>{c.datacenter}{c.mgmt_candidate && " · management domain cluster"}</div></> },
    { key: "datacenter", label: "Datacenter", hidden: true },
    { key: "mgmt_candidate", label: "Management domain cluster", hidden: true },
    { key: "status", label: "Status", value: (c) => ({ fix_first: 0, review: 1, ready: 2 } as Record<string, number>)[c.status] ?? 3, csv: (c) => c.status,
      render: (c) => <Badge status={c.status} /> },
    { key: "hosts", label: "Hosts", num: true, render: (c) => int(c.hosts) },
    { key: "esx", label: "ESX", className: "nowrap" },
    { key: "drs", label: "DRS", value: (c) => DRS[c.drs] ?? c.drs ?? "" },
    { key: "shared_ds", label: "Shared datastores", value: (c) => c.shared_ds,
      render: (c) => (c.shared_ds ? `${int(c.shared_ds)}${c.shared_types ? ` · ${c.shared_types}` : ""}` : <Badge status="fail" text="None" />) },
    { key: "shared_types", label: "Shared datastore types", hidden: true },
    { key: "vvols", label: "vVols", num: true, render: (c) => (c.vvols ? int(c.vvols) : "–") },
    { key: "readiness", label: "VCF 9.1", value: (c) => c.readiness, render: (c) => <Badge status={c.readiness} /> },
    { key: "tags", label: "Roles", value: (c) => (c.tags as string[]).map((t) => label(t.replace("workload_", "workload "))).join(", ") },
    { key: "issues", label: "To fix or review", className: "wrap sub", value: (c) => (c.issues as string[]).join(" · ") },
  ];

  return (
    <div className="page">
      <PageHead title="VCF 9.1 import & convergence"
        sub="Can each vCenter be converged into the management domain of a new VCF 9.1 instance, or imported into an existing fleet as a workload domain? Every automated check runs against both paths.">
        {(switching || isFetching) && <Spinner />}
        <Segmented label="VCF target release" value={data.release.id} onChange={(v) => void setRelease(v)}
          options={data.releases.map((r) => ({ key: r.id, label: `${r.label} · ${r.ga}` }))} />
      </PageHead>
      <div className="stack">
        <div className="grid g4">
          <Tile label="vCenters" value={int(data.summary.vcenters)} foot={`${plural(hosts, "host")} in ${plural(nClusters, "cluster")}`} />
          <Tile label="Ready to converge" value={int(data.summary.converge_ready)} foot="Management domain of a new VCF instance" />
          <Tile label="Ready to import" value={int(data.summary.import_ready)} foot="Workload domain in an existing fleet" />
          <Tile label="Manual checks open" value={int(data.summary.manual_open)} foot="ELM, vLCM images, vCenter HA, NSX, DNS…" />
        </div>

        {many && (
          <div className="row no-print" style={{ gap: 8 }}>
            <span className="muted">vCenter</span>
            {data.vcenters.length <= 5 ? (
              <Segmented label="vCenter" value={String(vc.source_id)} onChange={(v) => setSel(Number(v))}
                options={data.vcenters.map((v) => ({ key: String(v.source_id), label: v.vcenter }))} />
            ) : (
              <select className="input" value={vc.source_id} onChange={(e) => setSel(Number(e.target.value))} aria-label="vCenter">
                {data.vcenters.map((v) => <option key={v.source_id} value={v.source_id}>{v.vcenter}</option>)}
              </select>
            )}
          </div>
        )}

        {vc.vcf && (vc.vcf.state === "Configured" ? (
          <Banner>{vc.vcenter} is already the {vc.vcf.type.toLowerCase()} domain <b>{vc.vcf.domain}</b> of VCF instance <b>{vc.vcf.instance}</b> (VCF
            Operations {vc.vcf.ops_server}): it is not converged or imported again; it moves to {data.release.label} with its instance, from VCF
            Operations (<Link to={`/p/${pid}/vcf-operations`}>fleet and versions</Link>). The checks below still show how it compares with that release.</Banner>
        ) : (
          <Banner kind="warn">VCF Operations knows {vc.vcenter} as domain {vc.vcf.domain} of {vc.vcf.instance}, {vc.vcf.state.toLowerCase()}.</Banner>
        ))}
        <Card title={<>{vc.vcenter} <span className="muted" style={{ fontWeight: 400 }}>· vCenter {vc.label ?? vc.version ?? "release unknown"}{vc.build && ` (build ${vc.build})`}</span></>}
          hint={`${plural(vc.hosts, "host")} · ${plural(vc.clusters, "cluster")}${vc.standalone_hosts ? ` · ${plural(vc.standalone_hosts, "standalone host")}` : ""} · `
            + `${plural(vc.nsx_managers, "NSX Manager VM")} · vCenter VM: ${vc.vc_vm_location ?? "not found in the exports"}`}>
          <div className="grid g2" style={{ gap: 16 }}>
            {PATHS.map((p) => (
              <PathBox key={p} vc={vc} path={p} data={data} model={opts.model} supervisor={opts.supervisor_size}
                onModel={(m) => setOpts({ ...opts, model: m })} onSupervisor={(s) => setOpts({ ...opts, supervisor_size: s })} />
            ))}
          </div>
        </Card>

        <div>
          <Tabs value={tab} onChange={setTab} tabs={[
            { key: "checks", label: "Automated checks", count: vc.checks.length },
            { key: "clusters", label: "Clusters", count: clusters.length },
            { key: "manual", label: "Manual checklist", count: data.manual.length }]} />
          {tab === "checks" && (
            <div className="card">
              <DataTable rows={checks} cols={checkCols} rowKey={(c) => c.id} csv={`vcf91-import-convergence-checks-${vc.vcenter}`} search
                onRow={(c) => setOpen(c)} initialSort={{ key: "converge", dir: "asc" }}
                toolbar={<select className="input sm" value={only} onChange={(e) => setOnly(e.target.value as typeof only)} aria-label="Show">
                  <option value="all">All checks</option><option value="act">Failures and warnings</option></select>} />
            </div>
          )}
          {tab === "clusters" && (
            <div className="card">
              <DataTable rows={clusters} cols={clusterCols} rowKey={(c) => `${c.source_id}/${c.cluster}`} csv={`vcf91-import-convergence-clusters-${vc.vcenter}`} search
                initialSort={{ key: "status", dir: "asc" }} />
            </div>
          )}
          {tab === "manual" && (
            <Checklist items={data.manual} pid={pid} onSaved={refresh} csv="vcf91-import-convergence-manual-checklist"
              intro="RVTools cannot see these import and convergence prerequisites. Record the result of each one here; the answers are stored with the project and go into the reporting bundle."
              extra={{ label: "Applies to", render: (i) => (i.paths as string[]).map(cap).join(" · "), csv: (i) => (i.paths as string[]).join("; ") }} />
          )}
        </div>
        <p className="muted" style={{ fontSize: 12.5 }}>
          {data.note}{data.release_note ? <> <b>{data.release.label}:</b> {data.release_note}</> : null} Sources:{" "}
          <a href={data.sources.converge} target="_blank" rel="noreferrer">supported configurations</a>,{" "}
          <a href={data.sources.import} target="_blank" rel="noreferrer">import an existing vCenter</a>,{" "}
          <a href={data.sources.back_in_time} target="_blank" rel="noreferrer">KB 450972</a>,{" "}
          <a href={data.sources.vcenter_builds} target="_blank" rel="noreferrer">vCenter builds</a>
          {data.sources.installer_912 && <>, <a href={data.sources.installer_912} target="_blank" rel="noreferrer">VCF Installer 9.1.2 release notes</a></>}.
          {" "}Upgrading the converged or imported domains to 9.1 is assessed on the VCF 9.1 readiness page.
        </p>
      </div>
      {open && <CheckDrawer c={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

export default function Converge() {
  return <NeedsData><ConvergeBody /></NeedsData>;
}
