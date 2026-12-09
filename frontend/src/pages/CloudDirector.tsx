import { Fragment, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import type { Row } from "../api";
import { Meter } from "../components/charts";
import { Icon } from "../components/icons";
import { NeedsData } from "../components/Layout";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { TierGraph, visibleNodes } from "../components/TierGraph";
import type { GNode, Graph } from "../components/TierGraph";
import { Badge, Banner, Card, Drawer, Empty, ErrorBox, Loading, PageHead, Segmented, Tabs, Tile } from "../components/ui";
import { cell, date, int, mib, plural } from "../format";
import { usePid, useView } from "../hooks";

// ---- shared helpers ------------------------------------------------------------------------------

/** Columns from "key:Label:fmt" lines (fmt as the grids use it, plus "b" for bold, "mono", "list"); "-" hides a column. */
function cols(spec: string, extra: Record<string, Partial<Col>> = {}): Col[] {
  return spec.split("\n").map((l) => l.trim()).filter(Boolean).map((line) => {
    const hidden = line.startsWith("-");
    const [key, label, fmt = "text"] = line.replace(/^-/, "").split(":");
    const num = ["int", "num", "mib", "mhz", "pct"].includes(fmt);
    const c: Col = {
      key, label, hidden, num,
      className: fmt === "mono" ? "mono" : fmt === "list" ? "" : undefined,
      render: (r) => {
        const v = r[key];
        if (v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length)) return <span className="muted">–</span>;
        if (fmt === "b") return <b>{String(v)}</b>;
        if (fmt === "list") return <div className="list-cell">{(Array.isArray(v) ? v : String(v).split(",")).slice(0, 6).join(", ")}</div>;
        return cell(v, fmt === "mono" ? "text" : fmt);
      },
    };
    return { ...c, ...(extra[key] ?? {}) };
  });
}

const VERDICT: Record<string, string> = { blocked: "Blocked", remediate: "Remediate first", review: "Review", ready: "Ready" };
const Verdict = ({ v }: { v: string }) => <Badge status={v} text={VERDICT[v] ?? v} />;
const HOW_TONE: Record<string, string> = { tool: "ready", partial: "review", verify: "low", rebuild: "remediate", none: "blocked" };
const How = ({ how, text }: { how: string; text: string }) => <Badge status={HOW_TONE[how] ?? "na"} text={text} />;

const KIND_ICONS: Record<string, string> = {
  provider_gateway: "network-globe", edge: "router", vdc_group: "layers", vdc: "data-cluster", net_routed: "network-switch",
  net_isolated: "lock", net_imported: "connect", net_direct: "connect", vapp: "applications", vm: "vm",
  external_connection: "network-globe", transit_gateway: "router", vpc: "cloud-network", subnet: "network-switch", namespace: "namespace",
};

const WORDS: Record<string, string> = {
  ip: "IP", ips: "IPs", nsx: "NSX", cidr: "CIDR", bgp: "BGP", nat: "NAT", snat: "SNAT", dnat: "DNAT", fw: "firewall", dns: "DNS",
  dhcp: "DHCP", vdc: "VDC", vdcs: "VDCs", pvdc: "Provider VDC", pvdcs: "Provider VDCs", lb: "LB", vm: "VM", vms: "VMs", vcpu: "vCPU",
  vcpus: "vCPUs", os: "OS", url: "URL", uuid: "UUID", moref: "MoRef", vc: "vCenter", hw: "HW", ipsec: "IPsec", tgw: "TGW", vpc: "VPC",
  vpcs: "VPCs", gib: "GiB", ghz: "GHz", mhz: "MHz", pct: "%", as: "AS", vapp: "vApp", vapps: "vApps", org: "organization", ns: "namespace",
};

/** Facts of any object row: every scalar field, in order, with a readable label. */
function Facts({ row, skip = [] }: { row: Row; skip?: string[] }) {
  const hide = new Set(["source_id", "id", "net_id", "net_ids", "detail", "vcd_server", ...skip]);
  const entries = Object.entries(row).filter(([k, v]) => !hide.has(k) && v !== null && v !== undefined && v !== ""
    && !(Array.isArray(v) && !v.length) && (typeof v !== "object" || Array.isArray(v)));
  const show = (k: string, v: unknown): ReactNode => {
    if (typeof v === "boolean") return v ? "Yes" : "No";
    if (Array.isArray(v)) return v.join(", ");
    if (/_mib$/.test(k)) return mib(v);
    if (/(created|updated|valid_from|valid_until|build_date)$/.test(k)) return date(v);
    if (typeof v === "number") return int(v);
    return String(v);
  };
  const label = (k: string) => {
    const t = k.split("_").filter((w) => w !== "mib").map((w) => WORDS[w] ?? w).join(" ");
    return t.charAt(0).toUpperCase() + t.slice(1);
  };
  return <dl className="facts">{entries.map(([k, v]) => <Fragment key={k}><dt>{label(k)}</dt><dd>{show(k, v)}</dd></Fragment>)}</dl>;
}

// ---- provider overview ------------------------------------------------------------------------------

interface CdOverview {
  sites: Row[]; cells: Row[]; vcenters: Row[]; nsx: Row[]; pvdcs: Row[]; pvdc_storage: Row[]; hosts: Row[]; datastores: Row[];
  network_pools: Row[]; provider_gateways: Row[]; ip_spaces: Row[]; edge_clusters: Row[]; compute_policies: Row[];
  global_roles: Row[]; rights_bundles: Row[]; certificates: Row[]; plugins: Row[]; settings: Row[]; health: Row[];
  orgs: Row[]; checks: Row[]; org_checks: Row[]; totals: Row;
}
type OvTab = "orgs" | "provider" | "networking" | "policies" | "platform" | "migration" | "health";

export function CheckTable({ rows, csv, showOrg }: { rows: Row[]; csv: string; showOrg?: boolean }) {
  const c: Col[] = [
    { key: "readiness", label: "Impact", value: (r) => ({ blocker: 0, remediate: 1, review: 2 } as Record<string, number>)[r.readiness] ?? 3,
      csv: (r) => r.readiness, render: (r) => <Badge status={r.readiness} /> },
    { key: "title", label: "Check", className: "", render: (r) => <b>{r.title}</b> },
    ...(showOrg ? [{ key: "org", label: "Organization", render: (r: Row) => r.org ?? <span className="muted">provider-wide</span> } as Col] : []),
    { key: "object", label: "Object", render: (r) => <>{r.object} <span className="muted">· {String(r.object_type).replace(/^vcd_/, "").replace(/_/g, " ")}</span></> },
    { key: "detail", label: "Detail", className: "" },
    { key: "recommendation", label: "What to do", className: "", hidden: true },
    { key: "reference", label: "Reference", render: (r) => (r.reference ? <a href={r.reference} target="_blank" rel="noopener">Source <Icon name="external" size={12} /></a> : "–"), csv: (r) => r.reference },
    { key: "rule_id", label: "Rule", hidden: true },
  ];
  return <DataTable rows={rows} cols={c} rowKey={(r, i) => `${r.rule_id}|${r.object}|${i}`} csv={csv} search
    empty="No migration check applies." initialSort={{ key: "readiness", dir: "asc" }} />;
}

