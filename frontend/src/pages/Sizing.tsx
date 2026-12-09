import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api";
import type { Row } from "../api";
import { NeedsData } from "../components/Layout";
import { NumberInput } from "../components/NumberInput";
import { RoleTags } from "../components/roles";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, ErrorBox, Loading, PageHead, Segmented, Spinner, Tabs, Tile, useDebounced, useStored } from "../components/ui";
import { StatusGlyph } from "../components/icons";
import { int, num } from "../format";
import { usePid, useView } from "../hooks";

// ---- types ----------------------------------------------------------------------------------------------------

interface ClusterRef { source_id: number; cluster: string }

interface Form {
  model: string;
  instance: "first" | "additional";
  supervisor_size: string;
  optional: Record<string, boolean>;
  edge_size: string;
  workload_domains: number;
  wld_vcenter_size: string;
  wld_nsx: "dedicated" | "shared";
  wld_nsx_size: string;
  cpu_ratio: number | null;
  mem_ratio: number | null;
  ha_failures: number | null;
  ds_fill_pct: number | null;
  /** null: by cluster size and vSAN architecture (the vSAN default policy); a number: a fixed factor. */
  vsan_overhead: number | null;
  vsan_arch: "esa" | "osa";
  replace: string[];
  cluster: ClusterRef | null;
}

const DEFAULTS: Form = {
  model: "ha_small", instance: "first", supervisor_size: "detected", optional: {}, edge_size: "large", workload_domains: 0, wld_vcenter_size: "medium",
  wld_nsx: "dedicated", wld_nsx_size: "large", cpu_ratio: null, mem_ratio: null, ha_failures: null, ds_fill_pct: null,
  vsan_overhead: null, vsan_arch: "esa", replace: [], cluster: null,
};

type LimitKey = "cpu_ratio" | "mem_ratio" | "ha_failures" | "ds_fill_pct" | "vsan_overhead" | "workload_domains";
interface Limit { min: number; max: number; step: number; integer: boolean }

/** Accepted ranges. The API returns its own with every result (`limits`); these cover the first request and stored forms. */
const LIMITS: Record<LimitKey, Limit> = {
  cpu_ratio: { min: 0.5, max: 50, step: 0.5, integer: false },
  mem_ratio: { min: 0.1, max: 10, step: 0.05, integer: false },
  ha_failures: { min: 0, max: 4, step: 1, integer: true },
  ds_fill_pct: { min: 1, max: 100, step: 1, integer: false },
  vsan_overhead: { min: 1, max: 4, step: 0.05, integer: false },
  workload_domains: { min: 0, max: 50, step: 1, integer: true },
};

const inRange = (v: unknown, l: Limit): v is number =>
  typeof v === "number" && Number.isFinite(v) && v >= l.min && v <= l.max && (!l.integer || Number.isInteger(v));
const isName = (v: unknown, re = /^[a-z0-9_]{1,32}$/) => typeof v === "string" && re.test(v);

/**
 * A form read back from browser storage may come from an older release or hold a value the API refuses (which used to
 * leave the page empty). Every field is checked: anything invalid falls back to its default, so the page always loads.
 */
function sanitize(raw: unknown): Form {
  const r = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const pick = <K extends keyof Form>(k: K, ok: (v: unknown) => boolean): Form[K] => (ok(r[k]) ? (r[k] as Form[K]) : DEFAULTS[k]);
  const nullable = (k: "cpu_ratio" | "mem_ratio" | "ha_failures" | "ds_fill_pct") => (inRange(r[k], LIMITS[k]) ? (r[k] as number) : null);
  const cl = r.cluster as Record<string, unknown> | null | undefined;
  return {
    model: pick("model", (v) => isName(v)),
    instance: pick("instance", (v) => v === "first" || v === "additional"),
    supervisor_size: pick("supervisor_size", (v) => typeof v === "string" && ["detected", "none", "tiny", "small", "medium", "large"].includes(v)),
    optional: Object.fromEntries(Object.entries((r.optional && typeof r.optional === "object" ? r.optional : {}) as Record<string, unknown>)
      .filter(([k, v]) => isName(k) && typeof v === "boolean")) as Record<string, boolean>,
    edge_size: pick("edge_size", (v) => isName(v, /^[a-z]{1,16}$/)),
    workload_domains: pick("workload_domains", (v) => inRange(v, LIMITS.workload_domains)),
    wld_vcenter_size: pick("wld_vcenter_size", (v) => isName(v, /^[a-z]{1,16}$/)),
    wld_nsx: pick("wld_nsx", (v) => v === "dedicated" || v === "shared"),
    wld_nsx_size: pick("wld_nsx_size", (v) => isName(v, /^[a-z]{1,16}$/)),
    cpu_ratio: nullable("cpu_ratio"),
    mem_ratio: nullable("mem_ratio"),
    ha_failures: nullable("ha_failures"),
    ds_fill_pct: nullable("ds_fill_pct"),
    // Forms saved before 1.9.0 always carried the old fixed default (1.5): read that as "by cluster size".
    vsan_overhead: inRange(r.vsan_overhead, LIMITS.vsan_overhead) && !(r.vsan_arch === undefined && r.vsan_overhead === 1.5)
      ? (r.vsan_overhead as number) : null,
    vsan_arch: pick("vsan_arch", (v) => v === "esa" || v === "osa"),
    replace: Array.isArray(r.replace) ? (r.replace as unknown[]).filter((x): x is string => typeof x === "string" && x.length <= 64).slice(0, 64) : [],
    cluster: cl && typeof cl === "object" && typeof cl.source_id === "number" && typeof cl.cluster === "string"
      ? { source_id: cl.source_id, cluster: cl.cluster } : null,
  };
}

