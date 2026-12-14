"""Canonical schema for RVTools exports.

Each RVTools tab maps to one typed DuckDB table. Columns are declared once as
``(canonical_name, type, "Header|Alternative header")`` and matched against the
workbook by *normalised* header, so differences between RVTools releases
(MB vs MiB, added or reordered columns, renamed tabs) do not matter. Columns that
a given export lacks load as NULL; unknown columns are ignored.

Types: s=VARCHAR  i=BIGINT  f=DOUBLE  b=BOOLEAN  t=TIMESTAMP
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_SQL_TYPES = {"s": "VARCHAR", "i": "BIGINT", "f": "DOUBLE", "b": "BOOLEAN", "t": "TIMESTAMP"}

_TS_FORMATS = (
    "['%Y/%m/%d %H:%M:%S', '%Y/%m/%d %H:%M', '%m/%d/%Y %H:%M:%S', '%m/%d/%Y %I:%M:%S %p', "
    "'%d/%m/%Y %H:%M:%S', '%d.%m.%Y %H:%M:%S', '%d-%m-%Y %H:%M:%S', '%Y/%m/%d', '%m/%d/%Y']"
)


def norm(header: object) -> str:
    """Normalise a header or sheet name for matching."""
    s = str(header or "").strip().lower().replace("#", " num ").replace("%", " pct ")
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return re.sub(r"\bmb\b", "mib", s)


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    aliases: tuple[str, ...]
    label: str = ""             # the header as written (first alternative), for display

    @property
    def sql_type(self) -> str:
        return _SQL_TYPES[self.type]

    def cast(self, src: str) -> str:
        """SQL expression casting the raw VARCHAR column ``src`` to this column's type."""
        if self.type == "s":
            return f"nullif(trim({src}), '')"
        if self.type == "f":
            return f"try_cast(replace(replace({src}, ',', ''), '%', '') AS DOUBLE)"
        if self.type == "i":
            return f"try_cast(round(try_cast(replace({src}, ',', '') AS DOUBLE)) AS BIGINT)"
        if self.type == "b":
            return (f"CASE lower(trim({src})) WHEN 'true' THEN true WHEN 'yes' THEN true WHEN '1' THEN true "
                    f"WHEN 'false' THEN false WHEN 'no' THEN false WHEN '0' THEN false END")
        return f"coalesce(try_cast({src} AS TIMESTAMP), try_strptime({src}, {_TS_FORMATS}))"


@dataclass(frozen=True)
class Tab:
    sheet: str
    table: str
    columns: tuple[Column, ...]
    required: bool = False
    # Written only by VEAT Collector (Supervisors, VPCs, GPUs): an RVTools export never has it, so its absence is normal.
    collector_only: bool = False
    # "vcenter" (RVTools / VEAT Collector vCenter workbook), "vcd" (VEAT Collector Cloud Director workbook, 1.8+),
    # "vcfops" (VEAT Collector VCF Operations workbook, 1.10+) or one of the as-built sources of VEAT Collector 1.11+
    # ("nsx", "sddcm", "vcfa", "avi", "recovery", "logs").
    kind: str = "vcenter"
    # A sheet newer collectors add to a workbook older ones wrote without it: not reported as missing.
    optional: bool = False

    @property
    def ddl(self) -> str:
        cols = ", ".join(f'"{c.name}" {c.sql_type}' for c in self.columns)
        return f'CREATE TABLE IF NOT EXISTS "{self.table}" (source_id INTEGER, {cols})'


def _tab(sheet: str, table: str, spec: str, required: bool = False, collector_only: bool = False, kind: str = "vcenter") -> Tab:
    cols = []
    for line in filter(str.strip, spec.splitlines()):
        name, typ, headers = (p.strip() for p in line.split(";", 2))
        cols.append(Column(name, typ, tuple(norm(h) for h in headers.split("|")), headers.split("|")[0].strip()))
    return Tab(sheet, table, tuple(cols), required, collector_only, kind)


def _wcp(sheet: str, table: str, spec: str) -> Tab:
    """A VEAT Collector Supervisor/VPC sheet (vSphere Automation API, read through vCenter)."""
    return _tab(sheet, table, spec + _SDK, collector_only=True)


_SDK = """
vcenter; s; VI SDK Server
vcenter_uuid; s; VI SDK UUID
"""


# Location and identity columns shared by every per-VM tab.
_VM_LOC = """
datacenter; s; Datacenter
cluster; s; Cluster
host; s; Host
vm_id; s; VM ID
vm_uuid; s; VM UUID
"""