function OverviewBody() {
  const pid = usePid();
  const { data, error } = useView<CdOverview>("cloud-director");
  const [tab, setTab] = useState<OvTab>("orgs");
  if (error) {
    return (
      <div className="page" style={{ maxWidth: 900 }}>
        <PageHead title="VMware Cloud Director" />
        <Empty title="No Cloud Director export in this project">
          Collect the Cloud Director with VEAT Collector 1.8 or later (<span className="mono">collect --source vcd</span>, or Source › Cloud Director
          on its web page) and import the <span className="mono">VEAT-Collector_vcd_export_…xlsx</span> workbook under{" "}
          <Link to={`/p/${pid}/sources`}>Data sources</Link>, together with the exports of the vCenters it manages.
        </Empty>
      </div>
    );
  }
  if (!data) return <Loading what="Cloud Director" />;
  const t = data.totals;
  const site = data.sites[0] ?? {};
  const verdicts = data.orgs.reduce<Record<string, number>>((a, o) => ({ ...a, [o.verdict]: (a[o.verdict] ?? 0) + 1 }), {});
  const orgLink = (r: Row) => `/p/${pid}/cloud-director/org/${r.source_id}/${encodeURIComponent(r.name)}`;
  const orgCols: Col[] = [
    { key: "name", label: "Organization", render: (r) => <Link to={orgLink(r)}><b>{r.name}</b></Link> },
    { key: "display_name", label: "Display name" },
    { key: "vdcs", label: "Org VDCs", num: true }, { key: "vapps", label: "vApps", num: true },
    { key: "vms", label: "VMs", num: true, render: (r) => <>{int(r.vms)} <span className="muted">· {int(r.vms_on)} on</span></> },
    { key: "edges", label: "Edge gateways", num: true },
    { key: "networks", label: "Networks", value: (r) => r.networks, render: (r) => <>{int(r.networks)}{r.isolated_nets || r.imported_nets
      ? <span className="muted"> · {[r.isolated_nets ? `${r.isolated_nets} isolated` : "", r.imported_nets ? `${r.imported_nets} imported` : ""].filter(Boolean).join(", ")}</span> : null}</> },
    { key: "idps", label: "Identity", render: (r) => (r.idps ?? []).map((x: string) => (x === "INTEGRATED" ? "local" : x.toLowerCase())).join(", ") || "–", csv: (r) => (r.idps ?? []).join("; ") },
    { key: "verdict", label: "VCF Automation migration", value: (r) => ["blocked", "remediate", "review", "ready"].indexOf(r.verdict), csv: (r) => r.verdict,
      render: (r) => <><Verdict v={r.verdict} /> <span className="muted">{[r.blockers && `${r.blockers} blocker`, r.remediations && `${r.remediations} remediate`, r.reviews && `${r.reviews} review`].filter(Boolean).join(" · ")}</span></> },
    { key: "vcpu_on", label: "vCPU on", hidden: true }, { key: "mem_on_mib", label: "Memory on MiB", hidden: true },
    { key: "pvdcs", label: "Provider VDCs", hidden: true, csv: (r) => (r.pvdcs ?? []).join("; ") },
  ];
  const tabs: { key: OvTab; label: string; count?: number }[] = [
    { key: "orgs", label: "Organizations", count: data.orgs.length },
    { key: "provider", label: "Compute & storage", count: data.pvdcs.length },
    { key: "networking", label: "Networking", count: data.provider_gateways.length },
    { key: "policies", label: "Policies & roles", count: data.compute_policies.length },
    { key: "platform", label: "Cells, certificates & plug-ins", count: data.cells.length },
    { key: "migration", label: "Migration to VCF Automation", count: data.org_checks.length },
    { key: "health", label: "Health", count: data.health.length },
  ];
  return (
    <div className="page">
      <PageHead title="VMware Cloud Director"
        sub={<>From the VEAT Collector Cloud Director export{data.sites.length > 1 ? "s" : ""}: {data.sites.map((s) => `${s.site ?? s.server} (Cloud Director ${s.version}, collected ${date(s.exported_at)})`).join("; ")}. Select an organization for its tenant topology and its VCF Automation counterpart.</>} />
      <div className="stack">
        <div className="grid gauto">
          <Tile label="Cloud Director" value={site.version ?? "–"} foot={`${plural(data.cells.length, "cell")} · API ${site.api_version ?? "?"}`} />
          <Tile label="Organizations" value={int(t.orgs)} foot={`${plural(t.vdcs, "Org VDC")} on ${plural(t.pvdcs, "Provider VDC")}`} />
          <Tile label="VMs" value={int(t.vms)} foot={`${int(t.vms_on)} powered on · ${int(t.vapps)} vApps · ${int(t.vms_matched)} matched in vCenter exports`} />
          <Tile label="Networking" value={int(t.edges)} unit="edge gateways" foot={`${plural(t.networks, "Org VDC network")} · ${plural(t.provider_gateways, "provider gateway")}`} />
          <Tile label="VCF Automation migration" value={verdicts.blocked ? `${int(verdicts.blocked)} blocked` : verdicts.remediate ? `${int(verdicts.remediate)} to remediate` : "No blocker"}
            foot={`${plural(data.orgs.length, "organization")}: ${Object.entries(verdicts).map(([k, v]) => `${v} ${VERDICT[k]?.toLowerCase() ?? k}`).join(", ")}`} />
        </div>
        {data.checks.some((c) => c.readiness === "blocker") && (
          <Banner kind="crit">
            {data.checks.filter((c) => c.readiness === "blocker").map((c) => c.detail).join(" ")}{" "}
            <button className="link" onClick={() => setTab("migration")}>Migration to VCF Automation</button>
          </Banner>
        )}
        <Tabs value={tab} onChange={setTab} tabs={tabs} />
        {tab === "orgs" && (
          <Card title="Organizations" hint="Open an organization for its tenant topology, objects and VCF Automation counterpart" flush>
            <DataTable rows={data.orgs} cols={orgCols} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-organizations" search />
          </Card>
        )}
        {tab === "provider" && (
          <>
            <Card title="vCenters" hint="Registered in Cloud Director; 'Imported as' is the vCenter export VEAT matched it to (by URL, name or instance UUID)" flush>
              <DataTable rows={data.vcenters} csv="cloud-director-vcenters" rowKey={(r) => `${r.source_id}|${r.name}`} cols={cols(`
                name:vCenter:b
                version:Version
                imported_as:Imported as
                listener_state:Listener
                cluster_health:Cluster health
                clusters:Clusters:int
                vms:VMs:int
                cpu_total_mhz:CPU:mhz
                mem_total_mib:Memory:mib
                -url:URL
                -uuid:UUID
                -nsxv_manager:NSX-V Manager`, { imported_as: { render: (r) => (r.imported_as ? r.imported_as : <span className="muted">not imported</span>) } })} />
            </Card>
            <Card title="Provider VDCs" hint="Each becomes a region in VCF Automation" flush>
              <DataTable rows={data.pvdcs} csv="cloud-director-provider-vdcs" rowKey={(r) => `${r.source_id}|${r.name}`} cols={cols(`
                name:Provider VDC:b
                vcenter:vCenter
                status:Status
                network_provider:Network
                vdcs:Org VDCs:int
                orgs:Organizations:list
                cpu_used_mhz:CPU used:mhz
                cpu_limit_mhz:CPU capacity:mhz
                mem_used_mib:Memory used:mib
                mem_limit_mib:Memory capacity:mib
                storage_used_mib:Storage used:mib
                storage_limit_mib:Storage capacity:mib
                -datastores:Datastores:int
                -k8s:Kubernetes:bool
                -gpu:GPU:bool`)} />
            </Card>
            <div className="grid g2">
              <Card title="NSX Managers" flush>
                <DataTable rows={data.nsx} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-nsx-managers" cols={cols(`
                  name:NSX Manager:b
                  deployment_type:Type
                  url:URL:mono`)} />
              </Card>
              <Card title="Provider VDC storage policies" flush>
                <DataTable rows={data.pvdc_storage} rowKey={(r) => `${r.source_id}|${r.pvdc}|${r.name}`} csv="cloud-director-pvdc-storage-policies" cols={cols(`
                  name:Storage policy:b
                  pvdc:Provider VDC
                  used_mib:Used:mib
                  total_mib:Total:mib
                  -allocated_mib:Allocated:mib
                  -iops_limiting:IOPS limiting:bool`)} />
              </Card>
            </div>
            <Card title="Datastores" flush>
              <DataTable rows={data.datastores} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-datastores" search cols={cols(`
                name:Datastore:b
                vcenter:vCenter
                type:Type
                capacity_mib:Capacity:mib
                used_mib:Used:mib
                free_pct:Free:pct
                provisioned_mib:Provisioned:mib
                pvdcs:Provider VDCs:int`, { free_pct: { render: (r) => <Meter value={100 - (r.free_pct ?? 0)} warn={85} crit={90} text={`${cell(r.free_pct, "pct")} free`} /> } })} />
            </Card>
            <Card title="Hosts" flush>
              <DataTable rows={data.hosts} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-hosts" search cols={cols(`
                name:Host:b
                vcenter:vCenter
                version:ESX
                connection_state:Connection
                maintenance:Maintenance:bool
                vms:VMs:int
                -hung:Hung:bool`)} />
            </Card>
          </>
        )}
        {tab === "networking" && (
          <>
            <Card title="Provider gateways" hint="External networks backed by a Tier-0 or VRF; each becomes an external connection in VCF Automation" flush>
              <DataTable rows={data.provider_gateways} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-provider-gateways" cols={cols(`
                name:Provider gateway:b
                backing_kind:Backing
                backing:Tier-0 / segment
                gateway_cidr:Gateway CIDR:mono
                dedicated_org:Dedicated to
                ip_spaces:IP Spaces:bool
                edges:Edge gateways:int
                orgs:Organizations:list
                -ip_ranges:IP ranges
                -used_ips:Used IPs:int
                -total_ips:Total IPs:int`)} />
            </Card>
            <Card title="IP Spaces" hint="Public and shared-services spaces become external IP blocks; private spaces become private VPC or TGW blocks" flush>
              <DataTable rows={data.ip_spaces} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-ip-spaces" cols={cols(`
                name:IP Space:b
                type:Type
                org:Organization
                internal_scopes:Internal scopes:mono
                external_scope:External scope:mono
                fip_allocated:Floating IPs allocated:int
                fip_total:Floating IPs:int
                prefixes_allocated:Prefixes allocated:int
                route_adv:Route advertisement:bool
                -ip_ranges:IP ranges:mono
                -prefixes:Prefixes:mono`)} />
            </Card>
            <div className="grid g2">
              <Card title="Edge clusters" flush>
                <DataTable rows={data.edge_clusters} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-edge-clusters" cols={cols(`
                  name:Edge cluster:b
                  nodes:Nodes:int
                  edges:Edge gateways:int
                  avg_cpu_pct:CPU:pct
                  avg_mem_pct:Memory:pct
                  -nsx_manager:NSX Manager`)} />
              </Card>
              <Card title="Network pools" flush>
                <DataTable rows={data.network_pools} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-network-pools" cols={cols(`
                  name:Network pool:b
                  type:Type
                  transport_zone:Transport zone
                  network_provider:NSX Manager`)} />
              </Card>
            </div>
          </>
        )}
        {tab === "policies" && (
          <>
            <Card title="VM policies" hint="Sizing policies become VM classes; placement policies map to zones" flush>
              <DataTable rows={data.compute_policies} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-vm-policies" search cols={cols(`
                name:Policy:b
                type:Type
                sizing_only:Sizing only:bool
                vcpus:vCPU:int
                memory_mib:Memory:mib
                cpu_reservation:CPU reservation:num
                mem_reservation:Memory reservation:num
                vgpu_profiles:vGPU profiles
                pvdc_policy:Provider VDC policy
                vdcs:Org VDCs:int`)} />
            </Card>
            <div className="grid g2">
              <Card title="Global roles" flush>
                <DataTable rows={data.global_roles} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-global-roles" cols={cols(`
                  name:Role:b
                  tenants:Published to
                  -bundle_key:Bundle key`)} />
              </Card>
              <Card title="Rights bundles" flush>
                <DataTable rows={data.rights_bundles} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-rights-bundles" cols={cols(`
                  name:Rights bundle:b
                  tenants:Published to
                  -description:Description`)} />
              </Card>
            </div>
          </>
        )}
        {tab === "platform" && (
          <>
            <div className="grid g2">
              <Card title="Cells" flush>
                <DataTable rows={data.cells} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-cells" cols={cols(`
                  name:Cell:b
                  primary_ip:Primary IP:mono
                  active:Active:bool
                  version:Version`)} />
              </Card>
              <Card title="UI plug-ins" flush>
                <DataTable rows={data.plugins} rowKey={(r) => `${r.source_id}|${r.name}`} csv="cloud-director-plugins" cols={cols(`
                  name:Plug-in:b
                  vendor:Vendor
                  version:Version
                  enabled:Enabled:bool
                  tenant_scoped:Tenants:bool`)} />
              </Card>
            </div>
            <Card title="Certificates" hint="Days left when the export was collected" flush>
              <DataTable rows={data.certificates} rowKey={(r) => `${r.source_id}|${r.alias}`} csv="cloud-director-certificates" cols={cols(`
                alias:Alias:b
                subject:Subject
                issuer:Issuer
                valid_until:Valid until:date
                days_left:Days left:int`, { days_left: { render: (r) => (r.days_left < 0 ? <Badge status="blocked" text={`expired ${-r.days_left} d ago`} />
                  : r.days_left <= 30 ? <Badge status="remediate" text={`${r.days_left} d`} /> : int(r.days_left)) } })} />
            </Card>
            <Card title="Provider settings" hint="General, LDAP and e-mail settings as Cloud Director returns them (secrets are never collected)" flush>
              <DataTable rows={data.settings} rowKey={(r, i) => `${r.source_id}|${i}`} csv="cloud-director-settings" search maxHeight={420} cols={cols(`
                area:Area
                setting:Setting:mono
                value:Value`)} />
            </Card>
          </>
        )}
        {tab === "migration" && (
          <>
            <Banner>
              VCF Automation 9.1 migrates Cloud Director in place with its Migration Tool: provider infrastructure, then each organization's
              infrastructure, then its workloads. Each organization becomes an All Apps organization. Its Org VDCs become region quotas, its
              vApps become vSphere Namespaces and its edge gateways become transit gateways. Run the Environment Assessment Tool and request
              Broadcom's migration guide before planning cut-overs.
            </Banner>
            <Card title="Organizations" hint="The worst finding decides: provider-wide blockers apply to every organization" flush>
              <DataTable rows={data.orgs} rowKey={(r) => `${r.source_id}|${r.name}`} csv="vcfa-migration-organizations" cols={[orgCols[0], orgCols[8],
                { key: "vms", label: "VMs", num: true }, { key: "vapps", label: "vApps → namespaces", num: true }, { key: "edges", label: "Edge gateways → transit gateways", num: true }]} />
            </Card>
            <Card title="Migration checks" hint={<>Every finding of the VCF Automation migration checks, also listed under <Link to={`/p/${pid}/readiness`}>VCF 9.1 readiness</Link></>} flush>
              <CheckTable rows={data.org_checks} csv="vcfa-migration-checks" showOrg />
            </Card>
          </>
        )}
        {tab === "health" && (
          <Card title="Health reported by the collector" hint={<>VEAT's own Cloud Director checks are under <Link to={`/p/${pid}/findings`}>Health findings</Link> (area Cloud Director)</>} flush>
            <DataTable rows={data.health} rowKey={(r, i) => `${r.source_id}|${i}`} csv="cloud-director-health" search cols={cols(`
              name:Object:b
              kind:Kind
              org:Organization
              message:Message`)} empty="The collector reported nothing." />
          </Card>
        )}
      </div>
    </div>
  );
}

export default function CloudDirector() {
  return <NeedsData><OverviewBody /></NeedsData>;
}

// ---- one organization ---------------------------------------------------------------------------------

interface Vcfa {
  org_type: string; organization: string; note: string; regions: Row[]; external_connections: Row[]; transit_gateways: Row[];
  vpcs: Row[]; subnets: Row[]; namespaces: Row[]; ip_blocks: Row[]; content_libraries: Row[];
  security: Row; identity: Row; mapping: Row[]; gaps: Row[]; design: Row; sources: Record<string, string | null>; topology: Graph;
}
interface CdOrg {
  source_id: number; org: Row; vdcs: Row[]; vdc_groups: Row[]; edges: Row[]; networks: Row[]; vapps: Row[]; vms: Row[];
  provider_gateways: Row[]; ip_spaces: Row[]; nat: Row[]; firewall: Row[]; dfw: Row[]; firewall_groups: Row[]; app_ports: Row[];
  ipsec: Row[]; routes: Row[]; lb_services: Row[]; lb_pools: Row[]; storage_policies: Row[]; vm_policies: Row[]; catalogs: Row[];
  templates: Row[]; media: Row[]; named_disks: Row[]; users: Row[]; groups: Row[]; roles: Row[]; settings: Row[]; health: Row[];
  checks: Row[]; verdict: string; topology: Graph; vcfa: Vcfa;
}
type OrgTab = "topology" | "vcfa" | "vdcs" | "networks" | "services" | "workloads" | "catalogs" | "identity" | "checks";

function useExpand(graph: Graph | undefined) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const toggle = (id: string) => setExpanded((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const all = (cols: number[]) => {
    if (!graph) return;
    // expand level by level so every chosen column shows
    const next = new Set(expanded);
    for (const c of [...cols].sort()) {
      const vis = visibleNodes(graph, next);
      for (const n of graph.nodes) if (n.col === c - 1 && vis.has(n.id)) next.add(n.id);
      for (const n of graph.nodes) if (n.col === c && n.parents) for (const p of n.parents) if (vis.has(p)) next.add(p);
    }
    setExpanded(next);
  };
  return { expanded, toggle, all, none: () => setExpanded(new Set()) };
}

function NodeDrawer({ node, d, pid, onClose }: { node: GNode; d: CdOrg; pid: string; onClose: () => void }) {
  const r = node.detail ?? {};
  const top: ReactNode[] = [];
  const extra: ReactNode[] = [];
  if (node.kind === "edge") {
    const rules = d.firewall.filter((x) => x.edge === r.name && x.category === "User");
    const nat = d.nat.filter((x) => x.edge === r.name);
    if (nat.length) extra.push(<div key="nat"><h3>NAT</h3><ul className="objlist">{nat.map((x, i) => <li key={i}>{x.type} {x.name}: {x.external_addresses}{x.external_port ? `:${x.external_port}` : ""} → {x.internal_addresses}{x.internal_port ? `:${x.internal_port}` : ""}</li>)}</ul></div>);
    if (rules.length) extra.push(<div key="fw"><h3>Firewall (user rules)</h3><ul className="objlist">{rules.map((x, i) => <li key={i}>{x.ord}. {x.name}: {x.action} {x.direction} {x.sources} → {x.destinations} ({x.applications}){x.ip_protocol !== "IPV4" ? ` [${x.ip_protocol}]` : ""}</li>)}</ul></div>);
    const vpn = d.ipsec.filter((x) => x.edge === r.name);
    if (vpn.length) extra.push(<div key="ipsec"><h3>IPsec VPN</h3><ul className="objlist">{vpn.map((x, i) => <li key={i}>{x.name}: {x.local_networks} ⇄ {x.remote_endpoint} ({x.remote_networks})</li>)}</ul></div>);
  }
  if (node.kind.startsWith("net_")) {
    const vms = d.vms.filter((v) => (v.net_ids ?? []).includes(r.net_id));
    if (vms.length) extra.push(<div key="vms"><h3>{plural(vms.length, "VM")}</h3><ul className="objlist">{vms.slice(0, 40).map((v) => <li key={`${v.vapp}|${v.name}`}>{v.name} · {v.vapp} · {v.primary_ip ?? "no IP"}</li>)}{vms.length > 40 && <li>+{vms.length - 40} more</li>}</ul></div>);
  }
  if (node.kind === "vapp") {
    const vms = d.vms.filter((v) => v.vdc === r.vdc && v.vapp === r.name);
    extra.push(<div key="vms"><h3>{plural(vms.length, "VM")}</h3><ul className="objlist">{vms.map((v) => <li key={v.name}>{v.name} · {v.status} · {v.vcpus} vCPU / {mib(v.memory_mib)}</li>)}</ul></div>);
  }
  if (node.kind === "vm" && r.vc_cluster && r.vc_source) {
    extra.push(<p key="vc">In vCenter: <b>{r.vc_vm}</b> on <Link to={`/p/${pid}/clusters/${r.vc_source}/${encodeURIComponent(r.vc_cluster)}`}>{r.vc_cluster}</Link>{r.cluster_readiness ? <> · VCF 9.1 readiness <Badge status={r.cluster_readiness} /></> : null}</p>);
  }
  if (node.kind === "transit_gateway" && r.firewall) {
    top.push(<Banner key="fw" kind={String(r.firewall).startsWith("skipped") ? "warn" : "info"}>Firewall migration: {r.firewall}</Banner>);
    if (r.reasons?.length || r.stateful?.length) extra.push(<p key="why">{r.model === "centralized" ? "Centralized because of: " : ""}{[...(r.reasons ?? []), ...(r.stateful ?? [])].join(", ")}</p>);
  }
  if (node.kind === "vpc" && r.note) top.push(<Banner key="note" kind="warn">{r.note}</Banner>);
  return (
    <Drawer title={node.label} sub={node.sub} onClose={onClose}>
      <div className="stack" style={{ gap: 14 }}>
        {top}
        <Facts row={r} skip={["reasons", "stateful", "firewall", "note"]} />
        {extra}
      </div>
    </Drawer>
  );
}

function GraphCard({ title, hint, graph, d, pid, legend, levels }: {
  title: string; hint: ReactNode; graph: Graph; d: CdOrg; pid: string; legend: [string, string][]; levels: { label: string; cols: number[] }[];
}) {
  const ex = useExpand(graph);
  const [sel, setSel] = useState<GNode | null>(null);
  return (
    <Card title={title} hint={hint}>
      <div className="stack" style={{ gap: 10 }}>
        <div className="tg-toolbar">
          {levels.map((l) => <button key={l.label} className="btn sm" onClick={() => ex.all(l.cols)}><Icon name="plus-circle" /> {l.label}</button>)}
          <button className="btn sm" onClick={ex.none} disabled={!ex.expanded.size}><Icon name="minus-circle" /> Collapse all</button>
          <span style={{ flex: 1 }} />
          <div className="tg-legend">{legend.map(([cls, text]) => <span key={cls}><i className={cls} />{text}</span>)}</div>
        </div>
        <TierGraph graph={graph} expanded={ex.expanded} onToggle={ex.toggle} selected={sel?.id} onSelect={setSel} icons={KIND_ICONS} ariaLabel={title} />
      </div>
      {sel && <NodeDrawer node={sel} d={d} pid={pid} onClose={() => setSel(null)} />}
    </Card>
  );
}

function VcfaTab({ d, pid }: { d: CdOrg; pid: string }) {
  const v = d.vcfa;
  const dz = v.design;
  const mapCols: Col[] = [
    { key: "vcd", label: "Cloud Director", render: (r) => <><b>{r.vcd}</b> <span className="muted">· {int(r.count)}</span></> },
    { key: "examples", label: "In this organization", className: "w-sm", render: (r) => <div className="list-cell">{r.examples || "–"}</div> },
    { key: "vcfa", label: "VCF Automation 9.1", render: (r) => <b>{r.vcfa}</b> },
    { key: "target", label: "Becomes", className: "w-sm", render: (r) => <div className="list-cell">{r.target || "–"}</div> },
    { key: "how", label: "How", value: (r) => ["tool", "partial", "verify", "rebuild", "none"].indexOf(r.how), csv: (r) => r.how_label,
      render: (r) => <How how={r.how} text={r.how_label} /> },
    { key: "note", label: "Note", className: "w-lg" },
    { key: "count", label: "Count", hidden: true },
  ];
  const subCols = cols(`
    name:Subnet:b
    from:Org VDC network
    cidr:CIDR:mono
    type:Subnet type
    vpc:VPC
    vms:VMs:int
    why:Why`, { type: { render: (r) => (r.how === "tool" ? r.type : <Badge status={HOW_TONE[r.how]} text={r.type} />) } });
  const quotaRows = v.regions.flatMap((g) => g.quotas.map((q: Row) => ({ ...q, region: g.name, pvdc: g.from })));
  return (
    <div className="stack">
      <Banner>{v.note}</Banner>
      <Card title="Suggested design" hint={<>From the organization's edge gateways, uplinks and addressing{dz.source ? <> · connectivity designs after the <a href={dz.source} target="_blank" rel="noopener">VCF 9.1 CTGW external connectivity series</a></> : null}</>}>
        <dl className="facts">
          <dt>Organization</dt><dd><b>{v.organization}</b> · {v.org_type}</dd>
          <dt>External connection</dt><dd><b>{dz.provider_gateway === "dedicated" ? "Dedicated" : dz.provider_gateway === "none" ? "None" : "Shared"}</b> — {dz.provider_text}</dd>
          <dt>Transit gateway</dt><dd><b>{dz.tgw === "centralized" ? "Centralized" : "Distributed"}</b> — {dz.tgw_text}{dz.tgw_reasons?.length ? <div className="sub">Edge services in use: {dz.tgw_reasons.join(", ")}</div> : null}</dd>
          <dt>Connectivity</dt><dd><b>{dz.connectivity === "baseline" ? "Default Outbound NAT" : dz.connectivity === "public" ? "Public subnets" : `Design ${dz.connectivity}`}</b> — {String(dz.connectivity_text).replace(/^Design [A-D] - /, "")}{dz.exits?.length ? <div className="sub">Exits today: {dz.exits.join(", ")}</div> : null}</dd>
        </dl>
      </Card>
      <GraphCard title="VCF Automation tenant" graph={v.topology} d={d} pid={pid}
        hint="External connections → transit gateways (one per edge gateway) → VPCs (one per Org VDC or VDC group) → subnets → vSphere Namespaces (one per vApp). Click a box for details."
        legend={[["k-tgw", "transit gateway"], ["k-vpc", "VPC"], ["k-subnet", "subnet"], ["k-ns", "namespace"]]}
        levels={[{ label: "Show namespaces", cols: [4] }]} />
      <Card title="Object mapping" hint="Migration Tool: carried by the tool · Partial: closest construct · Verify: exists in 9.1, confirm in the migration guide · Rebuild: recreate in VCF Automation · No equivalent" flush>
        <DataTable rows={v.mapping} cols={mapCols} rowKey={(r) => r.id} csv={`vcfa-mapping-${d.org.name}`} />
      </Card>
      {v.gaps.length > 0 && (
        <Card title="Gaps and workarounds" flush>
          <DataTable rows={v.gaps} rowKey={(r) => r.id} csv={`vcfa-gaps-${d.org.name}`} cols={cols(`
            title:Gap:b
            count:Count:int
            impact:Impact
            workaround:Workaround`, { impact: { className: "" }, workaround: { className: "" } })} />
        </Card>
      )}
      <Card title="Regions and region quotas" hint="Each Provider VDC becomes a region; each Org VDC becomes the organization's quota in it" flush>
        <DataTable rows={quotaRows} rowKey={(r) => `${r.region}|${r.from}`} csv={`vcfa-region-quotas-${d.org.name}`} cols={cols(`
          region:Region:b
          from:From Org VDC
          allocation_model:Allocation model
          cpu_limit_ghz:CPU limit GHz:num
          cpu_reserved_ghz:CPU reserved GHz:num
          mem_limit_gib:Memory limit GiB:int
          mem_reserved_gib:Memory reserved GiB:int
          storage_limit_gib:Storage limit GiB:int
          used_vcpu_on:vCPU on today:int
          namespaces:Namespaces:int
          storage_classes:Storage classes:list
          vm_classes:VM classes:list
          note:Note`, { note: { className: "" } })} />
      </Card>
      <Card title="Transit gateways" flush>
        <DataTable rows={v.transit_gateways} rowKey={(r) => r.name} csv={`vcfa-transit-gateways-${d.org.name}`} cols={cols(`
          name:Transit gateway:b
          from:From edge gateway
          model:Model
          connections:External connections:list
          services:Services:list
          firewall:Firewall migration`, { firewall: { className: "", render: (r) => (String(r.firewall).startsWith("skipped") ? <Badge status="remediate" text={r.firewall} /> : r.firewall) } })} />
      </Card>
      <Card title="VPC subnets" flush>
        <DataTable rows={v.subnets} rowKey={(r) => r.name} csv={`vcfa-subnets-${d.org.name}`} cols={subCols} search />
      </Card>
      <Card title="vSphere Namespaces" hint="One per vApp; names follow <Org VDC>-<vApp> as DNS labels" flush>
        <DataTable rows={v.namespaces} rowKey={(r) => r.name} csv={`vcfa-namespaces-${d.org.name}`} search cols={cols(`
          name:Namespace:b
          vapp:From vApp
          region_quota:Region quota (Org VDC)
          vms:VMs:int
          vcpu:vCPU:int
          memory_gib:Memory GiB:int
          subnets:Subnets:list
          vm_classes:VM classes:list
          -storage_classes:Storage classes:list`)} />
      </Card>
      <div className="grid g2">
        <Card title="IP blocks" flush>
          <DataTable rows={v.ip_blocks} rowKey={(r) => r.name} csv={`vcfa-ip-blocks-${d.org.name}`} cols={cols(`
            name:IP block:b
            kind:Kind
            from:From IP Space
            cidrs:CIDRs:mono
            quota:Default quota:int`)} empty="No IP Spaces." />
        </Card>
        <Card title="Content libraries" flush>
          <DataTable rows={v.content_libraries} rowKey={(r) => r.name} csv={`vcfa-content-libraries-${d.org.name}`} cols={cols(`
            name:Content library:b
            from:From catalog
            templates:Templates:int
            media:Media:int`)} empty="No catalogs." />
        </Card>
      </div>
      <Card title="Security and identity">
        <dl className="facts">
          <dt>Network security groups</dt><dd>{v.security.network_security_groups?.join(", ") || "–"}</dd>
          {v.security.other_groups?.length ? <><dt>Static / dynamic groups</dt><dd>{v.security.other_groups.join(", ")} <span className="muted">(not listed as supported by the firewall migration)</span></dd></> : null}
          <dt>Transit gateway firewall</dt><dd>{int(v.security.tgw_firewall_rules)} user rules{v.security.edges_firewall_skipped?.length ? `, migration skipped for ${v.security.edges_firewall_skipped.join(", ")}` : ""}</dd>
          <dt>Distributed firewall</dt><dd>{v.security.dfw_rules ? `${int(v.security.dfw_rules)} rules to recreate as vDefend policies` : "–"}</dd>
          <dt>Identity providers</dt><dd>{v.identity.providers?.map((x: string) => (x === "INTEGRATED" ? "local" : x)).join(", ") || "–"}</dd>
          {v.identity.local_users?.length ? <><dt>Local users</dt><dd>{v.identity.local_users.join(", ")}</dd></> : null}
          <dt>Groups</dt><dd>{v.identity.groups?.join(", ") || "–"}</dd>
        </dl>
        <div className="row" style={{ marginTop: 12, gap: 14, flexWrap: "wrap" }}>
          {Object.entries(v.sources).filter(([, u]) => u).map(([k, u]) => <a key={k} href={u as string} target="_blank" rel="noopener">{k.replace(/_/g, " ")} <Icon name="external" size={12} /></a>)}
        </div>
      </Card>
    </div>
  );
}

function OrgBody() {
  const pid = usePid();
  const { sourceId, name } = useParams();
  const view = `cloud-director/org?source=${sourceId}&name=${encodeURIComponent(name ?? "")}`;
  const { data: d, error } = useView<CdOrg>(view);
  const [tab, setTab] = useState<OrgTab>("topology");
  const [svc, setSvc] = useState<"edges" | "nat" | "firewall" | "dfw" | "groups" | "ipsec" | "routes" | "lb">("edges");
  const vmCols = useMemo(() => cols(`
    name:VM:b
    vdc:Org VDC
    vapp:vApp
    status:Status
    vcpus:vCPU:int
    memory_mib:Memory:mib
    disk_mib:Disk:mib
    primary_ip:IP:mono
    network:Network
    vc_cluster:Cluster (vCenter)
    cluster_readiness:VCF 9.1 readiness
    -guest_os:Guest OS
    -sizing_policy:Sizing policy
    -storage_policy:Storage policy
    -placement_policy:Placement policy
    -compliant:Policy compliant:bool
    -hw_version:HW version:int
    -host:Host
    -vc_name:Name in vCenter
    -moref:MoRef
    -vc_match:vCenter match
    -created:Created:date`, {
    cluster_readiness: { render: (r) => (r.cluster_readiness ? <Badge status={r.cluster_readiness} /> : <span className="muted">{r.vc_match === "matched" ? "–" : r.vc_match}</span>) },
    vc_cluster: { render: (r) => (r.vc_cluster ? <Link to={`/p/${pid}/clusters/${r.vc_source}/${encodeURIComponent(r.vc_cluster)}`}>{r.vc_cluster}</Link> : <span className="muted">–</span>) },
  }), [pid]);
  if (error) return <div className="page"><ErrorBox error={error} /><p><Link to={`/p/${pid}/cloud-director`}>Back to Cloud Director</Link></p></div>;
  if (!d) return <Loading what={name ?? "Organization"} />;
  const o = d.org;
  const v = d.vcfa;
  const tabs: { key: OrgTab; label: string; count?: number }[] = [
    { key: "topology", label: "Tenant topology" },
    { key: "vcfa", label: "VCF Automation", count: v.gaps.length || undefined },
    { key: "vdcs", label: "Org VDCs", count: d.vdcs.length },
    { key: "networks", label: "Networks", count: d.networks.length },
    { key: "services", label: "Edge services", count: d.edges.length },
    { key: "workloads", label: "vApps & VMs", count: d.vms.length },
    { key: "catalogs", label: "Catalogs", count: d.catalogs.length },
    { key: "identity", label: "Identity", count: d.users.length },
    { key: "checks", label: "Migration checks", count: d.checks.length },
  ];
  const svcRows: Record<string, [Row[], string]> = {
    edges: [d.edges, `name:Edge gateway:b\nowner:Owner\nowner_type:Owner type\nuplink_list:Uplinks:list\nprimary_ip:Primary IP:mono\nedge_cluster:Edge cluster\nsnat_rules:SNAT:int\ndnat_rules:DNAT:int\nfw_user_rules:Firewall rules:int\nipsec_tunnels:IPsec:int\nvirtual_services:LB services:int\nstatic_routes:Static routes:int\nbgp:BGP:bool\n-local_as:Local AS\n-dns_forwarder:DNS forwarder:bool\n-gateway_cidr:Gateway CIDR:mono`],
    nat: [d.nat, `edge:Edge gateway:b\nname:Rule\ntype:Type\nexternal_addresses:External:mono\nexternal_port:Port\ninternal_addresses:Internal:mono\ninternal_port:Internal port\napplication:Application\napplied_to:Applied to\n-priority:Priority:int\n-enabled:Enabled:bool`],
    firewall: [d.firewall, `edge:Edge gateway:b\ncategory:Category\nord:Order:int\nname:Rule\naction:Action\ndirection:Direction\nip_protocol:IP\nsources:Sources\ndestinations:Destinations\napplications:Applications\n-enabled:Enabled:bool\n-logging:Logging:bool`],
    dfw: [d.dfw, `vdc_group:VDC group:b\nord:Order:int\nname:Rule\naction:Action\nsources:Sources\ndestinations:Destinations\napplications:Applications\ncontext_profiles:Context profiles\n-ip_protocol:IP`],
    groups: [[...d.firewall_groups, ...d.app_ports.map((p) => ({ ...p, type: `Port profile (${String(p.scope).toLowerCase()})`, ip_addresses: p.ports }))],
      `name:Name:b\ntype:Type\nowner:Owner\nedge:Edge gateway\nip_addresses:Addresses / ports:mono\nmembers:Members`],
    ipsec: [d.ipsec, `edge:Edge gateway:b\nname:Tunnel\nlocal_endpoint:Local endpoint:mono\nlocal_networks:Local networks:mono\nremote_endpoint:Remote endpoint:mono\nremote_networks:Remote networks:mono\nauthentication:Authentication\nsecurity_profile:Security profile`],
    routes: [d.routes, `edge:Edge gateway:b\nname:Route\nnetwork:Network:mono\nnext_hops:Next hops:mono\nsystem_owned:System:bool`],
    lb: [[...d.lb_services.map((x) => ({ ...x, kind: "Virtual service" })), ...d.lb_pools.map((x) => ({ ...x, kind: "Pool", vip: `${x.members} members (${x.up_members} up)` }))],
      `edge:Edge gateway:b\nkind:Kind\nname:Name\nvip:Virtual IP / members:mono\nports:Ports\npool:Pool\nse_group:Service engine group\nhealth:Health`],
  };
  return (
    <div className="page">
      <PageHead title={<>{o.name} {o.display_name && o.display_name !== o.name ? <span className="muted" style={{ fontWeight: 400 }}>· {o.display_name}</span> : null}</>}
        sub={<><Link to={`/p/${pid}/cloud-director`}>Cloud Director</Link> › organization · VCF Automation migration <Verdict v={d.verdict} /></>} />
      <div className="stack">
        <div className="grid gauto">
          <Tile label="Org VDCs" value={int(o.vdcs)} foot={`${(o.pvdcs ?? []).join(", ")}${o.vdc_groups ? ` · ${plural(o.vdc_groups, "VDC group")}` : ""}`} />
          <Tile label="Workloads" value={int(o.vms)} unit="VMs" foot={`${int(o.vms_on)} on · ${plural(o.vapps, "vApp")} · ${int(o.vcpu_on)} vCPU on`} />
          <Tile label="Networks" value={int(o.networks)} foot={`${int(o.routed_nets)} routed · ${int(o.isolated_nets)} isolated · ${int(o.imported_nets)} imported`} />
          <Tile label="Edge gateways" value={int(o.edges)} foot={`${int(o.nat_rules)} NAT · ${int(o.fw_rules)} firewall · ${int(o.ipsec_tunnels)} IPsec · ${int(o.lb_services)} LB`} />
          <Tile label="VCF Automation" value={`${int(v.namespaces.length)} namespaces`} foot={`${plural(v.vpcs.length, "VPC")} · ${plural(v.transit_gateways.length, "transit gateway")} · ${plural(v.gaps.length, "gap")}`} />
        </div>
        {d.checks.filter((c) => c.readiness === "blocker").length > 0 && (
          <Banner kind="crit">{d.checks.filter((c) => c.readiness === "blocker").map((c) => c.detail).join(" ")}</Banner>
        )}
        <Tabs value={tab} onChange={setTab} tabs={tabs} />
        {tab === "topology" && (
          <GraphCard title="Tenant topology" graph={d.topology} d={d} pid={pid}
            hint="Provider gateways → edge gateways → Org VDCs and VDC groups → networks → vApps → VMs. Expand a network for its vApps and a vApp for its VMs; click a box for details."
            legend={[["k-pgw", "provider gateway"], ["k-edge", "edge gateway"], ["k-vdc", "Org VDC / VDC group"], ["k-routed", "routed"], ["k-iso", "isolated"], ["k-imp", "imported"], ["k-vapp", "vApp"]]}
            levels={[{ label: "Show vApps", cols: [4] }, { label: "Show VMs", cols: [4, 5] }]} />
        )}
        {tab === "vcfa" && <VcfaTab d={d} pid={pid} />}
        {tab === "vdcs" && (
          <>
            <Card title="Org VDCs" hint="Each becomes a region quota in VCF Automation" flush>
              <DataTable rows={d.vdcs} rowKey={(r) => r.name} csv={`org-vdcs-${o.name}`} cols={cols(`
                name:Org VDC:b
                allocation_model:Allocation model
                pvdc:Provider VDC
                enabled:Enabled:bool
                vdc_group:VDC group
                cpu_limit_mhz:CPU limit:mhz
                cpu_used_mhz:CPU used:mhz
                mem_limit_mib:Memory limit:mib
                mem_used_mib:Memory used:mib
                storage_limit_mib:Storage limit:mib
                storage_used_mib:Storage used:mib
                vm_count:VMs:int
                vapp_count:vApps:int
                edges:Edge gateways:list
                -fast_provisioning:Fast provisioning:bool
                -cpu_guaranteed_pct:CPU guaranteed:pct
                -mem_guaranteed_pct:Memory guaranteed:pct
                -network_pool:Network pool
                -default_vm_policy:Default VM policy
                -clusters:vCenter clusters:list`)} />
            </Card>
            {d.vdc_groups.length > 0 && (
              <Card title="VDC groups" flush>
                <DataTable rows={d.vdc_groups} rowKey={(r) => r.name} csv={`vdc-groups-${o.name}`} cols={cols(`
                  name:VDC group:b
                  type:Type
                  vdcs:Org VDCs
                  dfw:Distributed firewall:bool
                  local_egress:Local egress:bool
                  status:Status`)} />
              </Card>
            )}
            <div className="grid g2">
              <Card title="Storage policies" hint="Become storage classes" flush>
                <DataTable rows={d.storage_policies} rowKey={(r) => `${r.vdc}|${r.name}`} csv={`vdc-storage-policies-${o.name}`} cols={cols(`
                  vdc:Org VDC:b
                  name:Policy
                  is_default:Default:bool
                  used_mib:Used:mib
                  limit_mib:Limit:mib
                  used_pct:Used %:pct`)} />
              </Card>
              <Card title="VM policies" hint="Sizing policies become VM classes" flush>
                <DataTable rows={d.vm_policies} rowKey={(r) => `${r.vdc}|${r.policy}`} csv={`vdc-vm-policies-${o.name}`} cols={cols(`
                  vdc:Org VDC:b
                  policy:Policy
                  sizing_only:Sizing:bool
                  is_default:Default:bool`)} />
              </Card>
            </div>
          </>
        )}
        {tab === "networks" && (
          <>
            <Card title="Org VDC networks" flush>
              <DataTable rows={d.networks} rowKey={(r) => String(r.net_id)} csv={`org-vdc-networks-${o.name}`} search cols={cols(`
                name:Network:b
                kind:Kind
                owner:Owner
                connected_to:Edge gateway
                gateway_cidr:Gateway CIDR:mono
                ip_ranges:IP ranges:mono
                used_ips:Used IPs:int
                vms:VMs:int
                vapps:vApps:int
                shared:Shared:bool
                -dns:DNS:mono
                -backing_type:Backing type
                -backing:Backing
                -status:Status`, { kind: { render: (r) => (r.kind === "routed" ? "routed" : <Badge status={r.kind === "isolated" ? "na" : "review"} text={r.kind} />) } })} />
            </Card>
            <div className="grid g2">
              <Card title="Provider gateways" flush>
                <DataTable rows={d.provider_gateways} rowKey={(r) => r.name} csv={`provider-gateways-${o.name}`} cols={cols(`
                  name:Provider gateway:b
                  backing_kind:Backing
                  gateway_cidr:Gateway CIDR:mono
                  dedicated:Dedicated:bool`)} />
              </Card>
              <Card title="IP Spaces" hint="Private ones are this organization's; public and shared spaces are the provider's" flush>
                <DataTable rows={d.ip_spaces} rowKey={(r) => r.name} csv={`ip-spaces-${o.name}`} cols={cols(`
                  name:IP Space:b
                  type:Type
                  internal_scopes:Internal scopes:mono
                  route_adv:Advertised:bool`)} />
              </Card>
            </div>
          </>
        )}
        {tab === "services" && (
          <Card title="Edge services" actions={<Segmented value={svc} onChange={setSvc} label="Service" options={[
            { key: "edges", label: "Edge gateways" }, { key: "nat", label: `NAT (${d.nat.length})` }, { key: "firewall", label: `Firewall (${d.firewall.length})` },
            { key: "dfw", label: `Distributed FW (${d.dfw.length})` }, { key: "groups", label: "Groups & profiles" }, { key: "ipsec", label: `IPsec (${d.ipsec.length})` },
            { key: "routes", label: `Routes (${d.routes.length})` }, { key: "lb", label: `Load balancer (${d.lb_services.length})` }]} />} flush>
            <DataTable key={svc} rows={svcRows[svc][0]} rowKey={(_, i) => `${svc}|${i}`} csv={`${svc}-${o.name}`} search cols={cols(svcRows[svc][1])} />
          </Card>
        )}
        {tab === "workloads" && (
          <>
            <Card title="vApps" hint="Each becomes a vSphere Namespace" flush>
              <DataTable rows={d.vapps} rowKey={(r) => `${r.vdc}|${r.name}`} csv={`vapps-${o.name}`} search cols={cols(`
                name:vApp:b
                vdc:Org VDC
                status:Status
                vms:VMs:int
                vcpus:vCPU:int
                memory_mib:Memory:mib
                storage_mib:Storage:mib
                owner:Owner
                expired:Lease expired:bool
                -created:Created:date`)} />
            </Card>
            <Card title="VMs" hint="With the vCenter cluster VEAT matched (MoRef, else the name in vCenter) and that cluster's VCF 9.1 readiness" flush>
              <DataTable rows={d.vms} rowKey={(r) => `${r.vdc}|${r.vapp}|${r.name}`} csv={`vms-${o.name}`} search cols={vmCols} maxHeight={640} />
            </Card>
          </>
        )}
        {tab === "catalogs" && (
          <>
            <Card title="Catalogs" hint="Become content libraries; vApp templates become OVA items" flush>
              <DataTable rows={d.catalogs} rowKey={(r) => r.name} csv={`catalogs-${o.name}`} cols={cols(`
                name:Catalog:b
                owner:Owner
                templates:Templates:int
                media:Media:int
                published:Published:bool
                shared:Shared:bool`)} />
            </Card>
            <Card title="vApp templates and media" flush>
              <DataTable rows={[...d.templates.map((x): Row => ({ ...x, kind: "vApp template" })), ...d.media.map((x): Row => ({ ...x, kind: `Media (${x.media_type ?? "?"})` }))]}
                rowKey={(r, i) => `${r.kind}|${r.name}|${i}`} csv={`catalog-items-${o.name}`} cols={cols(`
                name:Item:b
                kind:Kind
                catalog:Catalog
                storage_policy:Storage policy
                gold_master:Gold master:bool
                size_mib:Size:mib
                created:Created:date`)} />
            </Card>
            {d.named_disks.length > 0 && (
              <Card title="Named disks" flush>
                <DataTable rows={d.named_disks} rowKey={(r) => r.name} csv={`named-disks-${o.name}`} cols={cols(`
                  name:Named disk:b
                  vdc:Org VDC
                  size_mib:Size:mib
                  storage_policy:Storage policy
                  attached_vms:Attached VMs:int
                  shareable:Shareable:bool`)} />
              </Card>
            )}
          </>
        )}
        {tab === "identity" && (
          <>
            <Card title="Users" hint="E-mail addresses and passwords are never collected" flush>
              <DataTable rows={d.users} rowKey={(r) => r.username} csv={`users-${o.name}`} search cols={cols(`
                username:User:b
                full_name:Name
                provider_type:Provider
                roles:Roles
                role_from_group:Role from group:bool
                enabled:Enabled:bool
                locked:Locked:bool`, { provider_type: { render: (r) => (r.provider_type === "INTEGRATED" ? "local" : r.provider_type) } })} />
            </Card>
            <div className="grid g2">
              <Card title="Groups" flush>
                <DataTable rows={d.groups} rowKey={(r) => r.name} csv={`groups-${o.name}`} cols={cols("name:Group:b\nrole:Role\nprovider_type:Provider")} empty="No groups." />
              </Card>
              <Card title="Roles" flush>
                <DataTable rows={d.roles} rowKey={(r) => r.name} csv={`roles-${o.name}`} cols={cols("name:Role:b\nread_only:Read only:bool\ndescription:Description")} />
              </Card>
            </div>
            <Card title="Organization settings" flush>
              <DataTable rows={d.settings} rowKey={(_, i) => String(i)} csv={`org-settings-${o.name}`} cols={cols("area:Area\nsetting:Setting:mono\nvalue:Value")} />
            </Card>
          </>
        )}
        {tab === "checks" && (
          <Card title="VCF Automation migration checks" hint="This organization's findings plus the provider-wide ones" flush>
            <CheckTable rows={d.checks} csv={`vcfa-checks-${o.name}`} />
          </Card>
        )}
        {d.health.length > 0 && tab === "checks" && (
          <Card title="Health reported by the collector" flush>
            <DataTable rows={d.health} rowKey={(_, i) => String(i)} csv={`health-${o.name}`} cols={cols("name:Object:b\nkind:Kind\nmessage:Message")} />
          </Card>
        )}
      </div>
    </div>
  );
}

export function CloudOrg() {
  return <NeedsData><OrgBody /></NeedsData>;
}
