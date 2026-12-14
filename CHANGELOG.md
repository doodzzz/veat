# Changelog

## 1.13.0

**As-built documents per VCF instance, the VEAT Collector 1.11 sources, and the Inventory by data source**

Matches VEAT Collector 1.11.0, which adds six product workbooks (SDDC Manager, NSX Manager, VCF Automation, Avi Load
Balancer, VCF Protection and Recovery, VCF Operations for logs), 16 configuration sheets in its vCenter exports and six
more VCF Operations sheets.

* **Import**: each of the six product workbooks is a source of its own (`VEAT-Collector_<source>_export_…xlsx`), in the
  same project as the vCenter, Cloud Director and VCF Operations exports, or alone. The vCenter configuration sheets
  (vClusterConfig, vClusterRule, vClusterGroup, vClusterImage, vDSConfig, vDSTraffic, vHostConfig, vVmkService,
  vNicNeighbor, vSanCluster, vStoragePolicy, vCenterConfig, vCenterNode, vRole, vPermission, vDNS) and the VCF Operations
  collectors, management packs, licenses, authentication sources, outbound plug-ins and policies load with them. The
  schema of everything new is generated from the collector's own layout (`backend/veat/data/collector-layout.json`,
  from `veat-collector layout --all --json`), so VEAT reads exactly the headers the collector writes. Older exports
  import as before.
* **Plan › As-built** (next to Report): one **Word document per VCF instance**, a low-level design reference. VEAT
  groups the exports into instances and domains (an SDDC Manager export and its domains; a VCF Operations instance
  without one; a vCenter that no domain names as a vSphere environment) and places NSX, Avi and Protection and Recovery
  on their domain. Each document has the fleet services (VCF Operations, VCF Automation, Operations for logs), the
  instance (SDDC Manager, domains, clusters, hosts, networks, lifecycle and certificates), a chapter per domain
  (vCenter, clusters with HA, DRS, rules and vLCM images, ESX hosts, distributed switches, NIOC, port groups, VMkernel
  adapters and services, LLDP/CDP neighbours, vSAN, datastores, storage policies, roles and permissions, NSX fabric,
  edges, routing, networking, VPCs, security and operations, Avi, Protection and Recovery) and appendices of findings
  and DNS lookups, with what was not collected called out where it is missing. The page shows each instance's domains,
  which exports are there, the gaps and the document outline.
* **Inventory by data source**: Inventory has one sub-menu per data source in the navigation (vCenter, Cloud Director,
  VCF Operations, SDDC Manager, NSX, VCF Automation, Avi Load Balancer, Protection & Recovery, Operations for logs:
  the ones the project holds), and each page lists only that source's grids, in groups (vCenter: Inventory, Storage,
  Network, GPUs and the new Configuration group; NSX: Management, Fabric, Edges, Routing, Networking, Security,
  Operations; and so on). The long single list is gone. Every as-built sheet has its grid.
* **Rules**: 17 new checks. `NSX-`, `SDDCM-`, `VCFA-`, `AVI-`, `DR-` and `LOGS-HEALTH` turn each product's health sheet
  into findings; from the configuration sheets: SSH or the ESXi Shell running, hosts without remote syslog, lockdown
  mode off, clusters on vLCM baselines (also a VCF 9.1 readiness remediation item) or not compliant with their image,
  vSAN health not green, forward and reverse DNS that do not match (readiness remediation), no vCenter file-based
  backup, an expiring vCenter certificate, Network I/O Control off. 188 rules, 78 automated readiness checks.
* **Data sources** names every source kind and links to its inventory; the overview counts the as-built sources.
* `scripts/gen_rvtools.py --collector` writes the configuration sheets (with planted findings) and `--vcfops` the six
  new VCF Operations sheets; `examples/` gains the six as-built demo workbooks, written by the VEAT Collector 1.11.0
  binary against its product mocks, consistent with the demo vCenter.
* New dependency: python-docx 1.2.0 (in the offline wheelhouse).
* Engine 11 (projects are re-analysed when opened). 276 tests.

## 1.12.1

**Matches VEAT Collector 1.10.1: VCF Operations exports built from VCF Operations' own inventory**

VEAT Collector 1.10.1 was matched to a real VCF Operations 9.1.1. Its VCF Operations workbook changed: VEAT 1.12.0
imported it without an error but lost columns, missed one sheet and miscounted. This release reads it in full; 1.10.0
workbooks still import.

* **Import**: the 19th sheet, `vcfopsAdapterInstance` (what VCF Operations monitors and whether each adapter collects),
  and the new columns: Fleet Lifecycle errors, adapter and ESX host counts (vcfopsSite); SDDC Manager, its UUID, VCF
  version, health, workload domains and integration collection (vcfopsInstance); NSX Manager, vCenter and NSX versions,
  principal storage, management SSO domain, clusters, ESX hosts and versions, state in VCF, collection status
  (vcfopsDomain); domain, cluster, health and source (vcfopsComponent); cluster type, health, collection status, parts
  and source (vcfopsMgmtService). Renamed headers keep their 1.10.0 spelling as an alias: `Lifecycle status` (was
  `Status`, so the SDDC Lifecycle check fired on neither), `Adapter instance` (was `VCF integration`).
* **Components, appliances and ESX hosts**: 1.10.1 lists the SDDC Manager, vCenter, NSX Manager and vSAN that
  Infrastructure Health monitors and every ESX host among the components. VEAT now tells them apart: component counts,
  "components behind" and the fleet topology no longer include the hosts, a domain's appliances show on the domain, and
  only Fleet Lifecycle's own status counts as "not running" (1.12.0 would have flagged every host and appliance).
* **Versions without Fleet Lifecycle**: when Fleet Lifecycle gives no release list, appliances and components are
  compared with the release number only if they carry the VCF version (vSAN and products with their own numbering are
  not compared); appliances use the release list's vCenter, NSX and SDDC Manager entries when there is one. The
  instance's release comes from its VCF version. ESX hosts are compared too, one finding per domain.
* **Fleet topology**: without a vCenter export of a domain, its clusters and hosts come from the ESX hosts VCF
  Operations reports (coloured by their state and health); the domain shows its vCenter and NSX versions; the fleet
  shows Fleet Lifecycle errors.
* **Rules**: six new `VCFOPS-*` checks: component and appliance health, ESX host state (disconnected, maintenance, red
  or orange), instance and domain health, Fleet Lifecycle answering with errors, adapter instances that report a
  problem or stopped collecting, ESX hosts behind the target release (also a VCF 9.1 readiness review item). 171 rules
  in all, 76 automated readiness checks.
* **Explore › VCF Operations**: health and SDDC Manager per instance, versions and ESX hosts per domain, an ESX hosts
  view and a health column for components and management services, an Adapters & inventory tab, and a banner when
  Fleet Lifecycle answered with errors. **Inventory**: the adapter instances grid. **Reports**: ESX host and adapter
  CSVs and workbook sheets, the new columns, and the slide counts hosts from VCF Operations.
