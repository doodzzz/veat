#!/usr/bin/env python3
"""Generate a realistic synthetic RVTools 4.x export for demos, tests and benchmarks.

The estate mixes hardware generations, ESXi releases and deliberate defects so that
every VEAT rule has something to find. Output is deterministic for a given seed.

    python scripts/gen_rvtools.py out.xlsx --vms 1500
    python scripts/gen_rvtools.py big.xlsx --vms 20000 --seed 7
    python scripts/gen_rvtools.py vc.xlsx --collector --vcd vcd.xlsx   # plus the Cloud Director workbook
"""

from __future__ import annotations

import argparse
import copy
import random
import uuid
import zlib
from datetime import datetime, timedelta

import xlsxwriter

NOW = datetime(2026, 10, 5, 9, 30, 0)

# name, dc, hosts, vendor, model, cpu model, sockets, cores/cpu, GHz, RAM GiB, esx (ver, build),
# nic (driver, speed, count), hba driver, switch type, flags
CLUSTER_TEMPLATES = [
    dict(name="RUH-PROD-01", dc="DC-Riyadh", hosts=12, vendor="Dell Inc.", model="PowerEdge R750",
         cpu="Intel(R) Xeon(R) Gold 6338 CPU @ 2.00GHz", sockets=2, cores=32, mhz=2000, ram=768,
         esx=("8.0.3", 24674464), nic=("icen", 25000, 4), hba="lpfc", net="vds:DSwitch-RUH-Prod", weight=30,
         evc="intel-icelake", util=(0.38, 0.62)),
    dict(name="RUH-PROD-02", dc="DC-Riyadh", hosts=8, vendor="HPE", model="ProLiant DL380 Gen10",
         cpu="Intel(R) Xeon(R) Gold 6248R CPU @ 3.00GHz", sockets=2, cores=24, mhz=3000, ram=512,
         esx=("8.0.3", 24859861), nic=("bnxtnet", 10000, 4), hba="qlnativefc", net="vds:DSwitch-RUH-Prod",
         weight=18, evc="intel-cascadelake", util=(0.55, 0.86), mixed_build=24674464),
    dict(name="RUH-DB-01", dc="DC-Riyadh", hosts=6, vendor="Dell Inc.", model="PowerEdge R740",
         cpu="Intel(R) Xeon(R) Gold 6154 CPU @ 3.00GHz", sockets=2, cores=18, mhz=3000, ram=768,
         esx=("8.0.2", 22380479), nic=("qedentv", 25000, 4), hba="lpfc", net="vds:DSwitch-RUH-DB", weight=2.5,
         evc="intel-skylake", util=(0.30, 0.58), profile="db"),
    dict(name="RUH-VDI-01", dc="DC-Riyadh", hosts=6, vendor="Cisco Systems Inc", model="UCSB-B200-M5",
         cpu="Intel(R) Xeon(R) Gold 6148 CPU @ 2.40GHz", sockets=2, cores=20, mhz=2400, ram=384,
         esx=("7.0.3", 23794027), nic=("nenic", 20000, 2), hba="nfnic", net="vds:DSwitch-RUH-VDI", weight=14,
         evc="intel-skylake", util=(0.62, 0.91), profile="vdi", drs="partiallyAutomated"),
    dict(name="RUH-MGMT-01", dc="DC-Riyadh", hosts=4, vendor="Lenovo", model="ThinkSystem SR650 V3",
         cpu="Intel(R) Xeon(R) Gold 6430 CPU @ 2.10GHz", sockets=2, cores=32, mhz=2100, ram=1024,
         esx=("8.0.3", 25429389), nic=("nmlx5_core", 25000, 4), hba=None, net="vds:DSwitch-RUH-Mgmt", weight=4,
         evc="intel-sapphirerapids", util=(0.22, 0.41), vsan=True, profile="mgmt"),
    dict(name="JED-PROD-01", dc="DC-Jeddah", hosts=6, vendor="Dell Inc.", model="PowerEdge R730",
         cpu="Intel(R) Xeon(R) CPU E5-2680 v4 @ 2.40GHz", sockets=2, cores=14, mhz=2400, ram=256,
         esx=("7.0.3", 21930508), nic=("nmlx4_en", 10000, 2), hba="qlnativefc", net="std", weight=7,
         evc="intel-broadwell", util=(0.58, 0.88), admission=False, vmfs=5),
    dict(name="JED-EDGE-01", dc="DC-Jeddah", hosts=3, vendor="Dell Inc.", model="PowerEdge R6525",
         cpu="AMD EPYC 7402 24-Core Processor", sockets=2, cores=24, mhz=2800, ram=512,
         esx=("8.0.3", 24674464), nic=("i40en", 10000, 2), hba=None, net="vds:DSwitch-JED", weight=5,
         evc="amd-zen2", util=(0.25, 0.47), nfs=True, dhcp=True),
    dict(name="JED-DMZ-01", dc="DC-Jeddah", hosts=2, vendor="HP", model="ProLiant DL360 Gen9",
         cpu="Intel(R) Xeon(R) CPU E5-2650 v3 @ 2.30GHz", sockets=2, cores=10, mhz=2300, ram=128,
         esx=("6.7.0", 14320388), nic=("igbn", 1000, 4), hba=None, net="std", weight=1.2,
         evc="", util=(0.41, 0.72), ha=False, drs_enabled=False, local_only=True, vmfs=5),
    dict(name="", dc="DC-Riyadh", hosts=1, vendor="Dell Inc.", model="PowerEdge R620",
         cpu="Intel(R) Xeon(R) CPU E5-2620 v2 @ 2.10GHz", sockets=2, cores=6, mhz=2100, ram=96,
         esx=("6.5.0", 13932383), nic=("igbn", 1000, 4), hba=None, net="std", weight=0.4,
         evc="", util=(0.12, 0.35), local_only=True, vmfs=5, standalone=True),
]

# (os config string, tools string or None=same, weight, family)
OSES = [
    ("Microsoft Windows Server 2022 (64-bit)", 16, "win"), ("Microsoft Windows Server 2019 (64-bit)", 20, "win"),
    ("Microsoft Windows Server 2016 or later (64-bit)", 12, "win"), ("Microsoft Windows Server 2012 (64-bit)", 5, "win"),
    ("Microsoft Windows Server 2008 R2 (64-bit)", 2.5, "win"), ("Microsoft Windows Server 2003 (32-bit)", 0.4, "win"),
    ("Red Hat Enterprise Linux 9 (64-bit)", 8, "lin"), ("Red Hat Enterprise Linux 8 (64-bit)", 10, "lin"),
    ("Red Hat Enterprise Linux 7 (64-bit)", 6, "lin"), ("Red Hat Enterprise Linux 6 (64-bit)", 1.5, "lin"),
    ("Red Hat Enterprise Linux 5 (64-bit)", 0.3, "lin"), ("CentOS 7 (64-bit)", 3, "lin"),
    ("Ubuntu Linux (64-bit)", 5, "lin"), ("SUSE Linux Enterprise 15 (64-bit)", 2, "lin"),
    ("SUSE Linux Enterprise 12 (64-bit)", 1.5, "lin"), ("Oracle Linux 8 (64-bit)", 3, "lin"),
    ("VMware Photon OS (64-bit)", 2, "lin"), ("Debian GNU/Linux 11 (64-bit)", 1, "lin"),
    ("Oracle Solaris 10 (64-bit)", 0.25, "oth"), ("FreeBSD 11 (64-bit)", 0.2, "oth"),
    ("Apple macOS 10.14 (64-bit)", 0.12, "oth"), ("Other (32-bit)", 0.3, "oth"),
    ("Other 3.x or later Linux (64-bit)", 1, "lin"),
]
VDI_OSES = [("Microsoft Windows 10 (64-bit)", 60, "win"), ("Microsoft Windows 11 (64-bit)", 35, "win"),
            ("Microsoft Windows 7 (64-bit)", 5, "win")]
HW_BY_ESX = {"6.5": [8, 9, 10, 11, 13], "6.7": [7, 9, 10, 11, 13, 14], "7.0": [9, 10, 11, 13, 14, 15, 17, 19],
             "8.0": [10, 11, 13, 14, 15, 17, 19, 20, 21]}
APPS = ["app", "web", "sql", "ora", "dc", "file", "print", "sap", "erp", "crm", "mq", "k8s", "git", "mon",
        "bkp", "ftp", "mail", "sec", "siem", "idx", "cache", "api", "etl", "dwh", "bi", "pay", "core", "atm"]
ENVS = ["prd", "prd", "prd", "uat", "dev", "tst", "dr"]
PHOTON, UBUNTU = "VMware Photon OS (64-bit)", "Ubuntu Linux (64-bit)"
# VMware appliances placed in the management cluster first: (name, guest OS, vCPU, GiB, annotation).
# Some carry the product annotation an OVA deployment leaves behind, others only a telling name.
APPLIANCES = [
    ("ruh-vcsa01", PHOTON, 8, 30, "VMware vCenter Server Appliance"),
    ("ruh-vcsa02", PHOTON, 4, 21, "VMware vCenter Server Appliance"),
    ("ruh-nsxmgr01", UBUNTU, 6, 24, "NSX Unified Appliance"),
    ("ruh-nsxmgr02", UBUNTU, 6, 24, "NSX Unified Appliance"),
    ("ruh-nsxmgr03", UBUNTU, 6, 24, ""),
    ("ruh-nsx-edge01", UBUNTU, 8, 32, ""),
    ("ruh-nsx-edge02", UBUNTU, 8, 32, ""),
    ("ruh-vcd-cell01", PHOTON, 4, 16, "VMware Cloud Director appliance"),
    ("ruh-vcd-cell02", PHOTON, 4, 16, "VMware Cloud Director appliance"),
    ("ruh-vrops01", PHOTON, 8, 32, ""),
    ("ruh-vrli01", PHOTON, 8, 16, "VMware Aria Operations for Logs"),
    ("ruh-sddc-manager", PHOTON, 4, 16, "SDDC Manager"),
    ("ruh-hcx-mgr01", PHOTON, 4, 12, ""),
    ("vCLS-6a1f0c2e-41d7-4c4e-9b0b-5f2e1d7c8a90", "Other 4.x or later Linux (64-bit)", 1, 0.125, "vSphere Cluster Service VM"),
]


# Port group purpose per VLAN; names no longer depend on the VM's environment.
VLAN_ROLE = {110: "app", 120: "web", 130: "db", 210: "dev", 220: "test", 310: "dmz", 400: "backup"}

# VMware Cloud Director tenants (fictional) on RUH-PROD-02, which serves as a Provider VDC.
# (org name, code, [(Org VDC suffix, allocation model)], weight, tenant address space)
VCD_ORGS = [
    ("acme-logistics", "ACME", [("PROD", "allocation"), ("DEV", "payg")], 4, "192.168"),
    ("bluefin-retail", "BLUEFIN", [("PROD", "reservation")], 2, "192.168"),
    ("cedar-health", "CEDAR", [("PROD", "elastic"), ("DR", "payg")], 3, "172.16"),
    ("nimbus-fintech", "NIMBUS", [("PROD", "reservation"), ("DEV", "payg"), ("TEST", "payg")], 3, "10.200"),
]
VCD_VAPPS = {"web-portal": "web", "erp": "erp", "crm": "crm", "data-platform": "db", "ci-cd": "ci", "batch": "job"}
VCD_NETS = {"web": 10, "app": 20, "db": 30}
VCD_RP = {  # CPU limit, CPU reservation (MHz), memory limit, memory reservation (MB), expandable
    "reservation": (96000, 96000, 393216, 393216, False),
    "allocation": (160000, 40000, 524288, 262144, False),
    "elastic": (-1, 30000, -1, 196608, False),
    "payg": (-1, 0, -1, 0, True),
}


# The physical adapter behind each demo NIC driver as VEAT Collector 1.6+ writes it in vNIC: vSphere's PCI device
# name ("Model"), vendor name, and the VID / DID / SVID / SSID PCI IDs (4 lower-case hex digits).
NIC_MODELS = {
    "icen": ("Ethernet Controller E810-XXV for SFP", "Intel(R)", "8086", "159b", "8086", "0003"),
    "bnxtnet": ("BCM57414 NetXtreme-E 10Gb/25Gb RDMA Ethernet Controller", "Broadcom Inc. and subsidiaries", "14e4", "16d7", "14e4", "4140"),
    "qedentv": ("FastLinQ QL41000 Series 10/25/40/50GbE Controller", "QLogic Corp.", "1077", "8070", "1077", "0001"),
    "nenic": ("VIC Ethernet NIC", "Cisco Systems Inc", "1137", "0043", "1137", "012c"),
    "nmlx5_core": ("MT27800 Family [ConnectX-5]", "Mellanox Technologies", "15b3", "1017", "15b3", "0007"),
    "nmlx4_en": ("MT27520 Family [ConnectX-3 Pro]", "Mellanox Technologies", "15b3", "1007", "15b3", "0006"),
    "i40en": ("Ethernet Controller X710 for 10GbE SFP+", "Intel(R)", "8086", "1572", "8086", "0007"),
    "igbn": ("I350 Gigabit Network Connection", "Intel(R)", "8086", "1521", "8086", "0001"),
}
NIC_COLS = ["Model", "Vendor", "VID", "DID", "SVID", "SSID"]

# ---- VEAT Collector 1.6: GPUs (vHostGPU, vVMGPU). Per cluster (name prefix): the GPU boards of its first hosts.
# (model as vSphere names it, VID, DID, SVID, SSID, memory MiB, GPUs per board, boards per host, hosts, use)
GPU_PLAN = {
    "RUH-PROD-01": ("GA100 [A100 PCIe 80GB]", "10de", "20b5", "10de", "1533", 81920, 1, 2, 3, "vgpu"),
    "RUH-VDI-01": ("GM107GL [Tesla M10]", "10de", "13bd", "10de", "1160", 8192, 4, 1, 6, "vgpu"),
    "RUH-DB-01": ("TU104GL [Tesla T4]", "10de", "1eb8", "10de", "12a2", 15360, 1, 1, 2, "passthrough"),
    "JED-PROD-01": ("GK210GL [Tesla K80]", "10de", "102d", "10de", "106c", 12288, 2, 1, 1, "passthrough"),
}
VGPU_PROFILES = {"20b5": ["grid_a100d-20c", "grid_a100d-40c", "grid_a100d-10c"], "13bd": ["grid_m10-2b", "grid_m10-1b", "grid_m10-2q"]}
VGPU_TYPES = {"20b5": "grid_a100d-1-10c,grid_a100d-10c,grid_a100d-20c,grid_a100d-40c,grid_a100d-80c",
              "13bd": "grid_m10-0b,grid_m10-1b,grid_m10-2b,grid_m10-1q,grid_m10-2q,grid_m10-4q,grid_m10-8q"}
HOST_GPU_COLS = ["Host", "Datacenter", "Cluster", "PCI", "Model", "Vendor", "VID", "DID", "SVID", "SSID", "Graphics type",
                 "Configured type", "Memory MiB", "Passthrough capable", "Passthrough enabled", "Passthrough active", "SR-IOV VFs",
                 "# VMs", "VMs", "Assignment policy", "Host vGPU profiles"]
VM_GPU_COLS = ["Device", "Type", "vGPU profile", "Model", "Vendor", "VID", "DID", "PCI", "Custom label", "vMotion supported",
               "3D renderer", "Graphics memory MiB"]


# ---- VEAT Collector 1.7: host disks (vHostDisk) and the NVMe adapters every export lists in vHBA. Per cluster (name
# prefix): the NVMe devices of every host as (vSphere device model, capacity GB, use, PCI name of the adapter),
# use = free | vmfs (a local datastore) | vsan (vSAN ESA) | tier (an NVMe memory tier, first host only); and the
# boot device (model, GB, NVMe?). Deterministic: no random stream.
P5600 = "NVMe Datacenter SSD [3DNAND] SE/ME U.2 (P4510/P4610/P5510/P5520/P5600)"
DISK_PLAN = {
    "RUH-PROD-01": ([("Dell Ent NVMe P5600 MU U.2 3.2TB", 3200, "free", P5600)] * 2, ("Dell BOSS-N1", 480, False)),
    "RUH-PROD-02": ([("MO001600KXPTR", 1600, "free", "NVMe SSD Controller CM6")], ("HPE NS204i-p Gen10+ Boot Controller", 480, True)),
    "RUH-DB-01": ([("Dell Ent NVMe P5620 MU U.2 1.6TB", 1600, "vmfs", "NVMe Datacenter SSD [3DNAND] SE/ME U.2 (P5620)")],
                  ("Dell BOSS-S1", 240, False)),
    "RUH-VDI-01": ([], ("Micron_5300_MTFDDAV240TDS", 240, False)),
    "RUH-MGMT-01": ([("KCM6XVUL3T20", 3200, "vsan", "NVMe SSD Controller CM6")] * 4, ("Lenovo M.2 SATA 480GB SSD", 480, False)),
    "JED-PROD-01": ([("Dell Ent NVMe CM6 RI 1.92TB", 1920, "free", "NVMe SSD Controller CM6")], ("Dell BOSS-S1", 240, False)),
    "JED-EDGE-01": ([("Dell Ent NVMe CM6 MU 1.6TB", 1600, "free", "NVMe SSD Controller CM6")] * 2, ("Dell BOSS-S2", 480, False)),
    "JED-DMZ-01": ([], ("HP EG0600FBDSR", 600, False)),
}
HOST_DISK_COLS = ["Host", "Datacenter", "Cluster", "Device", "Display name", "NVMe", "Local", "SSD", "Transport", "Adapter",
                  "Adapter model", "Driver", "Vendor", "Model", "Revision", "Serial #", "Capacity MiB", "Block size",
                  "Oper. State", "Partitions", "Used by", "Datastores", "vSAN", "Memory tier"]
TIER_COLS = ["Memory Tier NVMe MiB", "Memory Tier NVMe %", "Persistent Memory MiB"]


def disk_plan(c: dict) -> tuple[list, tuple] | None:
    return next((v for k, v in DISK_PLAN.items() if c["name"].startswith(k)), None)


def tier_active(h: dict) -> bool:
    """The first JED-EDGE-01 host runs the 8.0 Update 3 tech preview of NVMe memory tiering (25%)."""
    return h["c"]["name"].startswith("JED-EDGE-01") and h is h["c"]["host_objs"][0]


# ---- VEAT Collector 1.3: Supervisor and VPC sheets (headers as the collector writes them, without the VI SDK tail)
WCP_SHEETS = [
    ("vSupervisor", ["Supervisor", "Supervisor ID", "Config status", "Kubernetes status", "Kubernetes version",
                     "Available versions", "Last upgraded", "Clusters", "Datacenter", "Zones", "Size", "Network provider",
                     "API endpoint", "API server management endpoint", "API server cluster endpoint", "API server DNS names",
                     "API servers", "Control plane network", "Control plane IP mode", "Control plane starting IP",
                     "Control plane IP count", "Control plane subnet mask", "Control plane gateway", "Control plane floating IP",
                     "Control plane DNS servers", "Control plane DNS search domains", "Control plane NTP servers",
                     "Workload DNS servers", "Workload NTP servers", "Primary workload network", "Workload networks",
                     "Service CIDR", "Pod CIDRs", "Ingress CIDRs", "Egress CIDRs", "Namespace subnet prefix", "Routed mode",
                     "Distributed switch", "NSX edge cluster", "NSX tier-0 gateway", "NSX project", "VPC connectivity profile",
                     "Default private CIDRs", "Load balancers", "Control plane storage policy", "Ephemeral storage policy",
                     "Image storage policy", "Default image registry", "Content libraries", "vSphere Pods",
                     "Supervisor Services enabled", "CPU used MHz", "CPU capacity MHz", "Memory used MiB", "Memory capacity MiB",
                     "Storage used MiB", "Storage capacity MiB", "Namespaces", "Supervisor Services", "Messages"]),
    ("vSupervisorNet", ["Supervisor", "Network", "Primary", "Network provider", "Port group", "IP mode", "Address ranges",
                        "Subnet mask", "Gateway", "Namespace network CIDRs", "Ingress CIDRs", "Egress CIDRs",
                        "NSX tier-0 gateway", "Subnet prefix length", "Routed mode", "Namespaces"]),
    ("vSupervisorService", ["Service", "Service ID", "State", "Description", "Versions", "Supervisor", "Installed version",
                            "Desired version", "Config status"]),
    ("vNamespace", ["Namespace", "Supervisor", "Clusters", "Config status", "Description", "Self-service", "Creator",
                    "CPU used MHz", "Memory used MiB", "Storage used MiB", "CPU limit MHz", "Memory limit MiB",
                    "Storage limit MiB", "Storage policies", "VM classes", "Content libraries", "Zones", "Network provider",
                    "Networks", "VPC", "VPC private CIDRs", "Default subnet size", "Access", "Messages"]),
    ("vVMClass", ["VM class", "vCPUs", "Memory MiB", "CPU reservation %", "Memory reservation %", "vGPU profiles",
                  "DirectPath I/O devices", "Namespaces", "VMs", "Config status", "Description"]),
    ("vZone", ["Zone", "Description", "Clusters", "Supervisors", "Namespaces"]),
    ("vNSXProject", ["Project", "Project ID", "Default", "Description", "NSX path", "External ID", "Gateways",
                     "Edge clusters", "External IP blocks", "VPC connectivity profiles", "VPCs"]),
    ("vVPC", ["VPC", "VPC ID", "Project", "NSX path", "External ID", "VPC connectivity profile", "Private CIDRs", "Subnets",
              "Namespaces"]),
    ("vVPCSubnet", ["Subnet", "Subnet ID", "External ID", "VPC", "VPC ID", "Project"]),
    ("vVPCProfile", ["Profile", "Profile ID", "Project", "Default", "Description", "NSX path", "Transit gateway",
                     "Network stack", "External IP blocks", "Private TGW IP blocks"]),
    ("vIPBlock", ["IP block", "Project", "Kind", "NSX path", "CIDRs", "Ranges", "Used IPs", "Available IPs",
                  "Available ranges", "VPC connectivity profiles"]),
]


