import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { NavLink, useParams, useSearchParams } from "react-router-dom";
import { api, qs } from "../api";
import type { ColumnDef, Row } from "../api";
import { DataGrid, RowFields, renderCell } from "../components/DataGrid";
import { NeedsData } from "../components/Layout";
import { ErrorBox, Loading, PageHead } from "../components/ui";
import { useEntities, usePid } from "../hooks";
import { SOURCES, sourceOf } from "../sources";

const FACETS: Record<string, string[]> = {
  vms: ["powerstate", "os_family", "cluster", "hw_version", "tools_status", "guest_status_vcf", "vmw_component"],
  hosts: ["cluster", "cpu_status", "cpu_status_vcf", "esx_label", "model"],
  clusters: ["datacenter", "ha_enabled", "drs_enabled"],
  datastores: ["type", "is_local", "accessible"],
  snapshots: ["cluster", "powerstate"],
  disks: ["thin", "raw", "disk_mode", "cluster"],
  partitions: ["cluster"],
  multipath: ["policy", "host"],
  vnics: ["adapter", "connected", "switch", "cluster"],
  pnics: ["model", "driver", "speed_mbps", "hcl_status", "cluster"],
  hbas: ["driver", "hba_type", "hcl_status", "cluster"],
  host_gpus: ["model", "mode", "hcl_status", "cluster"],
  vm_gpus: ["gpu_type", "vgpu_profile", "model", "vmotion_supported", "cluster"],
  dvports: ["switch"],
  vswitches: ["cluster"],
  vports: ["switch", "cluster"],
  vmks: ["dhcp", "port_group", "cluster"],
  health: ["message_type"],
};

// Inventory types that findings are raised against: [name column, finding object type].
const FINDING_KEY: Record<string, [string, string]> = {
  vms: ["vm", "vm"], hosts: ["host", "host"], clusters: ["cluster", "cluster"], datastores: ["name", "datastore"], vm_gpus: ["vm", "vm"],
};

