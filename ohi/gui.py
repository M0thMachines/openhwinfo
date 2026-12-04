"""PyQt5 GUI: HWiNFO-style main window, modern dark theme.

Left:  summary card (OS/CPU/GPU/RAM) + system summary tree (scan)
Right: grouped live sensor table (value / min / avg / max, unit inline) +
       history graphs below
Header bar: app title + Log / Report / Save CSV / Rescan actions.
"""
import sys
import time

# PyQt5 on Linux; PyQt6 fallback covers Windows ARM64 (PyQt5 has no
# win_arm64 wheel). QAction moved to QtGui in Qt6; enum shorthands and the
# rest of the API used here are unchanged.
try:
    from PyQt5.QtCore import QPoint, QRect, Qt, QTimer
    from PyQt5.QtGui import (QBrush, QColor, QFont, QIcon, QPainter, QPalette,
                             QPen, QPixmap)
    from PyQt5.QtWidgets import (
        QAbstractItemView, QApplication, QFileDialog, QFrame, QGridLayout,
        QHBoxLayout, QHeaderView, QLabel, QMainWindow, QMenu, QPushButton,
        QSplitter, QSystemTrayIcon, QTableWidget, QTableWidgetItem, QTreeWidget,
        QTreeWidgetItem, QVBoxLayout, QWidget, QAction)
