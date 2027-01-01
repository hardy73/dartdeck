"""Bluetooth-Lautsprecher nach dem Start von selbst wieder verbinden.

BlueZ verbindet nur nach Funkabriss oder Standby neu. Nach einem Neustart wartet es, dass der Lautsprecher sich meldet,
und viele tun das nie. DartDeck merkt sich deshalb den zuletzt verbundenen und stoesst die Verbindung an.
"""
import json
import subprocess
import threading
import time

from PySide6.QtCore import SLOT, QObject, QTimer, Signal, Slot
from PySide6.QtDBus import QDBusConnection, QDBusMessage

SINK = "0000110b-0000-1000-8000-00805f9b34fb"          # nimmt Ton entgegen (A2DP)
DEVICE, ADAPTER = "org.bluez.Device1", "org.bluez.Adapter1"
LOOK = 15_000                              # so oft nachsehen (ms)
WAITS = (0, 10, 20, 30)                    # Pausen vor den ersten Versuchen (s), danach EAGER, spaeter CALM
EAGER, CALM, EARLY = 60, 180, 600          # CALM ab EARLY Sekunden nach dem Start, und nicht mehr mitten im Spiel


def _busctl(*args, timeout=5):
    try:
        r = subprocess.run(["busctl", "--system", "--json=short", *args], capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def speakers():
    """{Pfad: verbunden} der gekoppelten Lautsprecher an eingeschalteten Adaptern, None = Bluetooth laeuft nicht."""
    try:
        have = json.loads(_busctl("call", "org.bluez", "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects") or "")["data"][0]
        on = {p for p, x in have.items() if ADAPTER in x and x[ADAPTER]["Powered"]["data"]}
        return {p: x[DEVICE]["Connected"]["data"] for p, x in have.items()
                if DEVICE in x and x[DEVICE]["Paired"]["data"] and not x[DEVICE]["Blocked"]["data"]
                and x[DEVICE]["Adapter"]["data"] in on and SINK in x[DEVICE].get("UUIDs", {"data": []})["data"]}
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def connect(path):
    return _busctl("--timeout=25", "call", "org.bluez", path, DEVICE, "Connect", timeout=30) is not None


def pick(have, known):
    """Welcher soll verbunden werden? "" = keiner: schon einer da, oder nicht eindeutig."""
    if not have or any(have.values()):
        return ""
    if known in have:
        return known
    return next(iter(have)) if len(have) == 1 else ""


class Lautsprecher(QObject):
    looked = Signal(object, str)           # speakers(), gerade verbundener Pfad

    def __init__(self, win, cfg):
        super().__init__(win)
        self.win, self.cfg = win, cfg
        self.running, self.tries, self.start = False, 0, time.monotonic()
        self.next = self.start
        self.released = ""                 # diesen hat der Benutzer selbst getrennt: in Ruhe lassen
        self.looked.connect(self.on_looked)
        self.bus = QDBusConnection.systemBus()
        self.bus.connect("org.bluez", "", DEVICE, "Disconnected", self, SLOT("gone(QDBusMessage)"))
        self.clock = QTimer(self, interval=LOOK)
        self.clock.timeout.connect(self.look)
        self.clock.start()
        QTimer.singleShot(4000, self, self.look)       # vorher kennt PipeWire die Tonverfahren noch nicht

    @Slot(QDBusMessage)
    def gone(self, message):
        """Verbindung zu Ende. Nur wenn sie auf diesem Rechner getrennt wurde, war es Absicht."""
        if message.path() == self.cfg.speaker:
            self.released = self.cfg.speaker if str((message.arguments() or [""])[0]).endswith("Local") else ""
            self.again()

    def again(self):
        self.tries, self.next = 0, time.monotonic() + 20      # bei einem Abriss versucht es zuerst BlueZ

    def look(self):
        if self.running or not self.cfg.speaker_auto:
            return
        now = time.monotonic()
        may = now >= self.next and not (now - self.start > EARLY and self.win.busy())
        self.running, known, released = True, self.cfg.speaker, self.released

        def run():
            have, done = speakers(), ""
            path = pick(have, known)
            if may and path and path != released:
                done = path if connect(path) else "-"
            try:
                self.looked.emit(have, done)
            except RuntimeError:           # Fenster inzwischen zu
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_looked(self, have, done):
        self.running = False
        linked = done if done not in ("", "-") else next((p for p, on in (have or {}).items() if on), "")
        if linked:
            self.tries, self.released = 0, ""
            if linked != self.cfg.speaker:
                self.cfg.speaker = linked
                self.cfg.save()
        elif done == "-":                  # ausgeschaltet oder ausser Reichweite
            self.tries += 1
            now = time.monotonic()
            self.next = now + (WAITS[self.tries] if self.tries < len(WAITS) else EAGER if now - self.start < EARLY else CALM)