* `scripts/gen_rvtools.py --vcfops` writes the 1.10.1 layout (header for header what the collector writes), and
  `vcfops_lab_book()` a workbook shaped like the real lab (Fleet Lifecycle failing, one instance, one management
  domain). Checked against a replay of that lab's answers through the VEAT Collector 1.10.1 binary.
* A VEAT Collector 1.10.1 export that VEAT 1.12.0 imported lacks those columns (1.12.0 dropped them at import): the VCF
  Operations page says so and asks to import it again.
* Fix: a project with only a VCF Operations or Cloud Director export (no vCenter export) builds its reporting bundle and
  presentation again; an empty chart on the estate slides failed them.
* Engine 10 (projects are re-analysed when opened). 266 tests.

## 1.12.0

**VCF Operations exports as a data source, the VCF fleet topology, and versions against the target release**

* **Import**: the VEAT Collector 1.10 VCF Operations workbook (18 `vcfops…` sheets, VCF Operations 9.1 or later) is a
  source of its own, in the same project as the vCenter and Cloud Director exports, or alone. Its warning windows
  (certificates, passwords) are read from the export. A file that mixes the sheets of two kinds is refused.
* **Explore › VCF Operations** (next to Cloud Director, shown when a VCF Operations export is imported): the fleet
  (VCF Operations and Fleet Lifecycle versions, upgrades offered, node services, management services, what needs
  attention), instances and domains (each domain with the vCenter export it matches, its clusters, hosts and VMs),
  components and versions (fleet and instance components and nodes against the target release's bill of materials,
  management services, release versions), certificates and passwords with their expiry state, certificate authorities,
  password policies and compliance, the VCF integration's inventory, and the findings (VEAT's and the collector's).
* **Topology › VCF Operations**: a second tab on the Topology page draws the fleet: VCF Operations → VCF instances →
  management and workload domains → clusters → hosts, with clusters and hosts from the domains' vCenter exports;
  fleet and instance components and the hosts open on demand; hover or select a box to follow its chain.
* **Versions**: every component is compared with the bill of materials of the project's target VCF release (9.1.2 by
  default), from Fleet Lifecycle's own release list, else with the release number.
* **Rules** (reference pack 2026.12.5, `vcf.vcf_operations`): 17 `VCFOPS-*` checks — expired and expiring certificates
  and passwords, failed auto renewals, password policy compliance, components and nodes not running, failed imports,
  management service certificates, VCF Operations services, Fleet Lifecycle down, SDDC Lifecycle not healthy, no
  scheduled backup, stale VCF integration, domains not configured or without a vCenter export, components behind the
  target release (also a VCF 9.1 readiness review item). 165 rules in all, 75 automated readiness checks.
* **vCenter link**: the convergence page marks a vCenter that VCF Operations lists as a domain of a VCF instance (it is
  upgraded with its instance, not converged or imported); Cluster roles shows each cluster's VCF domain and suggests
  Management for the cluster running an instance's SDDC Lifecycle.
* **Inventory**: 17 VCF Operations grids. **Reports**: seven bundle CSVs, six workbook sheets and one slide.
* **Cloud Director**: the VCF Automation tab no longer cites the external connectivity blog series; the connectivity
  suggestions are named for what they do (Default Outbound NAT, public subnets, advertised private subnets, one
  connection per exit), and the source is gone from the reference pack and the docs.
* Fix: a Cloud Director or VCF Operations source no longer appears as a vCenter on the convergence page.
* `scripts/gen_rvtools.py --vcfops PATH` writes a VCF Operations export consistent with the vCenter demo
  (`examples/demo-veat-collector-vcfops.xlsx`).
* Engine 9 (projects are re-analysed when opened). 263 tests (new `test_vcfops.py`).

## 1.11.0

**Cloud Director exports as a data source, tenant topologies, and each tenant's VCF Automation counterpart**

* **Import**: the VEAT Collector 1.8 Cloud Director workbook (48 `vcd…` sheets) is a source of its own, in the same
  project as the vCenter exports (or alone). A file is either a vCenter or a Cloud Director export; importing the
  same Cloud Director again replaces it. Each Cloud Director VM is joined to its vCenter VM by MoRef, else by its
  name in vCenter, through the vCenter registered in Cloud Director (instance UUID, else URL host, else name).
* **Explore › Cloud Director** (shown when a Cloud Director export is imported; replaces *VCD tenants* inferred from
  vCenter names): organizations with their verdict, compute and storage (provider VDCs, Org VDCs, storage policies,
  hosts, datastores), networking (provider gateways, IP Spaces, edge gateways, networks, NAT, firewall, IPsec,
  routes, load balancer), policies and roles, cells, certificates and plug-ins, the migration to VCF Automation per
  organization, and health.
* **Organization page**: a **tenant topology** of provider gateways → edge gateways → Org VDCs and VDC groups →
  networks → vApps → VMs (vApps and VMs collapsed, open per node or all at once; hover or select a node to
  highlight its chain; a drawer with the node's details), and tabs for Org VDCs, networks, edge services, vApps and
  VMs (with the vCenter cluster and its VCF 9.1 readiness), catalogs, identity and migration checks.
* **VCF Automation** tab per organization, after the VCF Automation 9.1 Migration Tool: the equivalent All Apps
  organization as a diagram (external connections → transit gateways → VPCs → subnets → vSphere Namespaces), the
  object mapping (carried by the tool, partly, to verify, to rebuild, none), the gaps, region quotas, transit
  gateways (centralized or distributed, and why), subnets with their type, namespaces, IP blocks, content libraries,
  security and identity, and the suggested external connectivity design (dedicated or shared exit, Default
  Outbound NAT, Private-TGW advertisement, several exits).
* **Rules** (reference pack 2026.12.4, `vcf.vcfa_migration`): 14 Cloud Director health rules (`VCD-*`: cells,
  vCenter and host state, datastore free space, storage policy limits, disabled or unrealised objects, leases,
  certificates, edge cluster load, IP Space usage, VMs not found in vCenter) and 17 migration checks (`VCFA-*`:
  Cloud Director 10.6.2, NSX-V, provider VDCs on one NSX Manager across vCenters (KB 451182), extensions on request
  only, edge firewall rules the migration skips (IPv6, custom port profiles, non-L4 services), firewall groups,
  distributed firewall, edge services, isolated and imported networks, VDC groups across regions, fast
  provisioning, local users, sub-providers, named disks). 148 rules in all, 74 automated readiness checks.
* **Inventory**: 47 Cloud Director grids. **Reports**: eleven bundle CSVs, five workbook sheets and two slides.
* `scripts/gen_rvtools.py --vcd PATH` writes a Cloud Director export consistent with the vCenter demo
  (`examples/demo-veat-collector-vcd.xlsx`).
* Engine 8 (projects are re-analysed when opened). 251 tests (new `test_clouddir.py`).

## 1.10.0

**NVMe Memory Tiering assessment, the vSAN SSD and Memory Tiering lists, and an About page**

* **Explore › Memory tiering** (next to GPUs): can each cluster turn on NVMe Memory Tiering with the NVMe devices its
  hosts already have? Rules from Broadcom's vSphere 9.1 *Memory Tiering over NVMe* documentation (reference pack
  2026.12.3, `vcf.memory_tiering`):
  * **Hardware**: per host, a local NVMe device that vSAN, a VMFS datastore or ESX does not use (or whose partitions
    can be deleted), on the Compatibility Guide's Memory Tiering list for the target release, at least DRAM x the
    ratio in size (the tier is capped at 4 TB); persistent memory blocks; one device only is noted (VCF 9.1 mirrors
    two in software, 9.0 needs a RAID controller); ESX below 9.0 is noted (the VCF upgrade brings it).
  * **Workload fit**: active memory against Broadcom's 50% of DRAM, and the running VMs that stay in DRAM (Fault
    Tolerance, latency sensitivity high, DirectPath I/O, vGPU, more than 512 GB and 64 vCPUs).
  * **Capacity gain**: DRAM + NVMe tier at the chosen DRAM : NVMe ratio (25-400%, default 1 : 1), the vRAM each
    cluster could run with the project's HA host failures, within the active-memory guideline and without overcommit,
    and the gain over today.
  * Verdict per cluster (ready, review, partly ready, not ready) and host; tabs for clusters (with a drawer), hosts,
    NVMe devices, VMs kept in DRAM, and how it is judged with the sources. CSV on every table; workbook sheets
    *Memory tiering* and *Host disks*; bundle CSVs `memory-tiering-clusters`, `-hosts`, `-nvme-devices`, `-dram-vms`.