/** Row detail: every field, plus the findings raised against the object. */
function ObjectDetail({ pid, entity, row, columns }: { pid: string; entity: string; row: Row; columns: ColumnDef[] }) {
  const [nameCol, objectType] = FINDING_KEY[entity] ?? [];
  const name = nameCol ? row[nameCol] : null;
  const findings = useQuery({
    queryKey: ["grid", pid, "object-findings", entity, name],
    enabled: Boolean(name),
    queryFn: () => api.get<{ rows: Row[] }>(`/projects/${pid}/grid/findings${qs({
      limit: 50, sort: "severity_rank",
      filters: [{ col: "object", op: "eq", val: name }, { col: "object_type", op: "eq", val: objectType }],
    })}`),
  });
  return (
    <div className="stack">
      {name && (
        <div>
          <h3 style={{ marginBottom: 8 }}>Findings</h3>
          {findings.isLoading ? <Loading /> : !findings.data?.rows.length ? <div className="muted">No findings for this object.</div> : (
            <table className="t">
              <tbody>
                {findings.data.rows.map((f, i) => (
                  <tr key={i}>
                    <td style={{ paddingLeft: 0, verticalAlign: "top" }}>{renderCell(f.severity, "sev")}</td>
                    <td style={{ paddingRight: 0 }}><b style={{ fontWeight: 600 }}>{f.title}</b><div className="sub">{f.detail}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
      <div>
        <h3 style={{ marginBottom: 4 }}>Properties</h3>
        <RowFields row={row} columns={columns} />
      </div>
    </div>
  );
}

// What each data source's grids hold, under the page title.
const SOURCE_SUB: Record<string, string> = {
  vcenter: "Every object from the vCenter exports' sheets, enriched with the derived analysis columns; Configuration holds the "
    + "cluster, switch, host, vSAN and vCenter settings VEAT Collector 1.11 reads. Use Columns to show more fields.",
  vcd: "The Cloud Director exports: provider resources, tenants, networking and workloads.",
  vcfops: "The VCF Operations exports: the fleet, its instances and domains, certificates, passwords and monitoring.",
  sddcm: "The SDDC Manager exports: the VCF instance, its domains, clusters, hosts, networks and lifecycle.",
  nsx: "The NSX Manager exports: management cluster, fabric, edges, routing, networking, security and operations.",
  vcfa: "The VCF Automation exports: provider resources, regions, organizations and networking.",
  avi: "The Avi Load Balancer exports: controller cluster, clouds, Service Engines, virtual services and pools.",
  recovery: "The VCF Protection and Recovery exports: site pairs, protection groups, recovery plans and replications.",
  logs: "The VCF Operations for logs exports: cluster, integrations, forwarders and content packs.",
};

function InventoryBody() {
  const pid = usePid();
  const { entity } = useParams();
  const [params] = useSearchParams();
  const { data: all, error, isLoading } = useEntities();
  const navRef = useRef<HTMLElement>(null);
  // keep the selected grid visible in a long list (the vCenter grids with Configuration)
  useEffect(() => {
    const nav = navRef.current;
    const el = nav?.querySelector<HTMLElement>("a.active");
    if (nav && el && (el.offsetTop < nav.scrollTop || el.offsetTop + el.offsetHeight > nav.scrollTop + nav.clientHeight)) {
      nav.scrollTop = el.offsetTop - nav.clientHeight / 2;
    }
  }, [entity, all]);
  if (isLoading) return <Loading />;
  if (error || !all) return <div className="page"><ErrorBox error={error} /></div>;
  if (!all.length) return <div className="page"><ErrorBox error={new Error("No inventory in this project.")} /></div>;
  const first = all.find((e) => e.source === "vcenter") ?? all[0];
  const current = all.find((e) => e.key === entity) ?? all.find((e) => e.key === SOURCES.find((s) => s.kind === sourceOf(entity))?.first) ?? first;
  const data = all.filter((e) => e.source === current.source);
  const groups = [...new Set(data.map((e) => e.group))];
  const preset: Record<string, unknown[]> = {};
  for (const key of ["cluster", "host", "powerstate"]) {
    const v = params.get(key);
    if (v && current.columns.some((c) => c.key === key)) preset[key] = [v];
  }
  const facets = [...new Set([...(FACETS[current.key] ?? []), ...Object.keys(preset)])];
  return (
    <div className="page">
      <PageHead title={`Inventory · ${SOURCES.find((x) => x.kind === current.source)?.label ?? current.source_label}`}
        sub={SOURCE_SUB[current.source] ?? "Every object from the imported exports."} />
      <div style={{ display: "grid", gridTemplateColumns: "190px minmax(0, 1fr)", gap: 18, alignItems: "start" }}>
        <nav aria-label="Inventory types" className="card" ref={navRef}
          style={{ padding: "8px 6px", position: "sticky", top: 0, maxHeight: "calc(100vh - 96px)", overflowY: "auto" }}>
          {groups.map((g) => (
            <div key={g}>
              <h3 style={{ padding: "8px 10px 4px" }}>{g}</h3>
              {data.filter((e) => e.group === g).map((e) => (
                <NavLink key={e.key} to={`/p/${pid}/inventory/${e.key}`}
                  style={({ isActive }) => ({
                    display: "block", padding: "5px 10px", borderRadius: 6, color: "var(--ink)",
                    background: isActive ? "var(--accent-wash)" : undefined, fontWeight: isActive ? 600 : 400,
                  })}>{e.label}</NavLink>
              ))}
            </div>
          ))}
        </nav>
        <DataGrid key={current.key} pid={pid} entity={current.key} columns={current.columns} facets={facets} preset={preset}
          initialSort={{ col: current.sort, dir: "asc" }}
          title={(r) => String(r[current.columns[0].key])}
          detail={(r) => <ObjectDetail pid={pid} entity={current.key} row={r} columns={current.columns} />} />
      </div>
    </div>
  );
}

export default function Inventory() {
  return <NeedsData><InventoryBody /></NeedsData>;
}
