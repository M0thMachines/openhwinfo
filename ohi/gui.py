"""PyQt5 GUI: HWiNFO-style main window.

Left:  system summary tree (scan)
Right: live sensor table (value / min / avg / max) + history graphs below
Toolbar/menu: CSV logging, report export, CSV snapshot, rescan.
"""
import sys
import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QHeaderView,
    QLabel, QMainWindow, QMenu, QSplitter, QSystemTrayIcon, QTableWidget,
    QTableWidgetItem, QToolBar, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget, QAction)

from . import report
from .alerts import AlertEngine
from .logging_csv import CsvLogger, snapshot_csv
from .sampler import Sampler

CURVE_COLORS = ["#ffd75e", "#5ec8ff", "#7dff9e", "#ff7d7d", "#d77dff",
                "#ffb35e", "#5effe0", "#ff5ea8"]


class SensorGraphs(QWidget):
    """Stacked per-sensor history graphs (HWiNFO 'Graphs' style)."""

    def __init__(self, sampler):
        super().__init__()
        self.sampler = sampler
        self.selected = []          # sids
        self.setMinimumHeight(240)
        self.setFont(QFont("Monospace", 8))

    def set_selection(self, sids):
        self.selected = sids
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#0d1117"))
        sel = [self.sampler.sensors[s] for s in self.selected
               if s in self.sampler.sensors and len(self.sampler.sensors[s].history) > 1]
        if not sel:
            p.setPen(QColor("#8b949e"))
            p.drawText(self.rect(), Qt.AlignCenter,
                       "select sensors in the table to plot history")
            return
        row_h = h // max(1, len(sel))
        for i, s in enumerate(sel[:max(1, h // 60)]):
            y0, y1 = i * row_h, (i + 1) * row_h - 2
            color = QColor(CURVE_COLORS[i % len(CURVE_COLORS)])
            vals = list(s.history)[-w:]
            vmin = min(vals)
            vmax = max(vals)
            if vmax - vmin < 1e-9:
                vmax = vmin + 1
            # frame + gridlines
            p.setPen(QPen(QColor("#21303f"), 1, Qt.DotLine))
            for gy in (0.25, 0.5, 0.75):
                yy = y0 + row_h * gy
                p.drawLine(0, int(yy), w, int(yy))
            p.setPen(QPen(QColor("#33414f")))
            p.drawRect(0, y0, w - 1, row_h - 2)
            # curve
            p.setPen(QPen(color, 1.4))
            n = len(vals)
            step = (w - 2) / max(1, n - 1)
            prev = None
            for j, v in enumerate(vals):
                x = 1 + j * step
                y = y1 - 1 - (v - vmin) / (vmax - vmin) * (row_h - 8) - 3
                if prev:
                    p.drawLine(int(prev[0]), int(prev[1]), int(x), int(y))
                prev = (x, y)
            # labels
            p.setPen(color)
            label = f"{s.name}  {s.fmt()}{s.unit_str}"
            p.drawText(4, y0 + 11, label)
            p.setPen(QColor("#8b949e"))
            p.drawText(w - 150, y0 + 11,
                       f"max {s.fmt(s.vmax)}  min {s.fmt(s.vmin)}")
        p.end()


class MainWindow(QMainWindow):
    def __init__(self, interval=1.0, log_path=None):
        super().__init__()
        self.setWindowTitle("openhwinfo — System Summary")
        self.resize(1280, 820)
        self.sampler = Sampler(interval)
        self.log = CsvLogger(log_path) if log_path else None
        self.tick_rows = {}     # sid -> table row
        self.row_sids = []
        self.tray = None        # set by run_gui when a tray is available
        self.alerts = AlertEngine()
        self.n_alerts = 0

        splitter = QSplitter(Qt.Horizontal)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabel("System Summary")
        self.tree.setColumnCount(1)
        splitter.addWidget(self.tree)

        right = QSplitter(Qt.Vertical)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Sensor", "Value", "Min", "Avg", "Max", "Unit"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, 6):
            self.table.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._sel_changed)
        right.addWidget(self.table)

        self.graphs = SensorGraphs(self.sampler)
        right.addWidget(self.graphs)
        right.setSizes([460, 320])
        splitter.addWidget(right)
        splitter.setSizes([430, 850])
        self.setCentralWidget(splitter)

        self._build_menu()
        self.status = self.statusBar()

        self.sampler.update()
        self._fill_tree(self.sampler.scan())
        self._refresh()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._refresh)
        self.timer.start(int(interval * 1000))

    # ---------- ui setup
    def _build_menu(self):
        m_file = self.menuBar().addMenu("&File")
        self.act_log = QAction("Start &logging", self, checkable=True)
        self.act_log.triggered.connect(self._toggle_log)
        for a in (self.act_log,
                  QAction("Save &report…", self, triggered=self._save_report),
                  QAction("Save sensor &snapshot CSV…", self, triggered=self._save_csv),
                  QAction("&Rescan summary", self, triggered=self._rescan),
                  QAction("&Quit", self, triggered=self.close)):
            m_file.addAction(a)
        tb = QToolBar("main")
        tb.addAction(self.act_log)
        self.addToolBar(tb)

    # ---------- actions
    def _toggle_log(self, on):
        if on:
            self.log = CsvLogger(
                f"openhwinfo_log_{time.strftime('%Y%m%d_%H%M%S')}.csv")
            self.log.start()
            self.act_log.setText("Stop logging")
        elif self.log:
            self.log.stop()
            self.log = None
            self.act_log.setText("Start logging")

    def _save_report(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save report", "openhwinfo_report.txt", "Text (*.txt)")
        if path:
            report.write_report(self.sampler, path)

    def _save_csv(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save CSV snapshot", "openhwinfo_sensors.csv", "CSV (*.csv)")
        if path:
            snapshot_csv(self.sampler, path)

    def _rescan(self):
        self.sampler.summary = None
        self._fill_tree(self.sampler.scan())

    # ---------- content
    def _fill_tree(self, node, parent=None):
        self.tree.clear()
        self._add_tree(node, self.tree.invisibleRootItem())
        self.tree.expandToDepth(0)

    def _add_tree(self, node, parent):
        for k, v in node.items():
            item = QTreeWidgetItem([str(k)])
            if isinstance(v, dict):
                item.setText(0, str(k))
                self._add_tree(v, item)
            elif isinstance(v, list):
                for e in v:
                    if isinstance(e, dict):
                        sub = QTreeWidgetItem([", ".join(f"{kk}: {vv}" for kk, vv in e.items())])
                        item.addChild(sub)
                    else:
                        item.addChild(QTreeWidgetItem([str(e)]))
            else:
                item.setText(0, f"{k}: {v}")
            parent.addChild(item)

    def _refresh(self):
        self.sampler.update()
        if self.log:
            self.log.log(self.sampler)
        # table
        for sid in self.sampler.order:
            row = self.tick_rows.get(sid)
            if row is None:
                row = self.table.rowCount()
                self.table.insertRow(row)
                self.tick_rows[sid] = row
                self.row_sids.append(sid)
                s = self.sampler.sensors[sid]
                g = QTableWidgetItem(s.group)
                g.setForeground(QColor("#d2a23c"))
                n = QTableWidgetItem(s.name)
                n.setData(Qt.UserRole, sid)
                self.table.setItem(row, 0, n)
                self.table.setItem(row, 5, QTableWidgetItem(s.unit))
                self.table.item(row, 0).setText(n.text())
                self.table.item(row, 0).setData(Qt.DisplayRole, f"[{s.group}] {s.name}")
            s = self.sampler.sensors[sid]
            if s.value is None:
                continue
            it = self.table.item(row, 0)
            unit = QTableWidgetItem(s.unit)
            self.table.setItem(row, 5, unit)
            for col, v in ((1, s.value), (2, s.vmin), (3, s.avg), (4, s.vmax)):
                self.table.setItem(row, col, QTableWidgetItem(s.fmt(v)))
        self.status.showMessage(
            f"{self.sampler.tick} samples | {len(self.sampler.sensors)} sensors | "
            f"{'root' if _is_root() else 'non-root (some sources hidden)'} | "
            f"{time.strftime('%H:%M:%S')}")
        self.graphs.update()
        # threshold alerts → status bar + tray popup + alerts log
        events = self.alerts.check(self.sampler)
        for ev in events:
            txt = self.alerts.text(ev)
            self.n_alerts += 1
            self.status.showMessage(f"ALERT ({self.n_alerts}): {txt}", 8000)
            if self.tray is not None and self.tray.isVisible():
                self.tray.showMessage("openhwinfo alert", txt,
                                      QSystemTrayIcon.Warning, 6000)
            self.alerts.report_events([ev])

    def _sel_changed(self):
        sids = []
        for idx in self.table.selectionModel().selectedRows():
            it = self.table.item(idx.row(), 0)
            sid = it.data(Qt.UserRole) if it else None
            if sid:
                sids.append(sid)
        self.graphs.set_selection(sids)


def _is_root():
    try:
        return __import__("os").geteuid() == 0
    except AttributeError:
        return False


def _make_icon():
    """Simple gauge-style tray/window icon (no external assets)."""
    pm = QPixmap(32, 32)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#1f6feb"))
    p.setPen(Qt.NoPen)
    p.drawEllipse(2, 2, 28, 28)
    p.setPen(QPen(QColor("white"), 3))
    p.drawArc(7, 7, 18, 18, 60 * 16, 260 * 16)
    p.drawLine(16, 16, 22, 10)
    p.end()
    return QIcon(pm)


def run_gui(interval=1.0, log=None, shot=None, ticks=4):
    app = QApplication(sys.argv)
    app.setWindowIcon(_make_icon())
    win = MainWindow(interval, log)
    win.show()
    # system tray (HWiNFO-style): popup alerts + menu, when a tray exists
    try:
        if QSystemTrayIcon.isSystemTrayAvailable():
            tray = QSystemTrayIcon(_make_icon(), app)
            menu = QMenu()
            menu.addAction("Show", win.showNormal)
            menu.addAction("Hide", win.hide)
            menu.addSeparator()
            menu.addAction("Quit", app.quit)
            tray.setContextMenu(menu)
            tray.setToolTip("openhwinfo — hardware sensors")
            tray.activated.connect(
                lambda reason: win.showNormal()
                if reason == QSystemTrayIcon.Trigger else None)
            tray.show()
            win.tray = tray
    except Exception:
        pass
    # preselect hottest-looking temperature sensors for an immediate graph
    def preselect():
        win.sampler.update()
        temps = [sid for sid in win.sampler.order
                 if win.sampler.sensors[sid].unit == "\u00b0C"]
        win.graphs.set_selection(temps[:4])
        for sid in temps[:4]:
            row = win.tick_rows.get(sid)
            if row is not None:
                win.table.selectRow(row)
    QTimer.singleShot(2200, preselect)
    if shot:
        state = {"n": 0}

        def snap():
            state["n"] += 1
            if state["n"] >= ticks:
                win.grab().save(shot)
                app.quit()
        t = QTimer()
        t.timeout.connect(snap)
        t.start(1000)
    app.exec_()
    return 0
