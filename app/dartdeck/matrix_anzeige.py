"""Der Dartroom Matrix melden, welche App gerade offen ist: Startanimation, dann der Name, beim Schliessen die Uhr.
Die Matrix kann das ab Firmware 0.9.4; eine aeltere lehnt die Meldung ab, das stoert nicht."""
import json
import threading
import urllib.request

from PySide6.QtCore import QObject, QTimer

from . import matrix, teile
from .sprache import tr

AGAIN = 120_000                            # so oft wiederholen (ms): nach 5 Minuten ohne Meldung vergisst die Matrix den Namen


class Anzeige(QObject):
    def __init__(self, win, cfg):
        super().__init__(win)
        self.cfg, self.name, self.opened = cfg, "", False
        self.todo, self.lock, self.working = [], threading.Lock(), False
        self.again = QTimer(self, interval=AGAIN)
        self.again.timeout.connect(self.repeat)
        self.soon = QTimer(self, singleShot=True)      # fuer Programme, die nicht melden, wann sie fertig sind
        self.soon.timeout.connect(self.open)

    def start(self, name, soon=0):
        """Die App startet; soon = nach so vielen ms gilt sie als offen."""
        self.name, self.opened = name, False
        self.send(app=name, state="start", label=tr("startet"))
        self.again.start()
        self.soon.start(soon) if soon else self.soon.stop()

    def open(self):
        if self.name and not self.opened:
            self.opened = True
            self.repeat()

    def repeat(self):
        if self.opened:
            self.send(app=self.name, state="open")

    def end(self):
        """App zu: Die Matrix gibt ein laufendes Spiel frei und zeigt die Uhr."""
        if self.name:
            self.name, self.opened = "", False
            self.again.stop()
            self.soon.stop()
            self.send(state="end")

    def send(self, **message):
        if not self.cfg.matrix_on or not self.cfg.matrix:
            return
        with self.lock:
            self.todo.append((self.cfg.matrix, message))
            if self.working:
                return
            self.working = True
        # kein daemon: Beim Beenden von DartDeck soll das Ende noch ankommen
        threading.Thread(target=self.work).start()

    def work(self):
        """Der Reihe nach, damit ein Ende nicht vor dem Start ankommt."""
        while True:
            with self.lock:
                if not self.todo:
                    self.working = False
                    return
                host, message = self.todo.pop(0)
            try:
                with matrix.direct.open(urllib.request.Request(f"http://{host}/api/app", json.dumps(message).encode(),
                                                               {"Content-Type": "application/json"}), timeout=3):
                    pass
            except teile.ERRORS:
                pass                       # Matrix aus oder zu alt
