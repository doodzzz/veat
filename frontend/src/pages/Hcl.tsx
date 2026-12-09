import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { api } from "../api";
import type { Row } from "../api";
import { Icon } from "../components/icons";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, ErrorBox, Loading, Modal, PageHead, Spinner, Tabs, useDebounced } from "../components/ui";
import { dateTime, int } from "../format";

type Cat = "server" | "cpu" | "io" | "gpu" | "ssd" | "memtier";

interface CatInfo {
  category: Cat;
  title: string;
  bcg_url: string;
  columns: string[];
  loaded: boolean;
  file_name?: string;
  uploaded_at?: number;
  count?: number;
  releases?: string[];
  sha256?: string;
}

const HINT: Record<Cat, string> = {
  server: "Servers are matched by vendor, model and CPU series (RVTools vHost Vendor / Model / CPU Model).",
  cpu: "Host CPUs are mapped to a CPU series from their model number (for example Gold 6338 → Gold 6300/5300).",
  io: "HBAs are matched by model (vHBA Model); NICs by model and vendor (VEAT Collector 1.6+ vNIC). A list that adds VID, DID, SVID and SSID columns is matched by PCI IDs first.",
  gpu: "Host GPUs are matched by PCI device ID, then by model name (VEAT Collector 1.6+ vHostGPU); VM vGPU and VM class profiles by the GPU they name.",
  ssd: "Host flash devices are matched by model (VEAT Collector 1.7+ vHostDisk). It also tells a drive that is on the vSAN SSD list but not on the Memory Tiering list apart from one the guide does not know.",
  memtier: "NVMe devices are matched by model for the Memory tiering assessment (VEAT Collector 1.7+ vHostDisk; RVTools exports list only the NVMe adapters, matched more strictly). Listed devices meet Broadcom's class for the NVMe tier.",
};

const list = (v: unknown) => (Array.isArray(v) ? v.join(", ") : String(v ?? ""));

const COLS: Record<Cat, Col[]> = {
  server: [
    { key: "partner", label: "Partner" }, { key: "model", label: "Model", className: "nowrap", render: (r) => <b>{r.model}</b> },
    { key: "cpu_series", label: "CPU series", className: "wrap" },
    { key: "releases", label: "Supported releases", value: (r) => list(r.releases) },
    { key: "vcf_note", label: "VCF supported, confirm with vendor", className: "wrap sub" },
    { key: "gpu_model", label: "GPU", value: (r) => list(r.gpu_model), className: "wrap sub" },
  ],
  cpu: [
    { key: "series", label: "CPU series", render: (r) => <b>{r.series}</b> }, { key: "cores_threads", label: "Cores / threads" },
    { key: "cpuid_info", label: "CPUID info" }, { key: "cpuids", label: "CPUIDs", value: (r) => list(r.cpuids), className: "mono" },
    { key: "releases", label: "Supported releases", value: (r) => list(r.releases) },
  ],
  io: [
    { key: "brand", label: "Brand" }, { key: "model", label: "Model", render: (r) => <b>{r.model}</b> },
    { key: "device_type", label: "Device type", value: (r) => list(r.device_type) },
    { key: "ids", label: "PCI IDs", value: (r) => list(r.ids), hidden: true },
    { key: "releases", label: "Supported releases", value: (r) => list(r.releases) },
    { key: "restricted", label: "Restricted", value: (r) => (r.restricted ? "Restricted" : ""), render: (r) => (r.restricted ? <Badge status="review" text="Restricted" /> : null) },
  ],
  gpu: [
    { key: "model", label: "GPU model", render: (r) => <b>{r.model}</b> }, { key: "partner", label: "Partner" },
    { key: "device_id", label: "Device ID", className: "mono" },
    { key: "releases", label: "Supported releases", value: (r) => list(r.releases) },
  ],
  ssd: [
    { key: "partner", label: "Partner" }, { key: "model", label: "Model", render: (r) => <b>{r.model}</b> },
    { key: "tiers", label: "Tier", value: (r) => list(r.tiers), className: "wrap sub" },
    { key: "releases", label: "Supported releases", value: (r) => list(r.releases) },
  ],
  memtier: [
    { key: "partner", label: "Partner" }, { key: "model", label: "Model", render: (r) => <b>{r.model}</b> },
    { key: "releases", label: "Supported releases", value: (r) => list(r.releases) },
  ],
};

