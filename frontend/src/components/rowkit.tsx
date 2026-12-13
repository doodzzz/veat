import { Fragment, useState } from "react";
import type { ReactNode } from "react";
import type { Row } from "../api";
import type { Col } from "./Table";
import { visibleNodes } from "./TierGraph";
import type { Graph } from "./TierGraph";
import { cell, date, int, mib } from "../format";

/** Columns from "key:Label:fmt" lines (fmt as the grids use it, plus "b" for bold, "mono", "list"); "-" hides a column. */
export function cols(spec: string, extra: Record<string, Partial<Col>> = {}): Col[] {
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

export const WORDS: Record<string, string> = {
  ip: "IP", ips: "IPs", nsx: "NSX", cidr: "CIDR", bgp: "BGP", nat: "NAT", snat: "SNAT", dnat: "DNAT", fw: "firewall", dns: "DNS",
  dhcp: "DHCP", vdc: "VDC", vdcs: "VDCs", pvdc: "Provider VDC", pvdcs: "Provider VDCs", lb: "LB", vm: "VM", vms: "VMs", vcpu: "vCPU",
  vcpus: "vCPUs", os: "OS", url: "URL", uuid: "UUID", moref: "MoRef", vc: "vCenter", hw: "HW", ipsec: "IPsec", tgw: "TGW", vpc: "VPC",
  vpcs: "VPCs", vcenter: "vCenter", esx: "ESX", fqdn: "FQDN", sddc: "SDDC", lcm: "Lifecycle", cert: "certificate", certs: "certificates",
  bom: "BOM", ca: "CA", gib: "GiB", ghz: "GHz", mhz: "MHz", pct: "%", as: "AS", vapp: "vApp", vapps: "vApps", org: "organization", ns: "namespace",
};

/** Facts of any object row: every scalar field, in order, with a readable label. */
export function Facts({ row, skip = [], labels = {} }: { row: Row; skip?: string[]; labels?: Record<string, string> }) {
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
    if (labels[k]) return labels[k];
    const t = k.split("_").filter((w) => w !== "mib").map((w) => WORDS[w] ?? w).join(" ");
    return t.charAt(0).toUpperCase() + t.slice(1);
  };
  return <dl className="facts">{entries.map(([k, v]) => <Fragment key={k}><dt>{label(k)}</dt><dd>{show(k, v)}</dd></Fragment>)}</dl>;
}

export function useExpand(graph: Graph | undefined) {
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
  return { expanded, toggle, all, none: () => setExpanded(new Set()), set: setExpanded };
}

