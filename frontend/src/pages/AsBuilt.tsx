import { useState } from "react";
import { Link } from "react-router-dom";
import { fetchFile } from "../api";
import { Icon } from "../components/icons";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import { Badge, Banner, Card, Empty, ErrorBox, Loading, PageHead, Spinner, Tile } from "../components/ui";
import { int } from "../format";
import { usePid, useProject, useView } from "../hooks";

interface Section { num: string; title: string; tables: number; rows: number; gaps: number }
interface Chapter extends Section { sections: Section[] }
interface Domain {
  name: string; type: string; vcenter: string | null; nsx: string | null; status: string | null; clusters: string[];
  vcenter_export: boolean; nsx_export: boolean; configuration: boolean; avi: string[]; recovery: string[];
}
interface Instance {
  id: string; name: string; origin: "sddcm" | "vcfops" | "vcenter"; version: string | null; sddc_manager: string | null;
  domains: Domain[]; sources: { kind: string; label: string; server: string }[]; gaps: string[]; chapters: Chapter[];
  tables: number; rows: number;
}
interface Outline {
  instances: Instance[];
  fleet: { kind: string; label: string; servers: string[] }[];
  unplaced: { kind: string; label: string; server: string }[];
}

const ORIGIN: Record<Instance["origin"], [string, string]> = {
  sddcm: ["ready", "SDDC Manager export"],
  vcfops: ["review", "From VCF Operations (no SDDC Manager export)"],
  vcenter: ["low", "vSphere environment (no SDDC Manager)"],
};

const yes = (ok: boolean, what?: string) => ok ? <Badge status="ready" text={what ?? "Collected"} /> : <Badge status="review" text="Not collected" />;

function Outline({ chapters }: { chapters: Chapter[] }) {
  return (
    <ol className="ab-outline">
      {chapters.map((c) => (
        <li key={c.num}>
          <details open={c.sections.length <= 6}>
            <summary>
              <b>{c.num} {c.title}</b>
              <span className="muted"> · {c.tables ? `${int(c.tables)} tables, ${int(c.rows)} rows` : "no data"}</span>
              {c.gaps > 0 && <span className="ab-gap"> · {c.gaps} not collected</span>}
            </summary>
            {c.sections.length > 0 && (
              <ol>
                {c.sections.map((s) => (
                  <li key={s.num}>
                    <span>{s.num} {s.title}</span>
                    <span className="muted"> · {s.tables ? `${int(s.tables)} tables, ${int(s.rows)} rows` : "no data"}</span>
                    {s.gaps > 0 && <span className="ab-gap"> · not collected</span>}
                  </li>
                ))}
              </ol>
            )}
          </details>
        </li>
      ))}
    </ol>
  );
}

function InstanceCard({ inst, busy, onDownload }: { inst: Instance; busy: boolean; onDownload: () => void }) {
  const [tone, origin] = ORIGIN[inst.origin];
  return (
    <Card title={<>{inst.name} <span style={{ marginLeft: 8 }}><Badge status={tone} text={origin} /></span></>}
      hint={[inst.origin === "vcenter" ? "vCenter" : "VCF", inst.version, inst.sddc_manager && `SDDC Manager ${inst.sddc_manager}`,
        `${inst.domains.length} domain${inst.domains.length === 1 ? "" : "s"}`].filter(Boolean).join(" · ")}
      actions={
        <button className="btn primary" onClick={onDownload} disabled={busy}>
          {busy ? <Spinner /> : <Icon name="download" />} Word document (.docx)
        </button>
      }>
      <div className="stack">
        {inst.gaps.length > 0 && (
          <Banner kind="warn">
            <b>Not in the document until collected:</b>
            <ul style={{ margin: "4px 0 0 18px" }}>{inst.gaps.map((g) => <li key={g}>{g}</li>)}</ul>
          </Banner>
        )}
        <DataTable rows={inst.domains} rowKey={(d) => d.name} cols={[
          { key: "name", label: "Domain", render: (d) => <><b>{d.name}</b><div className="muted" style={{ fontSize: 12 }}>{d.type}{d.status ? ` · ${d.status}` : ""}</div></> },
          { key: "clusters", label: "Clusters", className: "wrap sub", value: (d) => d.clusters.join(", ") || null },
          { key: "vcenter", label: "vCenter", render: (d) => <>{d.vcenter ?? "–"}<div>{yes(d.vcenter_export)}</div></> },
          { key: "configuration", label: "Configuration sheets", render: (d) => d.vcenter_export ? yes(d.configuration, "Yes") : "–" },
          { key: "nsx", label: "NSX Manager", render: (d) => d.nsx || d.nsx_export ? <>{d.nsx ?? "–"}<div>{yes(d.nsx_export)}</div></> : "–" },
          { key: "avi", label: "Avi", value: (d) => d.avi.join(", ") || null },
          { key: "recovery", label: "Protection & Recovery", value: (d) => d.recovery.join(", ") || null },
        ]} />
        <div>
          <h3 style={{ marginBottom: 6 }}>Document outline</h3>
          <div className="sub" style={{ marginBottom: 8 }}>
            {int(inst.chapters.length)} chapters · {int(inst.tables)} tables · {int(inst.rows)} rows
            {inst.sources.length ? ` from ${inst.sources.map((x) => x.label).join(", ")}` : ""}{inst.sources.length ? " and the fleet services" : " from the fleet services"}
          </div>
          <Outline chapters={inst.chapters} />
        </div>
      </div>
    </Card>
  );
}

