# VEAT — Virtual Estate Analysis Tool

VEAT turns RVTools (or VEAT Collector) exports into a full assessment of a vSphere estate: inventory, capacity and
failure tolerance, hardware and software compatibility against a chosen vSphere release, estate health,
vSphere Supervisors, NSX VPCs and GPUs (VEAT Collector), VMware Cloud Director tenants and their VCF Automation counterpart, the VCF fleet as VCF
Operations sees it, NVMe Memory Tiering, readiness for VMware Cloud Foundation 9.1, and as-built (low-level design) Word documents of each VCF
instance from the VEAT Collector exports of SDDC Manager, NSX, VCF Automation, Avi, VCF Protection and Recovery and VCF Operations for logs —
with a web UI, per-project isolation, and an installer
for Photon OS 5 that works with or without internet access.

![Overview](docs/screenshots/overview.png)

| Supervisors & VPCs | Networking | VCD tenants | Cluster roles |
|---|---|---|---|
| ![Supervisors and VPCs](docs/screenshots/supervisors.png) | ![Networking](docs/screenshots/networking.png) | ![VCD tenants](docs/screenshots/vcd-tenants.png) | ![Cluster roles](docs/screenshots/cluster-roles.png) |

| Update HCL (Compatibility Guide uploads) | Compatibility Guide matches | VCF 9.1 import & convergence |
|---|---|---|
| ![Update HCL](docs/screenshots/update-hcl.png) | ![Compatibility Guide](docs/screenshots/compatibility-guide.png) | ![Import and convergence](docs/screenshots/converge.png) |

| GPUs (VEAT Collector 1.6) | Executive presentation (reporting bundle) | Core calculation (all projects) |
|---|---|---|
| ![GPUs](docs/screenshots/gpus.png) | ![Presentation](docs/screenshots/presentation.png) | ![Core calculation](docs/screenshots/core-calculation.png) |

| Memory tiering (VEAT Collector 1.7) | Cloud Director (VEAT Collector 1.8) | Tenant topology | VCF Automation tenant |
|---|---|---|---|
| ![Memory tiering](docs/screenshots/memory-tiering.png) | ![Cloud Director](docs/screenshots/cloud-director.png) | ![Tenant topology](docs/screenshots/cloud-director-topology.png) | ![VCF Automation tenant](docs/screenshots/cloud-director-vcfa.png) |

| VCF Operations (VEAT Collector 1.10) | VCF fleet topology |
|---|---|
| ![VCF Operations](docs/screenshots/vcf-operations.png) | ![VCF fleet topology](docs/screenshots/topology-vcf.png) |

| As-built (VEAT Collector 1.11) | As-built Word document | Inventory per data source |
|---|---|---|
| ![As-built](docs/screenshots/as-built.png) | ![As-built document](docs/screenshots/as-built-document.png) | ![Inventory per data source](docs/screenshots/inventory-sources.png) |

## What it does

