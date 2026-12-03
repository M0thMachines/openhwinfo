# Changelog

All notable changes, newest first. GitHub Release notes mirror the matching entry.

## [v0.7.0] — 2026-12-03 — Windows x64 + ARM64 (WoA)
### Added
- **Windows backend** (`ohi/winhw.py`): full WMI-backed scan tree
  (computer/BIOS/board, CPUID family-model-stepping decode, DIMMs, GPU,
  disks, NICs, battery, USB/PCI devices) plus live sensors — CPU total/per-core
  load, clock, RAM, ACPI thermal zones, battery, per-NIC Mbit/s, disk MB/s.
- nvidia-smi GPU sensors and **smartctl deep SMART decode on Windows** when
  installed; WMI-only machines degrade gracefully (no fabricated sensors).
- Streaming sensor loop: one persistent PowerShell process emits one JSON
  snapshot per second (no per-tick process spawn).
- **PyQt6 fallback** in the GUI (PyQt5 has no win_arm64 wheel); Linux keeps
  PyQt5, behavior unchanged.
- Portable Windows bundles released as assets:
  `openhwinfo-windows-x64.zip`, `openhwinfo-windows-arm64.zip` — embedded
  Python + Qt per arch, run via `run.bat` / `run-gui.bat`, no install.
### Tests
- `test_win_synth.py`: offline WMI fixture tests for sensor mapping, CPUID
  decode, WMI datetime parsing and scan-tree assembly (runs on any OS).

## [v0.6.1] — 2026-12-03 — light / dark / system themes
### Added
- **Theme switcher**: `Theme:` button in the header bar with **Light**,
  **Dark** and **System** options. System follows the desktop's GTK
  `color-scheme` / prefer-dark setting (falls back to dark when unknown).
- Choice persists in `~/.config/openhwinfo/theme`; CLI override:
  `python3 -m ohi gui --theme dark|light|system`.
- Light palette: white panels on soft grey, dark text, deeper curve colors
  tuned for light backgrounds — full parity with the dark skin (summary
  cards, grouped table, threshold tint, framed area graphs).
### Changed
- All GUI colors centralized in DARK/LIGHT palette dicts.

## [v0.6.0] — 2026-12-03 — modern dark GUI theme
### Changed
- **GUI restyled** to match HWiNFO64 / modern system-info tools:
  - Custom dark palette (Fusion + stylesheet): slate panels, rounded
    borders, styled header sections, slim scrollbars, themed tooltips.
  - Header bar with app title, version chip, root/non-root chip and flat
    action buttons (Save report / Save CSV / Rescan / Start logging);
    menu bar hidden (actions + shortcuts kept).
  - **Summary card** above the tree: OS, Kernel, CPU, logical CPUs, GPU,
    RAM, Board headline facts.
  - Sensor table is now **grouped** with section header rows
    (CPU / MEMORY / MAINBOARD / GPU …), unit folded into each value
    column, monospace right-aligned numbers, temperature values tinted
    amber ≥75 °C and red ≥90 °C, alternating row stripes.
  - History graphs draw **filled area curves**, avg added to the
    per-graph header, hottest sensors auto-selected ~2 s after launch.

## [v0.5.0] — 2026-12-02 — SMART deep decode + PWM duty
### Added
- **SMART deep decode** in `scan`/report (root, smartctl `-j -x`):
  - NVMe: health, **wear %**, available spare %, **host writes/reads** (TB),
    power-on hours, power cycles, unsafe shutdowns, media errors, error-log
    entries, critical-warning code, temperature.
  - ATA/SATA: attribute table decoded — reallocated/pending/uncorrectable
    sectors, CRC errors, load cycles, head hours, wear indicators, total
    writes; **SMART Attention** line flags any attribute that breached its
    threshold or ever failed; **Self-Tests** summary (count + failures).
- **Fan PWM duty sensors** (`pwm*` hwmon outputs) as % of `pwm*_max`, paired
  to their `fan*_input` ("Fan #1 PWM duty") — read-only, no control.
### Tested
- `test_hwmon_synth.py` now also mocks smartctl NVMe+ATA JSON and a fake
  fan-controller chip with PWM (x86 + ARM pass). CT130 live: storage table +
  sensor loop unchanged behavior. Full-metal SMART validation deferred to
  Tim's bare-metal Linux box — Proxmox host not used for testing.

## [v0.4.0] — 2026-12-02 — AMD power
### Added
- **AMD power sensors**: any `power*_input` exposed by CPU power drivers
  (`k10temp` on kernel ≥ 6.13, `zenpower` DKMS, EPYC/`amd_atl` stacks) is now
  reported as **CPU Package Power** in the CPU group; `amdgpu`/`i915`/`xe`
  power inputs are named **GPU Power** (GPU group) instead of `Power #1`.
- **hwmon energy counters → live watts**: cumulative `energy*_input` (mJ, e.g.
  the kernel `amd_energy` driver on recent APUs) is differentiated per tick into
  a W sensor with wrap/reset guards; grouped as CPU Package Power.