def wcp_rows(names: dict[str, str], vpc: bool) -> list[tuple[str, dict]]:
    """Supervisor/VPC rows for the demo estate, deterministic. Two Supervisors in DC-Riyadh:

    * sv-ruh-mgmt on RUH-MGMT-01, NSX segment networking, Kubernetes 1.30, status WARNING, one namespace in ERROR,
      its egress range overlapping the web VLAN's subnet (10.20.120.0/24);
    * sv-ruh-prod on RUH-PROD-01: VDS networking behind HAProxy on Kubernetes 1.29 (vCenter 8.0), or - with ``vpc`` - NSX
      VPC networking on Kubernetes 1.30 (vCenter 9.0), with projects, VPCs, subnets, a connectivity profile and IP blocks.
    """
    mgmt, prod = names.get("RUH-MGMT-01", "RUH-MGMT-01"), names.get("RUH-PROD-01", "RUH-PROD-01")
    out: list[tuple[str, dict]] = []
    sv = lambda **r: out.append(("vSupervisor", r))  # noqa: E731
    common = {"Datacenter": "DC-Riyadh", "Control plane IP mode": "STATICRANGE", "Control plane subnet mask": "255.255.255.0",
              "Control plane gateway": "10.20.10.1", "Control plane DNS servers": "10.20.10.5, 10.20.10.6",
              "Control plane DNS search domains": "corp.example", "Control plane NTP servers": "10.20.10.7",
              "Workload DNS servers": "10.20.10.5", "Workload NTP servers": "10.20.10.7", "Service CIDR": "10.96.0.0/23",
              "Control plane storage policy": "vSAN Default Storage Policy", "Ephemeral storage policy": "vSAN Default Storage Policy",
              "Image storage policy": "vSAN Default Storage Policy", "Content libraries": "vks-releases"}
    sv(**common, **{
        "Supervisor": "sv-ruh-mgmt", "Supervisor ID": "domain-c1012", "Config status": "RUNNING", "Kubernetes status": "WARNING",
        "Kubernetes version": "v1.30.10+vmware.1-fips-vsc0.1.12-24564738", "Available versions": "", "Last upgraded": "2026-07-14T08:12:44Z",
        "Clusters": mgmt, "Zones": "", "Size": "TINY", "Network provider": "NSXT_CONTAINER_PLUGIN",
        "API endpoint": "10.20.230.2", "API server management endpoint": "10.20.10.61", "API server cluster endpoint": "10.20.230.2",
        "API server DNS names": "sv-mgmt.corp.example", "API servers": "10.20.230.2", "Control plane network": "dvpg-mgmt",
        "Control plane starting IP": "10.20.10.60", "Control plane IP count": 5, "Control plane floating IP": "",
        "Primary workload network": "", "Workload networks": "", "Pod CIDRs": "10.244.0.0/20",
        "Ingress CIDRs": "10.20.230.0/24", "Egress CIDRs": "10.20.120.224/27", "Namespace subnet prefix": 28, "Routed mode": False,
        "Distributed switch": "DSwitch-RUH-Mgmt", "NSX edge cluster": "ec-ruh-01", "NSX tier-0 gateway": "t0-ruh",
        "Load balancers": "", "Default image registry": "", "vSphere Pods": True, "Supervisor Services enabled": True,
        "CPU used MHz": 18400, "CPU capacity MHz": 268800, "Memory used MiB": 151552, "Memory capacity MiB": 4194304,
        "Storage used MiB": 1843200, "Storage capacity MiB": 30408704, "Namespaces": 2,
        "Supervisor Services": "Harbor v2.9.1+vmware.1-tkg.1, Contour v1.28.2+vmware.1-tkg.1, vSphere Kubernetes Service 3.3.0+v1.31",
        "Messages": "WARNING: Kubernetes control plane node SupervisorControlPlaneVM (2) is not ready; ControlPlaneHealthy false (NodeNotReady)"})
    if vpc:
        sv(**common, **{
            "Supervisor": "sv-ruh-prod", "Supervisor ID": "e4b1c2d3-1111-4c3a-9f00-0c2a1b3d4e5f", "Config status": "RUNNING",
            "Kubernetes status": "READY", "Kubernetes version": "v1.30.10+vmware.1-fips-vsc9.0.1.0-24942037",
            "Available versions": "v1.31.6+vmware.3-fips-vsc9.0.1.0-24942037", "Last upgraded": "2026-09-02T21:40:10Z",
            "Clusters": prod, "Zones": "zone-ruh-prod", "Size": "SMALL", "Network provider": "NSX_VPC",
            "API endpoint": "10.50.0.2", "API server management endpoint": "10.20.10.71", "API server cluster endpoint": "10.50.0.2",
            "API server DNS names": "sv-prod.corp.example", "API servers": "10.50.0.2", "Control plane network": "dvpg-mgmt",
            "Control plane starting IP": "10.20.10.70", "Control plane IP count": 5, "Control plane floating IP": "",
            "Primary workload network": "", "Workload networks": "", "Pod CIDRs": "", "Ingress CIDRs": "", "Egress CIDRs": "",
            "Namespace subnet prefix": None, "Routed mode": None, "Distributed switch": "DSwitch-RUH-Prod", "NSX edge cluster": "",
            "NSX tier-0 gateway": "", "NSX project": "default", "VPC connectivity profile": "default",
            "Default private CIDRs": "172.26.0.0/16", "Load balancers": "", "Default image registry": "",
            "vSphere Pods": True, "Supervisor Services enabled": True, "CPU used MHz": 96400, "CPU capacity MHz": 768000,
            "Memory used MiB": 1630208, "Memory capacity MiB": 9437184, "Storage used MiB": 9830400, "Storage capacity MiB": 52428800,
            "Namespaces": 3, "Supervisor Services": "vSphere Kubernetes Service 3.4.0+v1.33", "Messages": ""})
    else:
        sv(**common, **{
            "Supervisor": "sv-ruh-prod", "Supervisor ID": "domain-c1003", "Config status": "RUNNING", "Kubernetes status": "READY",
            "Kubernetes version": "v1.29.7+vmware.1-fips-vsc0.1.10-24224934",
            "Available versions": "v1.30.10+vmware.1-fips-vsc0.1.12-24564738", "Last upgraded": "2025-11-20T19:05:31Z",
            "Clusters": prod, "Zones": "", "Size": "SMALL", "Network provider": "VSPHERE_NETWORK",
            "API endpoint": "10.20.160.240", "API server management endpoint": "10.20.10.71", "API server cluster endpoint": "10.20.160.240",
            "API server DNS names": "sv-prod.corp.example", "API servers": "10.20.160.240", "Control plane network": "dvpg-mgmt",
            "Control plane starting IP": "10.20.10.70", "Control plane IP count": 5, "Control plane floating IP": "",
            "Primary workload network": "primary-wl", "Workload networks": "primary-wl, wl-team-data", "Pod CIDRs": "",
            "Ingress CIDRs": "", "Egress CIDRs": "", "Namespace subnet prefix": None, "Routed mode": None,
            "Distributed switch": "", "NSX edge cluster": "", "NSX tier-0 gateway": "", "NSX project": "", "VPC connectivity profile": "",
            "Default private CIDRs": "", "Load balancers": "haproxy-ruh (HA_PROXY) VIPs 10.20.160.240-10.20.160.254 servers 10.20.10.80:5556",
            "Default image registry": "", "vSphere Pods": False, "Supervisor Services enabled": True,
            "CPU used MHz": 96400, "CPU capacity MHz": 768000, "Memory used MiB": 1630208, "Memory capacity MiB": 9437184,
            "Storage used MiB": 9830400, "Storage capacity MiB": 52428800, "Namespaces": 3,
            "Supervisor Services": "vSphere Kubernetes Service 3.3.0+v1.31", "Messages": ""})
        out += [("vSupervisorNet", {"Supervisor": "sv-ruh-prod", "Network": "primary-wl", "Primary": True,
                                    "Network provider": "VSPHERE_NETWORK", "Port group": "dvpg-k8s-vlan160", "IP mode": "STATICRANGE",
                                    "Address ranges": "10.20.160.10-10.20.160.200", "Subnet mask": "255.255.255.0",
                                    "Gateway": "10.20.160.1", "Namespaces": "team-payments, sandbox"}),
                ("vSupervisorNet", {"Supervisor": "sv-ruh-prod", "Network": "wl-team-data", "Primary": False,
                                    "Network provider": "VSPHERE_NETWORK", "Port group": "dvpg-k8s-vlan161", "IP mode": "STATICRANGE",
                                    "Address ranges": "10.20.161.10-10.20.161.200", "Subnet mask": "255.255.255.0",
                                    "Gateway": "10.20.161.1", "Namespaces": "team-data"})]
    out.append(("vSupervisorNet", {"Supervisor": "sv-ruh-mgmt", "Network": "ncp-default", "Primary": True,
                                   "Network provider": "NSXT_CONTAINER_PLUGIN", "Namespace network CIDRs": "10.244.0.0/20",
                                   "Ingress CIDRs": "10.20.230.0/24", "Egress CIDRs": "10.20.120.224/27", "NSX tier-0 gateway": "t0-ruh",
                                   "Subnet prefix length": 28, "Routed mode": False, "Namespaces": "platform-ops, observability"}))
    vks = "tkg.vsphere.vmware.com"
    out += [(("vSupervisorService"), r) for r in [
        {"Service": "Harbor", "Service ID": "harbor.tanzu.vmware.com", "State": "ACTIVATED", "Description": "Container registry",
         "Versions": "v2.9.1+vmware.1-tkg.1", "Supervisor": "sv-ruh-mgmt", "Installed version": "v2.9.1+vmware.1-tkg.1",
         "Desired version": "v2.9.1+vmware.1-tkg.1", "Config status": "CONFIGURED"},
        {"Service": "Contour", "Service ID": "contour.tanzu.vmware.com", "State": "ACTIVATED", "Description": "Ingress controller",
         "Versions": "v1.28.2+vmware.1-tkg.1", "Supervisor": "sv-ruh-mgmt", "Installed version": "v1.28.2+vmware.1-tkg.1",
         "Desired version": "v1.28.2+vmware.1-tkg.1", "Config status": "CONFIGURED"},
        {"Service": "vSphere Kubernetes Service", "Service ID": vks, "State": "ACTIVATED", "Description": "Kubernetes clusters",
         "Versions": "3.3.0+v1.31, 3.4.0+v1.33", "Supervisor": "sv-ruh-mgmt", "Installed version": "3.3.0+v1.31",
         "Desired version": "3.4.0+v1.33", "Config status": "CONFIGURING"},
        {"Service": "vSphere Kubernetes Service", "Service ID": vks, "State": "ACTIVATED", "Description": "Kubernetes clusters",
         "Versions": "3.3.0+v1.31, 3.4.0+v1.33", "Supervisor": "sv-ruh-prod",
         "Installed version": "3.4.0+v1.33" if vpc else "3.3.0+v1.31", "Desired version": "3.4.0+v1.33" if vpc else "3.3.0+v1.31",
         "Config status": "CONFIGURED"},
        {"Service": "Velero vSphere Operator", "Service ID": "velero.vsphere.vmware.com", "State": "DEACTIVATED",
         "Description": "Backup and restore", "Versions": "v1.6.1", "Supervisor": "", "Installed version": "", "Desired version": "",
         "Config status": ""},
    ]]
    prod_net = "VPC" if vpc else "primary-wl"
    nss = [
        ("platform-ops", "sv-ruh-mgmt", mgmt, "ERROR", 4200, 16384, 204800, 20000, 65536, 1048576, "NSXT_CONTAINER_PLUGIN", "ncp-default",
         "", "", "ERROR: Namespace network ncp-default: failed to allocate subnet (IP pool exhausted)"),
        ("observability", "sv-ruh-mgmt", mgmt, "RUNNING", 6100, 24576, 307200, None, None, None, "NSXT_CONTAINER_PLUGIN", "ncp-default",
         "", "", ""),
        ("team-payments", "sv-ruh-prod", prod, "RUNNING", 38200, 524288, 2457600, 96000, 1048576, 4194304,
         "NSX_VPC" if vpc else "VSPHERE_NETWORK", prod_net, "team-payments-vpc" if vpc else "", "172.27.0.0/24, 10.20.110.0/26" if vpc else "", ""),
        ("team-data", "sv-ruh-prod", prod, "RUNNING", 41000, 786432, 4915200, 120000, 1048576, 8388608,
         "NSX_VPC" if vpc else "VSPHERE_NETWORK", "VPC" if vpc else "wl-team-data", "sv-ruh-prod-vpc" if vpc else "", "", ""),
        ("sandbox", "sv-ruh-prod", prod, "RUNNING", 2600, 65536, 102400, None, None, 512000,
         "NSX_VPC" if vpc else "VSPHERE_NETWORK", prod_net, "sv-ruh-prod-vpc" if vpc else "", "", ""),
    ]
    for ns, sup, cl, st, cpu, mem, sto, cl_cpu, cl_mem, cl_sto, prov, nets, vpc_name, vpc_cidrs, msg in nss:
        out.append(("vNamespace", {
            "Namespace": ns, "Supervisor": sup, "Clusters": cl, "Config status": st, "Description": "", "Self-service": ns == "sandbox",
            "Creator": "administrator@vsphere.local", "CPU used MHz": cpu, "Memory used MiB": mem, "Storage used MiB": sto,
            "CPU limit MHz": cl_cpu, "Memory limit MiB": cl_mem, "Storage limit MiB": cl_sto,
            "Storage policies": "vSAN Default Storage Policy" if sup == "sv-ruh-mgmt" else "Gold-Tier (2097152 MiB), Silver-Tier",
            "VM classes": "best-effort-small, guaranteed-medium" + (", gpu-a100-8c" if ns == "team-data" else ""),
            "Content libraries": "vks-releases", "Zones": "zone-ruh-prod" if vpc and sup == "sv-ruh-prod" else "",
            "Network provider": prov, "Networks": nets, "VPC": vpc_name, "VPC private CIDRs": vpc_cidrs,
            "Default subnet size": 16 if vpc_name else None,
            "Access": "devops@corp.example (EDIT), auditors@corp.example (VIEW)", "Messages": msg}))
    for name, cpu, mem, cres, mres, vgpu, nss_, vms in [
            ("best-effort-small", 2, 4096, 0, 0, "", "platform-ops, observability, team-payments, team-data, sandbox", 46),
            ("guaranteed-medium", 2, 8192, 100, 100, "", "platform-ops, observability, team-payments, team-data, sandbox", 31),
            ("best-effort-xlarge", 4, 32768, 0, 0, "", "", 0),
            ("gpu-a100-8c", 8, 65536, 100, 100, "grid_a100-8c", "team-data", 2)]:
        out.append(("vVMClass", {"VM class": name, "vCPUs": cpu, "Memory MiB": mem, "CPU reservation %": cres,
                                 "Memory reservation %": mres, "vGPU profiles": vgpu, "DirectPath I/O devices": "",
                                 "Namespaces": nss_, "VMs": vms, "Config status": "READY", "Description": ""}))
    if vpc:
        out.append(("vZone", {"Zone": "zone-ruh-prod", "Description": "Riyadh production", "Clusters": prod,
                              "Supervisors": "sv-ruh-prod", "Namespaces": "sandbox, team-data, team-payments"}))
        out.append(("vNSXProject", {"Project": "default", "Project ID": "default", "Default": True, "Description": "",
                                    "NSX path": "/orgs/default/projects/default", "External ID": "/orgs/default/projects/default",
                                    "Gateways": "t0-ruh", "Edge clusters": "ec-ruh-01", "External IP blocks": "ext-ruh (10.50.0.0/22)",
                                    "VPC connectivity profiles": "default", "VPCs": "sv-ruh-prod-vpc, team-payments-vpc"}))
        for v, pid, cidrs, subnets, nss_ in [("sv-ruh-prod-vpc", "sv-ruh-prod-vpc-01", "172.26.0.0/16", "public-a, private-a", "team-data, sandbox"),
                                             ("team-payments-vpc", "team-payments-vpc-01", "172.27.0.0/24, 10.20.110.0/26", "private-b", "team-payments")]:
            out.append(("vVPC", {"VPC": v, "VPC ID": pid, "Project": "default", "NSX path": f"/orgs/default/projects/default/vpcs/{pid}",
                                 "External ID": f"/orgs/default/projects/default/vpcs/{pid}", "VPC connectivity profile": "default",
                                 "Private CIDRs": cidrs, "Subnets": subnets, "Namespaces": nss_}))
        for s_, v, pid in [("public-a", "sv-ruh-prod-vpc", "sv-ruh-prod-vpc-01"), ("private-a", "sv-ruh-prod-vpc", "sv-ruh-prod-vpc-01"),
                           ("private-b", "team-payments-vpc", "team-payments-vpc-01")]:
            out.append(("vVPCSubnet", {"Subnet": s_, "Subnet ID": f"{pid}-{s_}", "External ID": f"/orgs/default/projects/default/vpcs/{pid}/subnets/{s_}",
                                       "VPC": v, "VPC ID": pid, "Project": "default"}))
        out.append(("vVPCProfile", {"Profile": "default", "Profile ID": "default", "Project": "default", "Default": True,
                                    "Description": "", "NSX path": "/orgs/default/projects/default/vpc-connectivity-profiles/default",
                                    "Transit gateway": "/orgs/default/projects/default/transit-gateways/default",
                                    "Network stack": "CENTRALIZED", "External IP blocks": "ext-ruh (10.50.0.0/22)",
                                    "Private TGW IP blocks": "tgw-private (100.96.0.0/16)"}))
        out += [("vIPBlock", {"IP block": "ext-ruh", "Project": "default", "Kind": "External", "NSX path": "/infra/ip-blocks/ext-ruh",
                              "CIDRs": "10.50.0.0/22", "Ranges": "", "Used IPs": 870, "Available IPs": 154,
                              "Available ranges": "10.50.3.102-10.50.3.255", "VPC connectivity profiles": "default"}),
                ("vIPBlock", {"IP block": "tgw-private", "Project": "default", "Kind": "Private TGW",
                              "NSX path": "/orgs/default/projects/default/infra/ip-blocks/tgw-private", "CIDRs": "100.96.0.0/16",
                              "Ranges": "", "Used IPs": 16, "Available IPs": 65520, "Available ranges": "100.96.0.16-100.96.255.255",
                              "VPC connectivity profiles": "default"})]
    out += [("vHealth", {"Name": "sv-ruh-mgmt", "Message": "Supervisor Kubernetes status is WARNING.", "Message type": "Supervisor"}),
            ("vHealth", {"Name": "platform-ops", "Message": "vSphere Namespace configuration status is ERROR.", "Message type": "Supervisor"})]
    return out


class Book:
    """Thin xlsxwriter wrapper: one sheet per tab, rows appended as dicts."""

    def __init__(self, path: str):
        self.wb = xlsxwriter.Workbook(path, {"constant_memory": True, "strings_to_numbers": False,
                                             "default_date_format": "yyyy/mm/dd hh:mm:ss"})
        self.bold = self.wb.add_format({"bold": True})
        self.sheets: dict[str, tuple] = {}

    def sheet(self, name: str, headers: list[str]):
        ws = self.wb.add_worksheet(name)
        ws.write_row(0, 0, headers, self.bold)
        self.sheets[name] = [ws, headers, 1]

    def add(self, name: str, row: dict):
        ws, headers, n = self.sheets[name]
        ws.write_row(n, 0, [row.get(h, "") for h in headers])
        self.sheets[name][2] = n + 1

    def close(self):
        self.wb.close()