interface Check { id: string; label: string; status: "pass" | "warn" | "fail"; need: unknown; have: unknown; detail: string }
interface Scenario { verdict: string; checks: Check[]; limits: string[]; warnings: string[] }

interface Catalog {
  release: string; source: string; confidence: string; note: string;
  applies_from?: string; release_note?: string;
  models: { id: string; label: string; ha: boolean; description: string; min_release?: string | null }[];
  vsan_policy?: { source: string; confidence: string; note: string; default_arch: string;
    esa: { max_hosts: number | null; factor: number; layout: string }[]; osa: { max_hosts: number | null; factor: number; layout: string }[] };
  optional: { id: string; label: string; description: string; confidence: string; source: string | null; default_size: string | null; sizes: string[] }[];
  appliances: Record<string, { label: string; sizes: string[] }>;
  supervisor: {
    label: string; description: string; default_size: string; nodes: { simple: number; ha: number }; note: string; source: string;
    sizes: Record<string, { vcpu: number; ram_gb: number; disk_gb: number }>;
  };
  workload_domain: { description: string; vcenter_size: string; nsx_size: string };
}

interface SizingResult {
  catalog: Catalog;
  requirement: {
    model: { id: string; label: string; ha: boolean; description: string }; instance: string;
    base: Row; components: Row[]; extras: Row[]; total: Row; largest_vm: Row; spread: number; source: string; note: string;
  };
  rules: { cpu_ratio: number; mem_ratio: number; ha_failures: number; ds_fill_pct: number; vsan_overhead: number | null; vsan_arch: string };
  /** The project's target VCF release, and why the chosen model cannot be deployed with it (if so). */
  target?: { release: string; unavailable: string | null };
  limits?: Record<LimitKey, Limit>;
  replace: string[];
  clusters: Row[];
  selected: { cluster: Row; alongside: Scenario; dedicated: Scenario; detected: Row[]; models: Row[] } | null;
  roles: { management: number; workload_compute: number; workload_edge: number; untagged: number; clusters: number };
  suggested_management: Row[];
  /** The size used, and the Supervisor found on the chosen cluster (VEAT Collector exports). */
  supervisor?: { size: string; detected: { size: string; supervisor: string; cluster: string } | null };
}

// ---- helpers --------------------------------------------------------------------------------------------------

const gb = (v: unknown) => (v === null || v === undefined ? "–" : `${int(v)} GB`);
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** "≤2 hosts 2× (RAID-1 …) · ≤5 1.5× (RAID-5 (2+1)) · …" for the method note. */
function vsanSteps(catalog: Catalog, arch: string): string {
  const steps = (arch === "osa" ? catalog.vsan_policy?.osa : catalog.vsan_policy?.esa) ?? [];
  let lo = 1;
  return steps.map((x) => {
    const range = x.max_hosts === null ? `${lo}+ hosts` : lo === x.max_hosts ? `${lo} hosts` : `${lo}–${x.max_hosts} hosts`;
    lo = (x.max_hosts ?? lo) + 1;
    return `${range} ${x.factor}× ${x.layout}`;
  }).join(" · ");
}
const CONFIDENCE: Record<string, string> = { high: "pass", medium: "review", low: "neutral" };
const VERDICT_RANK: Record<string, number> = { fits: 0, fits_with_warnings: 1, does_not_fit: 2 };

function Field({ label, children, help }: { label: string; children: ReactNode; help?: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}{help && <span className="help">{help}</span>}</label>;
}

function ChecksList({ s }: { s: Scenario }) {
  return (
    <div className="stack" style={{ gap: 10 }}>
      {s.checks.map((c) => (
        <div key={c.id} style={{ display: "grid", gridTemplateColumns: "18px minmax(0, 1fr)", gap: 8, alignItems: "start" }}>
          <span style={{ marginTop: 2 }}><StatusGlyph tone={c.status === "pass" ? "good" : c.status === "warn" ? "warn" : "crit"} size={14} /></span>
          <div>
            <div className="spread" style={{ gap: 8 }}>
              <b style={{ fontWeight: 600 }}>{c.label}</b>
              <span className="muted num" style={{ fontSize: 12.5 }}>
                {c.id === "cpu" ? `${int(c.need)} / ${int(c.have)} vCPU` : c.id === "memory" || c.id === "storage" ? `${gb(c.need)} / ${gb(c.have)}`
                  : c.id === "hosts" ? `needs ${int(c.need)} · has ${int(c.have)}` : c.id === "readiness" ? String(c.have) : ""}
              </span>
            </div>
            <div className="sub">{c.detail}</div>
          </div>
        </div>
      ))}
    </div>
  );
}

// ---- management fit ------------------------------------------------------------------------------------------

