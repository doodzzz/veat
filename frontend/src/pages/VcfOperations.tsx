import { Fragment, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Row } from "../api";
import { Icon } from "../components/icons";
import { NeedsData } from "../components/Layout";
import { FACT_LABELS, FACT_SKIP } from "../components/VcfTopology";
import { Facts, cols } from "../components/rowkit";
import { DataTable } from "../components/Table";
import type { Col } from "../components/Table";
import { Badge, Banner, Card, Drawer, Empty, Loading, PageHead, Segmented, Tabs, Tile } from "../components/ui";
import { dateTime, int, plural } from "../format";
import { usePid, useProject, useView } from "../hooks";

interface VoOverview {
  fleets: Row[]; node_services: Row[]; instances: Row[]; domains: Row[]; components: Row[]; hosts: Row[]; adapters: Row[]; nodes: Row[]; services: Row[];
  releases: Row[]; certificates: Row[]; authorities: Row[]; passwords: Row[]; policies: Row[]; compliance: Row[];
  policy_components: Row[]; inventory: Row[]; health: Row[]; checks: Row[]; summary: Row;
}
type Tab = "overview" | "instances" | "components" | "certificates" | "passwords" | "inventory" | "findings";

const STATE_TONE: Record<string, string> = { Expired: "critical", Expiring: "medium", OK: "ready" };
const HEALTH_TONE: Record<string, string> = { GREEN: "ready", YELLOW: "medium", ORANGE: "high", RED: "critical", HEALTHY: "ready", OK: "ready", ONLINE: "ready", GREY: "na" };
/** '9.1.1.0.25714478' -> '9.1.1.0'. */
const shortVer = (v: unknown) => (String(v ?? "").match(/^\d+(\.\d+){0,3}/)?.[0] ?? String(v ?? ""));
const State = ({ v }: { v: unknown }) => (v ? <Badge status={STATE_TONE[String(v)] ?? "na"} text={String(v)} /> : <span className="muted">–</span>);
const Health = ({ v }: { v: unknown }) => (v ? <Badge status={HEALTH_TONE[String(v).toUpperCase()] ?? "medium"} text={String(v)} /> : <span className="muted">–</span>);

function FindingTable({ rows, csv }: { rows: Row[]; csv: string }) {
  const c: Col[] = [
    { key: "severity", label: "Severity", value: (r) => ["critical", "high", "medium", "low", "info"].indexOf(r.severity), csv: (r) => r.severity,
      render: (r) => <Badge status={r.severity} /> },
    { key: "title", label: "Check", render: (r) => <b>{r.title}</b> },
    { key: "instance", label: "Instance", render: (r) => r.instance ?? <span className="muted">fleet</span> },
    { key: "object", label: "Object" },
    { key: "detail", label: "Detail", className: "" },
    { key: "recommendation", label: "What to do", className: "", hidden: true },
    { key: "reference", label: "Reference", render: (r) => (r.reference ? <a href={r.reference} target="_blank" rel="noopener">Source <Icon name="external" size={12} /></a> : "–"), csv: (r) => r.reference },
    { key: "rule_id", label: "Rule", hidden: true },
  ];
  return <DataTable rows={rows} cols={c} rowKey={(r, i) => `${r.rule_id}|${r.object}|${i}`} csv={csv} search
    empty="No finding." initialSort={{ key: "severity", dir: "asc" }} />;
}

