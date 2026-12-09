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

    @property
    def ddl(self) -> str:
        cols = ", ".join(f'"{c.name}" {c.sql_type}' for c in self.columns)
        return f'CREATE TABLE IF NOT EXISTS "{self.table}" (source_id INTEGER, {cols})'


def _tab(sheet: str, table: str, spec: str, required: bool = False, collector_only: bool = False) -> Tab:
    cols = []
    for line in filter(str.strip, spec.splitlines()):
        name, typ, headers = (p.strip() for p in line.split(";", 2))
        cols.append(Column(name, typ, tuple(norm(h) for h in headers.split("|"))))
    return Tab(sheet, table, tuple(cols), required, collector_only)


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