/** Sizing only evaluates clusters tagged Management: explain, and offer the suggested ones. */
function NoManagementClusters({ pid, data }: { pid: string; data: SizingResult }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const tag = async (rows: Row[]) => {
    setBusy(true);
    try {
      await api.put(`/projects/${pid}/cluster-roles`, {
        items: rows.map((c) => ({ vcenter: c.vcenter, cluster: c.cluster, tags: [...new Set([...(c.tags ?? []), "management"])] })),
      });
    } finally {
      await Promise.all([qc.invalidateQueries({ queryKey: ["sizing", pid] }), qc.invalidateQueries({ queryKey: ["view", pid] })]);
      setBusy(false);
    }
  };
  const sug = data.suggested_management;
  return (
    <Card title="No cluster is tagged for management"
      actions={<Link className="btn sm" to={`/p/${pid}/roles`}>Cluster roles</Link>}>
      <p style={{ marginBottom: 12 }}>
        Sizing checks the clusters that carry the <RoleTags tags={["management"]} /> role. Tag the candidates in
        {" "}<Link to={`/p/${pid}/roles`}>Plan › Cluster roles</Link>; the requirement above already reflects your choices.
      </p>
      {sug.length > 0 ? (
        <div className="stack" style={{ gap: 8 }}>
          <div className="muted" style={{ fontSize: 12 }}>Suggested from the VMware appliances found on them and their names:</div>
          {sug.map((c) => (
            <div key={`${c.vcenter}|${c.cluster}`} className="spread" style={{ borderTop: "1px solid var(--line)", paddingTop: 8 }}>
              <div style={{ minWidth: 0 }}>
                <b>{c.cluster}</b> <span className="muted">· {c.datacenter} · {int(c.hosts)} hosts</span>
                <div className="sub" style={{ fontSize: 12 }}>{c.reason}</div>
              </div>
              <button className="btn sm primary" disabled={busy} onClick={() => void tag([c])}>Tag as Management</button>
            </div>
          ))}
          {sug.length > 1 && <div><button className="btn sm" disabled={busy} onClick={() => void tag(sug)}>Tag all {sug.length} as Management</button></div>}
        </div>
      ) : (
        <div className="muted">No cluster looks like a management cluster (no vCenter, NSX Manager or SDDC Manager VMs found).</div>
      )}
    </Card>
  );
}