TABS: tuple[Tab, ...] = (
    _tab("vInfo", "vm", """
vm; s; VM
powerstate; s; Powerstate
template; b; Template
srm_placeholder; b; SRM Placeholder
config_status; s; Config status
dns_name; s; DNS Name
connection_state; s; Connection state
guest_state; s; Guest state
heartbeat; s; Heartbeat
consolidation_needed; b; Consolidation Needed
poweron_time; t; PowerOn
creation_date; t; Creation date
cpus; i; CPUs
memory_mib; i; Memory
nics; i; NICs
disks; i; Disks
disk_capacity_mib; f; Total disk capacity MiB
min_evc_mode; s; min Required EVC Mode Key
latency_sensitivity; s; Latency Sensitivity
enable_uuid; b; EnableUUID
cbt; b; CBT
primary_ip; s; Primary IP Address
network_1; s; Network #1
network_2; s; Network #2
resource_pool; s; Resource pool
folder; s; Folder
vapp; s; vApp
das_protection; b; DAS protection
ft_state; s; FT State
ft_role; s; FT Role
provisioned_mib; f; Provisioned MiB
in_use_mib; f; In Use MiB
unshared_mib; f; Unshared MiB
ha_restart_priority; s; HA Restart Priority
ha_isolation_response; s; HA Isolation Response
ha_vm_monitoring; s; HA VM Monitoring
cluster_rules; s; Cluster rule(s)
cluster_rule_names; s; Cluster rule name(s)
secure_boot; b; EFI Secure boot
firmware; s; Firmware
hw_version; s; HW version
hw_upgrade_status; s; HW upgrade status
hw_upgrade_policy; s; HW upgrade policy
path; s; Path
annotation; s; Annotation
os_config; s; OS according to the configuration file
os_tools; s; OS according to the VMware Tools
smbios_uuid; s; SMBIOS UUID
vcenter; s; VI SDK Server
vcenter_uuid; s; VI SDK UUID
""" + _VM_LOC, required=True),
    _tab("vCPU", "vm_cpu", """
vm; s; VM
sockets; i; Sockets
cores_per_socket; i; Cores p/s
max_mhz; f; Max
overall_mhz; f; Overall
cpu_level; s; Level
cpu_shares; i; Shares
cpu_reservation; f; Reservation
cpu_entitlement; f; Entitlement
cpu_limit; f; Limit
cpu_hot_add; b; Hot Add
cpu_hot_remove; b; Hot Remove
numa_hotadd_exposed; b; Numa Hotadd Exposed
""" + _VM_LOC),
    _tab("vMemory", "vm_mem", """
vm; s; VM
size_mib; f; Size MiB
mem_reservation_locked; b; Memory Reservation Locked To Max
overhead_mib; f; Overhead
consumed_mib; f; Consumed
private_mib; f; Private
shared_mib; f; Shared
swapped_mib; f; Swapped
ballooned_mib; f; Ballooned
active_mib; f; Active
mem_entitlement; f; Entitlement
mem_level; s; Level
mem_shares; i; Shares
mem_reservation; f; Reservation
mem_limit; f; Limit
mem_hot_add; b; Hot Add
""" + _VM_LOC),
    _tab("vDisk", "vm_disk", """
vm; s; VM
powerstate; s; Powerstate
template; b; Template
disk; s; Disk
disk_key; s; Disk Key
capacity_mib; f; Capacity MiB
raw; b; Raw
disk_mode; s; Disk Mode
sharing_mode; s; Sharing mode
thin; b; Thin
eagerly_scrub; b; Eagerly Scrub
controller; s; Controller
label; s; Label
scsi_unit; s; SCSI Unit #
shared_bus; s; Shared Bus
path; s; Path
raw_lun_id; s; Raw LUN ID
raw_comp_mode; s; Raw Comp. Mode
""" + _VM_LOC),
    _tab("vPartition", "vm_partition", """
vm; s; VM
powerstate; s; Powerstate
disk; s; Disk
capacity_mib; f; Capacity MiB
consumed_mib; f; Consumed MiB
free_mib; f; Free MiB
free_pct; f; Free %
""" + _VM_LOC),
    _tab("vNetwork", "vm_nic", """
vm; s; VM
powerstate; s; Powerstate
template; b; Template
nic_label; s; NIC label
adapter; s; Adapter
network; s; Network
switch; s; Switch
connected; b; Connected
starts_connected; b; Starts Connected
mac; s; Mac Address
mac_type; s; Type
ipv4; s; IPv4 Address
ipv6; s; IPv6 Address
direct_path_io; b; Direct Path IO
""" + _VM_LOC),
    _tab("vCD", "vm_cd", """
vm; s; VM
powerstate; s; Powerstate
device_node; s; Device Node
connected; b; Connected
starts_connected; b; Starts Connected
device_type; s; Device Type
""" + _VM_LOC),
    _tab("vUSB", "vm_usb", """
vm; s; VM
powerstate; s; Powerstate
device_node; s; Device Node
device_type; s; Device Type
connected; b; Connected
""" + _VM_LOC),
    _tab("vSnapshot", "vm_snapshot", """
vm; s; VM
powerstate; s; Powerstate
name; s; Name
description; s; Description
taken; t; Date / time
filename; s; Filename
size_vmsn_mib; f; Size MiB (vmsn)
size_total_mib; f; Size MiB (total)
quiesced; b; Quiesced
state; s; State
""" + _VM_LOC),
    _tab("vTools", "vm_tools", """
vm; s; VM
tools_status; s; Tools
tools_version; s; Tools Version
tools_required_version; s; Required Version
tools_upgradeable; b; Upgradeable
tools_upgrade_policy; s; Upgrade Policy
tools_sync_time; b; Sync time
""" + _VM_LOC),
    _tab("vRP", "resource_pool", """
name; s; Resource Pool name
path; s; Resource Pool path
status; s; Status
vms_total; i; # VMs total
vms; i; # VMs
vcpus; i; # vCPUs
cpu_limit; f; CPU limit
cpu_reservation; f; CPU reservation
cpu_level; s; CPU level
cpu_expandable; b; CPU expandableReservation
mem_limit; f; Mem limit
mem_reservation; f; Mem reservation
mem_level; s; Mem level
mem_expandable; b; Mem expandableReservation
"""),
    _tab("vCluster", "cluster", """
name; s; Name
config_status; s; Config status
overall_status; s; OverallStatus
num_hosts; i; NumHosts
num_effective_hosts; i; numEffectiveHosts
total_cpu_mhz; f; TotalCpu
num_cpu_cores; i; NumCpuCores
num_cpu_threads; i; NumCpuThreads
effective_cpu_mhz; f; Effective Cpu
total_memory_mib; f; TotalMemory
effective_memory_mib; f; Effective Memory
num_vmotions; i; Num VMotions
ha_enabled; b; HA enabled
failover_level; i; Failover Level
admission_control; b; AdmissionControlEnabled
host_monitoring; s; Host monitoring
isolation_response; s; Isolation Response
restart_priority; s; Restart Priority
vm_monitoring; s; VM Monitoring
drs_enabled; b; DRS enabled
drs_behavior; s; DRS default VM behavior
drs_vmotion_rate; i; DRS vmotion rate
dpm_enabled; b; DPM enabled
datacenter; s; Datacenter
object_id; s; Object ID
"""),
    _tab("vHost", "host", """
host; s; Host
datacenter; s; Datacenter
cluster; s; Cluster
config_status; s; Config status
maintenance_mode; b; in Maintenance Mode
quarantine_mode; b; in Quarantine Mode
vsan_fault_domain; s; vSAN Fault Domain Name
cpu_model; s; CPU Model
speed_mhz; f; Speed
ht_available; b; HT Available
ht_active; b; HT Active
num_cpu; i; # CPU
cores_per_cpu; i; Cores per CPU
num_cores; i; # Cores
cpu_usage_pct; f; CPU usage %
memory_mib; f; # Memory
memory_tiering; s; Memory Tiering Type
tier_nvme_mib; f; Memory Tier NVMe MiB
tier_nvme_pct; f; Memory Tier NVMe %
pmem_mib; f; Persistent Memory MiB
memory_usage_pct; f; Memory usage %
num_nics; i; # NICs
num_hbas; i; # HBAs
vms_total; i; # VMs total
vms; i; # VMs
vcpus; i; # vCPUs
vram_mib; f; vRAM
vm_used_memory_mib; f; VM Used memory
vm_swapped_mib; f; VM Memory Swapped
vm_ballooned_mib; f; VM Memory Ballooned
vmotion_support; b; VMotion support
current_evc; s; Current EVC
max_evc; s; Max EVC
license; s; Assigned License(s)
power_policy; s; Host Power Policy
esx_version; s; ESX Version
boot_time; t; Boot time
dns_servers; s; DNS Servers
dhcp; b; DHCP
domain; s; Domain
ntp_servers; s; NTP Server(s)
ntpd_running; b; NTPD running
time_zone; s; Time Zone Name|Time Zone
vendor; s; Vendor
model; s; Model
serial_number; s; Serial number
service_tag; s; Service tag
bios_vendor; s; BIOS Vendor
bios_version; s; BIOS Version
bios_date; t; BIOS Date
cert_expiry; t; Certificate Expiry Date
cert_status; s; Certificate Status
object_id; s; Object ID
uuid; s; UUID
vcenter; s; VI SDK Server
""", required=True),
    _tab("vHBA", "host_hba", """
host; s; Host
datacenter; s; Datacenter
cluster; s; Cluster
device; s; Device
hba_type; s; Type
status; s; Status
bus; s; Bus
pci; s; Pci
driver; s; Driver
model; s; Model
wwn; s; WWN
"""),
    _tab("vNIC", "host_nic", """
host; s; Host
datacenter; s; Datacenter
cluster; s; Cluster
device; s; Network Device
driver; s; Driver
speed_mbps; i; Speed
duplex; b; Duplex
mac; s; MAC
switch; s; Switch
uplink_port; s; Uplink port
pci; s; PCI
model; s; Model|NIC Model|Device Model
vendor; s; Vendor
vid; s; VID
did; s; DID
svid; s; SVID
ssid; s; SSID
"""),
    _tab("vSwitch", "vswitch", """
host; s; Host
datacenter; s; Datacenter
cluster; s; Cluster
switch; s; Switch
num_ports; i; # Ports
free_ports; i; Free Ports
promiscuous; b; Promiscuous Mode
mac_changes; b; Mac Changes
forged_transmits; b; Forged Transmits
policy; s; Policy
mtu; i; MTU
"""),
    _tab("vPort", "vport", """
host; s; Host
datacenter; s; Datacenter
cluster; s; Cluster
port_group; s; Port Group
switch; s; Switch
vlan; s; VLAN
promiscuous; b; Promiscuous Mode
mac_changes; b; Mac Changes
forged_transmits; b; Forged Transmits
policy; s; Policy
"""),
    _tab("dvSwitch", "dvswitch", """
switch; s; Switch
datacenter; s; Datacenter
name; s; Name
vendor; s; Vendor
version; s; Version
host_members; s; Host members
max_ports; i; Max Ports
num_ports; i; # Ports
num_vms; i; # VMs
cdp_type; s; CDP Type
cdp_operation; s; CDP Operation
lacp_name; s; LACP Name
lacp_mode; s; LACP Mode
max_mtu; i; Max MTU
object_id; s; Object ID
"""),
    _tab("dvPort", "dvport", """
port; s; Port
switch; s; Switch
port_type; s; Type
num_ports; i; # Ports
vlan; s; VLAN
blocked; b; Blocked
promiscuous; b; Allow Promiscuous
mac_changes; b; Mac Changes
forged_transmits; b; Forged Transmits
active_uplink; s; Active Uplink
standby_uplink; s; Standby Uplink
policy; s; Policy
object_id; s; Object ID
"""),
    _tab("vSC_VMK", "vmk", """
host; s; Host
datacenter; s; Datacenter
cluster; s; Cluster
port_group; s; Port Group
device; s; Device
mac; s; Mac Address
dhcp; b; DHCP
ip; s; IP Address
ipv6; s; IP 6 Address
subnet_mask; s; Subnet mask
gateway; s; Gateway
mtu; i; MTU
"""),
    _tab("vDatastore", "datastore", """
name; s; Name
config_status; s; Config status
address; s; Address
accessible; b; Accessible
ds_type; s; Type
vms_total; i; # VMs total
vms; i; # VMs
capacity_mib; f; Capacity MiB
provisioned_mib; f; Provisioned MiB
in_use_mib; f; In Use MiB
free_mib; f; Free MiB
free_pct; f; Free %
sioc_enabled; b; SIOC enabled
num_hosts; i; # Hosts
hosts; s; Hosts
ds_cluster; s; Cluster name
block_size; i; Block size
num_extents; i; # Extents
major_version; i; Major Version
version; s; Version
vmfs_upgradeable; b; VMFS Upgradeable
mha; b; MHA
url; s; URL
object_id; s; Object ID
"""),
    _tab("vMultiPath", "multipath", """
host; s; Host
cluster; s; Cluster
datacenter; s; Datacenter
datastore; s; Datastore
disk; s; Disk
display_name; s; Display name
policy; s; Policy
oper_state; s; Oper. State
path_1_state; s; Path 1 state
path_2_state; s; Path 2 state
path_3_state; s; Path 3 state
path_4_state; s; Path 4 state
path_5_state; s; Path 5 state
path_6_state; s; Path 6 state
path_7_state; s; Path 7 state
path_8_state; s; Path 8 state
vendor; s; Vendor
model; s; Model
"""),
    _tab("vLicense", "license", """
name; s; Name
license_key; s; Key
cost_unit; s; Cost Unit
total; s; Total
used; s; Used
expiration; s; Expiration Date
features; s; Features
"""),
    _tab("vHealth", "health", """
name; s; Name
message; s; Message
message_type; s; Message type
"""),
    _tab("vSource", "vsource", """
name; s; Name
os_type; s; OS type
api_type; s; API type
api_version; s; API version
version; s; Version
patch_level; s; Patch level
build; s; Build
fullname; s; Fullname
product_name; s; Product name
vcenter; s; VI SDK Server
vcenter_uuid; s; VI SDK UUID
"""),
    _tab("vMetaData", "vmeta", """
rvtools_major; s; RVTools major version
rvtools_version; s; RVTools version
collector_major; s; VEAT-Collector major version
collector_version; s; VEAT-Collector version
xlsx_version; s; xlsx version
server; s; Server
execution_time; s; ExecutionTime|Execution Time|xlsx creation datetime
"""),
    # ---- VEAT Collector 1.6+: the physical GPUs of the hosts and the GPU devices of the VMs. PCI IDs: 4 hex digits.
    _tab("vHostGPU", "host_gpu", """
host; s; Host
datacenter; s; Datacenter
cluster; s; Cluster
pci; s; PCI
model; s; Model
vendor; s; Vendor
vid; s; VID
did; s; DID
svid; s; SVID
ssid; s; SSID
graphics_type; s; Graphics type
configured_type; s; Configured type
memory_mib; f; Memory MiB
pt_capable; b; Passthrough capable
pt_enabled; b; Passthrough enabled
pt_active; b; Passthrough active
sriov_vfs; i; SR-IOV VFs
num_vms; i; # VMs
vms; s; VMs
assignment_policy; s; Assignment policy
host_vgpu_profiles; s; Host vGPU profiles
""" + _SDK, collector_only=True),
    _tab("vVMGPU", "vm_gpu", """
vm; s; VM
powerstate; s; Powerstate
template; b; Template
device; s; Device
gpu_type; s; Type
vgpu_profile; s; vGPU profile
model; s; Model
vendor; s; Vendor
vid; s; VID
did; s; DID
pci; s; PCI
custom_label; s; Custom label
vmotion_supported; b; vMotion supported
renderer_3d; s; 3D renderer
graphics_memory_mib; f; Graphics memory MiB
os_config; s; OS according to the configuration file
os_tools; s; OS according to the VMware Tools
""" + _VM_LOC + _SDK, collector_only=True),
    # ---- VEAT Collector 1.7+: every local disk and NVMe device of the hosts, with what already uses it.
    _tab("vHostDisk", "host_disk", """
host; s; Host
datacenter; s; Datacenter
cluster; s; Cluster
device; s; Device
display_name; s; Display name
nvme; b; NVMe
local; b; Local
ssd; b; SSD
transport; s; Transport
adapter; s; Adapter
adapter_model; s; Adapter model
driver; s; Driver
vendor; s; Vendor
model; s; Model
revision; s; Revision
serial; s; Serial #
capacity_mib; f; Capacity MiB
block_size; i; Block size
oper_state; s; Oper. State
partitions; i; Partitions
used_by; s; Used by
datastores; s; Datastores
vsan; s; vSAN
memory_tier; b; Memory tier
""" + _SDK, collector_only=True),
    # ---- VEAT Collector 1.3+: vSphere Supervisors and the NSX VPCs vCenter shows. Lists are ", "-separated.
    _wcp("vSupervisor", "sv", """
supervisor; s; Supervisor
supervisor_id; s; Supervisor ID
config_status; s; Config status
k8s_status; s; Kubernetes status
k8s_version; s; Kubernetes version
available_versions; s; Available versions
last_upgraded; s; Last upgraded
clusters; s; Clusters
datacenter; s; Datacenter
zones; s; Zones
size; s; Size
network_provider; s; Network provider
api_endpoint; s; API endpoint
api_mgmt_endpoint; s; API server management endpoint
api_cluster_endpoint; s; API server cluster endpoint
api_dns_names; s; API server DNS names
api_servers; s; API servers
cp_network; s; Control plane network
cp_ip_mode; s; Control plane IP mode
cp_start_ip; s; Control plane starting IP
cp_ip_count; i; Control plane IP count
cp_subnet_mask; s; Control plane subnet mask
cp_gateway; s; Control plane gateway
cp_floating_ip; s; Control plane floating IP
cp_dns; s; Control plane DNS servers
cp_dns_search; s; Control plane DNS search domains
cp_ntp; s; Control plane NTP servers
wl_dns; s; Workload DNS servers
wl_ntp; s; Workload NTP servers
primary_wl_network; s; Primary workload network
wl_networks; s; Workload networks
service_cidr; s; Service CIDR
pod_cidrs; s; Pod CIDRs
ingress_cidrs; s; Ingress CIDRs
egress_cidrs; s; Egress CIDRs
ns_subnet_prefix; i; Namespace subnet prefix
routed_mode; b; Routed mode
dvs; s; Distributed switch
nsx_edge_cluster; s; NSX edge cluster
nsx_t0; s; NSX tier-0 gateway
nsx_project; s; NSX project
vpc_profile; s; VPC connectivity profile
default_private_cidrs; s; Default private CIDRs
load_balancers; s; Load balancers
cp_storage_policy; s; Control plane storage policy
ephemeral_storage_policy; s; Ephemeral storage policy
image_storage_policy; s; Image storage policy
image_registry; s; Default image registry
content_libraries; s; Content libraries
vsphere_pods; b; vSphere Pods
services_enabled; b; Supervisor Services enabled
cpu_used_mhz; f; CPU used MHz
cpu_capacity_mhz; f; CPU capacity MHz
mem_used_mib; f; Memory used MiB
mem_capacity_mib; f; Memory capacity MiB
storage_used_mib; f; Storage used MiB
storage_capacity_mib; f; Storage capacity MiB
namespaces; i; Namespaces
services; s; Supervisor Services
messages; s; Messages
"""),
    _wcp("vSupervisorNet", "sv_net", """
supervisor; s; Supervisor
network; s; Network
is_primary; b; Primary
network_provider; s; Network provider
port_group; s; Port group
ip_mode; s; IP mode
address_ranges; s; Address ranges
subnet_mask; s; Subnet mask
gateway; s; Gateway
ns_cidrs; s; Namespace network CIDRs
ingress_cidrs; s; Ingress CIDRs
egress_cidrs; s; Egress CIDRs
nsx_t0; s; NSX tier-0 gateway
subnet_prefix; i; Subnet prefix length
routed_mode; b; Routed mode
namespaces; s; Namespaces
"""),
    _wcp("vSupervisorService", "sv_service", """
service; s; Service
service_id; s; Service ID
state; s; State
description; s; Description
versions; s; Versions
supervisor; s; Supervisor
installed_version; s; Installed version
desired_version; s; Desired version
config_status; s; Config status
"""),
    _wcp("vNamespace", "sv_namespace", """
namespace; s; Namespace
supervisor; s; Supervisor
clusters; s; Clusters
config_status; s; Config status
description; s; Description
self_service; b; Self-service
creator; s; Creator
cpu_used_mhz; f; CPU used MHz
mem_used_mib; f; Memory used MiB
storage_used_mib; f; Storage used MiB
cpu_limit_mhz; f; CPU limit MHz
mem_limit_mib; f; Memory limit MiB
storage_limit_mib; f; Storage limit MiB
storage_policies; s; Storage policies
vm_classes; s; VM classes
content_libraries; s; Content libraries
zones; s; Zones
network_provider; s; Network provider
networks; s; Networks
vpc; s; VPC
vpc_private_cidrs; s; VPC private CIDRs
default_subnet_size; i; Default subnet size
access; s; Access
messages; s; Messages
"""),
    _wcp("vVMClass", "sv_vmclass", """
vm_class; s; VM class
vcpus; i; vCPUs
memory_mib; f; Memory MiB
cpu_reservation_pct; f; CPU reservation %
mem_reservation_pct; f; Memory reservation %
vgpu_profiles; s; vGPU profiles
dpio_devices; s; DirectPath I/O devices
namespaces; s; Namespaces
vms; i; VMs
config_status; s; Config status
description; s; Description
"""),
    _wcp("vZone", "sv_zone", """
zone; s; Zone
description; s; Description
clusters; s; Clusters
supervisors; s; Supervisors
namespaces; s; Namespaces
"""),
    _wcp("vNSXProject", "nsx_project", """
project; s; Project
project_id; s; Project ID
is_default; b; Default
description; s; Description
nsx_path; s; NSX path
external_id; s; External ID
gateways; s; Gateways
edge_clusters; s; Edge clusters
external_ip_blocks; s; External IP blocks
vpc_profiles; s; VPC connectivity profiles
vpcs; s; VPCs
"""),
    _wcp("vVPC", "nsx_vpc", """
vpc; s; VPC
vpc_id; s; VPC ID
project; s; Project
nsx_path; s; NSX path
external_id; s; External ID
vpc_profile; s; VPC connectivity profile
private_cidrs; s; Private CIDRs
subnets; s; Subnets
namespaces; s; Namespaces
"""),
    _wcp("vVPCSubnet", "nsx_vpc_subnet", """
subnet; s; Subnet
subnet_id; s; Subnet ID
external_id; s; External ID
vpc; s; VPC
vpc_id; s; VPC ID
project; s; Project
"""),
    _wcp("vVPCProfile", "nsx_vpc_profile", """
profile; s; Profile
profile_id; s; Profile ID
project; s; Project
is_default; b; Default
description; s; Description
nsx_path; s; NSX path
transit_gateway; s; Transit gateway
network_stack; s; Network stack
external_ip_blocks; s; External IP blocks
private_tgw_ip_blocks; s; Private TGW IP blocks
"""),
    _wcp("vIPBlock", "nsx_ip_block", """
ip_block; s; IP block
project; s; Project
kind; s; Kind
nsx_path; s; NSX path
cidrs; s; CIDRs
ranges; s; Ranges
used_ips; i; Used IPs
available_ips; i; Available IPs
available_ranges; s; Available ranges
vpc_profiles; s; VPC connectivity profiles
"""),
)