except ImportError:
    from PyQt6.QtCore import QPoint, QRect, Qt, QTimer
    from PyQt6.QtGui import (QAction, QBrush, QColor, QFont, QIcon, QPainter,
                             QPalette, QPen, QPixmap)
    from PyQt6.QtWidgets import (
        QAbstractItemView, QApplication, QFileDialog, QFrame, QGridLayout,
        QHBoxLayout, QHeaderView, QLabel, QMainWindow, QMenu, QPushButton,
        QSplitter, QSystemTrayIcon, QTableWidget, QTableWidgetItem,
        QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

# Qt6 moved enums into scoped classes; map the Qt5 shorthands used below.
if hasattr(Qt, "AlignmentFlag"):
    def _map(_owner, _fam, _names):
        _e = getattr(_owner, _fam, None)
        for _n in _names:
            if hasattr(_owner, _n):
                continue
            if _e is not None and hasattr(_e, _n):
                setattr(_owner, _n, getattr(_e, _n))
    _map(Qt, "AlignmentFlag", ("AlignCenter", "AlignLeft", "AlignRight",
                               "AlignTop", "AlignBottom", "AlignVCenter",
                               "AlignHCenter"))
    _map(QPalette, "ColorRole", ("Window", "Base", "AlternateBase", "Text",
                                 "WindowText", "Button", "ButtonText",
                                 "Highlight", "HighlightedText",
                                 "ToolTipBase", "ToolTipText"))
    _map(QHeaderView, "ResizeMode", ("Stretch", "ResizeToContents",
                                     "Interactive"))
    _map(Qt, "GlobalColor", ("transparent", "white", "black"))
    _map(Qt, "PenStyle", ("NoPen", "DotLine", "SolidLine"))
    _map(Qt, "BrushStyle", ("NoBrush",))
    _map(Qt, "Orientation", ("Horizontal", "Vertical"))
    _map(Qt, "ItemFlag", ("NoItemFlags",))
    _map(Qt, "ItemDataRole", ("UserRole",))
    _map(QPainter, "RenderHint", ("Antialiasing",))
    _map(QAbstractItemView, "SelectionMode", ("ExtendedSelection",))
    _map(QAbstractItemView, "EditTrigger", ("NoEditTriggers",))
    _map(QSystemTrayIcon, "ActivationReason", ("Trigger",))
    _map(QSystemTrayIcon, "MessageIcon", ("Warning",))
    del _map

from . import __version__, report
from .alerts import AlertEngine
from .logging_csv import CsvLogger, snapshot_csv
from .sampler import Sampler

# Palette dicts; module globals below are overwritten by apply_mode().
DARK = dict(
    BG="#151a21", PANEL="#1b222c", GRID="#2a3542", TXT="#d7dee8",
    MUTED="#94a2b3", ACCENT="#4d9fff", GOLD="#d2a23c", HOT="#ff5e5e",
    WARM="#ffab5e", BTN="#24303e", BTN_H="#2c3a4c", BTN_ON="#1f3d5c",
    ALT="#1e2733", SEL="#26415c", HTEXT="#ffffff", MENU_SEL="#2b3a4d",
    SCROLL="#33414f", BORDER="#35424f", GHDR_BG="#223042",
    CURVE_COLORS=["#ffd75e", "#5ec8ff", "#7dff9e", "#ff7d7d", "#d77dff",
                  "#ffb35e", "#5effe0", "#ff5ea8"])
LIGHT = dict(
    BG="#eef1f5", PANEL="#ffffff", GRID="#ccd5df", TXT="#1d2733",
    MUTED="#5b697a", ACCENT="#0b6bbf", GOLD="#8a6512", HOT="#c62828",
    WARM="#b26a00", BTN="#e4e9ef", BTN_H="#d5dde6", BTN_ON="#cfe3f6",
    ALT="#f4f7fa", SEL="#bcd8f2", HTEXT="#000000", MENU_SEL="#dcebfa",
    SCROLL="#b7c1cc", BORDER="#c3ccd6", GHDR_BG="#e6edf5",
    CURVE_COLORS=["#c9a227", "#1573c0", "#1f7a44", "#c23b3b", "#7d3fb0",
                  "#b96a12", "#0e7f74", "#b02a66"])
THEMES = {"dark": DARK, "light": LIGHT}

# live palette (apply_mode swaps these)
BG, PANEL, GRID, TXT = DARK["BG"], DARK["PANEL"], DARK["GRID"], DARK["TXT"]
MUTED, ACCENT, GOLD = DARK["MUTED"], DARK["ACCENT"], DARK["GOLD"]
HOT, WARM, BTN, BTN_H = DARK["HOT"], DARK["WARM"], DARK["BTN"], DARK["BTN_H"]
BTN_ON, ALT, SEL, HTEXT = DARK["BTN_ON"], DARK["ALT"], DARK["SEL"], DARK["HTEXT"]
MENU_SEL, SCROLL, BORDER = DARK["MENU_SEL"], DARK["SCROLL"], DARK["BORDER"]
GHDR_BG, CURVE_COLORS = DARK["GHDR_BG"], DARK["CURVE_COLORS"]


def _qss():
    return f"""
QMainWindow, QWidget {{ background: {BG}; color: {TXT};
    font-family: 'DejaVu Sans', sans-serif; font-size: 13px; }}
QMenuBar, QMenuBar::item {{ background: {BG}; color: {MUTED}; }}
QMenu {{ background: {PANEL}; border: 1px solid {GRID}; }}
QMenu::item:selected {{ background: {MENU_SEL}; }}
#topbar {{ background: {PANEL}; border-bottom: 1px solid {GRID}; }}
#apptitle {{ color: {ACCENT}; font-size: 16px; font-weight: bold; }}
#appver  {{ color: {MUTED}; font-size: 12px; }}
QPushButton {{ background: {BTN}; color: {TXT}; border: 1px solid {GRID};
    border-radius: 5px; padding: 5px 14px; }}
QPushButton:hover {{ background: {BTN_H}; border-color: {ACCENT}; }}
QPushButton:checked {{ background: {BTN_ON}; border-color: {ACCENT};
    color: {ACCENT}; }}
QFrame#card {{ background: {PANEL}; border: 1px solid {GRID};
    border-radius: 8px; }}
QLabel#cardlabel {{ color: {MUTED}; font-size: 11px; }}
QLabel#cardvalue {{ color: {TXT}; font-size: 12px; }}
QTreeWidget, QTableWidget {{ background: {PANEL}; border: 1px solid {GRID};
    border-radius: 6px; alternate-background-color: {ALT}; }}
QTreeWidget::item, QTableWidget::item {{ padding: 2px 4px; }}
QTreeWidget::item:selected, QTableWidget::item:selected {{
    background: {SEL}; color: {HTEXT}; }}
QHeaderView::section {{ background: {PANEL}; color: {MUTED};
    border: none; border-bottom: 1px solid {GRID}; padding: 5px 6px;
    font-weight: bold; }}
QTableWidget QTableCornerButton::section {{ background: {PANEL};
    border: none; }}
QStatusBar {{ background: {PANEL}; color: {MUTED};
    border-top: 1px solid {GRID}; }}
QStatusBar::item {{ border: none; }}
QSplitter::handle {{ background: {BG}; }}
QScrollBar:vertical {{ background: {PANEL}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {SCROLL}; border-radius: 4px;
    min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QToolTip {{ background: {PANEL}; color: {TXT}; border: 1px solid {ACCENT}; }}
"""


def _apply_theme(app):
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(BG))
    pal.setColor(QPalette.Base, QColor(PANEL))
    pal.setColor(QPalette.AlternateBase, QColor(ALT))
    pal.setColor(QPalette.Text, QColor(TXT))
    pal.setColor(QPalette.WindowText, QColor(TXT))
    pal.setColor(QPalette.Button, QColor(PANEL))
    pal.setColor(QPalette.ButtonText, QColor(TXT))
    pal.setColor(QPalette.Highlight, QColor(SEL))
    pal.setColor(QPalette.HighlightedText, QColor(HTEXT))
    pal.setColor(QPalette.ToolTipBase, QColor(PANEL))
    pal.setColor(QPalette.ToolTipText, QColor(TXT))
    app.setPalette(pal)
    app.setStyleSheet(_qss())


