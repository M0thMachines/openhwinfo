"""Offline regression test for the Windows collector (ohi/winhw.py).

Runs on ANY platform: no PowerShell is executed; the WMI JSON shapes that
PowerShell 5.1 produces (including its single-element array collapsing) are
fed in as fixtures, and the mapped sensor dict / scan tree are asserted.

Prints WIN-SYNTH-TEST-PASS on success.
"""
import sys
import time
import types

from ohi import winhw

# force fully-offline behavior on any host: no PowerShell / smartctl probes
winhw.shutil = types.SimpleNamespace(which=lambda x: None)

# ---- sensor snapshot mapping ------------------------------------------
SNAP = {
    "cpu": [
        {"Name": "_Total", "PercentProcessorTime": 12.5,
         "PercentIdleTime": 87.5, "PercentInterruptTime": 1.0,
         "PercentPrivilegedTime": 2.0},
        {"Name": "0", "PercentProcessorTime": 5.0},
        {"Name": "1", "PercentProcessorTime": 20.0},
    ],
    # single object, not list (PS 5.1 collapse)
    "freq": {"CurrentClockFrequency": 4300, "MaxClockSpeed": 4300},
    "os": {"FreePhysicalMemory": 8388608, "TotalVisibleMemorySize": 33554432},
    "tz": [{"InstanceName": "TZ01", "CurrentTemperature": 3130},
           {"InstanceName": "TZ02", "CurrentTemperature": 0},
           {"InstanceName": "TZ03", "CurrentTemperature": 99999}],
    "batt": {"EstimatedChargeRemaining": 97},
    "net": [{"Name": "Wi-Fi", "BytesReceivedPerSec": 1250000,
             "BytesSentPerSec": 250000}],
    "disk": {"ReadBytesPerSec": 10485760, "WriteBytesPerSec": 524288},
}

out = {}
winhw._apply(SNAP, out, tick=1)

def _v(sid):
    return out[sid][3]

assert abs(_v("cpu:total") - 12.5) < 1e-9
assert abs(_v("cpu:0") - 5.0) < 1e-9
assert abs(_v("cpu:1") - 20.0) < 1e-9
assert abs(_v("cpu:int") - 1.0) < 1e-9
assert out["cpu:total"][:3] == ("CPU", "CPU Total", "%")
assert abs(_v("cpu:mhz") - 4300) < 1e-9
assert abs(_v("mem:used") - 24.0) < 1e-9
assert abs(_v("mem:pct") - 75.0) < 1e-9
# 3130 tenths-K -> 39.85 C; the 0 and 99999 zones are garbage -> dropped
assert abs(_v("tz:TZ01") - 39.85) < 1e-6
assert "tz:TZ02" not in out and "tz:TZ03" not in out
assert out["bat:acpi:cap"][:3] == ("Power", "Battery Charge", "%")
assert abs(_v("net:Wi_Fi:rx") - 10.0) < 1e-9   # 1.25 MB/s -> 10 Mbit/s
assert abs(_v("net:Wi_Fi:tx") - 2.0) < 1e-9
assert abs(_v("io:total:r") - 10.0) < 1e-9     # 10 MiB/s
assert abs(_v("io:total:w") - 0.5) < 1e-9

# ---- CPUID family/model/stepping decode --------------------------------
assert winhw._fmt_cpu_model(0x000906EA) == (6, 0x9E, 0xA)     # Intel RPL
assert winhw._fmt_cpu_model(0x00800F12)[0] == 0x17            # AMD Zen
assert winhw._fmt_cpu_model(0x000006FB) == (6, 0x0F, 0xB)     # fam-6 ext model

# ---- WMI datetime forms -------------------------------------------------
assert winhw._mtf("/Date(1700000000000)/") == 1700000000.0
assert winhw._mtf("20230501120000.000000+000") == 1682942400
assert winhw._mtf(None) is None and winhw._mtf("junk") is None