def config_rows(b: Book, clusters: list[dict], hosts: list[dict], dvs: dict, tail: dict, vcenter: str, r: random.Random) -> None:
    """The vCenter configuration sheets VEAT Collector 1.11 writes (vClusterConfig ... vDNS), for the as-built report:
    HA/DRS/EVC per cluster, a few rules and groups, vLCM images (one cluster not compliant), switch NIOC, host NTP/DNS/
    syslog/SSH/lockdown/certificates (a host with SSH on, one without syslog, one whose certificate expires soon), VMkernel
    services, LLDP neighbours, vSAN on the management cluster, storage policies, the appliance, roles, permissions and
    DNS lookups (one host whose reverse lookup does not match)."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from veat.rvtools.schema import CONFIG_TABS  # noqa: PLC0415
    for t in CONFIG_TABS:
        b.sheet(t.sheet, [c.label for c in t.columns])
    live = [c for c in clusters if not c.get("standalone")]
    for c in live:
        name = c["cname"]
        vsan = bool(c.get("vsan"))
        ha = c.get("ha", True)
        b.add("vClusterConfig", {
            "Cluster": name, "Datacenter": c["dc"], "Hosts": len(c["host_objs"]), "HA enabled": ha, "Host monitoring": "enabled" if ha else "",
            "Admission control": ha and c.get("admission", True), "Admission control policy": "Cluster resource percentage" if ha else "",
            "Failover CPU %": 25 if ha else "", "Failover memory %": 25 if ha else "", "Host failures tolerated": 1 if ha else "",
            "Percentages computed": True, "VM restart priority": "medium", "Host isolation response": "powerOff" if vsan else "none",
            "VM component protection": "enabled" if ha else "disabled", "APD response": "restartConservative", "PDL response": "restartAggressive",
            "VM monitoring": "vmMonitoringDisabled", "Heartbeat datastore policy": "allFeasibleDsWithUserPreference",
            "Proactive HA": c["vendor"].startswith("Dell"), "Proactive HA behavior": "Automated" if c["vendor"].startswith("Dell") else "",
            "DRS enabled": c.get("drs_enabled", True), "DRS automation": c.get("drs", "fullyAutomated"), "DRS migration threshold": 3,
            "VM automation overrides": True, "Scalable shares": "scaleCpuAndMemoryShares" if c["name"].startswith("RUH-PROD") else "disabled",
            "Predictive DRS": False, "DPM enabled": False, "DPM automation": "manual", "EVC mode": c.get("evc", ""), "vSAN enabled": vsan,
            "Rules": 2 if c["name"].startswith("RUH-PROD-01") else 0, "VM/host groups": 2 if c["name"].startswith("RUH-PROD-01") else 0,
            "HA VM overrides": 0, "DRS VM overrides": 0, "Image managed (vLCM)": c["name"].startswith(("RUH-MGMT", "RUH-PROD")),
            "VI SDK UUID": tail["VI SDK UUID"], **tail})
        if c["name"].startswith("RUH-PROD-01"):
            hs = [h["name"] for h in c["host_objs"]]
            b.add("vClusterRule", {"Cluster": name, "Rule": "separate-domain-controllers", "Type": "Separate VMs", "Members": "ruh-dc01, ruh-dc02",
                                   "Enabled": True, "Mandatory": False, "User created": True, "VI SDK UUID": tail["VI SDK UUID"], **tail})
            b.add("vClusterRule", {"Cluster": name, "Rule": "sql-on-rack-a", "Type": "Virtual machines to hosts", "Members": "sql-vms should run on rack-a-hosts",
                                   "Enabled": True, "Mandatory": False, "User created": True, "VI SDK UUID": tail["VI SDK UUID"], **tail})
            b.add("vClusterGroup", {"Cluster": name, "Group": "rack-a-hosts", "Type": "Host group", "Members count": len(hs) // 2,
                                    "Members": ", ".join(hs[: len(hs) // 2]), "VI SDK UUID": tail["VI SDK UUID"], **tail})
            b.add("vClusterGroup", {"Cluster": name, "Group": "sql-vms", "Type": "VM group", "Members count": 4, "Members": "ruh-sql01, ruh-sql02, ruh-sql03, ruh-sql04",
                                    "VI SDK UUID": tail["VI SDK UUID"], **tail})
        if c["name"].startswith(("RUH-MGMT", "RUH-PROD")):
            ver, build = c["esx"]
            b.add("vClusterImage", {"Cluster": name, "ESX base image": f"{ver}.0.{build}", "Vendor add-on": f"{c['vendor'].split()[0].upper()[:4]}-ESXi {ver}-A01",
                                    "Components": "", "Firmware and drivers": "", "Solutions": "com.vmware.vsphere-ha, com.vmware.nsx" if vsan or "PROD" in c["name"] else "com.vmware.vsphere-ha",
                                    "Compliance": "NON_COMPLIANT" if c["name"].startswith("RUH-PROD-02") else "COMPLIANT", "Compliance checked": "2026-10-04T22:00:00Z",
                                    "VI SDK UUID": tail["VI SDK UUID"], **tail})
    for sw, d in dvs.items():
        b.add("vDSConfig", {"Switch": sw, "Datacenter": d["dc"], "Version": "8.0.3" if "RUH" in sw else "7.0.3", "MTU": 1500 if sw == "DSwitch-RUH-VDI" else 9000,
                            "Uplinks": "uplink1, uplink2", "Hosts": len(d["hosts"]), "Network I/O control": True, "NIOC version": "version3",
                            "Multicast filtering": "legacyFiltering", "Discovery protocol": "lldp both" if "RUH" in sw else "cdp listen", "LACP API": "multipleLag",
                            "LACP groups": "lag1 (2 uplinks, active, srcDestIpTcpUdpPortVlan)" if sw == "DSwitch-RUH-DB" else "",
                            "VLAN and MTU health check": sw != "DSwitch-JED", "Teaming health check": False, "Network offloading": "", "Contact": "",
                            "VI SDK UUID": tail["VI SDK UUID"], **tail})
        for k, lvl, sh in (("management", "normal", 50), ("vmotion", "normal", 50), ("vsan", "high", 100), ("virtualMachine", "high", 100), ("nfs", "normal", 50)):
            b.add("vDSTraffic", {"Switch": sw, "Traffic type": k, "Shares level": lvl, "Shares": sh, "Reservation (Mbit/s)": 0, "Limit (Mbit/s)": "",
                                 "VI SDK UUID": tail["VI SDK UUID"], **tail})
    for i, h in enumerate(hosts):
        c = h["c"]
        site = "ruh" if "Riyadh" in h["dc"] else "jed"
        cl = h["cluster"] or ""
        ssh = cl.startswith("JED-DMZ-01") and i % 2 == 0
        cert_days = 12 if cl.startswith("RUH-VDI-01") and h is c["host_objs"][0] else 300 + (i * 23) % 400
        b.add("vHostConfig", {
            "Host": h["name"], "Cluster": cl, "Version": f"VMware ESXi {h['ver']} build-{h['build']}",
            "NTP servers": "ntp1.corp.example" if cl.startswith("JED-DMZ-01") else "ntp1.corp.example, ntp2.corp.example",
            "NTP service": "running (on)" if h.get("ntpd", True) else "stopped (off)", "PTP service": "stopped (off)", "Time zone": "UTC",
            "DNS servers": "10.20.0.53, 10.20.0.54" if site == "ruh" else "10.40.0.53", "Search domains": "corp.example", "Domain": "corp.example",
            "Host name": h["name"].split(".")[0], "DNS from DHCP": bool(c.get("dhcp")),
            "Syslog servers": "" if cl.startswith("JED-EDGE-01") else "udp://ops-logs01.corp.example:514", "Log directory": "[] /scratch/log",
            "Scratch configured": "", "Scratch current": "/scratch", "SSH": "running (on)" if ssh else "stopped (off)", "ESXi Shell": "stopped (off)",
            "SNMP": "stopped (off)", "Shell idle timeout (s)": "900", "Shell timeout (s)": "3600", "DCUI timeout (s)": "600", "Suppress shell warning": "0",
            "Lockdown mode": "lockdownNormal" if cl.startswith("RUH-MGMT") else "lockdownDisabled", "Account lock failures": "5", "Account unlock time (s)": "900",
            "Password quality": "retry=3 min=disabled,disabled,disabled,7,7", "Managed object browser": "false", "Block guest BPDU": "1",
            "Page sharing salting": "2", "Power policy": "static" if cl.startswith("RUH-DB") else "dynamic", "TPM supported": h["ver"] >= "8",
            "TPM version": "2.0" if h["ver"] >= "8" else "", "Encryption state": "safe" if h["ver"] >= "7" else "",
            "Subject": f"CN={h['name']}", "Issuer": "CN=CA, DC=vsphere, DC=local", "Valid from": NOW - timedelta(days=700),
            "Valid to": NOW + timedelta(days=cert_days), "Days to expiry": cert_days, "Expiry state": "Expiring" if cert_days <= 30 else "Valid",
            "Certificate status": "good", "vSAN fault domain": "", "VI SDK UUID": tail["VI SDK UUID"], **tail})
        std = c["net"] == "std"
        services = [("vmk0", "Management Network" if std else "dvpg-mgmt", "defaultTcpipStack", "Management", 1500)]
        if not c.get("standalone"):
            services.append(("vmk1", "vMotion" if std else "dvpg-vmotion", "vmotion", "vMotion", 9000 if not std else 1500))
        if c.get("vsan"):
            services.append(("vmk2", "dvpg-vsan", "defaultTcpipStack", "vSAN", 9000))
        for dev, pg, stack, svc, mtu in services:
            b.add("vVmkService", {"Host": h["name"], "Cluster": cl, "Device": dev, "Port group": pg, "TCP/IP stack": stack, "Services": svc, "MTU": mtu,
                                  "VI SDK UUID": tail["VI SDK UUID"], **tail})
        for n in range(c["nic"][2]):
            b.add("vNicNeighbor", {"Host": h["name"], "Cluster": cl, "Physical NIC": f"vmnic{n}", "Protocol": "LLDP",
                                   "Switch": f"{site}-tor-{'a' if n % 2 == 0 else 'b'}.corp.example", "Switch port": f"Ethernet1/{i % 48 + 1}",
                                   "Port description": f"{h['name'].split('.')[0]} vmnic{n}", "Switch address": f"10.{20 if site == 'ruh' else 40}.0.{2 + n % 2}",
                                   "Platform": "Cisco Nexus 93180YC-FX", "VLAN": 10, "MTU": 9216, "VI SDK UUID": tail["VI SDK UUID"], **tail})
    for c in live:
        if c.get("vsan"):
            b.add("vSanCluster", {"Cluster": c["cname"], "Architecture": "ESA", "Deduplication": False, "Compression": True, "Data-at-rest encryption": False,
                                  "Key provider": "", "Data-in-transit encryption": False, "Auto-claim disks": False, "File service": False, "iSCSI target": False,
                                  "Guest TRIM/UNMAP": True, "Stretched or two-node": False, "Witness host": "", "Preferred fault domain": "", "Fault domains": "",
                                  "Health": "green", "Health issues": "", "VI SDK UUID": tail["VI SDK UUID"], **tail})
    for pol, rules, dflt in (("vSAN Default Storage Policy", "VSAN: VSAN.hostFailuresToTolerate=1; VSAN.replicaPreference=RAID-5/6 (Erasure Coding) - Capacity", True),
                             ("ruh-gold", "VSAN: VSAN.hostFailuresToTolerate=1; VSAN.replicaPreference=RAID-1 (Mirroring) - Performance", False),
                             ("VM Encryption Policy", "IOFILTERS: vmwarevmcrypt@encryption.AllowCleartextFilters=False", False),
                             ("Management Storage Policy - Regular", "VSAN: VSAN.hostFailuresToTolerate=1", False)):
        b.add("vStoragePolicy", {"Policy": pol, "Category": "REQUIREMENT", "Rules": rules, "Default": dflt, "System created": "VsanDefaultProfile" if dflt else "",
                                 "Description": "", "ID": str(uuid.UUID(int=r.getrandbits(128))), "VI SDK UUID": tail["VI SDK UUID"], **tail})
    b.add("vCenterConfig", {"Version": "9.0.1.0", "Build": "24957454", "Appliance type": "vCenter Server with an embedded Platform Services Controller",
                            "Host name": vcenter, "DNS servers": "10.20.0.53, 10.20.0.54", "DNS mode": "is_static", "Search domains": "corp.example",
                            "NTP servers": "ntp1.corp.example, ntp2.corp.example", "Time synchronization": "NTP", "Time zone": "UTC",
                            "Syslog forwarding": "ops-logs01.corp.example:514 UDP", "Backup location": "sftp://backup01.corp.example/vcenter",
                            "Backup schedule": "MONDAY, THURSDAY 23:00", "Backups kept": 7, "Backup schedule enabled": True, "Health": "green", "SSH enabled": False,
                            "FIPS mode": False, "Topology nodes": 1, "Subject": f"CN={vcenter}", "Issuer": "CN=CA, DC=vsphere, DC=local",
                            "Valid from": NOW - timedelta(days=400), "Valid to": NOW + timedelta(days=330), "Days to expiry": 330, "Expiry state": "Valid",
                            "VI SDK UUID": tail["VI SDK UUID"], **tail})
    b.add("vCenterNode", {"Node": vcenter, "Type": "VCSA_EMBEDDED", "Domain": "vsphere.local", "Replication partners": "", "Client affinity": "",
                          "VI SDK UUID": tail["VI SDK UUID"], **tail})
    for role, name, rid, system, n in (("Administrator", "Admin", -1, True, 640), ("Read-only", "ReadOnly", -2, True, 3), ("No access", "NoAccess", -5, True, 0),
                                       ("VCF Operations", "vcf-ops-read", 1001, False, 42), ("Backup operator", "backup-ops", 1002, False, 58)):
        b.add("vRole", {"Role": role, "Name": name, "Role ID": rid, "System role": system, "Privileges": n, "Summary": "", "Privileges (first 40)": "",
                        "VI SDK UUID": tail["VI SDK UUID"], **tail})
    for obj, typ, who, grp, role in (("Datacenters", "Folder", "VSPHERE.LOCAL\\Administrators", True, "Administrator"),
                                     ("Datacenters", "Folder", "CORP\\vcf-admins", True, "Administrator"),
                                     ("Datacenters", "Folder", "CORP\\svc-veat", False, "Read-only"),
                                     ("DC-Riyadh", "Datacenter", "CORP\\backup-svc", False, "Backup operator"),
                                     ("Datacenters", "Folder", "VSPHERE.LOCAL\\svc-vcf-ops", False, "VCF Operations")):
        b.add("vPermission", {"Object": obj, "Object type": typ, "Principal": who, "Group": grp, "Role": role, "Propagate": True,
                              "VI SDK UUID": tail["VI SDK UUID"], **tail})
    b.add("vDNS", {"Name": vcenter, "Kind": "vCenter", "Address": "10.20.10.20", "Forward lookup": "10.20.10.20", "Forward matches": True,
                   "Reverse lookup": vcenter, "Reverse matches": True, "VI SDK UUID": tail["VI SDK UUID"], **tail})
    for i, h in enumerate(hosts):
        site_net = 20 if "Riyadh" in h["dc"] else 40
        ip = f"10.{site_net}.10.{i + 11}"
        bad = (h["cluster"] or "").startswith("JED-EDGE-01") and i % 3 == 0
        b.add("vDNS", {"Name": h["name"], "Kind": "ESX host", "Address": ip, "Forward lookup": ip, "Forward matches": True,
                       "Reverse lookup": "" if bad else h["name"], "Reverse matches": not bad, "VI SDK UUID": tail["VI SDK UUID"], **tail})


def wchoice(rng, items):
    return rng.choices(items, weights=[i[-2] for i in items], k=1)[0]


def build(path: str, n_vms: int, seed: int, vcenter: str, prefix: str = "", collector: bool = False,
          vpc: bool = False, vcd: str | None = None, vcfops: str | None = None) -> dict:
    """Write a synthetic export. ``collector``: as VEAT Collector writes it (its vMetaData plus the Supervisor and
    VPC sheets); ``vpc`` (implies ``collector``): a vCenter 9.0 whose Supervisor uses NSX VPC networking.
    ``vcd``: also write, to that path, the VEAT Collector Cloud Director workbook of the tenants on RUH-PROD-02.
    ``vcfops``: also write, to that path, the VEAT Collector VCF Operations workbook of a VCF 9 fleet whose first
    instance has this vCenter as its management domain."""
    collector = collector or vpc
    rng = random.Random(seed)
    # Larger estates are modelled as additional copies of each cluster, never as oversized clusters.
    CLUSTERS = []
    for k in range(max(1, round(n_vms / 1500))):
        for tpl in CLUSTER_TEMPLATES:
            if k and tpl.get("standalone"):
                continue
            c = copy.deepcopy(tpl)
            if k:
                c["name"] = f"{tpl['name']}-{k + 1:02d}"
            CLUSTERS.append(c)
    vc_uuid = str(uuid.UUID(int=rng.getrandbits(128)))
    tail = {"VI SDK Server": vcenter, "VI SDK UUID": vc_uuid}
    TAIL = ["VI SDK Server", "VI SDK UUID"]
    VMH = ["VM", "Powerstate", "Template", "SRM Placeholder"]
    VMT = ["Annotation", "Owner", "Datacenter", "Cluster", "Host", "Folder", "OS according to the configuration file",
           "OS according to the VMware Tools", "VM ID", "VM UUID"] + TAIL
    b = Book(path)

    b.sheet("vInfo", VMH + [
        "Config status", "DNS Name", "Connection state", "Guest state", "Heartbeat", "Consolidation Needed", "PowerOn",
        "Suspended To Memory", "Suspend time", "Creation date", "Change Version", "CPUs", "Overall Cpu Readiness",
        "Memory", "Active Memory", "NICs", "Disks", "Total disk capacity MiB", "Fixed Passthru HotPlug",
        "min Required EVC Mode Key", "Latency Sensitivity", "Op Notification Timeout", "EnableUUID", "CBT",
        "Primary IP Address", "Network #1", "Network #2", "Network #3", "Network #4", "Num Monitors", "Video Ram KiB",
        "Resource pool", "Folder ID", "Folder", "vApp", "DAS protection", "FT State", "FT Role", "FT Latency",
        "FT Bandwidth", "FT Sec. Latency", "Provisioned MiB", "In Use MiB", "Unshared MiB", "HA Restart Priority",
        "HA Isolation Response", "HA VM Monitoring", "Cluster rule(s)", "Cluster rule name(s)", "Boot Required",
        "Boot delay", "Boot retry delay", "Boot retry enabled", "Boot BIOS setup", "Reboot PowerOff",
        "EFI Secure boot", "Firmware", "HW version", "HW upgrade status", "HW upgrade policy", "HW target", "Path",
        "Log directory", "Snapshot directory", "Suspend directory", "Annotation", "Owner", "Datacenter", "Cluster",
        "Host", "OS according to the configuration file", "OS according to the VMware Tools", "VM ID", "SMBIOS UUID",
        "VM UUID", "VI SDK Server type", "VI SDK API Version"] + TAIL)
    b.sheet("vCPU", VMH + ["CPUs", "Sockets", "Cores p/s", "Max", "Overall", "Level", "Shares", "Reservation",
                           "Entitlement", "DRS Entitlement", "Limit", "Hot Add", "Hot Remove", "Numa Hotadd Exposed"] + VMT)
    b.sheet("vMemory", VMH + ["Size MiB", "Memory Reservation Locked To Max", "Overhead", "Max", "Consumed",
                              "Consumed Overhead", "Private", "Shared", "Swapped", "Ballooned", "Active", "Entitlement",
                              "DRS Entitlement", "Level", "Shares", "Reservation", "Limit", "Hot Add"] + VMT)
    b.sheet("vDisk", VMH + ["Disk", "Disk Key", "Disk UUID", "Disk Path", "Capacity MiB", "Raw", "Disk Mode",
                            "Sharing mode", "Thin", "Eagerly Scrub", "Split", "Write Through", "Level", "Shares",
                            "Reservation", "Limit", "Controller", "Label", "SCSI Unit #", "Unit #", "Shared Bus", "Path",
                            "Raw LUN ID", "Raw Comp. Mode", "Internal Sort Column"] + VMT)
    b.sheet("vPartition", VMH + ["Disk Key", "Disk", "Capacity MiB", "Consumed MiB", "Free MiB", "Free %",
                                 "Internal Sort Column"] + VMT)
    b.sheet("vNetwork", VMH + ["NIC label", "Adapter", "Network", "Switch", "Connected", "Starts Connected",
                               "Mac Address", "Type", "IPv4 Address", "IPv6 Address", "Direct Path IO",
                               "Internal Sort Column"] + VMT)
    b.sheet("vCD", VMH + ["Device Node", "Connected", "Starts Connected", "Device Type"] + VMT)
    b.sheet("vUSB", VMH + ["Device Node", "Device Type", "Connected", "Family", "Speed", "EHCI enabled",
                           "Auto connect", "Bus number", "Unit number"] + VMT)
    b.sheet("vSnapshot", ["VM", "Powerstate", "Name", "Description", "Date / time", "Filename", "Size MiB (vmsn)",
                          "Size MiB (total)", "Quiesced", "State"] + VMT)
    b.sheet("vTools", VMH + ["VM Version", "Tools", "Tools Version", "Required Version", "Upgradeable",
                             "Upgrade Policy", "Sync time", "App status", "Heartbeat status", "Kernel Crash state",
                             "Operation Ready", "State change support", "Interactive Guest"] + VMT)
    b.sheet("vSource", ["Name", "OS type", "API type", "API version", "Version", "Patch level", "Build", "Fullname",
                        "Product name", "Product version", "Product line", "Vendor"] + TAIL)
    b.sheet("vRP", ["Resource Pool name", "Resource Pool path", "Status", "# VMs total", "# VMs", "# vCPUs",
                    "CPU limit", "CPU overheadLimit", "CPU reservation", "CPU level", "CPU shares",
                    "CPU expandableReservation", "CPU maxUsage", "CPU overallUsage", "Mem limit", "Mem reservation",
                    "Mem level", "Mem shares", "Mem expandableReservation", "Object ID"] + TAIL)
    b.sheet("vCluster", ["Name", "Config status", "OverallStatus", "NumHosts", "numEffectiveHosts", "TotalCpu",
                         "NumCpuCores", "NumCpuThreads", "Effective Cpu", "TotalMemory", "Effective Memory",
                         "Num VMotions", "HA enabled", "Failover Level", "AdmissionControlEnabled", "Host monitoring",
                         "HB Datastore Candidate Policy", "Isolation Response", "Restart Priority", "Cluster Settings",
                         "Max Failures", "Max Failure Window", "Failure Interval", "Min Up Time", "VM Monitoring",
                         "DRS enabled", "DRS default VM behavior", "DRS vmotion rate", "DPM enabled",
                         "DPM default behavior", "DPM Host Power Action Rate", "Object ID"] + TAIL)
    b.sheet("vHost", ["Host", "Datacenter", "Cluster", "Config status", "Compliance Check State",
                      "in Maintenance Mode", "in Quarantine Mode", "vSAN Fault Domain Name", "CPU Model", "Speed",
                      "HT Available", "HT Active", "# CPU", "Cores per CPU", "# Cores", "CPU usage %", "# Memory",
                      "Memory Tiering Type"] + (TIER_COLS if collector else []) + ["Memory usage %", "Console", "# NICs", "# HBAs", "# VMs total", "# VMs",
                      "VMs per Core", "# vCPUs", "vCPUs per Core", "vRAM", "VM Used memory", "VM Memory Swapped",
                      "VM Memory Ballooned", "VMotion support", "Storage VMotion support", "Current EVC", "Max EVC",
                      "Assigned License(s)", "ATS Heartbeat", "ATS Locking", "Current CPU power man. policy",
                      "Supported CPU power man.", "Host Power Policy", "ESX Version", "Boot time", "DNS Servers",
                      "DHCP", "Domain", "Domain List", "DNS Search Order", "NTP Server(s)", "NTPD running",
                      "Time Zone", "Time Zone Name", "GMT Offset", "Vendor", "Model", "Serial number", "Service tag",
                      "OEM specific string", "BIOS Vendor", "BIOS Version", "BIOS Date", "Certificate Issuer",
                      "Certificate Start Date", "Certificate Expiry Date", "Certificate Status",
                      "Certificate Subject", "Object ID", "UUID"] + TAIL)
    b.sheet("vHBA", ["Host", "Datacenter", "Cluster", "Device", "Type", "Status", "Bus", "Pci", "Driver", "Model",
                     "WWN"] + TAIL)
    # VEAT Collector 1.6+ adds the physical adapter (model, vendor, PCI IDs) after WakeOn.
    b.sheet("vNIC", ["Host", "Datacenter", "Cluster", "Network Device", "Driver", "Speed", "Duplex", "MAC", "Switch", "Uplink port",
                     "PCI", "WakeOn"] + (NIC_COLS if collector else []) + TAIL)
    b.sheet("vSwitch", ["Host", "Datacenter", "Cluster", "Switch", "# Ports", "Free Ports", "Promiscuous Mode",
                        "Mac Changes", "Forged Transmits", "Traffic Shaping", "Width", "Peak", "Burst", "Policy",
                        "Reverse Policy", "Notify Switch", "Rolling Order", "Offload", "TSO", "Zero Copy Xmit", "MTU"] + TAIL)
    b.sheet("vPort", ["Host", "Datacenter", "Cluster", "Port Group", "Switch", "VLAN", "Promiscuous Mode",
                      "Mac Changes", "Forged Transmits", "Traffic Shaping", "Width", "Peak", "Burst", "Policy",
                      "Reverse Policy", "Notify Switch", "Rolling Order", "Offload", "TSO", "Zero Copy Xmit"] + TAIL)
    b.sheet("dvSwitch", ["Switch", "Datacenter", "Name", "Vendor", "Version", "Description", "Created",
                         "Host members", "Max Ports", "# Ports", "# VMs", "In Traffic Shaping", "Out Traffic Shaping",
                         "CDP Type", "CDP Operation", "LACP Name", "LACP Mode", "LACP Load Balance Alg.", "Max MTU",
                         "Contact", "Admin Name", "Object ID"] + TAIL)
    b.sheet("dvPort", ["Port", "Switch", "Type", "# Ports", "VLAN", "Speed", "Full Duplex", "Blocked",
                       "Allow Promiscuous", "Mac Changes", "Active Uplink", "Standby Uplink", "Policy",
                       "Forged Transmits", "In Traffic Shaping", "Out Traffic Shaping", "Object ID"] + TAIL)
    b.sheet("vSC_VMK", ["Host", "Datacenter", "Cluster", "Port Group", "Device", "Mac Address", "DHCP", "IP Address",
                        "IP 6 Address", "Subnet mask", "Gateway", "IP 6 Gateway", "MTU"] + TAIL)
    b.sheet("vDatastore", ["Name", "Config status", "Address", "Accessible", "Type", "# VMs total", "# VMs",
                           "Capacity MiB", "Provisioned MiB", "In Use MiB", "Free MiB", "Free %", "SIOC enabled",
                           "SIOC Threshold", "# Hosts", "Hosts", "Cluster name", "Cluster capacity MiB",
                           "Cluster free space MiB", "Block size", "Max Blocks", "# Extents", "Major Version",
                           "Version", "VMFS Upgradeable", "MHA", "URL", "Object ID"] + TAIL)
    b.sheet("vMultiPath", ["Host", "Cluster", "Datacenter", "Datastore", "Disk", "Display name", "Policy",
                           "Oper. State", "Path 1", "Path 1 state", "Path 2", "Path 2 state", "Path 3",
                           "Path 3 state", "Path 4", "Path 4 state", "vStorage", "Queue depth", "Vendor", "Model",
                           "Revision", "Level", "UUID", "Object ID"] + TAIL)
    b.sheet("vLicense", ["Name", "Key", "Labels", "Cost Unit", "Total", "Used", "Expiration Date", "Features"] + TAIL)
    b.sheet("vHealth", ["Name", "Message", "Message type"] + TAIL)
    if collector:
        b.sheet("vHostDisk", HOST_DISK_COLS + TAIL)
        b.sheet("vHostGPU", HOST_GPU_COLS + TAIL)
        b.sheet("vVMGPU", VMH + VM_GPU_COLS + VMT)
        for sheet, headers in WCP_SHEETS:
            b.sheet(sheet, headers + TAIL)
        b.sheet("vMetaData", ["VEAT-Collector major version", "VEAT-Collector version", "xlsx creation datetime", "Server"])
    else:
        b.sheet("vMetaData", ["RVTools major version", "RVTools version", "xlsx version", "Server", "ExecutionTime"])

    vc_ver, vc_patch, vc_build = ("9.0.1", "00000", "24957454") if vpc else ("8.0.3", "00600", "24853646")
    b.add("vSource", {"Name": "VMware vCenter Server", "OS type": "linux-x64", "API type": "VirtualCenter",
                      "API version": f"{vc_ver}.0", "Version": vc_ver, "Patch level": vc_patch, "Build": vc_build,
                      "Fullname": f"VMware vCenter Server {vc_ver} build-{vc_build}", "Product name": "VMware VirtualCenter Server",
                      "Product version": vc_ver[:3], "Product line": "vpx", "Vendor": "VMware, Inc.", **tail})
    if collector:
        b.add("vMetaData", {"VEAT-Collector major version": "1.11", "VEAT-Collector version": "1.11.0",
                            "xlsx creation datetime": NOW, "Server": vcenter})
    else:
        b.add("vMetaData", {"RVTools major version": "4.7", "RVTools version": "4.7.1.4", "xlsx version": "2.0",
                            "Server": vcenter, "ExecutionTime": NOW.strftime("%Y/%m/%d %H:%M:%S")})
    for name, total, used, exp in [("VMware vSphere 8 Enterprise Plus", "96", "92", "Never"),
                                   ("VMware vCenter Server 8 Standard", "1", "1", "Never"),
                                   ("Evaluation Mode", "0", "2", "2026/11/01 00:00:00")]:
        b.add("vLicense", {"Name": name, "Key": "XXXXX-XXXXX-XXXXX-XXXXX-" + "".join(rng.choices("0123456789ABCDEFGHJK", k=5)),
                           "Cost Unit": "cpuPackage", "Total": total, "Used": used, "Expiration Date": exp, **tail})

    hosts: list[dict] = []
    datastores: list[dict] = []
    ds_by_cluster: dict[str, list[dict]] = {}
    oid = iter(range(1000, 10_000_000))
    mac = lambda: "00:50:56:" + ":".join(f"{rng.randrange(256):02x}" for _ in range(3))  # noqa: E731

    def new_ds(name, typ, cap_gib, hosts_n, cluster, used_frac, vmfs=6, accessible=True):
        d = dict(name=name, type=typ, cap=cap_gib * 1024.0, used_target=used_frac, n_hosts=hosts_n, cluster=cluster,
                 vmfs=vmfs, accessible=accessible, in_use=0.0, prov=0.0, vms=0, id=f"datastore-{next(oid)}", hosts=[])
        datastores.append(d)
        return d

    dvs: dict[str, dict] = {}
    # ---- hosts ---------------------------------------------------------------------------------
    for ci, c in enumerate(CLUSTERS):
        cname = (prefix + c["name"]) if c["name"] else ""
        c["cname"] = cname
        short = (cname or "lab").lower().replace("-", "")
        site = "ruh" if "Riyadh" in c["dc"] else "jed"
        shared: list[dict] = []
        if c.get("vsan"):
            shared.append(new_ds(f"vsanDatastore-{cname}", "vsan", c["hosts"] * 14000, c["hosts"], cname, 0.46))
        elif c.get("nfs"):
            shared += [new_ds(f"nfs-{short}-{i:02d}", "NFS", 8192, c["hosts"], cname, f) for i, f in enumerate((0.55, 0.71), 1)]
        elif not c.get("local_only"):
            n_lun = max(3, c["hosts"] // 2 + 2)
            for i in range(1, n_lun + 1):
                frac = rng.choice([0.45, 0.58, 0.66, 0.74, 0.83, 0.88, 0.93, 0.965])
                shared.append(new_ds(f"{short}-vmfs-{i:02d}", "VMFS", rng.choice([4096, 8192, 16384]), c["hosts"],
                                     cname, frac, vmfs=c.get("vmfs", 6)))
            if c["name"].startswith("RUH-PROD-01"):
                shared.append(new_ds(f"{short}-vvol-01", "VVOL", 20480, c["hosts"], cname, 0.52))
                shared.append(new_ds(f"{short}-vmfs-decom", "VMFS", 2048, c["hosts"], cname, 0.05, accessible=False))
        ds_by_cluster[cname or "(standalone)"] = shared
        chosts = []
        for hi in range(1, c["hosts"] + 1):
            hname = f"{site}-esx-{short[3:] or 'lab'}{hi:02d}.corp.example"
            ver, build = c["esx"]
            if c.get("mixed_build") and hi == c["hosts"]:
                build = c["mixed_build"]
            lo, hi_u = c["util"]
            h = dict(c=c, cpu=c["cpu"], name=hname, cluster=cname, dc=c["dc"], ver=ver, build=build, cores=c["sockets"] * c["cores"],
                     ram_mib=c["ram"] * 1024, cpu_pct=round(rng.uniform(lo, hi_u) * 100, 0),
                     mem_pct=round(rng.uniform(lo + 0.08, min(0.97, hi_u + 0.08)) * 100, 0), vms=[], id=f"host-{next(oid)}",
                     maint=False, ht=True, ntpd=True,
                     boot=NOW - timedelta(days=rng.randint(12, 240), hours=rng.randint(0, 23)))
            if c.get("local_only") or c["name"].startswith(("JED-PROD-01", "RUH-VDI-01")):
                h["local"] = new_ds(f"datastore1 ({ci}{hi})" if hi > 1 else f"datastore1-{short}", "VMFS", 550, 1, cname,
                                    0.35, vmfs=c.get("vmfs", 6))
                h["local"]["hosts"] = [hname]
            chosts.append(h)
            hosts.append(h)
        for d in shared:
            d["hosts"] = [h["name"] for h in chosts]
        c["host_objs"] = chosts
        if c["net"].startswith("vds:"):
            sw = c["net"][4:]
            dvs.setdefault(sw, dict(dc=c["dc"], hosts=[], vms=0, clusters=[]))
            dvs[sw]["hosts"] += [h["name"] for h in chosts]
            dvs[sw]["clusters"].append(c)

    # planted host defects
    for c in CLUSTERS:
        if c["name"].startswith("RUH-PROD-02"):
            c["host_objs"][2]["cpu"] = "Intel(R) Xeon(R) Gold 6230 CPU @ 2.10GHz"
        if c["name"].startswith("RUH-DB-01"):
            for h in c["host_objs"][:2]:
                h["residual_vss"] = True
    for c in CLUSTERS:
        plan = next((v for k, v in GPU_PLAN.items() if c["name"] == k), None)
        if plan:
            for h in c["host_objs"][:plan[8]]:
                h["gpu"] = plan
    hosts[3]["maint"] = True
    hosts[14]["ntpd"] = False
    hosts[21]["ht"] = False
    hosts[9]["boot"] = NOW - timedelta(days=612)
    hosts[27]["boot"] = NOW - timedelta(days=431)

    # ---- VMs -----------------------------------------------------------------------------------
    weights = [c["weight"] for c in CLUSTERS]
    sizes = [(1, 2), (2, 4), (2, 8), (4, 8), (4, 16), (8, 16), (8, 32), (8, 64), (16, 64), (16, 128), (32, 256), (48, 512)]
    size_w = [12, 24, 18, 16, 12, 6, 5, 2, 2, 1, 0.5, 0.1]
    names_used: set[str] = set()
    stats = dict(vms=0, disks=0, nets=0)
    last_uuid = ""
    rp_stats: dict[str, list[int]] = {}
    appliances = list(APPLIANCES)
    dns_override = None

    # A second random stream for everything added in 1.2 (VCD tenants), so the main stream - and with it
    # every VM, host and defect of earlier releases - stays exactly as it was for a given seed.
    vrng = random.Random(seed * 1_000_003 + 17)
    vuid = lambda: str(uuid.UUID(int=vrng.getrandbits(128)))  # noqa: E731
    vcd_orgs = []
    for org, code, vdcs, weight, space in VCD_ORGS:
        o = dict(org=org, code=code, uuid=vuid(), weight=weight, space=space, vdcs=[], seq={})
        for suffix, model in vdcs:
            o["vdcs"].append(dict(name=f"{code}-{suffix}-OVDC", uuid=vuid(), model=model,
                                  vapps=[(a, vuid()) for a in vrng.sample(sorted(VCD_VAPPS), 3)],
                                  segs={n: f"{code.lower()}-{n}-net-{vuid()[:8]}" for n in VCD_NETS}))
        vcd_orgs.append(o)
    pvdc_uuid: dict[str, str] = {}
    vcd_rp: dict[str, str] = {}
    vcd_ip: dict[tuple, int] = {}
    vcd_vms: list[dict] = []        # tenant VMs as Cloud Director sees them (for --vcd); consumes no random numbers

    # VM addresses: unique per site and VLAN (a /24 per VLAN, spilling into 10.<site+1>... on large estates)
    ip_next: dict[tuple, int] = {}

    def alloc(sn: int, vlan: int) -> str:
        i = ip_next.get((sn, vlan), 0)
        ip_next[(sn, vlan)] = i + 1
        return f"10.{sn + i // 240}.{vlan % 250}.{10 + i % 240}"

    for vi in range(n_vms):
        c = rng.choices(CLUSTERS, weights=weights, k=1)[0]
        host = rng.choice(c["host_objs"])
        profile = c.get("profile", "")
        esx_major = c["esx"][0][:3]
        os_cfg, _, fam = wchoice(rng, VDI_OSES if profile == "vdi" else OSES)
        env = rng.choice(ENVS)
        if profile == "vdi":
            name = f"vdi-w{rng.choice('01')}{vi:05d}"
            cpus, mem_gib = rng.choice([(2, 4), (2, 8), (4, 8)])
        else:
            cpus, mem_gib = rng.choices(sizes, weights=size_w, k=1)[0]
            if profile == "db":
                cpus, mem_gib = rng.choice([(8, 32), (8, 64), (16, 128), (16, 128), (32, 256)])
            site = "ruh" if "Riyadh" in c["dc"] else "jed"
            name = f"{site}-{env}-{rng.choice(APPS)}{'w' if fam == 'win' else 'l'}{rng.randint(1, 99):02d}"
            if profile == "mgmt":
                name = rng.choice(["ad", "dns", "ntp", "jump", "bkp", "pki", "syslog", "wsus", "smtp", "sftp", "dhcp"]) + f"{rng.randint(1, 20):02d}"
            while name in names_used:
                name += rng.choice("abcdefgh")
        appliance = appliances.pop(0) if profile == "mgmt" and appliances else None
        if appliance:
            name, os_cfg, cpus, mem_gib, _ = appliance
            fam = "lin"
            if name == "ruh-vcsa01":
                dns_override = vcenter          # this appliance is the exported vCenter itself
        names_used.add(name)
        r = rng.random()
        template = r < 0.012 and not appliance
        power = "poweredOff" if (template or r < 0.085) else ("suspended" if r < 0.089 else "poweredOn")
        if appliance:
            power = "poweredOn"
        on = power == "poweredOn"
        conn = "connected"
        cfg_status = "green"
        if rng.random() < 0.004:
            conn, power, on = rng.choice(["orphaned", "inaccessible", "invalid"]), "poweredOff", False
            cfg_status = "red"
        hw = rng.choices(HW_BY_ESX[esx_major], weights=[1 + i * i for i in range(len(HW_BY_ESX[esx_major]))], k=1)[0]
        if rng.random() < 0.004:
            hw = 4
        firmware = "efi" if (hw >= 13 and rng.random() < 0.55) else "bios"
        secure = firmware == "efi" and rng.random() < 0.6
        vm_id = f"vm-{next(oid)}"
        new_uuid = str(uuid.UUID(int=rng.getrandbits(128)))
        vm_uuid = last_uuid if (vi and rng.random() < 0.002) else new_uuid  # cloned without a new BIOS UUID
        last_uuid = vm_uuid
        annot = rng.choice(["", "", "", f"Owner: {rng.choice(['Core Banking', 'Digital', 'Infra', 'Risk', 'Treasury'])}\nTicket CHG{rng.randint(10000, 99999)}"])
        if appliance:
            annot = appliance[4]
        folder = f"/{c['dc']}/vm/{env.upper()}/{'Windows' if fam == 'win' else 'Linux'}"
        rp = f"/{c['dc']}/{c['cname'] or host['name']}/Resources" + (f"/{env.upper()}" if rng.random() < 0.3 else "")
        dns = dns_override or f"{name}.corp.example"
        dns_override = None
        tenant = None
        tenant_vapp = None
        if c["name"].startswith("RUH-PROD-02") and not appliance:
            # a VCD tenant VM: Org VDC resource pool under the PVDC's "System vDC", tenant folders, VCD naming
            o = vrng.choices(vcd_orgs, weights=[x["weight"] for x in vcd_orgs], k=1)[0]
            vdc = vrng.choice(o["vdcs"])
            vapp, vapp_uuid = vrng.choice(vdc["vapps"])
            role = VCD_VAPPS[vapp]
            nn = o["seq"][role] = o["seq"].get(role, 0) + 1
            base = f"{o['code'].lower()}-{role}{nn:02d}"
            old_style = o["code"] == "CEDAR" and vrng.random() < 0.4      # created before VCD 9.5
            suffix = "".join(vrng.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=4))
            name = f"{base} ({vuid()})" if old_style else f"{base}-{suffix}"
            dns = f"{base}.{o['org']}.cloud.example"
            pv = pvdc_uuid.setdefault(c["cname"], vuid())
            rp = f"/{c['dc']}/{c['cname']}/Resources/System vDC ({pv})/{vdc['name']} ({vdc['uuid']})"
            vcd_rp[rp] = vdc["model"]
            folder = f"/{c['dc']}/vm/VCD/{o['org']} ({o['uuid']})/{vdc['name']} ({vdc['uuid']})/{vapp} ({vapp_uuid})"
            tenant = (o, vdc, role)
            tenant_vapp = (vapp, vapp_uuid, base)

        # tools
        tr = rng.random()
        tools = "toolsOk" if tr < 0.72 else "toolsOld" if tr < 0.90 else "toolsNotInstalled" if tr < 0.95 else "toolsNotRunning"
        if not on:
            tools = "toolsNotRunning" if tools != "toolsNotInstalled" else tools
        os_tools = os_cfg if tools != "toolsNotInstalled" and rng.random() < 0.93 else ""
        if "Ubuntu" in os_cfg and os_tools:
            os_tools = rng.choice(["Ubuntu Linux (64-bit)"])

        # usage
        oversized = on and cpus >= 4 and rng.random() < 0.22
        hot = on and rng.random() < 0.03
        max_mhz = cpus * c["mhz"]
        cpu_use = 0 if not on else int(max_mhz * (rng.uniform(0.01, 0.045) if oversized else rng.uniform(0.92, 0.99) if hot else rng.betavariate(2, 6)))
        mem_mib = int(mem_gib * 1024)
        active = 0 if not on else int(mem_mib * (rng.uniform(0.02, 0.08) if oversized else rng.betavariate(2.2, 4)))
        ballooned = int(mem_mib * rng.uniform(0.03, 0.2)) if on and host["mem_pct"] > 88 and rng.random() < 0.25 else 0
        swapped = int(mem_mib * rng.uniform(0.01, 0.06)) if ballooned and rng.random() < 0.4 else 0
        consumed = 0 if not on else min(mem_mib, int(active + mem_mib * rng.uniform(0.2, 0.6)))
        cpu_limit = rng.choice([1000, 2000]) if rng.random() < 0.012 else -1
        mem_limit = mem_mib // 2 if rng.random() < 0.012 else -1
        cpu_res = cpus * 500 if rng.random() < 0.03 else 0
        mem_res = mem_mib if (profile == "db" and rng.random() < 0.5) or rng.random() < 0.02 else 0
        hot_add_cpu = rng.random() < 0.10
        hot_add_mem = rng.random() < 0.14
        sockets = cpus if rng.random() < 0.45 else rng.choice([s for s in (1, 2, 4) if cpus % s == 0])
        latency = "high" if rng.random() < 0.004 else "normal"
        ft = c["name"].startswith("RUH-PROD-01") and cpus <= 4 and rng.random() < 0.02
        consolidate = rng.random() < 0.006

        # disks
        pool = ds_by_cluster[c["cname"] or "(standalone)"] or []
        use_local = host.get("local") and (not pool or rng.random() < (0.06 if pool else 1))
        ds = host["local"] if use_local else rng.choices(pool, weights=[d["used_target"] * d["cap"] for d in pool], k=1)[0]
        if not ds["accessible"]:
            ds = pool[0]
        n_disks = 1 if profile == "vdi" else rng.choices([1, 2, 3, 4, 6, 9], weights=[30, 34, 16, 10, 6, 4], k=1)[0]
        if profile == "db":
            n_disks = rng.randint(4, 10)
        cluster_vm = profile == "db" and fam == "win" and rng.random() < 0.25
        prov = in_use = cap_total = 0.0
        disk_rows, part_rows = [], []
        for di in range(n_disks):
            cap = (rng.choice([60, 80, 100]) if di == 0 else rng.choice([20, 40, 50, 100, 100, 200, 500, 1024])) * 1024.0
            if profile == "vdi":
                cap = 80 * 1024.0
            thin = rng.random() < 0.72
            raw = cluster_vm and di >= n_disks - 2
            used_frac = rng.betavariate(2.2, 2.6)
            if rng.random() < 0.03:
                used_frac = rng.uniform(0.92, 0.995)
            used = cap * used_frac
            ctrl = "SCSI controller 0" if di < 3 or not cluster_vm else "SCSI controller 1"
            mode = "independent_persistent" if rng.random() < 0.006 else "persistent"
            disk_rows.append({
                "Disk": f"Hard disk {di + 1}", "Disk Key": 2000 + di, "Disk UUID": str(uuid.UUID(int=rng.getrandbits(128))),
                "Disk Path": "", "Capacity MiB": cap, "Raw": raw, "Disk Mode": mode,
                "Sharing mode": "sharingMultiWriter" if rng.random() < 0.002 else "sharingNone", "Thin": thin and not raw,
                "Eagerly Scrub": (not thin) and rng.random() < 0.4, "Split": False, "Write Through": False,
                "Level": "normal", "Shares": 1000, "Reservation": 0, "Limit": -1, "Controller": ctrl,
                "Label": f"Hard disk {di + 1}", "SCSI Unit #": di if di < 7 else di + 1, "Unit #": di,
                "Shared Bus": "physicalSharing" if raw else "noSharing",
                "Path": f"[{ds['name']}] {name}/{name}{'' if di == 0 else '_' + str(di)}.vmdk",
                "Raw LUN ID": f"naa.600601{rng.getrandbits(64):016x}" if raw else "",
                "Raw Comp. Mode": "physicalMode" if raw else "", "Internal Sort Column": f"{name}{di:03d}"})
            cap_total += cap
            if not raw:
                prov += cap
                in_use += used if thin else cap
            if on and tools in ("toolsOk", "toolsOld"):
                mount = (f"{chr(67 + di)}:\\" if fam == "win" else ("/" if di == 0 else f"/data{di}"))
                part_rows.append({"Disk Key": 2000 + di, "Disk": mount, "Capacity MiB": cap * 0.98,
                                  "Consumed MiB": used * 0.98, "Free MiB": (cap - used) * 0.98,
                                  "Free %": round((1 - used_frac) * 100), "Internal Sort Column": f"{name}{di:03d}"})
        prov += mem_mib if on else 0
        ds["in_use"] += in_use
        ds["prov"] += prov
        ds["vms"] += 1

        # networks
        n_nics = 1 if rng.random() < 0.82 else 2
        nets = []
        std = c["net"] == "std"
        switch = "vSwitch0" if std else c["net"][4:]
        for ni in range(n_nics):
            ar = rng.random()
            adapter = "Vmxnet3" if ar < 0.9 else "E1000e" if ar < 0.95 else "E1000" if ar < 0.985 else rng.choice(["Vlance", "Vmxnet2", "Flexible"])
            if hw >= 15 and adapter in ("Vlance", "Vmxnet2", "Flexible"):
                adapter = "E1000"
            vlan = rng.choice([110, 120, 130, 210, 220, 310, 400])
            pg = f"{'pg' if std else 'dvpg'}-{VLAN_ROLE[vlan]}-vlan{vlan}"
            ip = ""
            if on and os_tools:
                rng.randint(10, 250)            # keeps the random stream of earlier releases
                if tenant:
                    ip = None
                else:
                    sn = 20 if "Riyadh" in c["dc"] else 40
                    ip = alloc(sn, vlan)
                    k = ip_next[(sn, vlan)]
                    # planted addressing defects
                    if (sn, vlan, k) == (20, 120, 6):
                        ip = "10.20.120.12"                 # duplicate of the third address on VLAN 120
                    elif (sn, vlan, k) == (40, 110, 4):
                        ip = "10.40.110.11"                 # duplicate in Jeddah
                    elif (sn, vlan, k) == (20, 130, 8):
                        ip = alloc(20, 120)                 # VLAN 120's range used on VLAN 130
                    elif (sn, vlan, k) == (40, 210, 3):
                        ip = "169.254.17.42"                # DHCP never answered
            if tenant:
                o, vdc, role = tenant
                net = {"web": "web", "db": "db"}.get(role, "app") if ni == 0 else "app"
                if o["code"] == "NIMBUS" and vdc["name"].endswith("PROD-OVDC") and ni == 0 and vrng.random() < 0.3:
                    pg, vlan, sub = "dvpg-nimbus-ext-vlan650", 650, "10.20.65"    # imported VLAN-backed network
                else:
                    pg, vlan, sub = vdc["segs"][net], "", f"{o['space']}.{VCD_NETS[net]}"
                if ip is None:
                    n_ip = vcd_ip[(o["code"], sub)] = vcd_ip.get((o["code"], sub), 0) + 1
                    ip = f"{sub}.{9 + n_ip}"
            nets.append(dict(pg=pg, adapter=adapter, ip=ip, switch=switch, vlan=vlan))
            if not std:
                dvs[switch]["vms"] += 1
            c.setdefault("pgs", {})[pg] = vlan
        dc, cl = c["dc"], c["cname"]
        vmt = {"Annotation": annot, "Owner": "", "Datacenter": dc, "Cluster": cl, "Host": host["name"], "Folder": folder,
               "OS according to the configuration file": os_cfg, "OS according to the VMware Tools": os_tools,
               "VM ID": vm_id, "VM UUID": vm_uuid, **tail}
        vmh = {"VM": name, "Powerstate": power, "Template": template, "SRM Placeholder": False}
        if host.get("gpu") and not template and not appliance and not tenant:
            host.setdefault("gpu_vms", []).append((vmh, vmt, on))
        created = NOW - timedelta(days=rng.randint(20, 3200), minutes=rng.randint(0, 1440))
        b.add("vInfo", {
            **vmh, **vmt, "Config status": cfg_status, "DNS Name": dns if os_tools and on else "",
            "Connection state": conn, "Guest state": "running" if on and tools in ("toolsOk", "toolsOld") else "notRunning",
            "Heartbeat": "green" if on and tools in ("toolsOk", "toolsOld") else "gray", "Consolidation Needed": consolidate,
            "PowerOn": (NOW - timedelta(days=rng.randint(0, 200), minutes=rng.randint(0, 1440))) if on else "",
            "Suspended To Memory": False, "Creation date": created.strftime("%Y/%m/%d %H:%M:%S"), "Change Version": "",
            "CPUs": cpus, "Overall Cpu Readiness": round(rng.uniform(0, 4), 2) if on else 0, "Memory": mem_mib,
            "Active Memory": active, "NICs": n_nics, "Disks": n_disks, "Total disk capacity MiB": cap_total,
            "Fixed Passthru HotPlug": False, "min Required EVC Mode Key": c["evc"], "Latency Sensitivity": latency,
            "EnableUUID": fam == "win", "CBT": rng.random() < 0.7, "Primary IP Address": nets[0]["ip"],
            "Network #1": nets[0]["pg"], "Network #2": nets[1]["pg"] if n_nics > 1 else "", "Num Monitors": 1,
            "Video Ram KiB": 8192, "Resource pool": rp, "Folder ID": f"group-v{rng.randint(10, 999)}", "Folder": folder,
            "vApp": "", "DAS protection": bool(c.get("ha", True) and on), "FT State": "running" if ft else "notConfigured",
            "FT Role": 1 if ft else "", "Provisioned MiB": prov, "In Use MiB": in_use, "Unshared MiB": in_use,
            "HA Restart Priority": "medium", "HA Isolation Response": "none", "HA VM Monitoring": "vmMonitoringDisabled",
            "Cluster rule(s)": "", "Cluster rule name(s)": "", "Boot Required": False, "Boot delay": 0,
            "Boot retry delay": 10000, "Boot retry enabled": False, "Boot BIOS setup": False, "Reboot PowerOff": False,
            "EFI Secure boot": secure, "Firmware": firmware, "HW version": hw,
            "HW upgrade status": "none", "HW upgrade policy": "never", "HW target": "",
            "Path": f"[{ds['name']}] {name}/{name}.vmx", "Log directory": f"[{ds['name']}] {name}/",
            "Snapshot directory": f"[{ds['name']}] {name}/", "Suspend directory": f"[{ds['name']}] {name}/",
            "SMBIOS UUID": vm_uuid, "VI SDK Server type": "VMware vCenter Server 8.0.3 build-24853646",
            "VI SDK API Version": "8.0.3.0"})
        b.add("vCPU", {**vmh, **vmt, "CPUs": cpus, "Sockets": sockets, "Cores p/s": cpus // sockets, "Max": max_mhz,
                       "Overall": cpu_use, "Level": "normal", "Shares": cpus * 1000, "Reservation": cpu_res,
                       "Entitlement": cpu_use, "DRS Entitlement": cpu_use, "Limit": cpu_limit, "Hot Add": hot_add_cpu,
                       "Hot Remove": False, "Numa Hotadd Exposed": False})
        b.add("vMemory", {**vmh, **vmt, "Size MiB": mem_mib, "Memory Reservation Locked To Max": False,
                          "Overhead": 60 + mem_gib // 2, "Max": mem_mib, "Consumed": consumed, "Consumed Overhead": 40,
                          "Private": max(0, consumed - 200), "Shared": 200 if on else 0, "Swapped": swapped,
                          "Ballooned": ballooned, "Active": active, "Entitlement": consumed, "DRS Entitlement": consumed,
                          "Level": "normal", "Shares": mem_mib * 10, "Reservation": mem_res, "Limit": mem_limit,
                          "Hot Add": hot_add_mem})
        for d in disk_rows:
            b.add("vDisk", {**vmh, **vmt, **d})
        for p in part_rows:
            b.add("vPartition", {**vmh, **vmt, **p})
        for ni, n in enumerate(nets):
            b.add("vNetwork", {**vmh, **vmt, "NIC label": f"Network adapter {ni + 1}", "Adapter": n["adapter"],
                               "Network": n["pg"], "Switch": n["switch"], "Connected": on and rng.random() > 0.01,
                               "Starts Connected": True, "Mac Address": mac(), "Type": "assigned",
                               "IPv4 Address": n["ip"], "IPv6 Address": "", "Direct Path IO": False,
                               "Internal Sort Column": f"{name}{ni}"})
        cr = rng.random()
        b.add("vCD", {**vmh, **vmt, "Device Node": "IDE 1:0" if hw < 13 else "SATA 0:0", "Connected": cr < 0.035,
                      "Starts Connected": cr < 0.05,
                      "Device Type": (f"ISO [{ds['name']}] ISO/install.iso" if cr < 0.02 else "CD/DVD drive 0 (Host device)"
                                      if cr < 0.035 else "Remote device")})
        if rng.random() < 0.006:
            b.add("vUSB", {**vmh, **vmt, "Device Node": "USB 1", "Device Type": "SafeNet USB SuperPro/UltraPro",
                           "Connected": True, "Family": "other", "Speed": "full", "EHCI enabled": True,
                           "Auto connect": True, "Bus number": 0, "Unit number": 1})
        if rng.random() < 0.075 and not template:
            for si in range(rng.choice([1, 1, 1, 2, 3])):
                age = rng.choice([0, 1, 2, 5, 12, 30, 95, 240, 700])
                size = rng.choice([200, 1500, 9000, 42000, 130000, 480000]) * rng.uniform(0.4, 1.2)
                b.add("vSnapshot", {"VM": name, "Powerstate": power, **vmt,
                                    "Name": rng.choice(["pre-patch", "before upgrade", "VEEAM BACKUP TEMPORARY SNAPSHOT", "test", "do not delete", "pre-change CHG" + str(rng.randint(1000, 9999))]),
                                    "Description": "", "Date / time": NOW - timedelta(days=age + si, hours=rng.randint(0, 23)),
                                    "Filename": f"[{ds['name']}] {name}/{name}-Snapshot{si + 1}.vmsn",
                                    "Size MiB (vmsn)": mem_mib if rng.random() < 0.2 else 0.03,
                                    "Size MiB (total)": size, "Quiesced": rng.random() < 0.3, "State": power})
        b.add("vTools", {**vmh, **vmt, "VM Version": hw, "Tools": tools,
                         "Tools Version": "" if tools == "toolsNotInstalled" else rng.choice([12448, 12389, 12352, 12325, 11365, 10346]) if tools == "toolsOk" else rng.choice([10309, 10279, 9541, 9354]),
                         "Required Version": 12448, "Upgradeable": "Yes" if tools == "toolsOld" else "No",
                         "Upgrade Policy": "manual", "Sync time": rng.random() < 0.05, "App status": "", "Heartbeat status": "green" if on else "gray",
                         "Kernel Crash state": False, "Operation Ready": on, "State change support": True, "Interactive Guest": False})
        host["vms"].append(dict(on=on, cpus=cpus, mem=mem_mib, consumed=consumed, ballooned=ballooned, swapped=swapped))
        if tenant and not template:      # templates live in catalogs, not as Cloud Director VMs
            o, vdc, role = tenant
            vcd_vms.append(dict(name=name, base=tenant_vapp[2], vapp=tenant_vapp[0], vapp_uuid=tenant_vapp[1], o=o, vdc=vdc,
                                role=role, vm_id=vm_id, power=power, on=on, cpus=cpus, cps=cpus // sockets, mem=mem_mib,
                                disks=[d["Capacity MiB"] for d in disk_rows], thin=[d["Thin"] for d in disk_rows],
                                ds=ds["name"], host=host["name"], os=os_cfg, hw=hw, tools=tools, firmware=firmware,
                                nets=[(n["pg"], n["ip"], n["adapter"]) for n in nets], created=created, cluster=c["cname"]))
        st = rp_stats.setdefault(rp, [0, 0, 0])
        st[0] += 1
        st[1] += on
        st[2] += cpus if on else 0
        stats["vms"] += 1
        stats["disks"] += n_disks
        stats["nets"] += n_nics
        if rng.random() < 0.004:
            b.add("vHealth", {"Name": name, "Message": "VM has a CDROM device connected! This may cause problems with vMotion", "Message type": "CDROM", **tail})

    # ---- host level tabs -------------------------------------------------------------------------
    for h in hosts:
        c = h["c"]
        on_vms = [v for v in h["vms"] if v["on"]]
        vcpus = sum(v["cpus"] for v in on_vms)
        vram = sum(v["mem"] for v in on_vms)
        ver, build = h["ver"], h["build"]
        n_hba = 2 if c["hba"] else 0
        std = c["net"] == "std"
        b.add("vHost", {
            "Host": h["name"], "Datacenter": h["dc"], "Cluster": h["cluster"], "Config status": "yellow" if not h["ntpd"] else "green",
            "Compliance Check State": "", "in Maintenance Mode": h["maint"], "in Quarantine Mode": False,
            "vSAN Fault Domain Name": "", "CPU Model": h["cpu"], "Speed": c["mhz"], "HT Available": True,
            "HT Active": h["ht"], "# CPU": c["sockets"], "Cores per CPU": c["cores"], "# Cores": h["cores"],
            "CPU usage %": 0 if h["maint"] else h["cpu_pct"], "# Memory": h["ram_mib"],
            **(tier_cols(h) if collector else {"Memory Tiering Type": ""}),
            "Memory usage %": 2 if h["maint"] else h["mem_pct"], "Console": 0, "# NICs": c["nic"][2], "# HBAs": n_hba + 1,
            "# VMs total": len(h["vms"]), "# VMs": len(on_vms), "VMs per Core": round(len(on_vms) / h["cores"], 2),
            "# vCPUs": vcpus, "vCPUs per Core": round(vcpus / h["cores"], 2), "vRAM": vram,
            "VM Used memory": sum(v["consumed"] for v in on_vms), "VM Memory Swapped": sum(v["swapped"] for v in on_vms),
            "VM Memory Ballooned": sum(v["ballooned"] for v in on_vms), "VMotion support": not c.get("standalone"),
            "Storage VMotion support": not c.get("standalone"), "Current EVC": c["evc"], "Max EVC": c["evc"],
            "Assigned License(s)": "Evaluation Mode" if c.get("standalone") else "VMware vSphere 8 Enterprise Plus",
            "ATS Heartbeat": 1, "ATS Locking": 1, "Current CPU power man. policy": "Balanced",
            "Supported CPU power man.": "ACPI P-states, ACPI C-states",
            "Host Power Policy": rng.choice(["Balanced", "Balanced", "High Performance"]),
            "ESX Version": f"VMware ESXi {ver} build-{build}", "Boot time": h["boot"],
            "DNS Servers": "10.20.1.10, 10.20.1.11" if not c["name"].startswith("JED-DMZ-01") else "10.40.1.10",
            "DHCP": False, "Domain": "corp.example", "Domain List": "corp.example", "DNS Search Order": "corp.example",
            "NTP Server(s)": "" if c.get("standalone") else "ntp1.corp.example, ntp2.corp.example" if not c["name"].startswith("JED-DMZ-01") else "ntp1.corp.example",
            "NTPD running": h["ntpd"] and not c.get("standalone"), "Time Zone": "UTC", "Time Zone Name": "UTC", "GMT Offset": 0,
            "Vendor": c["vendor"], "Model": c["model"], "Serial number": "".join(rng.choices("ABCDEFGHJKLMNPQRSTUVWXYZ0123456789", k=7)),
            "Service tag": "", "OEM specific string": "", "BIOS Vendor": c["vendor"].split()[0],
            "BIOS Version": f"{rng.randint(1, 2)}.{rng.randint(1, 19)}.{rng.randint(0, 9)}",
            "BIOS Date": NOW - timedelta(days=rng.randint(200, 2600)), "Certificate Issuer": "O=corp.example, CN=CA",
            "Certificate Start Date": NOW - timedelta(days=700),
            "Certificate Expiry Date": NOW + timedelta(days=21 if h is hosts[5] else rng.randint(300, 1100)),
            "Certificate Status": "good", "Certificate Subject": f"CN={h['name']}", "Object ID": h["id"],
            "UUID": str(uuid.UUID(int=rng.getrandbits(128))), **tail})
        drv, speed, n_nic = c["nic"]
        loc = {"Host": h["name"], "Datacenter": h["dc"], "Cluster": h["cluster"]}
        sw = "vSwitch0" if std else c["net"][4:]
        for ni in range(n_nic):
            down = rng.random() < 0.02
            b.add("vNIC", {**loc, "Network Device": f"vmnic{ni}", "Driver": drv,
                           **(dict(zip(NIC_COLS, NIC_MODELS.get(drv, ("",) * 6), strict=True)) if collector else {}),
                           "Speed": 0 if down else speed,
                           "Duplex": not down, "MAC": mac(), "Switch": "vSwitch0" if (std or ni < 0) else sw,
                           "Uplink port": f"uplink{ni + 1}", "PCI": f"0000:{0x18 + ni // 2:02x}:00.{ni % 2}", "WakeOn": False, **tail})
        b.add("vHBA", {**loc, "Device": "vmhba0", "Type": "Block", "Status": "unknown", "Bus": 0, "Pci": "0000:00:11.5",
                       "Driver": "vmw_ahci", "Model": "Lewisburg SATA AHCI Controller", "WWN": "", **tail})
        for hi in range(n_hba):
            b.add("vHBA", {**loc, "Device": f"vmhba{hi + 2}", "Type": "Fibre Channel", "Status": "online", "Bus": 59 + hi,
                           "Pci": f"0000:3b:00.{hi}", "Driver": c["hba"],
                           "Model": {"lpfc": "Emulex LightPulse LPe32000 PCIe Fibre Channel Adapter",
                                     "qlnativefc": "QLogic QLE2692 Dual Port 16Gb FC to PCIe Adapter",
                                     "nfnic": "Cisco VIC FCoE HBA Driver"}[c["hba"]],
                           "WWN": "20:00:" + ":".join(f"{rng.randrange(256):02x}" for _ in range(6)), **tail})
        # standard switch: always vSwitch0 on std clusters, leftover vSwitch0 with mgmt on a few VDS hosts
        if h.get("residual_vss"):
            b.add("vSwitch", {**loc, "Switch": "vSwitch0", "# Ports": 2560, "Free Ports": 2552, "Promiscuous Mode": False,
                              "Mac Changes": False, "Forged Transmits": False, "Traffic Shaping": False,
                              "Policy": "loadbalance_srcid", "MTU": 1500, **tail})
            b.add("vPort", {**loc, "Port Group": "Management Network (legacy)", "Switch": "vSwitch0", "VLAN": 10,
                            "Promiscuous Mode": False, "Mac Changes": False, "Forged Transmits": False,
                            "Traffic Shaping": False, "Policy": "loadbalance_srcid", **tail})
        if std:
            promisc = c["name"].startswith("JED-DMZ-01")
            b.add("vSwitch", {**loc, "Switch": "vSwitch0", "# Ports": 2560, "Free Ports": 2500, "Promiscuous Mode": promisc,
                              "Mac Changes": True, "Forged Transmits": True, "Traffic Shaping": False,
                              "Policy": "loadbalance_srcid", "Reverse Policy": True, "Notify Switch": True,
                              "Rolling Order": False, "Offload": True, "TSO": True, "Zero Copy Xmit": True, "MTU": 1500, **tail})
            for pg, vlan in sorted({**c.get("pgs", {}), "Management Network": 10, "vMotion": 20}.items()):
                if c["name"].startswith("JED-PROD-01") and h is c["host_objs"][-1] and pg.endswith("-vlan120"):
                    vlan = 121                                  # planted: one host tags this port group differently
                b.add("vPort", {**loc, "Port Group": pg, "Switch": "vSwitch0", "VLAN": vlan,
                                "Promiscuous Mode": promisc and "vlan400" in pg, "Mac Changes": True,
                                "Forged Transmits": True, "Traffic Shaping": False, "Policy": "loadbalance_srcid", **tail})
        site_net = 20 if "Riyadh" in h["dc"] else 40
        hn = hosts.index(h) + 11
        vmks = [("Management Network" if std else "dvpg-mgmt", "vmk0", 1500, f"10.{site_net}.10.{hn}")]
        if not c.get("standalone"):
            vmks.append(("vMotion" if std else "dvpg-vmotion", "vmk1", 9000 if not std else 1500, f"10.{site_net}.20.{hn}"))
        if c.get("vsan"):
            vmks.append(("dvpg-vsan", "vmk2", 9000, f"10.{site_net}.30.{hn}"))
        if c.get("nfs"):
            vmks.append(("dvpg-nfs", "vmk2", 9000, f"10.{site_net}.40.{hn}"))
        for pg, dev, mtu, ip in vmks:
            if c["name"].startswith("RUH-DB-01") and h is c["host_objs"][2] and dev == "vmk1":
                mtu = 1500                                      # planted: jumbo frames missing on one host
            b.add("vSC_VMK", {**loc, "Port Group": pg, "Device": dev, "Mac Address": mac(),
                              "DHCP": bool(c.get("dhcp")) and dev == "vmk0", "IP Address": ip, "IP 6 Address": "",
                              "Subnet mask": "255.255.255.0", "Gateway": f"10.{site_net}.10.1", "IP 6 Gateway": "", "MTU": mtu, **tail})
        if c["hba"]:
            for d in ds_by_cluster[h["cluster"] or "(standalone)"]:
                if d["type"] != "VMFS":
                    continue
                naa = f"naa.6006016{zlib.crc32(d['name'].encode()) % 10**12:012d}"
                dead = rng.random() < 0.02
                single = rng.random() < 0.015
                row = {"Host": h["name"], "Cluster": h["cluster"], "Datacenter": h["dc"], "Datastore": d["name"],
                       "Disk": naa, "Display name": f"DGC Fibre Channel Disk ({naa})",
                       "Policy": rng.choice(["VMW_PSP_RR"] * 8 + ["VMW_PSP_FIXED", "VMW_PSP_MRU"]),
                       "Oper. State": "ok", "vStorage": "vStorageSupported", "Queue depth": 64, "Vendor": "DGC",
                       "Model": "VRAID", "Revision": "5100", "Level": "tier1", "UUID": naa, "Object ID": "", **tail}
                for pi in range(1, (1 if single else 4) + 1):
                    row[f"Path {pi}"] = f"vmhba{2 + pi % 2}:C0:T{pi}:L{zlib.crc32(d['name'].encode()) % 200}"
                    row[f"Path {pi} state"] = "dead" if dead and pi == 4 else ("active" if pi <= 2 else "standby")
                b.add("vMultiPath", row)

    # ---- clusters, switches, datastores ----------------------------------------------------------
    for c in CLUSTERS:
        if c.get("standalone"):
            continue
        hs = c["host_objs"]
        cores = sum(h["cores"] for h in hs)
        b.add("vCluster", {
            "Name": c["cname"], "Config status": "green", "OverallStatus": "green", "NumHosts": len(hs),
            "numEffectiveHosts": sum(not h["maint"] for h in hs), "TotalCpu": cores * c["mhz"], "NumCpuCores": cores,
            "NumCpuThreads": cores * 2, "Effective Cpu": int(cores * c["mhz"] * 0.96),
            "TotalMemory": sum(h["ram_mib"] for h in hs), "Effective Memory": int(sum(h["ram_mib"] for h in hs) * 0.97),
            "Num VMotions": rng.randint(200, 90000), "HA enabled": c.get("ha", True), "Failover Level": 1,
            "AdmissionControlEnabled": c.get("admission", True) and c.get("ha", True), "Host monitoring": "enabled",
            "HB Datastore Candidate Policy": "allFeasibleDsWithUserPreference", "Isolation Response": "none",
            "Restart Priority": "medium", "Cluster Settings": "", "Max Failures": 3, "Max Failure Window": -1,
            "Failure Interval": 30, "Min Up Time": 120, "VM Monitoring": "vmMonitoringDisabled",
            "DRS enabled": c.get("drs_enabled", True), "DRS default VM behavior": c.get("drs", "fullyAutomated"),
            "DRS vmotion rate": 3, "DPM enabled": False, "DPM default behavior": "automated",
            "DPM Host Power Action Rate": 3, "Object ID": f"domain-c{next(oid)}", **tail})
    versions = {"DSwitch-RUH-Prod": "8.0.3", "DSwitch-RUH-DB": "8.0.0", "DSwitch-RUH-VDI": "6.6.0",
                "DSwitch-RUH-Mgmt": "8.0.3", "DSwitch-JED": "7.0.3"}
    for sw, d in dvs.items():
        mtu = 1500 if sw == "DSwitch-RUH-VDI" else 9000
        b.add("dvSwitch", {"Switch": sw, "Datacenter": d["dc"], "Name": sw, "Vendor": "VMware, Inc.",
                           "Version": versions.get(sw, "8.0.0"), "Description": "", "Created": NOW - timedelta(days=900),
                           "Host members": ", ".join(d["hosts"]), "Max Ports": 2147483647, "# Ports": 600,
                           "# VMs": d["vms"], "In Traffic Shaping": False, "Out Traffic Shaping": False,
                           "CDP Type": "cdp", "CDP Operation": "listen",
                           "LACP Name": "lag1" if sw == "DSwitch-RUH-DB" else "", "LACP Mode": "active" if sw == "DSwitch-RUH-DB" else "",
                           "Max MTU": mtu, "Object ID": f"dvs-{next(oid)}", **tail})
        pgs = {"dvpg-mgmt": 10, "dvpg-vmotion": 20}
        for c in d["clusters"]:
            pgs.update(c.get("pgs", {}))
            if c.get("vsan"):
                pgs["dvpg-vsan"] = 30
            if c.get("nfs"):
                pgs["dvpg-nfs"] = 40
        pgs[f"{sw}-DVUplinks-{zlib.crc32(sw.encode()) % 900 + 100}"] = "0-4094"
        if sw == "DSwitch-RUH-Prod":
            pgs["dvpg-trunk-edge-uplink"] = "0-4094"
        for pg, vlan in sorted(pgs.items()):
            b.add("dvPort", {"Port": pg, "Switch": sw, "Type": "earlyBinding", "# Ports": 128, "VLAN": vlan, "Speed": "",
                             "Full Duplex": "", "Blocked": False, "Allow Promiscuous": sw == "DSwitch-RUH-DB" and "vlan310" in pg,
                             "Mac Changes": False, "Active Uplink": "uplink1, uplink2", "Standby Uplink": "",
                             "Policy": "loadbalance_loadbased", "Forged Transmits": sw == "DSwitch-RUH-VDI",
                             "In Traffic Shaping": False, "Out Traffic Shaping": False,
                             "Object ID": f"dvportgroup-{next(oid)}", **tail})
    for d in datastores:
        # Size each datastore from what landed on it, so that it sits at its intended fill level
        # and VM, datastore and cluster storage figures stay consistent with each other.
        in_use = d["in_use"] + 20 * 1024
        cap = max(d["cap"] if d["vms"] == 0 else 512 * 1024.0, round(in_use / d["used_target"] / 1024 / 256 + 0.5) * 256 * 1024.0)
        if d["vms"] == 0:
            in_use = cap * d["used_target"]
        prov = max(in_use, d["prov"])
        free = cap - in_use
        b.add("vDatastore", {
            "Name": d["name"], "Config status": "green" if d["accessible"] else "red",
            "Address": "nas01.corp.example:/export/" + d["name"] if d["type"] == "NFS" else "",
            "Accessible": d["accessible"], "Type": d["type"], "# VMs total": d["vms"], "# VMs": d["vms"],
            "Capacity MiB": cap, "Provisioned MiB": prov, "In Use MiB": in_use, "Free MiB": free,
            "Free %": round(free / cap * 100), "SIOC enabled": d["type"] == "VMFS" and rng.random() < 0.15,
            "SIOC Threshold": 30, "# Hosts": d["n_hosts"], "Hosts": ", ".join(d["hosts"]), "Cluster name": "",
            "Block size": 1 if d["type"] == "VMFS" else "", "Max Blocks": "", "# Extents": 1 if d["type"] == "VMFS" else "",
            "Major Version": d["vmfs"] if d["type"] == "VMFS" else "",
            "Version": {6: "6.82", 5: "5.81"}.get(d["vmfs"], "") if d["type"] == "VMFS" else "",
            "VMFS Upgradeable": False, "MHA": d["type"] == "VMFS" and d["n_hosts"] > 1,
            "URL": f"ds:///vmfs/volumes/{uuid.UUID(int=rng.getrandbits(128))}/", "Object ID": d["id"], **tail})
    for cname, pv in pvdc_uuid.items():
        dc = next(c["dc"] for c in CLUSTERS if c["cname"] == cname)
        rp_stats.setdefault(f"/{dc}/{cname}/Resources/System vDC ({pv})", [0, 0, 0])
    for rp, (total, on_n, vcpu) in sorted(rp_stats.items()):
        cl, cr, ml, mr, exp = VCD_RP[vcd_rp[rp]] if rp in vcd_rp else (-1, 0, -1, 0, True)
        b.add("vRP", {"Resource Pool name": rp.rsplit("/", 1)[-1], "Resource Pool path": rp, "Status": "green",
                      "# VMs total": total, "# VMs": on_n, "# vCPUs": vcpu, "CPU limit": cl, "CPU reservation": cr,
                      "CPU level": "normal", "CPU expandableReservation": exp, "Mem limit": ml, "Mem reservation": mr,
                      "Mem level": "normal", "Mem expandableReservation": exp, "Object ID": f"resgroup-{next(oid)}", **tail})
    for i in range(max(3, n_vms // 250)):
        d = rng.choice(datastores)
        b.add("vHealth", {"Name": f"[{d['name']}] decom-{rng.randint(100, 999)}/decom-{rng.randint(100, 999)}_{i}.vmdk",
                          "Message": "Possibly a Zombie vmdk file! Please check.", "Message type": "Zombie", **tail})
    host_disk_rows(b, hosts, tail, collector)
    if collector:
        gpu_rows(b, hosts, tail, random.Random(seed * 7_919 + 61))
        names = {c["name"]: c["cname"] for c in CLUSTERS if not c.get("standalone")}
        for sheet, row in wcp_rows(names, vpc):
            b.add(sheet, {**row, **tail})
        config_rows(b, CLUSTERS, hosts, dvs, tail, vcenter, random.Random(seed * 104_729 + 7))
    b.close()
    stats.update(hosts=len(hosts), clusters=sum(1 for c in CLUSTERS if not c.get("standalone")), datastores=len(datastores))
    if vcd:
        pv = [c for c in CLUSTERS if c["name"].startswith("RUH-PROD-02")]
        stats["vcd"] = vcd_book(vcd, seed=seed, vcenter=vcenter, vc_uuid=vc_uuid, orgs=vcd_orgs, vms=vcd_vms, pvdcs=pv,
                                ds_by_cluster=ds_by_cluster)
    if vcfops:
        stats["vcfops"] = vcfops_book(vcfops, seed=seed, vcenter=vcenter, hosts=hosts)
    return stats


def tier_cols(h: dict) -> dict:
    """vHost memory tiering columns as VEAT Collector 1.7 writes them (hardware.memoryTieringType, the NVMe tier and
    Mem.TierNvmePct, ESX 8.0 Update 3 and later)."""
    v = tuple(int(x) for x in h["ver"].split("."))
    if tier_active(h):
        return {"Memory Tiering Type": "softwareTiering", "Memory Tier NVMe MiB": h["ram_mib"] // 4, "Memory Tier NVMe %": 25,
                "Persistent Memory MiB": 0}
    return {"Memory Tiering Type": "noTiering" if v >= (7, 0, 3) else "", "Memory Tier NVMe MiB": 0 if v >= (7, 0, 3) else "",
            "Memory Tier NVMe %": 100 if v >= (8, 0, 3) else "", "Persistent Memory MiB": 0}


def host_disk_rows(b: "Book", hosts: list[dict], tail: dict, collector: bool) -> None:
    """The NVMe adapters in vHBA (every export: one per local NVMe drive) and, for VEAT Collector 1.7, vHostDisk with
    each host's local disks and NVMe devices, plus the local VMFS datastores some of them hold."""
    mib = lambda gb: round(gb * 1e9 / 1048576)  # noqa: E731
    for h in hosts:
        plan = disk_plan(h["c"])
        if not plan:
            continue
        nvmes, boot = plan
        loc = {"Host": h["name"], "Datacenter": h["dc"], "Cluster": h["cluster"]}
        n = int(zlib.crc32(h["name"].encode()) % 9000) + 1000
        short = h["name"].split(".")[0]
        bmodel, bgb, bnvme = boot
        rows = [(bmodel, bgb, "system", "BOSS" if "BOSS" in bmodel else "AHCI", bnvme)]
        rows += [(m, gb, use, pci, True) for m, gb, use, pci in nvmes]
        for i, (model, gb, use, pci, nvme) in enumerate(rows):
            if i and nvme:
                b.add("vHBA", {**loc, "Device": f"vmhba{i + 3}", "Type": "PCIe", "Status": "online", "Bus": 0x60 + i,
                               "Pci": f"0000:{0x60 + i:02x}:00.0", "Driver": "nvme_pcie", "Model": pci, "WWN": "", **tail})
            if not collector:
                continue
            if use == "free" and tier_active(h) and i == 1:
                use = "tier"
            vendor = "NVMe" if nvme else "ATA"
            dev = (f"t10.NVMe____{model.replace(' ', '_')}____{n:04d}{i:02d}" if nvme
                   else f"t10.ATA_____{model.replace(' ', '_')}_____{n:04d}{i:02d}")
            ds = f"{short}-nvme-{i:02d}" if use == "vmfs" else ""
            used_by = {"free": "Free", "vmfs": "VMFS", "vsan": "vSAN", "tier": "Memory tier", "system": "ESX system"}[use]
            parts = {"free": 0, "vmfs": 1, "vsan": 1, "tier": 1, "system": 7}[use]
            b.add("vHostDisk", {**loc, "Device": dev, "Display name": f"Local {vendor} Disk ({dev})", "NVMe": nvme, "Local": True,
                                "SSD": True, "Transport": "PCIe" if nvme else "Block",
                                "Adapter": f"vmhba{i + 3}" if (i and nvme) else "vmhba0",
                                "Adapter model": pci if (i and nvme) else "Lewisburg SATA AHCI Controller",
                                "Driver": "nvme_pcie" if nvme else "vmw_ahci", "Vendor": vendor, "Model": model,
                                "Revision": "2.1.0", "Serial #": f"S{n:05d}{i:02d}", "Capacity MiB": mib(gb), "Block size": 512,
                                "Oper. State": "ok", "Partitions": parts, "Used by": used_by, "Datastores": ds,
                                "vSAN": "ESA" if use == "vsan" else "", "Memory tier": use == "tier", **tail})
            if ds:
                cap = mib(gb)
                b.add("vDatastore", {"Name": ds, "Config status": "green", "Address": dev, "Accessible": True, "Type": "VMFS",
                                     "# VMs total": 0, "# VMs": 0, "Capacity MiB": cap, "Provisioned MiB": cap // 5,
                                     "In Use MiB": cap // 5, "Free MiB": cap - cap // 5, "Free %": 80, "SIOC enabled": False,
                                     "SIOC Threshold": 30, "# Hosts": 1, "Hosts": h["name"], "Block size": 1, "# Extents": 1,
                                     "Major Version": 6, "Version": "6.82", "VMFS Upgradeable": False, "MHA": False,
                                     "URL": f"ds:///vmfs/volumes/{uuid.UUID(int=zlib.crc32(ds.encode()))}/",
                                     "Object ID": f"datastore-{n}{i}", **tail})


