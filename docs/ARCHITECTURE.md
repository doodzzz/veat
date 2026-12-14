# VEAT architecture

## Design goals

1. **One appliance, no moving parts.** A single Python process serves the API and the prebuilt UI. No
   external database, cache, queue or Node runtime.
2. **Analysis is SQL.** Everything derived from an RVTools export — typing, enrichment, rules, roll-ups,
   grids — is a vectorised query inside DuckDB. Python orchestrates; it does not loop over rows.
3. **Knowledge is data.** Compatibility and lifecycle facts live in a versioned JSON reference pack, not in
   code, so they can be reviewed, corrected and updated on an air-gapped appliance.
4. **Rules are declarative.** A rule is one SQL query plus its explanation and recommendation.

## Components

| Path | Responsibility |
|---|---|
| `veat/app.py` | FastAPI application: routers, security headers, cross-origin guard, static UI with SPA fallback |
| `veat/auth.py` | Single administrator: scrypt hash, server-side sessions, login throttle |
| `veat/meta.py` | SQLite (stdlib): project list, cached headline stats, sessions, appliance settings |
| `veat/store.py` | One DuckDB file per project; cached connection, per-request cursor, per-project write lock |
| `veat/rvtools/schema.py` | Canonical schema: tab → table, column → type and header aliases |
| `veat/rvtools/stage.py`, `importer.py` | Workbook → CSV with canonical headers → typed DuckDB tables |
| `veat/analysis/mgmt.py` | VCF 9.1 management sizing: requirement from the reference pack, per-cluster facts, the alongside / dedicated checks, detected VMware components |
| `veat/analysis/roles.py` | Cluster roles (`cluster_tag`, keyed by vCenter + cluster name so it survives re-imports) and suggestions from detected appliances |
| `veat/analysis/network.py` | Port groups (`pg_x`), VM adapters (`nic_x`), VM addresses (`vm_ip`), VMkernel adapters (`vmk_x`); VLAN, port group, IP range and VMkernel read models and the conflict checks |
| `veat/analysis/supervisor.py` | vSphere Supervisors and NSX VPCs (VEAT Collector 1.3 sheets): `sv_x`, `sv_cluster`, `sv_ns_x`, `sv_svc_x`, `ipblock_x`; the Kubernetes window per 9.1.x release, every Supervisor and VPC IPv4 range with its reach (internal, routed, workload, control plane), the size of the Supervisor on a cluster for sizing, and the Supervisors & VPCs read model |
| `veat/analysis/hcl.py`, `veat/api/hcl.py` | Administration › Update HCL: parse the Broadcom Compatibility Guide's CSV exports (Systems / Servers, CPU Series, IO Devices, GPUs), store each category as normalised JSON in `<data_dir>/hcl/<category>.json`, and the stamp that re-analyses projects when a list changes |
| `veat/analysis/hclmatch.py` | Match each project against the uploaded lists: `hcl_host` (server model + CPU series, CPU series), `hcl_device` (HBA models; NIC model, vendor and PCI IDs), `hcl_gpu` (VM class vGPU profiles), and the hcl_* columns of `host_nic_x`, `host_hba_x`, `host_gpu_x` (by PCI device ID, else model name) and `vm_gpu_x`; where the guide matched, it sets `host_x.cpu_status` / `cpu_status_vcf` and replaces the driver-name rules |
| `veat/analysis/vcd.py` | VMware Cloud Director tenants: `vcd_vm` parsed from resource pool and folder names; tenant grouping (by settings) at query time. Used only when the project has no Cloud Director export |
| `veat/analysis/clouddir.py` | Cloud Director exports (VEAT Collector 1.8): the derived `cd_*_x` tables and the vCenter join, the Cloud Director read models (overview, organizations, one organization with its tenant topology), the provider-wide and per-organization migration checks and verdicts |
| `veat/analysis/vcfa.py` | One organization's VCF Automation counterpart: mapping, transit gateways, VPCs, subnets, vSphere Namespaces, region quotas, design, gaps and the target graph |
| `veat/analysis/vcdrules.py` | The `VCD-*` health and `VCFA-*` migration rules over the Cloud Director tables |
| `veat/analysis/vcfops.py` | VCF Operations exports (VEAT Collector 1.10 and 1.10.1): the derived `vo_*` tables (the domains' vCenter link, the target release's bill of materials and each component, appliance and ESX host against it, adapter instances, instance and domain roll-ups), the VCF Operations read model and the fleet topology |
| `veat/analysis/vcfopsrules.py` | The `VCFOPS-*` rules over the VCF Operations tables |
| `veat/data/collector-layout.json` | VEAT Collector's own description of every sheet it writes (`veat-collector layout --all --json`): sheet, columns and types per source. The schema of the as-built sources, the vCenter configuration sheets and the VCF Operations sheets added in 1.11 is generated from it |
| `veat/analysis/asbuiltrules.py` | The `NSX-`, `SDDCM-`, `VCFA-`, `AVI-`, `DR-`, `LOGS-HEALTH` rules (each product's health sheet) and the `CFG-*` rules over the vCenter configuration sheets |
| `veat/analysis/asbuilt.py`, `asbuilt_docx.py` | As-built: the VCF instance model (instances, domains and the exports behind each), the document spec per instance (blocks: headings, key/value tables, tables, gaps), the on-screen outline, and the Word rendering (python-docx) |
| `veat/analysis/cores.py`, `veat/api/cores.py` | Cross-project core calculation: per-host CPU facts copied from each project's last analysis into the appliance database (`host_cores`, refreshed when a project's analysis stamp changes), physical and licensed cores per customer (a host counted once, from its latest export) and per project, by ESX major version |
| `veat/analysis/converge.py` | VCF 9.1 import and convergence: per-vCenter checks against both paths (vCenter and ESX release with the back-in-time rule, VDS, VMkernel placement and addressing, FQDNs, DRS, shared storage, vVols, where the vCenter VM runs, management-domain hosts and capacity), the recommended path and the manual prerequisites (`conv-*` in `checklist_state`); query time only |
| `veat/analysis/bundle.py` | Reporting bundle: collects every read model once, writes the numbered CSV files, the README index, the workbook and the presentation into one ZIP |
| `veat/analysis/deck.py` | Executive presentation (python-pptx): message titles, native charts and tables, next steps derived from the findings, appendix tables paginated evenly |
| `veat/analysis/refdata.py` | Load, validate, install and register the reference pack |
| `veat/analysis/derive.py` | Enriched tables `vm_x`, `host_x`, `cluster_x`, `datastore_x`, the device tables `host_nic_x`, `host_hba_x`, `host_gpu_x`, `vm_gpu_x` (PCI IDs normalised to 4 lower-case hex digits, how each GPU is used) and lookups; VMware appliance recognition (`vm_vmw`: one combined pattern picks candidates, which are then scored against every signature in the pack) |
| `veat/analysis/rules.py` | The rule catalogue |
| `veat/analysis/engine.py` | Analysis run: register pack → derive → run rules → readiness roll-up → stats |
| `veat/analysis/readiness.py` | Host and cluster VCF 9.1 verdicts |
| `veat/analysis/queries.py` | Read models for each page (overview, topology, capacity, compatibility, readiness, sizing …) |
| `veat/analysis/grid.py` | Generic server-side grid: entity definitions, filtering, sorting, paging, CSV export |
| `veat/analysis/report.py` | Excel workbook (also inside the reporting bundle) |
| `veat/api/*.py` | Thin HTTP layer over the above |
| `frontend/src` | React + TypeScript single-page UI, custom SVG/CSS charts, no component framework. The look follows the Clarity design system (VCF Operations): its colour, spacing and type values are re-implemented in `styles.css` rather than loading `clr-ui` (whose class names would collide); Clarity City fonts in `src/fonts`, Clarity icon shapes in `components/clarityShapes.ts` |