function AsBuiltBody() {
  const pid = usePid();
  const { data: project } = useProject();
  const { data, error, isLoading } = useView<Outline>("asbuilt");
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState<unknown>(null);
  if (isLoading) return <Loading what="Reading the exports" />;
  if (error || !data || !project) return <div className="page"><ErrorBox error={error} /></div>;
  const get = async (id: string) => {
    setBusy(id);
    setFailed(null);
    try {
      await fetchFile(`/api/projects/${pid}/asbuilt/${encodeURIComponent(id)}.docx`);
    } catch (e) {
      setFailed(e);
    } finally {
      setBusy(null);
    }
  };
  const vcf = data.instances.filter((i) => i.origin !== "vcenter").length;
  return (
    <div className="page">
      <PageHead title="As-built"
        sub="Low-level design documents generated from the VEAT Collector exports: one Word document per VCF instance, with the fleet services, the instance and each domain (vCenter, clusters, hosts, networking, storage, NSX, Avi, Protection and Recovery) as chapters." />
      <div className="stack">
        {failed !== null && <ErrorBox error={failed} />}
        <div className="grid gauto">
          <Tile label="VCF instances" value={int(vcf)} foot={`${int(data.instances.length - vcf)} vSphere environments`} />
          <Tile label="Domains" value={int(data.instances.reduce((n, i) => n + i.domains.length, 0))}
            foot={`${int(data.instances.reduce((n, i) => n + i.domains.filter((d) => d.vcenter_export).length, 0))} with a vCenter export`} />
          {data.fleet.map((f) => (
            <Tile key={f.kind} label={f.label} value={f.servers.length ? int(f.servers.length) : "–"}
              foot={f.servers.length ? f.servers.join(", ") : "Not collected"} />
          ))}
        </div>
        {data.unplaced.length > 0 && (
          <Banner kind="warn">
            Not placed in any instance (no domain names their vCenter or NSX Manager): {data.unplaced.map((u) => `${u.label} ${u.server}`).join(", ")}.
          </Banner>
        )}
        <Banner>
          The documents carry the project and customer names and <b>Prepared by</b> from the project settings ({project.settings.report_prepared_by
            ? <b>{project.settings.report_prepared_by}</b> : "not set"}; change it on the <Link to={`/p/${pid}/report`}>Report</Link> page).
          Word builds the table of contents when the document is opened (accept the prompt to update fields).
        </Banner>
        {data.instances.length === 0 ? (
          <Empty title="Nothing to document yet">
            <p>Import a vCenter or SDDC Manager export from VEAT Collector 1.11 or later.</p>
          </Empty>
        ) : data.instances.map((inst) => (
          <InstanceCard key={inst.id} inst={inst} busy={busy === inst.id} onDownload={() => void get(inst.id)} />
        ))}
      </div>
    </div>
  );
}

export default function AsBuilt() {
  return <NeedsData><AsBuiltBody /></NeedsData>;
}
