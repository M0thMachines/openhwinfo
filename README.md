# openhwinfo

![GUI](docs/screenshot.png)

Also ships a **light** theme (and system-follow) — switch from the header:

![GUI light theme](docs/screenshot-light.png)

HWiNFO64-style hardware information & sensor utility for **Linux x86-64 (Intel/AMD)
and ARM64** (Raspberry Pi 3+/4/5, NVIDIA Jetson, Ampere, Qualcomm Oryon/Snapdragon,
AWS Graviton, Apple Silicon Linux…) **and Windows x64 / ARM64 (WoA, Snapdragon X)**.
On Linux it is pure Python 3.8+ stdlib, so the same package
runs on any arch; the CPU layer decodes ARM MIDR (implementer/part → Cortex/Neoverse/
Oryon names, big.LITTLE clusters, `Features` ISA flags). On Windows the same GUI/TUI
runs on WMI + nvidia-smi + smartctl data (x64 uses PyQt5, ARM64 uses PyQt6).
Two frontends sharing one collector core: **PyQt GUI** and **rich terminal TUI**,
plus headless `scan`/`sensors` modes for SSH sessions and benchmark runs.

**Latest release: [v0.7.0](https://github.com/M0thMachines/openhwinfo/releases/latest)**
· source: [github.com/M0thMachines/openhwinfo](https://github.com/M0thMachines/openhwinfo)
· changes: [CHANGELOG.md](CHANGELOG.md)

## Usage
```
python3 -m ohi gui              # graphical main window (summary tree + sensors + graphs)
python3 -m ohi tui              # live terminal dashboard (l=log, g=graph, r=report, q=quit)
python3 -m ohi scan --json      # one-shot hardware summary (JSON)
python3 -m ohi scan --report r.txt --csv s.csv
python3 -m ohi sensors --seconds 300 --csv run.csv   # headless logging for benches
python3 -m ohi sensors --alerts        # + threshold alerts (openhwinfo alerts --init)
python3 -m ohi serve --port 18080      # HTTP: /sensors.json /sensors.csv /scan.json
python3 -m ohi alerts --init           # create example alert rules (JSON)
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

## Install (Windows x64 / ARM64)
No installer needed — download the portable bundle for your arch from the
[latest release](https://github.com/M0thMachines/openhwinfo/releases/latest)
(`openhwinfo-windows-x64.zip` or `openhwinfo-windows-arm64.zip`), unzip anywhere,
then:

```
run-gui.bat            :: GUI
run.bat sensors        :: live sensor table in the terminal
run.bat scan           :: headless summary tree (JSON with --json)
run.bat serve 8080     :: HTTP/JSON sensor export
```

Each bundle contains its own embedded Python (x64 or ARM64) + Qt — nothing is
installed system-wide. Windows sensors are whatever WMI / nvidia-smi / smartctl
expose: CPU load & clock, RAM, network/disk throughput, ACPI thermal zones
(admin + firmware support required), battery, NVIDIA GPU stats, SMART. Fans and
voltages are only visible when the firmware reports them; nothing is fabricated.

## HWiNFO feature parity (v0.3)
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
| PCIe link speed/width current vs max per device | ✅ v0.3 |
| Package/core/DRAM power (Intel RAPL, root) | ✅ v0.3 (graceful on AMD/VM) |
| AMD power: k10temp (kernel ≥6.13) / zenpower / amd_energy → CPU Package Power; amdgpu → GPU Power | ✅ v0.4 |
| SMART deep decode: NVMe wear/spare/TB written, ATA attrs + attention flags, self-test log | ✅ v0.5 |
| Fan PWM duty % sensors (read-only) | ✅ v0.5 |
| Modern dark GUI theme: summary cards, grouped sensor table, threshold coloring, live area graphs | ✅ v0.6 |
| Light / dark / system-follow GUI themes with header switcher | ✅ v0.6.1 |
| Windows backend: x64 + ARM64/WoA, WMI scan tree, live CPU/RAM/net/disk/battery + smartctl/nvidia-smi | ✅ v0.7 |
| Per-core current P-state ratio (Intel MSR, root) | ✅ v0.3 (graceful on AMD/VM) |
| Threshold alerts (JSON rules, edges + hysteresis, log) | ✅ v0.3 |
| Tray icon + alert popups (GUI) | ✅ v0.3 |
| HTTP/JSON sensor export for pipelines/dashboards | ✅ v0.3 (`ohi serve`) |
| SVID deep decode, shared-memory sensor API, fan control | ❌ roadmap |

## Roadmap
1. ~~RAPL power sensors (root, `/dev/cpu/*/msr`), per-core P-states~~ ✅ v0.3 (Intel; AMD CPUs expose no RAPL MSRs — module self-disables)
2. ~~Sensor alerts + tray icon (PyQt)~~ ✅ v0.3
3. ~~JSON/HTTP sensor export for benchmark pipelines~~ ✅ v0.3 (`ohi serve`)
4. ~~ARM / other arches~~ ✅ v0.2 (aarch64 verified: MIDR decode + full stack in arm64 LXC)
5. ~~AMD power~~ ✅ v0.4 (auto-named CPU/GPU power inputs from k10temp/zenpower/amd_energy/amdgpu)
6. ~~SMART deep decode~~ ✅ v0.5 (NVMe + ATA attribute decode, health attention flags)
7. ~~GUI visual overhaul~~ ✅ v0.6 (HWiNFO-style dark theme: summary cards, grouped sensor grid, threshold coloring, live trend graphs)
8. ~~Windows port~~ ✅ v0.7 (x64 + ARM64/WoA portable bundles; WMI collector — sensors limited to what firmware/driver expose, never fabricated)
9. SVID/VR decode; shared-memory sensor API; fan control (write)

## Layout
```
ohi/sources.py   collectors (scan + sensors) — pure python + sysfs + shell tools
ohi/winhw.py     Windows backend (WMI via PowerShell, nvidia-smi, smartctl)
ohi/sampler.py   tick loop, history (30 min), running min/avg/max
ohi/msr.py       Intel RAPL power + per-core P-state via /dev/cpu/*/msr (root)
ohi/alerts.py    threshold rules (JSON), edge detect + hysteresis, log
ohi/serve.py     HTTP export: /sensors.json /sensors.csv /scan.json
ohi/tui.py       rich Live dashboard
ohi/gui.py       PyQt5 window: summary tree | sensor table | graph grid | tray alerts
ohi/logging_csv.py, ohi/report.py   logging & exports
```
