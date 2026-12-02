# Changelog

All notable changes, newest first. GitHub Release notes mirror the matching entry.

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