# ---------------------------------------------------------------------------------------------------------------
# VMware Cloud Director, as VEAT Collector 1.8+ writes it (`collect --source vcd`): a separate workbook
# `VEAT-Collector_vcd_export_<stamp>.xlsx` whose sheets all start with "vcd" and end with `VCD Server`.
# Tables are named cd_* (``vcd_vm`` is the tenant view VEAT infers from vCenter names).

def _vcd(sheet: str, table: str, spec: str, required: bool = False) -> Tab:
    return _tab(sheet, table, spec + "\nvcd_server; s; VCD Server", required=required, collector_only=True, kind="vcd")


_ROLE = """
name; s; Name
read_only; b; Read only
publish_all; b; Published to all
tenants; s; Tenants
bundle_key; s; Bundle key
description; s; Description
"""

VCD_TABS: tuple[Tab, ...] = (
    _vcd("vcdSite", "cd_site", """
site; s; Site
version; s; Cloud Director version
api_version; s; API version
cells; i; Cells
vcenters; i; vCenters
nsx_managers; i; NSX Managers
pvdcs; i; Provider VDCs
orgs; i; Organizations
vdcs; i; Org VDCs
edges; i; Edge gateways
networks; i; Org VDC networks
vapps; i; vApps
vms; i; VMs
vms_on; i; Powered-on VMs
collected_as; s; Collected as
""", required=True),
    _vcd("vcdCell", "cd_cell", """
name; s; Name
primary_ip; s; Primary IP
active; b; Active
version; s; Version
build_date; t; Build date
"""),
    _vcd("vcdVCenter", "cd_vcenter", """
name; s; Name
url; s; URL
version; s; Version
enabled; b; Enabled
status; s; Status
listener_state; s; Listener state
cluster_health; s; Cluster health
supported; b; Supported
busy; b; Busy
tenant_scoped; b; Tenant scoped
provider_scoped; b; Provider scoped
clusters; i; Clusters
vms; i; VMs
vms_on; i; Powered-on VMs
cpu_total_mhz; i; CPU total MHz
cpu_reserved_mhz; i; CPU reserved MHz
mem_total_mib; i; Memory total MiB
mem_reserved_mib; i; Memory reserved MiB
disk_mib; i; Disk MiB
disk_free_mib; i; Disk free MiB
disk_uncommitted_mib; i; Disk uncommitted MiB
nsxv_manager; s; NSX-V Manager
proxy; b; Proxy
uuid; s; UUID
"""),
    _vcd("vcdNsxManager", "cd_nsx", """
name; s; Name
url; s; URL
deployment_type; s; Deployment type
provider_scope; s; Network provider scope
description; s; Description
id; s; Id
"""),
    _vcd("vcdProviderVdc", "cd_pvdc", """
name; s; Name
enabled; b; Enabled
status; s; Status
vcenter; s; vCenter
cpu_alloc_mhz; i; CPU allocation MHz
cpu_limit_mhz; i; CPU limit MHz
cpu_used_mhz; i; CPU used MHz
mem_alloc_mib; i; Memory allocation MiB
mem_limit_mib; i; Memory limit MiB
mem_used_mib; i; Memory used MiB
storage_alloc_mib; i; Storage allocation MiB
storage_limit_mib; i; Storage limit MiB
storage_used_mib; i; Storage used MiB
datastores; i; Datastores
storage_policies; i; Storage policies
resource_pools; i; Resource pools
vdcs; i; Org VDCs
network_provider; s; Network provider
compute_scope; s; Compute provider scope
k8s; b; Kubernetes enabled
gpu; b; GPU enabled
id; s; Id
"""),
    _vcd("vcdPvdcStoragePolicy", "cd_pvdc_sp", """
name; s; Name
pvdc; s; Provider VDC
enabled; b; Enabled
total_mib; i; Total MiB
used_mib; i; Used MiB
allocated_mib; i; Allocated MiB
provisioned_mib; i; Provisioned MiB
requested_mib; i; Requested MiB
iops_limiting; b; IOPS limiting
iops_capacity; i; IOPS capacity
iops_allocated; i; IOPS allocated
vcenter; s; vCenter
moref; s; Storage policy MoRef
"""),
    _vcd("vcdHost", "cd_host", """
name; s; Name
vcenter; s; vCenter
version; s; Version
connection_state; s; Connection state
maintenance; b; Maintenance mode
supported; b; Supported
hung; b; Hung
busy; b; Busy
vms; i; VMs
state; i; State
"""),
    _vcd("vcdDatastore", "cd_ds", """
name; s; Name
vcenter; s; vCenter
type; s; Type
enabled; b; Enabled
capacity_mib; i; Capacity MiB
used_mib; i; Used MiB
free_pct; f; Free %
provisioned_mib; i; Provisioned MiB
requested_mib; i; Requested MiB
pvdcs; i; Provider VDCs
ds_cluster; b; Datastore cluster
iops_capacity; i; IOPS capacity
iops_allocated; i; IOPS allocated
moref; s; MoRef
"""),
    _vcd("vcdNetworkPool", "cd_netpool", """
name; s; Name
type; s; Type
status; s; Status
promiscuous; b; Promiscuous mode
backings_total; i; Backings total
backings_used; i; Backings used
transport_zone; s; Transport zone
network_provider; s; Network provider
description; s; Description
"""),
    _vcd("vcdExternalNetwork", "cd_extnet", """
name; s; Name
backing_type; s; Backing type
backing; s; Backing
network_provider; s; Network provider
gateway_cidr; s; Gateway CIDR
ip_ranges; s; IP ranges
dns; s; DNS
total_ips; i; Total IPs
used_ips; i; Used IPs
dedicated_org; s; Dedicated organization
dedicated_edge; s; Dedicated edge gateway
ip_spaces; b; Using IP Spaces
status; s; Status
description; s; Description
"""),
    _vcd("vcdIpSpace", "cd_ipspace", """
name; s; Name
type; s; Type
org; s; Organization
internal_scopes; s; Internal scopes
external_scope; s; External scope
ip_ranges; s; IP ranges
default_fip_quota; i; Default floating IP quota
prefixes; s; Prefixes
fip_total; i; Floating IPs total
fip_allocated; i; Floating IPs allocated
fip_used; i; Floating IPs used
prefixes_total; i; Prefixes total
prefixes_allocated; i; Prefixes allocated
route_adv; b; Route advertisement
status; s; Status
description; s; Description
"""),
    _vcd("vcdEdgeCluster", "cd_edge_cluster", """
name; s; Name
nodes; i; Nodes
orgs; i; Organizations
edges; i; Edge gateways
avg_cpu_pct; f; Average CPU %
avg_mem_pct; f; Average memory %
deployment_type; s; Deployment type
node_type; s; Node type
nsx_manager; s; NSX Manager
backing_id; s; Backing id
description; s; Description
"""),
    _vcd("vcdComputePolicy", "cd_cpolicy", """
name; s; Name
type; s; Type
sizing_only; b; Sizing only
vcpus; i; vCPUs
cores_per_socket; i; Cores per socket
cpu_speed_mhz; i; CPU speed MHz
memory_mib; i; Memory MiB
cpu_reservation; f; CPU reservation
mem_reservation; f; Memory reservation
cpu_limit_mhz; i; CPU limit MHz
mem_limit_mib; i; Memory limit MiB
cpu_shares; i; CPU shares
mem_shares; i; Memory shares
vgpu; b; vGPU
vgpu_profiles; s; vGPU profiles
pvdc_policy; s; Provider VDC policy
auto_generated; b; Auto-generated
vdcs; i; Org VDCs
description; s; Description
"""),
    _vcd("vcdGlobalRole", "cd_global_role", _ROLE),
    _vcd("vcdRightsBundle", "cd_bundle", _ROLE),
    _vcd("vcdCertificate", "cd_cert", """
alias; s; Alias
subject; s; Subject
issuer; s; Issuer
valid_from; t; Valid from
valid_until; t; Valid until
days_left; i; Days left
description; s; Description
"""),
    _vcd("vcdPlugin", "cd_plugin", """
name; s; Name
vendor; s; Vendor
version; s; Version
enabled; b; Enabled
provider_scoped; b; Provider scoped
tenant_scoped; b; Tenant scoped
status; s; Status
license; s; License
description; s; Description
"""),
    _vcd("vcdSettings", "cd_setting", """
area; s; Area
setting; s; Setting
value; s; Value
"""),
    _vcd("vcdOrg", "cd_org", """
name; s; Name
display_name; s; Display name
enabled; b; Enabled
vdcs; i; Org VDCs
catalogs; i; Catalogs
vapps; i; vApps
running_vms; i; Running VMs
users; i; Users
named_disks; i; Named disks
can_manage_orgs; b; Can manage orgs
can_publish; b; Can publish
managed_by; s; Managed by
classic_tenant; b; Classic tenant
deployed_vm_quota; i; Deployed VM quota
stored_vm_quota; i; Stored VM quota
can_publish_catalogs; b; Can publish catalogs
can_publish_externally; b; Can publish externally
can_subscribe; b; Can subscribe
runtime_lease_s; i; vApp runtime lease (s)
storage_lease_s; i; vApp storage lease (s)
poweroff_at_lease; b; Power off at runtime lease expiry
delete_at_lease; b; Delete at storage lease expiry
template_lease_s; i; Template storage lease (s)
ldap_mode; s; LDAP mode
lockout; b; Account lockout
invalid_logins; i; Invalid logins before lockout
description; s; Description
id; s; Id
"""),
    _vcd("vcdOrgSettings", "cd_org_setting", """
org; s; Organization
area; s; Area
setting; s; Setting
value; s; Value
"""),
    _vcd("vcdOrgVdc", "cd_vdc", """
name; s; Name
org; s; Organization
enabled; b; Enabled
status; s; Status
allocation_model; s; Allocation model
pvdc; s; Provider VDC
vcenter; s; vCenter
network_pool; s; Network pool
network_provider; s; Network provider
cpu_alloc_mhz; i; CPU allocation MHz
cpu_limit_mhz; i; CPU limit MHz
cpu_reserved_mhz; i; CPU reserved MHz
cpu_used_mhz; i; CPU used MHz
cpu_guaranteed_pct; f; CPU guaranteed %
vcpu_speed_mhz; i; vCPU speed MHz
mem_alloc_mib; i; Memory allocation MiB
mem_limit_mib; i; Memory limit MiB
mem_reserved_mib; i; Memory reserved MiB
mem_used_mib; i; Memory used MiB
mem_guaranteed_pct; f; Memory guaranteed %
storage_limit_mib; i; Storage limit MiB
storage_used_mib; i; Storage used MiB
thin; b; Thin provisioning
fast_provisioning; b; Fast provisioning
elastic; b; Elastic
mem_overhead; b; Include memory overhead
vm_quota; i; VM quota
nic_quota; i; NIC quota
network_quota; i; Network quota
networks; i; Networks
vapps; i; vApps
vms; i; VMs
running_vms; i; Running VMs
templates; i; Templates
media; i; Media
named_disks; i; Named disks
storage_policies; i; Storage policies
default_vm_policy; s; Default VM policy
vgpu; b; vGPU enabled
k8s_policies; i; Kubernetes policies
description; s; Description
id; s; Id
"""),
    _vcd("vcdVdcStoragePolicy", "cd_vdc_sp", """
name; s; Name
vdc; s; Org VDC
org; s; Organization
enabled; b; Enabled
is_default; b; Default
limit_mib; i; Limit MiB
used_mib; i; Used MiB
used_pct; f; Used %
iops_limit; i; IOPS limit
iops_allocated; i; IOPS allocated
disk_iops; b; Disk IOPS enabled
vcenter; s; vCenter
moref; s; Storage policy MoRef
"""),
    _vcd("vcdVdcComputePolicy", "cd_vdc_cpolicy", """
policy; s; VM policy
type; s; Type
sizing_only; b; Sizing only
vdc; s; Org VDC
org; s; Organization
is_default; b; Default
"""),
    _vcd("vcdVdcGroup", "cd_vdcgroup", """
name; s; Name
org; s; Organization
type; s; Type
status; s; Status
dfw; b; Distributed firewall
local_egress; b; Local egress
universal; b; Universal networking
network_provider; s; Network provider
vdcs; s; Org VDCs
vdc_count; i; Org VDC count
description; s; Description
"""),
    _vcd("vcdEdgeGateway", "cd_edge", """
name; s; Name
org; s; Organization
owner; s; Owner
owner_type; s; Owner type
status; s; Status
uplink; s; Uplink
uplinks; i; Uplinks
primary_ip; s; Primary IP
gateway_cidr; s; Gateway CIDR
allocated_ips; i; Allocated IPs
used_ips; i; Used IPs
ip_spaces; b; Using IP Spaces
dedicated; b; Dedicated uplink
distributed_routing; b; Distributed routing
edge_cluster; s; Edge cluster
nsx_manager; s; NSX Manager
backing_id; s; Backing id
networks; i; Org VDC networks
nat_rules; i; NAT rules
fw_rules; i; Firewall rules
ipsec_tunnels; i; IPsec tunnels
bgp; b; BGP
local_as; s; Local AS
bgp_neighbors; i; BGP neighbors
dns_forwarder; b; DNS forwarder
dhcp_forwarder; b; DHCP forwarder
load_balancer; b; Load balancer
description; s; Description
id; s; Id
"""),
    _vcd("vcdNatRule", "cd_nat", """
edge; s; Edge gateway
org; s; Organization
name; s; Name
type; s; Type
enabled; b; Enabled
external_addresses; s; External addresses
internal_addresses; s; Internal addresses
external_port; s; External port
internal_port; s; Internal port
application; s; Application
snat_destination; s; SNAT destination
firewall_match; s; Firewall match
priority; i; Priority
logging; b; Logging
system_rule; b; System rule
applied_to; s; Applied to
description; s; Description
"""),
    _vcd("vcdFirewallRule", "cd_fw", """
edge; s; Edge gateway
org; s; Organization
category; s; Category
ord; i; Order
name; s; Name
enabled; b; Enabled
action; s; Action
direction; s; Direction
ip_protocol; s; IP protocol
sources; s; Sources
destinations; s; Destinations
applications; s; Applications
logging; b; Logging
description; s; Description
"""),
    _vcd("vcdDfwRule", "cd_dfw", """
vdc_group; s; VDC group
ord; i; Order
name; s; Name
enabled; b; Enabled
action; s; Action
direction; s; Direction
ip_protocol; s; IP protocol
sources; s; Sources
destinations; s; Destinations
applications; s; Applications
context_profiles; s; Context profiles
logging; b; Logging
description; s; Description
"""),
    _vcd("vcdFirewallGroup", "cd_fwgroup", """
name; s; Name
type; s; Type
owner; s; Owner
org; s; Organization
edge; s; Edge gateway
ip_addresses; s; IP addresses
members; s; Members
provider_scope; s; Network provider scope
status; s; Status
description; s; Description
"""),
    _vcd("vcdAppPortProfile", "cd_app_port", """
name; s; Name
scope; s; Scope
org; s; Organization
ports; s; Ports
description; s; Description
"""),
    _vcd("vcdIpsecVpn", "cd_ipsec", """
edge; s; Edge gateway
org; s; Organization
name; s; Name
enabled; b; Enabled
local_endpoint; s; Local endpoint
local_id; s; Local ID
local_networks; s; Local networks
remote_endpoint; s; Remote endpoint
remote_id; s; Remote ID
remote_networks; s; Remote networks
authentication; s; Authentication
initiation; s; Initiation
security_profile; s; Security profile
logging; b; Logging
description; s; Description
"""),
    _vcd("vcdStaticRoute", "cd_route", """
edge; s; Edge gateway
org; s; Organization
name; s; Name
network; s; Network
next_hops; s; Next hops
system_owned; b; System owned
description; s; Description
"""),
    _vcd("vcdLbVirtualService", "cd_lb_vs", """
edge; s; Edge gateway
org; s; Organization
name; s; Name
enabled; b; Enabled
vip; s; Virtual IP
ports; s; Ports
app_profile; s; Application profile
pool; s; Pool
se_group; s; Service engine group
certificate; s; Certificate
health; s; Health
description; s; Description
"""),
    _vcd("vcdLbPool", "cd_lb_pool", """
edge; s; Edge gateway
org; s; Organization
name; s; Name
enabled; b; Enabled
algorithm; s; Algorithm
default_port; i; Default port
members; i; Members
enabled_members; i; Enabled members
up_members; i; Up members
health; s; Health
description; s; Description
"""),
    _vcd("vcdOrgNetwork", "cd_net", """
name; s; Name
org; s; Organization
owner; s; Owner
type; s; Type
connected_to; s; Connected to
connection_type; s; Connection type
gateway_cidr; s; Gateway CIDR
ip_ranges; s; IP ranges
dns; s; DNS
dns_suffix; s; DNS suffix
total_ips; i; Total IPs
used_ips; i; Used IPs
shared; b; Shared
status; s; Status
backing_type; s; Backing type
backing; s; Backing
parent_network; s; Parent network
vlan_tagging; b; Guest VLAN tagging
description; s; Description
id; s; Id
"""),
    _vcd("vcdVApp", "cd_vapp", """
name; s; Name
org; s; Organization
vdc; s; Org VDC
status; s; Status
deployed; b; Deployed
vms; i; VMs
vcpus; i; vCPUs
memory_mib; i; Memory MiB
storage_mib; i; Storage MiB
owner; s; Owner
created; t; Created
expired; b; Expired
maintenance; b; Maintenance mode
description; s; Description
id; s; Id
"""),
    _vcd("vcdVM", "cd_vm", """
name; s; Name
org; s; Organization
vdc; s; Org VDC
vapp; s; vApp
status; s; Status
deployed; b; Deployed
guest_os; s; Guest OS
detected_os; s; Detected guest OS
vcpus; i; vCPUs
cores_per_socket; i; Cores per socket
memory_mib; i; Memory MiB
disks; i; Disks
disk_mib; i; Disk MiB
nics; i; NICs
primary_ip; s; Primary IP
network; s; Network
storage_policy; s; Storage policy
sizing_policy; s; Sizing policy
placement_policy; s; Placement policy
compliant; b; Policy compliant
vgpu_policy; b; vGPU policy
hw_version; i; Hardware version
tools_version; i; VMware Tools version
firmware; s; Firmware
tpm; b; TPM
encrypted; b; Encrypted
host; s; Host
datastore; s; Datastore
vcenter; s; vCenter
vc_name; s; VM name in vCenter
moref; s; MoRef
created; t; Created
expired; b; Expired
description; s; Description
id; s; Id
"""),
    _vcd("vcdVMNic", "cd_vm_nic", """
vm; s; VM
org; s; Organization
vdc; s; Org VDC
vapp; s; vApp
nic; i; NIC
is_primary; b; Primary
connected; b; Connected
network; s; Network
adapter_type; s; Adapter type
ip_mode; s; IP mode
ip; s; IP address
external_ip; s; External IP
mac; s; MAC
"""),
    _vcd("vcdVMDisk", "cd_vm_disk", """
vm; s; VM
org; s; Organization
vdc; s; Org VDC
vapp; s; vApp
disk; s; Disk
size_mib; i; Size MiB
controller; s; Controller
bus; i; Bus
unit; i; Unit
thin; b; Thin
storage_policy; s; Storage policy
iops; i; IOPS
shareable; b; Shareable
encrypted; b; Encrypted
named_disk; s; Named disk
"""),
    _vcd("vcdCatalog", "cd_catalog", """
name; s; Name
org; s; Organization
owner; s; Owner
published; b; Published
shared; b; Shared
templates; i; Templates
media; i; Media
local; b; Local
created; t; Created
"""),
    _vcd("vcdVAppTemplate", "cd_template", """
name; s; Name
org; s; Organization
catalog; s; Catalog
vdc; s; Org VDC
status; s; Status
storage_policy; s; Storage policy
owner; s; Owner
gold_master; b; Gold master
published; b; Published
expired; b; Expired
created; t; Created
updated; t; Last updated
"""),
    _vcd("vcdMedia", "cd_media", """
name; s; Name
org; s; Organization
catalog; s; Catalog
vdc; s; Org VDC
size_mib; i; Size MiB
status; s; Status
storage_policy; s; Storage policy
owner; s; Owner
media_type; s; Media type
created; t; Created
"""),
    _vcd("vcdNamedDisk", "cd_named_disk", """
name; s; Name
org; s; Organization
vdc; s; Org VDC
size_mib; i; Size MiB
storage_policy; s; Storage policy
bus_type; s; Bus type
attached; b; Attached
attached_vms; i; Attached VMs
shareable; b; Shareable
sharing_type; s; Sharing type
encrypted; b; Encrypted
datastore; s; Datastore
owner; s; Owner
status; s; Status
iops_limit; i; IOPS limit
description; s; Description
"""),
    _vcd("vcdUser", "cd_user", """
org; s; Organization
username; s; User name
full_name; s; Full name
enabled; b; Enabled
provider_type; s; Provider type
roles; s; Roles
role_from_group; b; Role from group
locked; b; Locked
stranded; b; Stranded
deployed_vm_quota; i; Deployed VM quota
stored_vm_quota; i; Stored VM quota
description; s; Description
"""),
    _vcd("vcdGroup", "cd_group", """
name; s; Name
org; s; Organization
role; s; Role
provider_type; s; Provider type
read_only; b; Read only
"""),
    _vcd("vcdRole", "cd_role", """
org; s; Organization
name; s; Name
read_only; b; Read only
bundle_key; s; Bundle key
description; s; Description
"""),
    _vcd("vcdHealth", "cd_health", """
name; s; Name
kind; s; Kind
org; s; Organization
message; s; Message
"""),
    _vcd("vcdMetaData", "cd_meta", """
server; s; Cloud Director
version; s; Cloud Director version
api_version; s; API version
collector_version; s; VEAT-Collector version
created; t; xlsx creation datetime
time_zone; s; Time zone
anonymized; b; Anonymized
"""),
)