* **VEAT Collector 1.7 host disks**: the new vHostDisk sheet (every local disk and NVMe device: size, transport,
  adapter, partitions, what uses it, VMFS datastores, vSAN role, memory tier) and the vHost memory tiering columns
  are imported. Inventory › Storage › **Host disks & NVMe**. RVTools and older collector exports list the NVMe
  adapters only (vHBA): the page says so and treats size and use as unknown.
* **Update HCL** takes two more of the guide's exports: **vSAN SSD** and **Memory Tiering** (samples for ESXi 9.1 +
  9.0 in `examples/hcl/`). Host disks are matched by model (SED / FIPS variants of the same drive included, else
  product code with the same capacity and duty); a drive on the vSAN SSD list but not on the Memory Tiering list is
  *not listed* for tiering. Exports in "ESXi 9.0 (vSAN 9.0)" form are read as 9.0.
* **Administration › About** (also in the user menu): version, "VEAT is Designed and Maintained by (Abdullah)²" with
  the AA2 picture at its own 96 x 96 size, and the third-party licences, as in VEAT Collector.
* The demo generator writes host disks for every cluster (and NVMe adapters in vHBA for RVTools exports too).
* Engine 7 (projects are re-analysed when opened). 238 tests (new `test_memtier.py`).

## 1.9.0

**VCF 9.1.2 (GA 24 November 2026) as a target, and what it changes for convergence, import and sizing**

* **Reference pack 2026.12.2.** VCF 9.1.2 is added to the releases and is the default target. Projects on the previous
  default (9.1.1) move to 9.1.2 and are re-analysed; projects set to 9.1.0 keep it. The target can be changed under
  Settings, VCF 9.1 readiness or VCF 9.1 import & convergence.
  New builds for the back-in-time and build checks: ESX 9.1.2.0, 9.1.1.0100, 9.0.2.0200, 8.0 U3m and U3sm; vCenter
  9.1.2.0, 9.1.1.0100/0200, 9.0.2.0200/0300 and 8.0 U3m (KB 326316, 9.1.2 Bill of Materials).
* **VCF 9.1 readiness.**
  * The Supervisors on vCenter 9.1.2 support Kubernetes 1.33–1.35 (Supervisor 9.1.2 release notes): the window
    check and the convergence check follow it.
  * The KB 455737 vLCM database item is shown only for 9.1.0 and 9.1.1 targets.
  * A new 9.1.2 checklist item covers the vCenter 9.1.2 file-based backup format: zstd `.zst.bin` files,
    AES-256-GCM encryption, and server identity checked on new schedules.
* **Import and convergence.**
  * 9.1.2 converges and imports hosts with several management and vMotion VMkernel adapters (at least one of
    each). For 9.1.0 and 9.1.1 several vMotion adapters still fail, and the check names 9.1.2 as the way out.
  * New check: every host needs a management and a vMotion adapter.
  * New *Management VLAN* check: it lists the management VMkernel VLANs, and from 9.1.2 the vCenter may stay on
    a VLAN other than the VCF management VLAN.
  * Back-in-time:
    * vCenter 8.0 U3m and 9.0.2.0200 block 9.1.1 and are accepted by 9.1.2 (VMSA-2026-0009 Q&A).
    * 9.1.1 accepts 8.0 U3j and U3k (KB 454369), which were shown as unconfirmed before.
    * Importing an 8.0 U3 vCenter or host is not subject to back-in-time, because import does not upgrade them
      (KB 450972).
  * The management-domain capacity check now warns when the cluster fits the management components without
    Broadcom's 20% free-capacity reserve; the VCF Installer warns in that case.
  * The page shows what the target release changes, and links the VCF Installer 9.1.2 release notes.
* **Sizing.**
  * The fleet sizing models are Broadcom's for VCF 9.1.1 and later. VCF 9.1.2 did not change them: one Planning
    and Preparation Workbook covers 9.1.1 and 9.1.2.
  * The Small high-availability model is marked *VCF 9.1.1+*. It is flagged on Sizing and in convergence for a
    9.1.0 target (KB 452952).
  * vSAN overhead now defaults to *by cluster size*, as the 9.1.2 workbook sizes it:
    * vSAN ESA: RAID-5 (2+1) up to five hosts (×1.5), RAID-5 (4+1) with six (×1.25), RAID-6 from seven (×1.5).
    * vSAN OSA: RAID-1 up to four hosts (×2), RAID-5 (3+1) from five (×1.33).
    * A fixed factor is still available. Sizing forms saved with the old fixed 1.5 default switch to the new
      default.
  * The VCF Management Services worker sizes in the component lists now follow the 9.1.1+ models (Small 10 vCPU /
    16 GB, Medium 12 vCPU / 24 GB, Large 16 vCPU / 32 GB). The model totals were already Broadcom's 9.1.1 figures.
* 226 tests (new `test_vcf912.py`).

## 1.8.0

**GPUs and the physical NICs from VEAT Collector 1.6**

* **Import**: the two new VEAT Collector 1.6 sheets, **vHostGPU** (every physical GPU of every host: PCI address,
  model, vendor, VID/DID/SVID/SSID, active and configured graphics type, memory, passthrough state, SR-IOV VFs, the VMs
  on it, assignment policy and the host's vGPU profiles) and **vVMGPU** (every GPU device of every VM: vGPU with its
  profile and vMotion support, DirectPath I/O, Dynamic DirectPath I/O, shared graphics/vSGA with renderer and 3D
  memory), and the six new **vNIC** columns: the physical adapter's **Model**, **Vendor**, **VID**, **DID**, **SVID**,
  **SSID**. RVTools exports have none of these and nothing changes for them.
