import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import type { Project, Row } from "../api";
import { NumberInput } from "../components/NumberInput";
import { Banner, Card, ErrorBox, Loading, PageHead, Spinner } from "../components/ui";
import { usePid, useProject, useRefreshProject, useView } from "../hooks";

interface Schema {
  numeric: { key: string; default: number; min: number; max: number; label: string; unit: string; group: string; integer?: boolean }[];
  versions: string[];
  vcf_releases: { id: string; label: string; ga: string }[];
  defaults: Row;
  features: { key: string; label: string; description: string; default: boolean }[];
  tenant_modes: { id: string; label: string }[];
  default_pattern: string;
}

interface VcdDetected { detected: { vms: number; vdcs: number; orgs: number; pvdcs: number; vdc_names: string[] } }

/** Preview of a tenant pattern on the Org VDC names found in the project (JavaScript regex, close to the server's RE2). */
function preview(pattern: string, names: string[]): { rows: [string, string | null][]; error: string | null } {
  try {
    const re = new RegExp(pattern);
    return { rows: names.slice(0, 8).map((n) => [n, re.exec(n)?.[1] || null]), error: null };
  } catch (e) {
    return { rows: [], error: e instanceof Error ? e.message : "Invalid expression" };
  }
}

function Features({ schema, settings, set, hasData }: { schema: Schema; settings: Row; set: (s: Row) => void; hasData: boolean }) {
  const vcd = useView<VcdDetected>("vcd", hasData);
  const d = vcd.data?.detected;
  const on = Boolean(settings.vcd_enabled);
  const pv = settings.vcd_tenant_mode === "prefix" ? preview(settings.vcd_tenant_pattern ?? "", d?.vdc_names ?? []) : null;
  const f = schema.features.find((x) => x.key === "vcd_enabled");
  return (
    <Card title="Features" hint="Optional views. Switching them on or off does not re-run the analysis.">
      <label className={`choice${on ? " on" : ""}`}>
        <input type="checkbox" checked={on} onChange={(e) => set({ ...settings, vcd_enabled: e.target.checked })} />
        <div>
          <b>{f?.label ?? "VMware Cloud Director tenants"}</b>
          <div className="help" style={{ marginTop: 2 }}>{f?.description}</div>
          {d && (
            <div className="sub" style={{ fontSize: 12, marginTop: 6 }}>
              {d.vms ? <>Detected in this project: {d.vms.toLocaleString("en-US")} VMs in {d.vdcs} Org VDC{d.vdcs !== 1 ? "s" : ""} of {d.orgs} organisation{d.orgs !== 1 ? "s" : ""}.</>
                : "No VCD-managed VMs recognised in the imported exports."}
            </div>
          )}
        </div>
      </label>
      {on && (
        <div className="grid g2" style={{ gap: 12, marginTop: 14 }}>
          <label className="field"><span>Group tenants by</span>
            <select className="input" value={settings.vcd_tenant_mode ?? "auto"} onChange={(e) => set({ ...settings, vcd_tenant_mode: e.target.value })}>
              {schema.tenant_modes.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
            </select>
            <span className="help">Automatic uses the organisation folder VCD creates above each Org VDC folder; without one, every Org VDC is its own tenant.</span></label>
          {settings.vcd_tenant_mode === "prefix" && (
            <label className="field"><span>Tenant pattern (first capture group)</span>
              <input className="input mono" value={settings.vcd_tenant_pattern ?? schema.default_pattern} spellCheck={false} maxLength={200}
                onChange={(e) => set({ ...settings, vcd_tenant_pattern: e.target.value })} />
              <span className="help">Applied to the Org VDC name. Default <span className="mono">{schema.default_pattern}</span> takes the text before the first dash, underscore or space.</span>
              {pv?.error && <span className="tone-crit" style={{ fontSize: 12 }}>{pv.error}</span>}
              {pv && !pv.error && pv.rows.length > 0 && (
                <table className="t" style={{ marginTop: 6 }}>
                  <thead><tr><th>Org VDC</th><th>Tenant</th></tr></thead>
                  <tbody>{pv.rows.map(([n, t]) => <tr key={n}><td className="mono">{n}</td><td>{t ?? <span className="muted">no match: own tenant</span>}</td></tr>)}</tbody>
                </table>
              )}
            </label>
          )}
        </div>
      )}
    </Card>
  );
}

export default function ProjectSettings() {
  const pid = usePid();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const refresh = useRefreshProject();
  const { data: project } = useProject();
  const schema = useQuery({ queryKey: ["settings-schema"], queryFn: () => api.get<Schema>("/projects/settings-schema"), staleTime: Infinity });
  const [meta, setMeta] = useState({ name: "", customer: "", description: "" });
  const [settings, setSettings] = useState<Row>({});
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState("");

  useEffect(() => {
    if (project) {
      setMeta({ name: project.name, customer: project.customer, description: project.description });
      setSettings(project.settings);
    }
  }, [project]);

  if (!project || schema.isLoading) return <Loading />;
  if (!schema.data) return <div className="page"><ErrorBox error={schema.error} /></div>;
  const groups = [...new Set(schema.data.numeric.map((n) => n.group))];

  const save = async () => {
    setState("saving");
    setError("");
    try {
      await api.patch<Project>(`/projects/${pid}`, { ...meta, settings });
      await refresh();
      setState("saved");
      setTimeout(() => setState("idle"), 2500);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save.");
      setState("idle");
    }
  };
  const remove = async () => {
    if (!confirm(`Delete project "${project.name}" and all of its imported data? This cannot be undone.`)) return;
    await api.del(`/projects/${pid}`);
    await qc.invalidateQueries({ queryKey: ["projects"] });
    navigate("/projects");
  };

  return (
    <div className="page" style={{ maxWidth: 1100 }}>
      <PageHead title="Project settings" sub="Targets, thresholds and optional features. Saving re-runs the analysis when a target or threshold changed (typically under a second).">
        {state === "saving" && <Spinner />}
        {state === "saved" && <span className="muted">Saved</span>}
        <button className="btn" onClick={() => setSettings({ ...schema.data.defaults, vcd_enabled: settings.vcd_enabled,
          vcd_tenant_mode: settings.vcd_tenant_mode, vcd_tenant_pattern: settings.vcd_tenant_pattern, report_prepared_by: settings.report_prepared_by })}>Reset thresholds</button>
        <button className="btn primary" onClick={() => void save()} disabled={state === "saving" || !meta.name.trim()}>Save</button>
      </PageHead>
      <div className="stack">
        {error && <Banner kind="crit">{error}</Banner>}
        <Card title="Project">
          <div className="grid g2" style={{ gap: 12 }}>
            <label className="field"><span>Name</span><input className="input" value={meta.name} maxLength={120} onChange={(e) => setMeta({ ...meta, name: e.target.value })} /></label>
            <label className="field"><span>Customer</span><input className="input" value={meta.customer} maxLength={120} onChange={(e) => setMeta({ ...meta, customer: e.target.value })} />
              <span className="help">Shown on the report, the presentation and the bundle README.</span></label>
            <label className="field"><span>Prepared by</span>
              <input className="input" value={settings.report_prepared_by ?? ""} maxLength={120} placeholder="Your name, team or company"
                onChange={(e) => setSettings({ ...settings, report_prepared_by: e.target.value.replace(/[\r\n]/g, " ") })} />
              <span className="help">Title slide of the presentation and the bundle README. Changing it does not re-run the analysis.</span></label>
          </div>
          <label className="field" style={{ marginTop: 12 }}><span>Description</span>
            <textarea className="input" rows={2} value={meta.description} onChange={(e) => setMeta({ ...meta, description: e.target.value })} /></label>
        </Card>
        <Card title="Targets">
          <div className="grid g2" style={{ gap: 12 }}>
            <label className="field"><span>Target vSphere release</span>
              <select className="input" value={settings.target_version} onChange={(e) => setSettings({ ...settings, target_version: e.target.value })}>
                {schema.data.versions.map((v) => <option key={v} value={v}>vSphere {v}</option>)}
              </select>
              <span className="help">Drives the Compatibility page: CPU, device, guest OS and upgrade-path checks.</span></label>
            <label className="field"><span>VCF target release</span>
              <select className="input" value={settings.vcf_release} onChange={(e) => setSettings({ ...settings, vcf_release: e.target.value })}>
                {schema.data.vcf_releases.map((r) => <option key={r.id} value={r.id}>{r.label} (GA {r.ga})</option>)}
              </select>
              <span className="help">Used for the back-in-time check: source builds released after this date cannot be upgraded or converged.</span></label>
          </div>
        </Card>
        <Features schema={schema.data} settings={settings} set={setSettings} hasData={Boolean(project.stats.sources)} />
        {groups.map((g) => (
          <Card key={g} title={`${g} thresholds`}>
            <div className="grid g3" style={{ gap: 12 }}>
              {schema.data.numeric.filter((n) => n.group === g).map((n) => (
                <label className="field" key={n.key}>
                  <span>{n.label}{n.unit && <span className="muted"> ({n.unit.trim()})</span>}</span>
                  <NumberInput value={typeof settings[n.key] === "number" ? settings[n.key] : n.default} min={n.min} max={n.max}
                    integer={Boolean(n.integer)} step={n.integer || Number.isInteger(n.default) ? 1 : 0.05} label={n.label}
                    onChange={(v) => setSettings({ ...settings, [n.key]: v })} />
                  <span className="help">Default {n.default} · allowed {n.min} to {n.max}</span>
                </label>
              ))}
            </div>
          </Card>
        ))}
        <Card title="Danger zone">
          <div className="spread">
            <span className="sub">Delete this project with all imported data, findings and checklist answers.</span>
            <button className="btn danger" onClick={() => void remove()}>Delete project</button>
          </div>
        </Card>
      </div>
    </div>
  );
}