# ---------------------------------------------------------------------------------------------------------------
# VCF Operations, as VEAT Collector 1.10+ writes it (`collect --source vcfops`, VCF Operations 9.1 or later): a
# separate workbook `VEAT-Collector_vcfops_export_<VCF Operations>_<stamp>.xlsx` whose 18 sheets all start with
# "vcfops" and end with `VCF Operations`. Tables are named vo_*.

def _ops(sheet: str, table: str, spec: str, required: bool = False) -> Tab:
    return _tab(sheet, table, spec + "\nops_server; s; VCF Operations", required=required, collector_only=True, kind="vcfops")


VCFOPS_TABS: tuple[Tab, ...] = (
    _ops("vcfopsSite", "vo_site", """
version; s; VCF Operations version
node_status; s; Node status
fleet_version; s; Fleet Lifecycle version
fleet_target; s; Fleet Lifecycle target version
available_targets; s; Available target versions
fleet_up; b; Fleet Lifecycle up
fleet_address; s; Fleet Lifecycle address
fleet_errors; s; Fleet Lifecycle errors
integrations; i; VCF integrations
adapters; i; Adapter instances
adapter_problems; i; Adapter instances reporting a problem
instances; i; VCF instances
domains; i; Domains
fleet_components; i; Fleet components
instance_components; i; Instance components
mgmt_services; i; Management services
esx_hosts; i; ESX hosts
certificates; i; Certificates
certs_expired; i; Expired certificates
certs_expiring; i; Certificates expiring within N days
passwords; i; Password accounts
pw_expired; i; Expired passwords
pw_expiring; i; Passwords expiring within N days
policies; i; Password policies
roles; s; Roles of the account
""", required=True),
    _ops("vcfopsNodeService", "vo_node_service", """
service; s; Service
health; s; Health
details; s; Details
started; t; Started
uptime_hours; f; Uptime (hours)
started_by; s; Started by
"""),
    # 1.10.1 keys instances by SDDC Manager and renamed Status to Lifecycle status; Configured domains is 1.10.0 only.
    _ops("vcfopsInstance", "vo_instance", """
instance; s; Instance
sddc_manager; s; SDDC Manager
sddc_uuid; s; SDDC Manager UUID
vcf_version; s; VCF version
health; s; Health
mgmt_vcenter; s; Management vCenter
domains; i; Domains
workload_domains; i; Workload domains
runtime; s; VCF Services Runtime
integration; s; VCF integration
integration_collection; s; Integration collection
integration_message; s; Integration message
last_collected; t; Last collected
resources_collected; i; Resources collected
is_primary; b; Primary
sddc_group; s; SDDC group
sddc_group_fqdn; s; SDDC group FQDN
sddc_lcm; s; SDDC Lifecycle
depot; s; Software depot
status; s; Lifecycle status|Status
full_backup; s; Full backup
incremental_backup; s; Incremental backup
backup_retention; s; Backup retention
backup_storage; s; Backup storage
group_cert_expires; t; SDDC group certificate expires
depot_cert_expires; t; Software depot certificate expires
configured_domains; i; Configured domains
"""),
    _ops("vcfopsDomain", "vo_domain", """
instance; s; Instance
domain; s; Domain
type; s; Type
domain_id; s; Domain ID
vcenter; s; vCenter
nsx; s; NSX Manager
vcenter_version; s; vCenter version
nsx_version; s; NSX version
principal_storage; s; Principal storage
mgmt_sso; b; Management SSO domain
cluster_names; s; Clusters
esx_hosts; i; ESX hosts
esx_version_list; s; ESX versions
vcf_state; s; State in VCF
state; s; State in VCF Operations
health; s; Health
collection_status; s; Collection status
certificates; i; Certificates
certs_bad; i; Certificates expired or expiring
passwords; i; Password accounts
pw_bad; i; Passwords expired or expiring
"""),
    _ops("vcfopsComponent", "vo_component", """
scope; s; Scope
instance; s; Instance
domain; s; Domain
cluster; s; Cluster
component; s; Component
version; s; Version
type; s; Type
deployment; s; Deployment
size; s; Size
fqdn; s; FQDN
status; s; Status
health; s; Health
nodes; i; Nodes
vcenter; s; vCenter
runtime; s; VCF Services Runtime
runtime_type; s; Runtime cluster type
import_status; s; Import status
cert_expires; t; Certificate expires
cert_days; i; Certificate days left
component_id; s; Component ID
source; s; Source
"""),
    _ops("vcfopsComponentNode", "vo_component_node", """
component; s; Component
node; s; Node
instance; s; Instance
node_type; s; Node type
fqdn; s; FQDN
ip; s; IP address
version; s; Version
size; s; Size
status; s; Status
"""),
    _ops("vcfopsMgmtService", "vo_mgmt_service", """
scope; s; Scope
instance; s; Instance
service; s; Service
version; s; Version
type; s; Type
runtime; s; VCF Services Runtime
cluster_type; s; Cluster type
health; s; Health
collection_status; s; Collection status
status; s; Status
parts; s; Parts
fqdn; s; FQDN
registered; b; Registered in VCF Operations
endpoint; s; Endpoint
cert_subject; s; Certificate subject
cert_expires; t; Certificate expires
cert_days; i; Certificate days left
source; s; Source
"""),
    _ops("vcfopsReleaseVersion", "vo_release", """
release; s; VCF release
component; s; Component
type; s; Type
lifecycle_by; s; Lifecycle by
versions; s; Versions
"""),
    _ops("vcfopsCertificate", "vo_certificate", """
appliance; s; Appliance
appliance_fqdn; s; Appliance FQDN
instance; s; Instance
domain; s; Domain
vcf_component; s; VCF component
endpoint; s; Endpoint
category; s; Category
purpose; s; Purpose
chain_role; s; Chain role
issued_to_cn; s; Issued to (CN)
issued_to; s; Issued to
issued_by; s; Issued by
san_dns; s; SAN DNS
san_ip; s; SAN IP
ca_type; s; CA type
status; s; Status
days; i; Days to expire
expires; t; Expires
expiry_state; s; Expiry state
auto_renew; s; Auto renew
auto_renew_status; s; Auto renew status
auto_renew_failure; s; Auto renew failure
management_level; s; Management level
"""),
    _ops("vcfopsCertAuthority", "vo_ca", """
type; s; Type
server_url; s; Server URL
template; s; Template
auth; s; Authentication
client_cn; s; Client certificate CN
client_expires; t; Client certificate expires
client_thumbprint; s; Client certificate thumbprint
common_name; s; Common name
organization; s; Organization
org_unit; s; Organization unit
locality; s; Locality
state; s; State
country; s; Country
"""),
    _ops("vcfopsPassword", "vo_password", """
appliance; s; Appliance
appliance_fqdn; s; Appliance FQDN
instance; s; Instance
domain; s; Domain
user; s; User
account_type; s; Account type
credential_type; s; Credential type
alias; s; Alias
managed_by; s; Managed by
cluster_account; s; Cluster account
status; s; Status
last_changed; t; Last changed
age_days; i; Password age (days)
expires; t; Expires
days; i; Days to expire
expiry_state; s; Expiry state
"""),
    _ops("vcfopsPasswordPolicy", "vo_pw_policy", """
policy; s; Policy
fleet_wide; b; Fleet-wide
min_length; i; Minimum length
min_lower; i; Minimum lowercase
min_upper; i; Minimum uppercase
min_numeric; i; Minimum numeric
min_special; i; Minimum special
history; i; Password history
expiration_days; i; Expiration (days)
warning_days; i; Warning (days)
lockout_failures; i; Lockout after failures
lockout_period_s; i; Lockout period (s)
failure_interval_s; i; Failure interval (s)
created; t; Created
updated; t; Updated
policy_id; s; Policy ID
"""),
    _ops("vcfopsPolicyCompliance", "vo_pw_compliance", """
level; s; Level
component_group; s; Component group
fqdn; s; FQDN
policy; s; Policy
compliance; s; Compliance
checked; t; Checked
last_task; s; Last task
"""),
    _ops("vcfopsPolicyComponent", "vo_pw_component", """
component; s; Component
resource; s; Resource
fqdn; s; FQDN
resource_type; s; Resource type
compliance; s; Compliance
checked; t; Checked
clustered; b; Clustered
current; s; Current constraints
desired; s; Desired constraints
"""),
    _ops("vcfopsAdapterInstance", "vo_adapter", """
adapter_type; s; Adapter type
name; s; Name
target; s; Target
instance; s; Instance
collector; s; Collector
last_collected; t; Last collected
minutes_since; i; Minutes since collection
resources; i; Resources collected
metrics; i; Metrics collected
message; s; Message
adapter_kind; s; Adapter kind
adapter_id; s; ID
"""),
    _ops("vcfopsInventory", "vo_inventory", """
resource_kind; s; Resource kind
name; s; Name
health; s; Health
health_score; f; Health score
state; s; State
collection_status; s; Collection status
integration; s; Adapter instance|VCF integration
identifiers; s; Identifiers
adapter_kind; s; Adapter kind
created; t; Created
"""),
    _ops("vcfopsProperty", "vo_property", """
resource_kind; s; Resource kind
resource; s; Resource
property; s; Property
value; s; Value
"""),
    _ops("vcfopsHealth", "vo_health", """
name; s; Name
kind; s; Kind
instance; s; Instance
message; s; Message
"""),
    _ops("vcfopsMetaData", "vo_meta", """
version; s; VCF Operations version
collector_version; s; VEAT-Collector version
created; t; xlsx creation datetime
time_zone; s; Time zone
anonymized; b; Anonymized
cert_warn_days; i; Certificate warning (days)
password_warn_days; i; Password warning (days)
"""),
)

