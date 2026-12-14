import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { DragEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { Row } from "../api";
import { Icon } from "../components/icons";
import { Banner, Card, Loading, PageHead, Spinner } from "../components/ui";
import { DataTable } from "../components/Table";
import { bytes, dateTime, int } from "../format";
import { usePid, useProject, useRefreshProject } from "../hooks";
import { SOURCES } from "../sources";

const kindLabel = (k: string | null | undefined) => SOURCES.find((x) => x.kind === (k || "vcenter"))?.label ?? String(k);

interface ImportOutcome {
  file: string;
  ok: boolean;
  message: string;
  detail?: Row;
}

/** A bare version is an RVTools version; VEAT Collector exports carry their name ("VEAT-Collector 1.2.0"). */
const toolLabel = (v?: string | null) => (!v ? "" : /^\d/.test(v) ? `RVTools ${v}` : v);

export default function Sources() {
  const pid = usePid();
  const { data: project } = useProject();
  const refresh = useRefreshProject();
  const sources = useQuery({ queryKey: ["view", pid, "sources"], queryFn: () => api.get<Row[]>(`/projects/${pid}/sources`) });
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [outcomes, setOutcomes] = useState<ImportOutcome[]>([]);

  const upload = async (files: FileList | File[]) => {
    const results: ImportOutcome[] = [];
    for (const file of Array.from(files)) {
      setBusy(file.name);
      const body = new FormData();
      body.append("file", file);
      try {
        const res = await api.post<{ import: Row; stats: Row }>(`/projects/${pid}/imports`, body);
        const rows = Object.values(res.import.tabs as Record<string, number>).reduce((a, b) => a + b, 0);
        results.push({
          file: file.name, ok: true, detail: res.import,
          message: `${res.import.kind && res.import.kind !== "vcenter" ? `${kindLabel(res.import.kind)} ` : ""}${res.import.vcenter}: ${int(rows)} rows from ${Object.keys(res.import.tabs).length} tabs imported in ${res.import.seconds}s, analysed in ${res.stats.analysis_seconds}s.`,
        });
      } catch (err) {
        results.push({ file: file.name, ok: false, message: err instanceof Error ? err.message : "Import failed." });
      }
      setOutcomes([...results]);
    }
    setBusy(null);
    await refresh();
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    if (e.dataTransfer.files.length) void upload(e.dataTransfer.files);
  };

  const remove = async (s: Row) => {
    if (!confirm(`Remove all data imported from ${s.vcenter}?`)) return;
    await api.del(`/projects/${pid}/sources/${s.id}`);
    await refresh();
  };

  return (
    <div className="page">
      <PageHead title="Data sources"
        sub="Import one RVTools or VEAT Collector export per vCenter Server, and the VEAT Collector exports of the products around them: Cloud Director, VCF Operations, SDDC Manager, NSX, VCF Automation, Avi, VCF Protection and Recovery and VCF Operations for logs. Importing a newer export of the same server replaces its previous data; analysis re-runs automatically.">
        {project?.stats.sources ? <Link className="btn primary" to={`/p/${pid}/overview`}>Open overview</Link> : null}
      </PageHead>
      <div className="stack">
        <div className={`dropzone${over ? " over" : ""}`} onClick={() => !busy && input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={onDrop}
          role="button" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && input.current?.click()}>
          <input ref={input} type="file" hidden multiple accept=".xlsx,.xlsm,.xls,.zip"
            onChange={(e) => { if (e.target.files?.length) void upload(e.target.files); e.target.value = ""; }} />
          {busy ? (
            <><Spinner /><p style={{ marginTop: 10 }}>Importing <b>{busy}</b>…</p></>
          ) : (
            <>
              <Icon name="upload" size={26} />
              <p style={{ marginTop: 8, fontWeight: 600 }}>Drop RVTools or VEAT Collector exports here, or click to choose files</p>
              <p className="muted">.xlsx (all tabs) or a .zip of the CSV exports · RVTools 3.x and 4.x layouts · VEAT Collector exports of every source</p>
            </>
          )}
        </div>

        {outcomes.map((o) => (
          <Banner key={o.file} kind={o.ok ? "info" : "crit"}>
            <b>{o.file}</b> — {o.message}
            {o.ok && (o.detail?.missing_tabs?.length ?? 0) > 0 && (
              <div className="muted">Tabs not present in this export (related checks are skipped): {o.detail?.missing_tabs.join(", ")}</div>
            )}
          </Banner>
        ))}

        <Card title="Imported sources" flush>
          {sources.isLoading ? <Loading /> : !sources.data?.length ? (
            <div className="empty">Nothing imported yet.</div>
          ) : (
            <DataTable rows={sources.data} rowKey={(s) => String(s.id)} csv="imported-sources" cols={[
              { key: "vcenter", label: "Source", render: (s) => <b>{s.vcenter}</b> },
              { key: "kind", label: "Kind", value: (s) => kindLabel(s.kind as string),
                render: (s) => (s.kind === "vcd" ? <Link to={`/p/${pid}/cloud-director`}>Cloud Director</Link>
                  : s.kind === "vcfops" ? <Link to={`/p/${pid}/vcf-operations`}>VCF Operations</Link>
                  : s.kind && s.kind !== "vcenter" ? <Link to={`/p/${pid}/inventory/${SOURCES.find((x) => x.kind === s.kind)?.first ?? ""}`}>{kindLabel(s.kind as string)}</Link>
                  : "vCenter") },
              { key: "vcenter_version", label: "Version" },
              { key: "filename", label: "File", className: "clip", title: (s) => s.filename },
              { key: "size_bytes", label: "Size", num: true, render: (s) => bytes(s.size_bytes) },
              { key: "rvtools_version", label: "Exported with", className: "nowrap", value: (s) => toolLabel(s.rvtools_version as string | null) },
              { key: "exported_at", label: "Exported", className: "nowrap" },
              { key: "imported_at", label: "Imported", className: "nowrap", render: (s) => dateTime(s.imported_at) },
              { key: "tabs", label: "Rows per tab", className: "clip muted", title: (s) => s.tabs },
              { key: "remove", label: "", sort: false, csv: false,
                render: (s) => <button className="btn ghost sm" onClick={() => void remove(s)} aria-label={`Remove ${s.vcenter}`}><Icon name="trash" /></button> },
            ]} />
          )}
        </Card>

        <Card title="Getting a complete export">
          <ul style={{ margin: 0, paddingLeft: 18, color: "var(--ink-2)" }}>
            <li>Run RVTools against vCenter (not a single host) with a read-only account and use <b>File &gt; Export all to Excel</b>.</li>
            <li>Keep every tab: compatibility needs vHost, vNIC and vHBA; readiness also uses dvSwitch, vSC_VMK, vDatastore and vCluster.</li>
            <li>Usage values in RVTools are one sample at export time. Export during business hours for a representative picture.</li>
            <li>VMware Cloud Director: collect it with VEAT Collector 1.8 or later (<span className="mono">--source vcd</span>, a provider account) at the
              same time as its vCenters, and import both here. VEAT matches tenant VMs to their vCenter VMs.</li>
            <li>VCF Operations 9.1 or later: collect it with VEAT Collector 1.10 or later (<span className="mono">--source vcfops</span>) and import it
              with the exports of the domains' vCenters. VEAT matches each domain to its vCenter export by name.</li>
            <li>As-built documents: collect SDDC Manager, NSX, VCF Automation, Avi, VCF Protection and Recovery and VCF Operations for logs with
              VEAT Collector 1.11 or later (one <span className="mono">--source</span> each), and the vCenters with their configuration sheets (on by
              default). The As-built page groups them into VCF instances and domains.</li>
          </ul>
        </Card>
      </div>
    </div>
  );
}