* **Explore › GPUs** (shown when an export has GPU data): physical GPUs, GPU memory, how the GPUs are used (vGPU,
  shared graphics, DirectPath I/O, not in use), VMs with a GPU and those that cannot be live-migrated, the GPU models
  with their Compatibility Guide status, every host GPU (click one for its details and the VMs on it), every VM GPU
  device, and the vGPU profiles in use. The overview gets a GPUs tile.
* **Inventory**: *Physical NICs* now shows the adapter model, vendor and PCI IDs (VID:DID SVID:SSID, plus each ID as
  its own column) and the Compatibility Guide status for the target and for VCF 9.1; *Storage adapters* shows the
  Compatibility Guide status too. New **GPUs** group with *Host GPUs* and *VM GPUs*. The hosts grid can show NIC
  models, GPUs, GPU models and how they are used; clusters their GPUs; VMs their GPU.
* **Cluster pages**: a *Physical adapters* card (every NIC and HBA of every host with model, vendor, PCI IDs, driver,
  speed or type and HCL status) and a *GPUs* card; the hosts table shows each host's GPUs. The topology host drawer
  shows the NIC models and the GPUs.
* **Compatibility Guide matching**:
  * NICs are matched by model and vendor. vSphere's own device names are matched to the guide's names without the
    trademark signs and the leading vendor word ("Ethernet Controller X710 for 10GbE SFP+" = "Intel(R) Ethernet
    Controller X710 for 10GbE SFP+"), and among several entries the chip vendor's own come before OEM-branded ones.
  * The guide's IO Devices export has no PCI IDs. A list that adds VID, DID, SVID and SSID columns is matched by PCI
    IDs first (exact, then any subsystem).
  * Host GPUs are matched by PCI device ID against the GPUs list's Device ID column (the vendor ID must agree; where
    one ID is listed for several models, the model name picks), else by the model in vSphere's device name
    ("GA100 [A100 PCIe 80GB]" → A100). VM GPUs by device ID or vGPU profile.
  * Compatibility › Compatibility Guide: the *GPUs* view now lists the hosts' physical GPUs; VM class vGPU profiles
    have their own view. I/O devices show vendor and PCI IDs.
* **Rules** (117 in total, 57 VCF 9.1 checks): the HCL GPU rules (not listed for the target, not listed for ESXi 9.1,
  No HCL Match) now cover the hosts' physical GPUs. New **VM-GPU-PINNED** (health; VCF 9.1 *review*): a VM holding a
  GPU through DirectPath I/O, or a vGPU without vMotion support, cannot be vMotioned, so every host remediation needs
  it shut down.
* **Reports**: workbook sheets *Host GPUs*, *VM GPUs*, *Physical NICs* and *HCL host GPUs*; *HCL IO devices* gains
  vendor and PCI IDs. Bundle CSV files `gpus-hosts`, `gpus-vms`, `inventory-physical-nics` and `hcl-host-gpus`.
* Projects are re-analysed when opened. Exports imported by an earlier release did not keep the GPU sheets or the new
  vNIC columns: import the VEAT Collector 1.6 workbook again (re-importing a vCenter replaces its data).
* The demo generator writes the VEAT Collector 1.6 layout with `--collector` / `--vpc`: NIC models and PCI IDs, A100
  vGPU hosts, a VDI cluster on Tesla M10 vGPU with a few shared-graphics desktops, and T4 and K80 cards in DirectPath
  I/O (`examples/demo-veat-collector-1500vms.xlsx` is regenerated).

## 1.7.0

**Administration › Update HCL (offline Broadcom Compatibility Guide data)**

* A new page under Administration takes the Broadcom Compatibility Guide's own *Export to CSV* for four categories:
  **Systems / Servers**, **CPU Series**, **IO Devices** and **GPUs**. There is one upload per category, and an upload
  replaces that category for every project. Each category shows its entries, releases, file and upload time; the
  uploaded lists can be searched and filtered by release, with CSV export. Remove a list to go back to the built-in
  rules.
* The file is read as the guide writes it: an unquoted header, quoted values with unescaped quotes, list values on
  separate lines, and every comma inside a value written as a line break (so "Gold 6100/5100, Silver 4100" arrives on
  two lines and is put back together). A file re-saved by a spreadsheet works too. A file uploaded under the wrong
  category is refused with the right one named.
* A fresh install starts with no lists. `examples/hcl/` holds today's exports for ESXi 9.1 and 9.0 to upload.

**The Compatibility Guide decides**

* **Servers**: matched on vendor (Dell Inc. = Dell, HP = Hewlett Packard Enterprise, Fujitsu = Fsas Technologies …),
  model (Lenovo machine types and Cisco UCSC-/UCSB- naming normalised) and the host's CPU series, because the guide
  certifies a model per CPU series.
* **CPUs**: the host CPU model is mapped to its CPU series from the model number (Gold 6338 → Gold 6300/5300 Ice Lake,
  Gold 6348H → Cooper Lake, EPYC 7402 → 7002 series, Xeon 6787P → 6500P/6700P, E-2288G → E-2200 8-core …). A matched
  CPU sets the host's CPU support everywhere (topology colours, compatibility, readiness, capacity, sizing); a server
  listed with the "VCF Supported. Confirm w/Vendor" note (KB 428874) is *deprecated*: supported, confirm with the vendor.
* **I/O devices**: HBAs by their model (vHBA Model) and NICs by theirs (the vNIC Model column that VEAT Collector
  writes; RVTools has none), first by exact name, then by model code (X710, E810, BCM57414, QLE2692, ConnectX-5 …),
  only against network rows for NICs and storage rows for HBAs. A matched adapter no longer gets the driver-name rules.
* **GPUs**: through the vGPU profiles of VM classes (grid_a100-8c → A100), with the Supervisors whose namespaces use them.
* Anything a list does not cover is reported as **No HCL Match** (review) and keeps VEAT's built-in rules.
* 11 new rules (116 in total): server, adapter and GPU not listed for the target release (Compatibility) and for ESXi
  9.1 (VCF 9.1 readiness: server and adapter *blocker*, GPU *remediate*); server certified with a confirm-with-vendor
  note (*review*); No HCL Match for servers, CPUs, adapters and GPUs (*review*).
* **Compatibility**: a *Compatibility Guide* tab (servers, CPUs, I/O devices, GPUs, each with its guide entry, how it
  matched and its status for the target and for VCF 9.1); the CPU tab shows the HCL status, and the guide sets the
  per-release columns it covers.
* **Reports**: workbook sheets *HCL servers* and *HCL IO devices*; bundle CSV files `hcl-servers`, `hcl-cpus`,
  `hcl-io-devices`, `hcl-gpus` when the lists are loaded.
* Projects are re-analysed the next time they are opened after a list is uploaded, replaced or removed.

**Other**

* vNIC accepts a `Model` column (also `NIC Model`, `Device Model`); the demo generator writes it in `--collector` mode.

