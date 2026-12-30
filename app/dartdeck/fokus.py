"""Fenster „Kameras scharfstellen“: Der Benutzer dreht an der Linse, DartDeck misst und fuehrt zum schaerfsten Punkt."""
import math
import struct
import subprocess
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QBoxLayout, QButtonGroup, QDialog, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget)

from . import core, kamera, schaerfe, testblatt, ui
from .core import AppError
from .rechner import decimal
from .sprache import tr

ZONES = tr("Hinten"), tr("Mitte"), tr("Vorn")
COLORS = "#5aa9e6", "#e8edf3", "#e0a030"
INK = "#e8edf3"


# ---------------------------------------------------------------- Messen im Hintergrund
class Worker:
    """Eine Kamera: Bilder holen, messen, melden. Endet nach stop() und stellt die Regler zurueck."""

    def __init__(self, ident, device, sheet, say):
        self.ident, self.device, self.sheet = ident, device, sheet
        self.say = lambda what, value: say(self, what, value)
        self.over = threading.Event()
        self.thread = None
        self.spot = (.5, .6)               # Mitte der Lupe, Anteile des Bildes

    def start(self, before):
        """before = vorige Kamera; erst wenn sie losgelassen hat, geht es los."""
        def run():
            if before:
                before.stop()
            if not self.over.is_set():
                self.run()
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    def stop(self):
        """Anhalten und warten, bis die Kamera frei ist."""
        self.over.set()
        self.thread.join(8)

    def run(self):
        try:
            with kamera.Camera(self.device) as cam:
                cam.prepare()
                try:
                    self.work(cam)
                finally:
                    cam.put_back()
        except AppError as e:
            self.say("problem", str(e))
        except Exception as e:  # noqa: BLE001
            self.say("problem", tr("Unerwarteter Fehler: {name}: {e}", name=type(e).__name__, e=e))

    def picture(self, cam):
        """Naechstes ganzes Bild, None = angehalten."""
        broken = 0
        while not self.over.is_set():
            image = QImage.fromData(cam.frame(), "JPG")
            if image.width() == cam.width and image.height() == cam.height:
                return image
            broken += 1
            if broken > 30:
                raise AppError(tr("Diese Kamera liefert kein passendes Bild."))
        return None

    def work(self, cam):
        zones = schaerfe.zones(cam.width, cam.height, kamera.homography(self.ident),
                               schaerfe.SHEET if self.sheet else schaerfe.BOARD)
        self.say("zones", [QRectF(z.x() / cam.width, z.y() / cam.height, z.width() / cam.width, z.height() / cam.height)
                           for z in zones])
        for _ in range(16):                # ueberstrahltes Weiss verfaelscht: erst dunkler stellen, dann bleibt es so
            for _ in range(4):             # bis der neue Wert im Bild ankommt
                cam.frame()
            if (image := self.picture(cam)) is None:
                return
            if max(schaerfe.bright(schaerfe.gray(image, z)) for z in zones) < .005 or not cam.darker():
                break
        eye, widths = schaerfe.Eye(), None
        while (image := self.picture(cam)) is not None:
            parts = [schaerfe.gray(image, z) for z in zones]
            values = eye.add([schaerfe.look(g) for g in parts])
            if self.sheet and eye.fresh:
                widths = [schaerfe.edges(g) for g in parts]
            w, h = 480, 360
            x = min(max(0, int(self.spot[0] * cam.width - w / 2)), max(0, cam.width - w))
            y = min(max(0, int(self.spot[1] * cam.height - h / 2)), max(0, cam.height - h))
            self.say("frame", (image.scaledToWidth(640), image.copy(QRect(x, y, w, h)), eye.state, eye.fresh, values, widths))


