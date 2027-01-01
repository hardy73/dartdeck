"""Die Erweiterung fuer Autodarts immer passend zur Firmware der Dartroom Matrix halten, ohne Zutun des Benutzers."""
import sys
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal

from . import matrix
from .core import AppError
from .sprache import tr

OFTEN = 120_000                            # so oft nachsehen, solange nichts gespielt wird (ms)
FRESH = 20                                 # so lange gilt das letzte Nachsehen vor dem Oeffnen von Autodarts (s)
PATIENCE = 3000                            # laenger wartet das Oeffnen von Autodarts nicht (ms)


class Pflege(QObject):
    fetched = Signal(str, object)          # Adresse, Erweiterung der Matrix oder None = antwortet nicht
    changed = Signal()                     # text oder Erweiterung ist neu

    def __init__(self, win, cfg):
        super().__init__(win)
        self.win, self.cfg = win, cfg
        self.running, self.again, self.answered, self.when = False, False, False, 0
        self.then, self.text = None, ""
        self.fetched.connect(self.on_fetched)
        self.clock = QTimer(self, interval=OFTEN)
        self.clock.timeout.connect(lambda: self.win.busy() or self.look())
        self.clock.start()
        self.limit = QTimer(self, singleShot=True, interval=PATIENCE)
        self.limit.timeout.connect(self.go_on)

    def look(self):
        if not self.cfg.matrix_on or not self.cfg.matrix:
            return
        if self.running:
            self.again = True
            return
        self.running, host = True, self.cfg.matrix

        def run():
            files = matrix.fetch(host)
            try:
                self.fetched.emit(host, files)
            except RuntimeError:           # Fenster inzwischen zu
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_fetched(self, host, files):
        self.running, self.answered, self.when = False, files is not None, time.monotonic()
        # Chromium liest die Dateien der Erweiterung auch spaeter noch: nicht austauschen, solange es laeuft
        if files and self.cfg.matrix_on and host == self.cfg.matrix and not self.win.browser.running():
            try:
                version, new = matrix.install(files, host)
                self.text = tr("Erweiterung für Autodarts: Fassung {version}, passend zur Matrix.", version=version)
            except AppError as e:
                new, self.text = False, "⚠  " + str(e)
                print(e, file=sys.stderr)
            if new:
                self.win.views["autodarts"].show_extensions()
        self.changed.emit()
        if self.again:
            self.again = False
            self.look()
        self.go_on()

    def before(self, then):
        """Vor dem Oeffnen von Autodarts nachsehen, dann weiter mit then(). True = es dauert noch einen Moment."""
        if not self.cfg.matrix_on or not self.answered or time.monotonic() - self.when < FRESH:
            return False                   # eine ausgeschaltete Matrix soll nicht aufhalten
        self.then = then
        self.limit.start()
        self.look()
        return True

    def go_on(self):
        self.limit.stop()
        then, self.then = self.then, None
        if then:
            then()

    def drop(self):
        """Matrix abgeschaltet: Ihre Erweiterung hat nichts mehr zu tun."""
        self.text = ""
        try:
            matrix.remove()
        except OSError as e:
            print(e, file=sys.stderr)
        self.win.views["autodarts"].show_extensions()