**Upgrade**: `sudo ./install.sh --upgrade` from the new folder (`--offline` without internet). Projects are re-analysed
the first time they are opened. Upload the lists under Administration › Update HCL.

## 1.6.0

**vSphere Supervisors and NSX VPCs (VEAT Collector 1.3 exports)**

* VEAT Collector 1.3 adds eleven sheets read from vCenter's vSphere Automation API: vSupervisor, vSupervisorNet,
  vSupervisorService, vNamespace, vVMClass, vZone, vNSXProject, vVPC, vVPCSubnet, vVPCProfile and vIPBlock. VEAT
  imports them from workbooks and from ZIPs of CSV files. RVTools exports do not have them and are not reported as
  incomplete for it.
* **Explore › Supervisors & VPCs** (shown when an export carries the sheets):
  * Supervisors with their clusters or zones, state, Kubernetes version and the versions vCenter offers, control
    plane size, networking (VDS, NSX segments or NSX VPC), load balancer, control plane and workload addresses and
    usage. Click one for the full detail: API endpoint, DNS names, Service, Pod, ingress and egress CIDRs, NSX
    project and tier-0, storage policy, content libraries, its networks, namespaces and services.
  * Workload networks, vSphere Namespaces (usage against their limits, namespaces without limits, errors),
    Supervisor Services (installed and desired versions), VM classes, vSphere Zones, NSX projects, VPCs, subnets and
    connectivity profiles, NSX IP blocks with their usage, and every IPv4 range the Supervisors and VPCs use.
  * Banners for a Supervisor whose Kubernetes version is outside what the chosen 9.1.x vCenter supports, HAProxy
    load balancers and classic NSX segment networking. CSV on every table.
* **Health findings**: 11 new rules (105 in total). The Supervisor is not running; its Kubernetes is not ready; it
  sits behind HAProxy (deprecated in VCF 9.0, KB 420255); it runs on classic NSX segments (the vSphere Client in 9.1
  no longer deploys those); a Kubernetes update is waiting; a vSphere Namespace is in error or has no resource limits;
  a Supervisor Service is not at its desired version; an NSX IP block is 80% (95%: high) used.
* **VCF 9.1 readiness** (48 automated checks): the Supervisor checks above, plus the Kubernetes window of the chosen
  release. vCenter 9.1.0 supports Supervisor Kubernetes 1.30 to 1.32 and 9.1.1 supports 1.32 to 1.34. A Supervisor
  below the window must be upgraded before vCenter (remediate). One above it cannot be downgraded, so that release is
  blocked. Supervisor findings count against the clusters the Supervisor runs on. Three manual checks appear when a
  Supervisor is present: the vLCM database check of KB 455737, ClusterClass 3.6.0 before the Supervisor upgrade, and the
  upgrade order (KB 443649).
* **Import & convergence**: Supervisors running and ready, on a supported load balancer and on a Kubernetes version
  the 9.1 vCenter supports. A Supervisor does not stop convergence or import (both list Supervisor clusters as
  supported); these are review items.
* **Networking**: the Supervisor and VPC ranges appear under IP ranges (a new *Supervisors & VPCs* filter) and are
  checked against each other, the VM subnets, the VLAN ranges and the VMkernel subnets and addresses. Conflicts: ranges
  of one Supervisor that overlap each other, two Supervisors of the same vCenter sharing a routed, workload or control
  plane range (a warning across vCenters), a control plane address on a VMkernel adapter, an IP block 95% used.
  Warnings: a routed range (ingress, egress, load balancer VIPs, external IP block) inside a subnet in use, a Service
  CIDR on a VMkernel subnet, an IP block 80% used. An internal range (Pod or Service CIDR, VPC private CIDR) over a
  subnet in use, or a workload network on a VMkernel subnet, is reported as information.
* **Sizing and convergence**: the Supervisor control plane size now defaults to *as found*, the size of the
  Supervisor already running on the management cluster; when there is none, the reference default (Small) applies.
  Convergence uses the Supervisor on each vCenter's own management cluster.
* **Topology and cluster pages**: a Supervisor label on each cluster that runs one (Kubernetes version, warning
  shape when it is not healthy), linking to the new page. The overview shows a Supervisors tile.
* **Reports**: a Supervisor slide in the presentation (when present), Supervisors, vSphere Namespaces, Supervisor
  Services, NSX VPCs and NSX IP blocks sheets in the workbook, and ten more CSV files in the bundle.
* The manual checklist links each item to its reference.
* Reference data 2026.12.1: Supervisor release notes, KB 420255, 428824, 443649, 455737, the VCF Upgrade Planner
  and the Kubernetes window per 9.1.x release.
* `scripts/gen_rvtools.py --collector` and `--vpc` write VEAT Collector 1.3 demo exports;
  `examples/demo-veat-collector-1500vms.xlsx` is one.

**Upgrade**: `sudo ./install.sh --upgrade` from the new folder (`--offline` without internet). Projects are
re-analysed the first time they are opened. Earlier releases skipped the Supervisor sheets: re-import a VEAT
Collector 1.3 export to see its Supervisors and VPCs.

## 1.5.0

**New look: VMware Cloud Foundation Operations (Clarity)**

* The web UI now looks like VCF Operations, the same design as VEAT Collector: the Clarity design system's
  colours, spacing and type (Clarity City), Clarity icons and status shapes.
  * A dark header across the top with the VEAT mark, the version, a light / dark switch and the user menu
    (System, theme: match the browser / light / dark, third-party licences, sign out).
  * A light vertical navigation with section titles and a blue bar on the current page; the project's name and
    customer at the top of a project's menu.
  * Clarity buttons, underlined form fields, tabs, button groups, labels, alerts, cards and tables (tinted
    headers), in light and dark themes. The theme follows the browser until one is chosen.
  * A new sign-in page, laid out like VEAT Collector's.
* Everything is served by the appliance (fonts and icons included); nothing is loaded from the internet. The
  Clarity (MIT) and Clarity City (SIL OFL 1.1) notices are at `/LICENSES.txt` and in the user menu.

**VEAT Collector exports**

* A ZIP of VEAT Collector CSV files (`VEAT-Collector_tab<sheet>.csv`, as written with `--csv`) imports like a
  ZIP of RVTools CSV exports. VEAT Collector workbooks already imported.
* *Data sources* shows which tool wrote each export: *Exported with* reads "VEAT-Collector 1.2.0" or
  "RVTools 4.7.1.4" (the column was called *RVTools*). The presentation's data-sources table does the same.
* The export time is also read from the `xlsx creation datetime` column of vMetaData (VEAT Collector, and
  RVTools workbooks that use that column name), so snapshot ages and the "exported" dates use the time of the export
  instead of the import. A workbook date is kept to the second.
* Projects from earlier releases gain the new metadata columns on their next import; nothing else changes.

**Fixed**

* On an installed appliance the browser tab icon (and any other file at the top of the UI folder) was answered
  with the page itself, because the UI is reached through the `/opt/veat/current` link. Those files are served again.

