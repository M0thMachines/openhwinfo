"""Threshold alerts — HWiNFO-style custom alerts.

Rules are JSON, matched with globs against sensor name / sid / group:
  {"group": "CPU", "name": "Tdie", "max": 90, "min": null}
Search order: $OPENHWINFO_ALERTS, ./openhwinfo_alerts.json,
~/.config/openhwinfo/alerts.json, /etc/openhwinfo/alerts.json.
Falls back to one safe default (CPU group max 90 °C) so out-of-box
behaviour is useful but quiet.
"""
import fnmatch
import json
import os
import time

CONFIG_PATHS = [
    "openhwinfo_alerts.json",
    os.path.expanduser("~/.config/openhwinfo/alerts.json"),
    "/etc/openhwinfo/alerts.json",
]

DEFAULT_RULES = [
    {"group": "CPU", "unit": "\u00b0C", "max": 90},
]

EXAMPLE_RULES = [
    {"group": "CPU", "name": "Tdie", "unit": "\u00b0C", "max": 85},
    {"group": "CPU", "unit": "\u00b0C", "max": 90},
    {"name": "Package Power*", "unit": "W", "max": 200},
    {"name": "Fan *", "unit": "RPM", "min": 300},
]


def load(path=None):
    paths = [path] if path else [os.environ.get("OPENHWINFO_ALERTS")] + CONFIG_PATHS
    for p in paths:
        if p and os.path.exists(p):
            try:
                with open(p) as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    data = data.get("alerts", [])
                return [r for r in data if isinstance(r, dict)]
            except (OSError, ValueError):
                return list(DEFAULT_RULES)
    return list(DEFAULT_RULES)


def init_config(path="openhwinfo_alerts.json"):
    with open(path, "w") as fh:
        json.dump(EXAMPLE_RULES, fh, indent=2)
        fh.write("\n")
    return path


class AlertEngine:
    """Stateful edge detector: fires once per crossing, clears with 2 %
    hysteresis so a sensor hovering on a threshold cannot spam alerts."""

    def __init__(self, rules=None):
        self.rules = rules if rules is not None else load()
        self.state = {}                  # (sid, kind) -> True while alerting
        self.n_alerts = 0

    @staticmethod
    def _match(rule, sensor):
        g = rule.get("group")
        if g and not fnmatch.fnmatch(sensor.group, g):
            return False
        u = rule.get("unit")
        if u and sensor.unit != u:
            return False
        pat = rule.get("name", "*")
        return bool(fnmatch.fnmatch(sensor.name, pat)
                    or fnmatch.fnmatch(sensor.sid, pat))

    def check(self, sampler):
        events = []
        for sid in sampler.order:
            s = sampler.sensors[sid]
            if s.value is None:
                continue
            for rule in self.rules:
                if not self._match(rule, s):
                    continue
                for kind in ("max", "min"):
                    thr = rule.get(kind)
                    if thr is None:
                        continue
                    key = (sid, kind)
                    active = self.state.get(key, False)
                    breach = s.value > thr if kind == "max" else s.value < thr
                    edge = max(abs(thr) * 0.02, 1e-9)
                    clear = (s.value < thr - edge if kind == "max"
                             else s.value > thr + edge)
                    if breach and not active:
                        self.state[key] = True
                        self.n_alerts += 1
                        events.append((s, kind, thr))
                    elif active and not breach and clear:
                        self.state[key] = False
                        events.append((s, kind + "-clear", thr))
        return events

    @staticmethod
    def text(ev):
        s, kind, thr = ev
        if kind.endswith("-clear"):
            return (f"cleared: [{s.group}] {s.name} back to "
                    f"{s.fmt()}{s.unit_str} (thr {s.fmt(thr)})")
        word = "exceeds" if kind == "max" else "below"
        return (f"[{s.group}] {s.name} = {s.fmt()}{s.unit_str} "
                f"{word} threshold {s.fmt(thr)}{s.unit_str}")

    def report_events(self, events, log_path="openhwinfo_alerts.log"):
        for ev in events:
            line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {self.text(ev)}"
            print(line, flush=True)
            if log_path:
                try:
                    with open(log_path, "a") as fh:
                        fh.write(line + "\n")
                except OSError:
                    pass
