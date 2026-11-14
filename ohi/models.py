"""Core data model: sensors with history and running min/avg/max."""
from collections import deque

# decimals used when formatting a value for display, per unit
UNIT_DECIMALS = {
    "\u00b0C": 1,
    "%": 1,
    "RPM": 0,
    "V": 3,
    "A": 2,
    "W": 2,
    "MHz": 1,
    "GB": 2,
    "MB/s": 2,
    "KB/s": 0,
    "Mbit/s": 1,
    "%RH": 1,
    "mV": 0,
}

HISTORY_LEN = 1800  # 30 min at 1 s


class Sensor:
    __slots__ = ("sid", "group", "name", "unit", "value", "history",
                 "vmin", "vmax", "vsum", "n", "new")

    def __init__(self, sid, group, name, unit=""):
        self.sid = sid
        self.group = group
        self.name = name
        self.unit = unit
        self.value = None
        self.history = deque(maxlen=HISTORY_LEN)
        self.vmin = None
        self.vmax = None
        self.vsum = 0.0
        self.n = 0
        self.new = True

    def update(self, v):
        if v is None:
            return
        self.value = v
        self.history.append(v)
        if self.vmin is None or v < self.vmin:
            self.vmin = v
        if self.vmax is None or v > self.vmax:
            self.vmax = v
        self.vsum += v
        self.n += 1
        self.new = False

    @property
    def avg(self):
        return self.vsum / self.n if self.n else None

    def fmt(self, v=None):
        v = self.value if v is None else v
        if v is None:
            return "-"
        d = UNIT_DECIMALS.get(self.unit, 1)
        if abs(v) >= 10000:
            d = 0
        return f"{v:.{d}f}"

    @property
    def unit_str(self):
        return f" {self.unit}" if self.unit else ""


def human_size(nbytes):
    try:
        n = float(nbytes)
    except (TypeError, ValueError):
        return str(nbytes)
    for u in ("B", "KB", "MB", "GB", "TB", "PB"):
        if n < 1024 or u == "PB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024.0


def human_rate(bps):
    if bps is None:
        return "-"
    return human_size(bps) + "/s"
