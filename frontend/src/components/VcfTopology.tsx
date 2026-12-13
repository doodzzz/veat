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
};

function NodeDrawer({ node, pid, onClose }: { node: GNode; pid: string; onClose: () => void }) {
  const r = node.detail ?? {};
  const kind = String(r.kind ?? node.kind);
  return (
    <Drawer title={node.label} sub={node.sub} onClose={onClose}>
      <div className="stack" style={{ gap: 14 }}>
        {kind === "domain" && !r.configured && <Banner kind="warn">This domain is {String(r.state ?? "").toLowerCase()} in VCF Operations.</Banner>}
        {kind === "domain" && r.configured && r.vc_source == null && (
          <Banner>No vCenter export of {r.vcenter} in this project: import it (VEAT Collector) to see the domain's clusters and hosts.</Banner>
        )}
        {kind === "domain" && r.vc_source != null && (
          <p>vCenter export <b>{r.vc_export}</b>{r.matched_by === "short name" ? " (matched by its short name)" : ""}: {r.clusters} clusters, {r.hosts_vc} hosts, {r.vms} VMs.</p>
        )}
        {kind === "cluster" && (
          <p><Link to={`/p/${pid}/clusters/${r.source_id}/${encodeURIComponent(String(r.cluster))}`}>Open the cluster <Icon name="external" size={12} /></Link>
            {r.verdict ? <> · VCF 9.1 readiness <Badge status={r.verdict} /></> : null}</p>
        )}
        {kind === "component" && r.behind && <Banner kind="warn">Behind the target: {r.bom_version ?? `VCF ${r.target_release}`}.</Banner>}
        <Facts row={r} skip={["kind", "vc_source", "matched_by", "configured", "esx_versions", "detail", "ops_server", "label", "mgmt_vc_source"]} labels={FACT_LABELS} />
      </div>
    </Drawer>
  );
}

/** The VCF fleet as a tiered diagram: fleet → instances → domains → clusters → hosts (clusters and hosts from the
 * domains' vCenter exports), with fleet and instance components on demand. */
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
    <Card title="VCF fleet" hint={<>From VCF Operations: {c.instance ?? 0} instances, {c.domain ?? 0} domains, {c.component ?? 0} components; clusters and hosts from the domains' vCenter exports ({c.cluster ?? 0} clusters, {c.host ?? 0} hosts). Hover or select a box to follow its chain.</>}>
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
