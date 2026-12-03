"""System scan + sensor collectors for Windows x64 / ARM64.

Data sources: WMI (Get-CimInstance through PowerShell), nvidia-smi when on
PATH, smartctl when installed. Temperatures come only from what the firmware
actually reports (MSAcpi_ThermalZoneTemperature); sensors that Windows does
not expose (fans, voltages, most CPU package power) are simply absent —
never fabricated.

scan()    -> nested dict (same tree shape as the Linux backend)
sensors() -> {sid: (group, name, unit, value)}

sensors() is fed by ONE persistent PowerShell loop that emits one JSON line
per second; a reader thread keeps the newest line, so a tick is a dict
lookup, never a process spawn.
"""
import ctypes
import json
import re
import shutil
import subprocess
import threading
import time

PS = "powershell.exe"
_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
_UTF8 = "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"


def is_root():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _as_list(v):
    """PS 5.1 collapses single-element arrays to objects; normalize."""
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _ps_json(script, timeout=30):
    """One-shot PowerShell -> parsed JSON, or None (never raises)."""
    if not shutil.which(PS):
        return None
    try:
        r = subprocess.run(
            [PS, "-NoProfile", "-NonInteractive", "-Command", _UTF8 + script],
            capture_output=True, text=True, encoding="utf-8",
            timeout=timeout, creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    txt = (r.stdout or "").strip()
    if not txt:
        return None
    try:
        return json.loads(txt)
    except ValueError:
        return None


def _mtf(v):
    """Parse a WMI datetime from ConvertTo-Json: '/Date(ms)/' or
    'yyyyMMddHHmmss.ffffff+zzz'. Returns epoch seconds or None."""
    if not isinstance(v, str):
        return None
    m = re.search(r"Date\((-?\d+)\)", v)
    if m:
        return int(m.group(1)) / 1000.0
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})", v)
    if m:
        import calendar
        try:
            f = tuple(int(x) for x in m.groups()) + (0, 0, 0)
            return calendar.timegm(f)
        except (ValueError, OverflowError):
            return None
    return None


# ----------------------------------------------------------------- scan

_SCAN_PS = """
$ErrorActionPreference='SilentlyContinue'
$o=[ordered]@{
 cs=@(Get-CimInstance Win32_ComputerSystem),
 os=@(Get-CimInstance Win32_OperatingSystem),
 bios=@(Get-CimInstance Win32_BIOS | Select-Object Manufacturer,Version,ReleaseDate,SerialNumber),
 bb=@(Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer,Product,Version,SerialNumber),
 cpu=@(Get-CimInstance Win32_Processor),
 dimm=@(Get-CimInstance Win32_PhysicalMemory),
 gpu=@(Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion,AdapterRAM,VideoProcessor,CurrentHorizontalResolution,CurrentVerticalResolution),
 disk=@(Get-CimInstance Win32_DiskDrive | Select-Object Model,Size,InterfaceType,SerialNumber,MediaType),
 net=@(Get-CimInstance Win32_NetworkAdapter | Where-Object {$_.PhysicalAdapter} | Select-Object Name,MACAddress,Speed,NetConnectionStatus),
 batt=@(Get-CimInstance Win32_Battery | Select-Object EstimatedChargeRemaining,BatteryStatus,Name)
}
$o | ConvertTo-Json -Compress -Depth 4
"""


def _fmt_cpu_model(eax):
    """CPUID EAX -> (family, model, stepping) per the Intel/AMD algorithm."""
    stepping = eax & 0xF
    fam_base = (eax >> 8) & 0xF
    ext_fam = (eax >> 20) & 0xFF
    model_base = (eax >> 4) & 0xF
    ext_model = (eax >> 16) & 0xF
    if fam_base == 0xF:
        family = fam_base + ext_fam
    else:
        family = fam_base
    if fam_base in (0x6, 0xF):
        model = (ext_model << 4) | model_base
    else:
        model = model_base
    return family, model, stepping


