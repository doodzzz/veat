import { useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { Row } from "../api";
import { NeedsData } from "../components/Layout";
import { ROLES, RoleTags, orderRoles, roleLabel, rolesText } from "../components/roles";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, ErrorBox, Loading, PageHead, Spinner, Tile } from "../components/ui";
import { gib, int } from "../format";
import { usePid, useView } from "../hooks";

interface RolesData {
  tags: { id: string; label: string }[];
  clusters: Row[];
  summary: { management: number; workload_compute: number; workload_edge: number; untagged: number; clusters: number };
}

interface Item { vcenter: string | null; cluster: string; tags: string[] }

type RoleFilter = "" | "management" | "workload_compute" | "workload_edge" | "untagged" | "differs";

const keyOf = (c: Row) => `${c.vcenter ?? ""}|${c.cluster}`;
const same = (a: string[], b: string[]) => orderRoles(a).join() === orderRoles(b).join();

function ClusterRolesBody() {
  const pid = usePid();
  const qc = useQueryClient();
  const { data, error } = useView<RolesData>("cluster-roles");
  const [f, setF] = useState({ q: "", vcenter: "", datacenter: "", role: "" as RoleFilter });
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const rows = useMemo(() => {
    if (!data) return [];
    const q = f.q.trim().toLowerCase();
    return data.clusters.filter((c) => {
      if (f.vcenter && c.vcenter !== f.vcenter) return false;
      if (f.datacenter && c.datacenter !== f.datacenter) return false;
      if (f.role === "untagged" && c.tags.length) return false;
      if (f.role === "differs" && same(c.tags, c.suggested)) return false;
      if (f.role && !["untagged", "differs"].includes(f.role) && !c.tags.includes(f.role)) return false;
      return !q || [c.cluster, c.datacenter, c.vcenter, c.reason, rolesText(c.tags)].some((v) => String(v ?? "").toLowerCase().includes(q));
    });
  }, [data, f]);

  if (error) return <div className="page"><ErrorBox error={error} /></div>;
  if (!data) return <Loading what="Cluster roles" />;

  const vcenters = [...new Set(data.clusters.map((c) => c.vcenter as string))].sort();
  const dcs = [...new Set(data.clusters.filter((c) => !f.vcenter || c.vcenter === f.vcenter).map((c) => c.datacenter as string))].sort();
  const untaggedWithSuggestion = data.clusters.filter((c) => !c.tags.length);
  const differs = data.clusters.filter((c) => c.tags.length && !same(c.tags, c.suggested)).length;

  const save = async (items: Item[]) => {
    if (!items.length) return;
    setBusy(true);
    setStatus(null);
    const byKey = new Map(items.map((i) => [`${i.vcenter ?? ""}|${i.cluster}`, i]));
    qc.setQueryData<RolesData>(["view", pid, "cluster-roles"], (d) => d && {
      ...d, clusters: d.clusters.map((c) => (byKey.has(keyOf(c)) ? { ...c, tags: orderRoles(byKey.get(keyOf(c))!.tags) } : c)),
    });
    try {
      await api.put(`/projects/${pid}/cluster-roles`, { items });
      setStatus({ kind: "ok", text: `Saved ${items.length === 1 ? items[0].cluster : `${int(items.length)} clusters`}` });
    } catch (err) {
      setStatus({ kind: "err", text: err instanceof Error ? err.message : "Could not save." });
    }
    await Promise.all([qc.invalidateQueries({ queryKey: ["view", pid] }), qc.invalidateQueries({ queryKey: ["sizing", pid] })]);
    setBusy(false);
  };
  const toggle = (c: Row, role: string) =>
    void save([{ vcenter: c.vcenter, cluster: c.cluster, tags: c.tags.includes(role) ? c.tags.filter((t: string) => t !== role) : [...c.tags, role] }]);
  const selected = data.clusters.filter((c) => sel.has(keyOf(c)));
  const bulk = (fn: (tags: string[]) => string[]) => {
    void save(selected.map((c) => ({ vcenter: c.vcenter, cluster: c.cluster, tags: orderRoles(fn(c.tags)) })));
    setSel(new Set());
  };

  const multiVc = vcenters.length > 1;
  const cols: Col[] = [
    { key: "pick", label: "", sort: false, csv: false, className: "",
      render: (c) => <input type="checkbox" aria-label={`Select ${c.cluster}`} checked={sel.has(keyOf(c))}
        onChange={(e) => { const next = new Set(sel); if (e.target.checked) next.add(keyOf(c)); else next.delete(keyOf(c)); setSel(next); }} /> },
    { key: "cluster", label: "Cluster", className: "nowrap",
      render: (c) => <Link to={`/p/${pid}/clusters/${c.source_id}/${encodeURIComponent(c.cluster)}`}><b>{c.cluster}</b></Link> },
    { key: "datacenter", label: "Datacenter", className: "nowrap" },
    { key: "vcenter", label: "vCenter", hidden: !multiVc, className: "nowrap" },
    { key: "hosts", label: "Hosts", num: true, render: (c) => int(c.hosts) },
    { key: "cores", label: "Cores", num: true, render: (c) => int(c.cores) },
    { key: "memory_gib", label: "Memory", num: true, render: (c) => gib(c.memory_gib) },
    { key: "vms_on", label: "VMs on", num: true, render: (c) => int(c.vms_on) },
    { key: "verdict", label: "VCF 9.1", render: (c) => <Badge status={c.verdict} /> },
    { key: "tags", label: "Roles", value: (c) => rolesText(c.tags) || null, className: "",
      render: (c) => (
        <span className="role-tags" style={{ flexWrap: "nowrap" }}>
          {ROLES.map((r) => (
            <button key={r.id} type="button" className={`role-tag ${r.id}`} aria-pressed={c.tags.includes(r.id)} disabled={busy}
              title={c.tags.includes(r.id) ? `Remove ${r.label}` : `Tag as ${r.label}`} onClick={() => toggle(c, r.id)}>{r.label}</button>
          ))}
        </span>
      ) },
    { key: "suggested", label: "Suggested", value: (c) => rolesText(c.suggested), className: "",
      render: (c) => (
        <div style={{ minWidth: 230, maxWidth: 380, whiteSpace: "normal" }}>
          <div className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
            <RoleTags tags={c.suggested} />
            {!same(c.tags, c.suggested) && (
              <button className="btn ghost sm" disabled={busy} onClick={() => void save([{ vcenter: c.vcenter, cluster: c.cluster, tags: c.suggested }])}>Use</button>
            )}
          </div>
          <div className="muted" style={{ fontSize: 11.5, marginTop: 3, lineHeight: 1.4 }}>{c.reason}</div>
        </div>
      ) },
    { key: "reason", label: "Why suggested", hidden: true },
    { key: "vcf_domain", label: "VCF domain", hidden: !data.clusters.some((c) => c.vcf_domain), render: (c) => c.vcf_domain ?? <span className="muted">–</span> },
  ];

  const s = data.summary;
  return (
    <div className="page">
      <PageHead title="Cluster roles"
        sub="Tag each cluster with the role it plays in the target VCF design. A cluster can carry several roles. Sizing evaluates the clusters tagged Management; roles are saved with the project and survive re-analysis and re-imports.">
        {busy && <Spinner />}
        {status && <span className={status.kind === "ok" ? "muted" : "tone-crit"}>{status.text}</span>}
        <Link className="btn" to={`/p/${pid}/sizing`}>Open sizing</Link>
      </PageHead>
      <div className="stack">
        <div className="grid g4">
          {ROLES.map((r) => (
            <Tile key={r.id} label={r.label} value={int(s[r.id])} foot={<RoleTags tags={[r.id]} />} />
          ))}
          <Tile label="Not tagged" value={int(s.untagged)} foot={`of ${int(s.clusters)} clusters`} />
        </div>
        {untaggedWithSuggestion.length > 0 && (
          <Banner>
            <div className="spread" style={{ flexWrap: "wrap" }}>
              <span>
                <b>{int(untaggedWithSuggestion.length)}</b> cluster{untaggedWithSuggestion.length !== 1 ? "s have" : " has"} no role yet. Suggestions come from the
                VMware appliances found on each cluster (vCenter, NSX Manager, SDDC Manager, VCF Operations, NSX Edge…) and from its name.
              </span>
              <button className="btn sm" disabled={busy}
                onClick={() => void save(untaggedWithSuggestion.map((c) => ({ vcenter: c.vcenter, cluster: c.cluster, tags: c.suggested })))}>
                Apply suggestions to untagged clusters
              </button>
            </div>
          </Banner>
        )}
        <div className="filterbar no-print" role="search" style={{ marginBottom: 0 }}>
          <input className="input sm" style={{ width: 240 }} placeholder="Search cluster, datacenter, reason…" value={f.q}
            onChange={(e) => setF({ ...f, q: e.target.value })} aria-label="Search" />
          {multiVc && (
            <label>vCenter
              <select className="input sm" value={f.vcenter} onChange={(e) => setF({ ...f, vcenter: e.target.value, datacenter: "" })}>
                <option value="">All</option>{vcenters.map((v) => <option key={v} value={v}>{v}</option>)}
              </select></label>
          )}
          <label>Datacenter
            <select className="input sm" value={f.datacenter} onChange={(e) => setF({ ...f, datacenter: e.target.value })}>
              <option value="">All</option>{dcs.map((v) => <option key={v} value={v}>{v}</option>)}
            </select></label>
          <label>Role
            <select className="input sm" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value as RoleFilter })}>
              <option value="">All</option>
              {ROLES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
              <option value="untagged">Not tagged</option>
              <option value="differs">Differs from suggestion{differs ? ` (${differs})` : ""}</option>
            </select></label>
          {(f.q || f.vcenter || f.datacenter || f.role) && (
            <button className="btn ghost sm" onClick={() => setF({ q: "", vcenter: "", datacenter: "", role: "" })}>Clear filters</button>
          )}
        </div>
        <Card title="Clusters" hint="Click a role to switch it on or off for that cluster; changes are saved at once." flush>
          <DataTable rows={rows} cols={cols} rowKey={keyOf} csv="cluster-roles" maxHeight="calc(100vh - 330px)"
            empty="No cluster matches the filters."
            toolbar={
              <div className="row" style={{ gap: 6 }}>
                <button className="btn ghost sm" onClick={() => setSel(new Set(rows.map(keyOf)))} disabled={!rows.length}>Select shown</button>
                {selected.length > 0 && (
                  <>
                    <span className="muted" style={{ fontSize: 12 }}>{int(selected.length)} selected:</span>
                    {ROLES.map((r) => (
                      <button key={r.id} className="btn sm" disabled={busy} onClick={() => bulk((t) => [...new Set([...t, r.id])])}>+ {roleLabel(r.id)}</button>
                    ))}
                    <button className="btn sm" disabled={busy} onClick={() => bulk(() => [])}>Clear roles</button>
                    <button className="btn ghost sm" onClick={() => setSel(new Set())}>Deselect</button>
                  </>
                )}
              </div>
            } />
        </Card>
      </div>
    </div>
  );
}

export default function ClusterRoles() {
  return <NeedsData><ClusterRolesBody /></NeedsData>;
}