## Data flow

```
RVTools .xlsx ──calamine──> rows ──csv──> DuckDB read_csv (all VARCHAR)
                                              │  TRY_CAST per column (schema.py)
                                              ▼
              raw tables: vm, vm_cpu, vm_mem, vm_disk, vm_nic, host, host_nic, host_hba,
                          cluster, datastore, dvswitch, dvport, vswitch, vport, vmk, multipath …
                                              │  derive.py (joins + reference pack lookups)
                                              ▼
              vm_x, host_x, cluster_x, datastore_x, ds_host, dvs_host, src_x
                                              │  network.py, vcd.py, supervisor.py, clouddir.py, vcfops.py
                                              ▼
              pg_x, nic_x, vm_ip, vmk_x, vcd_vm, sv_x, sv_cluster, sv_ns_x, sv_svc_x, ipblock_x,
              cd_vm_x, cd_edge_x, cd_net_x, cd_nic_x, cd_vdc_x, cd_org_x, vo_component_x, vo_domain_x, vo_instance_x
                                              │  rules.py (one INSERT … SELECT per rule)
                                              ▼
              finding, rule ──> finding_v ──> readiness_hit, host_readiness, cluster_readiness
```

Import and analysis run inside one transaction on a dedicated cursor. Readers use their own cursors and
see a consistent snapshot (DuckDB MVCC), so the UI stays responsive during an import and never shows a
half-analysed project. A failed import rolls back completely.

### Import details

- **Header matching.** Headers are normalised (case, punctuation, `#` → `num`, `%` → `pct`, `MB` → `MiB`)
  and matched against aliases. Missing columns load as NULL; unknown columns are ignored. A tab is optional
  unless marked `required` (vInfo and vHost); checks that need a missing tab simply find nothing.
