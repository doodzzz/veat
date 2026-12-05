import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api";
import type { Row } from "../api";
import { Icon } from "../components/icons";
import { Badge, Banner, Card, ErrorBox, Loading, PageHead, Segmented } from "../components/ui";
import { int } from "../format";

export default function System() {
  const qc = useQueryClient();
  const { data, error, isLoading } = useQuery({ queryKey: ["system"], queryFn: () => api.get<Row>("/system/info") });
  const [mode, setMode] = useState<"online" | "offline">("offline");
  const [url, setUrl] = useState("");
  const [msg, setMsg] = useState<{ kind: "info" | "crit"; text: string } | null>(null);
  const [pw, setPw] = useState({ current: "", next: "", repeat: "" });
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (data) {
      setMode(data.mode);
      setUrl(data.refdata_url);
    }
  }, [data]);
  if (isLoading) return <Loading />;
  if (error || !data) return <div className="page"><ErrorBox error={error} /></div>;
  const ref = data.refdata;

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setMsg(null);
    try {
      await fn();
      setMsg({ kind: "info", text: ok });
      await qc.invalidateQueries();
    } catch (err) {
      setMsg({ kind: "crit", text: err instanceof Error ? err.message : "Failed." });
    }
  };
  const saveSettings = () => run(() => api.put("/system/settings", { mode, refdata_url: url }), "Settings saved.");
  const upload = (f: File) => {
    const body = new FormData();
    body.append("file", f);
    return run(() => api.post("/system/refdata", body), "Reference pack imported. Projects are re-analysed the next time they are opened.");
  };
  const changePassword = (e: FormEvent) => {
    e.preventDefault();
    if (pw.next !== pw.repeat) return setMsg({ kind: "crit", text: "The new passwords do not match." });
    void run(async () => {
      await api.post("/auth/password", { current: pw.current, new: pw.next });
      setPw({ current: "", next: "", repeat: "" });
    }, "Password changed. Other sessions were signed out.");
  };

  return (
    <div className="page" style={{ maxWidth: 1100 }}>
      <PageHead title="System" sub="Appliance mode, reference data and administrator access." />
      <div className="stack">
        {msg && <Banner kind={msg.kind}>{msg.text}</Banner>}
        <Card title="Appliance">
          <div className="kv">
            <div>VEAT version</div><div>{data.version}</div>
            <div>Runtime</div><div>Python {data.python} · DuckDB {data.duckdb}</div>
            <div>Platform</div><div>{data.platform}</div>
            <div>Data directory</div><div className="mono">{data.data_dir}</div>
            <div>Free disk space</div><div>{data.disk_free_gb} GB of {data.disk_total_gb} GB</div>
            <div>Projects</div><div>{int(data.projects)}</div>
            <div>Upload limit</div><div>{int(data.max_upload_mb)} MB per file</div>
          </div>
        </Card>

        <Card title="Operating mode" hint="Offline is the default: the appliance never opens outbound connections.">
          <div className="stack" style={{ gap: 12 }}>
            <Segmented label="Mode" value={mode} onChange={setMode} options={[{ key: "offline", label: "Offline (air-gapped)" }, { key: "online", label: "Online" }]} />
            <label className="field"><span>Reference data URL (online mode)</span>
              <input className="input" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://your-server.example/veat/refpack.json" disabled={mode === "offline"} />
              <span className="help">An HTTPS location you control that serves a VEAT reference pack (JSON). VEAT does not ship with a vendor feed.</span></label>
            <div><button className="btn primary" onClick={() => void saveSettings()}>Save mode</button></div>
          </div>
        </Card>

        <Card title="Reference data pack" hint="CPU, device, guest OS, build and lifecycle knowledge used by the compatibility and VCF 9.1 checks">
          <div className="kv" style={{ marginBottom: 14 }}>
            <div>Active version</div><div>{ref.version} <Badge status={ref.origin === "bundled" ? "info" : "verified"} text={ref.origin} /></div>
            <div>Released</div><div>{ref.released ?? "–"}</div>
            <div>Bundled with this build</div><div>{data.bundled_refdata}</div>
            <div>Checksum</div><div className="mono">{ref.sha256}</div>
            <div>Contents</div><div>{int(ref.counts.cpu)} CPU families · {int(ref.counts.drivers)} device rules · {int(ref.counts.guest_os)} guest OS rules · {int(ref.counts.esx_builds)} ESXi builds</div>
            <div>vSphere releases</div><div>{ref.versions.join(", ")}</div>
            <div>Notes</div><div className="sub">{ref.notes}</div>
          </div>
          <div className="row">
            <input ref={file} type="file" accept=".json" hidden onChange={(e) => { if (e.target.files?.[0]) void upload(e.target.files[0]); e.target.value = ""; }} />
            <button className="btn" onClick={() => file.current?.click()}><Icon name="upload" /> Import pack (offline)</button>
            <button className="btn" disabled={mode !== "online" || !url || data.mode !== "online"}
              onClick={() => void run(() => api.post("/system/refdata/refresh"), "Reference pack refreshed from the configured URL.")}>
              <Icon name="refresh" /> Refresh from URL
            </button>
            <a className="btn" href="/api/system/refdata/pack"><Icon name="download" /> Download active pack</a>
            {ref.origin !== "bundled" && (
              <button className="btn ghost" onClick={() => void run(() => api.del("/system/refdata"), "Reverted to the bundled reference pack.")}>Revert to bundled</button>
            )}
          </div>
          <p className="muted" style={{ marginTop: 12, fontSize: 12.5 }}>
            To update an air-gapped appliance: download the active pack, edit or replace it on a connected machine, then import it here. The pack is plain JSON; every
            entry carries its source and a verified/indicative flag.
          </p>
        </Card>

        <Card title="Administrator password">
          <form className="grid g3" style={{ gap: 12, alignItems: "end" }} onSubmit={changePassword}>
            <label className="field"><span>Current password</span><input className="input" type="password" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></label>
            <label className="field"><span>New password</span><input className="input" type="password" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></label>
            <label className="field"><span>Repeat new password</span><input className="input" type="password" autoComplete="new-password" value={pw.repeat} onChange={(e) => setPw({ ...pw, repeat: e.target.value })} /></label>
            <div><button className="btn" disabled={!pw.current || !pw.next}><Icon name="key" /> Change password</button></div>
          </form>
        </Card>
      </div>
    </div>
  );
}
