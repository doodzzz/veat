import { useState } from "react";
import { Link } from "react-router-dom";
import { Icon } from "./icons";
import { Facts, useExpand } from "./rowkit";
import { TierGraph } from "./TierGraph";
import type { GNode, Graph } from "./TierGraph";
import { Badge, Banner, Card, Drawer, Empty, ErrorBox, Loading } from "./ui";
import { usePid, useView } from "../hooks";

export const VCF_ICONS: Record<string, string> = {
  fleet: "world", instance: "building", domain_management: "layers", domain_workload: "layers", component: "vmw-app",
  cluster: "cluster", host: "host",
};

interface FleetGraph extends Graph { counts: Record<string, number> }

export const FACT_LABELS: Record<string, string> = {
  domain_id: "Domain ID", certs_bad: "Certificates expired or expiring", passwords: "Password accounts", pw_bad: "Passwords expired or expiring",
  esx_ops: "ESX hosts (VCF Operations)", hosts_vc: "Hosts (vCenter export)", vc_export: "vCenter export", vc_export_version: "vCenter export version",
  vms_on: "VMs on", bom_version: "Target version", target_release: "Target release", component_id: "Component ID", is_primary: "Primary",
  sddc_lcm: "SDDC Lifecycle", mgmt_vcenter: "Management vCenter", runtime: "VCF Services Runtime", depot: "Software depot",
  components_behind: "Components behind the target", components_not_running: "Components not running", domains_configured: "Domains configured",
  domains_linked: "Domains with a vCenter export", hours_since_collect: "Hours since the last collection", backup_on: "Scheduled full backup",
  fleet_version: "Fleet Lifecycle version", fleet_target: "Fleet Lifecycle target", available_targets: "Upgrades offered", fleet_up: "Fleet Lifecycle up",
  fleet_address: "Fleet Lifecycle address", cert_warn_days: "Certificate warning (days)", password_warn_days: "Password warning (days)",
  cert_days: "Certificate days left", cert_expires: "Certificate expires", num_cores: "Cores", memory_mib: "Memory",
  clusters_ops: "Clusters (VCF Operations)", esx_versions_ops: "ESX versions (VCF Operations)", hosts_behind: "ESX hosts behind the target",
  hosts_attention: "ESX hosts needing attention", vcenter_version: "vCenter version", nsx: "NSX Manager", nsx_version: "NSX version",
  mgmt_sso: "Management SSO domain", cluster_names: "Clusters", esx_hosts: "ESX hosts", esx_version_list: "ESX versions", vcf_state: "State in VCF",
  sddc_manager: "SDDC Manager", sddc_uuid: "SDDC Manager UUID", vcf_version: "VCF version", integration_collection: "Integration collection",
  adapter_problems: "Adapters reporting a problem", adapters_stale: "Adapters not collecting", fleet_errors: "Fleet Lifecycle errors",
  components_attention: "Components needing attention", clusters: "Clusters (vCenter export)", fqdn: "FQDN", vcenter: "vCenter",
};

/** Columns of the derived rows that only drive the page (never shown as facts). */
export const FACT_SKIP = ["kind", "vc_source", "matched_by", "configured", "esx_versions", "detail", "ops_server", "label", "mgmt_vc_source",
  "appliances", "from_fleet_lcm", "comparable", "bom_type", "state_tone", "release_rows", "esx_hosts", "esx_versions_ops"];