# ---------------------------------------------------------------------------------------------------------------
# VEAT Collector 1.11+: the as-built sheets, generated from the collector's own layout
# (`veat-collector layout --all`, kept in data/collector-layout.json): six more workbooks (NSX Manager, SDDC Manager,
# VCF Automation, Avi Load Balancer, VCF Protection and Recovery, VCF Operations for logs), the vCenter configuration
# sheets (vClusterConfig ... vDNS) and six more VCF Operations sheets. Column names are the headers in snake case;
# each workbook's last column (the server it comes from) is ``server``.

import json as _json  # noqa: E402
from pathlib import Path as _Path  # noqa: E402

COLLECTOR_LAYOUT = _json.loads((_Path(__file__).resolve().parent.parent / "data" / "collector-layout.json").read_text())
# kind -> (table prefix, sheet name prefix)
ASBUILT_KINDS = {"nsx": ("nx_", "nsx"), "sddcm": ("sm_", "sddcm"), "vcfa": ("fa_", "vcfa"), "avi": ("av_", "avi"),
                 "recovery": ("dr_", "dr"), "logs": ("lg_", "logs")}
_LAYOUT_TYPES = {"str": "s", "int": "i", "float": "f", "bool": "b", "date": "t"}


# Product words kept whole: 'vSAN enabled' -> 'vsan_enabled', not 'v_san_enabled'.
_WORDS = (("(s)", "s"), ("vCenters", "vcenters"), ("vCenter", "vcenter"), ("vSphere", "vsphere"), ("vSAN", "vsan"), ("vMotion", "vmotion"), ("vLCM", "vlcm"),
          ("vCPUs", "vcpus"), ("vCPU", "vcpu"), ("vDS", "vds"), ("iSCSI", "iscsi"), ("iBGP", "ibgp"), ("eBGP", "ebgp"),
          ("uRPF", "urpf"), ("MiB", "mib"), ("GiB", "gib"), ("TiB", "tib"), ("I/O", "io"))