def gpu_rows(b: "Book", hosts: list[dict], tail: dict, grng: random.Random) -> None:
    """vHostGPU and vVMGPU as VEAT Collector 1.6 writes them: vGPU hosts (A100, M10) share their GPUs with VMs through
    vGPU profiles, passthrough hosts (T4, K80) hand a whole GPU to one VM (DirectPath I/O), and a few VDI desktops use
    shared graphics (vSGA). A separate random stream keeps every other sheet unchanged for a given seed."""
    seen: dict[str, int] = {}
    for h in hosts:
        plan = h.get("gpu")
        if not plan:
            continue
        model, vid, did, svid, ssid, mem, per_board, boards, _, use = plan
        first = did not in seen                 # the first VDI host still runs a vGPU manager without vGPU vMotion
        seen[did] = seen.get(did, 0) + 1
        loc = {"Host": h["name"], "Datacenter": h["dc"], "Cluster": h["cluster"]}
        gpus = [f"0000:{0x3b + 0x40 * bd:02x}:{gi:02x}.0" for bd in range(boards) for gi in range(per_board)]
        users: dict[str, list[str]] = {g: [] for g in gpus}
        candidates = list(h.get("gpu_vms", []))
        grng.shuffle(candidates)
        if use == "vgpu":
            per_gpu = 4
            if did == "13bd":                   # two desktops per VDI host use 3D on the host GPU (vSGA)
                for vmh, vmt, on in candidates[:2]:
                    b.add("vVMGPU", {**vmh, **vmt, "Device": "Video card ", "Type": "Shared graphics (vSGA)",
                                     "3D renderer": "Hardware", "Graphics memory MiB": 256})
                candidates = candidates[2:]
            for i, (vmh, vmt, on) in enumerate(candidates[:len(gpus) * per_gpu]):
                gpu = gpus[i % len(gpus)]
                prof = grng.choice(VGPU_PROFILES[did])
                if on:
                    users[gpu].append(vmh["VM"])
                b.add("vVMGPU", {**vmh, **vmt, "Device": "PCI device 0", "Type": "vGPU", "vGPU profile": prof,
                                 "Model": model if on else "", "Vendor": "NVIDIA Corporation" if on else "",
                                 "VID": vid if on else "", "DID": did if on else "", "PCI": gpu if on else "",
                                 "vMotion supported": not (first and did == "13bd")})
        else:
            for gpu, (vmh, vmt, on) in zip(gpus, candidates, strict=False):
                users[gpu].append(vmh["VM"])
                b.add("vVMGPU", {**vmh, **vmt, "Device": "PCI device 0", "Type": "DirectPath I/O", "Model": model,
                                 "Vendor": "NVIDIA Corporation", "VID": vid, "DID": did, "PCI": gpu})
        for gpu in gpus:
            vms = sorted(users[gpu])
            b.add("vHostGPU", {**loc, "PCI": gpu, "Model": model, "Vendor": "NVIDIA Corporation", "VID": vid, "DID": did,
                               "SVID": svid, "SSID": ssid,
                               "Graphics type": "Shared Direct" if use == "vgpu" else "",
                               "Configured type": "Shared Direct" if use == "vgpu" else "",
                               "Memory MiB": mem, "Passthrough capable": True, "Passthrough enabled": use != "vgpu",
                               "Passthrough active": use != "vgpu", "SR-IOV VFs": 20 if did == "20b5" else 0,
                               "# VMs": len(vms), "VMs": ", ".join(vms),
                               "Assignment policy": "Performance" if use == "vgpu" else "",
                               "Host vGPU profiles": VGPU_TYPES.get(did, "") if use == "vgpu" else "", **tail})


