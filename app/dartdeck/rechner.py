"""Einstellungen → System: Uebersicht mit Messwerten und Verlauf, Kacheln fuer die Einstellungen von Fedora."""
import configparser
import shlex
import shutil
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

from PySide6.QtCore import QPointF, QProcess, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from . import __version__, messwerte, ui
from .sprache import CODE, tr

SPAN = 60                                  # so viele Sekunden zeigt ein Verlauf
FIRST, SECOND = "#36a873", "#4a86e0"       # Linien; auch mit Farbschwaeche zu unterscheiden
GRID, INK = "#2f3a48", "#e8edf3"
HOT, FULL = 90, 0.9                        # ab hier ein Hinweis: Grad, belegter Anteil


def decimal(value, digits=1):
    text = f"{value:.{digits}f}"
    return text.replace(".", ",") if CODE == "de" else text


def size(value):
    """Bytes als Text; Speicher zaehlt wie ueblich in 1024er-Schritten"""
    for unit in ("KB", "MB", "GB"):
        value /= 1024
        if value < 1000 or unit == "GB":
            return f"{decimal(value, 1 if unit == 'GB' and value < 100 else 0)} {unit}"


def rate(value):
    return size(value) + "/s"


def duration(seconds):
    minutes = int(seconds) // 60
    days, hours, minutes = minutes // 1440, minutes // 60 % 24, minutes % 60
    if days:
        return tr("{d} Tage, {h} Std.", d=days, h=hours) if days > 1 else tr("1 Tag, {h} Std.", h=hours)
    return tr("{h} Std. {m} Min.", h=hours, m=minutes) if hours else tr("{m} Min.", m=minutes)


def launch(app, command):
    """Programm von GNOME oeffnen. Ein schon offenes Fenster bliebe hinter DartDeck, ein neues kommt nach vorn: also
    vorher schliessen. app = Name auf dem Bus. False, wenn es sich nicht starten laesst."""
    def gdbus(name, path, method, *args):
        try:
            return subprocess.run(["gdbus", "call", "--session", "--timeout", "2", "--dest", name, "--object-path", path,
                                   "--method", method, *args], capture_output=True, text=True, timeout=3, check=False).stdout
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def is_open():
        return "true" in gdbus("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus.NameHasOwner", app)
    if is_open():
        gdbus(app, "/" + app.replace(".", "/"), "org.freedesktop.Application.ActivateAction", "quit", "[]", "{}")
        for _ in range(20):
            if not is_open():
                break
            time.sleep(0.03)
    return QProcess.startDetached(command[0], command[1:])[0]