def snake(header: str) -> str:
    """'Failover CPU %' -> 'failover_cpu_pct', 'TPM supported' -> 'tpm_supported', 'vSAN enabled' -> 'vsan_enabled'."""
    s = header
    for word, repl in _WORDS:
        s = s.replace(word, f" {repl} " if word != "(s)" else repl)
    s = s.replace("%", " pct ").replace("#", " num ").replace("/", " ").replace("(", " ").replace(")", " ")
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s).lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "col"


def _sheet_snake(sheet: str, prefix: str) -> str:
    rest = sheet[len(prefix):] if sheet.startswith(prefix) else sheet
    if rest == "MetaData":
        return "meta"
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", rest).lower().replace("-", "_")


# Table names of the vCenter configuration sheets.
_CONFIG_TABLE = {"vClusterConfig": "cfg_cluster", "vDSConfig": "cfg_vds", "vDSTraffic": "cfg_vds_traffic", "vHostConfig": "cfg_host",
                 "vSanCluster": "cfg_vsan", "vCenterConfig": "cfg_vcenter", "vCenterNode": "cfg_vcenter_node"}


def _layout_tab(sheet: dict, kind: str, table: str, tail: str, *, required: bool = False, optional: bool = False,
                fixed: dict[str, str] | None = None) -> Tab:
    cols, seen = [], {tail}
    n = len(sheet["columns"])
    for i, c in enumerate(sheet["columns"]):
        label = c["name"]
        name = (fixed or {}).get(label) or (tail if i == n - 1 else snake(label))
        if name == tail and i < n - 1:   # a 'Server' column of its own (compute managers, CAs): the tail keeps the name
            name = f"{tail}_address"
        base, k = name, 2
        while name in seen and i < n - 1:
            name, k = f"{base}_{k}", k + 1
        seen.add(name)
        cols.append(Column(name, _LAYOUT_TYPES.get(c["type"], "s"), (norm(label),), label))
    return Tab(sheet["sheet"], table, tuple(cols), required, True, kind, optional)