# ---------------------------------------------------------------- Toene
class Sound(QObject):
    """Toene ueber die Standard-Soundkarte, auch wenn sie unterwegs wechselt.

    Der Kanal bleibt die ganze Zeit offen und spielt sonst Stille: Bluetooth braucht zum Aufwachen fast eine Sekunde und
    verschluckt kurze Toene. NOTES: (Hoehe in Hz, Dauer in s), Hoehe 0 = Pause."""
    NOTES = {"tick": ((880, .09),), "up": ((784, .1), (1175, .16)), "down": ((587, .1), (392, .18)),
             "found": ((784, .12), (988, .12), (1319, .3)), "good": ((1319, .12), (0, .05), (1319, .12), (0, .05), (1760, .35))}
    RATE = 44100
    changed = Signal(str)                  # Name der Soundkarte, "" = keine

    def __init__(self, parent):
        super().__init__(parent)
        self.on, self.name, self.sink, self.pipe, self.waiting, self.ready = True, "", None, None, b"", {}
        try:
            from PySide6 import QtMultimedia
        except ImportError:                # ohne Ton geht es auch
            self.media = None
            return
        self.media = QtMultimedia
        self.devices = QtMultimedia.QMediaDevices(self)
        self.devices.audioOutputsChanged.connect(self.open)
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self.feed)
        self.open()

    def open(self):
        """An die jetzige Standard-Soundkarte anschliessen."""
        device = self.media.QMediaDevices.defaultAudioOutput()
        name = "" if device.isNull() else device.description()
        if self.sink and name == self.name:
            return
        self.close()
        self.name = name
        if name:
            form = self.media.QAudioFormat()
            form.setSampleRate(self.RATE)
            form.setChannelCount(2)
            form.setSampleFormat(self.media.QAudioFormat.Int16)
            self.sink = self.media.QAudioSink(device, form, self)
            self.sink.setBufferSize(self.RATE * 4 // 4)            # eine Viertelsekunde
            self.pipe = self.sink.start()
            self.timer.start()
        self.changed.emit(name)

    def close(self):
        if self.media:
            self.timer.stop()
        if self.sink:
            self.sink.stop()
            self.sink.deleteLater()
        self.sink = self.pipe = None
        self.waiting = b""

    def feed(self):
        if not self.pipe:
            return
        free = self.sink.bytesFree() // 4 * 4
        if free > 0:
            data, self.waiting = self.waiting[:free], self.waiting[free:]
            self.pipe.write(data.ljust(free, b"\0"))

    def wave(self, name):
        """Kraeftiger Klang mit Obertoenen, der auch aus kleinen Lautsprechern durchkommt"""
        if name not in self.ready:
            out = []
            for pitch, length in self.NOTES[name]:
                n = int(self.RATE * length)
                for i in range(n):
                    t = 2 * math.pi * pitch * i / self.RATE
                    v = (math.sin(t) + .45 * math.sin(2 * t) + .25 * math.sin(3 * t)) / 1.35
                    v = int(30000 * max(-1, min(1, v)) * min(1, i / 150, (n - i) / 900))
                    out += (v, v)
            self.ready[name] = struct.pack(f"<{len(out)}h", *out)
        return self.ready[name]

    def play(self, name):
        if self.on and self.pipe:
            self.waiting = self.wave(name)


# ---------------------------------------------------------------- Bild und Kurve
class Picture(QWidget):
    """Lupe in voller Aufloesung, in der Ecke das ganze Bild. Antippen verschiebt die Lupe."""
    moved = Signal(float, float)

    def __init__(self):
        super().__init__()
        self.whole = self.part = None
        self.zones, self.spot, self.text = [], (.5, .6), ""
        self.setMinimumSize(300, 200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def small(self):
        w = self.width() * .36
        h = w * (self.whole.height() / self.whole.width() if self.whole else .75)
        return QRectF(self.width() - w - 12, 12, w, h)

    def mousePressEvent(self, e):
        box = self.small()
        if self.whole and box.contains(e.position()):
            self.spot = ((e.position().x() - box.x()) / box.width(), (e.position().y() - box.y()) / box.height())
            self.moved.emit(*self.spot)

    mouseMoveEvent = mousePressEvent

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 16, 16)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor("#0b0e12"))
        if not self.whole:
            p.setPen(QColor(ui.MUTED))
            p.drawText(self.rect().adjusted(24, 24, -24, -24), Qt.AlignCenter | Qt.TextWordWrap, self.text)
            return
        k = max(self.width() / self.part.width(), self.height() / self.part.height())
        w, h = self.part.width() * k, self.part.height() * k
        p.drawImage(QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), self.part)
        box = self.small()
        p.drawImage(box, self.whole)
        for zone, color in zip(self.zones, COLORS):
            p.setPen(QPen(QColor(color), 2))
            p.drawRect(QRectF(box.x() + zone.x() * box.width(), box.y() + zone.y() * box.height(),
                              zone.width() * box.width(), zone.height() * box.height()))
        p.setPen(QPen(QColor(ui.GREEN), 3))
        p.drawEllipse(QPointF(box.x() + self.spot[0] * box.width(), box.y() + self.spot[1] * box.height()), 11, 11)
        p.setPen(QPen(QColor("#364252"), 2))
        p.drawRect(box)


