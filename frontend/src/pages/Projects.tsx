import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import type { Project } from "../api";
import { Icon } from "../components/icons";
import { Badge, Banner, Empty, ErrorBox, Loading, Modal, PageHead } from "../components/ui";
import { DataTable } from "../components/Table";
import { date, int } from "../format";

function NewProject({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", customer: "", description: "" });
  const [error, setError] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const p = await api.post<Project>("/projects", form);
      await qc.invalidateQueries({ queryKey: ["projects"] });
      navigate(`/p/${p.id}/sources`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the project.");
    }
  };
  return (
    <Modal title="New project" onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <label className="field"><span>Project name</span>
          <input className="input" autoFocus required maxLength={120} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder="e.g. Core banking estate assessment" /></label>
        <label className="field"><span>Customer</span>
          <input className="input" maxLength={120} value={form.customer} onChange={(e) => setForm({ ...form, customer: e.target.value })} /></label>
        <label className="field"><span>Description</span>
          <textarea className="input" rows={3} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></label>
        {error && <Banner kind="crit">{error}</Banner>}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn" onClick={onClose}>Cancel</button>
          <button className="btn primary" disabled={!form.name.trim()}>Create project</button>
        </div>
      </form>
    </Modal>
  );
}

export function Projects() {
  const { data, error, isLoading } = useQuery({ queryKey: ["projects"], queryFn: () => api.get<Project[]>("/projects") });
  const [creating, setCreating] = useState(false);
  return (
    <div className="page">
      <PageHead title="Projects" sub="Each project is an isolated assessment: its own RVTools imports, analysis settings and findings.">
        <button className="btn primary" onClick={() => setCreating(true)}><Icon name="plus" /> New project</button>
      </PageHead>
      {isLoading ? <Loading /> : error ? <ErrorBox error={error} /> : !data?.length ? (
        <div className="card">
          <Empty title="No projects yet">
            <p style={{ marginBottom: 14 }}>Create a project, then import one RVTools export per vCenter.</p>
            <button className="btn primary" onClick={() => setCreating(true)}><Icon name="plus" /> New project</button>
          </Empty>
        </div>
      ) : (
        <div className="card">
          <DataTable<Project> rows={data} rowKey={(p) => p.id} csv="projects" search cols={[
            { key: "name", label: "Project", render: (p) => <><Link to={`/p/${p.id}/${p.stats.sources ? "overview" : "sources"}`}><b>{p.name}</b></Link>
              {p.description && <div className="muted truncate" style={{ maxWidth: 380 }}>{p.description}</div>}</> },
            { key: "description", label: "Description", hidden: true },
            { key: "customer", label: "Customer" },
            { key: "vcenters", label: "vCenters", num: true, value: (p) => p.stats.sources ?? 0, render: (p) => int(p.stats.sources ?? 0) },
            { key: "clusters", label: "Clusters", num: true, value: (p) => p.stats.clusters, render: (p) => int(p.stats.clusters) },
            { key: "hosts", label: "Hosts", num: true, value: (p) => p.stats.hosts, render: (p) => int(p.stats.hosts) },
            { key: "vms", label: "VMs", num: true, value: (p) => p.stats.vms, render: (p) => int(p.stats.vms) },
            { key: "target", label: "Target", value: (p) => `vSphere ${p.settings.target_version}` },
            { key: "blockers", label: "VCF 9.1 blockers", value: (p) => (p.stats.sources ? p.stats.vcf_blockers ?? 0 : null),
              render: (p) => (!p.stats.sources ? <span className="muted">No data</span>
                : p.stats.vcf_blockers ? <Badge status="blocker" text={`${int(p.stats.vcf_blockers)} blockers`} /> : <Badge status="ready" text="No blockers" />) },
            { key: "updated_at", label: "Updated", className: "nowrap", value: (p) => date(p.updated_at) },
          ]} />
        </div>
      )}
      {creating && <NewProject onClose={() => setCreating(false)} />}
    </div>
  );
}