def _asbuilt_tabs() -> tuple[Tab, ...]:
    out = []
    for kind, (tprefix, sprefix) in ASBUILT_KINDS.items():
        for i, sh in enumerate(COLLECTOR_LAYOUT["sources"].get(kind, [])):
            out.append(_layout_tab(sh, kind, tprefix + _sheet_snake(sh["sheet"], sprefix), "server", required=i == 0))
    return tuple(out)


ASBUILT_TABS = _asbuilt_tabs()
_KNOWN_SHEETS = {t.sheet for t in TABS + VCD_TABS + VCFOPS_TABS}
# The vCenter configuration sheets (VEAT Collector 1.11+, before vHealth); their tables are named cfg_*.
CONFIG_TABS: tuple[Tab, ...] = tuple(
    _layout_tab(sh, "vcenter", _CONFIG_TABLE.get(sh["sheet"]) or "cfg_" + _sheet_snake(sh["sheet"], "v"), "vcenter", optional=True,
                fixed={"VI SDK UUID": "vcenter_uuid", "VI SDK Server": "vcenter"})
    for sh in COLLECTOR_LAYOUT["sources"]["vcenter"] if sh["sheet"] not in _KNOWN_SHEETS and sh["sheet"] not in ("vHealth", "vMetaData", "vFileInfo"))