**Upgrade**: `sudo ./install.sh --upgrade` from the new folder (`--offline` without internet). No re-analysis is
needed. Re-import an export to show its tool and export time if they were missing.

## 1.4.0

**vSphere core calculation (Projects › Core calculation)**

* A new page next to *Projects* (also linked from every project's menu) that adds up cores across all projects:
  * **Physical cores** as RVTools reports them, and **licensed cores** with the 16-core minimum per CPU of
    per-core subscriptions (a host with two 12-core CPUs counts 24 physical and 32 licensed).
  * **Per customer** and **per project**, each split by **ESX major version** (6.5, 6.7, 7.0, 8.0, 9.0 …) with
    a total, so a project with mixed hosts shows a sum for every version.
  * Filter by customer or by project (the filter is kept in the address, so a filtered view can be bookmarked).
    The tiles and the *Cores by ESX version* table follow the filter.
* Customers are grouped by the *Customer* field of the projects, ignoring case and extra spaces ("Demo Bank"
  and "demo  bank" are one customer). Projects without a customer are grouped under *No customer*.
* When the same host (vCenter + host name) is in several projects of one customer, for example a re-assessment
  of the same vCenter, the customer total counts it once, from the most recent export; project totals count
  every host of the project. The page says how many host records were counted once.
* *Hosts* tab: every host record behind the totals (customer, project, vCenter, cluster, ESX version and
  release, CPUs, cores per CPU, physical and licensed cores, whether it counts in the customer total, maintenance
  mode, CPU model, export date), filterable by ESX version and by counted / superseded. Every table exports to
  CSV.
* Hosts in maintenance mode are counted; hosts without CPU data in the export count as 0 and are flagged.
* Fast with many projects: each analysis copies the hosts' CPU facts into the appliance database, so the page
  does not open every project. Projects from earlier releases are read once on the first visit.

**Upgrade**: `sudo ./install.sh --upgrade` from the new folder (`--offline` without internet). No re-analysis is
needed.

## 1.3.1

**Number fields can no longer break a page**

* Sizing: typing a value outside the allowed range (for example a vCPU : pCore ratio of 0) used to send it to the
  server, which refused it; the page was replaced by the error and, because the form is remembered in the
  browser, stayed that way after a reload. Now every number field checks what you type: a value that is empty,
  not a number, out of range, or a fraction where a whole number is needed is outlined in red with the allowed
  range and is never applied. Leaving the field (or Enter) puts the last valid value back and says so; Escape
  does the same silently. The browser's spinner arrows stop at the limits.
* A sizing form remembered by an earlier release is checked field by field when the page opens: anything the
  server would refuse falls back to its default (project default for the capacity rules), so a page left broken
  by 1.3.0 opens normally after the upgrade.
* If a sizing request still fails, the form and the last result stay on screen with the error above them and a
  *Reset the sizing inputs* button.
* The same protection on the project settings thresholds (whole numbers only for host failures, snapshot age,
  hardware version, uptime and certificate days; the server also rounds and clamps them), and on the remembered
  choices of the Networking (subnet prefix) and VCF 9.1 import & convergence (model, Supervisor size) pages.
* The sizing overrides accept the same ranges as the project settings they override (vCPU : pCore 0.5 – 50,
  vRAM : RAM 0.1 – 10, datastore fill 1 – 100 %), so a project default is always accepted. The API returns
  the ranges with every sizing result.
* Error messages from the API name the field (for example *cpu ratio: Input should be greater than or equal to
  0.5*).

**Upgrade**: `sudo ./install.sh --upgrade` from the new folder (`--offline` without internet).

## 1.3.0

**VCF 9.1 import and convergence (Analyse › VCF 9.1 import & convergence)**

* A new page next to *VCF 9.1 readiness*. For every vCenter in the project it evaluates both ways into VCF 9.1
  side by side: **converge** (VCF Installer turns the vCenter and all its clusters into the management domain
  of a new VCF instance) and **import** (VCF Operations adds them to an existing fleet as a workload domain),
  with a verdict per path (*fix first*, *review*, *ready*) and the recommended path for each vCenter.
* Up to 22 automated checks, each with a status per path, the affected objects and what to do: vCenter release
  (8.0 U3 for convergence, 8.0 U3a for import; which 8.0 U3 patches VCF 9.1.0 and 9.1.1 accept, KB 450972;
  builds newer than the target release are refused), ESX 8.0 U3 on every host and the back-in-time rule,
  distributed switches 8.0 or later, every VMkernel adapter on the VDS, static VMkernel addresses, one VMkernel
  adapter per traffic type, hosts and vCenter named by FQDN (no capitals for import), DRS fully automated,
  a datastore shared by every host of each cluster, vVols, where the vCenter VM runs, vCenter HA and SDDC
  Manager VMs, existing NSX, Supervisor clusters, standalone hosts, 10 GbE uplinks, duplicate network names
  in a datacenter (KB 448501), management-domain host count (3 with vSAN / 2 with external storage for the
  simple model, 4 for high availability) and room for the VCF management components on the management-domain
  cluster for the chosen model and Supervisor size, and whether the hosts can run ESX 9.1 afterwards.
* Per-cluster status, and a manual checklist (ELM, vLCM images, vCenter HA adapter, SDDC Manager, NSX version
  and FQDNs, DNS, SSH and ports, vSAN space efficiency, installer bundles, cluster placement and SSO domains)
  recorded with the project. Every table exports to CSV.

**Supervisor control plane in the management sizing**

* The VCF management components now include the vSphere Supervisor control plane: one VM in the simple model,
  three in the high-availability models (one per host), Tiny / Small / Medium / Large (default Small, 4 vCPU /
  16 GB / 32 GB per VM), or *Not deployed*. It is added on top of Broadcom's model totals, counts towards the
  host spread and shows as its own row in the components table.

**Reporting bundle (Report › Reporting bundle)**

* One ZIP with an **executive presentation** (.pptx), the **Excel workbook**, about 35 **CSV files** (one per
  area: health findings, VCF 9.1 readiness clusters / hosts / findings / checks / manual checklist, import and
  convergence vCenters / checks / clusters / manual checklist, CPU, device and guest OS compatibility, ESXi
  upgrade paths, capacity, right-sizing, licensing, cluster roles, management sizing per model, VMware
  components, VLANs, port groups, IP ranges, VMkernel networks, network conflicts, VCD tenants / Org VDCs / VMs
  when enabled, host and VM inventory) and a **README** that indexes every file.
* The presentation: title, executive summary, estate at a glance, capacity, compatibility, VCD tenants (when
  enabled), VCF 9.1 readiness, import and convergence, health, networking, management sizing, recommended next
  steps and a five-step roadmap, then an appendix (clusters, import and convergence checks per vCenter, VCF 9.1
  checks with findings, method and data sources). Slide titles state the finding; charts and tables are native
  and editable; speaker notes carry the detail. Neutral design with the project and customer names.
* *Prepared by* (new project setting, also on the Report page) appears on the title slide and in the README.
  The presentation can also be downloaded on its own.

**Also**

* Clusters by verdict (Overview, Report, VCF 9.1 readiness tile) no longer count the standalone-host row as a
  cluster.
* Fixed a race that could fail the first import into a new project when the Data sources page was still
  loading.
* Reference pack 2026.10.3: vCenter build table (KB 326316), import and convergence rules, Supervisor sizes.
  Projects are re-analysed when first opened.
* New dependency: python-pptx (with lxml and Pillow), bundled as wheels.

**Upgrade**: `sudo ./install.sh` from the new folder.

## 1.2.0

**Cluster roles (Plan › Cluster roles)**

* Tag every cluster as **Management**, **Workload compute** and/or **Workload edge**; a cluster can carry several
  roles (a consolidated design runs management and edge on one cluster).
* Suggestions from what runs on the cluster: two or more management appliances (vCenter, NSX Manager, SDDC
  Manager, VCF Operations, VCF Automation, VCD cells, …) or a name with *mgmt* / *management* → Management;
  NSX Edge or Avi service engine VMs or *edge* in the name → Workload edge; everything else → Workload compute.
  Apply the suggestions to untagged clusters in one click, or tag several clusters at once.
* Roles are stored with the project, keyed by vCenter and cluster name: they survive re-analysis and re-imports.
  They show on the topology map, the cluster page, the Capacity page (new *Role* filter, applied to every tab)
  and in the Excel report (*Cluster roles* sheet, *Roles* column in *Cluster capacity*).

**Sizing only lists management clusters**

* The VCF 9.1 management fit evaluates the clusters tagged Management. With none tagged, the page explains why
  and offers the suggested management clusters, each with a *Tag as Management* button. The *VCF 9.1
  management fit* report sheet follows the same rule.

**Networking (Analyse › Networking)**

* **VLANs** in use per datacenter: port groups, switches, clusters, VMs, VM adapters, VMkernel adapters, IP
  addresses and subnets on each VLAN.
* **Port groups**: distributed (per switch) and standard (per cluster), VLAN parsed into access, untagged, trunk,
  no VLAN (NSX segments) and uplinks; VMs, VMkernel traffic, addresses, subnets, security exceptions
  (promiscuous mode, forged transmits, MAC changes), switch MTU.
* **IP ranges**: VM subnets inferred from the addresses VMware Tools reports at a chosen prefix (/16 – /28,
  default /24, because RVTools has no VM netmask) and the exact VMkernel subnets, with first and last address,
  use of the range, scope (private, public, CGNAT, link-local), VLANs, port groups, gateways and traffic.
* **VMkernel** networks per cluster and port group (traffic type read from the name, subnet, address range,
  gateway, MTU against the switch MTU, VLAN, DHCP) and every adapter.
* **Overlaps and conflicts**: duplicate IP addresses (VM and VMkernel), a subnet on several VLANs, an address
  inside another VLAN's subnet, link-local 169.254 addresses, a standard port group with different VLANs on
  the hosts of a cluster, VMkernel MTU above the switch MTU, VMkernel MTU / gateway / subnet differences between
  hosts, mixed DHCP, several port groups for one VLAN on a switch, and ranges reused on isolated (no-VLAN)
  tenant segments, reported once per subnet as information.
* Filters (search, vCenter, datacenter) apply to every tab; every table exports to CSV. Five new report
  sheets: *Network VLANs*, *Network port groups*, *Network IP ranges*, *Network VMkernel*, *Network conflicts*.

**VMware Cloud Director tenants (Analyse › VCD tenants)**

* A per-project feature, off by default: switch it on in Project settings › Features or on the page itself.
  Settings shows how many VCD-managed VMs the exports contain. Switching it on or off, or changing the tenant
  grouping, does not re-run the analysis.
* Reads what VCD leaves in vCenter: Org VDC resource pools `<name> (<uuid>)` under `System vDC (<uuid>)`,
  organisation and vApp folders, and VM names (the UUID suffix of VMs created before VCD 9.5 is dropped).
* Tenants by organisation folder (default; falls back to the Org VDC), one per Org VDC, or the first capture
  group of a regular expression on the Org VDC name, with a live preview in Settings and a count of Org VDCs
  that do not match.
* Per tenant: Org VDCs, vApps, VMs, vCPU, vRAM, storage, networks and IP addresses, clusters and the VMs on
  clusters that are blocked or need remediation for VCF 9.1. Per Org VDC: the allocation model inferred from the
  resource pool (Reservation pool, Allocation pool, Pay-As-You-Go or Flex), CPU and memory reservation and limit.
* Tenant page: Org VDCs, clusters with readiness, VMs, vApps, networks (VLAN or overlay, subnets, shared with
  other VMs or not), health findings on the tenant's VMs and an indicative mapping to VCF Automation 9.x.
* Report sheets *VCD tenants*, *VCD Org VDCs* and *VCD VMs* when the feature is on.

**Also**

* Analysis engine 3: new derived tables `pg_x`, `nic_x`, `vm_ip`, `vmk_x` and `vcd_vm` (20,000 VMs: analysis
  1.5 s, networking view 0.2 s). Projects are re-analysed when first opened.
* Demo export: VM addresses are unique per VLAN except for planted duplicates; port groups are named per VLAN;
  RUH-PROD-02 is a Provider VDC with four fictional tenants (eight Org VDCs, vApps, overlay segments and an
  imported VLAN network); planted network defects for every conflict check.

**Upgrade**: `sudo ./install.sh` from the new folder. Projects are re-analysed when first opened (engine 3); no
cluster carries a role until you tag it, so Sizing asks for the management cluster first.

## 1.1.0

**Sizing for the VCF 9.1 management components**

The Sizing page is rebuilt around one question: can a cluster host the VCF 9.1 management components,
standalone or highly available? The host-count what-if is gone.

* **Requirement** from Broadcom's VCF 9.1 fleet sizing models: Simple (one node per component) and High
  availability Small, Medium and Large, for the first instance of a fleet or an additional instance. The page
  lists the components, deployments and node counts of the model and Broadcom's published vCPU, memory and
  disk totals (for example Simple: 76 vCPU, 251 GB, 7,448 GB; HA Small: 106 vCPU, 335 GB, 8,422 GB).
* **Add-ons** on top of the model: NSX Edge cluster (Medium / Large / Extra large), log management, real-time
  metrics, VCF Operations for networks and Avi Load Balancer controllers; plus VI workload domains, whose
  vCenter and (dedicated or shared) NSX Manager run in the management domain. Add-on figures are marked
  indicative.
* **Every cluster checked twice**, side by side: *alongside today's VMs* and *dedicated to management*.
  Checks: hosts (one per clustered node plus the failures to tolerate, VCF minimums, Broadcom's 4-host
  recommendation), CPU and memory after losing the largest host(s) at the chosen vCPU:pCore and vRAM:RAM,
  storage on datastores every host mounts (fill limit, vSAN policy overhead), the largest VM on the smallest
  host, and the cluster's VCF 9.1 readiness. A comparison shows how every model fares on the selected cluster.
  Ratios, failures and fill limit default to the project settings.
* **VMware components are recognised** among the VMs: vCenter, NSX Manager and Edge, SDDC Manager, VMware
  Cloud Director cells, VCF / Aria Operations, collectors, logs, networks, Automation, Orchestrator,
  fleet management, Identity Broker / Workspace ONE Access, license server, management services nodes, HCX,
  SRM, vSphere Replication, Avi, vSAN witness, Data Services Manager, Supervisor and vCLS. Evidence and
  confidence: annotation (high), name with the expected guest OS (medium), distinctive name alone (low).
  Detected management VMs can be marked as replaced, so they leave the existing load (a converged vCenter,
  an NSX or VCD that VCF replaces). They are also a column and filter in Inventory › VMs and a sheet in the
  Excel report.

**Capacity filters**

* Search, vCenter, datacenter and cluster filters plus an "exceptions only" switch, applied to every
  Capacity tab (clusters, hosts, storage, right-sizing, licensing). Storage-by-type and licensing totals
  follow the filter.

**CSV export on every table**

* Every table in the UI has a CSV button that exports the rows shown (after filters, search and sort) with
  raw values, a UTF-8 BOM for Excel and protection against formula injection. Tables also sort by any column,
  and the larger ones have a quick search.

**Also**

* Reference pack 2026.10.2: `vcf.mgmt_sizing` and `vmware_components` (older imported packs still work; the
  bundled data fills in). The indicative `mgmt_overhead` figure is gone.
* Excel report: new sheets *VCF 9.1 management fit* (every cluster × every model) and *VMware components*.
* Capacity: the host list is no longer cut at 500 rows.
* The demo export carries realistic VMware appliances in the management cluster.

**Upgrade**: `sudo ./install.sh` from the new folder. Projects are re-analysed when first opened (engine 2).

## 1.0.2

**VEAT brings its own Python**

The installer no longer depends on the appliance's `python3`. The bundle carries one pinned interpreter, and
the wheelhouse holds one wheel per package for it instead of five.

* **Python 3.14.8** (standalone CPython build from python-build-standalone, x86_64, glibc 2.17+) ships in
  `runtime/` and is installed into `/opt/veat/python`. The virtualenv `/opt/veat/venv` is built from it. Version,
  download URL and SHA-256 are pinned in `packaging/python-runtime.txt`; the installer verifies the checksum.
* Same runtime online and offline. A tree without `runtime/` (a source checkout) downloads the pinned archive
  when online and stops with a clear message when `--offline` is given.
* Why 3.14: the newest Python release that every dependency publishes binary wheels for (3.15.0 is due on
  9 October 2026; DuckDB, python-calamine and httptools have no 3.15 wheels yet). Bug fixes until October
  2027, security fixes until October 2030.
* `wheels/`: 20 files instead of 42 - one wheel each for DuckDB, python-calamine, httptools, uvloop and
  pydantic-core instead of one per Python 3.10 – 3.14; the separate pip wheel is gone (the runtime brings pip).
  The bundle shrinks from 147 MB to 69 MB.
* `python3` and `python3-pip` are no longer installed with tdnf; the installer stops on hosts that are not x86_64.
* `scripts/build-release.sh` downloads and verifies the runtime, builds the wheelhouse for its Python version
  and test-installs it into that runtime.

**Upgrade from 1.0.1**: extract the bundle and run `sudo ./install.sh`. The runtime is installed, the virtualenv
is rebuilt from it, configuration, projects and the password are kept.

## 1.0.1

**Installer fix for Photon OS and the Holbrix packaging layout**

The 1.0.0 installer stopped on Photon OS with `install: invalid group 'veat'`. 1.0.1 is a repackaging release:
the analysis engine, the rules and the UI are unchanged.

**Fixes**

* **`install: invalid group 'veat'`.** `useradd --system` on Photon OS does not create a group of the same name.
  The installer now creates the `veat` group first and the account inside it. An account left behind by the
  failed 1.0.0 run is moved into the group; nothing has to be cleaned up by hand before installing 1.0.1.
* **Privileges are dropped without `runuser`.** Photon's util-linux has no `runuser` or `setpriv`. `veat-admin`
  now switches to the service account itself (`VEAT_RUN_AS`), so commands that write to `/var/lib/veat` work
  under `sudo`.
* **umask 027.** Photon OS root shells create files that only root can read. The installer sets `umask 022`, gives
  every directory an explicit owner and mode, and checks, as the `veat` account, that it can read the application
  and write its data (`veat-admin check`) before the service is started.
* **Python 3.10 – 3.14.** Photon OS 5 GA ships Python 3.11; current updates ship 3.14. The bundle carries wheels
  for CPython 3.10, 3.11, 3.12, 3.13 and 3.14 (x86_64), so an offline install works on all of them. The 1.0.0
  bundle only covered 3.11.

**Packaging (same layout as Holbrix)**

* Releases are `veat-<version>.tar.gz` with a `veat-<version>.SHA256SUMS` file next to it. There is no `dist/`
  directory and no `photon5` suffix; `scripts/build-release.sh` writes both files beside the source tree.
* The bundle is the source tree plus the prebuilt UI (`frontend/dist`) and the wheelhouse (`wheels/`).
  `install.sh` and `uninstall.sh` are at the top level, the systemd unit and the configuration template under
  `packaging/`, the build scripts under `scripts/`, the demo export under `examples/`.
* Installed layout: `/opt/veat/releases/<version>` with `/opt/veat/current` pointing at the active release (the
  last three are kept), the virtualenv in `/opt/veat/venv`, configuration in `/etc/veat/veat.conf` (INI),
  TLS in `/etc/veat/tls/veat.crt` and `veat.key`, data in `/var/lib/veat`.
* `veat-admin` (in `/usr/local/bin` and `/usr/sbin`) replaces `veat`: `set-password`, `info`, `check`, `import`,
  `refdata`.
* The administrator password is set by the installer: prompted, `--admin-password`, or generated and saved to
  `/var/lib/veat/initial-admin-password`. The UI no longer has to be claimed by the first visitor.
* Port 80 redirects to HTTPS (`--http-port`, `0` disables). Both ports are opened in iptables and persisted in
  `/etc/systemd/scripts/ip4save`.
* Installer options: `--port`, `--http-port`, `--admin-password`, `--hostname`, `--mode online|offline`,
  `--offline`, `--no-firewall`, `--upgrade`, `-y`.

**Upgrade from 1.0.0**: extract the bundle and run `sudo ./install.sh`. Projects in `/var/lib/veat` are kept.
`/etc/veat/veat.env` is renamed to `veat.env.1.0.0` (its settings are not carried over; ports and mode are
installer options), the certificate pair is renamed to `veat.crt` / `veat.key`, the old `/usr/local/bin/veat`
wrapper and virtualenv are removed.

## 1.0.0

First release: RVTools import (xlsx or zip of CSV), projects, topology, 19 inventory grids, capacity and failure
tolerance, compatibility with vSphere 7.0 – 9.1, VCF 9.1 readiness (42 automated checks, manual checklist),
94 health rules, sizing, Excel report and executive summary.
