"""System scan + sensor collectors for Linux (x86-64 and ARM64).

scan()    -> nested dict describing the hardware (HWiNFO 'summary tree')
sensors() -> {sid: (group, name, unit, value)} live readings

Everything degrades gracefully: unreadable (root-only) sources are skipped,
and a missing external tool never raises.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import time

# ---------------------------------------------------------------- helpers

def _read(path):
    try:
        with open(path, "r", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return None


def _read_int(path):
    v = _read(path)
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _run(cmd, timeout=8):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if p.returncode == 0:
            return p.stdout
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def is_root():
    if os.name == "nt":
        try:
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False


def _basename_link(path):
    try:
        return os.path.basename(os.path.realpath(path))
    except OSError:
        return None


def _dmi_fields():
    """Best-effort DMI info: sysfs id dir, plus dmidecode when root."""
    pairs = [
        ("BIOS Vendor", "bios_vendor"), ("BIOS Version", "bios_version"),
        ("BIOS Date", "bios_date"), ("BIOS Release", "bios_date"),
        ("System Vendor", "sys_vendor"), ("Product Name", "product_name"),
        ("Product Version", "product_version"), ("Product Family", "product_family"),
        ("SKU", "product_sku"), ("Board Vendor", "board_vendor"),
        ("Board Name", "board_name"), ("Board Version", "board_version"),
    ]
    out = {}
    base = "/sys/class/dmi/id"
    for label, f in pairs:
        v = _read(f"{base}/{f}")
        if v and v not in (".", "To be filled by O.E.M."):
            out[label] = v
    return out


def _dmidecode_sections(types):
    args = ["dmidecode"]
    for t in types:
        args += ["-t", t]
    out = _run(args)
    if not out:
        return []
    secs, cur = [], None
    for line in out.splitlines():
        if line.startswith("Handle "):
            cur = {}
            secs.append(cur)
            continue
        if cur is None:
            continue
        s = line.strip()
        if ":" in s:
            k, v = s.split(":", 1)
            k = k.strip()
            if k and k not in ("Handle", "Checksum", "Structure Address",
                               "Header & Data Size"):
                cur.setdefault(k, v.strip())
    return secs


def _dmi_by_type(type_id):
    wanted = {
        "system": ("1",), "baseboard": ("2",), "bios": ("0",),
        "processor": ("4",), "memory": ("16", "17"),
    }.get(type_id, (type_id,))
    secs = _dmidecode_sections([type_id])
    return [s for s in secs if s.get("Type") in wanted]

# ---------------------------------------------------------------- scan

def scan():
    tree = {}
    tree["Computer"] = _scan_computer()
    tree["Motherboard"] = _scan_board()
    tree["Processor"] = _scan_cpu()
    tree["Memory"] = _scan_memory()
    gpu = _scan_gpu()
    if gpu:
        tree["Display / GPU"] = gpu
    st = _scan_storage()
    if st:
        tree["Storage"] = st
    net = _scan_net()
    if net:
        tree["Network"] = net
    pow_ = _scan_power()
    if pow_:
        tree["Power"] = pow_
    usb = _scan_usb()
    if usb:
        tree["USB Devices"] = usb
    pci = _scan_pci()
    if pci:
        tree["PCI Devices"] = pci
    return tree


def _scan_computer():
    osr = {}
    txt = _read("/etc/os-release") or ""
    for line in txt.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            osr[k] = v.strip('"')
    up = _read("/proc/uptime")
    uptime = None
    if up:
        s = float(up.split()[0])
        d, s = divmod(int(s), 86400)
        h, s = divmod(s, 3600)
        m, s = divmod(s, 60)
        uptime = (f"{d}d {h}h {m}m {s}s" if d else f"{h}h {m}m {s}s")
    d = {
        "Hostname": _read("/proc/sys/kernel/hostname") or os.uname().nodename,
        "Operating System": osr.get("PRETTY_NAME"),
        "Kernel": f"{os.uname().sysname} {os.uname().release} ({os.uname().machine})",
        "Architecture": os.uname().machine,
        "Uptime": uptime,
        "Python": os.sys.version.split()[0],
    }
    return {k: v for k, v in d.items() if v}


def _scan_board():
    d = {}
    f = _dmi_fields()
    for label in ("System Vendor", "Product Name", "Product Version",
                  "Product Family", "SKU"):
        if f.get(label):
            d[label.replace("System Vendor", "Manufacturer")] = f[label]
    for label in ("BIOS Vendor", "BIOS Version", "BIOS Date"):
        if f.get(label):
            d[label] = f[label]
    for label in ("Board Vendor", "Board Name", "Board Version"):
        if f.get(label):
            d[label] = f[label]
    if is_root():
        for s in _dmi_by_type("system"):
            for k, v in (("Manufacturer", "Manufacturer"),
                         ("Product Name", "Product Name"),
                         ("Version", "Product Version"),
                         ("Serial Number", "Serial Number")):
                if s.get(k) and s[k] != "Not Specified" and k not in d:
                    d[k] = s[k]
        for s in _dmi_by_type("baseboard"):
            for k in ("Manufacturer", "Product Name", "Version", "Serial Number"):
                if s.get(k) and s[k] != "Not Specified":
                    d[f"Board {k}"] = s[k]
    return d


_ARM_IMPL = {
    "0x41": "ARM", "0x13": "Broadcom", "0x17": "AMD", "0x43": "Cavium",
    "0x4e": "NVIDIA", "0x50": "Ampere", "0x51": "Qualcomm",
    "0x53": "Samsung", "0x56": "Marvell", "0x61": "Apple",
}

# (implementer, part) -> core name; unknown parts fall back to raw MIDR hex
_ARM_CORES = {
    ("0x41", "0xd03"): "Cortex-A53", ("0x41", "0xd05"): "Cortex-A55",
    ("0x41", "0xd06"): "Cortex-A75", ("0x41", "0xd07"): "Cortex-A57",
    ("0x41", "0xd08"): "Cortex-A72", ("0x41", "0xd09"): "Cortex-A73",
    ("0x41", "0xd0b"): "Cortex-A76", ("0x41", "0xd0c"): "Neoverse-N1",
    ("0x41", "0xd0d"): "Cortex-A77", ("0x41", "0xd0f"): "Cortex-A78",
    ("0x41", "0xd40"): "Neoverse-V1", ("0x41", "0xd44"): "Cortex-X1",
    ("0x41", "0xd46"): "Cortex-A510", ("0x41", "0xd47"): "Cortex-A710",
    ("0x41", "0xd48"): "Cortex-X2", ("0x41", "0xd49"): "Neoverse-N2",
    ("0x41", "0xd4d"): "Cortex-A715", ("0x41", "0xd4e"): "Cortex-X3",
    ("0x41", "0xd4f"): "Neoverse-V2", ("0x41", "0xd81"): "Cortex-A720",
    ("0x41", "0xd82"): "Cortex-X4", ("0x41", "0xd83"): "Cortex-A520",
    ("0x41", "0xd87"): "Cortex-A725",
    ("0x4e", "0x0"): "NVIDIA Denver", ("0x4e", "0xc01"): "NVIDIA Carmel",
    ("0x51", "0x1"): "Qualcomm Oryon",
}


def _hexnorm(v):
    try:
        return f"0x{int(v, 16):x}"
    except (TypeError, ValueError):
        return (v or "").lower()


def _scan_cpu():
    info = {}
    blocks = (_read("/proc/cpuinfo") or "").split("\n\n")
    first = {}
    for line in blocks[0].splitlines() if blocks else []:
        if ":" in line:
            k, v = line.split(":", 1)
            first[k.strip()] = v.strip()
    ncpu = sum(1 for b in blocks if b.strip() and "processor" in b)
    flagset, watch = "", ()
    if first.get("CPU implementer"):
        # aarch64: decode MIDR per core; big.LITTLE shows every distinct cluster
        clusters = []
        for b in blocks:
            kv = {}
            for line in b.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    kv[k.strip()] = v.strip()
            if "CPU part" not in kv:
                continue
            key = (_hexnorm(kv.get("CPU implementer")), _hexnorm(kv["CPU part"]))
            label = _ARM_CORES.get(key) or \
                f"{_ARM_IMPL.get(key[0], 'ARM')} part {kv['CPU part']}"
            if (label, key) not in clusters:
                clusters.append((label, key))
        impl = _hexnorm(first.get("CPU implementer"))
        info["Vendor"] = _ARM_IMPL.get(impl)
        info["Model"] = ", ".join(l for l, _ in clusters) \
            or first.get("model name")
        arch = first.get("CPU architecture")
        if arch:
            info["ARM Architecture"] = f"ARMv{arch}-A" if int(arch) >= 7 \
                else f"ARMv{arch}"
        if clusters:
            info["MIDR"] = "; ".join(f"{l} [{i}:{p}]" for l, (i, p) in clusters)
        flagset = first.get("Features", "")
        watch = ("fp", "asimd", "aes", "vaes", "sha1", "sha2", "sha3", "sha512",
                 "sm3", "sm4", "crc32", "atomics", "fphp", "asimdhp", "asimddp",
                 "asimdrdm", "jscvt", "fcma", "dcpop", "dit", "i8mm", "bf16",
                 "sve", "sve2", "paca", "pacg")
    elif first.get("vendor_id") or first.get("model name"):
        # x86-64
        info["Vendor"] = first.get("vendor_id")
        info["Model"] = first.get("model name") or first.get("Processor")
        if first.get("cpu family"):
            info["Family/Model/Stepping"] = (
                f"{first.get('cpu family')} / {first.get('model')} / {first.get('stepping')}")
        if first.get("microcode"):
            info["Microcode"] = first["microcode"]
        flagset = first.get("flags", "")
        watch = ("mmx", "sse", "sse2", "sse4_1", "sse4_2", "avx", "avx2",
                 "avx512f", "avx_vnni", "avx512_vnni", "fma", "aes", "vaes",
                 "sha_ni", "vmx", "svm", "sgx", "tdx", "amx_tile", "amx_int8",
                 "amx_bf16")
    info["Logical CPUs"] = str(ncpu)
    if flagset:
        flags = flagset.split()
        interesting = [x for x in watch if x in flags]
        info["Feature Flags"] = ", ".join(interesting) if interesting else None
        info["Total Flags"] = str(len(flags))
    # topology + caches
    th = _read("/sys/devices/system/cpu/cpu0/topology/thread_siblings_list")
    cores = _read("/sys/devices/system/cpu/smt/active")
    if th:
        info["SMT siblings (core0)"] = th
    if cores is not None:
        info["SMT enabled"] = "yes" if cores == "1" else "no"
    caches = []
    for i in range(1, 6):
        sz = _read(f"/sys/devices/system/cpu/cpu0/cache/index{i}/size")
        typ = _read(f"/sys/devices/system/cpu/cpu0/cache/index{i}/type")
        lv = _read_int(f"/sys/devices/system/cpu/cpu0/cache/index{i}/level")
        way = _read_int(f"/sys/devices/system/cpu/cpu0/cache/index{i}/ways_of_associativity")
        if sz:
            caches.append(f"L{lv} {typ.lower() if typ else '?'} {sz}"
                          + (f" ({way}-way)" if way else ""))
    if caches:
        info["Caches"] = "; ".join(caches)
    gov = _read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    if gov:
        info["Freq Governor"] = gov
    mx = _read_int("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq")
    if mx:
        info["Max Frequency"] = f"{mx / 1000:.0f} MHz"
    return {k: v for k, v in info.items() if v}


def _scan_memory():
    d = {}
    mi = {}
    for line in (_read("/proc/meminfo") or "").splitlines():
        k, _, v = line.partition(":")
        mi[k] = v.strip()
    if "MemTotal" in mi:
        d["Total RAM"] = f"{int(mi['MemTotal'].split()[0]) / 1048576:.1f} GB"
    if "SwapTotal" in mi:
        d["Total Swap"] = f"{int(mi['SwapTotal'].split()[0]) / 1048576:.1f} GB"
    if is_root():
        dimms = []
        for s in _dmi_by_type("memory"):
            if s.get("Type") == "17" and s.get("Size") and s["Size"] != "No Module Installed":
                dimm = {k: s[k] for k in
                        ("Locator", "Bank Locator", "Manufacturer", "Part Number",
                         "Speed", "Configured Memory Speed", "Type", "Size",
                         "Maximum Voltage", "Minimum Voltage", "Data Width")
                        if s.get(k) and s[k] != "Unknown"}
                dimms.append(dimm)
        if dimms:
            d["DIMMs"] = dimms
    else:
        d["note"] = "run as root for DIMM SPD details (dmidecode)"
    return d


def _scan_gpu():
    gpus = []
    out = _run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total,"
                "pci.bus_id,vbios.version", "--format=csv,noheader,nounits"])
    if out:
        for line in out.strip().splitlines():
            parts = [p.strip() for line in [line] for p in line.split(",")]
            g = {"GPU": parts[0], "Driver": parts[1],
                 "Memory": f"{parts[2]} MB", "PCI Bus": parts[3]}
            if len(parts) > 4 and parts[4]:
                g["VBIOS"] = parts[4]
            gpus.append(g)
    else:
        for card in sorted(glob.glob("/sys/class/drm/card[0-9]*")):
            if "-" in os.path.basename(card):
                continue  # connector entries like card1-DP-1
            drv = _basename_link(f"{card}/device/driver")
            vend = _read(f"{card}/device/vendor")
            dev = _read(f"{card}/device/device")
            if drv is None and vend is None:
                continue
            g = {"GPU": os.path.basename(card), "Driver": drv}
            if vend and dev:
                g["PCI Id"] = f"{vend}:{dev}"
            gpus.append(g)
    return gpus


def _physical_disks():
    disks = []
    for b in sorted(glob.glob("/sys/block/*")):
        name = os.path.basename(b)
        if re.match(r"^(loop|ram|zram|nbd|sr|dm-)", name):
            continue
        if name.startswith("md") or name in ("nbd0",):
            continue
        disks.append(name)
    return disks


def _scan_storage():
    out = []
    for name in _physical_disks():
        d = {"Device": f"/dev/{name}"}
        model = _read(f"/sys/block/{name}/device/model")
        if model:
            d["Model"] = model.strip()
        size = _read_int(f"/sys/block/{name}/size")
        if size:
            from .models import human_size
            d["Size"] = human_size(size * 512)
        rota = _read(f"/sys/block/{name}/queue/rotational")
        if rota is not None:
            d["Type"] = "HDD" if rota == "1" else "SSD/NVMe"
        # lsblk extras (fstype, mount, serial, tran)
        out2 = _run(["lsblk", "-o", "NAME,MODEL,SERIAL,TRAN,FSTYPE,MOUNTPOINTS",
                     "-n", "-r", "-l", f"/dev/{name}"])
        if out2:
            line = out2.strip().splitlines()[0].split()
            labels = ("Serial", "Transport", "FSTYPE", "Mounts")
            vals = line[2:2 + len(labels)]
            for lb, v in zip(labels, vals):
                if v and v != "":
                    d[lb] = v
        if is_root() and shutil.which("smartctl"):
            d.update(_smart_deep(f"/dev/{name}"))
        out.append(d)
    return out


def _smart_deep(dev):
    """Full SMART decode via smartctl -j -x: health, wear, lifetime, error counters."""
    from .models import human_size
    d = {}
    js = _run(["smartctl", "-j", "-x", dev])
    try:
        j = json.loads(js) if js else {}
    except json.JSONDecodeError:
        return d
    if not j or j.get("json_format_version") is None:
        return d
    ss = j.get("smart_status", {})
    if "passed" in ss:
        d["SMART Health"] = "PASSED" if ss["passed"] else "FAILED"
    if j.get("smart_model_family"):
        d["SMART Family"] = j["smart_model_family"]
    pot = j.get("power_on_time", {})
    if pot.get("hours") is not None:
        d["Power-On Hours"] = str(pot["hours"])
    if j.get("power_cycle_count") is not None:
        d["Power Cycles"] = str(j["power_cycle_count"])
    temp = j.get("temperature", {})
    if isinstance(temp, dict) and temp.get("current") is not None:
        d["SMART Temp"] = f"{temp['current']} C"

    nl = j.get("nvme_smart_health_information_log")
    if nl:
        if nl.get("temperature") is not None:
            d["SMART Temp"] = f"{nl['temperature']} C"
        if nl.get("available_spare") is not None:
            d["Avail Spare"] = f"{nl['available_spare']}%"
        if nl.get("percentage_used") is not None:
            d["Wear"] = f"{nl['percentage_used']}%"
        for key, lb in (("data_units_written", "Host Writes"),
                        ("data_units_read", "Host Reads")):
            if nl.get(key) is not None:
                d[lb] = human_size(nl[key] * 1000 * 512)
        if nl.get("unsafe_shutdowns"):
            d["Unsafe Shutdowns"] = str(nl["unsafe_shutdowns"])
        if nl.get("media_errors"):
            d["Media Errors"] = str(nl["media_errors"])
        if nl.get("num_error_info_log_entries"):
            d["Error Log Entries"] = str(nl["num_error_info_log_entries"])
        cw = nl.get("critical_warning")
        if cw:
            d["NVMe Critical Warning"] = f"0x{cw:02x}"

    att = j.get("smart_attributes", {}).get("table", [])
    if att:
        wanted = {
            "Reallocated_Sector_Ct": "Reallocated Sectors",
            "Reallocated_Event_Count": "Realloc Events",
            "Current_Pending_Sector": "Pending Sectors",
            "Offline_Uncorrectable": "Uncorrectable",
            "UDMA_CRC_Error_Count": "CRC Errors",
            "Reported_Uncorrect": "Reported Uncorrect",
            "Spin_Retry_Count": "Spin Retries",
            "Head_Flying_Hours": "Head Hours",
            "Load_Cycle_Count": "Load Cycles",
            "Media_Wearout_Indicator": "Wear",
            "Wear_Leveling_Count": "Wear",
            "Total_LBAs_Written": "Host Writes",
            "Total_Writes_LBAs": "Host Writes",
            "TBW_Start_Stop": "TBW Delta",
            "Program_Fail_Count_Chip": "Program Fails",
            "Erase_Fail_Count_Chip": "Erase Fails",
        }
        found = 0
        attention = []
        for at in att:
            nm = at.get("attribute_name", "")
            raw = at.get("raw_value")
            if raw in (None, "", 0) and nm not in wanted:
                continue
            found += 1
            if nm in wanted and raw not in (None, ""):
                head = str(raw).split(";")[0].strip()
                try:
                    nonzero = int(head) != 0
                except ValueError:
                    nonzero = True
                if nonzero:
                    d[wanted[nm]] = str(raw)
            if at.get("value") is not None and at.get("thresh") \
                    and at["value"] <= at["thresh"]:
                attention.append(nm)
            if at.get("when_failed") not in (None, "", "-"):
                attention.append(nm + " (" + at["when_failed"] + ")")
        if found:
            d["SMART Attributes"] = f"{found} decoded"
        if attention:
            d["SMART Attention"] = ", ".join(sorted(set(attention))[:6])
        # ATA wear/total writes helpers via attribute names not caught above
        for at in att:
            if at.get("attribute_name") == "Percentage_Free_Block" and \
                    "Avail Spare" not in d:
                d["Avail Spare"] = f"{at.get('raw_value')}%"
    logs = j.get("smart_self_test_log", {}).get("table", [])
    if logs:
        failing = [l for l in logs
                   if "FAIL" in str(l.get("status", "")).upper()
                   or "completely" in str(l.get("status", ""))]
        d["Self-Tests"] = f"{len(logs)} logged" + \
            (f", {len(failing)} FAILED" if failing else ", all passed")
    return d


def _scan_net():
    out = []
    for iface in sorted(glob.glob("/sys/class/net/*")):
        name = os.path.basename(iface)
        if name == "lo" or name == "bonding_masters":
            continue
        d = {"Interface": name}
        d["MAC"] = _read(f"{iface}/address")
        st = _read(f"{iface}/operstate")
        if st:
            d["State"] = st
        sp = _read_int(f"{iface}/speed")
        if sp and sp > 0:
            d["Link Speed"] = f"{sp} Mb/s"
        if os.path.islink(f"{iface}/device/driver"):
            drv = _basename_link(f"{iface}/device/driver")
            if drv:
                d["Driver"] = drv
        virt = os.path.exists(f"{iface}/device") is False
        if virt:
            d["Kind"] = "virtual"
        out.append({k: v for k, v in d.items() if v})
    return out


def _scan_power():
    out = []
    for ps in sorted(glob.glob("/sys/class/power_supply/*")):
        typ = _read(f"{ps}/type")
        if typ != "Battery":
            continue
        d = {"Name": os.path.basename(ps)}
        tech = _read(f"{ps}/technology")
        if tech:
            d["Technology"] = tech
        cap = _read(f"{ps}/capacity")
        if cap:
            d["Charge"] = f"{cap}%"
        stat = _read(f"{ps}/status")
        if stat:
            d["Status"] = stat
        out.append(d)
    return out


def _scan_usb():
    out = _run(["lsusb"])
    return out.strip().splitlines() if out else []


def _scan_pci():
    out = _run(["lspci", "-nn"])
    lines = out.strip().splitlines() if out else []
    links = []
    for d in sorted(glob.glob("/sys/bus/pci/devices/*")):
        spd = _read(f"{d}/current_link_speed")
        if not spd:
            continue
        wid = _read(f"{d}/current_link_width") or "?"
        mspd = _read(f"{d}/max_link_speed") or "?"
        mwid = _read(f"{d}/max_link_width") or "?"
        ven = _read(f"{d}/vendor") or "?"
        dev = _read(f"{d}/device") or "?"
        links.append(f"{os.path.basename(d)}: {spd.strip()} x{wid.strip()} "
                     f"(max {mspd.strip()} x{mwid.strip()}) "
                     f"vendor {ven} device {dev}")
    if links:
        if lines:
            lines += ["", "PCIe link status (current vs max):"]
        lines += links
    return lines

# ---------------------------------------------------------------- sensors

def _fmt_hwmon_group(chip, path):
    if chip in ("k10temp", "coretemp", "cpu_thermal", "zenpower", "acpitz",
                "qcom_tsens", "soc_thermal", "core_thermal", "thermal_hwmon",
                "amd_energy"):
        return "CPU"
    if chip in ("amdgpu", "nvidia", "i915", "xe"):
        return "GPU"
    if chip.startswith("nvme"):
        return "NVMe"
    if chip in ("spd5118",):
        return "Motherboard"
    return chip.title() if chip else "Sensors"


HWMON_KINDS = {
    # prefix: (unit, divisor)
    "temp": ("\u00b0C", 1000.0),
    "in": ("V", 1e6),
    "curr": ("A", 1000.0),
    "power": ("W", 1e6),
    "fan": ("RPM", 1.0),
    "freq": ("MHz", 1e6),
    "humid": ("%RH", 1000.0),
    "pulses": ("", 1.0),
    "energy": ("J", 1000.0),
}

# unlabeled power inputs that deserve HWiNFO-style names per chip
_POWER_LABELS = {
    "k10temp": "CPU Package Power",
    "zenpower": "CPU Package Power",
    "amd_energy": "CPU Package Power",
    "coretemp": "CPU Package Power",
    "amdgpu": "GPU Power",
    "nvidia": "GPU Power",
    "i915": "GPU Power",
    "xe": "GPU Power",
}


_ENERGY_PREV = {}


def _hwmon_sensors(out):
    root = os.environ.get("OPENHWINFO_HWMON", "/sys/class/hwmon")
    hws = sorted(glob.glob(root + "/hwmon*"))
    chips = {hw: (_read(f"{hw}/name") or os.path.basename(hw)) for hw in hws}
    counts = {}
    for c in chips.values():
        counts[c] = counts.get(c, 0) + 1
    for hw in hws:
        chip = chips[hw]
        # distinguish duplicate chips (e.g. two NVMe drives): "nvme1", "nvme5"
        disp = f"{chip}{os.path.basename(hw)[len('hwmon'):]}" \
            if counts[chip] > 1 else chip
        group = _fmt_hwmon_group(chip, hw)
        try:
            entries = sorted(os.listdir(hw))
        except OSError:
            continue
        for fn in entries:
            mp = re.match(r"^pwm(\d+)$", fn)
            if mp:
                num = mp.group(1)
                val = _read_int(f"{hw}/pwm{num}")
                if val is None:
                    continue
                vmax = _read_int(f"{hw}/pwm{num}_max") or 255
                if vmax <= 0:
                    continue
                has_fan = _read_int(f"{hw}/fan{num}_input") is not None
                lbl = f"Fan #{num} PWM duty" if has_fan else f"PWM #{num} duty"
                out[f"{hw}/pwm{num}"] = (group, f"{disp}: {lbl}", "%",
                                         val * 100.0 / vmax)
                continue
            m = re.match(r"^([a-z]+)(\d+)_(input|max)$", fn)
            if not m:
                continue
            kind, num, what = m.groups()
            if kind not in HWMON_KINDS:
                continue
            unit, div = HWMON_KINDS[kind]
            if what == "input":
                raw = _read_int(f"{hw}/{fn}")
                if raw is None:
                    continue
                unit, div = HWMON_KINDS[kind]
                val = raw / div
                if unit == "V" and val == 0:
                    continue  # non-existing rail
                if kind == "energy":
                    # hwmon energy inputs are cumulative mJ -> live watts
                    key = f"{hw}/{kind}{num}"
                    now = time.monotonic()
                    p = _ENERGY_PREV.get(key)
                    _ENERGY_PREV[key] = (now, val)
                    if p is None or now <= p[0]:
                        continue
                    val = (val - p[1]) / (now - p[0])
                    if val < 0:
                        continue  # counter wrap/reset
                    unit = "W"
                label = _read(f"{hw}/{kind}{num}_label")
                if not label and kind in ("power", "energy"):
                    label = _POWER_LABELS.get(chip)
                if not label:
                    base = {"temp": "Temp", "in": "Voltage", "curr": "Current",
                            "power": "Power", "fan": "Fan", "freq": "Freq",
                            "humid": "Humidity", "pulses": "Pulses",
                            "energy": "Energy"}[kind]
                    label = f"{base} #{int(num)}"
                out[f"{hw}/{kind}{num}"] = (group, f"{disp}: {label}", unit, val)
            else:
                m2 = re.match(r"^pwm(\d+)$", fn)
                if not m2:
                    continue
                num = m2.group(1)
                val = _read_int(f"{hw}/pwm{num}")
                if val is None:
                    continue
                vmax = _read_int(f"{hw}/pwm{num}_max") or 255
                if vmax <= 0:
                    continue
                has_fan = _read_int(f"{hw}/fan{num}_input") is not None
                lbl = f"Fan #{num} PWM Duty" if has_fan else f"PWM #{num} Duty"
                out[f"{hw}/pwm{num}"] = (group, f"{disp}: {lbl}", "%",
                                         val * 100.0 / vmax)


def _cpu_usage(out, prev):
    txt = _read("/proc/stat")
    if not txt:
        return
    for line in txt.splitlines():
        m = re.match(r"^cpu(\d*)\s+(.*)$", line)
        if not m:
            continue
        idx, rest = m.groups()
        f = [int(x) for x in rest.split()]
        idle = f[3] + (f[4] if len(f) > 4 else 0)
        allv = sum(f)
        busy = allv - idle
        key = f"_cpustat:{idx}"
        p = prev.get(key)
        if p:
            d_all = allv - p[0]
            d_busy = busy - p[1]
            pct = 100.0 * d_busy / d_all if d_all > 0 else 0.0
            if idx == "":
                out["cpu:total"] = ("CPU", "CPU Total", "%", pct)
            else:
                out[f"cpu:{idx}"] = ("CPU", f"CPU Core #{int(idx) + 1}", "%", pct)
        prev[key] = (allv, busy)


def _cpu_freq(out):
    any_cf = False
    for i in range(0, 64):
        f = _read_int(f"/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_cur_freq")
        if f is None:
            break
        any_cf = True
        out[f"cf:{i}"] = ("CPU", f"CPU Core #{i + 1} Speed", "MHz", f / 1000.0)
    if not any_cf:
        txt = _read("/proc/cpuinfo") or ""
        vals = [float(l.split(":")[1]) for l in txt.splitlines()
                if l.startswith("cpu MHz")]
        if vals:
            out["cpu:mhz"] = ("CPU", "CPU Frequency (proc)", "MHz",
                              sum(vals) / len(vals))


def _memory_sensors(out):
    mi = {}
    for line in (_read("/proc/meminfo") or "").splitlines():
        k, _, v = line.partition(":")
        mi[k] = int(v.split()[0])
    if "MemTotal" in mi and "MemAvailable" in mi:
        used = (mi["MemTotal"] - mi["MemAvailable"]) / 1048576.0
        tot = mi["MemTotal"] / 1048576.0
        out["mem:used"] = ("Memory", "RAM Used", "GB", used)
        out["mem:pct"] = ("Memory", "Memory Used", "%", 100.0 * used / tot)
    if mi.get("SwapTotal"):
        out["mem:swap"] = ("Memory", "Swap Used", "GB",
                           (mi["SwapTotal"] - mi.get("SwapFree", 0)) / 1048576.0)
    if "Cached" in mi:
        out["mem:cache"] = ("Memory", "Cache", "GB", mi["Cached"] / 1048576.0)


def _disk_io(out, prev, interval):
    if interval <= 0:
        return
    for name in _physical_disks():
        stat = _read(f"/sys/block/{name}/stat")
        if not stat:
            continue
        f = [int(x) for x in stat.split()]
        # f[2] sectors read, f[6] sectors written
        p = prev.get(f"_blk:{name}")
        if p:
            rr = (f[2] - p[0]) * 512 / interval
            ww = (f[6] - p[1]) * 512 / interval
            if rr > 1024 or ww > 1024:
                out[f"io:{name}:r"] = ("Storage", f"{name} Read", "MB/s", rr / 1048576.0)
                out[f"io:{name}:w"] = ("Storage", f"{name} Write", "MB/s", ww / 1048576.0)
        prev[f"_blk:{name}"] = (f[2], f[6])


def _net_io(out, prev, interval):
    if interval <= 0:
        return
    for iface in sorted(glob.glob("/sys/class/net/*")):
        name = os.path.basename(iface)
        if name == "lo" or name == "bonding_masters":
            continue
        rx = _read_int(f"{iface}/statistics/rx_bytes")
        tx = _read_int(f"{iface}/statistics/tx_bytes")
        if rx is None or tx is None:
            continue
        p = prev.get(f"_net:{name}")
        if p:
            r = (rx - p[0]) * 8 / interval / 1e6
            t = (tx - p[1]) * 8 / interval / 1e6
            if r > 0.005 or t > 0.005:
                out[f"net:{name}:rx"] = ("Network", f"{name} Receive", "Mbit/s", r)
                out[f"net:{name}:tx"] = ("Network", f"{name} Transfer", "Mbit/s", t)
        prev[f"_net:{name}"] = (rx, tx)


_NV_CACHE = {"ts": 0.0, "rows": []}


def _gpu_sensors(out, tick):
    now = time.time()
    if shutil.which("nvidia-smi"):
        if now - _NV_CACHE["ts"] > 2.0:
            res = _run(["nvidia-smi",
                        "--query-gpu=index,name,temperature.gpu,fan.speed,"
                        "power.draw,memory.used,utilization.gpu,clocks.sm",
                        "--format=csv,noheader,nounits"], timeout=4)
            _NV_CACHE["rows"] = [l.strip().split(",") for l in res.strip().splitlines()] \
                if res else []
            _NV_CACHE["ts"] = now
        for row in _NV_CACHE["rows"]:
            if len(row) < 8:
                continue
            idx, name, temp, fan, pow_, mem, util, clk = row[:8]

            def _f(x):
                try:
                    return float(x)
                except (TypeError, ValueError):
                    return None

            tag = f"gpu:{idx}"
            n = f"NV{idx}"
            readings = (
                ("t", "Temperature", "\u00b0C", _f(temp)),
                ("fan", "Fan Speed", "%", _f(fan)),
                ("p", "Power", "W", _f(pow_)),
                ("m", "Memory Used", "MB", _f(mem)),
                ("u", "Core Utilization", "%", _f(util)),
                ("c", "Core Clock", "MHz", _f(clk)),
            )
            for key, label, unit, v in readings:
                if v is not None:
                    out[f"{tag}:{key}"] = ("GPU", f"{n} {label}", unit, v)
        # amdgpu / intel busy percent
        for card in sorted(glob.glob("/sys/class/drm/card[0-9]*/device/gpu_busy_percent")):
            v = _read_int(card)
            if v is not None:
                cid = os.path.basename(os.path.dirname(os.path.dirname(card)))
                out[f"gpu:{cid}:busy"] = ("GPU", f"{cid} Utilization", "%", float(v))


def _battery_sensors(out):
    for ps in sorted(glob.glob("/sys/class/power_supply/BAT*")):
        name = os.path.basename(ps)
        cap = _read_int(f"{ps}/capacity")
        if cap is not None:
            out[f"bat:{name}:cap"] = ("Power", f"{name} Charge", "%", float(cap))
        vol = _read_int(f"{ps}/voltage_now")
        if vol:
            out[f"bat:{name}:v"] = ("Power", f"{name} Voltage", "V", vol / 1e6)
        cur = _read_int(f"{ps}/current_now")
        if cur:
            out[f"bat:{name}:a"] = ("Power", f"{name} Amps", "A", abs(cur) / 1e6)


def sensors(tick, prev, interval):
    """Collect all live sensor values."""
    out = {}
    try:
        _hwmon_sensors(out)
    except OSError:
        pass
    _cpu_usage(out, prev)
    _cpu_freq(out)
    _memory_sensors(out)
    _disk_io(out, prev, interval)
    _net_io(out, prev, interval)
    _gpu_sensors(out, tick)
    _battery_sensors(out)
    _msr_sensors(out)
    return out


def _msr_sensors(out):
    """Intel RAPL power + real per-core P-states; self-disables when
    MSRs are absent/stubbed (AMD, containers, most VMs)."""
    try:
        from . import msr
        cpufreq_present = any(k.endswith(":freq") for k in out)
        msr.collect(out, skip_core_freq=cpufreq_present)
    except Exception:
        pass


# ------------------------------------------------------------- dispatch
# Windows (x64 / ARM64): swap in the WMI-backed collector (ohi/winhw.py).
# Everything else (GUI, TUI, report, CSV, HTTP) is platform-agnostic.
if os.name == "nt":  # pragma: no cover - exercised on Windows targets
    from .winhw import scan, sensors  # noqa: F401,F811