function Browse({ cat }: { cat: CatInfo }) {
  const [q, setQ] = useState("");
  const [release, setRelease] = useState("");
  const dq = useDebounced(q, 300);
  const { data, isFetching } = useQuery({
    queryKey: ["hcl-rows", cat.category, cat.sha256, dq, release],
    queryFn: () => api.get<{ total: number; count: number; rows: Row[] }>(
      `/hcl/${cat.category}/rows?limit=500&q=${encodeURIComponent(dq)}&release=${encodeURIComponent(release)}`),
    placeholderData: keepPreviousData,
  });
  return (
    <Card flush title={`${cat.title} · uploaded list`}
      hint={data ? `${int(data.total)} of ${int(data.count)} entries${data.total > data.rows.length ? `, first ${int(data.rows.length)} shown: refine the search` : ""}` : undefined}>
      <DataTable rows={data?.rows ?? []} cols={COLS[cat.category]} rowKey={(_r, i) => `${i}`} csv={`hcl-${cat.category}`}
        maxHeight="calc(100vh - 380px)" empty={data ? "No entry matches." : <Spinner />}
        toolbar={
          <div className="row" style={{ gap: 8 }}>
            <input className="input sm" style={{ width: 280 }} placeholder="Search every column…" value={q} onChange={(e) => setQ(e.target.value)}
              aria-label="Search the uploaded list" />
            <select className="input sm" value={release} onChange={(e) => setRelease(e.target.value)} aria-label="Release">
              <option value="">All releases</option>
              {(cat.releases ?? []).map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
            {isFetching && <Spinner />}
          </div>
        } />
    </Card>
  );
}

function CategoryCard({ c, onUpload, onRemove, busy }: { c: CatInfo; onUpload: (f: File) => void; onRemove: () => void; busy: boolean }) {
  const file = useRef<HTMLInputElement>(null);
  return (
    <Card title={c.title} actions={c.loaded ? <Badge status="ready" text="Loaded" /> : <Badge status="na" text="Not loaded" />}>
      <div className="stack" style={{ gap: 10 }}>
        {c.loaded ? (
          <dl className="facts">
            <dt>Entries</dt><dd>{int(c.count)}</dd>
            <dt>Releases</dt><dd>{(c.releases ?? []).join(", ") || "–"}</dd>
            <dt>File</dt><dd className="clip" title={c.file_name}>{c.file_name || "–"}</dd>
            <dt>Uploaded</dt><dd>{dateTime(c.uploaded_at)}</dd>
          </dl>
        ) : (
          <p className="muted" style={{ margin: 0 }}>Not uploaded: VEAT uses its built-in reference rules for this category.</p>
        )}
        <div className="help">{HINT[c.category]}</div>
        <div className="row" style={{ gap: 8 }}>
          <input ref={file} type="file" accept=".csv,text/csv" hidden
            onChange={(e) => { if (e.target.files?.[0]) onUpload(e.target.files[0]); e.target.value = ""; }} />
          <button className="btn primary" disabled={busy} onClick={() => file.current?.click()}>
            <Icon name="upload" /> {c.loaded ? "Replace CSV" : "Upload CSV"}
          </button>
          {c.loaded && <button className="btn ghost" disabled={busy} onClick={onRemove}><Icon name="trash" /> Remove</button>}
          <a className="btn ghost" href={c.bcg_url} target="_blank" rel="noreferrer"><Icon name="external" /> Open in the guide</a>
          {busy && <Spinner />}
        </div>
      </div>
    </Card>
  );
}

export default function Hcl() {
  const qc = useQueryClient();
  const { data, error, isLoading } = useQuery({ queryKey: ["hcl"], queryFn: () => api.get<{ categories: CatInfo[]; stamp: string }>("/hcl") });
  const [msg, setMsg] = useState<{ kind: "info" | "crit"; text: string } | null>(null);
  const [busy, setBusy] = useState<Cat | null>(null);
  const [confirm, setConfirm] = useState<CatInfo | null>(null);
  const [tab, setTab] = useState<Cat | null>(null);
  if (isLoading) return <Loading />;
  if (error || !data) return <div className="page"><ErrorBox error={error} /></div>;
  const loaded = data.categories.filter((c) => c.loaded);
  const shown = loaded.find((c) => c.category === tab) ?? loaded[0];

  const run = async (cat: Cat, fn: () => Promise<unknown>, ok: string) => {
    setMsg(null);
    setBusy(cat);
    try {
      await fn();
      setMsg({ kind: "info", text: ok });
      await qc.invalidateQueries();
    } catch (err) {
      setMsg({ kind: "crit", text: err instanceof Error ? err.message : "Failed." });
    } finally {
      setBusy(null);
    }
  };
  const upload = (c: CatInfo, f: File) => {
    const body = new FormData();
    body.append("file", f);
    void run(c.category, async () => {
      const r = await api.post<CatInfo>(`/hcl/${c.category}`, body);
      setTab(c.category);
      return r;
    }, `${c.title}: ${f.name} loaded. Projects are re-analysed with it the next time they are opened.`);
  };

  return (
    <div className="page">
      <PageHead title="Update HCL"
        sub="Offline update of the Broadcom Compatibility Guide data VEAT checks every project against: one CSV per category, exactly as the guide's Export to CSV writes it." />
      <div className="stack">
        {msg && <Banner kind={msg.kind}>{msg.text}</Banner>}
        <Banner>
          In the <a href="https://compatibilityguide.broadcom.com/" target="_blank" rel="noreferrer">Broadcom Compatibility Guide</a>, open the
          category, select the releases you assess under <b>Product Release Version</b> (for example ESXi 9.1 and 9.0; include older releases to
          tell "not listed for 9.1" from "not in the list"), click <b>Export to CSV</b> and upload the file here unchanged. An upload replaces that
          category for every project. Where a list has an entry for a host's server, CPU, adapter, GPU or disk, it decides that item's status;
          anything a list does not cover is reported as <b>No HCL Match</b>.
        </Banner>
        <div className="grid g2">
          {data.categories.map((c) => (
            <CategoryCard key={c.category} c={c} busy={busy === c.category} onUpload={(f) => upload(c, f)} onRemove={() => setConfirm(c)} />
          ))}
        </div>
        {shown && (
          <div>
            <Tabs value={shown.category} onChange={(k) => setTab(k)}
              tabs={loaded.map((c) => ({ key: c.category, label: c.title, count: c.count }))} />
            <Browse key={shown.category} cat={shown} />
          </div>
        )}
      </div>
      {confirm && (
        <Modal title={`Remove the ${confirm.title} list?`} onClose={() => setConfirm(null)}>
          <p>
            Every project goes back to VEAT's built-in reference rules for this category the next time it is opened. You can
            upload the CSV again at any time.
          </p>
          <div className="row" style={{ justifyContent: "flex-end", gap: 8 }}>
            <button className="btn ghost" onClick={() => setConfirm(null)}>Cancel</button>
            <button className="btn danger" onClick={() => { const c = confirm; setConfirm(null); void run(c.category, () => api.del(`/hcl/${c.category}`), `${c.title} list removed.`); }}>
              Remove
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}