- **Typing.** All values arrive as text and are cast with `TRY_CAST`, tolerating thousands separators,
  `%` signs, several date formats and Excel's float representation of integers.
- **Scale.** Workbooks over 4 MB are staged by up to four worker processes (one sheet each, `spawn`
  context). If worker processes are unavailable the import continues in-process.
- **Identity.** A source is one vCenter, one Cloud Director or one VCF Operations (`source.kind` = `vcenter`, `vcd` or
  `vcfops`). Importing a file whose vCenter (or Cloud Director, by its `VCD Server`, or VCF Operations, by its `VCF
  Operations` column) already exists in the project replaces that source. Every table carries `source_id`, so names may
  repeat across vCenters. A file that mixes the sheets of two kinds is refused. `src_x` holds vCenter sources only.

### Analysis details

- **Classification once per distinct value.** CPU models, guest OS names and drivers are matched against
  the pack's regular expressions once per distinct string (a few dozen), then joined by equality.
- **Tracks.** A rule belongs to one or more of `health`, `compat` (depends on the project's target vSphere
  release) and `vcf` (always evaluated against 9.1). VCF rules also carry a `readiness` weight:
  `blocker`, `remediate` or `review`.
- **Verdicts.** A finding reaches a cluster directly, or through its distributed switch, a datastore its
  hosts mount, or its vCenter. Host verdicts use host-level findings only. VM-level blockers count as
  remediation at cluster level.
- **Freshness.** Each project records the reference pack version and engine version it was analysed with.
  Opening a project analysed with an older pack or engine re-analyses it first.
- **Isolation.** A rule that raises a SQL error is recorded with its error and skipped; the run continues.
- **User input survives re-analysis.** `checklist_state` and `cluster_tag` are created `IF NOT EXISTS` and never
  rebuilt; cluster roles are keyed by vCenter and cluster name rather than `source_id`.
- **Query-time views.** Sizing, networking (the VM subnet prefix is a request parameter) and VCD tenants (the
  grouping mode and pattern are project settings) are computed when a page is read, from the derived tables,
  so changing them never re-runs the analysis.

### Networking details

- A **distributed** port group is one row per switch; a **standard** port group one row per cluster, because it
  is defined host by host (different VLANs across the hosts of a cluster are a conflict). The VLAN text is
  parsed into access (1–4094), untagged (0), trunk (`0-4094`, ranges, or 4095 on a standard switch), none
  (empty: NSX segments), private VLAN, and uplink port groups (`…-DVUplinks-…`).
- **VM subnets are inferred.** RVTools records VM addresses without a mask, so VM addresses are grouped at a
  prefix the user picks (/24 by default). VMkernel subnets come from the configured mask.
- **Conflicts.** Duplicate addresses (on overlay segments only reported per subnet as reuse; across
  datacenters as a warning), a subnet on several access VLANs in one datacenter, an address whose subnet is
  the main subnet of a different VLAN's port group (one or two addresses only), link-local addresses, VMkernel
  MTU above the switch MTU, and MTU / gateway / subnet / DHCP differences within a VMkernel network.
- **Supervisor and VPC ranges** (VEAT Collector exports) carry a reach. *Internal* ranges (Service and Pod CIDRs,
  VPC private CIDRs, private transit gateway blocks) live behind NSX or the Supervisor; *routed* ranges (ingress,
  egress, load balancer VIPs, external IP blocks) are reachable from the physical network; *workload* and *control
  plane* ranges are port groups the Supervisor and its VMs sit on. Routed ranges are checked against the VM subnets
  and VLAN ranges; internal ranges only report overlaps as information (a warning when a Service CIDR covers a
  VMkernel subnet); workload and control plane ranges are only checked against VMkernel subnets and addresses, since
  VMs on them are expected.

### VMware Cloud Director details (inferred from vCenter names)

- An **Org VDC** is the last resource pool segment named `<name> (<uuid>)` that is not `System vDC (<uuid>)`; the
  latter identifies the Provider VDC's pool. The **organisation** is the folder named `<name> (<uuid>)` just
  above the folder carrying the Org VDC's UUID, and the **vApp** the one just below it.
- **Allocation model** is inferred from the Org VDC pools: reservation equal to the limit → Reservation pool; a
  reservation below the limit, or with no limit → Allocation pool; no reservation → Pay-As-You-Go or Flex.
- **Tenant grouping:** *auto* (organisation, else Org VDC), *vdc*, or *prefix* (first capture group of a regular
  expression on the Org VDC name; validated in Python and RE2; Org VDCs that do not match stay their own
  tenant and are counted).

### Cloud Director details (VEAT Collector 1.8+)

