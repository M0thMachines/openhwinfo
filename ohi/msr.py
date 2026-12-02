"""Power & P-state telemetry via MSRs (/dev/cpu/N/msr, root).

Implements Intel RAPL package/core/DRAM/platform power and per-core
current-performance (actual P-state) reads. Everything is probe-driven:
unsupported CPUs (AMD), containers without /dev/cpu, or missing kernel
msr module degrade to nothing — never crash, never spam.
"""
import glob
import os
import time

MSR_RAPL_POWER_UNIT = 0x606
MSR_PKG_ENERGY_STATUS = 0x611
MSR_PP0_ENERGY_STATUS = 0x639
MSR_DRAM_ENERGY_STATUS = 0x63C
MSR_PLATFORM_ENERGY_STATUS = 0x641
MSR_PERF_STATUS = 0x198

# display name -> (energy MSR, unit key, counter mask)
RAPL_DOMAINS = [
    ("Package Power (RAPL)", MSR_PKG_ENERGY_STATUS, "pkg", 0xFFFFFFFF),
    ("Cores Power (RAPL)", MSR_PP0_ENERGY_STATUS, "core", 0xFFFFFFFF),
    ("DRAM Power (RAPL)", MSR_DRAM_ENERGY_STATUS, "dram", 0xFFFFFFFF),
    ("Platform Power (RAPL)", MSR_PLATFORM_ENERGY_STATUS, "plat", 0xFFFFFFFF),
]


def _online_cpus():
    cpus = []
    for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*"):
        if os.path.exists(f"{p}/online") or os.path.exists(f"{p}/cpufreq"):
            try:
                cpus.append(int(os.path.basename(p)[3:]))
            except ValueError:
                pass
    return sorted(cpus)


class MsrPower:
    def __init__(self):
        self.fds = {}
        self.units = None          # unit key -> joules per count
        self.energy = {}           # display name -> (last count, last ts)
        self.disabled = False
        self.probes = 0
        self.got_power = False
        self.perf_ok = None

    def _rd(self, cpu, msr):
        try:
            fd = self.fds.get(cpu)
            if fd is None:
                fd = os.open(f"/dev/cpu/{cpu}/msr", os.O_RDONLY)
                self.fds[cpu] = fd
            return int.from_bytes(os.pread(fd, 8, msr), "little")
        except OSError:
            return None

    def _init_units(self):
        v = self._rd(0, MSR_RAPL_POWER_UNIT)
        if not v:
            return False
        eu = (v >> 16) & 0xF          # pkg/core/platform energy unit
        du = (v >> 24) & 0xF          # DRAM energy unit
        self.units = {"pkg": 2.0 ** -eu, "core": 2.0 ** -eu,
                      "plat": 2.0 ** -eu, "dram": 2.0 ** -du}
        return True

    def sensors(self, out, skip_core_freq=False):
        if self.disabled:
            return
        cpus = _online_cpus()
        if not cpus:
            self.disabled = True
            return
        if self.units is None and not self._init_units():
            self.disabled = True
            return
        now = time.time()
        cpu0 = cpus[0]
        for name, msr, ukey, mask in RAPL_DOMAINS:
            v = self._rd(cpu0, msr)
            if v is None:
                continue
            v &= mask
            prev = self.energy.get(name)
            self.energy[name] = (v, now)
            if prev is None or now <= prev[1]:
                continue
            # counters are n-bit wrapping; delta mod 2^n
            dcount = (v - prev[0]) & mask
            watts = dcount * self.units[ukey] / (now - prev[1])
            self.probes += 1
            if watts > 0:
                self.got_power = True
                sid = "msr:rapl:" + ukey
                out[sid] = ("Power", name, "W", watts)
        # a live CPU always accumulates energy; all-zero counters forever
        # means the MSRs are stubbed (VM) or absent -> stop probing
        if self.probes >= 8 and not self.got_power:
            self.disabled = True
        if skip_core_freq or self.perf_ok is False:
            return
        ratios = {}
        for c in cpus:
            v = self._rd(c, MSR_PERF_STATUS)
            if v is None:
                continue
            ratio = (v >> 32) & 0xFFFF          # bits 47:32, ×100 MHz
            if ratio:
                ratios[c] = ratio * 100.0
        if not ratios:
            self.perf_ok = False
            return
        self.perf_ok = True
        for c, mhz in ratios.items():
            out[f"msr:core{c}:pstate"] = ("CPU", f"Core c{c} P-state (MSR)",
                                          "MHz", mhz)


_inst = None


def collect(out, skip_core_freq=False):
    global _inst
    if _inst is None:
        _inst = MsrPower()
    _inst.sensors(out, skip_core_freq)