# VCF Operations sheets added in VEAT Collector 1.11 (collectors, solutions, licenses, ...).
VCFOPS_TABS = VCFOPS_TABS + tuple(
    _layout_tab(sh, "vcfops", "vo_" + _sheet_snake(sh["sheet"], "vcfops"), "ops_server", optional=True)
    for sh in COLLECTOR_LAYOUT["sources"]["vcfops"] if sh["sheet"] not in _KNOWN_SHEETS)
_VCFOPS_ORDER = {sh["sheet"]: i for i, sh in enumerate(COLLECTOR_LAYOUT["sources"]["vcfops"])}
VCFOPS_TABS = tuple(sorted(VCFOPS_TABS, key=lambda t: _VCFOPS_ORDER.get(t.sheet, len(_VCFOPS_ORDER))))  # the collector's sheet order

TABS = TABS + CONFIG_TABS + VCD_TABS + VCFOPS_TABS + ASBUILT_TABS
# The Cloud Director tables (VEAT Collector 1.8+).
VCD_TABLES = tuple(t.table for t in VCD_TABS)
# The VCF Operations tables (VEAT Collector 1.10+).
VCFOPS_TABLES = tuple(t.table for t in VCFOPS_TABS)
# The as-built tables (VEAT Collector 1.11+), and the vCenter configuration tables.
ASBUILT_TABLES = tuple(t.table for t in ASBUILT_TABS)
CONFIG_TABLES = tuple(t.table for t in CONFIG_TABS)
# What each source kind is called, for messages.
KIND_LABEL = {"vcenter": "vCenter", "vcd": "Cloud Director", "vcfops": "VCF Operations", "nsx": "NSX Manager",
              "sddcm": "SDDC Manager", "vcfa": "VCF Automation", "avi": "Avi Load Balancer",
              "recovery": "VCF Protection and Recovery", "logs": "VCF Operations for logs"}
# The site (first) and metadata table of each as-built kind, and the metadata column with the product version.
ASBUILT_SITE = {k: (next(t.table for t in ASBUILT_TABS if t.kind == k), next(t.table for t in ASBUILT_TABS if t.kind == k and t.sheet.endswith("MetaData")))
                for k in ASBUILT_KINDS}

# The Supervisor/VPC tables, for code that treats them as a group.
WCP_TABLES = tuple(t.table for t in TABS if t.collector_only and t.table.startswith(("sv", "nsx_")))
# The GPU tables (VEAT Collector 1.6+).
GPU_TABLES = ("host_gpu", "vm_gpu")
# The host storage devices (VEAT Collector 1.7+).
DISK_TABLES = ("host_disk",)

BY_TABLE: dict[str, Tab] = {t.table: t for t in TABS}


def tool_label(version: str | None) -> str:
    """The export tool as shown to people: a bare version is an RVTools version ('4.7.1.4' -> 'RVTools 4.7.1.4');
    VEAT Collector exports are stored as 'VEAT-Collector 1.2.0'."""
    v = (version or "").strip()
    return f"RVTools {v}" if v[:1].isdigit() else v


# File-name prefixes in front of the sheet name in CSV exports, longest first: RVTools ('RVTools_tabvInfo.csv')
# and VEAT Collector ('VEAT-Collector_tabvInfo.csv').
_SHEET_PREFIXES = ("veatcollectortab", "veatcollectorexport", "veatcollector", "rvtoolstab", "rvtoolsexport", "rvtools", "tab")


def match_sheet(name: str) -> Tab | None:
    """Resolve a sheet (or CSV file) name such as 'vInfo', 'tabvInfo', 'RVTools_tabvInfo' or 'VEAT-Collector_tabvInfo'."""
    key = norm(name).replace(" ", "")
    for prefix in _SHEET_PREFIXES:
        if key.startswith(prefix) and len(key) > len(prefix):
            key = key[len(prefix):]
    for tab in TABS:
        if norm(tab.sheet).replace(" ", "") == key:
            return tab
    return None