- **Import.** The 48 sheets of a Cloud Director export load into `cd_*` tables (`cd_site`, `cd_org`, `cd_vdc`,
  `cd_edge`, `cd_net`, `cd_vm`, …; `schema.VCD_TABS`, one `vcd_server` column each). The only required sheet is
  vcdSite. `vcd_vm` keeps its name for the tenant view VEAT infers from vCenter names.
- **Derived tables** (`analysis/clouddir.py`): `cd_vc_map` matches each vCenter registered in Cloud Director to an
  imported vCenter export (instance UUID, else the host name of its URL, else its name); `cd_vm_x` joins every VM to
  its vCenter VM by MoRef, else by its name in vCenter (`vc_match`: matched, not found, not imported); `cd_edge_x`
  lists every provider gateway of an edge gateway (the collector names the first uplink; the others are found by
  their gateway CIDR) and counts its services; `cd_net_x` gives each network a kind (routed, isolated, imported,
  direct) and whether a VDC group owns it; `cd_nic_x` resolves each VM NIC to its network (the owner VDC first, then
  the VDC group the VM's VDC belongs to); `cd_vdc_x` and `cd_org_x` roll up per Org VDC and organization.
- **Tenant topology** (`clouddir.topology`): nodes in six columns (provider gateways, edge gateways, Org VDCs and VDC
  groups, networks, vApps, VMs) and links (uplink, owner, owner, vApp on a network, VM in a vApp). vApps and VMs
  carry `parents`: the page shows them when a parent is expanded. VDCs that only belong to a VDC group (no network
  or edge gateway of their own) are folded into the group's box. `components/TierGraph.tsx` lays the columns out
  left to right, each column ordered by its parents' positions, with curved links and chain highlighting.
- **VCF Automation** (`analysis/vcfa.py`, texts in the reference pack's `vcf.vcfa_migration`): the Migration Tool's
  object mapping, one transit gateway per edge gateway (plus the organization's default transit gateway for VPCs
  without one), one VPC per Org VDC or VDC group, one subnet per network (type from the IP Spaces, route advertisement,
  BGP, sharing and SNAT), one vSphere Namespace per vApp (`<Org VDC>-<vApp>` as a DNS label), region quotas from the
  Org VDCs. The design: dedicated external connection when a provider gateway is dedicated to the organization;
  centralized transit gateway when IPsec, BGP or a stateful service is in use, else distributed; connectivity: one
  external connection per exit when there are several, advertised private subnets when private addresses are
  advertised, else Default Outbound NAT (or public subnets).
- **Checks** (`analysis/vcdrules.py`): health (`VCD-*`, track health) and migration (`VCFA-*`, track vcf with a
  readiness weight). The organization is written in the finding's `datacenter` column (NULL for provider-wide
  checks), so an organization's verdict is its worst finding plus the provider-wide ones. These findings never
  reach a vCenter cluster's readiness.

### VCF Operations details (VEAT Collector 1.10+)

- **Import.** The 19 sheets of a VCF Operations export (18 in 1.10.0, without vcfopsAdapterInstance) load into `vo_*`
  tables (`schema.VCFOPS_TABS`, one `ops_server` column each; only vcfopsSite is required). Two vcfopsSite headers
  carry the run's warning windows ("Certificates expiring within 30 days"): the stager maps any `within <n> days` to
  the schema's `within N days`. Headers 1.10.1 renamed keep their 1.10.0 spelling as an alias (`Lifecycle status|Status`,
  `Adapter instance|VCF integration`), and `Configured domains` (1.10.0 only) stays in the schema, so both layouts load.