# ---- VEAT Collector 1.8: the Cloud Director workbook of the tenants on RUH-PROD-02 ------------------------------
# What each demo organization looks like in Cloud Director: its edge gateways (name, owner, uplinks), which Org VDCs
# route their networks through which edge, which are isolated, and the identity provider of its users. Planted for
# the VCF Automation migration checks: VCD 10.6.1.2 (the Migration Tool needs 10.6.2), Container Service and Data
# Solutions extensions (RPQ), an IPv6 rule and a custom application port profile on bluefin's edge firewall, a VM
# group in cedar's edge firewall and distributed firewall rules, isolated and fast-provisioned DEV/TEST VDCs, local
# users only in acme, an imported VLAN network and a named disk in nimbus, nimbus's two exits (MPLS VRF + Internet).
VCD_PLAN = {
    "ACME": dict(display="Acme Logistics", idp="INTEGRATED", ext_ip=21,
                 edges=[("acme-edge-01", "ACME-PROD-OVDC", ["ruh-pgw-internet"], "RUH-EDGE-CL01")],
                 routed={"ACME-PROD-OVDC": "acme-edge-01"}, fast={"ACME-DEV-OVDC"}, lb=True, dnat=True),
    "BLUEFIN": dict(display="Bluefin Retail", idp="SAML", ext_ip=31,
                    edges=[("bluefin-edge-01", "BLUEFIN-PROD-OVDC", ["ruh-pgw-internet"], "RUH-EDGE-CL01")],
                    routed={"BLUEFIN-PROD-OVDC": "bluefin-edge-01"}, ipsec=True, ipv6=True, custom_app=True),
    "CEDAR": dict(display="Cedar Health", idp="LDAP", ext_ip=35, group="cedar-dcg",
                  edges=[("cedar-dcg-edge", "cedar-dcg", ["ruh-pgw-internet"], "RUH-EDGE-CL01")],
                  routed={"CEDAR-PROD-OVDC": "cedar-dcg-edge", "CEDAR-DR-OVDC": "cedar-dcg-edge"}, vm_group=True, dfw=True),
    "NIMBUS": dict(display="Nimbus Fintech", idp="OAUTH", ext_ip=41,
                   edges=[("nimbus-prod-edge", "NIMBUS-PROD-OVDC", ["ruh-pgw-nimbus-mpls", "ruh-pgw-internet"], "RUH-EDGE-CL02"),
                          ("nimbus-dev-edge", "NIMBUS-DEV-OVDC", ["ruh-pgw-internet"], "RUH-EDGE-CL01")],
                   routed={"NIMBUS-PROD-OVDC": "nimbus-prod-edge", "NIMBUS-DEV-OVDC": "nimbus-dev-edge"}, bgp=True,
                   named_disk=True, imported=True, disabled={"NIMBUS-TEST-OVDC"}, expired={"NIMBUS-TEST-OVDC"}),
}
VCD_MODEL = {"reservation": "Reservation pool", "allocation": "Allocation pool", "elastic": "Flex", "payg": "Pay-As-You-Go"}
VCD_SIZING = [("small-2x4", 2, 4096), ("medium-4x8", 4, 8192), ("large-8x32", 8, 32768), ("xlarge-16x128", 16, 131072)]


class VcdBook:
    """The Cloud Director workbook, sheets and headers taken from VEAT's own schema (identical to the collector's)."""

    def __init__(self, path: str, server: str):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
        from veat.rvtools.schema import VCD_TABS  # noqa: PLC0415
        self.server = server
        self.b = Book(path)
        self.cols: dict[str, list] = {}
        for t in VCD_TABS:
            self.b.sheet(t.sheet, [c.label for c in t.columns])
            self.cols[t.sheet] = t.columns
        self.n: dict[str, int] = {}

    def add(self, sheet: str, **kw):
        cols = self.cols[sheet]
        unknown = set(kw) - {c.name for c in cols}
        assert not unknown, (sheet, unknown)
        kw["vcd_server"] = self.server
        self.b.add(sheet, {c.label: kw.get(c.name, "") for c in cols})
        self.n[sheet] = self.n.get(sheet, 0) + 1

    def close(self):
        self.b.close()


