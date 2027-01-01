"""Lautstaerke, Netz und Uhrzeit in der Statuszeile von „Spielen“. Nur in der DartDeck-Sitzung, dort fehlt GNOMEs Leiste."""
import subprocess
import threading
import time

from PySide6.QtCore import QDateTime, QLocale, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from . import rechner, ui
from .sprache import CODE, tr


def _out(*args):
    try:
        return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def volume(percent=None):
    """Lautstaerke des Systems setzen und lesen; stumm = 0, None = kein Ausgang."""
    sink = "@DEFAULT_AUDIO_SINK@"
    if percent is not None:
        _out("wpctl", "set-volume", sink, f"{percent}%")
        _out("wpctl", "set-mute", sink, "0")
    now = _out("wpctl", "get-volume", sink)    # "Volume: 0.40" oder "Volume: 0.40 [MUTED]"
    try:
        return 0 if "MUTED" in now else min(100, round(float(now.split()[1]) * 100))
    except (ValueError, IndexError):
        return None


def network():
    """(Art, Staerke in Prozent): wired | wifi | none. Den Namen des WLANs braucht hier niemand."""
    kinds = [x.split(":")[0] for x in _out("nmcli", "-t", "-f", "TYPE,STATE", "device").splitlines() if x.endswith(":connected")]
    if "ethernet" in kinds:
        return "wired", 100
    if "wifi" in kinds:
        for x in _out("nmcli", "-t", "-f", "IN-USE,SIGNAL", "device", "wifi", "list", "--rescan", "no").splitlines():
            used, _, signal = x.partition(":")
            if used == "*" and signal.isdigit():
                return "wifi", int(signal)
        return "wifi", 100
    return "none", 0


def twelve_hours():
    return "12h" in _out("gsettings", "get", "org.gnome.desktop.interface", "clock-format")


def clock(twelve):
    return QLocale(CODE).toString(QDateTime.currentDateTime(), "h:mm AP" if twelve else "HH:mm")


class Volume(ui.Dialog):
    def __init__(self, parent, now, changed):
        super().__init__(parent)
        self.setWindowTitle(tr("Lautstärke"))
        self.setFixedWidth(min(560, ui.room(self)[0]))
        self.changed = changed
        box = QVBoxLayout(self)
        box.setContentsMargins(32, 28, 32, 24)
        box.setSpacing(18)
        head = QHBoxLayout()
        head.addWidget(ui.label(tr("Lautstärke"), "heading"), 1)
        self.value = ui.label(f"{now} %", "heading")
        head.addWidget(self.value)
        box.addLayout(head)
        self.slider = ui.Slider(tr("Lautstärke"))
        self.slider.setRange(0, 100)
        self.slider.setSingleStep(5)
        self.slider.setPageStep(10)
        self.slider.setValue(now)
        self.slider.valueChanged.connect(lambda v: self.value.setText(f"{v} %"))
        self.slider.chosen.connect(changed)
        box.addWidget(self.slider)
        row = QHBoxLayout()
        row.setSpacing(16)
        for text, step in (("−", -5), ("+", 5)):
            b = ui.button(text, lambda s=step: self.step(s))
            b.setAccessibleName(tr("Leiser") if step < 0 else tr("Lauter"))
            row.addWidget(b)
        row.addWidget(ui.button(tr("Fertig"), self.accept, "primary"), 1)
        box.addLayout(row)

    def step(self, by):
        self.slider.setValue(self.slider.value() + by)
        self.changed(self.slider.value())


class Anzeige(QWidget):
    read = Signal(object, object)              # Lautstaerke oder None, network() oder None

    def __init__(self, win):
        super().__init__()
        self.win, self.sound, self.net, self.shown = win, None, None, None
        self.net_at, self.reading = 0, False
        self.twelve = twelve_hours()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.b_sound, self.b_net, self.time = QPushButton(), QPushButton(), QPushButton(clock(self.twelve))
        self.time.setProperty("clock", True)
        for b, slot in ((self.b_sound, self.open_sound), (self.b_net, self.open_net), (self.time, self.open_time)):
            b.setObjectName("tray")
            b.setFocusPolicy(Qt.TabFocus)      # sonst bleibt nach dem Antippen ein Rahmen stehen
            b.setIconSize(QSize(30, 30))
            b.setMinimumSize(60, 48)
            b.setAutoDefault(False)
            b.clicked.connect(slot)
            row.addWidget(b)
        self.read.connect(self.show_state)
        self.b_sound.hide()
        self.b_net.hide()
        self.timer = QTimer(self, interval=2000)
        self.timer.timeout.connect(self.tick)

    def narrow(self, on):
        for b in (self.b_sound, self.b_net, self.time):
            b.setMinimumWidth(44 if on else 60)

    def showEvent(self, e):
        super().showEvent(e)
        self.net_at = 0
        self.tick()
        self.timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    def tick(self):
        now = clock(self.twelve)
        self.time.setText(now)
        self.time.setAccessibleName(tr("Datum und Uhrzeit") + f" {now}")
        if self.reading or self.win.busy():    # waehrend eines Spiels sieht das niemand
            return
        self.reading, look = True, time.monotonic() - self.net_at > 8
        if look:
            self.net_at = time.monotonic()
        threading.Thread(target=self.look, args=(look,), daemon=True).start()

    def look(self, all_of_it):
        if all_of_it:
            self.twelve = twelve_hours()
        self.read.emit(volume(), network() if all_of_it else None)

    def show_state(self, sound, net):
        self.reading, self.sound, self.net = False, sound, net or self.net
        kind, signal = self.net or ("none", 0)
        speaker = "sound0" if not sound else "sound1" if sound < 50 else "sound2"
        wire = {"wired": "wired", "none": "offline"}.get(kind) or f"wifi{1 + (signal >= 35) + (signal >= 60)}"
        look = sound, speaker, wire
        if look == self.shown:
            return
        self.shown = look
        self.b_sound.setVisible(sound is not None)
        self.b_sound.setIcon(ui.symbol(speaker, 30))
        self.b_sound.setAccessibleName(tr("Lautstärke") + f" {sound} %")
        self.b_net.show()
        self.b_net.setIcon(ui.symbol(wire, 30))
        self.b_net.setAccessibleName({"wired": tr("Netzwerk: Kabel"), "none": tr("Kein Netzwerk")}.get(kind) or tr("WLAN"))

    def open_sound(self):
        Volume(self.win, self.sound or 0, self.set_sound).exec()

    def set_sound(self, value):
        self.reading = True
        threading.Thread(target=lambda: self.read.emit(volume(value), None), daemon=True).start()

    def open_net(self):
        wired = (self.net or ("",))[0] == "wired"
        self.settings("network" if wired else "wifi", "network")

    def open_time(self):
        self.settings("datetime")

    def settings(self, *names):
        if self.win.guarded:                   # Kneipenmodus: nur ansehen
            return
        panel = next(filter(None, map(rechner.panel, names)), None)
        if not panel or not rechner.launch("org.gnome.Settings", panel[2]):
            ui.tell(self.win, "Fedora", tr("Die Einstellungen von Fedora ließen sich nicht öffnen."), True)