- **Derived tables** (`analysis/vcfops.py`, built with the project's target release): `vo_vc_map` matches every vCenter
  the export names (domains, management vCenters) to a vCenter export in the project (same name, else the same short
  name); `vo_fleet` (VCF Operations, Fleet Lifecycle and the errors it answered with, export time, warning windows,
  how many release rows there are); `vo_bom` (the target release's component versions from vcfopsReleaseVersion);
  `vo_component_x` (each row with its `role`: `component` (Fleet Lifecycle's list and the registered management
  services), `appliance` (the SDDC Manager, vCenter, NSX Manager and vSAN that Infrastructure Health monitors) or `host`
  (the ESX hosts of the vCenter adapters, 1.10.1); `bom_type` maps the Infrastructure Health and registered-service
  types to the release list's types; `behind` / `ahead` by the bill of materials when the type is listed, else by the
  release number for the types that carry the VCF version (`comparable`; vSAN, Workspace ONE Access and the like are
  not compared); `state` ok / warn / bad from Fleet Lifecycle's status for its own rows, else from the health VCF
  Operations gives); `vo_esx` (ESX hosts per domain: VCF Operations' host rows, else the ESX certificates and password
  accounts of a 1.10.0 export); `vo_adapter_x` (adapter instances with `problem` and `stale`); `vo_domain_x` (each
  domain with its vCenter export, clusters, hosts, VMs, and the clusters, hosts and ESX versions VCF Operations reports;
  a VCFDomain without a domains-API state counts as configured); `vo_instance_x` (release from the instance's VCF
  version, else the SDDC Lifecycle or SDDC Manager version, components and ESX hosts behind, domains configured and
  linked, adapters reporting a problem, backup, hours since the integration collected).
- **Fleet topology** (`vcfops.topology`): columns fleet, VCF instances (and fleet components), domains (and instance
  components), clusters and hosts; components and hosts carry `parents` and show when their fleet, instance or cluster
  is expanded. Clusters and hosts come from the vCenter export of each configured domain, else from the ESX hosts VCF
  Operations reports (grouped by their cluster). A domain's vCenter, NSX Manager and vSAN appear on the domain (versions
  in its sub-line, the list in its details), not as instance components. The Topology page shows it as a second tab
  next to the vSphere map; Explore › VCF Operations holds the tables.
- **Links into the vCenter views**: `vcfops.vcenter_membership` marks the vCenters that are domains of a VCF instance
  on the convergence page (the "Not already a VCF instance" check fails for both paths); `vcfops.cluster_roles` adds
  the VCF domain to every cluster on Cluster roles and suggests Management for the cluster running the instance's
  SDDC Lifecycle VM (matched by name).
- **Checks** (`analysis/vcfopsrules.py`, category "VCF Operations"): certificates, passwords, policy compliance,
  components and nodes (`VCFOPS-COMPONENT-STATUS` reads Fleet Lifecycle's status only), component and appliance health,
  ESX host state, instance and domain health, services, Fleet Lifecycle down or answering with errors, SDDC Lifecycle,
  backups, the integration's last collection, adapter instances that report a problem or stopped collecting, domain
  state and vCenter export coverage (track health), and `VCFOPS-VERSION-BEHIND` (components and appliances) and
  `VCFOPS-ESX-BEHIND` (ESX hosts, one row per domain) (tracks health and vcf, readiness review). The instance goes in `datacenter` (NULL for fleet-level rows) and `cluster` stays empty, so no vCenter
  cluster verdict changes.

### As-built sources and documents (VEAT Collector 1.11+)

- **Schema.** `schema.py` reads `data/collector-layout.json` (copied from `veat-collector layout --all --json` of the
  collector release VEAT matches) and generates a `Tab` per sheet: as-built tables are named after their source
  (`nx_` NSX, `sm_` SDDC Manager, `fa_` VCF Automation, `av_` Avi, `dr_` Protection and Recovery, `lg_` Operations for
  logs) and the sheet (`nsxTier0` → `nx_tier0`, the metadata sheet → `*_meta`); columns are the headers in snake case
  with product words kept whole (`vSAN enabled` → `vsan_enabled`, `Memory (MiB)` → `memory_mib`); the last column (the
  server a workbook comes from) is `server`. The first sheet of each source is required. The vCenter configuration
  sheets are `cfg_*` tables (optional, `vcenter_uuid` and `vcenter` at the end) and the VCF Operations additions
  `vo_*` (optional), in the collector's sheet order. Each as-built workbook is a source of its own kind (`source.kind`);
  its server and version come from its first and metadata sheets.
- **Checks** (`asbuiltrules.py`): one rule per product reads its health sheet (Critical → high, Warning → medium,
  else low); the `CFG-*` rules read the configuration tables, grouped per cluster where they are host settings. The
  vLCM baseline and DNS checks are also VCF 9.1 readiness remediation items.
- **Inventory**: every grid has its data source (`Entity.source`); `grid.describe()` returns the sources the project
  holds (`stats.kinds`) and the Configuration group only when an export carries it; the navigation lists one entry
  per source under Inventory and the page shows that source's grids by group.
- **Instance model** (`asbuilt.model`): SDDC Manager exports are instances (named after the VCF Operations instance
  with the same SDDC Manager, else the SDDC Manager's short name), with their domains from `sm_domain`; a VCF
  Operations instance with no SDDC Manager export becomes an instance from `vo_domain` (removed domains left out); a
  vCenter export no domain names is an instance of type vCenter. Domain vCenters and NSX Managers are matched to the
  exports by name (NSX by its VIP, VIP FQDN, cluster address or a manager node, full or short). Unmatched NSX exports
  go to the domain whose vCenter they manage (compute managers), Avi to the domain of its cloud's endpoint, Protection
  and Recovery to the domain of its vCenter; anything left is listed as not placed. VCF Operations, VCF Automation and
  Operations for logs are fleet services in every document.
- **Documents** (`asbuilt.Builder` → `Spec` → `asbuilt_docx.render`): curated columns per table (labels from the
  schema), tables cut at 400 rows (with a note), gaps for every export that is missing, a findings appendix grouped by
  check and a DNS appendix. The Word file: A4, Calibri, numbered Heading 1-3, a TOC field that Word updates on open
  (`w:updateFields`), header and footer with page numbers, column widths in proportion to their content, repeated
  header rows. `/api/projects/{id}/asbuilt` is the outline, `/asbuilt/{instance}.docx` the document.

### vSphere Supervisor details

- The Supervisor sheets are `collector_only`: missing from RVTools exports without being reported. Each row keeps
  the vCenter name and UUID of the export.
- A Supervisor runs on one cluster, or on several when it is zonal; `sv_cluster` unnests that list so findings on a
  Supervisor roll up into each of its clusters' readiness verdicts.
- The Kubernetes window depends on the target release in the project settings (`vcf.supervisor.k8s_by_release`),
  so changing the 9.1.x release re-evaluates `SV-K8S-BELOW` (remediate) and `SV-K8S-ABOVE` (blocker).
- Sizing and convergence take the control plane size *as found* (`supervisor_size=detected`, the default): the
  largest Supervisor on the chosen management cluster, else the pack's default size.

### Compatibility Guide (HCL) details

- **Format.** The guide's *Export to CSV* builds the file in the browser: header unquoted, every value quoted without
  escaping, list items one per line, and every comma inside a value replaced by a line break. `hcl.records()` is a
  tolerant CSV reader (a quote only ends a value when a comma or line end follows; doubled quotes still work);
  single-valued columns re-join their lines with ", ", list columns (releases, device types, GPU lists, CPUIDs) split
  on them. Duplicate entries (another device ID of the same model) are merged.
- **Matching.** Servers: vendor group (first word, with aliases) + model key (alphanumerics, vendor words and Lenovo
  machine types removed, Cisco UCSC-/UCSB- collapsed) + the host's CPU series among that model's rows. CPU series:
  each series name is turned into number patterns (Intel: trailing zeros are wildcards, "6300/5300" covers 63xx and
  53xx in that tier; AMD: "7003" = 7xx3, "7Fx2" = 7F?2), ties broken by codename hints (H suffix = Cooper Lake,
  4-socket and EE LCC variants last, E-2200 by core count). Adapters: by PCI IDs (VID:DID SVID:SSID, then any
  subsystem) when the uploaded list carries VID/DID/SVID/SSID columns (the guide's own export does not); else the
  exact name without trademark signs and a leading vendor word (vSphere's "Ethernet Controller X710 for 10GbE SFP+"
  = the guide's "Intel(R) Ethernet Controller X710 for 10GbE SFP+"); else shared model codes (tokens with letters
  and digits, or 4+ digits, without speeds, port counts or bus names), NIC rows only for NICs. Among several entries
  the chip vendor's own (vNIC Vendor: Intel(R), Mellanox = NVIDIA, Emulex = Broadcom, QLogic = Marvell …) come first.
  GPUs: host GPUs by PCI device ID against the list's "Device ID" column (the vendor ID must agree with the partner;
  where one ID is listed for several models the model name picks), else by model tokens from vSphere's device name
  ("GA100 [A100 PCIe 80GB]" → A100); VM GPUs by device ID or vGPU profile (grid_a100d-20c → A100).
- **Statuses.** `listed`, `confirm` (listed with the confirm-with-vendor note for that release), `not_listed` (in the
  list, not for that release) and `no_match`, for the compatibility target and for the VCF 9.1 ESXi release.
- **Host disks.** The vSAN SSD and Memory Tiering lists are matched against `host_disk_x` by model: a near-exact key
  (lower-case alphanumerics without brand words, SED/FIPS/ISE variants, form factors and bus names: "Dell Ent NVMe SED
  P5600 MU U.2 3.2TB" = vSphere's "Dell Ent NVMe P5600 MU U.2 3.2TB"), else product codes with the same capacity (from
  the name or the device's size) and duty (MU/RI/WI). NVMe adapters from RVTools vHBA carry the controller's PCI name, not
  the drive's model, so they need the capacity too (`strict`). A drive matched on the vSAN SSD list but not on the Memory
  Tiering list is `not_listed` for tiering (`mt_match` says so).
- **Freshness.** `hcl.stamp()` (sha256 prefixes of the six files) is stored in the project stats; `reader()`
  re-analyses a project whose stamp differs.

### GPU and physical NIC details (VEAT Collector 1.6+)

- **Sheets.** `vHostGPU` → `host_gpu` (one row per physical GPU, SR-IOV virtual functions folded in) and `vVMGPU` →
  `vm_gpu` (one row per GPU device of a VM: vGPU, DirectPath I/O, Dynamic DirectPath I/O, shared graphics) are
  collector-only tabs (`GPU_TABLES`); the vNIC tab gains Model, Vendor, VID, DID, SVID, SSID. RVTools exports leave
  them empty and the GPU grids, page and tiles stay hidden (`stats.gpus`, `stats.vm_gpus`).
- **Derived.** `host_gpu_x.mode`: vGPU (graphics type Shared Direct), Shared graphics (vSGA), DirectPath I/O
  (passthrough active), Passthrough enabled, Basic, Direct, Not in use. `host_x` gains `nic_models`, `gpus`,
  `gpu_models`, `gpu_modes`, `gpu_memory_mib`, `gpu_vms`; `cluster_x` `gpus`, `gpu_hosts`, `gpu_models`; `vm_x`
  `gpus` and `gpu` ("vGPU grid_a100d-20c").
- **Rules.** The HCL GPU rules cover host GPUs (object type host) and VM class profiles. `VM-GPU-PINNED` (health,
  VCF 9.1 review) lists VMs holding a GPU through DirectPath I/O or a vGPU without vMotion support: they must be shut
  down for every host remediation.
- **Views.** Explore › GPUs (`/gpus`: summary, models, host GPUs, VM GPUs, types, vGPU profiles), Inventory › GPUs
  (`host_gpus`, `vm_gpus`), the cluster page's *Physical adapters* and *GPUs* cards, the topology host drawer, and
  Compatibility › Compatibility Guide › GPUs.

### Host disks and Memory Tiering (VEAT Collector 1.7+)

- **Sheets.** `vHostDisk` → `host_disk` (collector-only, `DISK_TABLES`): every local disk and NVMe device of a host
  with size, transport, adapter, partitions and what uses them; vHost gains `Memory Tier NVMe MiB`, `Memory Tier NVMe %`
  and `Persistent Memory MiB`. `host_disk_x` adds `use` (free, tier, other, unknown, vsan, vmfs, system, fabric,
  not_nvme), `capacity_gib`, the vSAN SSD (`ssd_*`) and Memory Tiering (`mt_*`) list columns, and for exports without
  vHostDisk one row per NVMe adapter in vHBA (`data_source = 'vHBA'`, use unknown).
- **Assessment.** `analysis/memtier.py`, query time (`/memory-tiering?ratio=`), rules in `vcf.memory_tiering`. Per host:
  the best NVMe device (free, already a tier, partitions to delete or unknown; on the list; largest), fails for no NVMe
  device, every device in use, persistent memory or a device not on the Memory Tiering list for the VCF release; warnings
  for partitions to delete, unknown use or size, no list match, a device smaller than DRAM x ratio and active memory
  above 50% of DRAM; notes for one device only (no mirroring), ESX below 9.0 and tiering already active. Tier =
  min(DRAM x ratio, device size, 4 TB). Per cluster: ready / review / partial / not ready from the hosts; DRAM, tier,
  memory with the project's HA failures down; vRAM it can run = that memory, capped where active memory would pass 50%
  of DRAM at today's active/vRAM ratio; gain against the same limits without tiering; the running VMs kept in DRAM (FT,
  latency sensitivity high, DirectPath I/O, vGPU, more than 512 GB and 64 vCPUs).
- **Views.** Explore › Memory tiering (clusters with a drawer, hosts, NVMe devices, VMs kept in DRAM, method and
  sources), Inventory › Storage › Host disks & NVMe, workbook sheets *Memory tiering* and *Host disks*, bundle CSVs
  `memory-tiering-*`.

### Import and convergence details

- Paths: **converge** (VCF Installer: the vCenter and all its clusters become the management domain of a new
  VCF instance) and **import** (VCF Operations: they become a workload domain of an existing fleet). Every check
  carries a status per path (`fail`, `warn`, `info`, `pass`, `na`); a path is *fix first* with any failure,
  *review* with warnings or open manual prerequisites, otherwise *ready*.
- The vCenter release comes from the RVTools vSource build (or version + patch level) matched to the
  `vcenter_builds` table; the 9.1.x release rules decide which 8.0 U3 patches can be converged or imported, and
  the back-in-time rule rejects builds released after the target's GA, except for importing an 8.0 U3 vCenter or
  host (import onboards them on their current build, KB 450972).
- Release flags in `vcf.converge_import.releases.<id>`: `multi_vmk` (9.1.2: several management and vMotion
  VMkernel adapters per host are supported; earlier releases fail several vMotion adapters) and `mgmt_vlan_any`
  (9.1.2: a vCenter on a management VLAN other than the VCF management VLAN); `note` is shown on the page.
  Every host needs at least one management and one vMotion adapter (traffic read from port group names: warning).
- Management-domain capacity keeps `capacity_reserve_pct` (20%) free: `mgmt.evaluate(..., reserve_pct=20)` warns,
  as the VCF Installer does, when CPU, memory or storage fit only without the reserve. A model with
  `min_release` above the target (Small HA before 9.1.1) is a warning.
- vSAN overhead: `rules.vsan_overhead` None means by cluster size (`mgmt.vsan_factor`, table
  `vcf.mgmt_sizing.vsan_policy` for ESA and OSA); a number is a fixed factor.
- The **recommended path**: the vCenter with management-tagged clusters, core management appliances or the most
  hosts is the convergence candidate; every other vCenter is an import candidate. The management-domain cluster
  is the one tagged Management, else the one running the vCenter VM, else the largest; its capacity is checked
  with `mgmt.evaluate` for the chosen model plus the Supervisor control plane.

### Core calculation

`GET /api/cores` reads one small SQLite table instead of opening every project. Each analysis stamps the project's
stats with `analysed_at`; when the stamp differs from the one stored with a project's host rows (or the project
predates 1.4.0 and has none), the hosts are copied again from `host_x`. Customers are grouped by their name,
case- and space-insensitive. Licensed cores per host are `CPUs × max(cores per CPU, vcf.min_cores_per_cpu_license)`.
`GET /api/cores/hosts?customer=&project=` lists every host record with whether it counts in its customer's total.

### Reporting bundle

`GET /api/projects/{id}/report-bundle.zip` builds everything from one `bundle.collect()` pass (1,500 VMs: 2 s;
20,000 VMs: 6.5 s). CSV files are UTF-8 with a BOM and CRLF line ends, lists joined with `; `, formula-like text
prefixed with an apostrophe. The presentation alone is `GET …/report-deck.pptx`. Slide titles state the
message; status is never shown by colour alone (each badge has a glyph). The *Prepared by* line is the
query-time project setting `report_prepared_by`. With a Cloud Director export the bundle adds eleven CSVs, five
workbook sheets and two slides (`clouddir.targets` computes every organization's VCF Automation counterpart once); with
a VCF Operations export, nine CSVs, eight workbook sheets and one slide (the ESX host and adapter CSVs and sheets only
when the export has them).

## Extending

**Add a rule** — append a `Rule` in `analysis/rules.py`:

```python
R("NET-EXAMPLE", "Title shown in the UI", "Network", "medium",
  f"SELECT {HOST}, 'what is wrong on this object' AS detail, some_number AS value FROM host_x WHERE …",
  "Why it matters.", "What to do.", ("health", "vcf"), "review", reference_url),
```

The query must return `source_id, object_type, object, datacenter, cluster, host, detail, value` (the
`HOST`, `VM`, `CLUSTER` and `DS` preambles supply the first six) and may add a `severity` column for
row-dependent severity. Add a planted defect to `scripts/gen_rvtools.py` and a line to
`test_planted_defects_are_detected`, then bump `ENGINE_VERSION` so existing projects are re-analysed.

**Add an RVTools column** — add one line to the tab in `rvtools/schema.py`
(`canonical_name; type; Header|Older header`), and to the entity in `analysis/grid.py` to show it.

**Add a threshold** — add it to `NUMERIC` in `analysis/settings.py`; it appears in project settings
automatically and is available to rules as `s["key"]`.

**Add a data source type** (for example a vCenter API collector or a different inventory export) —
produce the same raw tables; everything downstream is unchanged.

## Operational notes

- One worker process owns the DuckDB files; concurrency comes from the thread pool. Do not run several
  uvicorn workers against the same data directory.
- Configuration is `/etc/veat/veat.conf` (INI, `veat/config.py`; `VEAT_CONFIG` points elsewhere):
  `[server]` host, port, tls_cert, tls_key, http_redirect_port, log_level; `[paths]` data_dir, static_dir;
  `[security]` session_hours; `[limits]` max_upload_mb, duckdb_threads, duckdb_memory; `[reference]` mode.
  `VEAT_DATA_DIR`, `VEAT_STATIC_DIR`, `VEAT_HOST`, `VEAT_PORT` and `VEAT_MODE` override single values;
  `VEAT_DEV=1` (or no configuration file) runs on 127.0.0.1:8443 with data in `.veat-dev/`.
- Installed layout: code in `/opt/veat/releases/<version>` (`/opt/veat/current` is the active one), the
  bundled Python runtime in `/opt/veat/python` (pinned in `packaging/python-runtime.txt`), the virtualenv built
  from it in `/opt/veat/venv`, the UI served from `current/frontend/dist`. The service runs
  `python -m veat` from `current/backend` as the `veat` account; `veat-admin` runs `python -m veat.cli` and
  drops to that account itself for commands that touch the data directory.
- Backup: stop the service (or accept a crash-consistent copy) and archive the data directory (`/var/lib/veat`).
  `veat.db` is the project list; `projects/<id>/data.duckdb` is each project; `refpack.json` is an
  imported reference pack, if any.