| Area | What you get |
|---|---|
| **Projects** | Each assessment is an isolated project: its own imports, settings, findings and checklist answers, stored in one DuckDB file. |
| **Core calculation** | Across all projects (Projects › Core calculation): physical cores and licensed cores (16-core minimum per CPU) per customer and per project, split by ESX major version (6.7, 7.0, 8.0, 9.0 …). Filter by customer or project. A customer's total counts each host once, from its most recent export, when the same vCenter is in several of its projects. Every host behind the totals is listed, with CSV export. |
| **Import** | RVTools `.xlsx` (all tabs) or a `.zip` of its CSV exports, and VEAT Collector workbooks or a `.zip` of its `VEAT-Collector_tab<sheet>.csv` files. VEAT Collector 1.3 exports also carry the vSphere Supervisor and NSX VPC sheets (vSupervisor, vSupervisorNet, vSupervisorService, vNamespace, vVMClass, vZone, vNSXProject, vVPC, vVPCSubnet, vVPCProfile, vIPBlock); 1.6 exports add the physical GPUs (vHostGPU), the GPU devices of the VMs (vVMGPU) and the physical adapter behind each vmnic (vNIC Model, Vendor, VID, DID, SVID, SSID); 1.7 exports add every local disk and NVMe device of the hosts (vHostDisk: size, transport, what uses it) and the hosts' memory tiering settings (vHost Memory Tier NVMe MiB / %, Persistent Memory MiB). VEAT Collector 1.8 **Cloud Director exports** (`VEAT-Collector_vcd_export_…xlsx`, its 48 `vcd…` sheets, or a `.zip` of their CSV files) import into the same project as the exports of the vCenters that Cloud Director manages; a project can also hold a Cloud Director export alone. VEAT Collector 1.10 **VCF Operations exports** (`VEAT-Collector_vcfops_export_…xlsx`, its 19 `vcfops…` sheets from 1.10.1, 18 from 1.10.0, VCF Operations 9.1 or later) import the same way, next to the exports of the domains' vCenters, or alone. VEAT Collector 1.11 adds the **as-built sources**, one workbook each: SDDC Manager (`sddcm…` sheets), NSX Manager (`nsx…`), VCF Automation (`vcfa…`), Avi Load Balancer (`avi…`), VCF Protection and Recovery (`dr…`) and VCF Operations for logs (`logs…`), and 16 **configuration sheets** in its vCenter exports (vClusterConfig, vClusterRule, vClusterGroup, vClusterImage, vDSConfig, vDSTraffic, vHostConfig, vVmkService, vNicNeighbor, vSanCluster, vStoragePolicy, vCenterConfig, vCenterNode, vRole, vPermission, vDNS) and six more VCF Operations sheets (collectors, management packs, licenses, authentication sources, outbound plug-ins, policies); VEAT reads them with a schema generated from the collector's own layout (`backend/veat/data/collector-layout.json`). One export per server; several per project. Column matching is by normalised header, so RVTools 3.x and 4.x layouts both load. *Data sources* shows which tool and version wrote each export, and when. Re-importing a vCenter replaces its data. |
| **Topology** | vCenter › datacenter › cluster › host map. Colour hosts by VCF 9.1 verdict, CPU support, CPU or memory usage, or ESXi release. Each cluster has a relationship diagram: switches ↔ hosts ↔ datastores. Clusters running a vSphere Supervisor carry a Supervisor label (Kubernetes version, state). With a VCF Operations export, a **VCF Operations** tab draws the fleet: VCF Operations and Fleet Lifecycle → VCF instances → management and workload domains → clusters → hosts (clusters and hosts from the domains' vCenter exports, else from the ESX hosts VCF Operations reports; fleet and instance components and the hosts shown on demand), coloured by state, with the details of any box. |
| **Inventory** | One sub-menu per data source under Inventory in the navigation (vCenter, Cloud Director, VCF Operations, SDDC Manager, NSX, VCF Automation, Avi Load Balancer, Protection & Recovery, Operations for logs — the sources the project holds), each with its own grids in groups. vCenter: 20 searchable, filterable, sortable grids, plus a *Configuration* group (cluster HA and DRS, rules, groups, vLCM images, switch settings and NIOC, host settings, VMkernel services, LLDP/CDP neighbours, vSAN, storage policies, vCenter appliance and nodes, roles, permissions, DNS lookups) with VEAT Collector 1.11 exports; one grid per sheet for the other sources (VMs, hosts, clusters, datastores, disks, snapshots, physical NICs with model, vendor, PCI IDs and Compatibility Guide status, HBAs, host disks and NVMe devices, port groups, VMkernel adapters, paths …), plus Host GPUs and VM GPUs for VEAT Collector 1.6 exports, with a column chooser, per-object findings and CSV export. |
| **Supervisors & VPCs** | Explore › Supervisors & VPCs, shown when an export carries the VEAT Collector 1.3 Supervisor sheets. Every Supervisor (clusters or zones, state, Kubernetes version and the versions vCenter offers, control plane size, networking: VDS, NSX segments or NSX VPC, load balancer, control plane and workload addresses, usage), its workload networks, vSphere Namespaces (usage against their limits, namespaces without limits, errors), Supervisor Services (installed and desired versions), VM classes, vSphere Zones, NSX projects, VPCs, subnets, connectivity profiles, IP blocks (usage) and every IPv4 range they use. Banners for a Kubernetes version outside the window of the chosen 9.1.x vCenter, HAProxy load balancers and classic NSX segment networking. CSV on every table. |
| **GPUs** | Explore › GPUs, shown when an export carries the VEAT Collector 1.6 GPU sheets. Every physical GPU (host, PCI address, model, vendor, PCI IDs, how it is used: vGPU, shared graphics, DirectPath I/O or not in use, memory, the VMs on it, the host's vGPU profiles) and every GPU device of a VM (vGPU profile, DirectPath I/O, Dynamic DirectPath I/O, vSGA, vMotion support), by model and by vGPU profile, with the Compatibility Guide status when the GPUs list is uploaded. VMs that cannot be vMotioned because of their GPU are flagged. Cluster pages list each host's physical adapters (NIC model, vendor, PCI IDs, driver, speed, HCL status) and GPUs. |
| **Memory tiering** | Explore › Memory tiering: can each cluster turn on NVMe Memory Tiering (VCF 9.0 and later) with the NVMe devices its hosts already have? **Hardware**: a local NVMe device per host that vSAN, a VMFS datastore or ESX itself does not use (or whose partitions can be deleted), on the Compatibility Guide's Memory Tiering list for the target release, at least as large as DRAM x the ratio (the tier is capped at 4 TB), no persistent memory; a second device for mirroring (VCF 9.1) is recommended. **Workload fit**: active memory at most 50% of DRAM, and the running VMs that stay in DRAM (Fault Tolerance, latency sensitivity high, DirectPath I/O and vGPU, more than 512 GB and 64 vCPUs). **Capacity gain**: DRAM + NVMe tier at the chosen DRAM : NVMe ratio (default 1 : 1), the vRAM each cluster could run with N hosts down, within the active-memory guideline and without overcommit, and the gain over today. Verdict per cluster (ready, review, partly ready, not ready) and host, every NVMe device with its use and list status, CSV on every table. Full detail needs VEAT Collector 1.7 (vHostDisk); RVTools exports list the NVMe adapters only. Rules and sources: Broadcom's vSphere 9.1 *Memory Tiering over NVMe* documentation. |
| **Cloud Director** | Explore › Cloud Director, shown when a VEAT Collector 1.8 Cloud Director export is imported. **Provider**: Cloud Director release, cells, vCenters (and the vCenter export each one matches), NSX Managers, Provider VDCs and their storage policies, hosts, datastores, provider gateways, IP Spaces, network pools, edge clusters, VM policies, global roles, rights bundles, certificates, plug-ins and settings. **Organizations**: one page each with tiles, Org VDCs, VDC groups, networks, edge services (NAT, firewall, distributed firewall, groups and port profiles, IPsec, static routes, load balancer), vApps and VMs (with the vCenter cluster each VM runs on and that cluster's VCF 9.1 readiness), catalogs, users, groups and roles. **Tenant topology**: a tiered diagram per organization — provider gateways → edge gateways → Org VDCs and VDC groups → networks (routed, isolated, imported) → vApps → VMs — collapsed below the networks; expand a network for its vApps and a vApp for its VMs, click any box for its details. **VCF Automation tenant**: the organization's counterpart in VCF Automation 9.1 as the Migration Tool maps it (All Apps organization, Provider VDC → region, Org VDC → region quota, vApp → vSphere Namespace, VM → VM Service VM, edge gateway → transit gateway, edge firewall → transit gateway firewall policy, IP sets → network security groups, the Org VDC's networks → a VPC and its subnets), drawn as a second diagram (external connections → transit gateways → VPCs → subnets → namespaces), with the object mapping (Migration Tool, partial, verify, rebuild, no equivalent), gaps and workarounds, region quotas, IP blocks, content libraries and a suggested design (shared or dedicated external connection, centralized or distributed transit gateway, and the external connectivity pattern). **Migration to VCF Automation**: Cloud Director 10.6.2 as the source, NSX-V, Provider VDCs on one NSX Manager across vCenters (KB 451182), extensions on RPQ, edge firewall rules the tool cannot carry (IPv6, custom port profiles, non-TCP/UDP services, static or dynamic groups), distributed firewall rules, isolated and imported networks, VDC groups across Provider VDCs, fast provisioning, local-only identity, sub-providers and named disks, with a verdict per organization. CSV on every table. |
| **As-built** | Plan › As-built, next to Report: one **Word document per VCF instance**, a low-level design reference generated from the exports. VEAT groups the exports into instances and domains: an SDDC Manager export is an instance, its domains name their vCenter and NSX Manager (matched to those exports by name), NSX lands on the domain whose vCenter it manages, Avi on the domain of its cloud's NSX Manager or vCenter, VCF Protection and Recovery on its vCenter's domain; an instance that only VCF Operations knows is built from its domain list, and a vCenter that no domain names is a vSphere environment of its own. Each document: about (project, customer, *Prepared by*, sources and what was not collected), the fleet services (VCF Operations, VCF Automation, VCF Operations for logs), the instance (SDDC Manager settings, domains, clusters, hosts, network pools, switches, port groups, application virtual networks, releases, images, certificates, users), one chapter per domain (vCenter appliance and SSO, clusters with HA, DRS, EVC, rules, groups and vLCM images, ESX hosts with hardware, time, DNS, syslog and security settings, distributed switches, NIOC, port groups, VMkernel adapters with their services, LLDP/CDP neighbours, vSAN, datastores, storage policies, roles and permissions, NSX: managers, compute managers, transport zones and profiles, host and edge transport nodes, Tier-0 and Tier-1 gateways, interfaces, BGP, routes, NAT, segments, projects, transit gateways, VPCs, firewall policies and rules, groups, certificates, licences; Avi; Protection and Recovery), and appendices of findings and DNS lookups. A4, numbered headings, a table of contents Word builds when the document opens, repeated table headers. The page shows each instance's domains, which exports are there and missing, and the document outline. |
| **Capacity** | vCPU:pCore and vRAM:RAM ratios, utilisation, demand after losing N hosts, headroom in vCPU/vRAM/average VMs, storage by type and datastore, right-sizing and reclaim candidates, VCF core licensing estimate. Filter every tab by vCenter, datacenter, cluster, free text or "exceptions only". |
| **Compatibility** | CPU generations, I/O device drivers, ESXi upgrade paths, guest OS and virtual hardware against vSphere 7.0, 8.0, 9.0 and 9.1 in one matrix. Pick the target release; the whole project is re-analysed. With the Broadcom Compatibility Guide lists uploaded (below), a *Compatibility Guide* tab shows every server, CPU, adapter and GPU with its listing for the target and for VCF 9.1. |
| **Update HCL** | Administration › Update HCL: an offline update of the Broadcom Compatibility Guide data for every project. Upload the guide's own *Export to CSV* for **Systems / Servers**, **CPU Series**, **IO Devices**, **GPUs**, **vSAN SSD** and **Memory Tiering** (one upload per category; an upload replaces that category). Where a list has an entry it decides: servers by vendor, model and CPU series; CPUs by series (Gold 6338 → Gold 6300/5300); HBAs by model and NICs by model and vendor (NIC models and PCI IDs come from VEAT Collector 1.6 exports; a list that adds VID/DID/SVID/SSID columns is matched by PCI IDs); host GPUs by PCI device ID, VM vGPUs and VM classes by the GPU their profile names; host disks by model against the vSAN SSD list and NVMe devices against the Memory Tiering list (a drive on the vSAN SSD list but not on the Memory Tiering list is *not listed* for tiering). Anything a list does not cover is reported as **No HCL Match** and keeps the built-in rules. "Listed for 9.0 but not 9.1" blocks the cluster in VCF 9.1 readiness; servers carrying the guide's "VCF Supported. Confirm w/Vendor" note (KB 428874) are flagged for review. Browse and search each uploaded list. A fresh install starts with no lists; `examples/hcl/` holds sample exports (ESXi 9.1 + 9.0). |
| **VCF 9.1 readiness** | Per-cluster and per-host verdicts (blocked / remediate / review / ready) from 78 automated checks (including the VCF Automation migration checks of a Cloud Director export, the component and ESX host versions of a VCF Operations export against the target release, the uploaded Compatibility Guide lists and vSphere Supervisors: state, Kubernetes version against the window each 9.1.x vCenter supports, HAProxy, NSX segment networking), the upgrade path per cluster, a back-in-time build check for the chosen 9.1.x release (9.1.0, 9.1.1 or 9.1.2, the default), and a manual checklist for what RVTools cannot see (with the Supervisor prerequisites, such as the vLCM database check and ClusterClass, when Supervisors are present, and release-specific items such as the vCenter 9.1.2 backup format). |
| **VCF 9.1 import & convergence** | For every vCenter, both VCF 9.1 paths side by side: **converge** into the management domain of a new VCF instance (VCF Installer) or **import** as a workload domain of an existing fleet (VCF Operations). Automated checks against the 9.1 supported-configuration rules (vCenter and ESX releases, including which 8.0 U3 patches each 9.1.x accepts and the back-in-time rule, which does not apply to importing an 8.0 U3 vCenter as is; distributed switches, VMkernel adapters on the VDS with static addresses, at least one management and one vMotion adapter per host and several of each from 9.1.2, the management VLAN (another VLAN than the VCF management VLAN is supported from 9.1.2), FQDNs, DRS, shared storage, vVols, where the vCenter VM runs, management-domain host count and capacity with the Supervisor, with Broadcom's 20% free-capacity reserve; Supervisors running and ready, on a supported load balancer and on a Kubernetes version the 9.1 vCenter supports), the recommended path, per-cluster status, and a manual checklist for ELM, vLCM images, vCenter HA, SDDC Manager, NSX, DNS, SSH and ports. A vCenter that a VCF Operations export lists as a domain of a VCF instance is marked as such: it moves to the target release with its instance instead. |
| **Health** | 188 rules in total across hardware, lifecycle, compute, availability, capacity, storage, network, security, VM configuration, guest OS, vSphere Supervisor (configuration and Kubernetes status, HAProxy, namespaces in error or without limits, unfinished Supervisor Service upgrades, NSX IP blocks running out) and Cloud Director (inactive cells, vCenters or hosts not available, datastores and storage policies near their limits, unrealized edge gateways and networks, VMs out of policy or in a failed state, expired leases and certificates, busy edge clusters, IP Spaces running out, VMs missing from their vCenter export) and VCF Operations (expired and expiring certificates and passwords, failed auto renewals, password policy compliance, components or nodes not running, failed imports, appliances, ESX hosts, instances and domains unhealthy in VCF Operations, adapters that cannot collect, Fleet Lifecycle down or answering with errors, SDDC Lifecycle not healthy, instances without a scheduled backup, stale VCF integrations, domains not configured or without a vCenter export, components and ESX hosts behind the target release) and the as-built sources (each product's own health sheet: NSX, SDDC Manager, VCF Automation, Avi, VCF Protection and Recovery, VCF Operations for logs; and from the vCenter configuration sheets: SSH or the ESXi Shell running, hosts without remote syslog, lockdown mode off, clusters on vLCM baselines or not compliant with their image, vSAN health, forward and reverse DNS that do not match, no vCenter file-based backup, an expiring vCenter certificate, NIOC off). Every rule states why it matters and what to do. See [docs/RULES.md](docs/RULES.md). |
| **Networking** | VLANs in use per datacenter, every distributed and standard port group (VLAN, trunk, no-VLAN overlay segments, uplinks, security exceptions), the IP ranges in use (VM subnets inferred at a chosen prefix, exact VMkernel subnets, first/last address, scope, VLANs) and VMkernel networks per cluster (traffic, subnet, gateway, MTU against the switch). Overlaps and conflicts: duplicate IPs, a subnet on several VLANs, an address in another VLAN's range, link-local addresses, a standard port group with different VLANs per host, VMkernel MTU / gateway / subnet mismatches, ranges reused on isolated tenant networks. With VEAT Collector exports, the Supervisor and VPC ranges (Service, Pod, ingress, egress, load balancer, control plane, workload, VPC private CIDRs, IP blocks) are listed and checked against each other, the VM subnets, the VLAN ranges and the VMkernel subnets. |
| **VCF Operations** | Explore › VCF Operations, shown when a VEAT Collector 1.10 VCF Operations export is imported. **Fleet**: VCF Operations and Fleet Lifecycle versions (and the errors Fleet Lifecycle answered with), the upgrades Fleet Lifecycle offers, adapter instances, node services, management services and what needs attention. **Instances and domains**: each VCF instance (release, health, SDDC Manager, SDDC Lifecycle, management vCenter, backups, VCF integration) and each management or workload domain (vCenter and NSX versions, ESX hosts and versions as VCF Operations reports them) with the vCenter export it matches in the project (clusters, hosts, VMs) and its certificates and passwords. **Components and versions**: every fleet and instance component, appliance (SDDC Manager, vCenter, NSX, vSAN), ESX host and node against the bill of materials of the project's target VCF release (Fleet Lifecycle's own release list, else the release number), management services with their health and parts, and release versions. **Certificates** and **passwords**: every fleet-managed certificate and account with its expiry state (expired, expiring within the export's window, OK), auto renewal and failures, certificate authorities, password policies and compliance. **Adapters and inventory** (what VCF Operations monitors and whether each adapter collects) and the findings (VEAT's checks and the collector's). CSV on every table. |
| **VCD tenants** | Optional per project, for projects without a Cloud Director export (with one, *Cloud Director* above replaces it). VMware Cloud Director tenants from the names VCD leaves in vCenter (Org VDC and `System vDC` resource pools, organisation and vApp folders, VM names): per tenant and Org VDC the VMs, vApps, vCPU, vRAM, storage, inferred allocation model, networks with VLANs and subnets, clusters, VCF 9.1 readiness, health findings and an indicative mapping to VCF Automation. Tenants by organisation folder, by Org VDC or by a regular expression on the Org VDC name. |
| **Cluster roles** | Tag each cluster as management, workload compute and/or workload edge (several roles allowed). Suggestions from the VMware appliances found on each cluster and its name (and, with a VCF Operations export, the cluster that runs a VCF instance's SDDC Lifecycle and the VCF domain of every cluster); bulk tagging; roles survive re-analysis and re-imports and show in topology, capacity (filter) and cluster pages. |
| **Sizing** | Can a cluster **tagged for management** host the **VCF 9.1 management components**? Pick the deployment model (Simple, or High availability Small / Medium / Large, from Broadcom's fleet sizing models), first or additional instance, add-ons (NSX Edges, log management, real-time metrics, VCF Operations for networks, Avi), the vSphere Supervisor control plane (one VM in the simple model, three in high availability; Tiny to Large, or "as found": the size of the Supervisor already running on the cluster) and workload domains. Every management cluster is checked alongside today's VMs and as a dedicated management cluster: CPU and memory after host failures, shared storage (vSAN overhead by cluster size from the vSAN default policy for ESA or OSA, as the 9.1.2 planning workbook sizes it, or a fixed factor), host count for clustered nodes, largest VM, VCF 9.1 readiness. The models are Broadcom's for VCF 9.1.1 and later (9.1.2 unchanged); the Small high-availability model is flagged for a 9.1.0 target. |
| **VMware components** | Recognises vCenter, NSX Manager and Edges, SDDC Manager, VMware Cloud Director cells, VCF/Aria Operations, logs, networks, Automation, HCX, SRM, vCLS and more among the VMs (from the annotation, name and guest OS, with a confidence level). Detected management VMs can be marked as replaced in the sizing. |
| **About** | Administration › About (also in the user menu): the VEAT version, "VEAT is Designed and Maintained by (Abdullah)²" with the AA2 picture at its own 96 x 96 size, and the third-party licences. |
| **Web UI** | The look of VMware Cloud Foundation Operations (Clarity design system): dark header, light vertical navigation, Clarity City typeface and icons, light and dark themes that follow the browser or are chosen in the user menu. Everything is served by the appliance (no CDN), so it works offline. Third-party notices: `/LICENSES.txt`. |
| **CSV export** | Every table has a CSV button: the rows shown (after filters, search and sort), raw values, Excel-friendly. Inventory grids export every matching row. |
| **Reports** | **Reporting bundle** (one ZIP): an executive presentation (.pptx: current state, findings, vSphere Supervisors when present, Cloud Director and its VCF Automation target when imported, the VCF fleet from VCF Operations, import and convergence, sizing, next steps and a roadmap, with an appendix of detail tables; neutral design with the customer name and a *Prepared by* line), the Excel workbook, about 35 CSV files, one per area (health findings, VCF 9.1 readiness, import and convergence, compatibility, capacity, right-sizing, licensing, cluster roles, sizing, networking, VCD, Supervisors, namespaces, Supervisor Services, VM classes, zones, NSX projects, VPCs and IP blocks, memory tiering per cluster, host, NVMe device and VMs kept in DRAM, Cloud Director organizations, Org VDCs, edge gateways, networks and VMs, the VCF Automation mapping, gaps, namespaces, subnets, transit gateways and migration checks, VCF instances, domains, components, ESX hosts, management services, adapters, certificates, passwords and findings, inventory) and a README index. Excel workbook (summary, cluster verdicts, checks, checklist, compatibility matrices, cluster roles, capacity, licensing, VCF 9.1 management fit per model, memory tiering per cluster and host disks, detected VMware components, VLANs, port groups, IP ranges, VMkernel networks, network conflicts, VCD tenants / Org VDCs / VMs when switched on, Supervisors / vSphere Namespaces / Supervisor Services / NSX VPCs / IP blocks when present, Cloud Director organizations / VCF Automation mapping / gaps / migration checks / VMs when a Cloud Director export is imported, VCF instances / domains / components / ESX hosts / adapters / certificates / passwords / findings with a VCF Operations export, hosts, all findings, rule catalogue) and a printable executive summary. |

## Installation (VMware Photon OS)

### 1. Prepare the appliance

* Photon OS **5.0** (recommended) or 4.0, x86_64. The Python version installed on the appliance does not
  matter: VEAT brings its own (see below).
* 2 vCPU / 4 GB RAM handles estates of a few thousand VMs; use 4 vCPU / 8 GB for 20,000+ VMs.
* Disk: about 2 MB per 1,000 VMs per project, plus a few hundred MB while a large export is being imported.

### 2. Install

Copy the VEAT folder (or `veat-1.7.0.tar.gz`) to the appliance and run:

```bash
sha256sum -c veat-1.7.0.SHA256SUMS                # optional: verify the download
tar xzf veat-1.7.0.tar.gz && cd veat-1.7.0
sudo ./install.sh                                 # prompts for the admin password
# options: --port 443 --http-port 80 --admin-password '...' --hostname veat.example.com
#          --mode online|offline --offline --no-firewall --upgrade -y
```

The installer:

1. installs OS packages with `tdnf` (openssl, tar, iptables, curl, …) – skipped with `--offline`;
2. creates the `veat` group and system account, `/opt/veat`, `/etc/veat`, `/var/lib/veat`;
3. installs **Python 3.14.8**, bundled in `runtime/`, into `/opt/veat/python` and builds the virtualenv
   `/opt/veat/venv` from it, with the dependencies from the bundled wheelhouse (`wheels/`, one wheel per
   package) – online or offline, no internet needed. The system `python3` is not used;
4. writes `/etc/veat/veat.conf` and a self-signed TLS certificate (`/etc/veat/tls/veat.crt`, `veat.key`);
5. installs the `veat.service` systemd unit (non-root, `CAP_NET_BIND_SERVICE`, hardened) and checks, as the
   `veat` account, that it can read the application and write its data;
6. sets the administrator password, opens tcp/443 (+80 redirect) in Photon's iptables (persisted in
   `/etc/systemd/scripts/ip4save`), starts the service and checks its health.

Browse to `https://<appliance-ip>` and sign in with the administrator password. Without a terminal (`-y`, or
no `--admin-password`) a password is generated, printed at the end and saved to
`/var/lib/veat/initial-admin-password`; change it under **System**.

Upgrade: extract the new bundle and run `sudo ./install.sh --upgrade` (configuration, projects and the password
are kept). Remove: `sudo ./uninstall.sh` (keeps data) or `sudo ./uninstall.sh --purge`.

To use a CA-issued certificate, replace `/etc/veat/tls/veat.crt` and `veat.key` (readable by the `veat` group)
and `systemctl restart veat`.

### Administration

```bash
sudo veat-admin set-password                     # reset the administrator password
sudo veat-admin info                             # effective configuration
sudo veat-admin check                            # can the service account read the app / write its data?
sudo veat-admin refdata [pack.json]              # show or install the reference pack
journalctl -u veat -f                            # service log
```

Command-line import (the web UI is the normal way; one process owns each project database, so stop the
service first):

```bash
sudo systemctl stop veat && sudo veat-admin import "Project name" export1.xlsx export2.xlsx && sudo systemctl start veat
```

Configuration lives in `/etc/veat/veat.conf` (`[server]` port, TLS and redirect port; `[paths]`; `[security]`
session lifetime; `[limits]` upload size and DuckDB threads/memory; `[reference]` mode). Restart the service
after editing it.

### Online and offline mode

| | Offline (default) | Online |
|---|---|---|
| Install | Python runtime from `runtime/`, packages from `wheels/`; OS packages must already be present (`--offline`) | Same Python runtime and wheels; `tdnf` for OS packages |
| Runtime | Never opens an outbound connection | May download a reference data pack from the URL you configure |
| Reference data updates | **System › Import pack** (a JSON file carried in) | **System › Refresh from URL**, or import a file |

The application mode is set at install time (`--mode`, stored in `[reference] mode` of `veat.conf`) and can be
changed under **System**. VEAT ships no vendor feed: the online URL is a location you control. See
[docs/REFERENCE-DATA.md](docs/REFERENCE-DATA.md).

### Python runtime

VEAT runs on its own CPython **3.14.8** (a standalone build from
[python-build-standalone](https://github.com/astral-sh/python-build-standalone): x86_64, needs only glibc 2.17+)
installed in `/opt/veat/python`. 3.14 is the newest Python release that every dependency publishes binary
wheels for (3.15.0 is due on 9 October 2026, and DuckDB, python-calamine and httptools have no 3.15 wheels yet);
it receives bug fixes until October 2027 and security fixes until October 2030. Pinning one interpreter means one wheel per package and an appliance
whose own `python3` changes (Photon OS 5 GA ships 3.11, current updates 3.14) is not affected.

The version, download URL and SHA-256 are pinned in `packaging/python-runtime.txt`. The installer verifies the
checksum of the bundled archive; a tree without `runtime/` (a source checkout) downloads the pinned archive when
online. An upgrade that brings a new runtime replaces `/opt/veat/python` and rebuilds the virtualenv.

## Using it

1. **Projects › New project.**
2. **Data sources:** drop one RVTools or VEAT Collector export per vCenter. Import and analysis run in one transaction (seconds).
3. **Overview** for the headline numbers, then **Topology** to see the estate.
4. **Settings:** set the target vSphere release, the VCF 9.1.x release and your thresholds. Saving re-analyses.
5. **VCF 9.1 readiness:** work through *Clusters*, then *Automated checks*, then record the *Manual checklist*.
6. **VCF 9.1 import & convergence:** see which vCenter to converge and which to import, fix the failing checks, record the manual prerequisites.
7. **Cluster roles** and **Sizing:** tag the management cluster, then choose the VCF 9.1 deployment model, Supervisor size and add-ons.
8. **Report:** set *Prepared by*, then export the reporting bundle (presentation, workbook, CSV files).
9. **As-built:** import the SDDC Manager, NSX, VCF Automation, Avi, Protection and Recovery and Operations for logs exports with the vCenters, then download one Word document per VCF instance.
10. **Projects › Core calculation** (across projects): physical and licensed cores per customer and project, by ESX version.

## How results should be read

- **Utilisation is one sample.** RVTools records CPU and memory usage at the moment it ran. Allocation ratios,
  failure-tolerance maths and sizing use allocations and are stable; usage-based findings (hot hosts,
  right-sizing) are candidates to confirm against history in VCF Operations.
- **Compatibility has a confidence flag.** Every reference entry is `verified` (checked against the cited
  Broadcom source when the pack was built) or `indicative` (best knowledge). Confirm indicative entries, and
  exact server models, firmware and adapter part numbers, in the
  [Broadcom Compatibility Guide](https://compatibilityguide.broadcom.com/) — RVTools does not carry that detail.
- **Some prerequisites are invisible to RVTools:** vLCM images vs baselines, boot device, UEFI/TPM, NSX and
  Aria versions, Enhanced Linked Mode. They are in the manual checklist, not in the automated verdict.
- **Cluster verdicts count infrastructure blockers.** A VM-level blocker (for example a VLANCE adapter)
  stops that VM, not the cluster, so it is counted as remediation at cluster level.

## Performance

Measured on a 2-vCPU build container (Python 3.11, DuckDB 1.5) with generated exports:

| Export | Import | Analysis (165 rules) | Typical view | Networking | VCD tenants | Import & convergence | Reporting bundle | 100-row grid page |
|---|---|---|---|---|---|---|---|---|
| 1,500 VMs / 48 hosts / 3 MB | 1.2 s | 0.7 s | 20–50 ms | 0.1 s | 25 ms | 50 ms | 2 s (0.6 MB) | 30 ms |
| 20,000 VMs / 612 hosts / 40 MB (230,000 rows) | 8.0 s | 1.5 s | 35–70 ms | 0.2 s | 50 ms | 70 ms | 6.5 s (4 MB) | 40 ms |

Why it is fast: sheets are parsed by a Rust reader and bulk-loaded into a columnar engine; typing,
enrichment, every rule and every aggregate run as vectorised SQL inside DuckDB; grids page on the server;
the UI is 75 kB gzipped with per-page code splitting. Large workbooks are parsed by up to four worker
processes, so import time falls further on a 4-vCPU appliance.

## Architecture

```
browser ── HTTPS ──> uvicorn / FastAPI (one process, thread pool)
                       ├─ /api/auth, /api/projects, /api/system        SQLite: projects, sessions, settings
                       ├─ /api/projects/{id}/…  read models, grids     DuckDB: one file per project
                       └─ static UI (React, prebuilt)                  reference pack: versioned JSON
```

`backend/veat/rvtools` imports, `analysis/derive.py` builds the enriched tables, `analysis/rules.py`
holds the rule catalogue (one SQL query per rule), `analysis/queries.py` the read models, and
`analysis/grid.py` the generic grid. Details and extension points: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Security

- Single administrator; scrypt password hash; opaque server-side sessions in an HttpOnly, Secure,
  SameSite=Strict cookie; login throttling; cross-origin writes refused; strict Content-Security-Policy.
- HTTPS only. The service runs as an unprivileged account under systemd sandboxing and can write only to its data directory.
- All SQL identifiers coming from the browser are validated against the entity definitions and all values are bound parameters.
- RVTools exports contain host names, IP addresses and annotations. Treat `/var/lib/veat` as confidential and back it up accordingly.

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r backend/requirements.txt pytest httpx ruff   # 3.10+
cd frontend && npm install && npm run build && cd ..                     # UI into frontend/dist
cd backend && VEAT_DEV=1 python -m veat                                   # http://127.0.0.1:8443
cd frontend && npm run dev                                                # http://127.0.0.1:5173 (proxy to 8443)
cd backend && python -m pytest -q && ruff check .
scripts/build-release.sh                                                  # UI build + runtime + wheels + tarball
```

`VEAT_DEV=1` (or no `/etc/veat/veat.conf`) runs on 127.0.0.1:8443 over HTTP with data in `.veat-dev/`; the first
visitor sets the password. `scripts/build-release.sh` writes `veat-<version>.tar.gz` and
`veat-<version>.SHA256SUMS` next to the source folder (`OUT_DIR=` to change that).

A demo export with planted defects for every rule: `python scripts/gen_rvtools.py demo.xlsx --vms 1500`
(`examples/demo-rvtools-1500vms.xlsx` is one). It also carries four fictional VCD tenants on RUH-PROD-02 and a
few planted network conflicts (duplicate addresses, a stray address, an MTU mismatch, a VLAN that differs
between hosts). `--collector` writes it as VEAT Collector 1.7 does, with two Supervisors (classic NSX segments, and
VDS behind HAProxy on Kubernetes 1.29), the NIC model, vendor and PCI IDs, and GPUs (A100 vGPU hosts, a VDI cluster
on Tesla M10 vGPU with a few shared-graphics desktops, T4 and K80 cards in DirectPath I/O) and host disks for the memory tiering assessment (free 3.2 TB P5600 pairs on
RUH-PROD-01, HPE part numbers with no guide match on RUH-PROD-02, NVMe holding VMFS datastores on RUH-DB-01 and vSAN ESA
disks on RUH-MGMT-01, a read-intensive drive on JED-PROD-01, one JED-EDGE-01 host already tiering); every export lists
the NVMe adapters in vHBA; `--vpc` makes it a vCenter 9.0 with one Supervisor on NSX VPC networking,
an NSX project, two VPCs and IP blocks (`examples/demo-veat-collector-1500vms.xlsx` is one). `--vcd vcd.xlsx` also writes
the VEAT Collector 1.8 Cloud Director export of the four tenants, consistent with the vCenter export (same VMs and MoRefs):
Cloud Director 10.6.1.2, a shared Internet provider gateway and a dedicated MPLS VRF for nimbus-fintech (two exits, BGP),
routed, isolated and imported networks, a VDC group with a distributed firewall, NAT, IPsec, a load balancer, and planted
migration findings (IPv6, a custom port profile and ICMP in an edge firewall, a VM group, local-only users, fast
provisioning, a named disk, Container Service and Data Solutions plug-ins), with expiring certificates and a storage policy
at 93% (`examples/demo-veat-collector-vcd.xlsx` goes with `demo-veat-collector-1500vms.xlsx`). `--vcfops ops.xlsx` writes the
VEAT Collector 1.10.1 VCF Operations export of a VCF 9 fleet whose first instance has the demo vCenter as its management
domain: VCF Operations 9.1.1 with Fleet Lifecycle, ruh-vcf01 (VCF 9.0.1, a workload domain whose vCenter is not in the demo,
a domain not configured) and jed-vcf01 (VCF 9.1.0, degraded, no full backup, stale integration, a removed domain), with
components, appliances and ESX hosts behind 9.1.2, a failed import, an orange NSX Manager, a red ESX host and one in
maintenance mode, an adapter that cannot reach its target, expired ESX certificates and passwords, a failed auto renewal
and a non-compliant password policy (`examples/demo-veat-collector-vcfops.xlsx`). `--collector` exports also carry the VEAT Collector 1.11
configuration sheets (HA, DRS and EVC per cluster, rules and groups, vLCM images with one cluster not compliant and two on baselines, switch
NIOC and LACP, host NTP, DNS, syslog, SSH and lockdown with a host running SSH, an edge cluster without syslog and a certificate about to
expire, VMkernel services, LLDP neighbours, vSAN, storage policies, the vCenter appliance, roles, permissions and a host whose reverse lookup
fails). The six as-built demo workbooks (`examples/demo-veat-collector-{sddcm,nsx,vcfa,avi,recovery,logs}.xlsx`) were written by the
VEAT Collector 1.11.0 binary against its own product mocks (`source/tests/mock/mockapi.py` in the collector), named to fit the demo vCenter:
SDDC Manager ruh-sddc-manager with the management domain on vcsa01 and a workload domain not in the demo, NSX ruh-nsxmgr, Avi on that NSX,
Protection and Recovery paired with Jeddah, VCF Automation and Operations for logs.

### Layout

```
backend/     Python package (veat), tests, requirements.txt
frontend/    React + TypeScript UI (Vite); prebuilt into frontend/dist
packaging/   veat.service (systemd), veat.conf.template, python-runtime.txt (pinned Python)
scripts/     build-release.sh, gen_rvtools.py (synthetic RVTools generator), gen_rules_doc.py
docs/        ARCHITECTURE.md, REFERENCE-DATA.md, RULES.md, screenshots
examples/    demo RVTools and VEAT Collector exports; hcl/ sample Compatibility Guide exports
runtime/     CPython 3.14.8 standalone build (release bundle only)
wheels/      Python dependencies for that Python version (release bundle only)
install.sh   uninstall.sh   VERSION   CHANGELOG.md
```