- `OPENHWINFO_HWMON` env override for the hwmon root (enables synthetic-hwmon
  tests; `test_hwmon_synth.py` covers all three paths).
### Notes
- Client Ryzen/EPYC package power needs one of: kernel ≥ 6.13 (k10temp power),
  `zenpower`/`amd_atl` DKMS, or `amd_energy`. openhwinfo lights up
  automatically when present; without it nothing is faked (verified on a
  6.x-era k10temp that exposes no power input: GPU power shows, no CPU power,
  zero errors).

## [v0.3.0] — 2026-12-02 — HWiNFO parity: power, alerts, export, PCIe
### Added
- **Intel RAPL power sensors** via `/dev/cpu/*/msr` (root): Package / Cores (PP0) /
  DRAM / Platform power (W), energy-to-date and configured power limits. Units and
  counters are probed; module self-disables cleanly on AMD CPUs, VMs and containers
  (verified on a real AMD host: MSR plumbing reads TSC, unsupported MSRs disable it
  with zero crashes and zero fake sensors).
- **Per-core current P-state**: `CPU Current Ratio` per core from `MSR_PERF_STATUS`
  where exposed; skipped when cpufreq already reports it (no duplicates).
- **Threshold alerts engine** (`ohi alerts`): JSON rules with `name`/`group`/`unit`
  globs + `min`/`max`, hysteresis, single-shot edge per violation, events appended to
  `openhwinfo_alerts.log`. Rule file search: `$OPENHWINFO_ALERTS`,
  `./openhwinfo_alerts.json`, `~/.config/openhwinfo/alerts.json`,
  `/etc/openhwinfo/alerts.json`; `alerts --init` writes examples. Wired into
  `sensors --alerts` and the GUI (statusbar + tray popup + title alert count).
- **System tray icon + alert popups** in the GUI (gauge icon, Show/Hide/Quit menu).
- **HTTP sensor export** (`ohi serve --host --port --interval`): `/sensors.json`,
  `/sensors.csv`, `/scan.json`, `/healthz`, CORS enabled — feeds benchmark
  pipelines and web dashboards directly.
- **PCIe link report** in `scan`: current vs max speed/width per device, exposing
  down-negotiated links (e.g. GPU idling at 2.5 GT/s x4 vs max 16 GT/s x16).
### Fixed
- Default alert rule is unit-scoped (`°C`), so it can no longer fire on CPU
  frequency (MHz) sensors.

## [v0.2.0] — 2026-11-14 — ARM64

### Added
- Full ARM64 (aarch64) support, verified on a real aarch64 runtime:
  - MIDR core decode: implementer/part → Cortex / Neoverse / Cortex-X /
    Qualcomm Oryon / NVIDIA Denver-Carmel names; unknown parts show raw MIDR
    instead of failing
  - big.LITTLE: every distinct core cluster listed (e.g. Cortex-X4 + A720 + A520)
  - ARMv8-A / ARMv9 architecture identification
  - ARM `Features` ISA flag decode: NEON, SVE/SVE2/SME, AES/SHA1-2-3/SM3-4,
    bf16/i8mm, atomics, PAC, DIT…
  - vendor map: ARM, Qualcomm, Ampere, NVIDIA, Apple, Samsung, Marvell,
    Cavium, Broadcom, AMD
  - ARM thermal hwmon chips grouped under CPU (qcom_tsens, soc_thermal,
    core_thermal, thermal_hwmon)
- Evergreen release asset `openhwinfo-latest.tar.gz` (plus per-version tarball)
- CHANGELOG.md; GitHub install instructions in README

### Fixed
- CPU detection branch order: aarch64 is checked before x86 (QEMU's cpuinfo
  exposes both `model name` and `CPU implementer`, which mis-routed to x86)
- `bonding_masters` pseudo-interface filtered from network scan and sensors
- Network `Driver` only reported when `device/driver` is a real symlink
  (removes phantom `Driver=driver` in containers / veth interfaces)

### Changed
- Version 0.2.0; README documents ARM64 scope; feature-parity table updated

## [v0.1.0] — 2026-11-14 — Initial

- PyQt5 GUI: system summary tree, live sensor table with min/avg/max,
  per-sensor history graph grid, CSV logging, report export
- rich terminal TUI: live dashboard, sparklines, log/graph/report hotkeys
- Headless `scan` / `sensors` modes with JSON, text report, and HWiNFO-style
  CSV logging for benchmark runs
- Collectors (pure stdlib + sysfs): DMI board/BIOS, CPU (x86-64: vendor, model,
  topology, cpufreq, cache, flags), hwmon motherboards sensors, NVIDIA (nvidia-smi)
  and AMD/Intel GPU (drm hwmon), NVMe temps + disk I/O, SMART basics,
  memory usage + DIMM SPD (root), network throughput, battery
- Debian/Ubuntu `install.sh` (apt deps, /opt/openhwinfo, launcher, desktop entry)
