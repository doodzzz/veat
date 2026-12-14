"""Generic server-side data grid: paging, sorting, search, filtering and CSV export.

Entities are declared once below. Column and table names never come from the
client unchecked: every identifier is validated against the entity definition
and every value is bound as a parameter.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import duckdb

from ..store import rows

# Formats tell the UI how to render: text, int, num, bool, date, mib (shown as GiB/TiB), pct, mhz, status, sev


@dataclass(frozen=True)
class Col:
    key: str
    label: str
    fmt: str = "text"
    default: bool = True


@dataclass(frozen=True)
class Entity:
    key: str
    label: str
    table: str
    columns: tuple[Col, ...]
    sort: str
    group: str = "Inventory"
    source: str = "vcenter"   # the data source kind: vcenter, vcd, vcfops or an as-built source (nsx, sddcm, ...)

    @property
    def by_key(self) -> dict[str, Col]:
        return {c.key: c for c in self.columns}


def _cols(spec: str) -> tuple[Col, ...]:
    """'key:Label:fmt' per line; a leading '-' hides the column by default."""
    out = []
    for line in filter(str.strip, spec.splitlines()):
        line = line.strip()
        hidden = line.startswith("-")
        parts = line.lstrip("-").split(":")
        out.append(Col(parts[0], parts[1], parts[2] if len(parts) > 2 else "text", not hidden))
    return tuple(out)


ENTITIES: dict[str, Entity] = {e.key: e for e in (
    Entity("vms", "Virtual machines", "vm_x", _cols("""
        vm:VM
        powerstate:Power:status
        os:Guest OS
        -os_family:OS family
        cpus:vCPU:int
        memory_mib:Memory:mib
        provisioned_mib:Provisioned:mib
        in_use_mib:In use:mib
        cluster:Cluster
        host:Host
        -datacenter:Datacenter
        -vcenter:vCenter
        hw_version:HW version:int
        tools_status:Tools
        -tools_version:Tools version
        cpu_usage_pct:CPU usage:pct
        mem_active_pct:Active memory:pct
        snapshots:Snapshots:int
        -snapshot_mib:Snapshot size:mib
        -gpu:GPU
        -guest_status:Guest OS support:status
        -guest_status_vcf:Guest OS on 9.1:status
        -guest_vendor_eol:Vendor EOL:date
        -firmware:Firmware
        -secure_boot:Secure boot:bool
        -template:Template:bool
        -connection_state:Connection
        -dns_name:DNS name
        -primary_ip:IP address
        -networks:Networks
        -adapters:NIC types
        -nics:NICs:int
        -disks:Disks:int
        -rdms:RDMs:int
        -datastore:Datastore
        -sockets:Sockets:int
        -cores_per_socket:Cores/socket:int
        -cpu_hot_add:CPU hot-add:bool
        -mem_hot_add:Memory hot-add:bool
        -cpu_reservation:CPU reservation:mhz
        -cpu_limit:CPU limit:mhz
        -mem_reservation:Memory reservation:mib
        -mem_limit:Memory limit:mib
        -ballooned_mib:Ballooned:mib
        -swapped_mib:Swapped:mib
        -guest_min_free_pct:Min. guest free:pct
        -ft_state:FT state
        -latency_sensitivity:Latency sensitivity
        -cbt:CBT:bool
        -consolidation_needed:Consolidation needed:bool
        -resource_pool:Resource pool
        -folder:Folder
        -creation_date:Created:date
        -poweron_time:Powered on:date
        -annotation:Annotation
        -vmw_component:VMware component
        -vmw_confidence:Detection confidence
        -vm_id:VM ID
        -vm_uuid:BIOS UUID
        """), "vm"),
    Entity("hosts", "Hosts", "host_x", _cols("""
        host:Host
        cluster:Cluster
        -datacenter:Datacenter
        -source_vcenter:vCenter
        vendor:Vendor
        model:Model
        cpu_model:CPU model
        -cpu_family:CPU family
        -cpu_codename:CPU codename
        cpu_status:CPU support (target):status
        cpu_status_vcf:CPU support (VCF 9.1):status
        num_cpu:Sockets:int
        num_cores:Cores:int
        -licensed_cores:Licensed cores:int
        memory_mib:Memory:mib
        cpu_usage_pct:CPU usage:pct
        memory_usage_pct:Memory usage:pct
        vms_on:VMs on:int
        -vcpus_on:vCPU on:int
        vcpu_ratio:vCPU / pCore:num
        -mem_ratio:vRAM / RAM:num
        esx_label:ESXi
        -esx_build:Build:int
        -esx_released:Build released:date
        -esx_eogs:End of general support:date
        -maintenance_mode:Maintenance:bool
        -nics:NICs:int
        -nics_10g:NICs ≥10 GbE:int
        -max_nic_mbps:Fastest NIC (Mb/s):int
        -nic_drivers:NIC drivers
        -nic_models:NIC models
        -hba_drivers:HBA drivers
        -gpus:GPUs:int
        -gpu_models:GPU models
        -gpu_modes:GPUs used as
        -vds_count:Distributed switches:int
        -vss_count:Standard switches:int
        -ht_active:HT active:bool
        -current_evc:EVC mode
        -license:License
        -power_policy:Power policy
        -uptime_days:Uptime (days):int
        -boot_time:Boot time:date
        -ntp_servers:NTP servers
        -ntpd_running:NTP running:bool
        -dns_servers:DNS servers
        -serial_number:Serial number
        -bios_version:BIOS version
        -bios_date:BIOS date:date
        -cert_expiry:Certificate expiry:date
        """), "host"),
    Entity("clusters", "Clusters", "cluster_x", _cols("""
        cluster:Cluster
        datacenter:Datacenter
        -vcenter:vCenter
        hosts:Hosts:int
        cores:Cores:int
        memory_mib:Memory:mib
        vms_on:VMs on:int
        vcpus_on:vCPU on:int
        vcpu_ratio:vCPU / pCore:num
        mem_ratio:vRAM / RAM:num
        cpu_used_pct:CPU used:pct
        mem_used_pct:Memory used:pct
        n1_cpu_pct:CPU after N+x:pct
        n1_mem_pct:Memory after N+x:pct
        esx_versions:ESXi
        -cpu_families:CPU families
        -hardware:Hardware
        ha_enabled:HA:bool
        drs_enabled:DRS:bool
        -drs_behavior:DRS mode
        -admission_control:Admission control:bool
        -datastores:Datastores:int
        -ds_types:Storage types
        -ds_used_pct:Storage used:pct
        -licensed_cores:Licensed cores:int
        -gpus:GPUs:int
        -gpu_models:GPU models
        """), "cluster"),
    Entity("datastores", "Datastores", "datastore_x", _cols("""
        name:Datastore
        type:Type
        clusters:Clusters
        -datacenter:Datacenter
        capacity_mib:Capacity:mib
        in_use_mib:In use:mib
        free_mib:Free:mib
        used_pct:Used:pct
        provisioned_mib:Provisioned:mib
        prov_ratio:Over-provisioning:num
        vms_total:VMs:int
        num_hosts:Hosts:int
        -is_local:Local:bool
        -accessible:Accessible:bool
        -version:VMFS version
        -sioc_enabled:SIOC:bool
        -address:Address
        -url:URL
        """), "name", "Storage"),
    Entity("snapshots", "Snapshots", "vm_snapshot", _cols("""
        vm:VM
        name:Snapshot
        taken:Taken:date
        size_total_mib:Size:mib
        quiesced:Quiesced:bool
        powerstate:VM power:status
        cluster:Cluster
        -host:Host
        -description:Description
        -filename:File
        """), "taken", "Storage"),
    Entity("disks", "Virtual disks", "vm_disk", _cols("""
        vm:VM
        label:Disk
        capacity_mib:Capacity:mib
        thin:Thin:bool
        raw:RDM:bool
        disk_mode:Mode
        sharing_mode:Sharing
        controller:Controller
        shared_bus:Bus sharing
        path:Path
        cluster:Cluster
        -host:Host
        -raw_lun_id:RDM LUN
        -raw_comp_mode:RDM mode
        -eagerly_scrub:Eager zeroed:bool
        """), "vm", "Storage"),
    Entity("partitions", "Guest file systems", "vm_partition", _cols("""
        vm:VM
        disk:Mount point
        capacity_mib:Capacity:mib
        consumed_mib:Used:mib
        free_mib:Free:mib
        free_pct:Free:pct
        cluster:Cluster
        -host:Host
        """), "free_pct", "Storage"),
    Entity("multipath", "Storage paths", "multipath", _cols("""
        host:Host
        datastore:Datastore
        disk:Device
        policy:Policy
        oper_state:State
        path_1_state:Path 1
        path_2_state:Path 2
        path_3_state:Path 3
        path_4_state:Path 4
        -vendor:Vendor
        -model:Model
        -cluster:Cluster
        """), "host", "Storage"),
    Entity("vnics", "VM network adapters", "vm_nic", _cols("""
        vm:VM
        nic_label:Adapter
        adapter:Type
        network:Network
        switch:Switch
        connected:Connected:bool
        mac:MAC
        ipv4:IPv4
        cluster:Cluster
        -host:Host
        -powerstate:VM power:status
        """), "vm", "Network"),
    Entity("pnics", "Physical NICs", "host_nic_x", _cols("""
        host:Host
        device:Device
        model:Model
        -vendor:Vendor
        driver:Driver
        speed_mbps:Speed (Mb/s):int
        -duplex:Full duplex:bool
        switch:Switch
        -mac:MAC
        pci_ids:PCI IDs
        -vid:VID
        -did:DID
        -svid:SVID
        -ssid:SSID
        -pci:PCI address
        hcl_status:HCL (target):status
        -hcl_status_vcf:HCL (VCF 9.1):status
        -hcl_model:HCL entry
        -hcl_releases:HCL releases
        -hcl_match:HCL match
        cluster:Cluster
        -datacenter:Datacenter
        """), "host", "Network"),
    Entity("hbas", "Storage adapters", "host_hba_x", _cols("""
        host:Host
        device:Device
        hba_type:Type
        driver:Driver
        model:Model
        status:Status
        wwn:WWN
        hcl_status:HCL (target):status
        -hcl_status_vcf:HCL (VCF 9.1):status
        -hcl_model:HCL entry
        -hcl_releases:HCL releases
        -hcl_match:HCL match
        cluster:Cluster
        -pci:PCI
        """), "host", "Storage"),
    Entity("host_disks", "Host disks & NVMe", "host_disk_x", _cols("""
        host:Host
        model:Model
        nvme:NVMe:bool
        capacity_mib:Size:mib
        used_by:Used by
        transport:Transport
        -device:Device
        -display_name:Display name
        -adapter:Adapter
        -driver:Driver
        -vendor:Vendor
        -revision:Revision
        -serial:Serial number
        -local:Local:bool
        -ssd:SSD:bool
        -partitions:Partitions:int
        datastores:Datastores
        vsan:vSAN
        -memory_tier:Memory tier:bool
        mt_status:Memory Tiering list:status
        -mt_model:Memory Tiering entry
        -mt_match:Memory Tiering match
        ssd_status:vSAN SSD list:status
        -ssd_model:vSAN SSD entry
        -ssd_tiers:vSAN tiers
        cluster:Cluster
        -datacenter:Datacenter
        -data_source:From
        """), "host", "Storage"),
    Entity("host_gpus", "Host GPUs", "host_gpu_x", _cols("""
        host:Host
        pci:PCI address
        model:Model
        vendor:Vendor
        mode:Used as
        memory_mib:GPU memory:mib
        num_vms:VMs:int
        vms:VM names
        -pci_ids:PCI IDs
        -vid:VID
        -did:DID
        -svid:SVID
        -ssid:SSID
        -graphics_type:Graphics type
        -configured_type:Configured type
        -pt_capable:Passthrough capable:bool
        -pt_enabled:Passthrough enabled:bool
        -pt_active:Passthrough active:bool
        -sriov_vfs:SR-IOV VFs:int
        -assignment_policy:Assignment policy
        -host_vgpu_profiles:Host vGPU profiles
        hcl_status:HCL (target):status
        -hcl_status_vcf:HCL (VCF 9.1):status
        -hcl_model:HCL entry
        -hcl_releases:HCL releases
        -hcl_match:HCL match
        cluster:Cluster
        -datacenter:Datacenter
        -vcenter:vCenter
        """), "host", "GPUs"),
    Entity("vm_gpus", "VM GPUs", "vm_gpu_x", _cols("""
        vm:VM
        powerstate:Power:status
        device:Device
        gpu_type:Type
        vgpu_profile:vGPU profile
        model:GPU model
        -vendor:Vendor
        -vid:VID
        -did:DID
        -pci:Host PCI address
        -custom_label:Custom label
        vmotion_supported:vMotion:bool
        -renderer_3d:3D renderer
        -graphics_memory_mib:Graphics memory:mib
        -hcl_status:HCL (target):status
        -hcl_status_vcf:HCL (VCF 9.1):status
        -hcl_model:HCL entry
        cluster:Cluster
        host:Host
        -datacenter:Datacenter
        -os_config:Guest OS
        -vcenter:vCenter
        """), "vm", "GPUs"),
    Entity("dvswitches", "Distributed switches", "dvswitch", _cols("""
        switch:Switch
        datacenter:Datacenter
        version:Version
        max_mtu:MTU:int
        num_ports:Ports:int
        num_vms:VMs:int
        lacp_name:LAG
        -lacp_mode:LACP mode
        -cdp_type:Discovery protocol
        host_members:Hosts
        """), "switch", "Network"),
    Entity("dvports", "Distributed port groups", "dvport", _cols("""
        port:Port group
        switch:Switch
        vlan:VLAN
        port_type:Binding
        num_ports:Ports:int
        promiscuous:Promiscuous:bool
        mac_changes:MAC changes:bool
        forged_transmits:Forged transmits:bool
        active_uplink:Active uplinks
        -standby_uplink:Standby uplinks
        -policy:Teaming
        """), "port", "Network"),
    Entity("vswitches", "Standard switches", "vswitch", _cols("""
        host:Host
        switch:Switch
        num_ports:Ports:int
        mtu:MTU:int
        promiscuous:Promiscuous:bool
        mac_changes:MAC changes:bool
        forged_transmits:Forged transmits:bool
        policy:Teaming
        cluster:Cluster
        """), "host", "Network"),
    Entity("vports", "Standard port groups", "vport", _cols("""
        port_group:Port group
        host:Host
        switch:Switch
        vlan:VLAN
        promiscuous:Promiscuous:bool
        mac_changes:MAC changes:bool
        forged_transmits:Forged transmits:bool
        cluster:Cluster
        """), "port_group", "Network"),
    Entity("vmks", "VMkernel adapters", "vmk", _cols("""
        host:Host
        device:Device
        port_group:Port group
        ip:IP address
        subnet_mask:Subnet mask
        gateway:Gateway
        mtu:MTU:int
        dhcp:DHCP:bool
        mac:MAC
        cluster:Cluster
        """), "host", "Network"),
    Entity("resource_pools", "Resource pools", "resource_pool", _cols("""
        name:Resource pool
        path:Path
        vms_total:VMs:int
        vms:VMs on:int
        vcpus:vCPU:int
        cpu_reservation:CPU reservation:mhz
        cpu_limit:CPU limit:mhz
        mem_reservation:Memory reservation:mib
        mem_limit:Memory limit:mib
        status:Status
        """), "path", "Inventory"),
    Entity("licenses", "Licenses", "license", _cols("""
        name:License
        cost_unit:Unit
        total:Total
        used:Used
        expiration:Expires
        """), "name", "Inventory"),
    Entity("health", "RVTools health messages", "health", _cols("""
        name:Object
        message:Message
        message_type:Type
        """), "message_type", "Inventory"),
    Entity("findings", "Findings", "finding_v", _cols("""
        severity:Severity:sev
        title:Finding
        object:Object
        object_type:Type
        detail:Detail
        cluster:Cluster
        -host:Host
        -datacenter:Datacenter
        category:Category
        -readiness:VCF 9.1 impact:status
        -rule_id:Rule
        -vcenter:vCenter
        """), "severity_rank", "Analysis"),
)}

# Cloud Director (VEAT Collector 1.8+): one grid per sheet, generated from the import schema.
_CD_LABELS = {
    "cd_site": "Site", "cd_cell": "Cells", "cd_vcenter": "vCenters", "cd_nsx": "NSX Managers", "cd_pvdc": "Provider VDCs",
    "cd_pvdc_sp": "Provider VDC storage policies", "cd_host": "Hosts", "cd_ds": "Datastores", "cd_netpool": "Network pools",
    "cd_extnet": "Provider gateways", "cd_ipspace": "IP Spaces", "cd_edge_cluster": "Edge clusters", "cd_cpolicy": "VM policies",
    "cd_global_role": "Global roles", "cd_bundle": "Rights bundles", "cd_cert": "Certificates", "cd_plugin": "UI plug-ins",
    "cd_setting": "Provider settings", "cd_org": "Organizations", "cd_org_setting": "Organization settings", "cd_vdc": "Org VDCs",
    "cd_vdc_sp": "Org VDC storage policies", "cd_vdc_cpolicy": "Org VDC VM policies", "cd_vdcgroup": "VDC groups",
    "cd_edge": "Edge gateways", "cd_nat": "NAT rules", "cd_fw": "Edge firewall rules", "cd_dfw": "Distributed firewall rules",
    "cd_fwgroup": "Firewall groups", "cd_app_port": "Application port profiles", "cd_ipsec": "IPsec VPN tunnels",
    "cd_route": "Static routes", "cd_lb_vs": "Load balancer virtual services", "cd_lb_pool": "Load balancer pools",
    "cd_net": "Org VDC networks", "cd_vapp": "vApps", "cd_vm": "VMs", "cd_vm_nic": "VM NICs", "cd_vm_disk": "VM disks",
    "cd_catalog": "Catalogs", "cd_template": "vApp templates", "cd_media": "Media", "cd_named_disk": "Named disks",
    "cd_user": "Users", "cd_group": "Groups", "cd_role": "Roles", "cd_health": "Cloud Director health",
}
_CD_GROUP = {**{t: "Tenants" for t in ("cd_org", "cd_org_setting", "cd_vdc", "cd_vdc_sp", "cd_vdc_cpolicy", "cd_vdcgroup", "cd_user",
                                        "cd_group", "cd_role", "cd_catalog", "cd_template", "cd_media")},
             **{t: "Networking" for t in ("cd_edge", "cd_nat", "cd_fw", "cd_dfw", "cd_fwgroup", "cd_app_port", "cd_ipsec", "cd_route",
                                           "cd_lb_vs", "cd_lb_pool", "cd_net", "cd_extnet", "cd_ipspace", "cd_netpool", "cd_edge_cluster")},
             **{t: "Workloads" for t in ("cd_vapp", "cd_vm", "cd_vm_nic", "cd_vm_disk", "cd_named_disk")}}
# Grids that read a derived table, with the extra columns it adds.
_CD_DERIVED = {"cd_vm": ("cd_vm_x", "vc_cluster:Cluster (vCenter)\nvc_host:Host (vCenter)\n-vc_match:vCenter match"),
               "cd_net": ("cd_net_x", "kind:Kind")}


def _cd_fmt(name: str, typ: str) -> str:
    if typ == "b":
        return "bool"
    if typ == "t":
        return "date"
    if typ in ("i", "f"):
        return "mib" if name.endswith("_mib") else "mhz" if name.endswith("_mhz") else "pct" if name.endswith("_pct") else "int" if typ == "i" else "num"
    return "text"


def _cd_entities() -> list[Entity]:
    from ..rvtools.schema import VCD_TABS  # noqa: PLC0415
    out = []
    for t in VCD_TABS:
        if t.table not in _CD_LABELS:
            continue
        table, extra = _CD_DERIVED.get(t.table, (t.table, ""))
        cols = []
        for i, c in enumerate(t.columns):
            if c.name == "vcd_server":
                continue
            hidden = i >= 9 or c.name in ("description", "id")
            cols.append(Col(c.name, c.label or c.name, _cd_fmt(c.name, c.type), not hidden))
        cols += list(_cols(extra)) if extra else []
        cols.append(Col("vcd_server", "Cloud Director", "text", False))
        out.append(Entity(t.table, _CD_LABELS[t.table], table, tuple(cols), t.columns[0].name, _CD_GROUP.get(t.table, "Provider"), "vcd"))
    return out


ENTITIES.update({e.key: e for e in _cd_entities()})

# VCF Operations (VEAT Collector 1.10+): every sheet but the metadata, in group "VCF Operations".
_VO_LABELS = {
    "vo_site": "Fleet", "vo_node_service": "VCF Operations services", "vo_instance": "VCF instances", "vo_domain": "Domains",
    "vo_component": "Components", "vo_component_node": "Component nodes", "vo_mgmt_service": "Management services",
    "vo_release": "Release versions", "vo_certificate": "Certificates", "vo_ca": "Certificate authorities",
    "vo_password": "Password accounts", "vo_pw_policy": "Password policies", "vo_pw_compliance": "Password policy compliance",
    "vo_pw_component": "Password policy components", "vo_adapter": "Adapter instances", "vo_inventory": "VCF inventory",
    "vo_property": "VCF inventory properties", "vo_health": "VCF Operations health",
    "vo_collector": "Collectors & cloud proxies", "vo_solution": "Management packs", "vo_license": "Licenses",
    "vo_auth_source": "Authentication sources", "vo_outbound": "Outbound plug-ins", "vo_policy": "Policies",
}
_VO_GROUP = {**{t: "Fleet" for t in ("vo_site", "vo_node_service", "vo_instance", "vo_domain", "vo_component", "vo_component_node",
                                       "vo_mgmt_service", "vo_release")},
             **{t: "Certificates & passwords" for t in ("vo_certificate", "vo_ca", "vo_password", "vo_pw_policy", "vo_pw_compliance",
                                                         "vo_pw_component")},
             **{t: "Monitoring" for t in ("vo_adapter", "vo_inventory", "vo_property", "vo_collector", "vo_solution", "vo_health")},
             **{t: "Administration" for t in ("vo_license", "vo_auth_source", "vo_outbound", "vo_policy")}}
_VO_DERIVED = {
    "vo_instance": ("vo_instance_x", "release:VCF release\ncomponents_behind:Components behind:int\nhosts_behind:ESX hosts behind:int\n"
                                     "domains_linked:Domains with a vCenter export:int"),
    "vo_domain": ("vo_domain_x", "vc_export:vCenter export\nclusters:Clusters (vCenter export):int\nhosts_vc:Hosts (vCenter export):int\n"
                                 "esx_ops:ESX hosts (VCF Operations):int\nhosts_behind:ESX hosts behind:int\n-vms:VMs:int"),
    "vo_component": ("vo_component_x", "role:Role\nbom_version:Target version\nbehind:Behind target:bool"),
    "vo_adapter": ("vo_adapter_x", "problem:Reports a problem:bool\nstale:Not collecting for a day:bool"),
}


def _vo_entities() -> list[Entity]:
    from ..rvtools.schema import VCFOPS_TABS  # noqa: PLC0415
    out = []
    for t in VCFOPS_TABS:
        if t.table not in _VO_LABELS:
            continue
        table, extra = _VO_DERIVED.get(t.table, (t.table, ""))
        cols = []
        for i, c in enumerate(t.columns):
            if c.name == "ops_server":
                continue
            hidden = i >= 10 or c.name.endswith("_id") or c.name in ("identifiers", "issued_to", "san_ip", "chain_role")
            cols.append(Col(c.name, c.label or c.name, _cd_fmt(c.name, c.type), not hidden))
        cols += list(_cols(extra)) if extra else []
        cols.append(Col("ops_server", "VCF Operations", "text", False))
        out.append(Entity(t.table, _VO_LABELS[t.table], table, tuple(cols), t.columns[0].name, _VO_GROUP.get(t.table, "Fleet"), "vcfops"))
    return out


ENTITIES.update({e.key: e for e in _vo_entities()})

# vCenter configuration sheets (VEAT Collector 1.11+), group "Configuration" of the vCenter source.
_CFG_LABELS = {
    "cfg_cluster": "Cluster HA & DRS", "cfg_cluster_rule": "Cluster rules", "cfg_cluster_group": "VM & host groups",
    "cfg_cluster_image": "vLCM images", "cfg_vds": "Switch settings", "cfg_vds_traffic": "Network I/O Control",
    "cfg_host": "Host settings", "cfg_vmk_service": "VMkernel services", "cfg_nic_neighbor": "LLDP/CDP neighbours",
    "cfg_vsan": "vSAN", "cfg_storage_policy": "Storage policies", "cfg_vcenter": "vCenter appliance",
    "cfg_vcenter_node": "vCenter nodes", "cfg_role": "Roles", "cfg_permission": "Permissions", "cfg_dns": "DNS lookups",
}
# As-built sources (VEAT Collector 1.11+): table -> (label, group); the metadata sheets are not shown.
_AB = """
nx_manager|NSX Manager|Management
nx_manager_node|Manager nodes|Management
nx_compute_manager|Compute managers|Management
nx_transport_zone|Transport zones|Fabric
nx_uplink_profile|Uplink profiles|Fabric
nx_switch_profile|Switch profiles|Fabric
nx_transport_node_profile|Transport node profiles|Fabric
nx_ip_pool|IP pools|Fabric
nx_host_node|Host transport nodes|Fabric
nx_edge_node|Edge nodes|Edges
nx_edge_cluster|Edge clusters|Edges
nx_tier0|Tier-0 gateways|Routing
nx_tier0_interface|Tier-0 interfaces|Routing
nx_bgp_neighbor|BGP neighbours|Routing
nx_static_route|Static routes|Routing
nx_tier1|Tier-1 gateways|Routing
nx_nat_rule|NAT rules|Routing
nx_segment|Segments|Networking
nx_gateway_connection|Gateway connections|Networking
nx_ip_block|IP blocks|Networking
nx_project|Projects|Networking
nx_transit_gateway|Transit gateways|Networking
nx_vpc_profile|VPC connectivity profiles|Networking
nx_vpc|VPCs|Networking
nx_vpc_subnet|VPC subnets|Networking
nx_dfw_policy|Distributed firewall policies|Security
nx_dfw_rule|Distributed firewall rules|Security
nx_gateway_rule|Gateway firewall rules|Security
nx_group|Groups|Security
nx_certificate|Certificates|Operations
nx_license|Licenses|Operations
nx_role_binding|Role bindings|Operations
nx_identity_source|Identity sources|Operations
nx_alarm|Alarms|Operations
nx_health|NSX health|Operations
sm_manager|SDDC Manager|Instance
sm_service|Services|Instance
sm_domain|Domains|Domains
sm_cluster|Clusters|Domains
sm_vcenter|vCenters|Domains
sm_nsx_cluster|NSX clusters|Domains
sm_edge_cluster|Edge clusters|Domains
sm_host|Hosts|Hosts & networking
sm_vds|Distributed switches|Hosts & networking
sm_port_group|Port groups|Hosts & networking
sm_network_pool|Network pools|Hosts & networking
sm_avn|Application virtual networks|Hosts & networking
sm_certificate|Certificates|Lifecycle & security
sm_ca|Certificate authorities|Lifecycle & security
sm_release|Releases|Lifecycle & security
sm_image|vLCM images|Lifecycle & security
sm_user|Users|Lifecycle & security
sm_health|SDDC Manager health|Lifecycle & security
fa_site|VCF Automation|Provider
fa_vcenter|vCenters|Provider
fa_nsx_manager|NSX Managers|Provider
fa_health|VCF Automation health|Provider
fa_region|Regions|Regions
fa_zone|Zones|Regions
fa_supervisor|Supervisors|Regions
fa_storage_policy|Region storage policies|Regions
fa_storage_class|Storage classes|Regions
fa_vm_class|VM classes|Regions
fa_org|Organizations|Organizations
fa_region_quota|Region quotas|Organizations
fa_namespace|Namespaces|Organizations
fa_content_library|Content libraries|Organizations
fa_identity_provider|Identity providers|Organizations
fa_provider_gateway|Provider gateways|Networking
fa_ip_space|IP spaces|Networking
fa_edge_cluster|Edge clusters|Networking
av_controller|Controller|Controller
av_controller_node|Controller nodes|Controller
av_cloud|Clouds|Infrastructure
av_se_group|Service Engine groups|Infrastructure
av_service_engine|Service Engines|Infrastructure
av_network|Networks|Infrastructure
av_ipam_dns|IPAM & DNS profiles|Infrastructure
av_vrf|VRF contexts|Infrastructure
av_virtual_service|Virtual services|Applications
av_pool|Pools|Applications
av_certificate|Certificates|Administration
av_auth_profile|Authentication profiles|Administration
av_license|Licenses|Administration
av_health|Avi health|Administration
dr_site|Sites|Sites
dr_pairing|Pairings|Sites
dr_mapping|Inventory mappings|Sites
dr_array_manager|Array managers|Sites
dr_protection_group|Protection groups|Protection
dr_protected_vm|Protected VMs|Protection
dr_recovery_plan|Recovery plans|Protection
dr_replication|Replications|Protection
dr_health|Protection and Recovery health|Protection
lg_site|Cluster|Cluster
lg_vip|Virtual IPs|Cluster
lg_node|Nodes|Cluster
lg_license|Licenses|Cluster
lg_health|Operations for logs health|Cluster
lg_vsphere|vSphere integrations|Integrations
lg_forwarder|Log forwarders|Integrations
lg_content_pack|Content packs|Integrations
lg_agent_group|Agent groups|Integrations
lg_user_group|User groups|Integrations
"""
_AB_LABELS = {t: (lab, grp) for t, lab, grp in (line.split("|") for line in _AB.strip().splitlines())}


def _layout_entities() -> list[Entity]:
    from ..rvtools.schema import ASBUILT_TABS, CONFIG_TABS  # noqa: PLC0415
    out = []
    for t in CONFIG_TABS + ASBUILT_TABS:
        if t.table in _CFG_LABELS:
            label, group, tail, tail_label = _CFG_LABELS[t.table], "Configuration", "vcenter", "vCenter"
        elif t.table in _AB_LABELS:
            (label, group), tail, tail_label = _AB_LABELS[t.table], "server", t.columns[-1].label or "Server"
        else:
            continue
        cols = []
        for i, c in enumerate(t.columns):
            if c.name in (tail, "vcenter_uuid"):
                continue
            hidden = i >= 10 or c.name in ("id", "description") or c.name.endswith("_id")
            cols.append(Col(c.name, c.label or c.name, _cd_fmt(c.name, c.type), not hidden))
        cols.append(Col(tail, tail_label, "text", False))
        out.append(Entity(t.table, label, t.table, tuple(cols), t.columns[0].name, group, t.kind))
    return out


ENTITIES.update({e.key: e for e in _layout_entities()})

OPS = {"eq": "=", "ne": "<>", "gt": ">", "ge": ">=", "lt": "<", "le": "<="}


def describe(kinds: dict[str, int] | None = None, gpus: bool = True, config: bool = True) -> list[dict[str, Any]]:
    """The grid types for the Inventory page, each with its data source (``source``: vcenter, vcd, vcfops, nsx, ...), for
    the sources the project holds (``kinds``: imported exports per source kind; None means every source). The GPU grids
    only when the project has GPU data (VEAT Collector 1.6+), the vCenter configuration grids only when an export
    carries the configuration sheets (VEAT Collector 1.11+)."""
    from ..rvtools.schema import KIND_LABEL  # noqa: PLC0415
    return [{"key": e.key, "label": e.label, "group": e.group, "sort": e.sort, "source": e.source,
             "source_label": KIND_LABEL.get(e.source, e.source),
             "columns": [{"key": c.key, "label": c.label, "fmt": c.fmt, "default": c.default} for c in e.columns]}
            for e in ENTITIES.values() if e.key != "findings" and (kinds is None or kinds.get(e.source))
            and (gpus or e.group != "GPUs") and (config or e.group != "Configuration")]


def _where(e: Entity, q: str | None, filters: list[dict] | None, extra: tuple[str, list] | None) -> tuple[str, list]:
    clauses, args = [], []
    known = e.by_key
    if extra:
        clauses.append(extra[0])
        args += extra[1]
    if q:
        text_cols = [c.key for c in e.columns if c.fmt in ("text", "status", "sev")][:14]
        if text_cols:
            clauses.append("(" + " OR ".join(f'"{c}" ILIKE ?' for c in text_cols) + ")")
            args += [f"%{q}%"] * len(text_cols)
    for f in filters or []:
        col, op, val = f.get("col"), f.get("op", "eq"), f.get("val")
        if col not in known:
            continue
        ident = f'"{col}"'
        if op == "in" and isinstance(val, list) and val:
            has_null = any(v is None for v in val)
            vals = [v for v in val if v is not None]
            part = f"{ident} IN ({', '.join('?' for _ in vals)})" if vals else "false"
            clauses.append(f"({part} OR {ident} IS NULL)" if has_null else part)
            args += vals
        elif op == "contains":
            clauses.append(f"{ident}::VARCHAR ILIKE ?")
            args.append(f"%{val}%")
        elif op == "null":
            clauses.append(f"{ident} IS NULL")
        elif op == "notnull":
            clauses.append(f"{ident} IS NOT NULL")
        elif op in OPS and val is not None:
            clauses.append(f"{ident} {OPS[op]} ?")
            args.append(val)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", args


def _order(e: Entity, sort: str | None, direction: str) -> str:
    extra_sortable = {"severity_rank", "readiness_rank"}
    col = sort if sort in e.by_key or sort in extra_sortable else e.sort
    if col == "severity":
        col = "severity_rank"
    tie = f', "{e.columns[0].key}"' if col != e.columns[0].key else ""
    return f' ORDER BY "{col}" {"DESC" if direction == "desc" else "ASC"} NULLS LAST{tie}'


def query(cur: duckdb.DuckDBPyConnection, entity: str, *, offset: int = 0, limit: int = 100, sort: str | None = None,
          direction: str = "asc", q: str | None = None, filters: list[dict] | None = None,
          extra: tuple[str, list] | None = None) -> dict[str, Any]:
    e = ENTITIES[entity]
    where, args = _where(e, q, filters, extra)
    select = ", ".join(f'"{c.key}"' for c in e.columns)
    total = cur.execute(f'SELECT count(*) FROM "{e.table}"{where}', args).fetchone()[0]
    data = rows(cur, f'SELECT {select}, source_id FROM "{e.table}"{where}{_order(e, sort, direction)} LIMIT ? OFFSET ?',
                [*args, max(1, min(limit, 1000)), max(0, offset)])
    return {"total": total, "rows": data}


def facets(cur: duckdb.DuckDBPyConnection, entity: str, col: str, q: str | None = None,
           filters: list[dict] | None = None, extra: tuple[str, list] | None = None) -> list[dict[str, Any]]:
    e = ENTITIES[entity]
    if col not in e.by_key:
        return []
    where, args = _where(e, q, [f for f in (filters or []) if f.get("col") != col], extra)
    return rows(cur, f'SELECT "{col}" AS value, count(*) AS n FROM "{e.table}"{where} GROUP BY 1 ORDER BY n DESC LIMIT 200', args)


def export_csv(cur: duckdb.DuckDBPyConnection, entity: str, *, sort: str | None = None, direction: str = "asc",
               q: str | None = None, filters: list[dict] | None = None,
               extra: tuple[str, list] | None = None) -> Iterator[str]:
    """Stream every matching row (all columns) as CSV."""
    e = ENTITIES[entity]
    where, args = _where(e, q, filters, extra)
    select = ", ".join(f'"{c.key}"' for c in e.columns)
    res = cur.execute(f'SELECT {select} FROM "{e.table}"{where}{_order(e, sort, direction)}', args)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([c.label + (" (MiB)" if c.fmt == "mib" else " (%)" if c.fmt == "pct" else " (MHz)" if c.fmt == "mhz" else "")
                     for c in e.columns])
    while True:
        chunk = res.fetchmany(5000)
        if not chunk:
            break
        writer.writerows(chunk)
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate()
    if buf.tell():
        yield buf.getvalue()
