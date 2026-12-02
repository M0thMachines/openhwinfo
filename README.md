# openhwinfo

HWiNFO64-style hardware information & sensor utility for **Linux x86-64 (Intel/AMD)
and ARM64** (Raspberry Pi 3+/4/5, NVIDIA Jetson, Ampere, Qualcomm Oryon/Snapdragon,
AWS Graviton, Apple Silicon Linux…). Pure Python 3.8+ stdlib, so the same package
runs on any arch; the CPU layer decodes ARM MIDR (implementer/part → Cortex/Neoverse/
Oryon names, big.LITTLE clusters, `Features` ISA flags).
Two frontends sharing one collector core: **PyQt5 GUI** and **rich terminal TUI**,
plus headless `scan`/`sensors` modes for SSH sessions and benchmark runs.

**Latest release: [v0.2.0](https://github.com/M0thMachines/openhwinfo/releases/latest)**
· source: [github.com/M0thMachines/openhwinfo](https://github.com/M0thMachines/openhwinfo)
· changes: [CHANGELOG.md](CHANGELOG.md)

## Usage
```
python3 -m ohi gui              # graphical main window (summary tree + sensors + graphs)
python3 -m ohi tui              # live terminal dashboard (l=log, g=graph, r=report, q=quit)
python3 -m ohi scan --json      # one-shot hardware summary (JSON)
python3 -m ohi scan --report r.txt --csv s.csv
python3 -m ohi sensors --seconds 300 --csv run.csv   # headless logging for benches
```
Run as **root** to unlock DIMM SPD (dmidecode), SMART details, disk serials.
Non-root degrades gracefully — nothing crashes.

## Install (Debian/Ubuntu, amd64 or arm64)
From the latest release tarball (evergreen URL — always the newest release):
```
curl -fsSL -o openhwinfo.tar.gz \
  https://github.com/M0thMachines/openhwinfo/releases/latest/download/openhwinfo-latest.tar.gz
tar xzf openhwinfo.tar.gz && cd openhwinfo && sudo ./install.sh
```
Or clone the source:
```
git clone https://github.com/M0thMachines/openhwinfo
cd openhwinfo && sudo ./install.sh
```
`install.sh` installs python3-pyqt5 python3-rich dmidecode smartmontools pciutils
usbutils, copies the package to /opt/openhwinfo, and adds an `openhwinfo` launcher
plus desktop entry.

## HWiNFO feature parity (v0.2)
| HWiNFO feature | status |
|---|---|
| System summary tree (board/BIOS/CPU/RAM/GPU/storage/net/USB/PCI) | ✅ |
| Live sensor table with min/avg/max since start | ✅ |
| History graphs (per-sensor, selectable) | ✅ GUI grid, ✅ TUI sparklines |
| CSV logging / snapshot / text report | ✅ |
| Motherboard sensors via hwmon (IT87/NUVOTON etc: temps, voltages, fans, pumps) | ✅ |
| CPU: usage per core, speed, temp (k10temp/coretemp/zenpower), cache, flags, topology | ✅ |
| CPU ARM64: MIDR core decode (big.LITTLE), ARMv8/v9 arch, SVE/SME/NEON flags | ✅ |
| Memory usage + DIMM SPD (root) | ✅ |
| NVIDIA sensors (nvidia-smi) + AMD/Intel GPU via drm hwmon | ✅ |
| NVMe temps, disk I/O rates, SMART basics (root) | ✅ |
| Network throughput, links | ✅ |
| Battery sensors | ✅ |
| Tray icon, popups/alerts, shared-memory sensor API | ❌ roadmap |
| Per-core MSR power (RAPL/tdpsensor via `/dev/cpu/*/msr`), PCIe/SVID deep decode | ❌ roadmap |

## Roadmap
1. RAPL power sensors (root, `/dev/cpu/*/msr`), per-core P-states via `turbostat`
2. Sensor alerts + tray icon (PyQt) 
3. JSON/HTTP sensor export for benchmark pipelines
4. ~~ARM / other arches~~ ✅ v0.2 (aarch64 verified: MIDR decode + full stack in arm64 LXC)

## Layout
```
ohi/sources.py   collectors (scan + sensors) — pure python + sysfs + shell tools
ohi/sampler.py   tick loop, history (30 min), running min/avg/max
ohi/tui.py       rich Live dashboard
ohi/gui.py       PyQt5 window: summary tree | sensor table | graph grid
ohi/logging_csv.py, ohi/report.py   logging & exports
```