def vcd_book(path: str, *, seed: int, vcenter: str, vc_uuid: str, orgs: list[dict], vms: list[dict], pvdcs: list[dict],
             ds_by_cluster: dict[str, list[dict]]) -> dict:
    r = random.Random(seed * 7_000_003 + 29)
    uid = lambda: str(uuid.UUID(int=r.getrandbits(128)))  # noqa: E731
    vb = VcdBook(path, "vcd01.cloud.example")
    vc_name, nsx = "ruh-vc01", "ruh-nsxmgr"
    ver = "10.6.1.2"
    by_vdc: dict[str, list[dict]] = {}
    for v in vms:
        by_vdc.setdefault(v["vdc"]["name"], []).append(v)
    pvdc_of = {c["cname"]: f"RUH-PVDC-{i + 1:02d}" for i, c in enumerate(pvdcs)}
    vdc_pvdc: dict[str, str] = {}
    for v in vms:
        vdc_pvdc.setdefault(v["vdc"]["name"], pvdc_of[v["cluster"]])

    # ---------------- provider
    for i, cell in enumerate(("ruh-vcd-cell01", "ruh-vcd-cell02")):
        vb.add("vcdCell", name=cell, primary_ip=f"10.20.110.{31 + i}", active=True, version=f"{ver}.24818364",
               build_date=datetime(2026, 5, 14, 3, 12))
    hosts = [h for c in pvdcs for h in c["host_objs"]]
    on = [v for v in vms if v["on"]]
    vb.add("vcdVCenter", name=vc_name, url=f"https://{vcenter}", version="8.0.3", enabled=True, status="READY",
           listener_state="CONNECTED", cluster_health="GREEN", supported=True, busy=False, tenant_scoped=False,
           provider_scoped=True, clusters=len(pvdcs), vms=len(vms), vms_on=len(on),
           cpu_total_mhz=sum(h["cores"] * h["c"]["mhz"] for h in hosts), cpu_reserved_mhz=0,
           mem_total_mib=sum(h["ram_mib"] for h in hosts), mem_reserved_mib=0, proxy=False, uuid=vc_uuid,
           disk_mib=int(sum(d["cap"] for c in pvdcs for d in ds_by_cluster[c["cname"]])),
           disk_free_mib=int(sum(d["cap"] - d["in_use"] for c in pvdcs for d in ds_by_cluster[c["cname"]])), disk_uncommitted_mib=0)
    vb.add("vcdNsxManager", name=nsx, url="https://ruh-nsxmgr.corp.example", deployment_type="NSX_T",
           provider_scope="nsx-ruh", description="Riyadh NSX Manager cluster", id=uid())
    sp_names = ("Gold - FC", "Silver - FC")
    for c in pvdcs:
        pname = pvdc_of[c["cname"]]
        vdcs_here = sorted({v["vdc"]["name"] for v in vms if v["cluster"] == c["cname"]})
        chosts = c["host_objs"]
        cpu_total = sum(h["cores"] * c["mhz"] for h in chosts)
        mem_total = sum(h["ram_mib"] for h in chosts)
        cvms = [v for v in on if v["cluster"] == c["cname"]]
        vb.add("vcdProviderVdc", name=pname, enabled=True, status="READY", vcenter=vc_name,
               cpu_alloc_mhz=int(cpu_total * 0.6), cpu_limit_mhz=cpu_total, cpu_used_mhz=int(sum(v["cpus"] for v in cvms) * 600),
               mem_alloc_mib=int(mem_total * 0.7), mem_limit_mib=mem_total, mem_used_mib=sum(v["mem"] for v in cvms),
               storage_alloc_mib=int(sum(d["cap"] for d in ds_by_cluster[c["cname"]]) * 0.8),
               storage_limit_mib=int(sum(d["cap"] for d in ds_by_cluster[c["cname"]])),
               storage_used_mib=int(sum(d["in_use"] for d in ds_by_cluster[c["cname"]])),
               datastores=len(ds_by_cluster[c["cname"]]), storage_policies=len(sp_names), resource_pools=1, vdcs=len(vdcs_here),
               network_provider="NSX_T", k8s=False, gpu=False, id=uid())
        cap = sum(d["cap"] for d in ds_by_cluster[c["cname"]])
        for k, sp in enumerate(sp_names):
            vb.add("vcdPvdcStoragePolicy", name=sp, pvdc=pname, enabled=True, total_mib=int(cap * (0.6 if k == 0 else 0.4)),
                   used_mib=int(cap * (0.32 if k == 0 else 0.18)), allocated_mib=int(cap * (0.5 if k == 0 else 0.3)),
                   provisioned_mib=int(cap * 0.3), requested_mib=int(cap * 0.28), iops_limiting=False, vcenter=vc_name,
                   moref=f"vm-storage-policy-{k + 1}")
        for h in chosts:
            vb.add("vcdHost", name=h["name"], vcenter=vc_name, version=h["ver"], connection_state="CONNECTED",
                   maintenance=h.get("maint", False), supported=True, hung=False, busy=False,
                   vms=sum(1 for v in vms if v["host"] == h["name"]), state=1)
        for d in ds_by_cluster[c["cname"]]:
            used = int(d["cap"] * d["used_target"])
            vb.add("vcdDatastore", name=d["name"], vcenter=vc_name, type="VMFS6" if d["type"] == "VMFS" else d["type"], enabled=True,
                   capacity_mib=int(d["cap"]), used_mib=used, free_pct=round((d["cap"] - used) * 100 / d["cap"], 1),
                   provisioned_mib=int(d["prov"]), requested_mib=int(d["prov"] * 0.9), pvdcs=1, ds_cluster=False, moref=d["id"])
    vb.add("vcdNetworkPool", name="RUH-GENEVE-POOL", type="GENEVE", status="REALIZED", promiscuous=False, backings_total=0,
           backings_used=0, transport_zone="nsx-overlay-transportzone", network_provider=nsx, description="Overlay for tenant networks")
    vb.add("vcdExternalNetwork", name="ruh-pgw-internet", backing_type="NSXT_TIER0", backing="T0-RUH-INTERNET", network_provider=nsx,
           gateway_cidr="203.0.113.1/24", total_ips=0, used_ips=0, ip_spaces=True, status="REALIZED",
           description="Shared Internet provider gateway")
    vb.add("vcdExternalNetwork", name="ruh-pgw-nimbus-mpls", backing_type="NSXT_VRF_TIER0", backing="T0-RUH-VRF-NIMBUS",
           network_provider=nsx, gateway_cidr="100.64.10.1/29", ip_ranges="100.64.10.2-100.64.10.6", total_ips=5, used_ips=1,
           dedicated_org="nimbus-fintech", dedicated_edge="nimbus-prod-edge", ip_spaces=False, status="REALIZED",
           description="Nimbus MPLS VRF (dedicated)")
    fips = {"ACME": 3, "BLUEFIN": 2, "CEDAR": 2, "NIMBUS": 2}
    vb.add("vcdIpSpace", name="RUH-Internet", type="PUBLIC", internal_scopes="203.0.113.0/24", external_scope="0.0.0.0/0",
           ip_ranges="203.0.113.10-203.0.113.250", default_fip_quota=5, prefixes="203.0.113.192/28", fip_total=241,
           fip_allocated=sum(fips.values()), fip_used=sum(fips.values()) - 1, prefixes_total=1, prefixes_allocated=0,
           route_adv=True, status="REALIZED", description="Public addresses for tenant NAT and load balancers")
    vb.add("vcdIpSpace", name="RUH-SharedServices", type="SHARED_SERVICES", internal_scopes="10.250.0.0/24",
           external_scope="10.250.0.0/16", ip_ranges="10.250.0.10-10.250.0.200", default_fip_quota=2, fip_total=191,
           fip_allocated=0, fip_used=0, route_adv=False, status="REALIZED", description="NTP, DNS, repositories, backup")
    vb.add("vcdIpSpace", name="nimbus-private", type="PRIVATE", org="nimbus-fintech", internal_scopes="10.200.0.0/16",
           external_scope="10.0.0.0/8", prefixes="10.200.10.0/24, 10.200.20.0/24, 10.200.30.0/24", prefixes_total=256,
           prefixes_allocated=3, route_adv=True, status="REALIZED", description="Nimbus addressing advertised to its MPLS")
    vb.add("vcdIpSpace", name="acme-private", type="PRIVATE", org="acme-logistics", internal_scopes="192.168.0.0/16",
           external_scope="192.168.0.0/16", prefixes="192.168.10.0/24, 192.168.20.0/24, 192.168.30.0/24", prefixes_total=256,
           prefixes_allocated=3, route_adv=False, status="REALIZED")
    vb.add("vcdEdgeCluster", name="RUH-EDGE-CL01", nodes=2, orgs=4, edges=4, avg_cpu_pct=34.5, avg_mem_pct=58.2,
           deployment_type="ACTIVE_STANDBY", node_type="EDGE_NODE", nsx_manager=nsx, backing_id=uid(), description="Shared tenant edges")
    vb.add("vcdEdgeCluster", name="RUH-EDGE-CL02", nodes=2, orgs=1, edges=1, avg_cpu_pct=84.1, avg_mem_pct=77.0,
           deployment_type="ACTIVE_STANDBY", node_type="EDGE_NODE", nsx_manager=nsx, backing_id=uid(), description="Nimbus dedicated edges")
    vb.add("vcdComputePolicy", name="System Default", type="VdcVmPolicy", sizing_only=False, auto_generated=False,
           vdcs=sum(len(o["vdcs"]) for o in orgs), description="Default VM policy")
    for name, cpus, mem in VCD_SIZING:
        vb.add("vcdComputePolicy", name=name, type="VdcVmPolicy", sizing_only=True, vcpus=cpus, cores_per_socket=min(cpus, 4),
               memory_mib=mem, cpu_reservation=1.0 if cpus >= 16 else 0.0, mem_reservation=1.0 if cpus >= 16 else 0.0,
               auto_generated=False, vdcs=sum(len(o["vdcs"]) for o in orgs), description=f"{cpus} vCPU / {mem // 1024} GiB")
    vb.add("vcdComputePolicy", name="oracle-placement", type="VdcVmPolicy", sizing_only=False,
           pvdc_policy="RUH-PVDC-01-oracle-hosts", auto_generated=False, vdcs=1, description="Pins Oracle VMs to licensed hosts")
    for role in ("Organization Administrator", "Catalog Author", "vApp Author", "vApp User", "Console Access Only",
                 "Defer to Identity Provider"):
        vb.add("vcdGlobalRole", name=role, read_only=False, publish_all=True, tenants="Published to all",
               bundle_key=f"ROLE_{role.upper().replace(' ', '_')}", description=f"{role} (predefined)")
    vb.add("vcdRightsBundle", name="Default Rights Bundle", read_only=False, publish_all=True, tenants="Published to all",
           bundle_key="BUNDLE_DEFAULT", description="Rights given to all new organizations")
    vb.add("vcdRightsBundle", name="Advanced Networking", read_only=False, publish_all=False, tenants="cedar-health, nimbus-fintech",
           bundle_key="BUNDLE_ADV_NET", description="BGP, IPsec, distributed firewall")
    for alias, days, subj in (("cell01-https", 410, "CN=vcd01.cloud.example"), ("cell02-https", 19, "CN=vcd01.cloud.example"),
                              ("ruh-nsxmgr", 220, "CN=ruh-nsxmgr.corp.example"), ("legacy-ldap-ca", -12, "CN=Legacy LDAP CA")):
        vb.add("vcdCertificate", alias=alias, subject=subj, issuer="CN=Corp Issuing CA, O=Example", valid_from=NOW - timedelta(days=700),
               valid_until=NOW + timedelta(days=days), days_left=days, description="")
    for name, vendor, pver, lic in (("Customize Portal", "VMware", "6.0.0", "BSD-2"), ("Kubernetes Container Clusters", "VMware", "4.2.3", "BSD-2"),
                                    ("VMware Cloud Director Availability", "VMware", "4.7.3", "Commercial"),
                                    ("Data Solutions", "VMware", "1.5.0", "Commercial")):
        vb.add("vcdPlugin", name=name, vendor=vendor, version=pver, enabled=True, provider_scoped=True, tenant_scoped=name != "Customize Portal",
               status="ready", license=lic, description=f"{name} UI plug-in")
    for area, setting, value in (("General", "hostCheckDelayInSeconds", "300"), ("General", "hostCheckTimeoutSeconds", "30"),
                                 ("General", "allowOverlappingExtNets", "false"), ("General", "consoleProxyExternalAddress", "console.cloud.example:443"),
                                 ("LDAP", "ldapMode", "NONE"), ("E-mail", "smtpServerSettings.host", "smtp.corp.example"),
                                 ("E-mail", "smtpServerSettings.port", "25")):
        vb.add("vcdSettings", area=area, setting=setting, value=value)

    # ---------------- tenants
    net_name: dict[tuple, str] = {}         # (org code, vCenter port group) -> Org VDC network
    net_rows: list[dict] = []
    vdc_edge = {}
    for o in orgs:
        plan = VCD_PLAN[o["code"]]
        code = o["code"].lower()
        for vdc in o["vdcs"]:
            suffix = vdc["name"].split("-")[1].lower()
            edge = plan["routed"].get(vdc["name"])
            vdc_edge[vdc["name"]] = edge
            for role, octet in VCD_NETS.items():
                pg = vdc["segs"][role]
                grouped = plan.get("group") and edge
                name = f"{code}-{role}" if grouped else f"{code}-{suffix}-{role}"
                net_name[(o["code"], pg)] = name
                if grouped and any(n["name"] == name for n in net_rows):
                    continue
                net_rows.append(dict(name=name, org=o["org"], owner=plan["group"] if grouped else vdc["name"],
                                     type="NAT_ROUTED" if edge else "ISOLATED", connected_to=edge or "",
                                     connection_type="INTERNAL" if edge else "", subnet=f"{o['space']}.{octet}",
                                     backing_type="NSXT_FLEXIBLE_SEGMENT", backing=pg, vdc=vdc["name"]))
        if plan.get("imported"):
            pg = "dvpg-nimbus-ext-vlan650"
            net_name[(o["code"], pg)] = "nimbus-ext-vlan650"
            net_rows.append(dict(name="nimbus-ext-vlan650", org=o["org"], owner="NIMBUS-PROD-OVDC", type="OPAQUE", connected_to="",
                                 connection_type="", subnet="10.20.65", backing_type="DV_PORTGROUP", backing=pg,
                                 vdc="NIMBUS-PROD-OVDC"))
    used_ips: dict[str, int] = {}
    for v in vms:
        for pg, ip, _ in v["nets"]:
            n = net_name.get((v["o"]["code"], pg))
            if n and ip:
                used_ips[n] = used_ips.get(n, 0) + 1
    for n in net_rows:
        vb.add("vcdOrgNetwork", name=n["name"], org=n["org"], owner=n["owner"], type=n["type"], connected_to=n["connected_to"],
               connection_type=n["connection_type"], gateway_cidr=f"{n['subnet']}.1/24", ip_ranges=f"{n['subnet']}.10-{n['subnet']}.250",
               dns="10.20.110.53, 10.20.110.54", dns_suffix=f"{n['org']}.cloud.example", total_ips=241,
               used_ips=used_ips.get(n["name"], 0), shared=n["owner"].endswith("-dcg"), status="REALIZED",
               backing_type=n["backing_type"], backing=n["backing"], vlan_tagging=False,
               description="imported VLAN 650 (colocation)" if n["type"] == "OPAQUE" else "", id=uid())

    for o in orgs:
        plan = VCD_PLAN[o["code"]]
        code, org = o["code"].lower(), o["org"]
        ovms = [v for v in vms if v["o"] is o]
        # edges and their services
        for ename, owner, uplinks, ecl in plan["edges"]:
            ext = f"203.0.113.{plan['ext_ip'] + plan['edges'].index((ename, owner, uplinks, ecl))}"
            nets = [n for n in net_rows if n["connected_to"] == ename]
            nat, fw, ipsec = [], [], []
            nat.append(dict(name=f"{code}-snat-internet", type="SNAT", external_addresses=ext,
                            internal_addresses="10.200.0.0/16" if code == "nimbus" else f"{o['space']}.0.0/16",
                            snat_destination="", applied_to=uplinks[-1] if len(uplinks) > 1 else ""))
            if plan.get("dnat") and owner.endswith("PROD-OVDC"):
                nat.append(dict(name="web-portal-https", type="DNAT", external_addresses=f"203.0.113.{plan['ext_ip'] + 1}",
                                internal_addresses=f"{o['space']}.10.10", external_port="443", internal_port="443", application="HTTPS"))
                nat.append(dict(name="sftp-in", type="DNAT", external_addresses=f"203.0.113.{plan['ext_ip'] + 2}",
                                internal_addresses=f"{o['space']}.20.15", external_port="22", internal_port="22", application="SSH"))
            for k, x in enumerate(nat):
                vb.add("vcdNatRule", edge=ename, org=org, name=x["name"], type=x["type"], enabled=True,
                       external_addresses=x["external_addresses"], internal_addresses=x["internal_addresses"],
                       external_port=x.get("external_port", ""), internal_port=x.get("internal_port", ""), application=x.get("application", ""),
                       snat_destination=x.get("snat_destination", ""), firewall_match="MATCH_INTERNAL_ADDRESS", priority=k,
                       logging=False, system_rule=False, applied_to=x.get("applied_to", ""))
            fw.append(("System", "system-allow-bgp", "ALLOW", "IN_OUT", "IPV4", "Any", "Any", "BGP"))
            fw.append(("User", "allow-outbound", "ALLOW", "OUT", "IPV4", f"{code}-internal-ipset", "Any", "Any"))
            fw.append(("User", "allow-web-in", "ALLOW", "IN", "IPV4", "Any", f"{code}-web-ipset", "HTTPS, HTTP"))
            fw.append(("User", "allow-mgmt-ssh", "ALLOW", "IN", "IPV4", f"{code}-admin-ipset", f"{code}-internal-ipset", "SSH"))
            if plan.get("ipv6"):
                fw.append(("User", "allow-ipv6-monitoring", "ALLOW", "IN", "IPV6", f"{code}-monitoring-v6", "Any", "ICMP ALL"))
            if plan.get("custom_app"):
                fw.append(("User", "pos-api-8443", "ALLOW", "IN", "IPV4", "Any", f"{code}-web-ipset", "bluefin-custom-8443"))
            if plan.get("vm_group"):
                fw.append(("User", "db-backup-out", "ALLOW", "OUT", "IPV4", "cedar-db-vms", "RUH-Backup", "RUH-Backup-Agent"))
            fw.append(("Default", "default_rule", "DROP", "IN_OUT", "IPV4_IPV6", "Any", "Any", "Any"))
            for k, (cat, name, act, d, proto, src, dst, app) in enumerate(fw, 1):
                vb.add("vcdFirewallRule", edge=ename, org=org, category=cat, ord=k, name=name, enabled=True, action=act, direction=d,
                       ip_protocol=proto, sources=src, destinations=dst, applications=app, logging=cat == "User" and k % 2 == 0)
            if plan.get("ipsec"):
                ipsec.append(1)
                vb.add("vcdIpsecVpn", edge=ename, org=org, name=f"{code}-hq", enabled=True, local_endpoint=ext, local_id=ext,
                       local_networks=f"{o['space']}.0.0/16", remote_endpoint="198.51.100.10", remote_id="198.51.100.10",
                       remote_networks="10.60.0.0/16, 10.61.0.0/16", authentication="PSK", initiation="INITIATOR",
                       security_profile="DEFAULT", logging=False, description="Head office")
                vb.add("vcdStaticRoute", edge=ename, org=org, name="hq-management", network="10.61.0.0/16",
                       next_hops=f"{o['space']}.20.254 (1)", system_owned=False, description="via the management appliance")
            lb = plan.get("lb") and owner.endswith("PROD-OVDC")
            if lb:
                vb.add("vcdLbVirtualService", edge=ename, org=org, name="web-portal-vs", enabled=True, vip=f"203.0.113.{plan['ext_ip'] + 1}",
                       ports="443 (SSL)", app_profile="HTTPS", pool="web-portal-pool", se_group="RUH-SEG-SHARED",
                       certificate="acme-portal-2026", health="UP")
                vb.add("vcdLbPool", edge=ename, org=org, name="web-portal-pool", enabled=True, algorithm="LEAST_CONNECTIONS",
                       default_port=443, members=3, enabled_members=3, up_members=3, health="UP")
            bgp = plan.get("bgp") and len(uplinks) > 1
            vb.add("vcdEdgeGateway", name=ename, org=org, owner=owner, owner_type="VDC group" if owner.endswith("-dcg") else "Org VDC",
                   status="REALIZED", uplink=uplinks[0], uplinks=len(uplinks), primary_ip=ext if uplinks[0] == "ruh-pgw-internet" else "100.64.10.2",
                   gateway_cidr=", ".join("203.0.113.1/24" if u == "ruh-pgw-internet" else "100.64.10.1/29" for u in uplinks),
                   allocated_ips=3 if plan.get("dnat") else 1, used_ips=3 if plan.get("dnat") else 1, ip_spaces=uplinks[0] == "ruh-pgw-internet",
                   dedicated=uplinks[0] != "ruh-pgw-internet", distributed_routing=False, edge_cluster=ecl, nsx_manager=nsx, backing_id=uid(),
                   networks=len(nets), nat_rules=len(nat), fw_rules=len(fw), ipsec_tunnels=len(ipsec), bgp=bool(bgp),
                   local_as="65010" if bgp else "", bgp_neighbors=2 if bgp else 0, dns_forwarder=code in ("acme", "nimbus"),
                   dhcp_forwarder=False, load_balancer=bool(lb), id=uid())
            if bgp:
                vb.add("vcdStaticRoute", edge=ename, org=org, name="default-internet", network="0.0.0.0/0",
                       next_hops="203.0.113.1 (1)", system_owned=False, description="Internet exit for SNAT traffic")
        # firewall groups and application port profiles
        vb.add("vcdFirewallGroup", name=f"{code}-internal-ipset", type="IP_SET", owner=plan["edges"][0][0], org=org,
               edge=plan["edges"][0][0], ip_addresses="10.200.0.0/16" if code == "nimbus" else f"{o['space']}.0.0/16", status="REALIZED")
        vb.add("vcdFirewallGroup", name=f"{code}-web-ipset", type="IP_SET", owner=plan["edges"][0][0], org=org, edge=plan["edges"][0][0],
               ip_addresses=f"{o['space']}.10.0/24" if code != "nimbus" else "10.200.10.0/24", status="REALIZED")
        vb.add("vcdFirewallGroup", name=f"{code}-admin-ipset", type="IP_SET", owner=plan["edges"][0][0], org=org, edge=plan["edges"][0][0],
               ip_addresses="10.60.10.0/24", status="REALIZED")
        if plan.get("ipv6"):
            vb.add("vcdFirewallGroup", name=f"{code}-monitoring-v6", type="IP_SET", owner=plan["edges"][0][0], org=org,
                   edge=plan["edges"][0][0], ip_addresses="2001:db8:10::/64", status="REALIZED", description="IPv6 monitoring probes")
        if plan.get("vm_group"):
            vb.add("vcdFirewallGroup", name="cedar-db-vms", type="VM_CRITERIA", owner="cedar-dcg", org=org, members="cedar-db*",
                   status="REALIZED", description="VMs whose name starts with cedar-db")
            vb.add("vcdFirewallGroup", name="cedar-web-net", type="STATIC_MEMBERS", owner="cedar-dcg", org=org, members="cedar-web",
                   status="REALIZED")
            vb.add("vcdFirewallGroup", name="cedar-app-net", type="STATIC_MEMBERS", owner="cedar-dcg", org=org, members="cedar-app",
                   status="REALIZED")
        if plan.get("custom_app"):
            vb.add("vcdAppPortProfile", name="bluefin-custom-8443", scope="TENANT", org=org, ports="TCP 8443", description="POS API")
        # VDC group and distributed firewall
        if plan.get("group"):
            members = [v["name"] for v in o["vdcs"]]
            vb.add("vcdVdcGroup", name=plan["group"], org=org, type="LOCAL", status="REALIZED", dfw=bool(plan.get("dfw")), local_egress=False,
                   universal=False, network_provider="NSX_T", vdcs=", ".join(members), vdc_count=len(members),
                   description="Production and DR share the same networks")
            for k, (name, act, src, dst, app, ctx) in enumerate((("web-to-app", "ALLOW", "cedar-web-net", "cedar-app-net", "HTTPS", ""),
                                                                 ("app-to-db", "ALLOW", "cedar-app-net", "cedar-db-vms", "MySQL", "MYSQL"),
                                                                 ("block-east-west", "DROP", "Any", "Any", "Any", "")), 1):
                vb.add("vcdDfwRule", vdc_group=plan["group"], ord=k, name=name, enabled=True, action=act, direction="IN_OUT",
                       ip_protocol="IPV4", sources=src, destinations=dst, applications=app, context_profiles=ctx, logging=k == 3)
        # Org VDCs
        for vdc in o["vdcs"]:
            vv = by_vdc.get(vdc["name"], [])
            von = [v for v in vv if v["on"]]
            model = VCD_MODEL[vdc["model"]]
            cl, cr, ml, mr, _ = VCD_RP[vdc["model"]]
            storage = sum(sum(v["disks"]) for v in vv)
            default_sp = "Gold - FC" if vdc["name"].endswith("PROD-OVDC") else "Silver - FC"
            limit = int(storage / 0.93) if vdc["name"] == "BLUEFIN-PROD-OVDC" else int(storage * 1.8 + 1_048_576)
            nets = [n for n in net_rows if n["vdc"] == vdc["name"] or (n["owner"] == plan.get("group") and vdc_edge[vdc["name"]])]
            vb.add("vcdOrgVdc", name=vdc["name"], org=org, enabled=vdc["name"] not in plan.get("disabled", ()), status="READY",
                   allocation_model=model, pvdc=vdc_pvdc.get(vdc["name"], "RUH-PVDC-01"), vcenter=vc_name, network_pool="RUH-GENEVE-POOL",
                   network_provider="NSX_T", cpu_alloc_mhz=max(cl, 0), cpu_limit_mhz=max(cl, 0), cpu_reserved_mhz=cr,
                   cpu_used_mhz=sum(v["cpus"] for v in von) * 600, cpu_guaranteed_pct={"Pay-As-You-Go": 20.0, "Flex": 25.0}.get(model, round(cr * 100 / cl, 1) if cl > 0 else 0.0),
                   vcpu_speed_mhz=2000, mem_alloc_mib=max(ml, 0), mem_limit_mib=max(ml, 0), mem_reserved_mib=mr,
                   mem_used_mib=sum(v["mem"] for v in von), mem_guaranteed_pct={"Pay-As-You-Go": 20.0, "Flex": 50.0}.get(model, round(mr * 100 / ml, 1) if ml > 0 else 0.0),
                   storage_limit_mib=limit, storage_used_mib=int(storage), thin=True, fast_provisioning=vdc["name"] in plan.get("fast", ()),
                   elastic=model == "Flex", mem_overhead=True, vm_quota=0, nic_quota=0, network_quota=10, networks=len(nets),
                   vapps=len({v["vapp"] for v in vv}), vms=len(vv), running_vms=len(von), templates=2 if vdc["name"].endswith("PROD-OVDC") else 0,
                   media=1 if vdc["name"].endswith("PROD-OVDC") else 0, named_disks=1 if plan.get("named_disk") and vdc["name"].endswith("PROD-OVDC") else 0,
                   storage_policies=2, default_vm_policy="System Default", vgpu=False, k8s_policies=0, id=vdc["uuid"],
                   description=f"{plan['display']} {vdc['name'].split('-')[1].title()}")
            for k, sp in enumerate(sp_names):
                lim = limit if sp == default_sp else 1_048_576
                usedsp = int(storage) if sp == default_sp else 0
                vb.add("vcdVdcStoragePolicy", name=sp, vdc=vdc["name"], org=org, enabled=True, is_default=sp == default_sp,
                       limit_mib=lim, used_mib=usedsp, used_pct=round(usedsp * 100 / lim, 1), iops_limit=0, iops_allocated=0,
                       disk_iops=False, vcenter=vc_name, moref=f"vm-storage-policy-{k + 1}")
            vb.add("vcdVdcComputePolicy", policy="System Default", type="VdcVmPolicy", sizing_only=False, vdc=vdc["name"], org=org, is_default=True)
            for name, _, _ in VCD_SIZING:
                vb.add("vcdVdcComputePolicy", policy=name, type="VdcVmPolicy", sizing_only=True, vdc=vdc["name"], org=org, is_default=False)
            if code == "nimbus" and vdc["name"].endswith("PROD-OVDC"):
                vb.add("vcdVdcComputePolicy", policy="oracle-placement", type="VdcVmPolicy", sizing_only=False, vdc=vdc["name"], org=org,
                       is_default=False)
            # vApps and VMs
            expired = vdc["name"] in plan.get("expired", ())
            for vapp, vapp_uuid in vdc["vapps"]:
                av = [v for v in vv if v["vapp"] == vapp]
                if not av:
                    continue
                vb.add("vcdVApp", name=vapp, org=org, vdc=vdc["name"], status="POWERED_ON" if any(v["on"] for v in av) else "POWERED_OFF",
                       deployed=any(v["on"] for v in av), vms=len(av), vcpus=sum(v["cpus"] for v in av), memory_mib=sum(v["mem"] for v in av),
                       storage_mib=int(sum(sum(v["disks"]) for v in av)), owner=f"{code}-admin", created=min(v["created"] for v in av),
                       expired=expired, maintenance=False, description=f"{vapp} ({vdc['name']})", id=vapp_uuid)
            for i, v in enumerate(vv):
                sizing = next((n for n, c_, m in VCD_SIZING if c_ == v["cpus"] and m == v["mem"]), "")
                first = v["nets"][0]
                status = {"poweredOn": "POWERED_ON", "poweredOff": "POWERED_OFF", "suspended": "SUSPENDED"}.get(v["power"], "UNKNOWN")
                vb.add("vcdVM", name=v["base"], org=org, vdc=vdc["name"], vapp=v["vapp"], status=status, deployed=v["on"],
                       guest_os=v["os"], detected_os=v["os"] if v["on"] else "", vcpus=v["cpus"], cores_per_socket=v["cps"],
                       memory_mib=v["mem"], disks=len(v["disks"]), disk_mib=int(sum(v["disks"])), nics=len(v["nets"]),
                       primary_ip=first[1] or "", network=net_name.get((o["code"], first[0]), ""), storage_policy=default_sp,
                       sizing_policy=sizing, placement_policy="oracle-placement" if code == "nimbus" and v["role"] == "db" and v["vdc"]["name"].endswith("PROD-OVDC") else "",
                       compliant=not (code == "bluefin" and i == 2), vgpu_policy=False, hw_version=v["hw"],
                       tools_version=0 if v["tools"] == "toolsNotInstalled" else 12448 if v["tools"] == "toolsOk" else 11365,
                       firmware=v["firmware"], tpm=False, encrypted=False, host=v["host"], datastore=v["ds"], vcenter=vc_name,
                       vc_name=v["name"], moref=v["vm_id"], created=v["created"], expired=expired, description="", id=uid())
                for k, (pg, ip, adapter) in enumerate(v["nets"]):
                    vb.add("vcdVMNic", vm=v["base"], org=org, vdc=vdc["name"], vapp=v["vapp"], nic=k, is_primary=k == 0, connected=v["on"],
                           network=net_name.get((o["code"], pg), pg), adapter_type=adapter.upper(), ip_mode="POOL" if ip else "NONE",
                           ip=ip or "", external_ip="", mac="00:50:56:" + ":".join(f"{r.randrange(256):02x}" for _ in range(3)))
                for k, size in enumerate(v["disks"]):
                    vb.add("vcdVMDisk", vm=v["base"], org=org, vdc=vdc["name"], vapp=v["vapp"], disk=str(2000 + k), size_mib=int(size),
                           controller="VMware Paravirtual" if v["os"].startswith(("Red", "Ubuntu", "SUSE")) else "LSI Logic SAS",
                           bus=0, unit=k, thin=v["thin"][k], storage_policy=default_sp, iops=0, shareable=False, encrypted=False)
        # catalogs, templates, media, named disks
        prod = next(x["name"] for x in o["vdcs"] if x["name"].endswith("PROD-OVDC"))
        vb.add("vcdCatalog", name=f"{code}-catalog", org=org, owner=f"{code}-admin", published=False, shared=False, templates=2, media=1,
               local=True, created=NOW - timedelta(days=500))
        for t, gm in ((f"{code}-ubuntu-24.04", True), (f"{code}-win2022-std", False)):
            vb.add("vcdVAppTemplate", name=t, org=org, catalog=f"{code}-catalog", vdc=prod, status="RESOLVED", storage_policy="Gold - FC",
                   owner=f"{code}-admin", gold_master=gm, published=False, expired=False, created=NOW - timedelta(days=300),
                   updated=NOW - timedelta(days=40))
        vb.add("vcdMedia", name="ubuntu-24.04-live-server-amd64.iso", org=org, catalog=f"{code}-catalog", vdc=prod, size_mib=2_701,
               status="RESOLVED", storage_policy="Silver - FC", owner=f"{code}-admin", media_type="iso", created=NOW - timedelta(days=200))
        if plan.get("named_disk"):
            dbvm = next((v for v in ovms if v["role"] == "db"), ovms[0] if ovms else None)
            vb.add("vcdNamedDisk", name="nimbus-shared-ledger", org=org, vdc=prod, size_mib=524_288, storage_policy="Gold - FC",
                   bus_type="Paravirtual (SCSI)", attached=dbvm is not None, attached_vms=1 if dbvm else 0, shareable=False,
                   sharing_type="None", encrypted=False, datastore=dbvm["ds"] if dbvm else "", owner="nimbus-admin", status="RESOLVED",
                   description="Independent disk for the ledger database")
        # identity
        idp = plan["idp"]
        people = ["admin", "ops1", "ops2", "dev1"]
        for k, u in enumerate(people):
            utype = "INTEGRATED" if (idp == "INTEGRATED" or u == "admin") else idp
            vb.add("vcdUser", org=org, username=f"{code}-{u}", full_name=f"{plan['display']} {u}", enabled=True, provider_type=utype,
                   roles="Organization Administrator" if u == "admin" else "vApp Author", role_from_group=utype != "INTEGRATED" and k > 1,
                   locked=False, stranded=False, deployed_vm_quota=0, stored_vm_quota=0)
        if idp != "INTEGRATED":
            vb.add("vcdGroup", name=f"{code.upper()}-CloudAdmins", org=org, role="Organization Administrator", provider_type=idp, read_only=False)
        for role in ("Organization Administrator", "vApp Author", "vApp User", "Console Access Only"):
            vb.add("vcdRole", org=org, name=role, read_only=False, bundle_key=f"ROLE_{role.upper().replace(' ', '_')}")
        if code == "nimbus":
            vb.add("vcdRole", org=org, name="Network Operator", read_only=False, description="Edge gateway services only")
        nvapps = len({(v["vdc"]["name"], v["vapp"]) for v in ovms})
        vb.add("vcdOrg", name=org, display_name=plan["display"], enabled=True, vdcs=len(o["vdcs"]), catalogs=1, vapps=nvapps,
               running_vms=sum(1 for v in ovms if v["on"]), users=len(people), named_disks=1 if plan.get("named_disk") else 0,
               can_manage_orgs=False, can_publish=False, managed_by="System", classic_tenant=True, deployed_vm_quota=0,
               stored_vm_quota=0, can_publish_catalogs=False, can_publish_externally=False, can_subscribe=True,
               runtime_lease_s=604_800 if code == "acme" else 0, storage_lease_s=2_592_000 if code == "acme" else 0,
               poweroff_at_lease=code == "acme", delete_at_lease=False, template_lease_s=0,
               ldap_mode="CUSTOM" if idp == "LDAP" else "NONE", lockout=True, invalid_logins=5, description=plan["display"], id=o["uuid"])
        for area, setting, value in (("General", "deployedVMQuota", "0"), ("General", "canPublishCatalogs", "false"),
                                     ("vApp lease", "deploymentLeaseSeconds", "604800" if code == "acme" else "0"),
                                     ("Password policy", "accountLockoutEnabled", "true")):
            vb.add("vcdOrgSettings", org=org, area=area, setting=setting, value=value)
    # provider catalog and System users
    vb.add("vcdCatalog", name="ruh-public-catalog", org="System", owner="administrator", published=True, shared=True, templates=4, media=2,
           local=True, created=NOW - timedelta(days=900))
    for u, role in (("administrator", "System Administrator"), ("veat-ro", "Read-Only Provider")):
        vb.add("vcdUser", org="System", username=u, full_name=u, enabled=True, provider_type="INTEGRATED", roles=role,
               role_from_group=False, locked=False, stranded=False)
    vb.add("vcdRole", org="System", name="Read-Only Provider", read_only=False, description="VEAT Collector account")

    # health: what the collector reports for the planted problems
    for alias, msg in (("cell02-https", "expires in 19 day(s)"), ("legacy-ldap-ca", "expired 12 day(s) ago")):
        vb.add("vcdHealth", name=alias, kind="Certificate", message=msg)
    vb.add("vcdHealth", name="BLUEFIN-PROD-OVDC / Gold - FC", kind="Storage policy", org="bluefin-retail", message="93.0% of the limit used")
    vb.add("vcdHealth", name="NIMBUS-TEST-OVDC", kind="Org VDC", org="nimbus-fintech", message="org VDC is disabled")
    for v in vms:
        if v["vdc"]["name"] in VCD_PLAN["NIMBUS"]["expired"]:
            vb.add("vcdHealth", name=v["base"], kind="VM", org=v["o"]["org"], message="lease expired")
    bf = [v for v in vms if v["o"]["code"] == "BLUEFIN"]
    if len(bf) > 2:
        vb.add("vcdHealth", name=bf[2]["base"], kind="VM", org="bluefin-retail", message="not compliant with its VM policy")
    for v in {(x["vdc"]["name"], x["vapp"]) for x in vms if x["vdc"]["name"] in VCD_PLAN["NIMBUS"]["expired"]}:
        vb.add("vcdHealth", name=v[1], kind="vApp", org="nimbus-fintech", message="lease expired")
    vb.add("vcdSite", site="RUH Cloud", version=ver, api_version="39.1", cells=2, vcenters=1, nsx_managers=1, pvdcs=len(pvdcs),
           orgs=len(orgs), vdcs=sum(len(o["vdcs"]) for o in orgs), edges=sum(len(VCD_PLAN[o["code"]]["edges"]) for o in orgs),
           networks=len(net_rows), vapps=vb.n.get("vcdVApp", 0), vms=len(vms), vms_on=len(on), collected_as="veat-ro@System")
    vb.add("vcdMetaData", server="vcd01.cloud.example", version=ver, api_version="39.1", collector_version="1.8.0",
           created=NOW + timedelta(minutes=7), time_zone="Asia/Riyadh", anonymized=False)
    vb.close()
    return {"orgs": len(orgs), "vms": len(vms), "networks": len(net_rows)}