MODE_FILE = "openhwinfo/theme"        # under ~/.config (XDG_CONFIG_HOME)


def _mode_path():
    import os
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, MODE_FILE)


def load_mode():
    try:
        with open(_mode_path()) as f:
            m = f.read().strip()
        return m if m in THEMES or m == "system" else "system"
    except OSError:
        return "system"


def save_mode(mode):
    try:
        import os
        p = _mode_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(mode)
    except OSError:
        pass


def _system_prefers_dark():
    """Best-effort desktop preference probe (GTK settings.ini)."""
    import configparser
    import os
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    for d in ("gtk-4.0", "gtk-3.0"):
        try:
            cp = configparser.ConfigParser()
            cp.read(os.path.join(base, d, "settings.ini"))
            s = cp["Settings"]
            cs = (s.get("color-scheme") or "").lower()
            if "preferdark" in cs:
                return True
            if cs and ("light" in cs or cs.startswith("default")):
                return False
            if s.getboolean("gtk-application-prefer-dark-theme",
                            fallback=False):
                return True
        except (KeyError, ValueError, OSError):
            continue
    return True      # unknown/headless: keep the dark default


def resolve_theme(mode):
    if mode in THEMES:
        return mode
    return "dark" if _system_prefers_dark() else "light"


def apply_mode(app, mode):
    globals().update(THEMES[resolve_theme(mode)])
    _apply_theme(app)


class SensorGraphs(QWidget):
    """Stacked per-sensor history graphs (HWiNFO 'Graphs' style)."""

    def __init__(self, sampler):
        super().__init__()
        self.sampler = sampler
        self.selected = []          # sids
        self.setMinimumHeight(340)
        self.setFont(QFont("Monospace", 8))

    def set_selection(self, sids):
        self.selected = sids
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height() - 8      # bottom breathing room
        p.fillRect(0, 0, w, h + 8, QColor(PANEL))
        sel = [self.sampler.sensors[s] for s in self.selected
               if s in self.sampler.sensors
               and len(self.sampler.sensors[s].history) > 1]
        if not sel:
            p.setPen(QColor(MUTED))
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
            p.setPen(QPen(QColor(GRID), 1, Qt.DotLine))
            for gy in (0.25, 0.5, 0.75):
                yy = y0 + row_h * gy
                p.drawLine(0, int(yy), w, int(yy))
            p.setPen(QPen(QColor(BORDER), 1))
            p.drawRect(0, y0, w - 1, row_h - 2)
            n = len(vals)
            step = (w - 2) / max(1, n - 1)
            pts = []
            top = y0 + 24          # reserved label band above the curve
            for j, v in enumerate(vals):
                x = 1 + j * step
                y = y1 - 3 - (v - vmin) / (vmax - vmin) * (row_h - 30)
                if y < top:
                    y = top
                pts.append((x, y))
            area = QColor(color)
            area.setAlpha(75)
            p.setBrush(QBrush(area))
            p.setPen(Qt.NoPen)
            poly = pts + [(w - 2, y1 - 2), (1, y1 - 2)]
            p.drawPolygon([QPoint(int(x), int(y)) for x, y in poly])
            p.setPen(QPen(color, 1.4))
            p.setBrush(Qt.NoBrush)
            for j in range(1, len(pts)):
                p.drawLine(int(pts[j - 1][0]), int(pts[j - 1][1]),
                           int(pts[j][0]), int(pts[j][1]))
            p.setPen(color)
            p.drawText(6, y0 + 13, f"{s.name}  {s.fmt()}{s.unit_str}")
            p.setPen(QColor(MUTED))
            p.drawText(QRect(w - 340, y0, 330, 16),
                       Qt.AlignRight | Qt.AlignVCenter,
                       f"max {s.fmt(s.vmax)}   min {s.fmt(s.vmin)}   "
                       f"avg {s.fmt(s.avg)}")
        p.end()


