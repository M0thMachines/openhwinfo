"""Terminal UI: live HWiNFO-style sensor dashboard using rich."""
import os
import sys
import time

try:
    import tty, termios
    _HAS_TERMIOS = True
except ImportError:
    _HAS_TERMIOS = False

from rich.console import Console, Group
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import report
from .logging_csv import CsvLogger
from .sampler import Sampler

_SPARK = " ▁▂▃▄▅▆▇█"


def _sparkline(values, width):
    vals = list(values)[-width:]
    if len(vals) < 2:
        return Text("")
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    return Text("".join(_SPARK[1 + int((v - lo) * 7 / span)] for v in vals),
                style="bold green")


def _keys():
    """Non-blocking key read."""
    if not _HAS_TERMIOS:
        return ""
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        import select
        r, _, _ = select.select([sys.stdin], [], [], 0)
        return sys.stdin.read(1) if r else ""
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


class TUI:
    def __init__(self, interval=1.0, log_path=None):
        self.sampler = Sampler(interval)
        self.console = Console()
        self.log = CsvLogger(log_path) if log_path else None
        self.graph_sids = []
        self.running = True

    def build(self):
        top = Text()
        smry = self.sampler.summary or {}
        comp = smry.get("Computer", {})
        cpu = smry.get("Processor", {})
        top.append(f"openhwinfo  ", style="bold cyan")
        top.append(f"{comp.get('Hostname','')}  ")
        top.append(f"{cpu.get('Model','')}  ")
        top.append(f"{comp.get('Operating System','')}  ")
        top.append(f"[{self.sampler.tick} samples", style="dim")
        if self.log:
            top.append(f" | LOGGING {self.log.path}", style="bold green")
        top.append("]", style="dim")

        tbl = Table(expand=True)
        tbl.add_column("Sensor", overflow="fold")
        tbl.add_column("Current", justify="right", style="cyan")
        tbl.add_column("Min", justify="right")
        tbl.add_column("Avg", justify="right")
        tbl.add_column("Max", justify="right", style="magenta")
        for group, items in self.sampler.groups().items():
            tbl.add_row(Text(f"[{group}]", style="bold yellow"), "", "", "", "")
            for s in items:
                if s.value is None:
                    continue
                tbl.add_row(s.name, s.fmt() + s.unit_str, s.fmt(s.vmin),
                            s.fmt(s.avg), s.fmt(s.vmax))

        charts = []
        for sid in self.graph_sids:
            s = self.sampler.sensors.get(sid)
            if s and len(s.history) > 2:
                charts.append(_sparkline(s.history, self.console.width - 40))
                charts.append(Text(f"{s.name} {s.fmt()}{s.unit_str} "
                                   f"min {s.fmt(s.vmin)} max {s.fmt(s.vmax)}",
                                   style="green"))
        charts.append(Text("keys: [l]og  [g]raph hottest  [r]eport  [q]uit",
                           style="dim"))
        return Group(top, tbl, *charts)

    def pick_graph(self):
        temps = [sid for sid in self.sampler.order
                 if self.sampler.sensors[sid].unit == "\u00b0C"]
        if temps:
            self.graph_sids = temps[:min(4, len(temps))]

    def run(self):
        self.sampler.update()
        self.sampler.scan()
        self.pick_graph()
        if self.log:
            self.log.start()
        try:
            with Live(self.build(), console=self.console,
                      refresh_per_second=4) as live:
                while self.running:
                    k = _keys()
                    if k == "q":
                        break
                    elif k == "l":
                        if self.log:
                            self.log.stop()
                            p, self.log.path, self.log = (self.log.path, None, None)
                            self.console.print(f"logging stopped: {p}", style="yellow")
                        else:
                            self.log = CsvLogger(
                                f"openhwinfo_log_{time.strftime('%Y%m%d_%H%M%S')}.csv")
                            self.log.start()
                    elif k == "g":
                        self.pick_graph()
                    elif k == "r":
                        p = f"openhwinfo_report_{time.strftime('%Y%m%d_%H%M%S')}.txt"
                        report.write_report(self.sampler, p)
                        self.console.print(f"report written: {p}", style="yellow")
                    time.sleep(self.sampler.interval)
                    self.sampler.update()
                    if self.log:
                        self.log.log(self.sampler)
                    live.update(self.build())
        except KeyboardInterrupt:
            pass
        finally:
            if self.log:
                self.log.stop()


def run_tui(interval=1.0, log=None):
    if not sys.stdin.isatty():
        print("error: TUI requires a terminal (or use the GUI / --report)",
              file=sys.stderr)
        return 2
    TUI(interval, log).run()
    return 0