def scan():
    d = _ps_json(_SCAN_PS, timeout=60)
    if not d:
        return {}
    tree = {}
    cs = next(iter(_as_list(d.get("cs"))), {})
    os_ = next(iter(_as_list(d.get("os"))), {})
    bios = next(iter(_as_list(d.get("bios"))), {})
    bb = next(iter(_as_list(d.get("bb"))), {})

    arch = os_.get("OSArchitecture") or ""
    up = None
    boot = _mtf(os_.get("LastBootUpTime"))
    if boot:
        s = int(time.time() - boot)
        dd, s = divmod(s, 86400)
        h, s = divmod(s, 3600)
        m, s = divmod(s, 60)
        up = f"{dd}d {h}h {m}m {s}s" if dd else f"{h}h {m}m {s}s"
    build = os_.get("BuildNumber")
    kernel = None
    if os_.get("Version") and build:
        kernel = f"Windows NT {os_['Version']} build {build} ({arch})"
    comp = {
        "Hostname": cs.get("Name") or os_.get("CSName"),
        "Operating System": (os_.get("Caption") or "").strip(),
        "Kernel": kernel,
        "Architecture": arch,
        "Uptime": up,
        "Python": ".".join(str(x) for x in __import__("sys").version_info[:3]),
    }
    if cs.get("HypervisorPresent"):
        comp["Virtualization"] = "hypervisor present (VM)"
    tree["Computer"] = {k: v for k, v in comp.items() if v}

    board = {}
    for out_k, src, key in (
            ("Manufacturer", cs, "Manufacturer"),
            ("Product Name", cs, "Model"),
            ("Serial Number", cs, "SystemSerialNumber"),
            ("BIOS Vendor", bios, "Manufacturer"),
            ("BIOS Version", bios, "Version"),
            ("Board Vendor", bb, "Manufacturer"),
            ("Board Name", bb, "Product"),
            ("Board Version", bb, "Version"),
            ("Board Serial Number", bb, "SerialNumber")):
        v = (src or {}).get(key)
        if v and str(v).strip() and str(v) not in ("To be filled by O.E.M.",):
            board[out_k] = str(v).strip()
    rd = _mtf((bios or {}).get("ReleaseDate"))
    if rd:
        board["BIOS Date"] = time.strftime("%Y-%m-%d", time.gmtime(rd))
    if board:
        tree["Motherboard"] = board

    procs = _as_list(d.get("cpu"))
    if procs:
        p = procs[0]
        info = {}
        name = (p.get("Name") or "").strip()
        if name:
            info["Model name"] = re.sub(r"\s+", " ", name)
        if p.get("Manufacturer"):
            info["Vendor"] = p["Manufacturer"]
        pid = p.get("ProcessorId") or ""
        if len(pid) == 16 and re.fullmatch(r"[0-9A-Fa-f]{16}", pid):
            try:
                eax = int(pid[8:16], 16)
                fam, model, step = _fmt_cpu_model(eax)
                info["CPUID"] = f"0x{eax:08x}"
                info["Family"] = f"0x{fam:x}"
                info["Model"] = f"0x{model:x}"
                info["Stepping"] = f"0x{step:x}"
            except ValueError:
                pass
        elif pid:
            info["ProcessorId"] = pid
        if p.get("NumberOfCores") is not None:
            info["Cores"] = str(p["NumberOfCores"])
        if p.get("NumberOfLogicalProcessors") is not None:
            info["Threads"] = str(p["NumberOfLogicalProcessors"])
        mhz = p.get("MaxClockSpeed")
        if mhz:
            info["Base Clock"] = f"{mhz / 1000:.2f} GHz"
        if p.get("L2CacheSize"):
            info["L2 Cache"] = f"{p['L2CacheSize']} KB"
        if p.get("L3CacheSize"):
            info["L3 Cache"] = f"{p['L3CacheSize']} KB"
        if p.get("VirtualizationFirmwareEnabled") is not None:
            info["Virtualization"] = ("enabled" if p[
                "VirtualizationFirmwareEnabled"] else "disabled")
        if p.get("SecondLevelAddressTranslationExtensions"):
            info["SLAT"] = "yes"
        if procs[0].get("Description"):
            info["Description"] = p["Description"]
        tree["Processor"] = info

    mem = {}
    tot = cs.get("TotalPhysicalMemory")
    if tot:
        mem["Total RAM"] = f"{tot / 2**30:.1f} GB"
    dimms = []
    for m in _as_list(d.get("dimm")):
        dd = {}
        for k_out, k in (("Locator", "DeviceLocator"),
                         ("Manufacturer", "Manufacturer"),
                         ("Part Number", "PartNumber"),
                         ("Speed", "Speed"),
                         ("Configured Memory Speed", "ConfiguredClockSpeed"),
                         ("Type", "SMBIOSMemoryType")):
            v = m.get(k)
            if v not in (None, "", 0):
                dd[k_out] = str(v)
        if m.get("Capacity"):
            dd["Size"] = f"{m['Capacity'] / 2**30:.0f} GB"
        if dd:
            dimms.append(dd)
    if dimms:
        mem["DIMMs"] = dimms
    if mem:
        tree["Memory"] = mem

    gpus = []
    for g in _as_list(d.get("gpu")):
        if not g.get("Name"):
            continue
        e = {"GPU": g["Name"]}
        if g.get("DriverVersion"):
            e["Driver"] = g["DriverVersion"]
        ram = g.get("AdapterRAM")
        if ram:
            e["Memory"] = f"{ram / 2**20:.0f} MB"
        if g.get("CurrentHorizontalResolution") and g.get(
                "CurrentVerticalResolution"):
            e["Resolution"] = (f"{g['CurrentHorizontalResolution']}x"
                               f"{g['CurrentVerticalResolution']}")
        gpus.append(e)
    if gpus:
        tree["Display / GPU"] = gpus

    disks = []
    for s in _as_list(d.get("disk")):
        e = {"Device": s.get("DeviceID") or "?"}
        if s.get("Model"):
            e["Model"] = re.sub(r"\s+", " ", s["Model"]).strip()
        if s.get("Size"):
            from .models import human_size
            e["Size"] = human_size(int(s["Size"]))
        mt = (s.get("MediaType") or "").lower()
        it = (s.get("InterfaceType") or "").upper()
        if "fixed" in mt:
            e["Type"] = it or "Disk"
        if s.get("SerialNumber"):
            e["Serial"] = s["SerialNumber"].strip()
        disks.append(e)
    if shutil.which("smartctl"):
        try:
            r = subprocess.run(["smartctl", "-j", "--scan"],
                               capture_output=True, text=True, timeout=20,
                               encoding="utf-8", errors="replace",
                               creationflags=_NO_WINDOW)
            scan_j = json.loads(r.stdout or "{}")
        except (OSError, subprocess.TimeoutExpired, ValueError):
            scan_j = {}
        from .sources import _smart_deep
        for entry in scan_j.get("devices", []):
            dev = entry.get("info_name")
            if not dev:
                continue
            deep = _smart_deep(dev)
            if deep:
                deep.setdefault("Device", dev)
                disks.append(deep)
    if disks:
        tree["Storage"] = disks

    nics = []
    status = {0: "disconnected", 1: "not connected", 2: "connected",
              3: "disconnecting", 4: "installing", 5: "unknown"}
    for n in _as_list(d.get("net")):
        e = {"Interface": n.get("Name")}
        if n.get("MACAddress"):
            e["MAC"] = n["MACAddress"]
        if n.get("NetConnectionStatus") is not None:
            e["State"] = status.get(n["NetConnectionStatus"],
                                    str(n["NetConnectionStatus"]))
        if n.get("Speed"):
            e["Link Speed"] = f"{int(n['Speed']) / 1e6:.0f} Mb/s"
        e = {k: v for k, v in e.items() if v}
        if e:
            nics.append(e)
    if nics:
        tree["Network"] = nics

    bstat = {1: "Discharging", 2: "AC Power", 3: "Fully Charged",
             4: "Low", 5: "Critical", 6: "Charging", 7: "Charging/Halted"}
    batts = []
    for b in _as_list(d.get("batt")):
        e = {"Name": b.get("Name") or "Battery"}
        if b.get("EstimatedChargeRemaining") is not None:
            e["Charge"] = f"{b['EstimatedChargeRemaining']}%"
        if b.get("BatteryStatus") is not None:
            e["Status"] = bstat.get(b["BatteryStatus"],
                                    str(b["BatteryStatus"]))
        batts.append(e)
    if batts:
        tree["Power"] = batts

    usb = _ps_json(
        "$ErrorActionPreference='SilentlyContinue';"
        "@(Get-CimInstance Win32_PnPEntity -Filter \"PNPClass='USB'\" "
        "| Select-Object Name,DeviceID) | ConvertTo-Json -Compress")
    lines = [f"{u.get('Name')} [{u.get('DeviceID')}]"
             for u in _as_list(usb) if u.get("Name")]
    if lines:
        tree["USB Devices"] = lines

    pci = _ps_json(
        "$ErrorActionPreference='SilentlyContinue';"
        "@(Get-CimInstance Win32_PnPEntity "
        "| Where-Object {$_.PNPDeviceID -like 'PCI\\\\*'} "
        "| Select-Object Name,DeviceID | Sort-Object Name) "
        "| ConvertTo-Json -Compress")
    lines = [f"{u.get('Name')} [{u.get('DeviceID')}]"
             for u in _as_list(pci) if u.get("Name")]
    if lines:
        tree["PCI Devices"] = lines

    return tree