class SummaryCard(QFrame):
    """Top-left card: OS / CPU / GPU / RAM headline facts."""

    FIELDS = (("OS", "Computer", ("Operating System", "OS", "Distribution")),
              ("Kernel", "Computer", ("Kernel",)),
              ("CPU", "Processor", ("Model", "Name")),
              ("CPUs", "Processor", ("Logical CPUs", "Cores", "Threads")),
              ("GPU", "Display / GPU", ("GPU", "Model", "Name")),
              ("RAM", "Memory", ("Total RAM", "Total", "Size")),
              ("Board", "Motherboard",
               ("Manufacturer", "Product Name", "Board", "Name")))

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.g = QGridLayout(self)
        self.g.setContentsMargins(12, 8, 12, 8)
        self.g.setHorizontalSpacing(18)
        self.g.setVerticalSpacing(2)

    def set_scan(self, node):
        while self.g.count():
            it = self.g.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        col = 0
        for label, section, keys in self.FIELDS:
            sec = node.get(section)
            if isinstance(sec, list) and sec and isinstance(sec[0], dict):
                sec = sec[0]
            if not isinstance(sec, dict):
                continue
            val = None
            for k in keys:
                if sec.get(k):
                    val = str(sec[k])
                    break
            if not val:
                continue
            lc = QLabel(label.upper())
            lc.setObjectName("cardlabel")
            vc = QLabel(val[:44])
            vc.setObjectName("cardvalue")
            f = QFont()
            f.setBold(True)
            vc.setFont(f)
            self.g.addWidget(lc, 0, col * 2)
            self.g.addWidget(vc, 1, col * 2)
            col += 1
        self.setVisible(col > 0)