# ---------------------------------------------------------------- Verlauf
class Graph(QWidget):
    """Verlauf der letzten Minute. top = fester Hoechstwert der Achse, None = passt sich an. show macht aus Werten Text."""

    def __init__(self, show, top=100, colors=(FIRST,)):
        super().__init__()
        self.show_value, self.top, self.colors = show, top, colors
        self.values = deque(maxlen=SPAN + 1)
        self.at = None                     # Stelle unter Maus oder Finger
        self.fade = QTimer(self, singleShot=True, interval=5000)
        self.fade.timeout.connect(self.forget)
        self.setMouseTracking(True)
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def add(self, *values):
        self.values.append(values)
        self.update()

    def limit(self):
        if self.top:
            return self.top
        most, limit = max((v for row in self.values for v in row if v is not None), default=0), 100 * 1024
        while limit < most:                # 100 KB, 200, 500, 1000 …
            limit = limit * 5 // 2 if str(limit // 1024)[0] == "2" else limit * 2
        return limit

    def mousePressEvent(self, e):          # ein Finger tippt nur, ohne vorher zu schweben
        self.look(e.position().x())

    def mouseMoveEvent(self, e):
        self.look(e.position().x())

    def look(self, x):
        self.at = x
        self.fade.start()
        self.update()

    def forget(self):
        self.at = None
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        small = p.font()
        small.setPixelSize(13)
        p.setFont(small)
        limit, line = self.limit(), p.fontMetrics().height()
        area = QRectF(1, line + 4, self.width() - 8, self.height() - 2 * line - 10)
        p.setPen(QPen(QColor(GRID), 1))
        for part in (0, 0.5, 1):
            y = round(area.top() + area.height() * part) + 0.5
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
        p.setPen(QColor(ui.MUTED))
        p.drawText(QPointF(area.left(), line - 2), self.show_value(limit))
        p.drawText(QPointF(area.left(), self.height() - 4), tr("vor 1 Minute"))
        now = tr("jetzt")
        p.drawText(QPointF(area.right() - p.fontMetrics().horizontalAdvance(now), self.height() - 4), now)

        def spot(i, value):
            return QPointF(area.right() - (len(self.values) - 1 - i) * area.width() / SPAN,
                           area.bottom() - min(1, value / limit) * area.height())
        for n, color in enumerate(self.colors):
            points = [spot(i, row[n]) for i, row in enumerate(self.values) if row[n] is not None]
            if len(points) < 2:
                continue
            path = QPainterPath(points[0])
            for point in points[1:]:
                path.lineTo(point)
            wash = QPainterPath(path)
            wash.lineTo(points[-1].x(), area.bottom())
            wash.lineTo(points[0].x(), area.bottom())
            fill = QColor(color)
            fill.setAlphaF(0.12)
            p.fillPath(wash, fill)
            p.setPen(QPen(QColor(color), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
        if self.at is not None and self.values:
            i = len(self.values) - 1 - round((area.right() - self.at) * SPAN / area.width())
            if 0 <= i < len(self.values) and None not in self.values[i]:
                self._mark(p, area, line, i, spot)
        p.end()

    def _mark(self, p, area, line, i, spot):
        """Senkrechte Linie mit den Werten dieser Sekunde"""
        row, ago = self.values[i], len(self.values) - 1 - i
        x = spot(i, 0).x()
        p.setPen(QPen(QColor(ui.MUTED), 1))
        p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
        for value, color in zip(row, self.colors):
            p.setPen(QPen(QColor("#1a2029"), 2))
            p.setBrush(QColor(color))
            p.drawEllipse(spot(i, value), 5, 5)
        p.setBrush(Qt.NoBrush)
        signs = ("↓ ", "↑ ") if len(row) > 1 else ("",)
        text = "   ".join([tr("vor {n} s", n=ago) if ago else tr("jetzt"), *(s + self.show_value(v) for s, v in zip(signs, row))])
        wide = p.fontMetrics().horizontalAdvance(text)
        left = min(max(area.left(), x - wide / 2), area.right() - wide)
        p.fillRect(QRectF(left - 6, 0, wide + 12, line + 2), QColor("#1a2029"))
        p.setPen(QColor(INK))
        p.drawText(QPointF(left, line - 2), text)


class Bar(QWidget):
    """Belegter Anteil 0 bis 1"""

    def __init__(self):
        super().__init__()
        self.part = 0
        self.setFixedHeight(12)

    def set(self, part):
        self.part = part
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for width, color in ((self.width(), GRID), (self.width() * min(1, self.part), FIRST)):
            p.setBrush(QColor(color))
            p.drawRoundedRect(QRectF(0, 0, max(width, 8), self.height()), 4, 4)
        p.end()


class Tile(QWidget):
    """Karte mit Titel, grossem Wert, Erklaerung und Verlauf"""

    def __init__(self, title, graph=None):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = ui.card()
        outer.addWidget(frame)
        lay = self.lay = QVBoxLayout(frame)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(4)
        lay.addWidget(ui.label(title, "muted"))
        self.value, self.info, self.graph = ui.label("–", "title"), ui.label("", "muted", wrap=True), graph
        if graph:
            lay.addWidget(self.value)
            lay.addWidget(self.info)
            lay.addSpacing(6)
            lay.addWidget(graph, 1)

    def show_values(self, value, info, *points):
        self.value.setText(value)
        self.info.setText(info)
        self.graph.add(*points)


# ---------------------------------------------------------------- Uebersicht
class Uebersicht(QWidget):
    """Misst nur, solange man sie sieht und kein Spiel laeuft."""
    sampled = Signal(object)
    known = Signal(object)

    def __init__(self):
        super().__init__()
        self.stop, self.idle, self.facts = None, True, None
        self.reader = messwerte.Reader()
        def percent(v):
            return f"{v:.0f} %"
        self.cpu = Tile(tr("Prozessor"), Graph(percent))
        self.mem = Tile(tr("Arbeitsspeicher"), Graph(percent))
        self.gpu = Tile(tr("Grafik"), Graph(percent)) if self.reader.cards else None
        self.temp = Tile(tr("Temperatur"), Graph(lambda v: f"{v:.0f} °C")) if self.reader.sensor else None
        self.net = Tile(tr("Netzwerk"), Graph(rate, None, (FIRST, SECOND)))
        self.net.value.setTextFormat(Qt.RichText)       # farbige Punkte statt einer Legende
        self.disk = Tile(tr("Speicherplatz"))
        self.disks = QVBoxLayout()
        self.disks.setSpacing(6)
        self.disk.lay.addLayout(self.disks)
        self.disk.lay.addStretch()
        self.disk_rows = []
        self.top = Tile(tr("Größte Verbraucher"))
        self.table = QGridLayout()
        self.table.setSpacing(8)
        self.table.setColumnStretch(0, 1)
        self.rows = [[ui.label("", "muted" if n else "") for n in range(3)] for _ in range(6)]
        for i, row in enumerate(self.rows):
            for n, lab in enumerate(row):
                lab.setAlignment((Qt.AlignRight if n else Qt.AlignLeft) | Qt.AlignVCenter)
                self.table.addWidget(lab, i, n)
        self.table.setColumnMinimumWidth(1, 60)
        self.table.setColumnMinimumWidth(2, 84)
        self.top.lay.addLayout(self.table)
        self.top.lay.addStretch()
        self.about = Tile(tr("Dieser Rechner"))
        self.about_table = QGridLayout()
        self.about_table.setSpacing(8)
        self.about_table.setHorizontalSpacing(18)
        self.about_table.setColumnStretch(1, 1)
        self.about.lay.addLayout(self.about_table)
        self.about.lay.addStretch()
        self.about_rows = {}
        if shutil.which("gnome-system-monitor"):
            self.top.lay.addSpacing(10)
            self.top.lay.addWidget(ui.button(tr("Systemüberwachung öffnen"),
                                             lambda: launch("org.gnome.SystemMonitor", ["gnome-system-monitor"])))
        cards = ui.Cards()
        cards.show_cards([t for t in (self.cpu, self.mem, self.gpu, self.temp, self.net, self.disk, self.top, self.about) if t])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(cards)
        lay.addStretch()
        self.sampled.connect(self.on_sample)
        self.known.connect(self.on_facts)

    def minimumSizeHint(self):             # die Breite gibt der Rollbereich vor
        return QSize(200, super().minimumSizeHint().height())

    # ------------------------------------------------------------ Messen
    def showEvent(self, e):
        super().showEvent(e)
        self.watch()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.watch()

    def set_idle(self, idle):
        self.idle = idle
        self.watch()

    def watch(self):
        wanted = self.isVisible() and self.idle
        if wanted == bool(self.stop):
            return
        if not wanted:
            self.stop.set()
            self.stop = None
            return
        for tile in (self.cpu, self.mem, self.gpu, self.temp, self.net):       # eine Luecke saehe sonst wie Verlauf aus
            if tile:
                tile.graph.values.clear()
        self.stop = threading.Event()
        threading.Thread(target=self.measure, args=(self.stop,), daemon=True).start()

    def measure(self, stop):
        """Laeuft im Hintergrund."""
        reader, count = messwerte.Reader(), 0
        try:
            reader.sample()
            reader.programs()
            if not self.facts:
                self.known.emit({"machine": messwerte.machine(), "cpu": messwerte.cpu_name(), "gpu": messwerte.gpu_name(),
                                 "fedora": messwerte.fedora(), "kernel": messwerte.os.uname().release})
            while not stop.wait(1):
                values = reader.sample()
                if count % 3 == 0:
                    values.update(programs=reader.programs(len(self.rows)), disks=messwerte.disks(),
                                  uptime=messwerte.uptime(), address=messwerte.address())
                count += 1
                if not stop.is_set():
                    self.sampled.emit(values)
        except RuntimeError:               # Fenster inzwischen geschlossen
            pass

    # ------------------------------------------------------------ Zeigen
    def on_facts(self, facts):
        self.facts = facts
        self.fact(tr("Gerät"), facts["machine"])
        self.fact(tr("Prozessor"), facts["cpu"])
        self.fact(tr("Grafik"), facts["gpu"])
        self.fact(tr("System"), facts["fedora"])
        self.fact(tr("Kernel"), facts["kernel"])

    def fact(self, name, text):
        if not text:
            return
        if name not in self.about_rows:
            row = self.about_table.rowCount()
            self.about_rows[name] = ui.label("", wrap=True)
            self.about_table.addWidget(ui.label(name, "muted"), row, 0, Qt.AlignTop)
            self.about_table.addWidget(self.about_rows[name], row, 1)
        self.about_rows[name].setText(text)

    def on_sample(self, v):
        if v["cpu"] is not None:
            self.cpu.show_values(f"{v['cpu']:.0f} %", f"{decimal(v['mhz'] / 1000)} GHz" if v["mhz"] else "", v["cpu"])
        info = tr("{used} von {total}", used=size(v["mem"]), total=size(v["mem_total"]))
        if v["swap"] > 100 * 1024 ** 2:
            info += " · " + tr("{size} ausgelagert", size=size(v["swap"]))
        part = 100 * v["mem"] / v["mem_total"]
        self.mem.show_values(f"{part:.0f} %", info, part)
        if self.gpu and v["gpu"] is not None:
            self.gpu.show_values(f"{v['gpu']} %", f"{v['gpu_temp']:.0f} °C" if v["gpu_temp"] else "", v["gpu"])
        if self.temp and v["temp"]:
            self.temp.show_values(f"{v['temp']:.0f} °C", tr("Prozessor, sehr heiß: Lüfter und Staub prüfen")
                                  if v["temp"] >= HOT else tr("Prozessor"), v["temp"])
        if v["down"] is not None:
            dot = '<span style="color:{}">●</span> {} {}'
            self.net.show_values("&nbsp;&nbsp;".join((dot.format(FIRST, "↓", rate(v["down"])), dot.format(SECOND, "↑", rate(v["up"])))),
                                 tr("Empfangen und gesendet"), v["down"], v["up"])
        if "programs" in v:
            self.on_slow(v)

    def on_slow(self, v):
        for row, entry in zip(self.rows, v["programs"] + [None] * len(self.rows)):
            texts = (entry[0], "" if entry[1] is None else f"{entry[1]:.0f} %", size(entry[2])) if entry else ("", "", "")
            for lab, text in zip(row, texts):
                lab.setText(text)
        while len(self.disk_rows) < len(v["disks"]):
            row = ui.label(), Bar(), ui.label("", "muted", wrap=True)
            for w in row:
                self.disks.addWidget(w)
            self.disk_rows.append(row)
        for (name, bar, text), (folder, used, total) in zip(self.disk_rows, v["disks"]):
            name.setText(tr("{size} frei", size=size(total - used)))
            bar.set(used / total)
            where = tr("{used} von {total} belegt", used=size(used), total=size(total))
            where = where if folder == "/" else f"{folder}: {where}"
            text.setText(where + (" · " + tr("fast voll") if used / total >= FULL else ""))
        self.fact(tr("Adresse"), v["address"])
        self.fact(tr("Läuft seit"), duration(v["uptime"]))
        self.fact("DartDeck", __version__)


# ---------------------------------------------------------------- Einstellungen von Fedora
FOLDER = Path("/usr/share/applications")
ICONS = (Path("/usr/share/icons/hicolor/scalable/apps"), Path("/usr/share/icons/Adwaita/symbolic/devices"))
PANELS = ((tr("Verbindungen"), ("wifi", "network", "bluetooth", "printers", "sharing", "online-accounts")),
          (tr("Bild und Ton"), ("display", "sound", "background", "notifications", "color")),
          (tr("Bedienung"), ("keyboard", "mouse", "universal-access", "multitasking", "search")),
          (tr("Rechner und Konto"), ("power", "datetime", "region", "users", "applications", "privacy", "wellbeing", "about")))


def panel(key):
    """(Name, Symbol, Befehl) aus der Startdatei, die GNOME fuer jeden Bereich mitbringt, oder None"""
    file = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        file.read(FOLDER / f"gnome-{key}-panel.desktop", encoding="utf-8")
        entry = file["Desktop Entry"]
        return entry.get(f"name[{CODE}]") or entry["name"], entry.get("icon", ""), shlex.split(entry["exec"])
    except (KeyError, ValueError, OSError, configparser.Error):
        return None


def picture(name, side=30):
    """Symbol von GNOME in unserer Farbe; es ist sonst fuer helle Fenster gezeichnet"""
    pix = QPixmap(side * 2, side * 2)
    pix.fill(Qt.transparent)
    file = next((f for d in ICONS if (f := d / f"{name}.svg").exists()), None)
    if file:
        p = QPainter(pix)
        QSvgRenderer(str(file)).render(p)
        p.setCompositionMode(QPainter.CompositionMode_SourceIn)
        p.fillRect(pix.rect(), QColor(ui.GREEN))
        p.end()
    pix.setDevicePixelRatio(2)
    return pix


class PanelButton(QPushButton):
    def __init__(self, name, icon, command):
        super().__init__()
        self.setObjectName("panel")
        self.setAccessibleName(name)
        self.setAutoDefault(False)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 8, 12, 8)
        row.setSpacing(14)
        image, text = ui.label(), ui.label(name, wrap=True)
        image.setPixmap(picture(icon))
        image.setFixedWidth(30)
        row.addWidget(image)
        row.addWidget(text, 1)
        for w in (image, text):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFixedHeight(80)
        self.command = command
        self.clicked.connect(self.open)

    def open(self):
        self.setEnabled(False)             # das Fenster braucht einen Moment, sonst tippt man doppelt
        QTimer.singleShot(1500, self, lambda: self.setEnabled(True))
        if not launch("org.gnome.Settings", self.command):
            ui.tell(self.window(), "Fedora", tr("Die Einstellungen von Fedora ließen sich nicht öffnen."), True)


class Fedora(QWidget):
    LEAST, GAP = 250, 12

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(ui.label(tr("Die Einstellungen von Fedora öffnen sich in einem eigenen Fenster. Schließt du es, bist du "
                                  "wieder in DartDeck."), "muted", wrap=True))
        self.groups, self.count = [], 0
        wireless = any((n / "wireless").exists() for n in messwerte.NET.glob("*"))
        groups = [(title, [p for k in keys if (k != "wifi" or wireless) and (p := panel(k))]) for title, keys in PANELS]
        if shutil.which("gnome-control-center"):
            groups[-1][1].append((tr("Alle Einstellungen"), "org.gnome.Settings-system-symbolic", ["gnome-control-center"]))
        for title, panels in groups:
            if panels:
                lay.addSpacing(4)
                lay.addWidget(ui.label(title, "heading"))
                table = QGridLayout()
                table.setSpacing(self.GAP)
                lay.addLayout(table)
                self.groups.append((table, [PanelButton(*p) for p in panels]))
        if not self.groups:
            lay.addWidget(ui.label(tr("Auf diesem Rechner fehlen die Einstellungen von GNOME."), wrap=True))
        lay.addStretch()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        count = max(1, min(4, (self.width() + self.GAP) // (self.LEAST + self.GAP)))
        if count == self.count:
            return
        self.count = count
        for table, buttons in self.groups:
            for i in range(max(count, table.columnCount())):
                table.setColumnStretch(i, int(i < count))
            for i, b in enumerate(buttons):
                table.addWidget(b, i // count, i % count)

    def minimumSizeHint(self):
        return QSize(200, super().minimumSizeHint().height())


# ---------------------------------------------------------------- Seite
class System(QWidget):
    """Reiter ueber den Karten: Uebersicht, Fedora und die Schalter fuer den Dartrechner"""

    def __init__(self, columns):
        super().__init__()
        self.overview = Uebersicht()
        self.group, self.pages = QButtonGroup(self), QStackedWidget()
        lay, row = QVBoxLayout(self), QHBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        row.setSpacing(12)
        lay.addLayout(row)
        lay.addWidget(self.pages, 1)
        for i, (name, page) in enumerate(((tr("Übersicht"), self.overview), ("Fedora", Fedora()),
                                          (tr("Dartrechner"), ui.Columns(columns)))):
            b = ui.button(name, lambda n=i: self.pages.setCurrentIndex(n))
            b.setCheckable(True)
            b.setChecked(i == 0)
            self.group.addButton(b, i)
            row.addWidget(b, 1)
            self.pages.addWidget(ui.scroll_area(page))
