"""DartBridge und Dartroom Matrix miteinander bekannt machen, damit die Matrix auch ohne Autodarts zaehlt: DartBridge schickt
ihr die Wuerfe, dafuer braucht sie den eingeschalteten Ausgang „Dartroom Matrix“ mit der richtigen Adresse."""
import json
import sys
import threading
import urllib.request

from PySide6.QtCore import QObject, QTimer, Signal

from . import matrix, teile
from .sprache import tr

NEEDED = "0.60.1"                          # 0.60.0 haelt jeden Wurf auf, solange die Matrix nicht antwortet
OFTEN = 120_000                            # so oft nachsehen, solange nichts gespielt wird (ms)


def _set(cfg, on, host):
    patch = {"outputs": {"dartroom": {"enabled": on, **({"host": host} if host else {})}}}
    teile._json(cfg.dartbridge.rstrip("/") + "/api/config", json.dumps(patch).encode(), timeout=10)


def game(host):
    """Was die Matrix zur eigenen Zaehlung sagt, {} = kann sie nicht oder antwortet nicht."""
    try:
        with matrix.direct.open(urllib.request.Request(f"http://{host}/api/local"), timeout=4) as r:
            out = json.loads(r.read(1 << 16))
            return out if isinstance(out, dict) else {}
    except teile.ERRORS:
        return {}


def describe(have, output, info):
    """Satz fuer die Einstellungen: geht es, und wer zaehlt gerade?"""
    if not have:
        return "⚠  " + tr("DartBridge läuft nicht. Ohne sie zeigt die Matrix nur Spiele auf Autodarts.")
    if output is None:
        return "⚠  " + tr("Zum Spielen ohne Autodarts braucht DartBridge Version {new}, installiert ist {have}. Du findest sie "
                          "unter „Einstellungen → Updates und Hilfe“, solange sie neu ist mit „Beta-Versionen“.", new=NEEDED, have=have)
    if output == "aus":
        return tr("Der Ausgang „Dartroom Matrix“ ist in DartBridge ausgeschaltet. Die Matrix zeigt nur Spiele auf Autodarts.")
    if "nicht erreichbar" in output:
        return "⚠  " + tr("DartBridge erreicht die Matrix gerade nicht.")
    if not info:
        return "⚠  " + tr("Zum Spielen ohne Autodarts braucht die Matrix eine neuere Firmware. Du findest sie unter „Einstellungen → "
                          "Updates und Hilfe“.")
    if not info.get("on", True):
        return tr("Das Zählen ohne Autodarts ist auf der Matrix ausgeschaltet.")
    if info.get("ext"):
        return "✓  " + tr("Gerade zählt Autodarts.")
    if info.get("running"):
        return "✓  " + tr("Gerade zählt die Matrix selbst.")
    return "✓  " + tr("Bereit zum Spielen ohne Autodarts.")


class Bruecke(QObject):
    looked = Signal(str, str)              # verbundene Adresse oder "", Satz fuer die Einstellungen
    changed = Signal()

    def __init__(self, win, cfg):
        super().__init__(win)
        self.win, self.cfg, self.text = win, cfg, ""
        self.running = self.again = False
        self.looked.connect(self.on_looked)
        self.clock = QTimer(self, interval=OFTEN)
        self.clock.timeout.connect(lambda: self.win.busy() or self.look())
        self.clock.start()

    def look(self):
        """Einmal je Adresse den Ausgang einschalten; schaltet ihn der Benutzer danach in DartBridge aus, bleibt er aus."""
        if self.running:
            self.again = True
            return
        cfg, on, host, linked = self.cfg, self.cfg.matrix_on, self.cfg.matrix, self.cfg.matrix_linked
        if on and not host or not on and not linked:
            return
        self.running, free = True, not self.win.busy()       # DartBridge startet dabei ihre Ausgaenge neu, nicht mitten im Spiel

        def run():
            now, text = linked, ""
            try:
                state = teile.bridge_status(cfg) or {}
                have = str(state.get("version", ""))
                new = teile._key(have) >= teile._key(NEEDED)
                output = state.get("outputs", {}).get("dartroom") if new else None
                if on:
                    if output is not None and linked != host and free:
                        _set(cfg, True, host)
                        now, output = host, "aktiv"
                    text = describe(have, output, game(host))
                elif output is not None and free:
                    _set(cfg, False, "")
                    now = ""
            except teile.ERRORS as e:
                print("Matrix und DartBridge:", e, file=sys.stderr)
            try:
                self.looked.emit(now, text)
            except RuntimeError:           # Fenster inzwischen zu
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_looked(self, linked, text):
        self.running, self.text = False, text
        if linked != self.cfg.matrix_linked:
            self.cfg.matrix_linked = linked
            self.cfg.save()
        self.changed.emit()
        if self.again:
            self.again = False
            self.look()
