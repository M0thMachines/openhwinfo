"""CSV sensor logging (HWiNFO-style 'Log to file')."""
import csv
import os
import time


class CsvLogger:
    def __init__(self, path):
        self.path = path
        self.fh = None
        self.w = None
        self.cols = None

    def start(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self.fh = open(self.path, "w", newline="")
        self.w = csv.writer(self.fh)

    def log(self, sampler):
        if self.w is None:
            return
        order = sampler.order
        if self.cols is None:
            self.cols = [sampler.sensors[s].name + (f" [{sampler.sensors[s].unit}]"
                       if sampler.sensors[s].unit else "") for s in order]
            self.w.writerow(["Timestamp"] + self.cols)
            self._ids = list(order)
        row = [time.strftime("%Y.%m.%d %H:%M:%S")]
        for s in self._ids:
            sensor = sampler.sensors.get(s)
            row.append("" if sensor is None or sensor.value is None
                       else sensor.fmt())
        self.w.writerow(row)
        self.fh.flush()

    def stop(self):
        if self.fh:
            self.fh.close()
            self.fh = None
            self.w = None


def snapshot_csv(sampler, path):
    """One-shot CSV of current values."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Timestamp", "Group", "Sensor", "Value", "Unit",
                    "Min", "Avg", "Max"])
        ts = time.strftime("%Y.%m.%d %H:%M:%S")
        for sid in sampler.order:
            s = sampler.sensors[sid]
            if s.value is None:
                continue
            w.writerow([ts, s.group, s.name, s.fmt(), s.unit,
                        s.fmt(s.vmin), s.fmt(s.avg), s.fmt(s.vmax)])