class MainWindow(QMainWindow):
    def __init__(self, interval=1.0, log_path=None, mode="system"):
        super().__init__()
        self._mode = mode
        self.setWindowTitle("openhwinfo — System Summary")
        self.resize(1380, 880)
        self.sampler = Sampler(interval)
        self.log = CsvLogger(log_path) if log_path else None
        self.row_sids = []
        self.tray = None        # set by run_gui when a tray is available
        self.alerts = AlertEngine()
        self.n_alerts = 0
        self._mono = QFont("Monospace", 9)

        # ---- header bar
        top = QWidget()
        top.setObjectName("topbar")
        lay = QHBoxLayout(top)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(8)
        title = QLabel("openhwinfo")
        title.setObjectName("apptitle")
        ver = QLabel(__version__)
        ver.setObjectName("appver")
        lay.addWidget(title)
        lay.addWidget(ver)
        chip = QLabel(_priv_label())
        chip.setObjectName("appver")
        lay.addWidget(chip)
        lay.addStretch(1)
        self.log_btn = QPushButton("Start logging")
        self.log_btn.setCheckable(True)
        self.log_btn.toggled.connect(self._toggle_log)
        for text, slot in (("Save report", self._save_report),
                           ("Save CSV", self._save_csv),
                           ("Rescan", self._rescan)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            lay.addWidget(b)
        lay.addWidget(self.log_btn)
        self.theme_btn = QPushButton()
        tm = QMenu(self)
        for m in ("light", "dark", "system"):
            tm.addAction(m.capitalize(), lambda checked=False, m=m:
                         self._set_theme(m))
        self.theme_btn.setMenu(tm)
        self._update_theme_btn()
        lay.addWidget(self.theme_btn)

        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(top)

        splitter = QSplitter(Qt.Horizontal)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(8, 8, 4, 4)
        lv.setSpacing(8)
        self.card = SummaryCard()
        lv.addWidget(self.card)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabel("System Summary")
        self.tree.setColumnCount(1)
        lv.addWidget(self.tree, 1)
        splitter.addWidget(left)

        right = QSplitter(Qt.Vertical)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Sensor", "Value", "Min", "Avg", "Max"])
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, 5):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeToContents)
            hi = self.table.horizontalHeaderItem(c)
            hi.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.setMinimumWidth(560)
        _sb = getattr(QAbstractItemView, "SelectRows", None)  # gone in Qt >= 6.9
        if _sb is not None:
            self.table.setSelectionBehavior(_sb)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._sel_changed)
        right.addWidget(self.table)

        self.graphs = SensorGraphs(self.sampler)
        right.addWidget(self.graphs)
        right.setSizes([430, 350])
        right.setStretchFactor(0, 3)
        right.setStretchFactor(1, 2)
        splitter.addWidget(right)
        splitter.setSizes([400, 940])
        v.addWidget(splitter, 1)
        self.setCentralWidget(central)

        self._build_menu()
        self.status = self.statusBar()
        self.status.setFont(QFont("Monospace", 8))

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
        self.act_log.toggled.connect(self._toggle_log)
        m_file.addAction(self.act_log)
        for txt, slot in (("Save &report…", self._save_report),
                          ("Save sensor &snapshot CSV…", self._save_csv),
                          ("&Rescan summary", self._rescan)):
            m_file.addAction(QAction(txt, self, triggered=slot))
        m_file.addSeparator()
        m_file.addAction(QAction("&Quit", self, triggered=self.close))
        self.menuBar().setVisible(False)   # header bar carries the actions

    # ---------- actions
    def _update_theme_btn(self):
        resolved = resolve_theme(self._mode)
        extra = "" if resolved == self._mode else f" ({resolved})"
        self.theme_btn.setText(f"Theme: {self._mode}{extra}")

    def _set_theme(self, mode):
        self._mode = mode
        save_mode(mode)
        apply_mode(QApplication.instance(), mode)
        self._update_theme_btn()
        self._fill_tree(self.sampler.scan())   # re-tint tree + table items
        self._rebuild_table()
        self._refresh()
        self.graphs.update()

    def _toggle_log(self, on):
        if on and self.log is None:
            self.log = CsvLogger(
                f"openhwinfo_log_{time.strftime('%Y%m%d_%H%M%S')}.csv")
            self.log.start()
        elif not on and self.log:
            self.log.stop()
            self.log = None
        txt = "Stop logging" if on else "Start logging"
        if self.log_btn.isChecked() != on:
            self.log_btn.setChecked(on)
        if self.act_log.isChecked() != on:
            self.act_log.setChecked(on)
        self.log_btn.setText(txt)
        self.act_log.setText(txt)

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
        self.card.set_scan(node)
        self._add_tree(node, self.tree.invisibleRootItem())
        self.tree.expandToDepth(0)

    def _add_tree(self, node, parent):
        bold = QFont()
        bold.setBold(True)
        for k, v in node.items():
            item = QTreeWidgetItem([str(k)])
            if isinstance(v, dict):
                item.setFont(0, bold)
                item.setForeground(0, QColor(GOLD))
                self._add_tree(v, item)
            elif isinstance(v, list):
                item.setFont(0, bold)
                item.setForeground(0, QColor(GOLD))
                for e in v:
                    if isinstance(e, dict):
                        sub = QTreeWidgetItem(
                            [", ".join(f"{kk}: {vv}" for kk, vv in e.items())])
                        item.addChild(sub)
                    else:
                        item.addChild(QTreeWidgetItem([str(e)]))
            else:
                item.setText(0, f"{k}: {v}")
            parent.addChild(item)

    def _value_color(self, s):
        if s.unit == "\u00b0C" and s.value is not None:
            if s.value >= 90:
                return HOT
            if s.value >= 75:
                return WARM
        return None

    def _rebuild_table(self):
        sel = set()
        for idx in self.table.selectionModel().selectedRows():
            it = self.table.item(idx.row(), 0)
            if it:
                sid = it.data(Qt.UserRole)
                if sid:
                    sel.add(sid)
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.row_sids = []
        row = 0
        last_group = None
        header_font = QFont()
        header_font.setBold(True)
        for sid in self.sampler.order:
            s = self.sampler.sensors[sid]
            if s.value is None:
                continue
            if s.group != last_group:
                last_group = s.group
                self.table.insertRow(row)
                gh = QTableWidgetItem(f"  {s.group.upper()} ")
                gh.setFlags(Qt.NoItemFlags)
                gh.setBackground(QBrush(QColor(GHDR_BG)))
                gh.setForeground(QBrush(QColor(GOLD)))
                gh.setFont(header_font)
                self.table.setItem(row, 0, gh)
                self.table.setSpan(row, 0, 1, 5)
                row += 1
            self.table.insertRow(row)
            short = s.name.split(": ", 1)[-1] if ": " in s.name else s.name
            n = QTableWidgetItem(short)
            n.setData(Qt.UserRole, sid)
            n.setToolTip(f"{s.group} | {s.name}")
            self.table.setItem(row, 0, n)
            vcol = self._value_color(s)
            for c, v in ((1, s.value), (2, s.vmin), (3, s.avg), (4, s.vmax)):
                it = QTableWidgetItem(f"{s.fmt(v)} {s.unit_str}".strip())
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                it.setFont(self._mono)
                if c == 1 and vcol:
                    it.setForeground(QBrush(QColor(vcol)))
                elif c != 1:
                    it.setForeground(QBrush(QColor(MUTED)))
                self.table.setItem(row, c, it)
            if sid in sel:
                self.table.selectRow(row)
            self.row_sids.append(sid)
            row += 1
        self.table.blockSignals(False)

    def _refresh(self):
        self.sampler.update()
        if self.log:
            self.log.log(self.sampler)
        self._rebuild_table()
        self.status.showMessage(
            f"{self.sampler.tick} samples | {len(self.sampler.sensors)} sensors | "
            f"{_priv_label()} | "
            f"{time.strftime('%H:%M:%S')}")
        self.graphs.update()
        # threshold alerts -> status bar + tray popup + alerts log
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
        if sids:
            self.graphs.set_selection(sids)


