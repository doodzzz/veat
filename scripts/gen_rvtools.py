#!/usr/bin/env python3
"""Generate a realistic synthetic RVTools 4.x export for demos, tests and benchmarks.

The estate mixes hardware generations, ESXi releases and deliberate defects so that
every VEAT rule has something to find. Output is deterministic for a given seed.

    python scripts/gen_rvtools.py out.xlsx --vms 1500
    python scripts/gen_rvtools.py big.xlsx --vms 20000 --seed 7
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


def wchoice(rng, items):
    return rng.choices(items, weights=[i[-2] for i in items], k=1)[0]


def build(path: str, n_vms: int, seed: int, vcenter: str, prefix: str = "") -> dict:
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
                      "Memory Tiering Type", "Memory usage %", "Console", "# NICs", "# HBAs", "# VMs total", "# VMs",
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
    b.sheet("vNIC", ["Host", "Datacenter", "Cluster", "Network Device", "Driver", "Speed", "Duplex", "MAC", "Switch",
                     "Uplink port", "PCI", "WakeOn"] + TAIL)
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
    b.sheet("vMetaData", ["RVTools major version", "RVTools version", "xlsx version", "Server", "ExecutionTime"])

    b.add("vSource", {"Name": "VMware vCenter Server", "OS type": "linux-x64", "API type": "VirtualCenter",
                      "API version": "8.0.3.0", "Version": "8.0.3", "Patch level": "00600", "Build": "24853646",
                      "Fullname": "VMware vCenter Server 8.0.3 build-24853646", "Product name": "VMware VirtualCenter Server",
                      "Product version": "8.0", "Product line": "vpx", "Vendor": "VMware, Inc.", **tail})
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
            "CPU usage %": 0 if h["maint"] else h["cpu_pct"], "# Memory": h["ram_mib"], "Memory Tiering Type": "",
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
            b.add("vNIC", {**loc, "Network Device": f"vmnic{ni}", "Driver": drv, "Speed": 0 if down else speed,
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
    b.close()
    stats.update(hosts=len(hosts), clusters=sum(1 for c in CLUSTERS if not c.get("standalone")), datastores=len(datastores))
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("output")
    ap.add_argument("--vms", type=int, default=1500)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--vcenter", default="vcsa01.corp.example")
    ap.add_argument("--prefix", default="", help="cluster name prefix, to simulate a second vCenter")
    args = ap.parse_args()
    print(build(args.output, args.vms, args.seed, args.vcenter, args.prefix))


if __name__ == "__main__":
    main()