# --------------------------------------------------------------- sensors

_SENSOR_PS = """
$ErrorActionPreference='SilentlyContinue'
while ($true) {
 $o=[ordered]@{
  cpu=@(Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor |
        Select-Object Name,PercentProcessorTime,PercentIdleTime,
                    PercentInterruptTime,PercentPrivilegedTime),
  freq=@(Get-CimInstance Win32_Processor |
         Select-Object CurrentClockFrequency,MaxClockSpeed),
  os=@(Get-CimInstance Win32_OperatingSystem |
       Select-Object FreePhysicalMemory,TotalVisibleMemorySize),
  tz=@(Get-CimInstance -Namespace root/wmi
       -ClassName MSAcpi_ThermalZoneTemperature),
  batt=@(Get-CimInstance Win32_Battery |
         Select-Object EstimatedChargeRemaining),
  net=@(Get-CimInstance Win32_PerfFormattedData_Tcpip_NetworkInterface |
        Select-Object Name,BytesReceivedPerSec,BytesSentPerSec),
  disk=@(Get-CimInstance Win32_PerfFormattedData_PerfDisk_PhysicalDisk
         -Filter "Name='_Total'" |
         Select-Object ReadBytesPerSec,WriteBytesPerSec)
 }
 $o | ConvertTo-Json -Compress -Depth 4
 Start-Sleep -Milliseconds 1000
}
"""