def _is_root():
    from . import sources
    return sources.is_root()


def _priv_label():
    if sys.platform == "win32":
        return ("admin (elevated)" if _is_root()
                else "not elevated — some sources hidden")
    return "root" if _is_root() else "non-root — some sources hidden"


def _make_icon():
    """Simple gauge-style tray/window icon (no external assets)."""
    pm = QPixmap(32, 32)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(ACCENT))
    p.setPen(Qt.NoPen)
    p.drawEllipse(2, 2, 28, 28)
    p.setPen(QPen(QColor("white"), 3))
    p.drawArc(7, 7, 18, 18, 60 * 16, 260 * 16)
    p.drawLine(16, 16, 22, 10)
    p.end()
    return QIcon(pm)


def run_gui(interval=1.0, log=None, shot=None, ticks=4, theme=None):
    app = QApplication(sys.argv)
    mode = theme or load_mode()
    apply_mode(app, mode)
    app.setWindowIcon(_make_icon())
    win = MainWindow(interval, log, mode=mode)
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

    # preselect hottest temperature sensors so graphs show immediately
    def preselect():
        win.sampler.update()
        temps = [sid for sid in win.sampler.order
                 if win.sampler.sensors[sid].unit == "\u00b0C"
                 and win.sampler.sensors[sid].value is not None]
        temps.sort(key=lambda sid: -(win.sampler.sensors[sid].value or 0))
        win.graphs.set_selection(temps[:3])

    QTimer.singleShot(2200, preselect)
    if shot:
        state = {"n": 0}

        def snap():
            state["n"] += 1
            if state["n"] < ticks:
                return
            if (win.status.currentMessage() or "").startswith("ALERT"):
                return      # wait for an alert banner to expire first
            win.grab().save(shot)
            app.quit()
        t = QTimer()
        t.timeout.connect(snap)
        t.start(1000)
    getattr(app, "exec_", app.exec)()   # Qt5 exec_ / Qt6 exec
    return 0
