#!/usr/bin/env bash
# openhwinfo installer (Debian/Ubuntu)
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ "$(id -u)" != 0 ]; then echo "run as root (or: sudo $0)"; exit 1; fi

apt-get install -y --no-install-recommends \
    python3 python3-pyqt5 python3-rich dmidecode smartmontools pciutils usbutils

install -d /opt/openhwinfo
cp -r "$HERE/ohi" /opt/openhwinfo/
cat >/usr/local/bin/openhwinfo <<'EOF'
#!/usr/bin/env bash
exec python3 -m ohi "$@"
EOF
chmod +x /usr/local/bin/openhwinfo
cat >/usr/share/applications/openhwinfo.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=openhwinfo
Comment=Hardware information and sensors (HWiNFO-style)
Exec=openhwinfo gui
Icon=utilities-system-monitor
Categories=System;Monitor;
EOF
echo "installed. usage: openhwinfo gui | openhwinfo tui | openhwinfo scan"
echo "tip: run 'sudo openhwinfo gui' for DIMM SPD / SMART / serial details."