# ---------------------------------------------------------------------------------------------------------------
# VCF Operations (VEAT Collector 1.10.1 `--source vcfops`): a VCF 9 fleet managed from VCF Operations 9.1.1, with
# two instances. ruh-vcf01 (VCF 9.0.1) has the demo vCenter as its management domain, one configured workload
# domain whose vCenter is not in the demo, and one domain not configured in VCF Operations; jed-vcf01 (VCF 9.1.0)
# is degraded, has no full backup and a stale integration, and one removed domain. Planted: Log Management behind
# the fleet, an import that failed, a collector service warning, a node not running, a depot certificate expiring,
# an expired ESX certificate, a failed auto renewal, expired and expiring passwords, a non-compliant policy group;
# since 1.10.1 also the appliances and ESX hosts VCF Operations monitors (an orange NSX Manager, a red host, a host in
# maintenance mode) and the adapter instances (one that cannot reach its target).

# What VEAT Collector 1.10.1 no longer writes (VEAT still reads it from 1.10.0 workbooks).
VCFOPS_LEGACY = {"vcfopsInstance": ("configured_domains",)}
# ESX and vCenter builds of the VCF releases.
VCF_VC_ESX = {"9.1.2.0": ("9.1.2.0.25946533", "9.1.2.0.25946735"), "9.1.1.0": ("9.1.1.0.25714466", "9.1.1.0.25714478"),
              "9.1.0.0": ("9.1.0.0.25370914", "9.1.0.0.25370933"), "9.0.1.0": ("9.0.1.0.24957454", "9.0.1.0.24962180")}
VCF_NSX = {"9.1.2.0": "9.1.2.0.25941190", "9.1.1.0": "9.1.1.0.25691509", "9.1.0.0": "9.1.0.0.25361102", "9.0.1.0": "9.0.1.0.24953718"}

class SchemaBook:
    """A collector workbook whose sheets and headers come from VEAT's own schema (identical to the collector's)."""

    def __init__(self, path: str, tabs, server_col: str, server: str, label=lambda h: h, legacy: dict | None = None):
        """``legacy``: sheet -> column names VEAT still reads from older collectors but the current one no longer writes."""
        self.server, self.server_col, self.label = server, server_col, label
        self.b = Book(path)
        self.cols: dict[str, list] = {}
        for t in tabs:
            cols = tuple(c for c in t.columns if c.name not in (legacy or {}).get(t.sheet, ()))
            self.b.sheet(t.sheet, [label(c.label) for c in cols])
            self.cols[t.sheet] = cols
        self.n: dict[str, int] = {}

    def add(self, sheet: str, **kw):
        cols = self.cols[sheet]
        unknown = set(kw) - {c.name for c in cols}
        assert not unknown, (sheet, unknown)
        kw[self.server_col] = self.server
        self.b.add(sheet, {self.label(c.label): kw.get(c.name, "") for c in cols})
        self.n[sheet] = self.n.get(sheet, 0) + 1

    def close(self):
        self.b.close()