function FitView({ pid }: { pid: string }) {
  const [form, setFormRaw] = useStored<unknown>(`veat.sizing.${pid}`, DEFAULTS);
  const f = useMemo(() => sanitize(form), [form]);
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setFormRaw({ ...f, [k]: v });
  const body = useDebounced(f, 250);
  const { data: fresh, error, isFetching } = useQuery({
    queryKey: ["sizing", pid, body],
    queryFn: () => api.post<SizingResult>(`/projects/${pid}/sizing`, body),
    placeholderData: keepPreviousData,
    retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 2,
  });
  const [show, setShow] = useState<"all" | "alongside" | "dedicated">("all");
  // A failed request has no data of its own: keep showing the last result so the form stays usable.
  const lastGood = useRef<SizingResult | undefined>(undefined);
  if (fresh) lastGood.current = fresh;
  const data = fresh ?? lastGood.current;
  const reset = () => setFormRaw(DEFAULTS);
  const failed = error ? (
    <Banner kind="crit">
      These sizing inputs could not be evaluated: {error.message}.{data ? " The results below are from the last inputs that worked." : ""}
      {" "}<button className="btn sm" onClick={reset}>Reset the sizing inputs</button>
    </Banner>
  ) : null;

  if (!data) return error ? <div style={{ marginTop: 16 }}>{failed}</div> : <Loading what="Sizing" />;
  const { catalog, requirement: req, rules, selected } = data;
  const det = data.supervisor?.detected ?? null;
  const lim = { ...LIMITS, ...(data.limits ?? {}) };
  const numberField = (k: LimitKey, value: number, onChange: (v: number) => void) => (
    <NumberInput value={value} min={lim[k].min} max={lim[k].max} step={lim[k].step} integer={lim[k].integer} onChange={onChange} />
  );
  const t = req.total;
  const minHosts = req.spread + rules.ha_failures;

  // ---- requirement table: model components (inside Broadcom's total), the total, then add-ons and workload domains
  const reqRows: Row[] = [
    ...req.components.map((c) => ({ ...c, kind: "model" })),
    { name: `${req.model.label} model total (Broadcom)`, deployment: req.instance === "first" ? "First instance" : "Additional instance",
      vms: req.base.vms, vcpu: req.base.vcpu, ram_gb: req.base.ram_gb, disk_gb: req.base.disk_gb, kind: "subtotal", source: req.source, confidence: "verified" },
    ...req.extras.map((e) => ({ ...e })),
    ...(req.extras.length ? [{ name: "Total", vms: t.vms, vcpu: t.vcpu, ram_gb: t.ram_gb, disk_gb: t.disk_gb, kind: "total" }] : []),
  ];
  const reqCols: Col[] = [
    { key: "name", label: "Component", sort: false, className: "",
      render: (r) => <div style={{ minWidth: 150 }}>{r.kind === "subtotal" || r.kind === "total" ? <b>{r.name}</b> : r.name}</div> },
    { key: "deployment", label: "Deployment", sort: false, render: (r) => <div style={{ minWidth: 150 }}>{r.deployment}</div> },
    { key: "vms", label: "VMs", num: true, sort: false, render: (r) => int(r.vms) },
    { key: "node", label: "Per node (indicative)", sort: false, render: (r) => (r.node ? <div className="muted" style={{ minWidth: 140 }}>{r.node}</div> : "") },
    { key: "vcpu", label: "vCPU", num: true, sort: false, render: (r) => (r.kind === "model" ? <span className="muted">in total</span> : int(r.vcpu)) },
    { key: "ram_gb", label: "Memory GB", num: true, sort: false, render: (r) => (r.kind === "model" ? "" : int(r.ram_gb)) },
    { key: "disk_gb", label: "Disk GB", num: true, sort: false, render: (r) => (r.kind === "model" ? "" : int(r.disk_gb)) },
    { key: "confidence", label: "Basis", sort: false, render: (r) => (r.confidence
      ? (r.source ? <a href={r.source} target="_blank" rel="noreferrer"><Badge status={r.confidence === "verified" ? "verified" : "indicative"} text={r.confidence} /></a>
        : <Badge status="indicative" text={r.confidence} />) : "") },
    { key: "source", label: "Source", hidden: true },
  ];

  // ---- cluster list
  const clusters = data.clusters.filter((c) => show === "all" || c[show].verdict !== "does_not_fit");
  const isSel = (c: Row) => selected?.cluster.source_id === c.source_id && selected?.cluster.cluster === c.cluster;
  const why = (s: Row) => [...s.limits, ...s.warnings.map((w: string) => `${w} (warning)`)].join(", ");
  const clusterCols: Col[] = [
    { key: "cluster", label: "Cluster", render: (c) => <b>{c.cluster}</b> },
    { key: "datacenter", label: "Datacenter", className: "nowrap" },
    { key: "vcenter", label: "vCenter", hidden: true },
    { key: "hosts", label: "Hosts", num: true, render: (c) => int(c.hosts) },
    { key: "cores", label: "Cores", num: true, render: (c) => int(c.cores) },
    { key: "mem_gb", label: "Memory GB", num: true, render: (c) => int(c.mem_gb) },
    { key: "readiness", label: "VCF 9.1", render: (c) => <Badge status={c.readiness} /> },
    { key: "alongside", label: "Alongside today's VMs", value: (c) => VERDICT_RANK[c.alongside.verdict], csv: (c) => c.alongside.verdict,
      render: (c) => <><Badge status={c.alongside.verdict} />{why(c.alongside) && <div className="sub" style={{ marginTop: 3, minWidth: 150 }}>{why(c.alongside)}</div>}</> },
    { key: "alongside_why", label: "Alongside: limited by", hidden: true, value: (c) => why(c.alongside) || null },
    { key: "dedicated", label: "Dedicated to management", value: (c) => VERDICT_RANK[c.dedicated.verdict], csv: (c) => c.dedicated.verdict,
      render: (c) => <><Badge status={c.dedicated.verdict} />{why(c.dedicated) && <div className="sub" style={{ marginTop: 3, minWidth: 150 }}>{why(c.dedicated)}</div>}</> },
    { key: "dedicated_why", label: "Dedicated: limited by", hidden: true, value: (c) => why(c.dedicated) || null },
    { key: "cpu_left", label: "vCPU left (alongside)", num: true, value: (c) => c.alongside.cpu_headroom, render: (c) => int(c.alongside.cpu_headroom) },
    { key: "mem_left", label: "Memory left GB (alongside)", num: true, value: (c) => c.alongside.mem_headroom_gb, render: (c) => int(c.alongside.mem_headroom_gb) },
    { key: "detected_mgmt", label: "VMware mgmt VMs", num: true, render: (c) => (c.detected_mgmt ? int(c.detected_mgmt) : "–") },
  ];

  // ---- detected components in the selected cluster, grouped for the "replaced" switches
  const detected = selected?.detected ?? [];
  const groups = [...new Map(detected.map((d) => [d.component_id, d])).values()].map((d) => ({
    id: d.component_id as string, label: d.component as string, replaceable: Boolean(d.replaceable),
    n: detected.filter((x) => x.component_id === d.component_id).length,
  }));
  const toggleReplace = (id: string) => set("replace", f.replace.includes(id) ? f.replace.filter((x) => x !== id) : [...f.replace, id]);
  const detCols: Col[] = [
    { key: "vm", label: "VM", render: (d) => <b>{d.vm}</b> },
    { key: "component", label: "Component", render: (d) => <div style={{ minWidth: 150 }}>{d.component}</div> },
    { key: "confidence", label: "Confidence", render: (d) => <Badge status={CONFIDENCE[d.confidence]} text={cap(d.confidence)} /> },
    { key: "evidence", label: "Evidence", className: "sub" },
    { key: "powerstate", label: "Power", render: (d) => <Badge status={String(d.powerstate).toLowerCase()} /> },
    { key: "cpus", label: "vCPU", num: true, render: (d) => int(d.cpus) },
    { key: "memory_gb", label: "Memory GB", num: true, render: (d) => num(d.memory_gb) },
    { key: "used_gb", label: "Disk used GB", num: true, render: (d) => int(d.used_gb) },
    { key: "host", label: "Host", className: "clip" },
    { key: "replaced", label: "Replaced", value: (d) => (f.replace.includes(d.component_id) ? "Yes" : "No"),
      render: (d) => (f.replace.includes(d.component_id) ? <Badge status="ready" text="Replaced" /> : "") },
    { key: "os", label: "Guest OS", hidden: true }, { key: "annotation", label: "Annotation", hidden: true },
  ];

  const modelCols: Col[] = [
    { key: "label", label: "Model", sort: false, render: (m) => (<>{m.id === req.model.id ? <b>{m.label}</b> : m.label}
      {m.unavailable && <div className="sub" style={{ fontSize: 12 }}>{cap(m.unavailable)}</div>}</>) },
    { key: "vcpu", label: "vCPU", num: true, sort: false, value: (m) => m.total.vcpu, render: (m) => int(m.total.vcpu) },
    { key: "ram", label: "Memory GB", num: true, sort: false, value: (m) => m.total.ram_gb, render: (m) => int(m.total.ram_gb) },
    { key: "disk", label: "Disk GB", num: true, sort: false, value: (m) => m.total.disk_gb, render: (m) => int(m.total.disk_gb) },
    { key: "alongside", label: "Alongside today's VMs", sort: false, render: (m) => <Badge status={m.alongside} /> },
    { key: "dedicated", label: "Dedicated", sort: false, render: (m) => <Badge status={m.dedicated} /> },
  ];

  const sc = selected?.cluster;
  return (
    <>
    {failed && <div style={{ margin: "16px 0" }}>{failed}</div>}
    <div style={{ display: "grid", gridTemplateColumns: "minmax(300px, 380px) minmax(0, 1fr)", gap: 18, alignItems: "start" }} className="sizing-grid">
      <div className="stack">
        <Card title="Deployment model" hint={`VCF ${catalog.applies_from ? `${catalog.applies_from} and later` : catalog.release} fleet sizing models · target ${data.target?.release ?? catalog.release}`}>
          <div className="stack" style={{ gap: 6 }} role="radiogroup" aria-label="Deployment model">
            {catalog.models.map((m) => (
              <label key={m.id} className={`choice${f.model === m.id ? " on" : ""}`}>
                <input type="radio" name="model" checked={f.model === m.id} onChange={() => set("model", m.id)} />
                <span><b>{m.label}</b> <span className="muted">· {m.ha ? "high availability" : "standalone"}
                  {m.min_release && <> · VCF {m.min_release}+</>}</span><div className="sub">{m.description}</div></span>
              </label>
            ))}
          </div>
          {data.target?.unavailable && <div style={{ marginTop: 10 }}><Banner kind="warn">{cap(data.target.unavailable)}.</Banner></div>}
          <div style={{ marginTop: 12 }}>
            <Segmented label="VCF instance" value={f.instance} onChange={(v) => set("instance", v)}
              options={[{ key: "first", label: "First instance (fleet)" }, { key: "additional", label: "Additional instance" }]} />
            <div className="help" style={{ marginTop: 6 }}>
              {f.instance === "first" ? "The first instance also runs the fleet services: VCF Operations, the license server and VCF Automation."
                : "An additional instance in the same fleet: vCenter, NSX, SDDC Manager, management services and a collector."}
            </div>
          </div>
        </Card>

        {catalog.supervisor && (
          <Card title={catalog.supervisor.label} hint="vSphere Supervisor control plane VMs in the management domain">
            <Field label="Control plane size">
              <select className="input" value={f.supervisor_size} onChange={(e) => set("supervisor_size", e.target.value)} aria-label="Supervisor control plane size">
                <option value="detected">{det ? `As found · ${cap(det.size)} (${det.supervisor})` : `Default · ${cap(catalog.supervisor.default_size)}`}</option>
                <option value="none">Not deployed</option>
                {Object.entries(catalog.supervisor.sizes).map(([k, v]) => (
                  <option key={k} value={k}>{cap(k)} · {v.vcpu} vCPU / {v.ram_gb} GB / {v.disk_gb} GB</option>))}
              </select>
            </Field>
            <div className="help" style={{ marginTop: 8 }}>
              {catalog.supervisor.nodes.simple === 1 ? "One VM" : `${catalog.supervisor.nodes.simple} VMs`} in the simple model,
              {" "}{catalog.supervisor.nodes.ha} in high availability (one per host). {catalog.supervisor.note}
              {" "}<a href={catalog.supervisor.source} target="_blank" rel="noreferrer">Sizes</a>
            </div>
            {det && (
              <div className="help" style={{ marginTop: 6 }}>
                The export shows Supervisor <b>{det.supervisor}</b> ({det.size}) on {det.cluster}: “As found” sizes for it.
              </div>
            )}
          </Card>
        )}

        <Card title="Add-ons" hint="Optional components on top of the model">
          <div className="stack" style={{ gap: 8 }}>
            {catalog.optional.map((o) => (
              <div key={o.id}>
                <label className="row" style={{ cursor: "pointer", flexWrap: "nowrap", alignItems: "flex-start" }}>
                  <input type="checkbox" checked={Boolean(f.optional[o.id])} style={{ marginTop: 3 }}
                    onChange={(e) => set("optional", { ...f.optional, [o.id]: e.target.checked })} />
                  <span><b style={{ fontWeight: 600 }}>{o.label}</b> <Badge status="indicative" text={o.confidence} /><div className="sub">{o.description}</div></span>
                </label>
                {o.sizes.length > 0 && f.optional[o.id] && (
                  <div style={{ margin: "6px 0 0 24px" }}>
                    <select className="input sm" value={f.edge_size} onChange={(e) => set("edge_size", e.target.value)} aria-label={`${o.label} size`}>
                      {o.sizes.map((s) => <option key={s} value={s}>{cap(s)}</option>)}
                    </select>
                  </div>
                )}
              </div>
            ))}
          </div>
        </Card>

        <Card title="Workload domains" hint="Their vCenter and NSX run in the management domain">
          <div className="grid g2" style={{ gap: 12 }}>
            <Field label="VI workload domains">{numberField("workload_domains", f.workload_domains, (v) => set("workload_domains", v))}</Field>
            <Field label="vCenter size">
              <select className="input" value={f.wld_vcenter_size} onChange={(e) => set("wld_vcenter_size", e.target.value)} disabled={!f.workload_domains}>
                {catalog.appliances.vcenter.sizes.map((s) => <option key={s} value={s}>{cap(s)}</option>)}
              </select></Field>
            <Field label="NSX Manager">
              <select className="input" value={f.wld_nsx} onChange={(e) => set("wld_nsx", e.target.value as Form["wld_nsx"])} disabled={!f.workload_domains}>
                <option value="dedicated">Dedicated per domain</option><option value="shared">Shared (no extra)</option>
              </select></Field>
            <Field label="NSX size">
              <select className="input" value={f.wld_nsx_size} onChange={(e) => set("wld_nsx_size", e.target.value)} disabled={!f.workload_domains || f.wld_nsx === "shared"}>
                {catalog.appliances.nsx_manager.sizes.map((s) => <option key={s} value={s}>{cap(s)}</option>)}
              </select></Field>
          </div>
          <div className="help" style={{ marginTop: 8 }}>{catalog.workload_domain.description}</div>
        </Card>

        <Card title="Capacity rules" actions={<button className="btn ghost sm" onClick={() => setFormRaw({ ...f, cpu_ratio: null, mem_ratio: null, ha_failures: null, ds_fill_pct: null, vsan_overhead: null })}>Project defaults</button>}>
          <div className="grid g2" style={{ gap: 12 }}>
            <Field label="vCPU : pCore">{numberField("cpu_ratio", f.cpu_ratio ?? rules.cpu_ratio, (v) => set("cpu_ratio", v))}</Field>
            <Field label="vRAM : RAM">{numberField("mem_ratio", f.mem_ratio ?? rules.mem_ratio, (v) => set("mem_ratio", v))}</Field>
            <Field label="Host failures to tolerate">{numberField("ha_failures", f.ha_failures ?? rules.ha_failures, (v) => set("ha_failures", v))}</Field>
            <Field label="Datastore fill limit %">{numberField("ds_fill_pct", f.ds_fill_pct ?? rules.ds_fill_pct, (v) => set("ds_fill_pct", v))}</Field>
            <Field label="vSAN policy overhead" help={f.vsan_overhead === null
              ? "By cluster size: the vSAN default policy for the host count, as the 9.1.2 planning workbook sizes it"
              : "RAID-1 2.0 · RAID-5 1.25–1.5 · RAID-6 1.5"}>
              <select className="input" aria-label="vSAN policy overhead" value={f.vsan_overhead === null ? `auto-${f.vsan_arch}` : "fixed"}
                onChange={(e) => {
                  const v = e.target.value;
                  if (v === "fixed") setFormRaw({ ...f, vsan_overhead: 1.5 });
                  else setFormRaw({ ...f, vsan_overhead: null, vsan_arch: v === "auto-osa" ? "osa" : "esa" });
                }}>
                <option value="auto-esa">Auto · vSAN ESA</option>
                <option value="auto-osa">Auto · vSAN OSA</option>
                <option value="fixed">Fixed factor</option>
              </select>
              {f.vsan_overhead !== null && <div style={{ marginTop: 6 }}>{numberField("vsan_overhead", f.vsan_overhead, (v) => set("vsan_overhead", v))}</div>}
            </Field>
          </div>
          <div className="help" style={{ marginTop: 8 }}>Defaults come from the project settings (warning ratios, host failures, datastore threshold).</div>
        </Card>
      </div>

      <div className="stack">
        <Card title={<>Requirement · {req.model.label} · {req.instance === "first" ? "first instance" : "additional instance"} {isFetching && <Spinner />}</>}>
          <div className="grid gauto">
            <Tile label="vCPU" value={int(t.vcpu)} foot={`${int(t.vms)} VMs`} />
            <Tile label="Memory" value={int(t.ram_gb)} unit="GB" />
            <Tile label="Disk (allocated)" value={int(t.disk_gb)} unit="GB" />
            <Tile label="Hosts at least" value={int(minHosts)} foot={`${req.spread} to keep nodes apart + ${rules.ha_failures} for failures`} />
            <Tile label="Largest VM" value={`${int(req.largest_vm.vcpu)} vCPU`} foot={`${int(req.largest_vm.ram_gb)} GB · ${req.largest_vm.name}`} />
          </div>
        </Card>
        <Card title="Components" hint="Totals are Broadcom's published figures for the model; add-ons and workload domains are added on top" flush>
          <DataTable rows={reqRows} cols={reqCols} rowKey={(r, i) => `${i}-${r.name}`} csv={`vcf91-mgmt-${req.model.id}-components`}
            rowClass={(r) => (r.kind === "subtotal" || r.kind === "total" ? "strong" : undefined)} />
          <p className="muted" style={{ fontSize: 12, padding: "8px 12px 12px" }}>{req.note} GB are counted as vSphere allocates them (1 GB = 1,024 MB).</p>
        </Card>

        {!data.clusters.length ? (
          <NoManagementClusters pid={pid} data={data} />
        ) : (
        <Card title="Clusters tagged Management"
          hint={`${int(data.roles.management)} of ${int(data.roles.clusters)} clusters carry the Management role. Click a cluster to see every check; allocation-based, independent of the usage sample in the export.`}
          actions={<Link className="btn sm" to={`/p/${pid}/roles`}>Cluster roles</Link>} flush>
          <DataTable rows={clusters} cols={clusterCols} rowKey={(c) => `${c.source_id}/${c.cluster}`} csv={`vcf91-mgmt-${req.model.id}-cluster-fit`} search
            onRow={(c) => set("cluster", { source_id: c.source_id, cluster: c.cluster })} isSelected={isSel} maxHeight={420}
            toolbar={<select className="input sm" value={show} onChange={(e) => setShow(e.target.value as typeof show)} aria-label="Show">
              <option value="all">All clusters</option><option value="alongside">Fit alongside today's VMs</option><option value="dedicated">Fit as a dedicated cluster</option>
            </select>}
            initialSort={{ key: "dedicated", dir: "asc" }} empty="No cluster matches." />
        </Card>
        )}

        {selected && sc && <>
          <Card title={<>{sc.cluster} <span className="muted" style={{ fontWeight: 400 }}>· {sc.datacenter} · {sc.vcenter}</span></>}
            hint={`${int(sc.hosts)} hosts · ${int(sc.cores)} cores · ${gb(sc.mem_gb)} · smallest host ${int(sc.min_host_cores)} cores / ${gb(sc.min_host_mem_gb)} · ${sc.datastores ? `${int(sc.datastores)} shared datastore(s), ${gb(sc.ds_cap_gb)}` : "no shared datastore"}`}
            actions={<Link className="btn sm" to={`/p/${pid}/clusters/${sc.source_id}/${encodeURIComponent(sc.cluster)}`}>Cluster details</Link>}>
            <div className="grid g2" style={{ gap: 24 }}>
              {(["alongside", "dedicated"] as const).map((k) => (
                <div key={k}>
                  <div className="spread" style={{ marginBottom: 10 }}>
                    <h3>{k === "alongside" ? "Alongside today's VMs" : "Dedicated to management"}</h3>
                    <Badge status={selected[k].verdict} />
                  </div>
                  <div className="sub" style={{ marginBottom: 10 }}>{k === "alongside"
                    ? `${int(sc.vcpu_on - sc.replaced_vcpu)} vCPU and ${gb(sc.vram_on_gb - sc.replaced_vram_gb)} already allocated by powered-on VMs${sc.replaced_vms ? ` (${int(sc.replaced_vms)} VMs marked as replaced are left out)` : ""}.`
                    : "The cluster emptied for management: only the components count."}</div>
                  <ChecksList s={selected[k]} />
                </div>
              ))}
            </div>
          </Card>

          <Card title="Every model on this cluster" hint="Same add-ons, workload domains and rules" flush>
            <DataTable rows={selected.models} cols={modelCols} rowKey={(m) => m.id} csv={`vcf91-mgmt-models-${sc.cluster}`} />
          </Card>

          <Card title="VMware components detected in this cluster" flush
            hint="From the VM annotation, name and guest OS. Mark a component as replaced when the VCF deployment takes its place (for example a vCenter or NSX that is converged or retired): its VMs leave the existing load.">
            {groups.length > 0 && (
              <div className="row" style={{ padding: "4px 12px 10px", gap: 8 }}>
                {groups.map((g) => (
                  <label key={g.id} className={`chip${f.replace.includes(g.id) ? " on" : ""}`} style={{ cursor: g.replaceable ? "pointer" : "default" }}
                    title={g.replaceable ? "Treat as replaced by the VCF management components" : "Not a VCF management component: always kept"}>
                    {g.replaceable && <input type="checkbox" checked={f.replace.includes(g.id)} onChange={() => toggleReplace(g.id)} />}
                    {g.label} <span className="muted">· {g.n}</span>
                  </label>
                ))}
              </div>
            )}
            <DataTable rows={detected} cols={detCols} rowKey={(d) => d.vm} csv={`vmware-components-${sc.cluster}`}
              empty="No VMware appliances recognised in this cluster." />
          </Card>
        </>}

        <p className="muted" style={{ fontSize: 12.5 }}>
          Method: capacity after losing the {int(rules.ha_failures)} largest host(s) × {num(rules.cpu_ratio, 2)} vCPU : pCore and {num(rules.mem_ratio, 2)} vRAM : RAM;
          storage on datastores mounted by every host, up to {int(rules.ds_fill_pct)}% full ({rules.vsan_overhead
            ? `${num(rules.vsan_overhead, 2)}× on vSAN`
            : `on vSAN × the ${String(rules.vsan_arch).toUpperCase()} default policy for the cluster size: ${vsanSteps(catalog, rules.vsan_arch)}`}). Clustered components
          need one host per node plus the failures to tolerate; the largest VM must fit on the smallest host; the hosts must be able to run VCF 9.1.
          Requirement source: <a href={req.source} target="_blank" rel="noreferrer">VCF {catalog.release} fleet sizing models</a>.
          {catalog.release_note ? ` ${catalog.release_note}` : ""}
        </p>
      </div>
    </div>
    </>
  );
}