class Meter(QWidget):
    """Grosser Balken mit der gruenen Zone am Ende"""

    def __init__(self):
        super().__init__()
        self.value = None
        self.setFixedHeight(26)

    def set(self, value):
        self.value = value
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        box = QRectF(0, 4, self.width(), 18)
        p.setBrush(QColor("#263140"))
        p.drawRoundedRect(box, 9, 9)
        # von 50 bis 100 %, sonst waere der entscheidende Teil kaum zu sehen
        p.setBrush(QColor("#1d4634"))
        start = box.width() * (schaerfe.GOOD - .5) * 2
        p.drawRoundedRect(QRectF(start, 4, box.width() - start, 18), 6, 6)
        if self.value is not None:
            p.setBrush(QColor(ui.GREEN if self.value >= schaerfe.GOOD else ui.AMBER))
            p.drawRoundedRect(QRectF(0, 4, max(18, box.width() * min(1, max(0, (self.value - .5) * 2))), 18), 9, 9)


class Curve(QWidget):
    """Die Messungen der drei Zonen, je bezogen auf ihren Bestwert"""
    SHOWN = 40                             # Messungen

    def __init__(self):
        super().__init__()
        self.search = None
        self.setMinimumHeight(70)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 5, -7, -5)
        p.setPen(QPen(QColor("#263140"), 1))
        for part in (0, .5, 1):
            p.drawLine(QPointF(box.left(), box.top() + box.height() * part), QPointF(box.right(), box.top() + box.height() * part))
        path = self.search.rests[-self.SHOWN:] if self.search else []
        if not path:
            return
        least = min(min(v[i] / self.search.best[i] for i in range(3)) for v in path)
        floor = min(.9, least)
        for i, color in enumerate(COLORS):
            line = QPainterPath()
            for n, v in enumerate(path):
                spot = QPointF(box.left() + 5 + n * (box.width() - 5) / max(10, len(path) - 1),
                               box.top() + (1 - v[i] / self.search.best[i]) / (1 - floor) * box.height())
                line.lineTo(spot) if n else line.moveTo(spot)
            p.setPen(QPen(QColor(color), 2.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(line)
            p.setBrush(QColor(color))
            for n in range(line.elementCount()):
                last = n == line.elementCount() - 1
                p.drawEllipse(QPointF(line.elementAt(n).x, line.elementAt(n).y), *((5, 5) if last else (2.5, 2.5)))


# ---------------------------------------------------------------- Fenster
class Fokus(QDialog):
    told = Signal(object, str, object)     # Worker, was, Wert
    ready = Signal(object, str)            # Kameras, Fehlertext
    back = Signal(str)                     # Autodarts laeuft wieder: "" oder Fehlertext

    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle(tr("Kameras scharfstellen"))
        self.setFocusPolicy(Qt.StrongFocus)
        self.cams, self.now, self.worker, self.results, self.sound_text = [], 0, None, {}, ""
        self.search, self.widths, self.state, self.leaving, self.opened = schaerfe.Search(), None, "", False, False
        self.active = self.tour = self.turned = False    # misst gerade; eine nach der anderen; an einer Linse gedreht
        self._build()
        self.sound = Sound(self)
        self.sound.changed.connect(self.show_sound)
        self.show_sound(self.sound.name)
        self.told.connect(self.on_told)
        self.ready.connect(self.on_ready)
        self.back.connect(self.on_back)
        width, height = ui.room(self)
        self.resize(width, height)
        if win.isFullScreen():
            self.setWindowState(Qt.WindowFullScreen)
        self.setFocus()
        self.say(tr("Autodarts macht Pause …"), "")
        self.enable(False)

        def run():
            cams, problem = [], ""
            try:
                cams = kamera.find()       # vor der Pause: Autodarts kennt die Reihenfolge
                if cams:
                    kamera.pause()
                    time.sleep(.5)
            except (AppError, OSError) as e:
                problem = str(e)
            self.emit(self.ready, cams, problem)
        threading.Thread(target=run, daemon=False).start()

    def emit(self, signal, *args):
        try:
            signal.emit(*args)
        except RuntimeError:               # Fenster inzwischen weg
            pass

    # ------------------------------------------------------------ Aufbau
    def _build(self):
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 16, 20, 16)
        box.setSpacing(12)
        self.tabs = QHBoxLayout()
        self.tabs.setSpacing(10)
        self.group = QButtonGroup(self)
        self.group.idClicked.connect(self.choose)
        box.addLayout(self.tabs)
        self.middle = QBoxLayout(QBoxLayout.LeftToRight)
        self.middle.setSpacing(18)
        box.addLayout(self.middle, 1)
        self.picture = Picture()
        self.picture.moved.connect(self.look_at)
        self.middle.addWidget(self.picture, 3)
        side = QVBoxLayout()
        side.setSpacing(8)
        self.middle.addLayout(side, 2)
        self.head, self.info = ui.label("", "title", wrap=True), ui.label("", "muted", wrap=True)
        side.addWidget(self.head)
        side.addWidget(self.info)
        self.percent = QLabel("")
        self.percent.setTextFormat(Qt.PlainText)
        side.addWidget(self.percent)
        self.status = ui.label("")
        side.addWidget(self.status)
        self.meter = Meter()
        side.addWidget(self.meter)
        names = QHBoxLayout()
        names.setSpacing(14)
        self.names = []
        for name, color in zip(ZONES, COLORS):
            lab = ui.label(name)
            lab.setStyleSheet(f"color: {color}")
            names.addWidget(lab)
            self.names.append(lab)
        names.addStretch()
        side.addLayout(names)
        self.curve = Curve()
        side.addWidget(self.curve, 1)
        self.sheet_info = ui.label("", "muted", wrap=True)
        side.addWidget(self.sheet_info)
        self.b_next = ui.button("", self.take, "primary")
        side.addWidget(self.b_next)
        self.b_next.hide()
        row = QHBoxLayout()
        row.setSpacing(10)
        self.b_again = ui.button(tr("Neu messen"), self.restart)
        self.b_sheet = ui.button(tr("Mit Testblatt"), self.toggle_sheet)
        self.b_sheet.setCheckable(True)
        self.b_print = ui.button(tr("Testblatt drucken"), self.print_sheet)
        self.b_sound = ui.button(tr("Ton"), self.toggle_sound)
        self.sound_name = ui.label("", "small")
        self.b_sound.setCheckable(True)
        self.b_sound.setChecked(True)
        self.b_done = ui.button(tr("Fertig"), self.close)
        for b in (self.b_again, self.b_sheet, self.b_print, self.b_sound, self.b_next, self.b_done):
            b.setFocusPolicy(Qt.TabFocus)  # der gruene Rahmen heisst hier: an
        for b in (self.b_again, self.b_sheet, self.b_print, self.b_sound):
            row.addWidget(b)
        row.addWidget(self.sound_name)
        row.addStretch()
        row.addWidget(self.b_done)
        box.addLayout(row)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        tall = self.width() < 860
        self.middle.setDirection(QBoxLayout.TopToBottom if tall else QBoxLayout.LeftToRight)
        self.setStyleSheet("QPushButton { padding: 0 8px; }" if tall else "")
        size = 34 if tall or self.height() < 640 else 64
        self.percent.setStyleSheet(f"font-size: {size}px; font-weight: 700")
        self.curve.setVisible(self.height() >= 560)
        self.fit_sound()

    # ------------------------------------------------------------ Kameras
    def on_ready(self, cams, problem):
        self.opened = True
        self.cams = cams
        if self.leaving:
            return self.finish()
        if problem or not cams:
            self.picture.text = problem or tr("Keine Kamera gefunden. Prüfe die Kabel.")
            self.picture.update()
            return self.say(tr("Das hat nicht geklappt"), self.picture.text)
        for i in range(len(cams)):
            b = ui.button("", lambda: None)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.TabFocus)
            self.group.addButton(b, i)
            self.tabs.addWidget(b)
        self.enable(True)
        self.overview()

    def enable(self, on):
        for b in (self.b_again, self.b_sheet, self.b_next):
            b.setEnabled(on)

    def left(self):
        return [i for i in range(len(self.cams)) if i not in self.results]

    def keep(self):
        """Ergebnis der jetzigen Kamera merken, egal wie es weitergeht."""
        if self.active and self.search.done and self.search.hint in ("good", "near", "more"):
            self.results[self.now] = self.search.percent

    def overview(self):
        """Keine Kamera laeuft: Der Benutzer sucht sich eine aus, auch eine, die schon fertig ist."""
        self.keep()
        self.active = False
        if self.worker:
            self.worker.over.set()
        self.group.setExclusive(False)
        for b in self.group.buttons():
            b.setChecked(False)
        self.group.setExclusive(True)
        self.show_tabs()
        self.search = self.curve.search = schaerfe.Search()
        self.picture.whole, self.picture.text = None, tr("Tippe oben auf eine Kamera.")
        self.picture.update()
        self.curve.update()
        self.head.setStyleSheet("")
        if self.left():
            self.say(tr("Welche Kamera?"), tr("Tippe oben auf die Kamera, die du einstellen willst. Oder geh alle der Reihe nach "
                                              "durch."))
            self.b_next.setText(tr("Alle der Reihe nach"))
        else:
            self.say(tr("Alle Kameras sind eingestellt"), tr("Willst du eine noch einmal einstellen, tippe oben darauf."))
            self.b_next.setText(tr("Fertig"))
        for lab in (self.percent, self.status):
            lab.setText("")
        self.meter.set(None)
        for lab, name in zip(self.names, ZONES):
            lab.setText(name)
        self.sheet_info.hide()
        self.b_again.setEnabled(False)
        self.b_next.setEnabled(True)
        self.b_next.show()

    def choose(self, i):
        self.keep()
        self.active = True
        self.b_again.setEnabled(True)
        self.now = i
        self.group.button(i).setChecked(True)
        self.show_tabs()
        self.again()

    def show_tabs(self):
        for i in range(len(self.cams)):
            mark = f"  ✓ {self.results[i]:.0%}".replace("%", " %") if i in self.results else ""
            self.group.button(i).setText(tr("Kamera {n}", n=i + 1) + mark)

    def restart(self):
        """Von vorn: Das alte Ergebnis dieser Kamera gilt nicht mehr."""
        self.results.pop(self.now, None)
        self.show_tabs()
        self.again()

    def again(self):
        """Neue Messung an der gewaehlten Kamera. Die vorige muss erst losgelassen haben."""
        self.search, self.widths, self.state = schaerfe.Search(), None, ""
        self.curve.search = self.search
        self.picture.whole, self.picture.text = None, tr("Kamera startet …")
        self.picture.update()
        old = self.worker
        ident, device = self.cams[self.now]
        self.worker = Worker(ident, device, self.b_sheet.isChecked(), lambda *x: self.emit(self.told, *x))
        self.worker.spot = self.picture.spot
        if old:
            old.over.set()
        self.worker.start(old)
        self.show_state()

    def look_at(self, x, y):
        if self.worker:
            self.worker.spot = (x, y)

    def on_told(self, worker, what, value):
        if worker is not self.worker or self.leaving or not self.active:
            return
        if what == "problem":
            self.picture.whole, self.picture.text = None, value
            self.picture.update()
            self.say(tr("Das hat nicht geklappt"), value)
        elif what == "zones":
            self.picture.zones = value
        else:
            self.picture.whole, self.picture.part, self.state, fresh, values, self.widths = value
            if values:
                if fresh:
                    self.measured(values)
                elif self.state == "steady" and self.search.rests:
                    self.search.add(values)    # nur in Ruhe: eine Hand am Bildrand taeuscht sonst Schaerfe vor
            self.picture.update()
            self.curve.update()
            self.show_state()

    # ------------------------------------------------------------ Anzeige
    TEXT = {
        "first": (tr("Hand noch weg lassen"), tr("DartDeck schaut sich das Board kurz ohne Hand an.")),
        "start": (tr("Dreh ein Stück an der Linse"), tr("Etwa eine Achteldrehung, dann nimm die Hand weg. Sobald nichts mehr "
                                                        "wackelt, misst DartDeck und piept.")),
        "on": (tr("Weiter in dieser Richtung"), tr("Wieder ein Stück drehen, Hand weg, auf den Ton warten. Mach auch weiter, "
                                                   "wenn es wieder unschärfer wird: So findet DartDeck den besten Punkt.")),
        "wrong": (tr("Andersherum drehen"), tr("Diese Richtung hilft nicht weiter. Dreh ab jetzt andersherum, auch über die Stelle hinaus, an der du "
                                               "angefangen hast.")),
        "back": (tr("Zurückdrehen"), tr("Der schärfste Punkt liegt in der anderen Richtung. Dreh in ganz kleinen Stücken und "
                                        "nimm nach jedem die Hand weg.")),
        "far": (tr("Richtig so, weiter"), tr("In ganz kleinen Stücken in dieser Richtung weiter, nach jedem die Hand weg.")),
        "near": (tr("Gleich da"), tr("Noch ein winziges Stück in dieser Richtung, dann Hand weg.")),
        "more": (tr("Schon scharf"), tr("Dreh ein winziges Stück in dieser Richtung weiter. Wird es nicht mehr "
                                                    "besser, bist du am Ziel.")),
        "good": (tr("Scharf!"), tr("Besser wird es für Autodarts nicht. Mach die Linse fest, falls sie einen Feststellring hat, "
                                   "und warte noch eine Messung ab. Bleibt es grün, ist diese Kamera fertig."))}
    STATE = {"first": tr("Schaut …"), "hand": tr("Hand im Bild, nimm sie zum Messen weg"),
             "moving": tr("Wackelt noch …"), "steady": tr("Gemessen ✓")}

    def measured(self, values):
        """Eine neue Messung in Ruhe: merken und hoerbar machen."""
        before, was = self.search.rests[-1] if self.search.rests else None, self.search.done
        self.search.rest(values)
        hint = self.search.hint
        self.turned = self.turned or hint != "start"
        if hint == "good":
            tone = "good"
        elif self.search.done and not was:
            tone = "found"
        elif before is None:
            tone = "tick"
        else:
            now, then = self.search.balance(values), self.search.balance(before)
            tone = "tick" if abs(now - then) < .01 else "up" if now > then else "down"
        self.sound.play(tone)
        try:                               # nur Zahlen, fuer die Fehlersuche
            log = core.DATA / "scharfstellen.log"
            big = log.exists() and log.stat().st_size > 200_000
            with open(log, "w" if big else "a") as f:
                if before is None:
                    f.write(f"--- {time.strftime('%d.%m.%Y')} Kamera {self.now + 1}\n")
                f.write(f"{time.strftime('%H:%M:%S')} {self.now + 1} {hint} {tone} " + " ".join(f"{v:.3f}" for v in values) + "\n")
        except OSError:
            pass

    def say(self, head, info):
        self.head.setText(head)
        self.info.setText(info)

    def show_state(self):
        hint = self.search.hint if self.search.rests else "first" if self.state in ("", "first") else "start"
        part = self.search.percent
        self.say(*self.TEXT[hint])
        self.head.setStyleSheet(f"color: {ui.GREEN if hint in ('good', 'more') else ui.AMBER if hint in ('wrong', 'back') else INK}")
        self.percent.setText(f"{part * 100:.0f} %" if part is not None else "–")
        self.meter.set(part)
        self.status.setText(self.STATE.get(self.state, ""))
        self.status.setStyleSheet(f"color: {ui.GREEN if self.state == 'steady' else ui.AMBER if self.state == 'hand' else ui.MUTED}")
        for i, lab in enumerate(self.names):
            lab.setText(ZONES[i] + (f" {self.search.now[i] / self.search.best[i] * 100:.0f} %" if part is not None else ""))
        self.sheet_info.setVisible(self.b_sheet.isChecked())
        if self.b_sheet.isChecked():
            found = [(n, w) for n, w in zip(ZONES, self.widths or []) if w is not None]
            self.sheet_info.setText(tr("Kantenbreite in Bildpunkten, kleiner ist schärfer: ") + " · ".join(
                f"{n} {decimal(w)}" for n, w in found) if found else
                tr("Kein Testblatt zu erkennen. Häng es flach ans Board, den Stern auf das Bull."))
        more = [i for i in self.left() if i != self.now]
        self.b_next.setText(tr("Weiter mit Kamera {n}", n=more[0] + 1) if more and self.tour else tr("Diese Kamera ist fertig"))
        self.b_next.setEnabled(hint in ("good", "near", "more"))
        self.b_next.show()

    def take(self):
        """Der gruene Knopf: naechste Kamera, zurueck zur Auswahl oder schliessen."""
        if self.active:
            self.keep()
        elif self.left():
            self.tour = True
        else:
            return self.close()
        if self.tour and self.left():
            return self.choose(self.left()[0])
        self.tour = False
        self.overview()

    # ------------------------------------------------------------ Knoepfe unten
    def toggle_sheet(self):
        if self.active:
            self.restart()

    def toggle_sound(self):
        self.sound.on = self.b_sound.isChecked()
        self.sound.play("up")              # gleich hoeren, ob es laut genug ist

    def show_sound(self, name):
        """Aus welchem Lautsprecher es kommt: Ein Bluetooth-Geraet kann getrennt sein, dann nimmt Fedora ein anderes."""
        self.sound_text = tr("Ton über: {name}", name=name) if name else tr("Kein Lautsprecher gefunden")
        self.fit_sound()

    def fit_sound(self):
        wide = self.width() >= 860
        self.sound_name.setVisible(wide)
        room = max(80, self.width() - 860)
        self.sound_name.setText(self.sound_name.fontMetrics().elidedText(self.sound_text, Qt.ElideRight, room))

    def print_sheet(self):
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or Path.home())
        path = folder / tr("DartDeck-Testblatt.pdf")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            fine = testblatt.save(path)
        except OSError:
            fine = False
        if not fine:
            return ui.tell(self, tr("Testblatt"), tr("Das Testblatt ließ sich nicht speichern."), True)
        if ui.ask(self, tr("Testblatt"), tr("Das Testblatt ist gespeichert"), tr(
                "Du findest es unter „Dokumente“ als {name}. Druck es in Originalgröße auf A4 und häng es flach ans Board, den "
                "Stern auf das Bull und die lange Seite von oben nach unten.", name=path.name), tr("Öffnen"), tr("OK")):
            try:
                subprocess.Popen(["xdg-open", str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                pass

    # ------------------------------------------------------------ Ende
    def reject(self):
        self.close()

    def closeEvent(self, e):
        """Erst zu, wenn Autodarts die Kameras wieder hat."""
        if self.leaving == "done":
            return super().closeEvent(e)
        e.ignore()
        if self.leaving:
            return
        self.keep()
        self.leaving = True
        self.enable(False)
        self.b_done.setEnabled(False)
        for b in self.group.buttons():
            b.setEnabled(False)
        self.say(tr("Autodarts startet wieder …"), "")
        self.head.setStyleSheet("")
        if self.opened:
            self.finish()

    def finish(self):
        def run():
            problem = ""
            if self.worker:
                self.worker.stop()
            try:
                kamera.resume()
            except AppError as e:
                problem = str(e)
            self.emit(self.back, problem)
        threading.Thread(target=run, daemon=False).start()

    def on_back(self, problem):
        self.sound.close()
        self.leaving = "done"
        self.done(1)
        if problem:
            ui.tell(self.parentWidget(), "Autodarts", problem, True)
        elif self.results or self.turned:
            ui.tell(self.parentWidget(), tr("Kameras scharfstellen"), tr(
                "Die Kameras sind eingestellt\n\nDie Linsen sitzen jetzt anders. Kalibriere das Board neu: „Board einrichten“ öffnen "
                "und dort die Kalibrierung starten."))
