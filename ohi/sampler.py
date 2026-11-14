"""Sampler: periodic sensor collection with history + running stats."""
import time

from . import sources
from .models import Sensor


class Sampler:
    def __init__(self, interval=1.0):
        self.interval = interval
        self.sensors = {}          # sid -> Sensor
        self.order = []            # stable insertion order
        self._prev = {}            # prev raw counters for rate math
        self._last_time = None
        self.tick = 0
        self.summary = None

    def scan(self):
        if self.summary is None:
            self.summary = sources.scan()
        return self.summary

    def update(self):
        now = time.time()
        interval = now - self._last_time if self._last_time else self.interval
        self._last_time = now
        vals = sources.sensors(self.tick, self._prev, interval or self.interval)
        for sid, (group, name, unit, value) in vals.items():
            s = self.sensors.get(sid)
            if s is None:
                s = Sensor(sid, group, name, unit)
                self.sensors[sid] = s
                self.order.append(sid)
            elif s.unit != unit:
                s.unit = unit
            s.update(value)
        self.tick += 1
        return self.sensors

    def groups(self):
        g = {}
        for sid in self.order:
            s = self.sensors[sid]
            g.setdefault(s.group, []).append(s)
        return g