function NodeDrawer({ node, pid, onClose }: { node: GNode; pid: string; onClose: () => void }) {
  const r = node.detail ?? {};
  const kind = String(r.kind ?? node.kind);
  return (
    <Drawer title={node.label} sub={node.sub} onClose={onClose}>
      <div className="stack" style={{ gap: 14 }}>
        {kind === "domain" && !r.configured && <Banner kind="warn">This domain is {String(r.state ?? "").toLowerCase()} in VCF Operations.</Banner>}
        {kind === "domain" && r.configured && r.vc_source == null && (
          <Banner>No vCenter export of {r.vcenter} in this project{r.esx_ops ? <>: the clusters and hosts shown come from VCF Operations. Import the vCenter export (VEAT Collector) for its VMs, capacity and VCF 9.1 readiness.</> : <>: import it (VEAT Collector) to see the domain's clusters and hosts.</>}</Banner>
        )}
        {kind === "domain" && Array.isArray(r.appliances) && r.appliances.length > 0 && (
          <table className="t"><thead><tr><th>Appliance</th><th>Version</th><th>Health</th></tr></thead>
            <tbody>{(r.appliances as Record<string, unknown>[]).map((a, i) => (
              <tr key={i}><td><b>{String(a.component)}</b>{a.fqdn ? <span className="muted"> · {String(a.fqdn)}</span> : null}</td>
                <td className="nowrap">{String(a.version ?? "–").match(/^\d+(\.\d+){0,3}/)?.[0] ?? "–"}{a.behind ? <> <Badge status="medium" text="behind" /></> : null}</td>
                <td>{a.health ? <Badge status={({ GREEN: "ready", YELLOW: "medium", ORANGE: "high", RED: "critical" } as Record<string, string>)[String(a.health)] ?? "na"} text={String(a.health)} /> : "–"}</td></tr>))}</tbody></table>
        )}
        {kind === "fleet" && r.fleet_errors && <Banner kind="warn">Fleet Lifecycle answered with errors: {String(r.fleet_errors)}</Banner>}
        {kind === "domain" && r.vc_source != null && (
          <p>vCenter export <b>{r.vc_export}</b>{r.matched_by === "short name" ? " (matched by its short name)" : ""}: {r.clusters} clusters, {r.hosts_vc} hosts, {r.vms} VMs.</p>
        )}
        {kind === "cluster" && r.source === "VCF Operations" && (
          <p className="muted">From the ESX hosts VCF Operations reports for domain {String(r.domain)}; no vCenter export of the domain in this project.</p>
        )}
        {kind === "cluster" && r.source !== "VCF Operations" && (
          <p><Link to={`/p/${pid}/clusters/${r.source_id}/${encodeURIComponent(String(r.cluster))}`}>Open the cluster <Icon name="external" size={12} /></Link>
            {r.verdict ? <> · VCF 9.1 readiness <Badge status={r.verdict} /></> : null}</p>
        )}
        {kind === "component" && r.behind && <Banner kind="warn">Behind the target: {r.bom_version ?? `VCF ${r.target_release}`}.</Banner>}
        {kind === "host" && r.behind && <Banner kind="warn">Behind the target: {String(r.bom_version ?? `VCF ${r.target_release}`)}.</Banner>}
        <Facts row={r} skip={FACT_SKIP} labels={FACT_LABELS} />
      </div>
    </Drawer>
  );
}

/** The VCF fleet as a tiered diagram: fleet → instances → domains → clusters → hosts (clusters and hosts from the
 * domains' vCenter exports, else from the ESX hosts VCF Operations reports), with fleet and instance components on demand. */
export function VcfTopology() {
  const pid = usePid();
  const { data, error, isLoading } = useView<FleetGraph>("vcf-operations/topology");
  const ex = useExpand(data);
  const [sel, setSel] = useState<GNode | null>(null);
  if (isLoading) return <Loading what="VCF fleet" />;
  if (error || !data) {
    return error ? <ErrorBox error={error} /> : <Empty title="No VCF Operations export in this project" />;
  }
  const c = data.counts;
  const showComponents = () => {
    const next = new Set(ex.expanded);
    for (const n of data.nodes) if ((n.kind === "fleet" || n.kind === "instance") && n.expandable) next.add(n.id);
    ex.set(next);
  };
  const showHosts = () => {
    const next = new Set(ex.expanded);
    for (const n of data.nodes) if (n.kind === "cluster" && n.expandable) next.add(n.id);
    ex.set(next);
  };
  return (
    <Card title="VCF fleet" hint={<>From VCF Operations: {c.instance ?? 0} instances, {c.domain ?? 0} domains, {c.component ?? 0} components; {c.cluster ?? 0} clusters and {c.host ?? 0} hosts from the domains' vCenter exports, else from VCF Operations. Hover or select a box to follow its chain.</>}>
      <div className="stack" style={{ gap: 10 }}>
        <div className="tg-toolbar">
          <button className="btn sm" onClick={showComponents}><Icon name="plus-circle" /> Show components</button>
          <button className="btn sm" onClick={showHosts} disabled={!c.host}><Icon name="plus-circle" /> Show hosts</button>
          <button className="btn sm" onClick={ex.none} disabled={!ex.expanded.size}><Icon name="minus-circle" /> Collapse all</button>
          <span style={{ flex: 1 }} />
          <div className="tg-legend">
            {([["k-fleet", "fleet"], ["k-instance", "VCF instance"], ["k-mgmt", "management domain"], ["k-wld", "workload domain"],
              ["k-comp", "component"], ["k-cluster", "cluster"], ["k-host", "host"]] as [string, string][]).map(([cls, text]) => <span key={cls}><i className={cls} />{text}</span>)}
          </div>
        </div>
        <TierGraph graph={data} expanded={ex.expanded} onToggle={ex.toggle} selected={sel?.id} onSelect={setSel} icons={VCF_ICONS} ariaLabel="VCF fleet topology" />
      </div>
      {sel && <NodeDrawer node={sel} pid={pid} onClose={() => setSel(null)} />}
    </Card>
  );
}
