import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import type { Row } from "../api";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Banner, Card, Empty, ErrorBox, Loading, PageHead, Spinner, Tabs, Tile } from "../components/ui";
import { int } from "../format";

// ---- types ----------------------------------------------------------------------------------------------------

interface Agg { hosts: number; sockets: number; cores: number; licensed_cores: number; no_cpu_data: number; maintenance: number }
interface VersionAgg extends Agg { esx_major: string }
interface CustomerRow extends Agg { key: string; customer: string; projects: string[]; host_records: number; duplicates: number; by_version: VersionAgg[] }
interface ProjectRow extends Agg {
  id: string; name: string; customer: string; customer_key: string; sources: number; exported: string | null; vcenters: string[];
  by_version: VersionAgg[];
}
interface CoresData {
  min_cores_per_cpu: number;
  versions: string[];
  totals: Agg & { by_version: VersionAgg[]; duplicates: number };
  customers: CustomerRow[];
  projects: ProjectRow[];
}
type Tab = "customers" | "projects" | "hosts";

const ALL = "*";
const esx = (v: string) => (v === "Unknown" ? "Unknown" : `ESX ${v}`);

/** One row per ESX version of every group, then the group's total (the group's name only on its first row). */
function grouped<T extends Agg & { by_version: VersionAgg[] }>(items: T[], extra: (t: T) => Row): Row[] {
  const out: Row[] = [];
  for (const t of items) {
    const base = extra(t);
    t.by_version.forEach((v, i) => out.push({ ...base, ...v, row: esx(v.esx_major), first: i === 0, kind: "version" }));
    out.push({ ...t, ...base, esx_major: null, row: "Total", first: t.by_version.length === 0, kind: "total" });
  }
  return out;
}

const figureCols: Col[] = [
  { key: "row", label: "ESX version", sort: false, className: "nowrap",
    render: (r) => (r.kind === "total" ? <b>Total</b> : r.row) },
  { key: "hosts", label: "Hosts", num: true, sort: false, render: (r) => int(r.hosts) },
  { key: "sockets", label: "CPUs", num: true, sort: false, render: (r) => int(r.sockets) },
  { key: "cores", label: "Physical cores", num: true, sort: false, render: (r) => (r.kind === "total" ? <b>{int(r.cores)}</b> : int(r.cores)) },
  { key: "licensed_cores", label: "Licensed cores", num: true, sort: false,
    render: (r) => (r.kind === "total" ? <b>{int(r.licensed_cores)}</b> : int(r.licensed_cores)) },
];

function Notes({ a }: { a: Agg }) {
  const bits = [];
  if (a.no_cpu_data) bits.push(`${int(a.no_cpu_data)} without CPU data (counted as 0)`);
  if (a.maintenance) bits.push(`${int(a.maintenance)} in maintenance mode (counted)`);
  return bits.length ? <span className="muted">{bits.join(" · ")}</span> : null;
}

// ---- page -----------------------------------------------------------------------------------------------------

