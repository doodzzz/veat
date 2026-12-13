# Reference data pack

Compatibility and lifecycle knowledge is not hard-coded. It lives in a JSON pack:
`backend/veat/data/refpack.json` is the baseline shipped with each build; an imported pack is stored as
`refpack.json` in the data directory and takes precedence.

## Why a pack

Broadcom revises support statements between releases (Skylake-SP moved from discontinued to deprecated for
9.x in KB 428874, for example), and new ESXi builds appear monthly. An air-gapped appliance must be able to
take those corrections without a software upgrade, and an assessor must be able to see — and override —
exactly what the tool believes.

## Contents

| Section | Used for |
|---|---|
| `versions` | The vSphere releases offered as compatibility targets |
| `cpu[]` | CPU family rules: `match` (regular expression on the lower-cased RVTools "CPU Model"), family, codename and a status per release: `supported`, `deprecated`, `discontinued`, `not_supported` |
| `drivers[]` | I/O device rules matched on the driver name from vNIC / vHBA, with a status per release (`review` means "depends on the exact model") |
| `guest_os[]` | Guest OS rules: status per release (`deprecated`, `terminated`) and the vendor's end-of-support date |
| `lifecycle[]` | ESXi general-support end dates per major release |
| `esx_builds[]` | Build number → release label and release date (for labels and the back-in-time check) |
| `vcenter_builds[]` | vCenter build → release label (8.0 U3 … U3k, 9.0.x, 9.1.x), the version string RVTools shows and the release date (KB 326316); used by import and convergence |
| `upgrade_paths` | Minimum source release for a direct upgrade to each target |
| `virtual_hardware` | Highest virtual hardware version each release creates |
| `vcf` | VCF 9.1 releases and GA dates, minimum versions, host and NIC minimums, licensing constants, the manual checklist, and `mgmt_sizing` (below) |
| `vcf.mgmt_sizing` | VCF 9.1 management component sizing for the Sizing page: Broadcom's fleet sizing models (Simple, High availability Small / Medium / Large) with their published vCPU, memory and disk totals for the first and for an additional VCF instance, the components and node counts of each model, the largest VM, optional add-ons (NSX Edge cluster, log management, real-time metrics, VCF Operations for networks, Avi controllers) and vCenter / NSX Manager appliance sizes for workload domains |
| `vcf.mgmt_sizing.vsan_policy` | vSAN storage-policy overhead by cluster size for ESA and OSA (`max_hosts`, `factor`, `layout`), used when the sizing asks for the vSAN default policy; `vcf.mgmt_sizing.applies_from` and a model's `min_release` mark the releases the models apply to |
| `vcf.mgmt_sizing.supervisor` | vSphere Supervisor control plane: VMs per model (1 simple, 3 high availability), sizes Tiny / Small / Medium / Large (vCPU, memory, disk) and the default size; added on top of Broadcom's model totals |
| `vcf.supervisor` | vSphere Supervisor rules: the Supervisor Kubernetes versions each 9.1.x vCenter supports (`k8s_by_release`, three minor versions per release), the HAProxy and classic NSX segment guidance, the NSX IP block warning and high thresholds (`ipblock_warn_pct`, `ipblock_crit_pct`) and their sources. Checklist items with `"requires": "supervisor"` are shown only when an export carries Supervisors, items with `"releases"` only for those target releases; a checklist item's `ref` names an entry in `sources` |
| `vcf.converge_import` | VCF 9.1 import and convergence rules: minimum vCenter, ESX, NSX and VDS versions per path, management-domain host minimums, the free-capacity reserve (`capacity_reserve_pct`), per-release lists of 8.0 U3 patches that cannot (or are not confirmed to) be converged or imported and per-release flags (`multi_vmk`, `mgmt_vlan_any`, `note`), the manual prerequisites (`conv-*`) and the source documents |
| `vcf.memory_tiering` | NVMe Memory Tiering rules for the Memory tiering page: minimum ESX, default / minimum / maximum DRAM : NVMe ratio (`default_ratio_pct` 100), tier cap (`max_tier_gib` 4096), the active-memory guideline (`active_dram_max_pct` 50), the large-VM threshold (512 GB and 64 vCPUs), the device, workload and DRAM-only texts, unsupported configurations, per-release notes (`9.0`: hardware RAID, reboot; `9.1`: software mirroring, no reboot) and the sources (vSphere 9.1 TechDocs, the VCF 9.1 blog and the guide's Memory Tiering list) |
| `vcf.vcf_operations` | VCF Operations exports: the first release VEAT Collector reads (`min_version` 9.1), the upgrade order (fleet first, then each instance; Fleet Lifecycle first from 9.1.1), the VCF Operations console paths for certificates, passwords and lifecycle used in the recommendations, and the sources (the VCF 9.1.1 certificate management announcement, KB 460153, KB 441964, KB 440630 and the VCF 9.1 upgrade guide). The bill of materials per release comes from the export itself (Fleet Lifecycle's release list) |
| `vcf.vcfa_migration` | Cloud Director to VCF Automation 9.1 migration: the source release the Migration Tool needs (`min_vcd` 10.6.2) and the releases that upgrade to it directly, the extensions supported on request only (`rpq_extensions`: pattern, name), the services the edge firewall migration does not carry (`fw_non_l4`), the object mapping (`mapping`: Cloud Director object, VCF Automation counterpart, `how` = tool / partial / verify / rebuild / none, note), the gap texts (`gaps`), the design texts (`design`) and the sources (VCF Automation 9.1 what's new and metadata pages, vDefend edge firewall migration pages, the Cloud Director 10.6.2 announcement, KB 451182, KB 455238 and the workload networking design page) |
| `vmware_components[]` | Signatures that recognise VMware appliances among the VMs (vCenter, NSX Manager and Edge, SDDC Manager, VCD cells, VCF/Aria Operations, logs, networks, Automation, HCX, SRM, vCLS, …): RE2 patterns for the annotation, the VM or DNS name and the guest OS, and whether the component can be replaced by a VCF management component |
| `sources` | The documents the entries were taken from |

Rules are evaluated in list order; the first match wins, so specific patterns go before general ones
(`E5-…v4` before `E5-…`). For `vmware_components` the strongest evidence wins first (annotation, then name
with the expected guest OS, then a distinctive name alone) and list order breaks ties, which is why
*VCF Operations for logs* is listed before *VCF Operations*. Packs that predate these two sections still
load: the sizing and detection data then come from the bundled pack.

## Confidence

Every entry has `"confidence": "verified"` or `"indicative"` and a `source`.

- **verified** — read from the cited Broadcom document when the pack was built. The baseline's verified
  entries are: the VCF 9.x CPU deprecated/discontinued lists (KB 318697, KB 428874), the ESX 9.1 device
  deprecations (VCF 9.1 Product Support Notes), the vSphere 9.0 guest OS changes, the ESXi build table
  (KB 2143832) and the VCF 9.1 back-in-time rule (KB 450972).
- **verified** (management sizing) — the per-model totals, components and node counts of the VCF 9.1 fleet
  sizing models (VCF 9.1 design guide, checked 2026-10-08) and the vCenter / NSX Manager appliance sizes.
- **indicative** — best knowledge, not re-checked line by line: CPU status on vSphere 7.0 and 8.0, the
  devices removed in 7.0/8.0, minimum releases for newer CPUs, vendor OS end-of-support dates, the per-node
  sizes shown next to each management component (they do not always add up to Broadcom's published totals),
  and the optional add-on footprints. The UI labels these and tells the reader to confirm them. For a
  specific design, the *Management Domain Sizing* tab of the VCF Planning and Preparation Workbook is
  authoritative.

Known gaps, by design: the pack does not contain the per-device PCI ID lists attached to KB 391170
(ESX 9.0 restricted and end-of-life devices), nor server-model certification. RVTools does not export PCI
IDs or exact adapter models for NICs, so those must be confirmed in the Broadcom Compatibility Guide.

## Updating

**Offline.** *System › Download active pack*, edit it (or obtain a newer one) on a connected machine,
then *System › Import pack*. From the shell: `python -m veat refdata pack.json`.

**Online.** Set the mode to Online and enter a URL under *System*, then *Refresh from URL*. The URL is
any HTTPS location you control that serves the JSON — an internal web server or an artifact repository.
VEAT never contacts a vendor service and has no default URL.

A pack is validated before it is activated (schema version, required sections, every regular expression
compiles); an invalid pack is rejected and the current one stays active. Projects are re-analysed
automatically the next time they are opened after the pack version changes. *Revert to bundled* removes
the imported pack.

When you change entries, bump `version` (it is what triggers re-analysis) and set `released`.

## Example: recording a change in CPU support

```json
{"id": "intel-clx", "vendor": "Intel", "family": "Xeon Scalable 2nd Gen (x2xx)", "codename": "Cascade Lake",
 "match": "(platinum|gold|silver|bronze)\\s+\\d2\\d\\d",
 "status": {"7.0": "supported", "8.0": "supported", "9.0": "deprecated", "9.1": "deprecated"},
 "confidence": "verified", "source": "kb318697",
 "note": "Deprecated in VCF 9.x: installer warns; planned to be discontinued in the next major release."}
```

To add a release (say 9.2): append it to `versions`, add a `"9.2"` status to every `cpu` entry (a CPU
without one is reported as unknown) and to the `drivers` and `guest_os` entries that are not simply
supported, add its `upgrade_paths` and `virtual_hardware` entries, and import the pack. The new target
appears in the Compatibility page and project settings without a code change. (The VCF readiness track is
evaluated against 9.1 specifically.)