def vcfops_book(path: str, *, seed: int, vcenter: str, hosts: list[dict]) -> dict:
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from veat.rvtools.schema import VCFOPS_TABS  # noqa: PLC0415
    r = random.Random(seed * 7_000_003 + 31)
    uid = lambda: str(uuid.UUID(int=r.getrandbits(128)))  # noqa: E731
    ops = "vcf-ops01.corp.example"
    CERT_WARN, PW_WARN = 30, 14
    # The collector writes the run's warning windows into two vcfopsSite headers.
    ob = SchemaBook(path, VCFOPS_TABS, "ops_server", ops, label=lambda h: h.replace("Certificates expiring within N days", f"Certificates expiring within {CERT_WARN} days")
                    .replace("Passwords expiring within N days", f"Passwords expiring within {PW_WARN} days"), legacy=VCFOPS_LEGACY)
    at = NOW + timedelta(minutes=12)
    BUILD = {"9.0.1.0": "24962180", "9.1.0.0": "25370933", "9.1.1.0": "25714478", "9.1.2.0": "25946540"}
    ver = lambda v: f"{v}.{BUILD[v]}"  # noqa: E731

    instances = [
        dict(name="ruh-vcf01", primary=True, group="RUH", lcm="ruh-sddc-manager.corp.example", vc=vcenter, release="9.0.1.0",
             runtime="ruh-vsp01.corp.example", depot="ruh-depot01.corp.example", status="HEALTHY",
             full="MONDAY,THURSDAY at 02:00", inc="every 60 min", ret="10 backups, 30 days", storage="sftp://backup01.corp.example/vcf",
             integration="vcf-ruh", msg="", collected=at - timedelta(minutes=9), resources=0, group_cert=420, depot_cert=21),
        dict(name="jed-vcf01", primary=False, group="JED", lcm="jed-sddc-manager.corp.example", vc="jed-vcsa-m01.corp.example",
             release="9.1.0.0", runtime="jed-vsp01.corp.example", depot="", status="DEGRADED", full="Off", inc="Off", ret="",
             storage="sftp://backup02.corp.example/vcf", integration="vcf-jed", msg="Collection completed with warnings",
             collected=at - timedelta(days=3, hours=4), resources=0, group_cert=365, depot_cert=None),
    ]
    # domains: (instance, name, vcenter, state, health, hosts)
    mgmt_hosts = [h["name"] for h in hosts if h.get("cluster")]
    # host -> (cluster, ESX version as VCF Operations reports it)
    host_info = {h["name"]: (h["cluster"], f"{h['ver']}.0.{h['build']}") for h in hosts if h.get("cluster")}
    for i in range(1, 9):
        host_info[f"ruh-w01-esx{i:02d}.corp.example"] = ("ruh-w01-cl01" if i <= 4 else "ruh-w01-cl02", VCF_VC_ESX["9.0.1.0"][1])
    for i in range(1, 5):
        host_info[f"jed-m01-esx{i:02d}.corp.example"] = ("jed-m01-cl01", VCF_VC_ESX["9.1.0.0"][1])
    domains = [
        dict(inst="ruh-vcf01", name="ruh-m01", vc=vcenter, state="Configured", health="GREEN", hosts=mgmt_hosts, nsx="ruh-nsxmgr"),
        dict(inst="ruh-vcf01", name="ruh-w01", vc="vcsa-w01.corp.example", state="Configured", health="YELLOW",
             hosts=[f"ruh-w01-esx{i:02d}.corp.example" for i in range(1, 9)], nsx="ruh-w01-nsx"),
        dict(inst="ruh-vcf01", name="", vc="vcsa-w02.corp.example", state="Not configured", health="", hosts=[], nsx=""),
        dict(inst="jed-vcf01", name="jed-m01", vc="jed-vcsa-m01.corp.example", state="Configured", health="GREEN",
             hosts=[f"jed-m01-esx{i:02d}.corp.example" for i in range(1, 5)], nsx="jed-m01-nsx"),
        dict(inst="jed-vcf01", name="", vc="jed-vcsa-w01.corp.example", state="Removed", health="", hosts=[], nsx=""),
    ]
    for dm in domains:
        dm["id"] = uid()
        mgmt = next(i for i in instances if i["name"] == dm["inst"])["vc"]
        dm["type"] = "Management" if dm["vc"] == mgmt else "Workload"

    # ---------------------------------------------------------------- certificates
    certs: list[dict] = []
    # the display names VCF Operations gives appliance types (the collector writes those)
    SHOWN = {"VCF_OPERATIONS": "VCF Operations", "FLEET_COMPONENT": "VCF Management", "VCENTER": "vCenter", "NSX_MANAGER": "NSX Manager",
             "SDDC_MANAGER": "SDDC Manager", "ESX": "ESX"}

    def cert(appliance, fqdn, days, inst="", dom="", comp="", cat="Machine SSL", ca="VMCA", renew="Disabled", fail="", status="Active"):
        certs.append(dict(appliance=SHOWN[appliance], appliance_fqdn=fqdn, instance=inst, domain=dom, vcf_component=comp or appliance,
                          endpoint=f"https://{fqdn}", category=cat, purpose="SERVER", chain_role="LEAF", issued_to_cn=fqdn,
                          issued_to=f"CN={fqdn}, O=corp.example", issued_by="CN=CA, DC=vsphere, DC=local" if ca == "VMCA" else "CN=corp-ROOT-CA, DC=corp, DC=example",
                          san_dns=fqdn, san_ip="", ca_type=ca, status=status, days=days, expires=at + timedelta(days=days),
                          expiry_state="Expired" if days < 0 else "Expiring" if days <= CERT_WARN else "OK",
                          auto_renew=renew, auto_renew_status="FAILED" if fail else ("SUCCEEDED" if renew == "Enabled" else ""),
                          auto_renew_failure=fail, management_level="FLEET" if not inst else "INSTANCE"))
    for fq, comp, d_ in (("vcf-ops01.corp.example", "VCF Operations", 300), ("vcfa01.corp.example", "VCF Automation", 610),
                         ("fleet-lcm01.corp.example", "Fleet Lifecycle", 512), ("ops-logs01.corp.example", "Log Management", 512),
                         ("ops-net01.corp.example", "VCF Operations for networks", 180)):
        cert("VCF_OPERATIONS" if comp == "VCF Operations" else "FLEET_COMPONENT", fq, d_, comp=comp, ca="MICROSOFT", renew="Enabled")
    for dm in domains:
        if dm["state"] != "Configured":
            continue
        inst, dn = dm["inst"], dm["name"]
        vd = {"ruh-m01": 640, "ruh-w01": 44, "jed-m01": 9}[dn]
        cert("VCENTER", dm["vc"], vd, inst, dn, "vCenter", renew="Enabled", fail="Certificate authority did not answer" if dn == "ruh-w01" else "")
        cert("NSX_MANAGER", f"{dm['nsx']}.corp.example", {"ruh-m01": 700, "ruh-w01": 25, "jed-m01": 300}[dn], inst, dn, "NSX Manager", ca="MICROSOFT")
        for k in range(1, 4):
            cert("NSX_MANAGER", f"{dm['nsx']}0{k}.corp.example", 700 - k, inst, dn, "NSX Manager node", ca="MICROSOFT")
        if dm["type"] == "Management":
            lcm = next(i for i in instances if i["name"] == inst)["lcm"]
            cert("SDDC_MANAGER", lcm, 380 if inst == "ruh-vcf01" else 61, inst, dn, "SDDC Manager", ca="MICROSOFT", renew="Enabled")
        for i, h in enumerate(dm["hosts"]):
            days = -12 if (dn == "ruh-m01" and "dmz" in h) else 200 + (i * 37) % 400
            cert("ESX", h, days, inst, dn, "ESX")

    # ---------------------------------------------------------------- passwords
    pws: list[dict] = []

    def pw(appliance, fqdn, user, age, inst="", dom="", account="SYSTEM", cred="SSH", expire=90, status="ACTIVE", managed=""):
        last = at - timedelta(days=age)
        exp = last + timedelta(days=expire) if expire else None
        days = (exp - at).days if exp else None
        if exp and exp < at:
            days = min(-1, int((exp - at).total_seconds() // 86400))
        state = "Expired" if status == "EXPIRED" or (days is not None and days < 0) else "Expiring" if days is not None and days <= PW_WARN else ("OK" if days is not None else "")
        pws.append(dict(appliance=SHOWN[appliance], appliance_fqdn=fqdn, instance=inst, domain=dom, user=user, account_type=account,
                        credential_type=cred, alias=f"{fqdn.split('.')[0]}-{user}", managed_by=managed or fqdn, cluster_account="",
                        status=status, last_changed=last, age_days=age, expires=exp or "", days=days if days is not None else "",
                        expiry_state=state))
    for fq in ("vcf-ops01.corp.example", "vcfa01.corp.example", "fleet-lcm01.corp.example"):
        pw("FLEET_COMPONENT", fq, "root", 20)
        pw("FLEET_COMPONENT", fq, "admin", 20, account="SERVICE", cred="API")
    for dm in domains:
        if dm["state"] != "Configured":
            continue
        inst, dn = dm["inst"], dm["name"]
        pw("VCENTER", dm["vc"], "root", 93 if dn == "jed-m01" else 30, inst, dn)
        pw("VCENTER", dm["vc"], "administrator@vsphere.local", 40, inst, dn, account="USER", cred="SSO", expire=0)
        nsx = f"{dm['nsx']}.corp.example"
        for u, age in (("admin", 35), ("root", 35), ("audit", 80 if dn == "ruh-m01" else 35)):
            pw("NSX_MANAGER", nsx, u, age, inst, dn, account="USER" if u != "root" else "SYSTEM", cred="API" if u != "root" else "SSH")
        if dm["type"] == "Management":
            lcm = next(i for i in instances if i["name"] == inst)["lcm"]
            for u in ("root", "vcf"):
                pw("SDDC_MANAGER", lcm, u, 25, inst, dn)
            pw("SDDC_MANAGER", lcm, "admin@local", 60, inst, dn, account="USER", cred="API", expire=0)
        for i, h in enumerate(dm["hosts"]):
            if dn == "ruh-m01" and i in (1, 2):
                pw("ESX", h, "root", 120, inst, dn, status="EXPIRED", managed=dm["vc"])
            else:
                pw("ESX", h, "root", 10 + (i * 7) % 70, inst, dn, managed=dm["vc"])
    for dm in domains:
        mine_c = [c for c in certs if c["domain"] == dm["name"] and dm["name"]]
        mine_p = [p for p in pws if p["domain"] == dm["name"] and dm["name"]]
        dm["certs"], dm["certs_bad"] = len(mine_c), sum(1 for c in mine_c if c["days"] <= CERT_WARN)
        dm["pws"], dm["pws_bad"] = len(mine_p), sum(1 for p in mine_p if p["expiry_state"] in ("Expired", "Expiring"))

    # ---------------------------------------------------------------- components and services
    comps: list[dict] = []

    def comp(scope, inst, name, typ, version, deployment, size, fqdn, status="Running", nodes=1, runtime="", rtype="", imp="IMPORTED",
             cert_days=None, vc=None):
        cid = uid()
        comps.append(dict(scope=scope, instance=inst, component=name, version=ver(version), type=typ, deployment=deployment, size=size,
                          fqdn=fqdn, status=status, nodes=nodes, vcenter=vc or vcenter, runtime=runtime, runtime_type=rtype,
                          import_status=imp, cert_expires=at + timedelta(days=cert_days) if cert_days is not None else "",
                          cert_days=cert_days if cert_days is not None else "", component_id=cid, source="Fleet Lifecycle", _nodes=[]))
        return comps[-1]
    VSP, OVA = "VCF Services Runtime", "Appliance"
    c = comp("Fleet", "", "VCF Operations", "OPS", "9.1.1.0", OVA, "medium", ops, nodes=3, cert_days=300)
    c["_nodes"] = [("vcf-ops01-n1", "PRIMARY", "Running"), ("vcf-ops01-n2", "REPLICA", "Running"), ("vcf-ops01-n3", "DATA", "Running")]
    c = comp("Fleet", "", "VCF Automation", "VCFA", "9.1.1.0", OVA, "medium", "vcfa01.corp.example", nodes=3, cert_days=610)
    c["_nodes"] = [(f"vcfa01-n{i}", "NODE", "Running") for i in (1, 2, 3)]
    comp("Fleet", "", "VCF Services Runtime", "VSP", "9.1.1.0", OVA, "large", "fleet-vsp01.corp.example", nodes=3, cert_days=500)
    comp("Fleet", "", "Fleet Lifecycle", "VCF_FLEET_LCM", "9.1.1.0", VSP, "small", "fleet-lcm01.corp.example",
         runtime="fleet-vsp01.corp.example", rtype="MANAGEMENT", cert_days=512)
    comp("Fleet", "", "Software Depot", "VCF_FLEET_DEPOT", "9.1.1.0", VSP, "small", "fleet-depot01.corp.example",
         runtime="fleet-vsp01.corp.example", rtype="MANAGEMENT", cert_days=512)
    comp("Fleet", "", "Log Management", "OPS_LOGS", "9.1.0.0", VSP, "medium", "ops-logs01.corp.example",
         runtime="fleet-vsp01.corp.example", rtype="MANAGEMENT", cert_days=512)
    comp("Fleet", "", "Salt RaaS", "SALT_RAAS", "9.1.1.0", VSP, "small", "salt-raas01.corp.example",
         runtime="fleet-vsp01.corp.example", rtype="MANAGEMENT", cert_days=512)
    comp("Fleet", "", "VCF Operations for networks", "OPS_NETWORKS", "9.1.1.0", OVA, "large", "ops-net01.corp.example", cert_days=180)
    comp("Fleet", "", "VCF Operations for networks collector", "OPS_NETWORKS_COLLECTOR", "9.1.1.0", OVA, "medium",
         "ops-net-col01.corp.example", status="Unknown", imp="IMPORT_FAILED")
    for inst in instances:
        rel, n = inst["release"], inst["name"]
        site = n.split("-")[0]
        comp("Instance", n, "SDDC Lifecycle", "VCF_SDDC_LCM", rel, OVA if rel.startswith("9.0") else VSP, "medium", inst["lcm"],
             runtime="" if rel.startswith("9.0") else inst["runtime"], rtype="" if rel.startswith("9.0") else "MANAGEMENT",
             vc=inst["vc"], cert_days=380 if n == "ruh-vcf01" else 61)
        comp("Instance", n, "VCF Services Runtime", "VSP", rel, OVA, "medium", inst["runtime"], nodes=3, vc=inst["vc"], cert_days=400)
        comp("Instance", n, "Salt Master", "SALT", rel, VSP, "small", f"{site}-salt01.corp.example", runtime=inst["runtime"], rtype="MANAGEMENT",
             vc=inst["vc"], cert_days=400)
        c = comp("Instance", n, "VCF Identity Broker", "VIDB", rel, VSP, "small", f"{site}-vidb01.corp.example", runtime=inst["runtime"],
                 rtype="MANAGEMENT", vc=inst["vc"], cert_days=400, nodes=3)
        c["_nodes"] = [(f"{site}-vidb01-n{i}", "NODE", "Degraded" if (n == "jed-vcf01" and i == 3) else "Running") for i in (1, 2, 3)]
        comp("Instance", n, "Real-time Metrics", "VCFMS_METRICS_STORE", rel, VSP, "small", f"{site}-metrics01.corp.example",
             runtime=inst["runtime"], rtype="MANAGEMENT", vc=inst["vc"], cert_days=400)
        comp("Instance", n, "Telemetry", "TELEMETRY_ACCEPTOR", rel, VSP, "small", f"{site}-telemetry01.corp.example",
             runtime=inst["runtime"], rtype="MANAGEMENT", vc=inst["vc"], cert_days=400)
    for cc in comps:
        if not cc["_nodes"]:
            cc["_nodes"] = [(f"{cc['fqdn'].split('.')[0]}-n{i}", "NODE", "Running") for i in range(1, cc["nodes"] + 1)]
        cc["nodes"] = len(cc["_nodes"])
    # what VCF Operations monitors besides Fleet Lifecycle's list: the instance's appliances (Infrastructure Health) and
    # the ESX hosts of the vCenter adapters
    apps: list[dict] = []
    IH = "VCF Operations (Infrastructure Health)"
    for inst in instances:
        apps.append(dict(scope="Instance", instance=inst["name"], component="SDDC Manager", version=ver(inst["release"]), type="SDDC_MANAGER_APP",
                         fqdn=inst["lcm"], status="Data receiving", health="GREEN", source=IH))
    for dm in domains:
        if dm["state"] != "Configured":
            continue
        rel = next(i for i in instances if i["name"] == dm["inst"])["release"]
        dm["release"] = rel
        for name, typ, fq, v, hc in (("vCenter", "VC_APP", dm["vc"], VCF_VC_ESX[rel][0], "GREEN"),
                                     ("NSX Manager", "NSX_T_APP", f"{dm['nsx']}.corp.example", VCF_NSX[rel], "ORANGE" if dm["name"] == "ruh-w01" else "GREEN"),
                                     ("vSAN", "VSAN_APP", dm["vc"], "", "GREEN")):
            apps.append(dict(scope="Instance", instance=dm["inst"], domain=dm["name"], component=name, version=v, type=typ, fqdn=fq,
                             status="Data receiving", health=hc, source=IH))
    esx_rows: list[dict] = []
    for dm in domains:
        for i, h in enumerate(dm["hosts"]):
            cl, v = host_info[h]
            state = "connected, Powered On"
            health = "GREEN"
            if dm["name"] == "ruh-w01" and i == 2:
                health = "RED"
            if dm["name"] == "jed-m01" and i == 3:
                state = "connected, inMaintenance, Powered On"
            esx_rows.append(dict(scope="Instance", instance=dm["inst"], domain=dm["name"], cluster=cl, component="ESX", version=v,
                                 type="HostSystem", fqdn=h, status=state, health=health, vcenter=dm["vc"], source="VCF Operations (vCenter adapter)"))
    for dm in domains:
        hs = [esx_rows[k] for k in range(len(esx_rows)) if esx_rows[k]["domain"] == dm["name"] and dm["name"]]
        dm["clusters"] = ", ".join(sorted({x["cluster"] for x in hs}))
        dm["esx_versions"] = ", ".join(sorted({x["version"] for x in hs}))

    # ---------------------------------------------------------------- sheets
    nodes_n = sum(len(cc["_nodes"]) for cc in comps)
    svc = [cc for cc in comps if cc["deployment"] == VSP]
    adapters = vcfops_adapters(instances, domains, at)
    ob.add("vcfopsSite", version="9.1.1.0", node_status="ONLINE", fleet_version="9.1.1.0", fleet_target="", available_targets="9.1.2.0",
           fleet_up=True, fleet_address="fleet-lcm01.corp.example", integrations=len(instances), adapters=len(adapters),
           adapter_problems=sum(1 for a in adapters if a["message"]), instances=len(instances), domains=len(domains),
           fleet_components=sum(1 for cc in comps if cc["scope"] == "Fleet"), instance_components=sum(1 for cc in comps if cc["scope"] == "Instance") + len(apps),
           mgmt_services=len(svc) + 1, esx_hosts=len(esx_rows), certificates=len(certs), certs_expired=sum(1 for c in certs if c["days"] < 0),
           certs_expiring=sum(1 for c in certs if 0 <= c["days"] <= CERT_WARN), passwords=len(pws),
           pw_expired=sum(1 for p in pws if p["expiry_state"] == "Expired"), pw_expiring=sum(1 for p in pws if p["expiry_state"] == "Expiring"),
           policies=3, roles="Administrator")
    for name, health, det in (("ADMINUI", "OK", ""), ("ANALYTICS", "OK", ""), ("API", "OK", ""), ("CASA", "OK", ""),
                              ("COLLECTOR", "WARNING", "Collector queue is filling up"), ("UI", "OK", ""), ("WATCHDOG", "OK", "")):
        ob.add("vcfopsNodeService", service=name, health=health, details=det, started=at - timedelta(days=11, hours=3),
               uptime_hours=round(11 * 24 + 3, 1), started_by="SYSTEM")
    for inst in instances:
        ds = [dm for dm in domains if dm["inst"] == inst["name"]]
        ob.add("vcfopsInstance", instance=inst["name"], sddc_manager=inst["lcm"], sddc_uuid=uid(), vcf_version=ver(inst["release"]),
               health="GREEN" if inst["status"] == "HEALTHY" else "YELLOW", is_primary=inst["primary"], sddc_group=inst["group"],
               sddc_group_fqdn=f"{inst['group'].lower()}-sddc-group.corp.example", sddc_lcm=inst["lcm"], mgmt_vcenter=inst["vc"],
               runtime=f"{inst['runtime']} (management)", depot=inst["depot"], status=inst["status"], domains=len(ds),
               workload_domains=sum(1 for dm in ds if dm["type"] == "Workload"), integration_collection="Data receiving", full_backup=inst["full"],
               incremental_backup=inst["inc"], backup_retention=inst["ret"], backup_storage=inst["storage"],
               integration=inst["integration"], integration_message=inst["msg"], last_collected=inst["collected"],
               resources_collected=sum(len(dm["hosts"]) + 3 for dm in ds) + 4,
               group_cert_expires=at + timedelta(days=inst["group_cert"]),
               depot_cert_expires=at + timedelta(days=inst["depot_cert"]) if inst["depot_cert"] is not None else "")
    for dm in domains:
        conf = dm["state"] == "Configured"
        ob.add("vcfopsDomain", instance=dm["inst"], domain=dm["name"], type=dm["type"], domain_id=dm["id"], vcenter=dm["vc"],
               nsx=f"{dm['nsx']}.corp.example" if dm["nsx"] else "", vcenter_version=VCF_VC_ESX[dm["release"]][0] if conf else "",
               nsx_version=VCF_NSX[dm["release"]] if conf else "", principal_storage="vSAN" if conf else "",
               mgmt_sso=(dm["type"] == "Management") if conf else "", cluster_names=dm["clusters"],
               esx_hosts=len(dm["hosts"]) if conf else "", esx_version_list=dm["esx_versions"], vcf_state="ACTIVE" if conf else "",
               state=dm["state"], health=dm["health"], collection_status="Data receiving" if conf else "",
               certificates=dm["certs"], certs_bad=dm["certs_bad"], passwords=dm["pws"], pw_bad=dm["pws_bad"])
    for cc in comps + apps + esx_rows:
        ob.add("vcfopsComponent", **{k: v for k, v in cc.items() if not k.startswith("_")})
        for nname, ntype, nst in cc.get("_nodes", ()):
            ob.add("vcfopsComponentNode", component=cc["component"], node=nname, instance=cc["instance"], node_type=ntype,
                   fqdn=f"{nname}.corp.example", ip=f"10.20.40.{10 + ob.n.get('vcfopsComponentNode', 0)}", version=cc["version"],
                   size=cc["size"], status=nst)
    for cc in svc:
        ob.add("vcfopsMgmtService", scope=cc["scope"], instance=cc["instance"], service=cc["component"], version=cc["version"],
               type=cc["type"], runtime=cc["runtime"], cluster_type="MANAGEMENT", health="GREEN", collection_status="Data receiving",
               status=cc["status"], parts=f"{cc['type'].lower().replace('_', '-')}-service, {cc['type'].lower().replace('_', '-')}-db",
               fqdn=cc["fqdn"], registered=True, endpoint=cc["fqdn"], cert_subject=f"CN={cc['fqdn']}", cert_expires=cc["cert_expires"],
               cert_days=cc["cert_days"], source="VCF Operations (Management Services)")
    ob.add("vcfopsMgmtService", scope="", instance="", service="License Server", version="9.1.1.0", type="LICENSE_SERVER",
           status="", fqdn="license01.corp.example", runtime="", registered=True, endpoint="license01.corp.example:8443/license",
           cert_subject="CN=license01.corp.example", cert_expires=at + timedelta(days=17), cert_days=17, source="VCF Operations (registered service)")
    REL = [("OPS", "VCF Operations", "FLEET_LCM"), ("VCFA", "VCF Automation", "FLEET_LCM"), ("OPS_LOGS", "Log Management", "FLEET_LCM"),
           ("OPS_NETWORKS", "VCF Operations for networks", "FLEET_LCM"), ("VCF_FLEET_LCM", "Fleet Lifecycle", "FLEET_LCM"),
           ("VCF_FLEET_DEPOT", "Software Depot", "FLEET_LCM"), ("SALT_RAAS", "Salt RaaS", "FLEET_LCM"), ("VSP", "VCF Services Runtime", "FLEET_LCM"),
           ("VCF_SDDC_LCM", "SDDC Lifecycle", "SDDC_LCM"), ("SALT", "Salt Master", "SDDC_LCM"), ("VIDB", "VCF Identity Broker", "SDDC_LCM"),
           ("VCENTER", "vCenter", "SDDC_LCM"), ("NSX_T_MANAGER", "NSX", "SDDC_LCM"), ("ESX_HOST", "ESX", "SDDC_LCM")]
    VC_ESX = VCF_VC_ESX
    for rel in ("9.1.2.0", "9.1.1.0", "9.1.0.0", "9.0.1.0"):
        for typ, pub, by in REL:
            v = VC_ESX[rel][0] if typ == "VCENTER" else VC_ESX[rel][1] if typ == "ESX_HOST" else ver(rel)
            ob.add("vcfopsReleaseVersion", release=rel, component=pub, type=typ, lifecycle_by=by, versions=v)
    certs.sort(key=lambda c: (c["days"], c["appliance_fqdn"], c["issued_to_cn"]))
    for c in certs:
        ob.add("vcfopsCertificate", **c)
    ob.add("vcfopsCertAuthority", type="Microsoft", server_url="https://ca01.corp.example/certsrv", template="VMware-WebServer",
           auth="Basic", common_name="corp-ROOT-CA", organization="Corp", org_unit="IT", locality="Riyadh", state="Riyadh", country="SA")
    ob.add("vcfopsCertAuthority", type="OpenSSL", common_name="VCF OpenSSL CA", organization="Corp", org_unit="VCF", locality="Jeddah",
           state="Makkah", country="SA")
    pws.sort(key=lambda p: (p["days"] if p["days"] != "" else 10**9, p["appliance_fqdn"], p["user"]))
    for p in pws:
        ob.add("vcfopsPassword", **p)
    for pol, fleet, exp in (("Fleet default", True, 90), ("ESX hosts", False, 90), ("Service accounts", False, 0)):
        ob.add("vcfopsPasswordPolicy", policy=pol, fleet_wide=fleet, min_length=15, min_lower=1, min_upper=1, min_numeric=1,
               min_special=1, history=5, expiration_days=exp or "", warning_days=14 if exp else "", lockout_failures=5,
               lockout_period_s=900, failure_interval_s=900, created=at - timedelta(days=200), updated=at - timedelta(days=40),
               policy_id=uid())
    for lvl, grp, fq, pol, comp_ in (("Fleet", "Fleet management", "fleet-lcm01.corp.example", "Fleet default", "COMPLIANT"),
                                     ("Instance", "ruh-vcf01", "ruh-sddc-manager.corp.example", "Fleet default", "COMPLIANT"),
                                     ("Instance", "jed-vcf01", "jed-sddc-manager.corp.example", "Fleet default", "NON_COMPLIANT")):
        ob.add("vcfopsPolicyCompliance", level=lvl, component_group=grp, fqdn=fq, policy=pol, compliance=comp_,
               checked=at - timedelta(hours=6), last_task="COMPLIANCE_CHECK")
    for comp_, res, fq, typ, st in (("vCenter", "jed-vcsa-m01", "jed-vcsa-m01.corp.example", "VCENTER", "NON_COMPLIANT"),
                                    ("NSX Manager", "jed-m01-nsx", "jed-m01-nsx.corp.example", "NSX_MANAGER", "COMPLIANT"),
                                    ("SDDC Manager", "jed-sddc-manager", "jed-sddc-manager.corp.example", "SDDC_MANAGER", "COMPLIANT"),
                                    ("vCenter", "vcsa01", vcenter, "VCENTER", "COMPLIANT")):
        ob.add("vcfopsPolicyComponent", component=comp_, resource=res, fqdn=fq, resource_type=typ, compliance=st,
               checked=at - timedelta(hours=6), clustered=False, current="maxDays=90, minLength=12" if st != "COMPLIANT" else "maxDays=90, minLength=15",
               desired="maxDays=90, minLength=15")
    for a in adapters:
        ob.add("vcfopsAdapterInstance", **a)
    # the VCF integration's inventory
    for inst in instances:
        ob.add("vcfopsInventory", resource_kind="VCFInstance", name=inst["name"], health="YELLOW" if inst["status"] != "HEALTHY" else "GREEN",
               health_score=50.0 if inst["status"] != "HEALTHY" else 100.0, state="STARTED", collection_status="DATA_RECEIVING",
               integration=inst["integration"], identifiers=f"SDDCManager_Hostname={inst['lcm']}", adapter_kind="VcfAdapter",
               created=at - timedelta(days=150))
    for dm in domains:
        if not dm["name"]:
            continue
        ob.add("vcfopsInventory", resource_kind="VCFDomain", name=dm["name"], health=dm["health"], health_score=100.0 if dm["health"] == "GREEN" else 75.0,
               state="STARTED", collection_status="DATA_RECEIVING", integration="vcf-ruh" if dm["inst"].startswith("ruh") else "vcf-jed",
               identifiers=f"DomainId={dm['id']}", adapter_kind="VcfAdapter", created=at - timedelta(days=150))
        for k, v in (("summary|type", dm["type"].upper()), ("summary|vcenter", dm["vc"]), ("summary|hostCount", str(len(dm["hosts"])))):
            ob.add("vcfopsProperty", resource_kind="VCFDomain", resource=dm["name"], property=k, value=v)
    # vcfopsHealth: what the collector reports for the planted conditions
    for name, kind, inst, msg in [
            ("COLLECTOR", "VCF Operations service", "", "health WARNING Collector queue is filling up"),
            ("jed-sddc-manager.corp.example", "SDDC Lifecycle", "jed-vcf01", "status DEGRADED"),
            ("jed-vcf01", "VCF instance", "jed-vcf01", "no scheduled full backup of the management components"),
            ("vcf-jed", "VCF integration", "jed-vcf01", "last collection 3 days ago"),
            ("ruh-vcf01", "Software depot certificate", "ruh-vcf01", "certificate expires in 21 days"),
            (domains[2]["id"], "Domain", "ruh-vcf01", "not configured in VCF Operations (vcsa-w02.corp.example)"),
            (domains[4]["id"], "Domain", "jed-vcf01", "removed in VCF Operations (jed-vcsa-w01.corp.example)"),
            ("VCF Operations for networks collector", "Component", "", "status Unknown"),
            ("VCF Operations for networks collector", "Component", "", "import failed"),
            ("jed-vidb01-n3", "Component node", "jed-vcf01", "VCF Identity Broker: status Degraded"),
            ("License Server", "Management service certificate", "", "certificate expires in 17 days"),
            ("jed-metrics01.corp.example", "Adapter instance", "jed-vcf01", "Real-time Metrics Adapter: Unable to connect to real-time metrics component"),
            ("NSX Manager", "Component", "ruh-vcf01", "health orange in VCF Operations (ruh-w01-nsx.corp.example)"),
            ("ruh-w01-esx03.corp.example", "ESX host", "ruh-vcf01", "health red in VCF Operations"),
            ("jed-m01-esx04.corp.example", "ESX host", "jed-vcf01", "in maintenance mode")]:
        ob.add("vcfopsHealth", name=name, kind=kind, instance=inst, message=msg)
    for c in certs:
        if c["days"] <= CERT_WARN:
            what = f"Machine SSL certificate {c['issued_to_cn']}"
            ob.add("vcfopsHealth", name=c["appliance_fqdn"], kind="Certificate", instance=c["instance"],
                   message=f"{what} expired {-c['days']} days ago" if c["days"] < 0 else f"{what} expires in {c['days']} days")
        if c["auto_renew_failure"]:
            ob.add("vcfopsHealth", name=c["appliance_fqdn"], kind="Certificate", instance=c["instance"],
                   message=f"Machine SSL certificate {c['issued_to_cn']}: auto renew failed: {c['auto_renew_failure']}")
    for p in pws:
        if p["expiry_state"] in ("Expired", "Expiring"):
            msg = f"password of {p['user']} expired" if p["expiry_state"] == "Expired" else f"password of {p['user']} expires in {p['days']} days"
            ob.add("vcfopsHealth", name=p["appliance_fqdn"], kind="Password", instance=p["instance"], message=msg)
    ob.add("vcfopsHealth", name="jed-vcf01", kind="Password policy", instance="", message="non-compliant with policy Fleet default")
    ob.add("vcfopsHealth", name="jed-vcsa-m01.corp.example", kind="Password policy", instance="", message="vCenter: non-compliant")
    # VEAT Collector 1.11: collectors and cloud proxies, management packs, licenses, auth sources, outbound plugins, policies
    for name, host, state, local, groups in (("vRealize Operations Manager Collector-ruh-vcfops01", "ruh-vcfops01.corp.example", "UP", True, "Default collector group"),
                                             ("ruh-cp01", "ruh-cp01.corp.example", "UP", False, "ruh-proxies"),
                                             ("jed-cp01", "jed-cp01.corp.example", "DOWN", False, "jed-proxies")):
        ob.add("vcfopsCollector", collector=name, host=host, state=state, version="9.1.1.0", local_analytics_node=local,
               last_heartbeat=at - timedelta(minutes=2 if state == "UP" else 2900), collector_groups=groups, id=str(uuid.uuid5(uuid.NAMESPACE_DNS, name)))
    for name, ver, kinds in (("VMware vSphere", "9.1.1.0", "VMWARE"), ("VMware NSX", "9.1.1.0", "NSXTAdapter"), ("VMware vSAN", "9.1.1.0", "VirtualAndPhysicalSANAdapter"),
                             ("VMware Cloud Foundation", "9.1.1.0", "VcfAdapter"), ("VCF Operations for logs", "9.1.1.0", "LogInsightAdapter"),
                             ("Service Discovery", "9.1.0.0", "ServiceDiscoveryAdapter")):
        ob.add("vcfopsSolution", solution=name, version=ver, vendor="Broadcom", adapter_kinds=kinds, description="", id=kinds)
    ob.add("vcfopsLicense", license_key="*****-*****-*****-*****-4KQ2M", edition="VMware Cloud Foundation", capacity="512 cores", usage="384 cores",
           expiry=at + timedelta(days=340), solution="VCF Operations")
    ob.add("vcfopsAuthSource", source="corp.example", type="ACTIVE_DIRECTORY", host="dc01.corp.example", base_dn="DC=corp,DC=example", id=str(uuid.uuid5(uuid.NAMESPACE_DNS, "auth")))
    ob.add("vcfopsAuthSource", source="VCF Identity Broker", type="VIDB", host="ruh-vidb.corp.example", base_dn="", id=str(uuid.uuid5(uuid.NAMESPACE_DNS, "vidb")))
    ob.add("vcfopsOutbound", plugin="SMTP alerts", type="StandardEmailPlugin", enabled=True, settings="host=smtp.corp.example; port=25; sender=vcf-ops@corp.example")
    ob.add("vcfopsOutbound", plugin="SIEM syslog", type="LogInsightPlugin", enabled=True, settings="host=siem01.corp.example; port=514")
    ob.add("vcfopsOutbound", plugin="Service desk webhook", type="WebhookPlugin", enabled=False, settings="url=https://itsm.corp.example/api/events")
    ob.add("vcfopsPolicy", policy="vSphere Solution's Default Policy", default=True, description="Default policy", last_modified=at - timedelta(days=120), id="pol-default")
    ob.add("vcfopsPolicy", policy="Production clusters", default=False, description="Tighter thresholds for RUH-PROD", last_modified=at - timedelta(days=30), id="pol-prod")
    ob.add("vcfopsMetaData", version="9.1.1.0", collector_version="1.11.0", created=at, time_zone="Asia/Riyadh", anonymized=False,
           cert_warn_days=CERT_WARN, password_warn_days=PW_WARN)
    ob.close()
    return {"instances": len(instances), "domains": len(domains), "components": len(comps) + len(apps), "hosts": len(esx_rows),
            "nodes": nodes_n, "certificates": len(certs), "passwords": len(pws), "adapters": len(adapters)}


def vcfops_adapters(instances: list[dict], domains: list[dict], at: datetime) -> list[dict]:
    """vcfopsAdapterInstance (VEAT Collector 1.10.1): what VCF Operations monitors. jed's VCF integration has not collected
    for three days, and its Real-time Metrics adapter cannot reach its target."""
    rows = []

    def add(kind_name, kind, name, target, inst, minutes, msg="", res=40, metrics=2400):
        rows.append(dict(adapter_type=kind_name, name=name, target=target, instance=inst, collector="vcf-ops01-cp01",
                         last_collected=at - timedelta(minutes=minutes), minutes_since=minutes, resources=res, metrics=metrics,
                         message=msg, adapter_kind=kind, adapter_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{kind}:{name}"))))
    add("VCF Operations Adapter", "vCenter Operations Adapter", "VCF Operations Adapter (vcf-ops01)", "", "", 3, res=60, metrics=9000)
    add("Infrastructure Health", "VMWARE_INFRA_HEALTH", "Infrastructure Health Adapter (vcf-ops01)", "", "", 4, res=120)
    for inst in instances:
        stale = inst["collected"] < at - timedelta(days=1)
        add("VMware Cloud Foundation", "VcfAdapter", inst["integration"], inst["lcm"], inst["name"],
            int((at - inst["collected"]).total_seconds() // 60), res=20 if stale else 30)
        site = inst["name"].split("-")[0]
        add("VCF Management Services Adapter", "VMSP", inst["runtime"], inst["runtime"], inst["name"], 5, res=50)
        add("Real-time Metrics Adapter", "VCF_OBS_DATA_PLATFORM", f"{site}-metrics01.corp.example", f"{site}-metrics01.corp.example", inst["name"], 5,
            msg="Unable to connect to real-time metrics component" if site == "jed" else "", res=0 if site == "jed" else 12)
    for dm in domains:
        if dm["state"] != "Configured":
            continue
        add("vCenter", "VMWARE", dm["vc"], dm["vc"], dm["inst"], 5, res=400)
        add("NSX", "NSXTAdapter", f"{dm['nsx']}.corp.example", f"{dm['nsx']}.corp.example", dm["inst"], 5, res=200)
        add("vSAN Adapter", "VirtualAndPhysicalSANAdapter", f"{dm['vc']} - vSAN", dm["vc"], dm["inst"], 5, res=45)
    return rows



def vcfops_lab_book(path: str) -> dict:
    """A VEAT Collector 1.10.1 VCF Operations workbook shaped like a real VCF Operations 9.1.1 lab (names invented): one
    instance with only its management domain, Fleet Lifecycle up but failing every read (no release list, no deployed
    components or SDDC Lifecycle details from it), the instance, domain, appliances, registered services, management
    services and ESX hosts from VCF Operations' own inventory, adapters that cannot reach their targets, red and
    orange hosts and appliances, one ESX host without a cluster, and certificate and password samples."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from veat.rvtools.schema import VCFOPS_TABS  # noqa: PLC0415
    ops = "ops-lab.corp.example"
    ob = SchemaBook(path, VCFOPS_TABS, "ops_server", ops, label=lambda h: h.replace("within N days", "within 30 days" if "Certificates" in h else "within 14 days"),
                    legacy=VCFOPS_LEGACY)
    at = NOW + timedelta(minutes=7)
    inst, sddc, vc, nsx, dom = "lab-vcf01", "lab-sddc.corp.example", "lab-vc01.corp.example", "lab-nsx.corp.example", "lab-m01"
    rt_m, rt_c, fleet = "lab-runtime.corp.example", "lab-runtime-c.corp.example", "lab-fleet.corp.example"
    errors = ("versions: HTTP 500 Internal Server Error for service fleet-upgrade-service. (Could not open JPA EntityManager for transaction); "
              "SDDC lifecycle services: HTTP 500 Internal Server Error for service Fleet Build. (Could not open JPA EntityManager for transaction); "
              "deployed components: HTTP 500 Unexpected exception occurred while querying components. Cause: Connection refused; "
              "release versions: HTTP 500 Failed to retrieve release versions.")
    hosts = [(f"lab-esx{i:02d}.corp.example", cl, hc) for i, (cl, hc) in enumerate(
        [("lab-m01-cl01", "GREEN"), ("lab-m01-cl01", "RED"), ("lab-m01-cl01", "GREEN"), ("lab-m01-cl01", "GREEN"),
         ("lab-m01-cl02", "ORANGE"), ("lab-m01-cl02", "ORANGE"), ("lab-m01-cl03", "GREEN"), ("lab-m01-cl03", "RED"), ("", "GREEN")], 1)]
    esx = "9.1.1.1.25714478"
    comps = [  # (scope, instance, domain, component, version, type, fqdn, status, health, source)
        ("Instance", inst, dom, "NSX Manager", "9.1.1.0.25691509", "NSX_T_APP", nsx, "Data receiving", "ORANGE", "VCF Operations (Infrastructure Health)"),
        ("Instance", inst, "", "SDDC Manager", "9.1.1.0.25713928", "SDDC_MANAGER_APP", sddc, "Data receiving", "GREEN", "VCF Operations (Infrastructure Health)"),
        ("Instance", inst, dom, "vCenter", "9.1.1.0.25712839", "VC_APP", vc, "Data receiving", "GREEN", "VCF Operations (Infrastructure Health)"),
        ("Instance", inst, dom, "vSAN", "", "VSAN_APP", vc, "Data receiving", "GREEN", "VCF Operations (Infrastructure Health)"),
        ("Fleet", "", "", "Fleet Lifecycle", "9.1.1.0.25713934", "VCF_FLEET_LCM", fleet, "", "", "VCF Operations (registered service)"),
        ("Instance", inst, "", "Real-time Metrics", "9.1.1.0.25679622", "VCF_VODAP", "lab-instance.corp.example", "", "", "VCF Operations (registered service)"),
        ("Fleet", "", "", "Salt RaaS", "9.1.1.0.25679895", "VCF_SALT_RAAS", fleet, "", "", "VCF Operations (registered service)"),
        ("Fleet", "", "", "Software Depot", "9.1.1.0.25713941", "VCF_FDS", fleet, "", "", "VCF Operations (registered service)"),
        ("Fleet", "", "", "VCF Automation", "9.1.1.0.25714559", "VCFA", "lab-vcfa.corp.example", "", "", "VCF Operations (registered service)"),
        ("Fleet", "", "", "VCF Operations", "9.1.1.0", "ARIA_OPS_APP", ops, "Data receiving", "RED", "VCF Operations (Infrastructure Health)"),
        ("Fleet", "", "", "VCF Operations for logs", "9.1.1.0.25679624", "VCF_OPS_LI", "lab-logs.corp.example", "", "GREEN", "VCF Operations (registered service)"),
        ("Fleet", "", "", "VCF Operations for networks", "9.1.1.0.25682214", "VCF_OPS_NI", "10.0.20.13", "", "RED", "VCF Operations (registered service)"),
        ("Instance", inst, "", "VCF Services Runtime", "9.1.1.0.25714471", "VCF_VSP", rt_m, "", "", "VCF Operations (registered service)"),
        ("Instance", inst, "", "VCF Services Runtime", "9.1.1.0.25714559", "VCF_VSP", rt_c, "", "", "VCF Operations (registered service)"),
        ("Instance", inst, "", "VCF Services Runtime identity service", "9.1.1.0.25714471", "VCF_VSP_IS", rt_m, "", "", "VCF Operations (registered service)"),
        ("Instance", inst, "", "VCF Services Runtime identity service", "9.1.1.0.25714559", "VCF_VSP_IS", rt_c, "", "", "VCF Operations (registered service)"),
    ]
    ob.add("vcfopsSite", version="9.1.1.0", node_status="ONLINE", fleet_version="9.1.1.0.25713934", fleet_up=True,
           fleet_address=f"https://{fleet}/fleet-lcm", fleet_errors=errors, integrations=1, adapters=10, adapter_problems=4, instances=1, domains=1,
           fleet_components=0, instance_components=0, mgmt_services=16, esx_hosts=len(hosts), certificates=5, certs_expired=0, certs_expiring=0,
           passwords=5, pw_expired=1, pw_expiring=0, policies=1, roles="Administrator")
    for name in ("ADMINUI", "ANALYTICS", "API", "CASA", "COLLECTOR", "UI", "WATCHDOG"):
        ob.add("vcfopsNodeService", service=name, health="OK", started=at - timedelta(days=3), uptime_hours=72.0, started_by="SYSTEM")
    ob.add("vcfopsInstance", instance=inst, sddc_manager=sddc, sddc_uuid="539cf05c-0000-48e9-a7db-32e7642df088", vcf_version="9.1.1.0.25713928",
           health="GREEN", mgmt_vcenter=vc, domains=1, workload_domains=0, runtime=f"{rt_m}, {rt_c} (consumption)", integration=inst,
           integration_collection="Data receiving", last_collected=at - timedelta(minutes=4), resources_collected=3)
    ob.add("vcfopsDomain", instance=inst, domain=dom, type="Management", domain_id="1577e1ea-95fa-4ad4-ba59-ced62ac77e00", vcenter=vc, nsx=nsx,
           vcenter_version="9.1.1.0.25712839", nsx_version="9.1.1.0.25691509", principal_storage="vSAN", mgmt_sso=True,
           cluster_names="lab-m01-cl01, lab-m01-cl02, lab-m01-cl03", esx_hosts=len(hosts), esx_version_list=esx, vcf_state="ACTIVE",
           state="Configured", health="GREEN", collection_status="Data receiving", certificates=1, certs_bad=0, passwords=4, pw_bad=1)
    for sc, i_, d_, comp, v, t, fq, st, hc, src in comps:
        ob.add("vcfopsComponent", scope=sc, instance=i_, domain=d_, component=comp, version=v, type=t, fqdn=fq, status=st, health=hc, source=src)
    for h, cl, hc in hosts:
        ob.add("vcfopsComponent", scope="Instance", instance=inst, domain=dom, cluster=cl, component="ESX", version=esx, type="HostSystem", fqdn=h,
               status="connected, Powered On", health=hc, vcenter=vc, source="VCF Operations (vCenter adapter)")
    for sc, svc_, t, rt, ctype, reg in (("Fleet", "Fleet Lifecycle", "vcf-fleet-lcm", rt_m, "Management", True), ("Fleet", "Log Management", "ops-logs", rt_m, "Management", False),
                                        ("Fleet", "Salt RaaS", "salt-raas", rt_m, "Management", True), ("Fleet", "Software Depot", "vcf-fleet-depot", rt_m, "Management", True),
                                        ("Instance", "Real-time Metrics", "vcf-obs-data-platform", rt_m, "Management", True),
                                        ("Instance", "SDDC Lifecycle", "vcf-sddc-lcm", rt_m, "Management", False), ("Instance", "Salt Master", "salt", rt_m, "Management", False),
                                        ("Instance", "Telemetry", "telemetry-acceptor", rt_m, "Management", False),
                                        ("Instance", "VCF Identity Broker", "vidb", rt_m, "Management", False),
                                        ("Instance", "VCF Services Runtime", "vsp", rt_c, "Consumption", True), ("Instance", "VCF Services Runtime", "vsp", rt_m, "Management", True)):
        ob.add("vcfopsMgmtService", scope=sc, instance=inst if sc == "Instance" else "", service=svc_, version="9.1.1.0.25713934" if reg else "", type=t,
               runtime=rt, cluster_type=ctype, health="GREY", collection_status="No data receiving", parts=f"{t}-service, {t}-db",
               fqdn=fleet if reg and sc == "Fleet" else (rt if reg else ""), registered=reg, endpoint=fleet if reg else "",
               cert_expires=at + timedelta(days=551) if reg else "", cert_days=551 if reg else "", source="VCF Operations (Management Services)")
    for svc_, t, fq in (("VCF Operations for logs", "VCF_OPS_LI", "lab-logs.corp.example"), ("VCF Services Runtime identity service", "VCF_VSP_IS", rt_m),
                        ("VCF Services Runtime identity service", "VCF_VSP_IS", rt_c), ("VCF Automation", "VCFA", "lab-vcfa.corp.example"),
                        ("VCF Operations for networks", "VCF_OPS_NI", "10.0.20.13")):
        ob.add("vcfopsMgmtService", scope="Fleet" if "identity" not in svc_ else "Instance", instance=inst if "identity" in svc_ else "", service=svc_,
               version="9.1.1.0.25714471", type=t, fqdn=fq, registered=True, endpoint=fq, cert_expires=at + timedelta(days=551), cert_days=551,
               source="VCF Operations (registered service)")
    for app, fq, days, inst_, dom_ in (("VCF Operations", ops, 370, "", ""), ("VCF Operations Cloud Proxy", "lab-cp.corp.example", 1619, "", ""),
                                       ("ESX", "lab-esx03.corp.example", 2840, inst, dom), ("vCenter", vc, 600, inst, dom), ("NSX Manager", nsx, 640, inst, dom)):
        ob.add("vcfopsCertificate", appliance=app, appliance_fqdn=fq, instance=inst_, domain=dom_, category="TLS Certificate", issued_to_cn=fq,
               issued_by="CN=lab-CA", ca_type="MSCA", status="Active", days=days, expires=at + timedelta(days=days), expiry_state="OK", auto_renew="Deactivated")
    for app, fq, user, st, age, days, state in (("NSX Edge", "lab-edge03.corp.example", "audit", "EXPIRED", 187, -97, "Expired"),
                                                ("VCF Operations", ops, "admin", "ACTIVE", "", "", "No expiry date"),
                                                ("vCenter", vc, "administrator@vsphere.local", "ACTIVE", 807, "", "No expiry date"),
                                                ("NSX Manager", nsx, "admin", "ACTIVE", 60, 30, "OK"), ("SDDC Manager", sddc, "vcf", "ACTIVE", 20, 70, "OK")):
        ob.add("vcfopsPassword", appliance=app, appliance_fqdn=fq, instance=inst if app not in ("VCF Operations",) else "",
               domain=dom if app not in ("VCF Operations", "SDDC Manager") else "", user=user, account_type="USER", status=st,
               last_changed=at - timedelta(days=age) if age != "" else "", age_days=age, expires=at + timedelta(days=days) if days != "" else "",
               days=days, expiry_state=state)
    ob.add("vcfopsCertAuthority", type="Microsoft CA", server_url="https://lab-ca.corp.example/certsrv", template="VMware")
    ob.add("vcfopsPasswordPolicy", policy="Default", fleet_wide=True, min_length=15, expiration_days=90, warning_days=15)
    for kind, kname, name, target, inst_, msg in (
            ("VcfAdapter", "VMware Cloud Foundation", inst, sddc, inst, ""),
            ("VMWARE", "vCenter", vc, vc, inst, ""), ("NSXTAdapter", "NSX", nsx, nsx, inst, ""),
            ("VirtualAndPhysicalSANAdapter", "vSAN Adapter", f"{vc} - vSAN", vc, inst, ""),
            ("VMSP", "VCF Management Services Adapter", rt_m, rt_m, inst, "Error occurred while collecting inventory resources. Check adapter logs for more details."),
            ("VMSP", "VCF Management Services Adapter", rt_c, rt_c, inst, "Failed to connect REST Endpoint : NoRouteToHostException - No route to host"),
            ("VCF_OBS_DATA_PLATFORM", "Real-time Metrics Adapter", "lab-instance.corp.example", "lab-instance.corp.example", inst, "Unable to connect to real-time metrics component"),
            ("NETWORK_INSIGHT", "Networks Adapter", "VCF OPS NI", "10.0.20.13", "", "Data collection failed. Please check adapter logs for more information."),
            ("VMWARE_INFRA_HEALTH", "Infrastructure Health", "Infrastructure Health Adapter (ops-lab)", "", "", ""),
            ("vCenter Operations Adapter", "VCF Operations Adapter", "VCF Operations Adapter (ops-lab)", "", "", "")):
        ob.add("vcfopsAdapterInstance", adapter_type=kname, name=name, target=target, instance=inst_, collector="ops-lab",
               last_collected=at - timedelta(minutes=5), minutes_since=5, resources=10, metrics=500, message=msg, adapter_kind=kind,
               adapter_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"lab:{kind}:{name}")))
    ob.add("vcfopsInventory", resource_kind="VCFDomain", name=dom, health="GREEN", health_score=100.0, state="STARTED",
           collection_status="DATA_RECEIVING", integration=inst, identifiers=f"VcfDomainId=1577e1ea-95fa-4ad4-ba59-ced62ac77e00, VcUrl={vc}",
           adapter_kind="VcfAdapter", created=at - timedelta(days=30))
    ob.add("vcfopsProperty", resource_kind="VCFDomain", resource=dom, property="configuration|DomainState", value="ACTIVE")
    for name, kind, msg in (("NSX Manager", "Component", f"health orange in VCF Operations ({nsx})"), ("lab-esx02.corp.example", "ESX host", "health red in VCF Operations"),
                            ("lab-edge03.corp.example", "Password", "password of audit expired 97 days ago")):
        ob.add("vcfopsHealth", name=name, kind=kind, instance=inst, message=msg)
    ob.add("vcfopsMetaData", version="9.1.1.0", collector_version="1.10.1", created=at, time_zone="Asia/Riyadh", anonymized=False,
           cert_warn_days=30, password_warn_days=14)
    ob.close()
    return {"components": len(comps), "hosts": len(hosts)}

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("output")
    ap.add_argument("--vms", type=int, default=1500)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--vcenter", default="vcsa01.corp.example")
    ap.add_argument("--prefix", default="", help="cluster name prefix, to simulate a second vCenter")
    ap.add_argument("--collector", action="store_true", help="write it as VEAT Collector does, with Supervisor sheets")
    ap.add_argument("--vpc", action="store_true", help="VEAT Collector export of a vCenter 9.0 with NSX VPC networking")
    ap.add_argument("--vcd", metavar="PATH", help="also write the VEAT Collector Cloud Director workbook of the VCD tenants")
    ap.add_argument("--vcfops", metavar="PATH", help="also write the VEAT Collector VCF Operations workbook of a VCF 9 fleet")
    args = ap.parse_args()
    print(build(args.output, args.vms, args.seed, args.vcenter, args.prefix, args.collector, args.vpc, args.vcd, args.vcfops))


if __name__ == "__main__":
    main()