// ---- all detected components ---------------------------------------------------------------------------------

function DetectedView() {
  const { data, error, isLoading } = useView<{ vms: Row[]; summary: Row[] }>("vmware-components");
  const [group, setGroup] = useState("");
  const [conf, setConf] = useState("");
  const vms = useMemo(() => (data?.vms ?? []).filter((v) => (!group || v.group === group) && (!conf || v.confidence === conf)), [data, group, conf]);
  if (isLoading) return <Loading />;
  if (error || !data) return <ErrorBox error={error} />;
  const groups = [...new Set(data.summary.map((s) => s.group as string))];
  const sumCols: Col[] = [
    { key: "component", label: "Component", render: (s) => <b style={{ fontWeight: 600 }}>{s.component}</b> },
    { key: "group", label: "Group" },
    { key: "vms", label: "VMs", num: true, render: (s) => int(s.vms) },
    { key: "vms_on", label: "Powered on", num: true, render: (s) => int(s.vms_on) },
    { key: "clusters", label: "Clusters", num: true, render: (s) => int(s.clusters) },
    { key: "vcpu_on", label: "vCPU (on)", num: true, render: (s) => int(s.vcpu_on) },
    { key: "vram_on_gb", label: "Memory GB (on)", num: true, render: (s) => int(s.vram_on_gb) },
  ];
  const vmCols: Col[] = [
    { key: "vm", label: "VM", render: (v) => <b>{v.vm}</b> },
    { key: "component", label: "Component", render: (v) => <div style={{ minWidth: 170 }}>{v.component}</div> }, { key: "group", label: "Group", hidden: true },
    { key: "cluster", label: "Cluster", className: "nowrap" }, { key: "datacenter", label: "Datacenter", hidden: true }, { key: "vcenter", label: "vCenter", hidden: true },
    { key: "host", label: "Host", className: "clip" },
    { key: "powerstate", label: "Power", render: (v) => <Badge status={String(v.powerstate).toLowerCase()} /> },
    { key: "cpus", label: "vCPU", num: true, render: (v) => int(v.cpus) },
    { key: "memory_gb", label: "Memory GB", num: true, render: (v) => num(v.memory_gb) },
    { key: "used_gb", label: "Disk used GB", num: true, render: (v) => int(v.used_gb) },
    { key: "confidence", label: "Confidence", render: (v) => <Badge status={CONFIDENCE[v.confidence]} text={cap(v.confidence)} /> },
    { key: "evidence", label: "Evidence", className: "sub" },
    { key: "os", label: "Guest OS", className: "clip", title: (v) => v.os },
    { key: "dns_name", label: "DNS name", hidden: true }, { key: "annotation", label: "Annotation", hidden: true },
  ];
  return (
    <div className="stack">
      <Banner>
        VEAT recognises VMware appliances from the VM annotation an OVA deployment leaves behind (<b>high</b> confidence), from the name together with the
        expected guest OS (<b>medium</b>) or from a distinctive name alone (<b>low</b>). Patterns are part of the reference data pack.
      </Banner>
      <Card title="By component" flush>
        <DataTable rows={data.summary} cols={sumCols} rowKey={(s) => s.component_id} csv="vmware-components-summary" empty="No VMware appliances recognised." />
      </Card>
      <Card title="Virtual machines" flush>
        <DataTable rows={vms} cols={vmCols} rowKey={(v) => `${v.source_id}/${v.vm}`} csv="vmware-components" search maxHeight="calc(100vh - 300px)"
          toolbar={<>
            <select className="input sm" value={group} onChange={(e) => setGroup(e.target.value)} aria-label="Group">
              <option value="">All groups</option>{groups.map((g) => <option key={g} value={g}>{g}</option>)}
            </select>
            <select className="input sm" value={conf} onChange={(e) => setConf(e.target.value)} aria-label="Confidence">
              <option value="">Any confidence</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
            </select>
          </>}
          empty="No VMware appliances recognised." />
      </Card>
    </div>
  );
}

function SizingBody() {
  const pid = usePid();
  const [tab, setTab] = useState<"fit" | "detected">("fit");
  return (
    <div className="page">
      <PageHead title="Sizing: VCF 9.1 management components"
        sub="Can a cluster host the VCF 9.1 management components, standalone (simple model) or highly available? Every cluster tagged Management is checked alongside today's VMs and as a dedicated management cluster." />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "fit", label: "Management fit" }, { key: "detected", label: "Detected VMware components" }]} />
      {tab === "fit" ? <FitView key={pid} pid={pid} /> : <DetectedView />}
    </div>
  );
}

export default function Sizing() {
  return <NeedsData><SizingBody /></NeedsData>;
}