# ---- scan tree mapping (fake PowerShell) --------------------------------
SCAN_FIXTURE = {
    "cs": {"Name": "DESK1", "Manufacturer": "ASUS", "Model": "PRIME X670",
           "SystemSerialNumber": "SN123", "TotalPhysicalMemory": 34359738368,
           "HypervisorPresent": False},
    "os": {"Caption": "Microsoft Windows 11 Pro", "Version": "10.0.26100",
           "BuildNumber": "26100", "OSArchitecture": "64-bit",
           "CSName": "DESK1", "LastBootUpTime": "/Date(1700000000000)/"},
    "bios": {"Manufacturer": "American Megatrends Inc.", "Version": "1.2.3",
             "ReleaseDate": "20230501120000.000000+000", "SerialNumber": ""},
    "bb": {"Manufacturer": "ASUSTeK COMPUTER INC.", "Product": "PRIME X670-PRO",
           "Version": "Rev 1.xx", "SerialNumber": "MB456"},
    "cpu": {"Name": "  AMD  Ryzen 9 9950X 16-Core ", "Manufacturer": "Advanced Micro Devices, Inc.",
            "ProcessorId": "178BFBFF00870F00", "NumberOfCores": 16,
            "NumberOfLogicalProcessors": 32, "MaxClockSpeed": 4300,
            "L2CacheSize": 16384, "L3CacheSize": 65536,
            "VirtualizationFirmwareEnabled": True, "Description": "x64 Family 25 Model 24 Stepping 0"},
    "dimm": {"Capacity": 17179869184, "DeviceLocator": "DIMM 0",
             "Manufacturer": "G Skill", "PartNumber": "F5-6000",
             "Speed": 6000, "ConfiguredClockSpeed": 5600,
             "SMBIOSMemoryType": 26},
    "gpu": {"Name": "NVIDIA GeForce RTX 5080", "DriverVersion": "595.99",
            "AdapterRAM": 4293918720, "CurrentHorizontalResolution": 2560,
            "CurrentVerticalResolution": 1440},
    "disk": {"Model": " WD  Black SN850X ", "Size": 2000398934016,
             "InterfaceType": "SCSI", "MediaType": "Fixed hard disk media",
             "SerialNumber": "WD2000", "DeviceID": "\\\\?\\IDE#Disc"},
    "net": {"Name": "Intel I225-V", "MACAddress": "AA:BB:CC:DD:EE:FF",
            "NetConnectionStatus": 2, "Speed": 1000000000},
    "batt": {"EstimatedChargeRemaining": 55, "BatteryStatus": 2,
             "Name": "Primary"},
}


def fake_ps(script, timeout=30):
    if "PNPClass" in script:
        return [{"Name": "USB Root Hub", "DeviceID": "USB\\ROOT_HUB"}]
    if "PNPDeviceID" in script:
        return [{"Name": "PCI bridge", "DeviceID": "PCI\\VEN_1022"}]
    return SCAN_FIXTURE


winhw._ps_json = fake_ps
tree = winhw.scan()

assert tree["Computer"]["Hostname"] == "DESK1"
assert tree["Computer"]["Operating System"] == "Microsoft Windows 11 Pro"
assert "Windows NT 10.0.26100 build 26100" in tree["Computer"]["Kernel"]
assert tree["Motherboard"]["BIOS Vendor"] == "American Megatrends Inc."
assert tree["Motherboard"]["BIOS Date"] == time.strftime(
    "%Y-%m-%d", time.gmtime(1682942400))
assert tree["Motherboard"]["Board Name"] == "PRIME X670-PRO"
assert tree["Processor"]["Model name"] == "AMD Ryzen 9 9950X 16-Core"
assert tree["Processor"]["Family"] == "0x17"      # 0x00870F00 decode
assert tree["Processor"]["Model"] == "0x70"
assert tree["Processor"]["Cores"] == "16"
assert tree["Memory"]["Total RAM"] == "32.0 GB"
assert tree["Memory"]["DIMMs"][0]["Part Number"] == "F5-6000"
assert tree["Display / GPU"][0]["Resolution"] == "2560x1440"
assert tree["Storage"][0]["Model"] == "WD Black SN850X"
assert tree["Storage"][0]["Type"] == "SCSI"
assert tree["Network"][0]["State"] == "connected"
assert tree["Network"][0]["Link Speed"] == "1000 Mb/s"
assert tree["Power"][0]["Status"] == "AC Power"
assert tree["USB Devices"][0].startswith("USB Root Hub [USB")
assert tree["PCI Devices"][0].startswith("PCI bridge [PCI")

# no PowerShell + no fixtures: must degrade to empty, never raise
winhw._ps_json = lambda script, timeout=30: None
assert winhw.scan() == {}
winhw.sensors(1, {}, 1.0)   # loop must not spawn without PowerShell; no raise

print("WIN-SYNTH-TEST-PASS")