_loop = {"proc": None, "thread": None, "snap": None, "lock": threading.Lock()}


def _reader():
    """Read JSON lines from the persistent loop; keep the newest."""
    proc = _loop["proc"]
    try:
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                snap = json.loads(line)
            except ValueError:
                continue
            _loop["snap"] = snap
    except (OSError, ValueError):
        pass


def _ensure_loop():
    p = _loop["proc"]
    if p is not None and p.poll() is None and _loop["thread"].is_alive():
        return
    if not shutil.which(PS):
        return
    try:
        _loop["proc"] = subprocess.Popen(
            [PS, "-NoProfile", "-NonInteractive", "-Command", _UTF8 +
             _SENSOR_PS],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", creationflags=_NO_WINDOW)
    except OSError:
        return
    _loop["thread"] = threading.Thread(target=_reader, daemon=True)
    _loop["thread"].start()


def _apply(snap, out, tick):
    for c in _as_list(snap.get("cpu")):
        nm = str(c.get("Name", ""))
        v = c.get("PercentProcessorTime")
        if v is None:
            continue
        if nm == "_Total":
            out["cpu:total"] = ("CPU", "CPU Total", "%", float(v))
            pi = c.get("PercentInterruptTime")
            pp = c.get("PercentPrivilegedTime")
            if pi is not None:
                out["cpu:int"] = ("CPU", "Interrupt", "%", float(pi))
            if pp is not None:
                out["cpu:priv"] = ("CPU", "Privileged", "%", float(pp))
        elif nm.isdigit():
            out[f"cpu:{nm}"] = ("CPU", f"CPU Core #{int(nm) + 1}", "%",
                                float(v))
    for f in _as_list(snap.get("freq")):
        cur = f.get("CurrentClockFrequency")
        if cur:
            out["cpu:mhz"] = ("CPU", "CPU Frequency", "MHz", float(cur))
            break
    for o_ in _as_list(snap.get("os")):
        tot = o_.get("TotalVisibleMemorySize")
        free = o_.get("FreePhysicalMemory")
        if tot and free is not None:
            used = (tot - free) / 1048576.0
            out["mem:used"] = ("Memory", "RAM Used", "GB", used)
            out["mem:pct"] = ("Memory", "Memory Used", "%",
                              100.0 * used / (tot / 1048576.0))
        break
    for i, z in enumerate(_as_list(snap.get("tz"))):
        t = z.get("CurrentTemperature")
        if not t:
            continue
        c = t / 10.0 - 273.15  # tenths of Kelvin
        if 0.0 < c < 150.0:
            out[f"tz:{z.get('InstanceName', i)}"] = (
                "Temperature",
                f"ACPI Thermal Zone {i + 1}", "\u00b0C", c)
    for b in _as_list(snap.get("batt")):
        cap = b.get("EstimatedChargeRemaining")
        if cap is not None:
            out["bat:acpi:cap"] = ("Power", "Battery Charge", "%", float(cap))
        break
    for n in _as_list(snap.get("net")):
        nm = re.sub(r"[^A-Za-z0-9]+", "_", str(n.get("Name", "?")))[:24]
        r = n.get("BytesReceivedPerSec")
        s = n.get("BytesSentPerSec")
        if r:
            out[f"net:{nm}:rx"] = ("Network", f"{n.get('Name')} Receive",
                                   "Mbit/s", r * 8 / 1e6)
        if s:
            out[f"net:{nm}:tx"] = ("Network", f"{n.get('Name')} Transfer",
                                   "Mbit/s", s * 8 / 1e6)
    for dk in _as_list(snap.get("disk")):
        r = dk.get("ReadBytesPerSec")
        w = dk.get("WriteBytesPerSec")
        if r:
            out["io:total:r"] = ("Storage", "Disk Read", "MB/s",
                                 r / 1048576.0)
        if w:
            out["io:total:w"] = ("Storage", "Disk Write", "MB/s",
                                 w / 1048576.0)
        break
    if shutil.which("nvidia-smi") and tick % 3 == 0:
        _nvidia_sensors(out)


_NVIDIA_PS_KEYS = {
    "temperature.gpu": ("Temp", "\u00b0C"),
    "utilization.gpu": ("Utilization", "%"),
    "power.draw": ("Power Draw", "W"),
    "fan.speed": ("Fan", "%"),
    "memory.used": ("Memory Used", "MB"),
}


def _nvidia_sensors(out):
    exe = shutil.which("nvidia-smi")
    if not exe:
        return
    try:
        r = subprocess.run(
            [exe, "--query-gpu=name,temperature.gpu,utilization.gpu,"
                 "power.draw,fan.speed,memory.used",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=6, creationflags=_NO_WINDOW)
        line = (r.stdout or "").strip().splitlines()
        if not line:
            return
        parts = [p.strip() for p in line[0].split(",")]
        if len(parts) < 2:
            return
        tag = "gpu:" + re.sub(r"[^a-z0-9]+", "_", parts[0].lower())[:16]
        for key, (label, unit), v in zip(
                ("temp", "busy", "power", "fan", "memused"),
                _NVIDIA_PS_KEYS.values(), parts[1:]):
            m = re.match(r"[\d.]+", v or "")
            if not m:
                continue
            out[f"{tag}:{key}"] = ("GPU", f"{parts[0]} {label}", unit,
                                   float(m.group(0)))
    except (OSError, subprocess.TimeoutExpired):
        pass


def sensors(tick, prev, interval):
    """Windows live sensors. prev is unused (the PS loop self-regulates)."""
    _ensure_loop()
    snap = _loop["snap"]
    out = {}
    if snap:
        _apply(snap, out, tick)
    return out
