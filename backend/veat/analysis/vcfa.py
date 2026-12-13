"""The VCF Automation 9.1 counterpart of a Cloud Director organization.

The object mapping follows what the VCF Automation Migration Tool documents (organization -> organization, Provider
VDC -> region, Org VDC -> region quota, vApp -> vSphere Namespace, VM -> VM Service VM, edge gateway -> transit
gateway, edge firewall -> transit gateway firewall policy, IP sets -> network security groups, the Org VDC's network
boundary -> an NSX VPC). Everything else is matched to the closest 9.1 construct and marked partial, rebuild, verify
or none, with the texts of the reference pack (``vcf.vcfa_migration``).

The suggested network design looks at the tenant's edge services: IPsec or BGP need a centralized transit gateway;
NAT, gateway firewall rules, load balancing or static routes are stateful services that sit naturally on one; with
none of these a distributed transit gateway is possible. The external connectivity suggestion keeps today's address
behaviour: Default Outbound NAT on one exit, public subnets, private subnets advertised to the enterprise, or one
external connection per exit.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any

from . import refdata

CONNECTIVITY = {"baseline": "Default Outbound NAT", "public": "Public subnets", "advertised": "Advertised private subnets",
                "multi_exit": "One connection per exit"}

HOW = {"tool": "Migration Tool", "partial": "Partial", "rebuild": "Rebuild", "verify": "Verify", "none": "No equivalent"}


def slug(text: str, limit: int = 63) -> str:
    """A DNS-1123 label (what namespace, VPC and transit gateway names must be)."""
    s = re.sub(r"[^a-z0-9-]+", "-", (text or "").lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    return (s[:limit].rstrip("-")) or "unnamed"


def _net(cidr: str | None) -> ipaddress.IPv4Network | ipaddress.IPv6Network | None:
    try:
        return ipaddress.ip_network((cidr or "").strip(), strict=False)
    except ValueError:
        return None


def _nets(text: str | None) -> list:
    return [n for n in (_net(x) for x in (text or "").split(",")) if n is not None]


def _within(net, scopes: list) -> bool:
    return net is not None and any(net.version == s.version and net.subnet_of(s) for s in scopes)


def _first_cidr(n: dict[str, Any]):
    nets = _nets(n.get("gateway_cidr"))
    return nets[0] if nets else None


def target(d: dict[str, Any], s: dict[str, Any] | None = None) -> dict[str, Any]:
    pack = refdata.vcfa_migration()
    mp, gp, dz = pack["mapping"], pack["gaps"], pack["design"]
    org = d["org"]
    name = org["name"]
    edges, nets, vdcs, groups = d["edges"], d["networks"], d["vdcs"], d["vdc_groups"]
    vm_by_vapp: dict[tuple, list] = {}
    for vm in d["vms"]:
        vm_by_vapp.setdefault((vm["vdc"], vm["vapp"]), []).append(vm)
    group_of = {v["name"]: v.get("vdc_group") for v in vdcs}
    pvdc_of = {v["name"]: v.get("pvdc") for v in vdcs}
    edge_by = {e["name"]: e for e in edges}

    # ------------------------------------------------------------- IP blocks
    ip_blocks = []
    public_scopes, adv_scopes = [], []
    for sp in d["ip_spaces"]:
        typ = (sp.get("type") or "").upper()
        scopes = _nets(sp.get("internal_scopes"))
        if typ == "PRIVATE":
            kind = "Private TGW IP block" if sp.get("route_adv") else "Private VPC IP block"
            if sp.get("route_adv"):
                adv_scopes += scopes
        else:
            kind = "External IP block"
            if typ == "PUBLIC":
                public_scopes += scopes
        ip_blocks.append({"name": slug(sp["name"]), "from": sp["name"], "kind": kind, "type": typ,
                          "cidrs": sp.get("internal_scopes"), "quota": sp.get("default_fip_quota"),
                          "note": "advertised" if sp.get("route_adv") else ""})

    # ------------------------------------------------------------- external connections
    ext = []
    for p in d["provider_gateways"]:
        ded = bool(p.get("dedicated")) and p.get("dedicated_org") == name
        ext.append({"name": slug(p["name"]), "from": p["name"], "backing": p.get("backing_kind"), "backing_name": p.get("backing"),
                    "dedicated": ded, "kind": "centralized"})

    # ------------------------------------------------------------- transit gateways
    tgws = []
    org_reasons: list[str] = []
    for e in edges:
        reasons = []
        if e.get("ipsec_tunnels"):
            reasons.append(f"IPsec VPN ({e['ipsec_tunnels']} tunnel{'s' if e['ipsec_tunnels'] > 1 else ''})")
        if e.get("bgp"):
            reasons.append(f"BGP (AS {e.get('local_as') or '?'}, {e.get('bgp_neighbors') or 0} neighbors)")
        stateful = []
        if e.get("snat_rules") or e.get("dnat_rules"):
            n_nat = (e.get("snat_rules") or 0) + (e.get("dnat_rules") or 0)
            stateful.append(f"NAT ({n_nat} rule{'' if n_nat == 1 else 's'})")
        if e.get("fw_user_rules"):
            stateful.append(f"gateway firewall ({e['fw_user_rules']} rule{'' if e['fw_user_rules'] == 1 else 's'})")
        if e.get("virtual_services"):
            stateful.append(f"load balancing ({e['virtual_services']} virtual service{'' if e['virtual_services'] == 1 else 's'})")
        if e.get("static_routes"):
            stateful.append(f"static routes ({e['static_routes']})")
        if e.get("dns_forwarder"):
            stateful.append("DNS forwarder")
        model = "centralized" if reasons or stateful else "distributed"
        org_reasons += reasons + stateful
        services = []
        if e.get("snat_rules") or e.get("dnat_rules"):
            services.append("NAT")
        if e.get("fw_user_rules"):
            services.append("Firewall policy")
        if e.get("ipsec_tunnels"):
            services.append("IPsec VPN")
        if e.get("static_routes"):
            services.append("Static routes")
        if e.get("bgp"):
            services.append("BGP via the external connection")
        if e.get("virtual_services"):
            services.append("Avi load balancer")
        fw_issues = sorted({c["title"] for c in d.get("checks", []) if c["rule_id"].startswith("VCFA-FW-") and c["object"] == e["name"]})
        tgws.append({"name": slug(f"{e['name']}-tgw"), "from": e["name"], "owner": e.get("owner"), "model": model,
                     "reasons": reasons, "stateful": stateful, "services": services,
                     "connections": [slug(u) for u in e.get("uplink_list") or []],
                     "firewall": "not needed" if not e.get("fw_user_rules") else ("skipped: " + "; ".join(fw_issues)) if fw_issues else "eligible"})
    default_tgw = slug(f"{name}-default-tgw")

    # ------------------------------------------------------------- VPCs and subnets
    def owner_key(n: dict[str, Any]) -> str:
        return n.get("owner") or "?"

    vpcs: dict[str, dict[str, Any]] = {}
    subnets = []
    for n in nets:
        owner = owner_key(n)
        grp = bool(n.get("group_owned"))
        if owner not in vpcs:
            members = [v["name"] for v in vdcs if group_of.get(v["name"]) == owner] if grp else [owner]
            regions = sorted({pvdc_of.get(m) for m in members if pvdc_of.get(m)})
            own_edges = [e for e in edges if e.get("owner") == owner]
            vpcs[owner] = {"name": slug(f"{owner}-vpc"), "from": owner, "kind": "VDC group" if grp else "Org VDC",
                           "members": members, "regions": regions,
                           "tgw": slug(f"{own_edges[0]['name']}-tgw") if own_edges else None, "subnets": [], "note": ""}
            if grp and len(regions) > 1:
                vpcs[owner]["note"] = "The VDC group spans several Provider VDCs: a VPC spans one region, so plan one VPC per region."
        vpc = vpcs[owner]
        cidr = _first_cidr(n)
        edge = edge_by.get(n.get("connected_to") or "")
        if n["kind"] == "routed" and edge and not vpc["tgw"]:
            vpc["tgw"] = slug(f"{edge['name']}-tgw")
        kind, how, why = "Private VPC subnet", "tool", ""
        if n["kind"] in ("imported", "direct"):
            kind, how = "VLAN-backed subnet", "partial"
            why = f"{n['kind']} network on {n.get('backing') or n.get('backing_type') or 'a port group'}"
        elif n["kind"] == "isolated":
            kind, how, why = "Private VPC subnet, outbound NAT off", "partial", "isolated network"
        elif n["kind"] == "routed":
            if _within(cidr, public_scopes):
                kind, why = "Public subnet", "the subnet is in a public IP Space"
            elif _within(cidr, adv_scopes) and edge and (edge.get("bgp") or edge.get("dedicated")):
                kind, why = "Private TGW subnet (advertised)", "its private IP Space is advertised over the dedicated gateway"
            elif grp or n.get("shared"):
                kind, why = "Private TGW subnet", "shared across Org VDCs of the VDC group"
            elif edge and edge.get("snat_rules"):
                kind, why = "Private VPC subnet", "behind the edge gateway's SNAT (Default Outbound NAT)"
            else:
                why = "routed network"
        else:
            kind, how, why = "Subnet (review)", "verify", f"network type {n.get('type')}"
        sub = {"name": slug(n["name"]), "from": n["name"], "net_id": n["net_id"], "cidr": str(cidr) if cidr else n.get("gateway_cidr"),
               "type": kind, "how": how, "why": why, "vpc": vpc["name"], "vms": n.get("vms", 0), "vapps": n.get("vapps", 0)}
        subnets.append(sub)
        vpc["subnets"].append(sub["name"])
    for v in vpcs.values():
        if not v["tgw"]:
            v["tgw"] = default_tgw
    if any(v["tgw"] == default_tgw for v in vpcs.values()):
        tgws.append({"name": default_tgw, "from": None, "owner": None, "model": "default", "reasons": [], "stateful": [],
                     "services": [], "connections": [], "firewall": "not needed",
                     "note": "The organization's default transit gateway; VPCs of networks without an edge gateway attach here, "
                             "with outbound access off in their connectivity profile."})

    # ------------------------------------------------------------- namespaces (one per vApp)
    sub_by_net = {x["net_id"]: x for x in subnets}
    namespaces = []
    for (vdc, vapp), vms in sorted(vm_by_vapp.items(), key=lambda kv: (kv[0][0] or "", kv[0][1] or "")):
        net_ids = sorted({i for vm in vms for i in (vm.get("net_ids") or [])})
        subs = [sub_by_net[i]["name"] for i in net_ids if i in sub_by_net]
        on = [vm for vm in vms if vm["is_on"]]
        namespaces.append({"name": slug(f"{vdc}-{vapp or 'standalone'}"), "vapp": vapp, "vdc": vdc, "region": pvdc_of.get(vdc),
                           "region_quota": vdc, "vms": len(vms), "vms_on": len(on), "vcpu": sum(vm.get("vcpus") or 0 for vm in vms),
                           "memory_gib": round(sum(vm.get("memory_mib") or 0 for vm in vms) / 1024),
                           "subnets": subs, "vpcs": sorted({sub_by_net[i]["vpc"] for i in net_ids if i in sub_by_net}),
                           "vm_classes": sorted({vm["sizing_policy"] for vm in vms if vm.get("sizing_policy")}),
                           "storage_classes": sorted({vm["storage_policy"] for vm in vms if vm.get("storage_policy")})})

    # ------------------------------------------------------------- regions and region quotas
    sp_by_vdc: dict[str, list[str]] = {}
    for p in d["storage_policies"]:
        sp_by_vdc.setdefault(p["vdc"], []).append(p["name"])
    cls_by_vdc: dict[str, list[str]] = {}
    for p in d["vm_policies"]:
        if p.get("sizing_only"):
            cls_by_vdc.setdefault(p["vdc"], []).append(p["policy"])
    regions: dict[str, dict[str, Any]] = {}
    for v in vdcs:
        r = regions.setdefault(v.get("pvdc") or "?", {"name": slug(v.get("pvdc") or "region"), "from": v.get("pvdc"),
                                                      "vcenter": v.get("vcenter"), "quotas": []})
        unlimited = not (v.get("cpu_limit_mhz") or v.get("mem_limit_mib"))
        r["quotas"].append({
            "from": v["name"], "allocation_model": v.get("allocation_model"),
            "cpu_limit_ghz": round((v.get("cpu_limit_mhz") or 0) / 1000, 1) or None,
            "cpu_reserved_ghz": round((v.get("cpu_reserved_mhz") or 0) / 1000, 1),
            "mem_limit_gib": round((v.get("mem_limit_mib") or 0) / 1024) or None,
            "mem_reserved_gib": round((v.get("mem_reserved_mib") or 0) / 1024),
            "storage_limit_gib": round((v.get("storage_limit_mib") or 0) / 1024) or None,
            "used_vcpu_on": v.get("vcpu_on"), "used_mem_on_gib": round((v.get("mem_on_mib") or 0) / 1024),
            "storage_classes": sp_by_vdc.get(v["name"], []), "vm_classes": cls_by_vdc.get(v["name"], []),
            "note": "No CPU or memory limit in Cloud Director: size the region quota from use." if unlimited else "",
            "namespaces": sum(1 for x in namespaces if x["region_quota"] == v["name"])})

    # ------------------------------------------------------------- content, security, identity
    libraries = [{"name": slug(c["name"]), "from": c["name"], "templates": c.get("templates") or 0, "media": c.get("media") or 0,
                  "published": bool(c.get("published")), "shared": bool(c.get("shared"))} for c in d["catalogs"]]
    ipsets = [g["name"] for g in d["firewall_groups"] if (g.get("type") or "").upper() == "IP_SET"]
    other_groups = [g["name"] for g in d["firewall_groups"] if (g.get("type") or "").upper() not in ("IP_SET", "")]
    idps = sorted({(u.get("provider_type") or "").upper() for u in d["users"] if u.get("provider_type")})
    local = [u["username"] for u in d["users"] if (u.get("provider_type") or "").upper() in ("INTEGRATED", "LOCAL") and u.get("enabled", True)]
    external_idp = [x for x in idps if x not in ("INTEGRATED", "LOCAL")]

    # ------------------------------------------------------------- design
    uplinks = sorted({u for e in edges for u in (e.get("uplink_list") or [])})
    dedicated = any(x["dedicated"] for x in ext)
    any_snat = any(e.get("snat_rules") for e in edges)
    advertised = any(x["type"].startswith("Private TGW subnet (advertised)") for x in subnets)
    public = any(x["type"] == "Public subnet" for x in subnets)
    if len(uplinks) >= 2:
        conn = "multi_exit"
    elif advertised:
        conn = "advertised"
    elif any_snat:
        conn = "baseline"
    elif public:
        conn = "public"
    else:
        conn = "baseline"
    central = any(t["model"] == "centralized" for t in tgws)
    design = {
        "provider_gateway": "dedicated" if dedicated else ("shared" if ext else "none"),
        "provider_text": dz["provider_dedicated"] if dedicated else dz["provider_shared"],
        "tgw": "centralized" if central else "distributed",
        "tgw_text": dz["tgw_centralized"] if central else dz["tgw_distributed"],
        "tgw_reasons": sorted(set(org_reasons)),
        "connectivity": conn, "connectivity_label": CONNECTIVITY[conn], "connectivity_text": dz.get(conn, ""), "exits": uplinks,
    }

    # ------------------------------------------------------------- mapping table
    vapps = d["vapps"]
    n_routed = [n for n in nets if n["kind"] == "routed"]
    n_iso = [n for n in nets if n["kind"] == "isolated"]
    n_imp = [n for n in nets if n["kind"] in ("imported", "direct")]
    pub_spaces = [x for x in d["ip_spaces"] if (x.get("type") or "").upper() != "PRIVATE"]
    prv_spaces = [x for x in d["ip_spaces"] if (x.get("type") or "").upper() == "PRIVATE"]
    sizing = sorted({p["policy"] for p in d["vm_policies"] if p.get("sizing_only")})
    placement = sorted({vm["placement_policy"] for vm in d["vms"] if vm.get("placement_policy")})
    storage = sorted({p["name"] for p in d["storage_policies"]})
    routes = d["routes"]
    lbs = d["lb_services"]
    nat = [x for x in d["nat"] if not x.get("system_rule")]
    fw_user = [x for x in d["firewall"] if (x.get("category") or "") == "User"]
    edge_fw_bad = sorted({c["object"] for c in d.get("checks", []) if c["rule_id"].startswith("VCFA-FW-")})

    def names(items, key="name", limit=6):
        out = [str(i[key]) for i in items if i.get(key)]
        return ", ".join(out[:limit]) + (f" +{len(out) - limit}" if len(out) > limit else "")

    rows_: list[dict[str, Any]] = []

    def row(mid: str, count: int, examples: str, target_: str, extra: str = "", how: str | None = None):
        if not count:
            return
        m = mp[mid]
        h = how or m["how"]
        rows_.append({"id": mid, "vcd": m["vcd"], "count": count, "examples": examples, "vcfa": m["vcfa"], "target": target_,
                      "how": h, "how_label": HOW.get(h, h), "note": (m["note"] + (" " + extra if extra else "")).strip()})

    row("org", 1, name, f"{name} ({pack['org_type']})")
    row("pvdc", len(regions), ", ".join(sorted(k for k in regions if k != "?")), ", ".join(r["name"] for r in regions.values()))
    row("vdc", len(vdcs), names(vdcs), f"{len(vdcs)} region quota{'s' if len(vdcs) != 1 else ''}")
    row("vapp", len(vapps), names(vapps), f"{len(namespaces)} vSphere Namespaces",
        extra=f"Names follow <Org VDC>-<vApp>, e.g. {namespaces[0]['name']}." if namespaces else "")
    row("vm", len(d["vms"]), names(d["vms"]), f"{len(d['vms'])} VM Service VMs")
    row("pgw", len(ext), names(ext, "from"), ", ".join(x["name"] for x in ext))
    row("edge", len(edges), names(edges), ", ".join(t["name"] for t in tgws if t["from"]))
    row("edge_fw", len(fw_user), f"{len(fw_user)} user rules on {len({x['edge'] for x in fw_user})} edge gateway(s)",
        "Transit gateway firewall policies",
        extra=(f"Firewall migration would be skipped for {', '.join(edge_fw_bad)} (see the checks)." if edge_fw_bad else ""),
        how="partial" if edge_fw_bad else None)
    row("ipset", len(ipsets), ", ".join(ipsets[:6]), f"{len(ipsets)} network security groups",
        extra=(f"Static and dynamic groups ({', '.join(other_groups[:4])}) are not listed as supported." if other_groups else ""))
    row("network", len(n_routed), names(n_routed), f"{len([x for x in subnets if x['how'] == 'tool'])} subnets in {len(vpcs)} VPCs")
    row("isolated", len(n_iso), names(n_iso), "Private VPC subnets, outbound NAT off")
    row("imported", len(n_imp), names(n_imp), "VLAN-backed subnets")
    row("vdc_group", len(groups), names(groups), ", ".join(vpcs[g["name"]]["name"] for g in groups if g["name"] in vpcs) or "Shared VPC")
    row("dfw", len(d["dfw"]), f"{len(d['dfw'])} rules in {len({x['vdc_group'] for x in d['dfw']})} VDC group(s)",
        "vDefend distributed firewall policies")
    row("nat", len(nat), f"{len(nat)} rules ({sum(1 for x in nat if 'SNAT' in (x.get('type') or '').upper())} SNAT)", "Transit gateway NAT rules")
    row("ipsec", len(d["ipsec"]), names(d["ipsec"]), "Transit gateway IPsec VPN")
    row("route", len(routes), names(routes), "Transit gateway static routes")
    row("bgp", sum(1 for e in edges if e.get("bgp")), names([e for e in edges if e.get("bgp")]),
        "Advertise rules on the dedicated external connection")
    row("lb", len(lbs), names(lbs), "Avi virtual services")
    row("ipspace_public", len(pub_spaces), names(pub_spaces), ", ".join(b["name"] for b in ip_blocks if b["kind"] == "External IP block"))
    row("ipspace_private", len(prv_spaces), names(prv_spaces), ", ".join(b["name"] for b in ip_blocks if b["kind"] != "External IP block"))
    row("catalog", len(d["catalogs"]), names(d["catalogs"]), f"{len(libraries)} content libraries ({len(d['templates'])} templates, {len(d['media'])} media)")
    row("sizing", len(sizing), ", ".join(sizing[:6]), f"{len(sizing)} VM classes")
    row("placement", len(placement), ", ".join(placement), "Zones")
    row("storage", len(storage), ", ".join(storage), f"{len(storage)} storage classes")
    row("named_disk", len(d["named_disks"]), names(d["named_disks"]), "-")
    row("idp", len(external_idp), ", ".join(external_idp), f"{' / '.join(external_idp)} identity provider")
    row("local_users", len(local), ", ".join(local[:6]), "Identity provider users and groups")
    row("roles", len(d["roles"]), names(d["roles"]), "Organization and project roles")
    row("fast", sum(1 for v in vdcs if v.get("fast_provisioning")), names([v for v in vdcs if v.get("fast_provisioning")]), "-")
    row("sub_provider", 1 if org.get("can_manage_orgs") else 0, name, "-")

    # ------------------------------------------------------------- gaps
    gap_counts = {
        "isolated": len(n_iso), "imported": len(n_imp), "dfw": len(d["dfw"]), "fw": len(edge_fw_bad),
        "vapps": len(namespaces), "fast": sum(1 for v in vdcs if v.get("fast_provisioning")),
        "catalog": len(d["templates"]) + len(d["media"]), "named_disk": len(d["named_disks"]),
        "services": len(nat) + len(d["ipsec"]) + len(routes) + len(lbs) + sum(1 for e in edges if e.get("bgp")),
        "identity": len(local) if not external_idp else 0,
        "vdc_group": sum(1 for v in vpcs.values() if v["kind"] == "VDC group" and len(v["regions"]) > 1),
        "placement": len(placement), "sub_provider": 1 if org.get("can_manage_orgs") else 0,
    }
    gaps = [{"id": k, **gp[k], "count": c} for k, c in gap_counts.items() if c and k in gp]

    return {
        "org_type": pack["org_type"], "organization": slug(name), "regions": list(regions.values()),
        "external_connections": ext, "transit_gateways": tgws, "vpcs": list(vpcs.values()), "subnets": subnets,
        "namespaces": namespaces, "ip_blocks": ip_blocks, "content_libraries": libraries,
        "security": {"network_security_groups": ipsets, "other_groups": other_groups, "tgw_firewall_rules": len(fw_user),
                     "dfw_rules": len(d["dfw"]), "edges_firewall_skipped": edge_fw_bad},
        "identity": {"providers": idps, "external": external_idp, "local_users": local, "groups": [g["name"] for g in d["groups"]]},
        "mapping": rows_, "gaps": gaps, "design": design, "note": pack["note"],
        "sources": {k: refdata.source_url(v) for k, v in pack["sources"].items()},
        "topology": _graph(ext, tgws, list(vpcs.values()), subnets, namespaces, d),
    }


def _graph(ext, tgws, vpcs, subnets, namespaces, d) -> dict[str, Any]:
    nodes, links = [], []
    for x in ext:
        nodes.append({"id": f"ext|{x['name']}", "col": 0, "kind": "external_connection", "label": x["name"],
                      "sub": " · ".join(y for y in (x.get("backing"), "dedicated" if x["dedicated"] else "shared") if y), "detail": x})
    for t in tgws:
        badges = list(t["services"])
        nodes.append({"id": f"tgw|{t['name']}", "col": 1, "kind": "transit_gateway", "label": t["name"],
                      "sub": f"{t['model']} · from {t['from']}" if t["from"] else "default transit gateway", "badges": badges,
                      "tone": "warn" if t["firewall"].startswith("skipped") else None, "detail": t})
        for c in t["connections"]:
            links.append((f"ext|{c}", f"tgw|{t['name']}"))
    for v in vpcs:
        nodes.append({"id": f"vpc|{v['name']}", "col": 2, "kind": "vpc", "label": v["name"],
                      "sub": f"from {v['kind']} {v['from']}" + (f" · {', '.join(v['regions'])}" if v["regions"] else ""),
                      "badges": [f"{len(v['subnets'])} subnet{'' if len(v['subnets']) == 1 else 's'}"] + (["several regions"] if v["note"] else []),
                      "tone": "warn" if v["note"] else None, "detail": v})
        links.append((f"tgw|{v['tgw']}", f"vpc|{v['name']}"))
    for sn in subnets:
        tone = {"partial": "warn", "verify": "warn"}.get(sn["how"])
        nodes.append({"id": f"sub|{sn['net_id']}", "col": 3, "kind": "subnet", "label": sn["name"],
                      "sub": " · ".join(y for y in (sn["type"], sn["cidr"]) if y), "badges": [f"{sn['vms']} VM{'' if sn['vms'] == 1 else 's'}"],
                      "tone": tone, "detail": sn, "expandable": bool(sn["vapps"])})
        links.append((f"vpc|{sn['vpc']}", f"sub|{sn['net_id']}"))
    by_name = {sn["name"]: sn for sn in subnets}
    for ns in namespaces:
        parents = [f"sub|{by_name[x]['net_id']}" for x in ns["subnets"] if x in by_name] or [f"vpc|{v}" for v in ns["vpcs"]]
        nid = f"ns|{ns['name']}"
        nodes.append({"id": nid, "col": 4, "kind": "namespace", "label": ns["name"],
                      "sub": f"region quota {ns['region_quota']}", "badges": [f"{ns['vms']} VM{'' if ns['vms'] == 1 else 's'}", f"{ns['vcpu']} vCPU", f"{ns['memory_gib']} GiB"],
                      "parents": parents, "detail": ns})
        for p in parents:
            links.append((p, nid))
    return {"columns": ["External connections", "Transit gateways", "VPCs", "Subnets", "vSphere Namespaces"],
            "nodes": nodes, "links": [{"from": a, "to": b} for a, b in dict.fromkeys(links)]}