function Body() {
  const pid = usePid();
  const { data: project } = useProject();
  const { data, error } = useView<VoOverview>("vcf-operations");
  const [tab, setTab] = useState<Tab>("overview");
  const [comp, setComp] = useState<"components" | "hosts" | "nodes" | "services" | "releases">("components");
  const [invView, setInvView] = useState<"adapters" | "inventory">("adapters");
  const [certView, setCertView] = useState<"bad" | "all" | "cas">("bad");
  const [pwView, setPwView] = useState<"bad" | "all" | "policies" | "compliance">("bad");
  const [findView, setFindView] = useState<"veat" | "collector">("veat");
  const [sel, setSel] = useState<{ title: string; sub?: string; row: Row } | null>(null);
  if (error) {
    return (
      <div className="page" style={{ maxWidth: 900 }}>
        <PageHead title="VCF Operations" />
        <Empty title="No VCF Operations export in this project">
          Collect VCF Operations 9.1 or later with VEAT Collector 1.10 or later (<span className="mono">collect --source vcfops</span>, or Source ›
          VCF Operations on its web page) and import the <span className="mono">VEAT-Collector_vcfops_export_…xlsx</span> workbook under{" "}
          <Link to={`/p/${pid}/sources`}>Data sources</Link>, together with the exports of the domains' vCenters.
        </Empty>
      </div>
    );
  }
  if (!data) return <Loading what="VCF Operations" />;
  const s = data.summary;
  const f = data.fleets[0] ?? {};
  const target = project?.settings.vcf_release ?? "";
  const certBad = data.certificates.filter((r) => r.expiry_state === "Expired" || r.expiry_state === "Expiring" || r.auto_renew_failure);
  const pwBad = data.passwords.filter((r) => r.expiry_state === "Expired" || r.expiry_state === "Expiring" || String(r.status).toUpperCase() === "EXPIRED");
  const behind = data.components.filter((r) => r.behind);
  const hostsBehind = data.hosts.filter((r) => r.behind);
  const noReleases = Boolean(s.no_release_list);
  const adapterBad = data.adapters.filter((r) => r.problem || r.stale);
  const open = (title: string, row: Row, sub?: string) => setSel({ title, row, sub });

  const instCols: Col[] = [
    ...cols(`instance:Instance:b
release:VCF release
-is_primary:Primary:bool
sddc_manager:SDDC Manager
-mgmt_vcenter:Management vCenter
-sddc_lcm:SDDC Lifecycle
-sddc_group:SDDC group
-runtime:VCF Services Runtime
-depot:Software depot
domains:Domains:int`, {
      instance: { render: (r) => <button className="link" onClick={() => open(r.instance, r, "VCF instance")}><b>{r.instance}</b>{r.is_primary ? <span className="muted"> · primary</span> : null}</button> },
      domains: { render: (r) => <>{int(r.domains)} <span className="muted">· {int(r.domains_configured)} configured · {int(r.domains_linked)} with a vCenter export</span></> },
    }),
    { key: "health", label: "Health", value: (r) => r.health, render: (r) => <Health v={r.health} /> },
    { key: "status", label: "SDDC Lifecycle status", value: (r) => r.status, render: (r) => <Health v={r.status} />, hidden: !data.instances.some((r) => r.status) },
    { key: "components_behind", label: `Behind VCF ${target}`, num: true, render: (r) => (r.components_behind || r.hosts_behind
      ? <>{r.components_behind ? <Badge status="medium" text={`${r.components_behind} of ${r.components}`} /> : null}{r.hosts_behind ? <span className="muted"> · {plural(r.hosts_behind, "ESX host")}</span> : null}</>
      : <span className="muted">–</span>) },
    { key: "adapter_problems", label: "Adapters", num: true, render: (r) => (r.adapter_problems ? <Badge status="medium" text={`${r.adapter_problems} reporting a problem`} /> : <span className="muted">–</span>) },
    { key: "full_backup", label: "Full backup", render: (r) => (r.full_backup === "Off" ? <Badge status="high" text="Off" /> : r.full_backup ?? "–"), hidden: !data.instances.some((r) => r.full_backup) },
    ...cols(`-incremental_backup:Incremental backup
-backup_retention:Backup retention
-backup_storage:Backup storage
integration:VCF integration
last_collected:Last collected:date
-hours_since_collect:Hours since collection:int
-group_cert_expires:SDDC group certificate expires:date
-depot_cert_expires:Software depot certificate expires:date
-clusters:Clusters (vCenter exports):int
-hosts_vc:Hosts (vCenter exports):int
-clusters_ops:Clusters (VCF Operations):int
-esx_ops:ESX hosts (VCF Operations):int
-sddc_uuid:SDDC Manager UUID`),
  ];
  const domCols: Col[] = [
    { key: "label", label: "Domain", render: (r) => <button className="link" onClick={() => open(r.label, r, `${r.type} domain · ${r.instance}`)}><b>{r.label}</b></button> },
    ...cols(`instance:Instance
type:Type
vcenter:vCenter
vcenter_version:vCenter version
-nsx:NSX Manager
-nsx_version:NSX version
-principal_storage:Principal storage`, { vcenter_version: { className: "nowrap", render: (r) => (r.vcenter_version ? <span title={r.vcenter_version}>{shortVer(r.vcenter_version)}</span> : "–") },
      nsx_version: { className: "nowrap", render: (r) => (r.nsx_version ? <span title={r.nsx_version}>{shortVer(r.nsx_version)}</span> : "–") } }),
    { key: "esx_ops", label: "ESX hosts", num: true, render: (r) => (r.esx_ops
      ? <>{int(r.esx_ops)} <span className="muted">· {plural(r.clusters_ops, "cluster")}{r.esx_versions_ops ? ` · ${String(r.esx_versions_ops).split(", ").map(shortVer).join(", ")}` : ""}</span>{r.hosts_behind ? <> <Badge status="medium" text={`${r.hosts_behind} behind`} /></> : null}</>
      : <span className="muted">–</span>) },
    { key: "state", label: "State in VCF Operations", render: (r) => (r.state === "Configured" ? r.state : <Badge status="medium" text={r.state} />) },
    { key: "health", label: "Health", render: (r) => <Health v={r.health} /> },
    { key: "vc_export", label: "vCenter export", value: (r) => r.vc_export ?? "", render: (r) => (r.vc_source != null
      ? <>{r.vc_export} <span className="muted">· {int(r.clusters)} clusters · {int(r.hosts_vc)} hosts · {int(r.vms)} VMs</span></>
      : r.state === "Configured" ? <Badge status="low" text="not imported" /> : <span className="muted">–</span>) },
    { key: "certs_bad", label: "Certificates", value: (r) => r.certs_bad, render: (r) => <>{int(r.certificates)}{r.certs_bad ? <> · <Badge status="medium" text={`${r.certs_bad} expiring`} /></> : null}</> },
    { key: "pw_bad", label: "Passwords", value: (r) => r.pw_bad, render: (r) => <>{int(r.passwords)}{r.pw_bad ? <> · <Badge status="medium" text={`${r.pw_bad} expiring`} /></> : null}</> },
    ...cols(`-vcf_state:State in VCF
-vc_export_version:vCenter export version
-domain_id:Domain ID`),
  ];
  const compCols: Col[] = [
    { key: "component", label: "Component", render: (r) => <button className="link" onClick={() => open(r.component, r, `${r.scope} component${r.instance ? ` · ${r.instance}` : ""}`)}><b>{r.component}</b></button> },
    { key: "owner", label: "Fleet / instance", render: (r) => <>{r.owner}{r.domain ? <span className="muted"> · {r.domain}</span> : null}</> },
    { key: "version", label: "Version", className: "nowrap", render: (r) => <span title={r.version}>{shortVer(r.version)}</span> },
    { key: "bom_version", label: `VCF ${target}`, className: "nowrap", value: (r) => r.bom_version ?? r.target_release,
      render: (r) => (r.behind ? <Badge status="medium" text={`behind · ${shortVer(r.bom_version ?? r.target_release)}`} /> : r.ahead ? <Badge status="low" text="newer" />
        : r.behind === false ? <Badge status="ready" text="current" /> : <span className="muted" title="No VCF version of its own to compare">not compared</span>) },
    ...cols(`deployment:Deployment
-type:Type
-size:Size
fqdn:FQDN`, { deployment: { className: "nowrap" } }),
    { key: "health", label: "Health", render: (r) => <Health v={r.health} /> },
    { key: "status", label: "Status", render: (r) => (r.from_fleet_lcm && r.status && r.status !== "Running" ? <Badge status="high" text={r.status} /> : r.status ?? "–") },
    ...cols(`-source:Source
-nodes:Nodes:int
-vcenter:vCenter
-runtime:VCF Services Runtime
-import_status:Import status
cert_days:Certificate days left:int
-cert_expires:Certificate expires:date`),
  ];
  const certCols: Col[] = [
    { key: "expiry_state", label: "State", value: (r) => ["Expired", "Expiring", "OK"].indexOf(r.expiry_state), csv: (r) => r.expiry_state, render: (r) => <State v={r.expiry_state} /> },
    ...cols(`days:Days to expire:int
appliance:Appliance
appliance_fqdn:Appliance FQDN:b
instance:Instance
domain:Domain
-vcf_component:VCF component
-category:Category
-issued_to_cn:Issued to (CN)
issued_by:Issued by
-ca_type:CA type
expires:Expires:date
auto_renew:Auto renew
auto_renew_failure:Auto renew failure
-san_dns:SAN DNS
-status:Status
-management_level:Management level`, { instance: { className: "nowrap" }, domain: { className: "nowrap" }, expires: { className: "nowrap" } }),
  ];
  const pwCols: Col[] = [
    { key: "expiry_state", label: "State", value: (r) => ["Expired", "Expiring", "OK", "No expiry date", ""].indexOf(r.expiry_state ?? ""), csv: (r) => r.expiry_state, render: (r) => <State v={r.expiry_state} /> },
    ...cols(`days:Days to expire:int
appliance:Appliance
appliance_fqdn:Appliance FQDN:b
user:User
instance:Instance
domain:Domain
-account_type:Account type
-credential_type:Credential type
status:Status
last_changed:Last changed:date
age_days:Age (days):int
expires:Expires:date
-managed_by:Managed by
-alias:Alias`, { instance: { className: "nowrap" }, domain: { className: "nowrap" }, expires: { className: "nowrap" }, last_changed: { className: "nowrap" } }),
  ];
  const tabs: { key: Tab; label: string; count?: number }[] = [
    { key: "overview", label: "Fleet" },
    { key: "instances", label: "Instances & domains", count: data.instances.length },
    { key: "components", label: "Components & versions", count: data.components.length + data.hosts.length },
    { key: "certificates", label: "Certificates", count: data.certificates.length },
    { key: "passwords", label: "Passwords", count: data.passwords.length },
    { key: "inventory", label: "Adapters & inventory", count: data.adapters.length + data.inventory.length },
    { key: "findings", label: "Findings", count: data.checks.length },
  ];
  const facts: [string, ReactNode][] = [
    ["VCF Operations", <><b>{f.ops_server}</b> · {f.version ?? "?"} · node <Health v={f.node_status} /></>],
    ["Fleet Lifecycle", <>{f.fleet_version ?? "–"}{f.fleet_address ? <span className="muted"> · {f.fleet_address}</span> : null}{f.fleet_up === false ? <> · <Badge status="critical" text="down" /></> : f.fleet_errors ? <> · <Badge status="high" text="errors" /></> : null}</>],
    ["Adapter instances", data.adapters.length ? <>{int(data.adapters.length)}{s.adapter_problems ? <> · <Badge status="medium" text={`${s.adapter_problems} reporting a problem`} /></> : <span className="muted"> · all collecting</span>}</> : <span className="muted">–</span>],
    ["Upgrades offered", f.available_targets || <span className="muted">none</span>],
    ["Target release (project)", <>VCF {target} <Link to={`/p/${pid}/settings`} className="muted">change</Link></>],
    ["Exported", <>{dateTime(f.exported_at)} <span className="muted">· VEAT-Collector {f.collector_version ?? "?"}{f.anonymized ? " · anonymized" : ""}</span></>],
    ["Warning windows", `certificates ${f.cert_warn_days ?? 30} days · passwords ${f.password_warn_days ?? 14} days`],
    ["Account roles", f.roles || "–"],
  ];
  return (
    <div className="page">
      <PageHead title="VCF Operations" sub="The VCF fleet as VCF Operations sees it: instances and domains, deployed components and their versions, management services, certificates and passwords.">
        <Link className="btn" to={`/p/${pid}/topology?view=vcf`}><Icon name="topology" /> Fleet topology</Link>
      </PageHead>
      <div className="stack">
        <div className="grid g4">
          <Tile label="VCF instances" value={int(s.instances)} foot={`${plural(s.domains_configured, "domain")} configured of ${int(s.domains)} · ${int(s.mgmt_domains)} management`} />
          <Tile label="vCenter exports" value={`${int(s.domains_linked)} / ${int(s.domains_configured)}`} unit="domains"
            foot={s.domains_linked ? `${plural(s.clusters, "cluster")} · ${plural(s.hosts_vc, "host")}`
              : s.hosts ? `None yet · ${plural(s.clusters_ops, "cluster")} and ${plural(s.hosts, "ESX host")} from VCF Operations` : "No domain vCenter imported yet"} />
          <Tile label={`Behind VCF ${target}`} value={int(s.components_behind)} unit={`of ${int(s.components)} components`}
            foot={[s.hosts_behind ? `${plural(s.hosts_behind, "ESX host")} behind` : null,
              s.components_not_running ? `${plural(s.components_not_running, "component")} not running or red` : "No component down"].filter(Boolean).join(" · ")} />
          <Tile label="Certificates & passwords" value={int(s.certs_expired + s.pw_expired)} unit="expired"
            foot={`${plural(s.certs_expiring, "certificate")} and ${plural(s.pw_expiring, "password")} expiring`} />
        </div>
        <Tabs<Tab> tabs={tabs} value={tab} onChange={setTab} />
        {s.stale_import > 0 && (
          <Banner kind="warn">This VCF Operations export was imported by an older VEAT that did not know all of its columns (VEAT Collector 1.10.1 added
            adapter instances, appliances, ESX hosts and their health). Import it again under <Link to={`/p/${pid}/sources`}>Data sources</Link> to see them.</Banner>
        )}
        {f.fleet_errors && tab === "overview" && (
          <Banner kind="warn">Fleet Lifecycle answered with errors, so the export has no release list, SDDC Lifecycle details or backup settings;
            versions are compared with the release number. {String(f.fleet_errors)}</Banner>
        )}
        {tab === "overview" && (
          <div className="grid g2">
            <Card title="Fleet">
              <dl className="facts">{facts.map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>)}</dl>
            </Card>
            <Card title="Needs attention" hint="The most severe findings; all of them under Findings">
              {data.checks.some((c) => ["critical", "high"].includes(c.severity)) ? (
                <div className="attn-list">{data.checks.filter((c) => ["critical", "high"].includes(c.severity)).slice(0, 10).map((c, i) => (
                  <div key={i}><Badge status={c.severity} /><span>{c.detail}</span></div>))}</div>
              ) : <span className="muted">Nothing critical or high.</span>}
            </Card>
            <Card title="VCF Operations services" flush>
              <DataTable rows={data.node_services} cols={[{ key: "service", label: "Service", render: (r) => <b>{r.service}</b> },
                { key: "health", label: "Health", render: (r) => <Health v={r.health} /> }, { key: "details", label: "Details" },
                { key: "uptime_hours", label: "Uptime (h)", num: true, render: (r) => int(r.uptime_hours) }]}
                rowKey={(r) => r.service} csv="vcf-operations-services" />
            </Card>
            <Card title="Management services" hint="Fleet-level and instance-level services and the endpoint VCF Operations knows for each" flush>
              <DataTable rows={data.services} cols={cols(`service:Service:b
instance:Instance
version:Version
health:Health
cert_days:Certificate days left:int`, { instance: { className: "nowrap", render: (r) => r.instance || <span className="muted">fleet</span> },
                health: { render: (r) => (r.health ? <Health v={r.health} /> : r.status ? <Health v={r.status} /> : <span className="muted">–</span>) },
                version: { className: "nowrap", render: (r) => <span title={r.version}>{shortVer(r.version)}</span> } })} rowKey={(r, i) => `${r.service}|${i}`} csv="vcf-management-services-summary" />
            </Card>
          </div>
        )}
        {tab === "instances" && (
          <>
            <Card title="VCF instances" flush>
              <DataTable rows={data.instances} cols={instCols} rowKey={(r) => `${r.source_id}|${r.instance}`} csv="vcf-instances" />
            </Card>
            <Card title="Domains" hint="Each domain's vCenter is matched to a vCenter export in this project by name" flush>
              <DataTable rows={data.domains} cols={domCols} rowKey={(r) => `${r.source_id}|${r.domain_id}`} csv="vcf-domains" search />
            </Card>
          </>
        )}
        {tab === "components" && (
          <Card title="Deployed components" hint={noReleases ? `Versions against VCF ${target} by release number (Fleet Lifecycle gave no release list)`
            : `Versions against the bill of materials of VCF ${target} (Fleet Lifecycle's release list)`}
            actions={<Segmented value={comp} onChange={setComp} options={[{ key: "components", label: `Components (${data.components.length})` },
              ...(data.hosts.length ? [{ key: "hosts" as const, label: `ESX hosts (${data.hosts.length})` }] : []),
              { key: "nodes", label: `Nodes (${data.nodes.length})` }, { key: "services", label: `Services (${data.services.length})` },
              { key: "releases", label: "Releases" }]} />} flush>
            {comp === "components" && <>
              {behind.length > 0 && <div style={{ padding: "10px 14px 0" }}><Banner kind="warn">{plural(behind.length, "component")} run an older version than VCF {target}. Upgrade the fleet first (VCF Operations, Fleet Lifecycle and the fleet components), then each instance.</Banner></div>}
              <DataTable rows={data.components} cols={compCols} rowKey={(r, i) => `${r.source_id}|${r.component_id ?? r.component}|${r.fqdn}|${i}`} csv="vcf-components" search
                onRow={(r) => open(String(r.component), r, `${r.scope ?? ""} ${r.role === "appliance" ? "appliance" : "component"}${r.instance ? ` · ${r.instance}` : ""}`)} />
            </>}
            {comp === "hosts" && <>
              {hostsBehind.length > 0 && <div style={{ padding: "10px 14px 0" }}><Banner kind="warn">{plural(hostsBehind.length, "ESX host")} run an older version than VCF {target}; they are upgraded with their domain, after the fleet and the instance's components.</Banner></div>}
              <DataTable rows={data.hosts} cols={[
                ...cols(`fqdn:ESX host:b
instance:Instance
domain:Domain
cluster:Cluster`, { instance: { className: "nowrap" }, domain: { className: "nowrap" } }),
                { key: "version", label: "Version", className: "nowrap", render: (r) => <span title={r.version}>{shortVer(r.version)}</span> },
                { key: "bom_version", label: `VCF ${target}`, className: "nowrap", value: (r) => r.bom_version ?? r.target_release,
                  render: (r) => (r.behind ? <Badge status="medium" text={`behind · ${shortVer(r.bom_version ?? r.target_release)}`} /> : r.behind === false ? <Badge status="ready" text="current" /> : <span className="muted">–</span>) },
                { key: "status", label: "State", render: (r) => (!String(r.status ?? "connected").toLowerCase().startsWith("connected") ? <Badge status="high" text={r.status} />
                  : /inmaintenance/i.test(String(r.status ?? "")) ? <Badge status="medium" text={r.status} /> : r.status ?? "–") },
                { key: "health", label: "Health", render: (r) => <Health v={r.health} /> },
              ]} rowKey={(r, i) => `${r.fqdn}|${i}`} csv="vcf-esx-hosts" search />
            </>}
            {comp === "nodes" && <DataTable rows={data.nodes} cols={cols(`component:Component:b
node:Node
instance:Instance
node_type:Node type
fqdn:FQDN
ip:IP address
version:Version
status:Status`, { status: { render: (r) => (r.status && !["running", "healthy", "ok", "ready", "active"].includes(String(r.status).toLowerCase()) ? <Badge status="medium" text={r.status} /> : r.status) } })}
              rowKey={(r, i) => `${r.component}|${r.node}|${i}`} csv="vcf-component-nodes" search />}
            {comp === "services" && <DataTable rows={data.services} cols={cols(`service:Service:b
scope:Scope
instance:Instance
version:Version
health:Health
-collection_status:Collection status
status:Status
fqdn:FQDN
runtime:VCF Services Runtime
-cluster_type:Cluster type
-parts:Parts
registered:Registered in VCF Operations:bool
endpoint:Endpoint
cert_days:Certificate days left:int
-cert_subject:Certificate subject
-cert_expires:Certificate expires:date
-source:Source`, { health: { render: (r) => <Health v={r.health} /> }, version: { className: "nowrap", render: (r) => <span title={r.version}>{shortVer(r.version)}</span> } })}
              rowKey={(r, i) => `${r.service}|${i}`} csv="vcf-management-services" search />}
            {comp === "releases" && <DataTable rows={data.releases} cols={cols(`release:VCF release:b
component:Component
type:Type
lifecycle_by:Lifecycle by
versions:Versions`)} rowKey={(r, i) => `${r.release}|${r.type}|${i}`} csv="vcf-release-versions" search />}
          </Card>
        )}
        {tab === "certificates" && (
          <Card title="Certificates" hint="Every fleet-managed certificate, soonest expiry first"
            actions={<Segmented value={certView} onChange={setCertView} options={[{ key: "bad", label: `Expired, expiring or failing (${certBad.length})` },
              { key: "all", label: `All (${data.certificates.length})` }, { key: "cas", label: `Certificate authorities (${data.authorities.length})` }]} />} flush>
            {certView === "cas"
              ? <DataTable rows={data.authorities} cols={cols(`type:Type:b
server_url:Server URL
template:Template
auth:Authentication
common_name:Common name
organization:Organization
-country:Country
client_cn:Client certificate CN
client_expires:Client certificate expires:date`)} rowKey={(r, i) => `${r.type}|${i}`} csv="vcf-certificate-authorities" />
              : <DataTable rows={certView === "bad" ? certBad : data.certificates} cols={certCols} rowKey={(r, i) => `${r.appliance_fqdn}|${r.issued_to_cn}|${i}`}
                  csv="vcf-certificates" search onRow={(r) => open(String(r.appliance_fqdn), r, "Certificate")} />}
          </Card>
        )}
        {tab === "passwords" && (
          <Card title="Password accounts" hint="Every fleet-managed account, soonest expiry first; the passwords themselves are never collected"
            actions={<Segmented value={pwView} onChange={setPwView} options={[{ key: "bad", label: `Expired or expiring (${pwBad.length})` },
              { key: "all", label: `All (${data.passwords.length})` }, { key: "policies", label: `Policies (${data.policies.length})` },
              { key: "compliance", label: `Compliance (${data.compliance.length + data.policy_components.length})` }]} />} flush>
            {(pwView === "bad" || pwView === "all") && <DataTable rows={pwView === "bad" ? pwBad : data.passwords} cols={pwCols}
              rowKey={(r, i) => `${r.appliance_fqdn}|${r.user}|${i}`} csv="vcf-passwords" search />}
            {pwView === "policies" && <DataTable rows={data.policies} cols={cols(`policy:Policy:b
fleet_wide:Fleet-wide:bool
min_length:Minimum length:int
history:History:int
expiration_days:Expiration (days):int
warning_days:Warning (days):int
lockout_failures:Lockout after failures:int
updated:Updated:date`)} rowKey={(r) => String(r.policy_id ?? r.policy)} csv="vcf-password-policies" />}
            {pwView === "compliance" && <>
              <DataTable rows={data.compliance} cols={cols(`level:Level
component_group:Component group:b
policy:Policy
compliance:Compliance
checked:Checked:date`, { compliance: { render: (r) => <Badge status={r.compliance === "COMPLIANT" ? "ready" : "medium"} text={String(r.compliance).replace(/_/g, " ").toLowerCase()} /> } })}
                rowKey={(r, i) => `${r.component_group}|${i}`} csv="vcf-password-compliance" />
              <DataTable rows={data.policy_components} cols={cols(`component:Component
resource:Resource:b
fqdn:FQDN
compliance:Compliance
current:Current constraints
desired:Desired constraints`, { compliance: { render: (r) => <Badge status={r.compliance === "COMPLIANT" ? "ready" : "medium"} text={String(r.compliance).replace(/_/g, " ").toLowerCase()} /> } })}
                rowKey={(r, i) => `${r.resource}|${i}`} csv="vcf-password-policy-components" />
            </>}
          </Card>
        )}
        {tab === "inventory" && (
          <Card title={invView === "adapters" ? "Adapter instances" : "VCF inventory"}
            hint={invView === "adapters" ? "What VCF Operations monitors and whether each adapter collects" : "The resources of the VCF related adapters in VCF Operations; their properties are under Inventory › VCF Operations"}
            actions={<Segmented value={invView} onChange={setInvView} options={[{ key: "adapters", label: `Adapter instances (${data.adapters.length})` },
              { key: "inventory", label: `Inventory (${data.inventory.length})` }]} />} flush>
            {invView === "adapters" && <>
              {adapterBad.length > 0 && <div style={{ padding: "10px 14px 0" }}><Banner kind="warn">{plural(adapterBad.length, "adapter instance")} report a problem or stopped collecting: what they monitor is missing or stale in VCF Operations.</Banner></div>}
              <DataTable rows={data.adapters} cols={cols(`adapter_type:Adapter type
name:Name:b
target:Target
instance:Instance
-last_collected:Last collected:date
minutes:Minutes since collection:int
-resources:Resources collected:int
-metrics:Metrics collected:int
message:Message
-collector:Collector
-adapter_kind:Adapter kind`, { message: { className: "wrap", render: (r) => (r.problem ? <><Badge status="medium" text="problem" /> {r.message}</> : r.stale ? <Badge status="low" text="not collecting for a day" /> : <span className="muted">–</span>) } })}
                rowKey={(r, i) => `${r.adapter_id ?? r.name}|${i}`} csv="vcf-adapter-instances" search />
            </>}
            {invView === "inventory" && <DataTable rows={data.inventory} cols={cols(`resource_kind:Resource kind
name:Name:b
health:Health
health_score:Health score:num
state:State
collection_status:Collection status
integration:Adapter instance
-identifiers:Identifiers
-adapter_kind:Adapter kind
created:Created:date`, { health: { render: (r) => <Health v={r.health} /> } })} rowKey={(r, i) => `${r.resource_kind}|${r.name}|${i}`} csv="vcf-inventory" search />}
          </Card>
        )}
        {tab === "findings" && (
          <Card title="Findings" hint={findView === "veat" ? "VEAT's VCF Operations checks; they are also under Health findings" : "What VEAT Collector reported (vcfopsHealth)"}
            actions={<Segmented value={findView} onChange={setFindView} options={[{ key: "veat", label: `VEAT checks (${data.checks.length})` },
              { key: "collector", label: `Collector health (${data.health.length})` }]} />} flush>
            {findView === "veat" ? <FindingTable rows={data.checks} csv="vcf-operations-findings" />
              : <DataTable rows={data.health} cols={cols("kind:Kind\nname:Name:b\ninstance:Instance\nmessage:Message")} rowKey={(_, i) => `${i}`} csv="vcf-operations-collector-health" search />}
          </Card>
        )}
      </div>
      {sel && (
        <Drawer title={sel.title} sub={sel.sub} onClose={() => setSel(null)}>
          <Facts row={sel.row} skip={FACT_SKIP} labels={FACT_LABELS} />
        </Drawer>
      )}
    </div>
  );
}

export default function VcfOperations() {
  return <NeedsData><Body /></NeedsData>;
}