export default function Cores() {
  const [params, setParams] = useSearchParams();
  const customer = params.get("customer") ?? ALL;
  const project = params.get("project") ?? ALL;
  const [tab, setTab] = useState<Tab>("customers");
  const [hostVersion, setHostVersion] = useState(ALL);
  const [hostCounted, setHostCounted] = useState<"all" | "counted" | "superseded">("all");
  const { data, error, isLoading, isFetching } = useQuery({ queryKey: ["cores"], queryFn: () => api.get<CoresData>("/cores") });
  const hostQuery = useMemo(() => {
    const p = new URLSearchParams();
    if (customer !== ALL) p.set("customer", customer);      // "" selects the projects without a customer
    if (project !== ALL) p.set("project", project);
    const s = p.toString();
    return s ? `?${s}` : "";
  }, [customer, project]);
  const hosts = useQuery({
    queryKey: ["cores", "hosts", hostQuery],
    queryFn: () => api.get<Row[]>(`/cores/hosts${hostQuery}`),
    enabled: tab === "hosts" && Boolean(data),
  });

  const view = useMemo(() => {
    if (!data) return null;
    const selectedProject = project === ALL ? null : data.projects.find((p) => p.id === project) ?? null;
    const only = selectedProject ? selectedProject.customer_key : customer;
    const customers = only === ALL ? data.customers : data.customers.filter((c) => c.key === only);
    const keys = new Set(customers.map((c) => c.key));
    const projects = data.projects.filter((p) => keys.has(p.customer_key) && (project === ALL || p.id === project));
    const selectedCustomer = customer === ALL ? null : data.customers.find((c) => c.key === customer) ?? null;
    const scope: Agg & { by_version: VersionAgg[] } = selectedProject ?? selectedCustomer ?? data.totals;
    const label = selectedProject ? `Project ${selectedProject.name}` : selectedCustomer ? selectedCustomer.customer : "All customers";
    const duplicates = selectedProject ? 0 : selectedCustomer ? selectedCustomer.duplicates : data.totals.duplicates;
    return { customers, projects, scope, label, duplicates, selectedProject, selectedCustomer };
  }, [data, customer, project]);

  const set = (c: string, p: string) => {
    const next = new URLSearchParams();
    if (c !== ALL) next.set("customer", c);
    if (p !== ALL) next.set("project", p);
    setParams(next, { replace: true });
  };

  if (isLoading) return <Loading what="Counting cores" />;
  if (error || !data || !view) return <div className="page"><ErrorBox error={error} /></div>;
  if (!data.projects.length) {
    return <div className="page"><PageHead title="vSphere core calculation" /><Empty title="No projects yet">Create a project and import RVTools exports first.</Empty></div>;
  }
  const { scope } = view;
  const minimum = data.min_cores_per_cpu;
  const uplift = scope.licensed_cores - scope.cores;
  const projectChoices = data.projects.filter((p) => customer === ALL || p.customer_key === customer);

  const versionRows: Row[] = [
    ...scope.by_version.map((v) => ({ ...v, row: esx(v.esx_major), kind: "version" })),
    { ...scope, row: "Total", kind: "total" },
  ];
  const versionCols: Col[] = [
    ...figureCols,
    { key: "share", label: "Share of licensed cores", sort: false, csv: false,
      render: (r) => (r.kind === "total" ? "" : (
        <div className="meter" style={{ minWidth: 160 }}>
          <div className="track"><div className="fill" style={{ width: `${scope.licensed_cores ? (100 * r.licensed_cores) / scope.licensed_cores : 0}%` }} /></div>
          <span className="val">{scope.licensed_cores ? Math.round((100 * r.licensed_cores) / scope.licensed_cores) : 0}%</span>
        </div>)) },
  ];

  const customerRows = grouped(view.customers, (c) => ({ group: c.customer, key: c.key, projects: c.projects.length, duplicates: c.duplicates }));
  const customerCols: Col[] = [
    { key: "group", label: "Customer", sort: false, value: (r) => r.group,
      render: (r) => (r.first ? <button className="link" onClick={() => set(r.key, ALL)} title="Show only this customer"><b>{r.group}</b></button> : "") },
    ...figureCols,
    { key: "projects", label: "Projects", num: true, sort: false, value: (r) => (r.kind === "total" ? r.projects : null),
      render: (r) => (r.kind === "total" ? int(r.projects) : "") },
    { key: "duplicates", label: "Overlap between projects", sort: false, value: (r) => (r.kind === "total" ? r.duplicates : null),
      render: (r) => (r.kind === "total" && r.duplicates
        ? <span className="muted">{int(r.duplicates)} host record{r.duplicates === 1 ? "" : "s"} also in another project, counted once</span> : "") },
  ];

  const projectRows = grouped(view.projects, (p) => ({ group: p.name, id: p.id, customer: p.customer, exported: p.exported, vcenters: p.vcenters, sources: p.sources }));
  const projectCols: Col[] = [
    { key: "group", label: "Project", sort: false, value: (r) => r.group,
      render: (r) => (r.first ? <Link to={`/p/${r.id}/overview`}><b>{r.group}</b></Link> : "") },
    { key: "customer", label: "Customer", sort: false, render: (r) => (r.first ? r.customer : "") },
    ...figureCols,
    { key: "exported", label: "Latest export", sort: false, value: (r) => (r.kind === "total" ? r.exported : null),
      render: (r) => (r.kind === "total" ? (r.exported ? String(r.exported).slice(0, 10) : <span className="muted">No data</span>) : "") },
    { key: "vcenters", label: "vCenters", sort: false, className: "wrap sub", value: (r) => (r.kind === "total" ? r.vcenters : null),
      render: (r) => (r.kind === "total" ? (r.vcenters as string[]).join(", ") : "") },
  ];

  const hostRows = (hosts.data ?? []).filter((h) => (hostVersion === ALL || h.esx_major === hostVersion)
    && (hostCounted === "all" || (hostCounted === "counted") === Boolean(h.counted)));
  const hostCols: Col[] = [
    { key: "customer", label: "Customer" },
    { key: "project", label: "Project", className: "nowrap", render: (h) => <Link to={`/p/${h.project_id}/overview`}>{h.project}</Link> },
    { key: "vcenter", label: "vCenter", className: "nowrap" }, { key: "datacenter", label: "Datacenter", hidden: true },
    { key: "cluster", label: "Cluster", className: "nowrap" },
    { key: "host", label: "Host", className: "nowrap", render: (h) => <b style={{ fontWeight: 600 }}>{h.host}</b> },
    { key: "esx_major", label: "ESX", value: (h) => h.esx_major, render: (h) => <span title={h.esx_label}>{h.esx_major}</span> },
    { key: "esx_label", label: "ESX release", hidden: true },
    { key: "num_cpu", label: "CPUs", num: true, render: (h) => int(h.num_cpu) },
    { key: "cores_per_cpu", label: "Cores per CPU", num: true, render: (h) => int(h.cores_per_cpu) },
    { key: "cores", label: "Physical cores", num: true, render: (h) => (h.no_cpu_data ? <span className="muted" title="RVTools has no CPU data for this host">–</span> : int(h.cores)) },
    { key: "licensed_cores", label: "Licensed cores", num: true, render: (h) => int(h.licensed_cores) },
    { key: "counted", label: "In the customer total", className: "nowrap", value: (h) => (h.counted ? "Yes" : `No: counted in ${h.counted_in}`),
      render: (h) => (h.counted ? "Yes" : <span className="muted">No · counted in {h.counted_in}</span>) },
    { key: "maintenance", label: "Maintenance mode", value: (h) => (h.maintenance ? "Yes" : ""), render: (h) => (h.maintenance ? "Yes" : "") },
    { key: "cpu_model", label: "CPU model", className: "wrap sub" },
    { key: "vendor", label: "Vendor", hidden: true }, { key: "model", label: "Model", hidden: true },
    { key: "as_of", label: "Exported", className: "nowrap" },
  ];
  const fileScope = view.selectedProject ? view.selectedProject.name : view.selectedCustomer ? view.selectedCustomer.customer : "all-customers";

  return (
    <div className="page">
      <PageHead title="vSphere core calculation"
        sub={`Physical and licensed cores of every host in every project, by ESX version. Licensed cores apply the ${minimum}-core minimum per CPU of per-core subscriptions; a customer's total counts a host once, from its most recent export.`}>
        {isFetching && <Spinner />}
      </PageHead>
      <div className="stack">
        <div className="row no-print" style={{ gap: 12, alignItems: "flex-end" }}>
          <label className="field" style={{ minWidth: 260 }}><span>Customer</span>
            <select className="input" value={customer} onChange={(e) => set(e.target.value, ALL)} aria-label="Customer">
              <option value={ALL}>All customers ({int(data.customers.length)})</option>
              {data.customers.map((c) => <option key={c.key} value={c.key}>{c.customer} · {c.projects.length} project{c.projects.length === 1 ? "" : "s"}</option>)}
            </select></label>
          <label className="field" style={{ minWidth: 300 }}><span>Project</span>
            <select className="input" value={project} onChange={(e) => set(customer, e.target.value)} aria-label="Project">
              <option value={ALL}>{customer === ALL ? "All projects" : "All projects of this customer"} ({int(projectChoices.length)})</option>
              {projectChoices.map((p) => <option key={p.id} value={p.id}>{p.name}{customer === ALL ? ` · ${p.customer}` : ""}</option>)}
            </select></label>
          {(customer !== ALL || project !== ALL) && <button className="btn ghost sm" onClick={() => set(ALL, ALL)}>Clear filters</button>}
        </div>

        <div className="grid g4">
          <Tile label="Physical cores" value={int(scope.cores)} foot={`${int(scope.sockets)} CPUs in ${int(scope.hosts)} hosts`} />
          <Tile label="Licensed cores" value={int(scope.licensed_cores)}
            foot={uplift > 0 ? `+${int(uplift)} from the ${minimum}-core minimum per CPU` : `No CPU below ${minimum} cores`} />
          <Tile label="ESX versions" value={int(scope.by_version.length)} foot={scope.by_version.map((v) => v.esx_major).join(" · ") || "–"} />
          <Tile label={view.selectedProject ? "Customer" : view.selectedCustomer ? "Projects" : "Customers"}
            value={view.selectedProject ? view.selectedProject.customer : view.selectedCustomer ? int(view.selectedCustomer.projects.length) : int(data.customers.length)}
            foot={view.selectedProject ? `${int(view.selectedProject.sources)} RVTools export(s)` : view.duplicates
              ? `${int(view.duplicates)} host record(s) in more than one project, counted once` : `${int(view.projects.length)} projects`} />
        </div>
        {(scope.no_cpu_data > 0 || scope.maintenance > 0) && <Banner>{view.label}: <Notes a={scope} /></Banner>}

        <Card title={`Cores by ESX version · ${view.label}`}
          hint={view.selectedProject ? "Every host of the project." : "Each host counted once per customer, from its most recent export."} flush>
          <DataTable rows={versionRows} cols={versionCols} rowKey={(r) => String(r.row)} csv={`cores-by-esx-${fileScope}`}
            rowClass={(r) => (r.kind === "total" ? "strong" : undefined)} />
        </Card>

        <div>
          <Tabs value={tab} onChange={setTab} tabs={[
            { key: "customers", label: "Per customer", count: view.customers.length },
            { key: "projects", label: "Per project", count: view.projects.length },
            { key: "hosts", label: "Hosts", count: hosts.data ? hostRows.length : null }]} />
          {tab === "customers" && (
            <div className="card">
              <DataTable rows={customerRows} cols={customerCols} rowKey={(r, i) => `${r.key}-${i}`} csv={`cores-per-customer-${fileScope}`}
                rowClass={(r) => (r.kind === "total" ? "strong" : undefined)} empty="No customer matches." />
            </div>
          )}
          {tab === "projects" && (
            <div className="card">
              <DataTable rows={projectRows} cols={projectCols} rowKey={(r, i) => `${r.id}-${i}`} csv={`cores-per-project-${fileScope}`}
                rowClass={(r) => (r.kind === "total" ? "strong" : undefined)} empty="No project matches." />
            </div>
          )}
          {tab === "hosts" && (
            <div className="card">
              {hosts.isLoading ? <Loading what="Hosts" /> : hosts.error ? <ErrorBox error={hosts.error} /> : (
                <DataTable rows={hostRows} cols={hostCols} rowKey={(h) => `${h.project_id}/${h.vcenter}/${h.host}`} csv={`cores-hosts-${fileScope}`} search
                  maxHeight="calc(100vh - 320px)" initialSort={{ key: "customer", dir: "asc" }}
                  toolbar={<>
                    <select className="input sm" value={hostVersion} onChange={(e) => setHostVersion(e.target.value)} aria-label="ESX version">
                      <option value={ALL}>All ESX versions</option>{data.versions.map((v) => <option key={v} value={v}>{esx(v)}</option>)}
                    </select>
                    <select className="input sm" value={hostCounted} onChange={(e) => setHostCounted(e.target.value as typeof hostCounted)} aria-label="Host records">
                      <option value="all">All host records</option>
                      <option value="counted">Counted in the customer total</option>
                      <option value="superseded">Also in a newer export (not counted again)</option>
                    </select>
                  </>} />
              )}
            </div>
          )}
        </div>
        <p className="muted" style={{ fontSize: 12.5 }}>
          Physical cores are the cores RVTools reports per host. Licensed cores are CPUs × the larger of the cores per CPU and {minimum}, the minimum
          per CPU of VMware per-core subscriptions (VCF and VVF); order-level purchase minimums are not applied. ESX versions are grouped by major
          release. Hosts in maintenance mode are counted; hosts without CPU data in the export count as 0. Projects without an import show no hosts.
        </p>
      </div>
    </div>
  );
}
