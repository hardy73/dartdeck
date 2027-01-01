"""Karte „darts-hub“ auf der Seite „Autodarts“: installieren, öffnen, mit DartDeck starten, entfernen."""
import threading

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import darts_hub, ui
from .core import AppError
from .sprache import tr


class Karte(QWidget):
    step = Signal(str)
    ended = Signal(str)                    # "" oder Fehlertext

    def __init__(self, win, cfg):
        super().__init__()
        self.win, self.cfg, self.doing = win, cfg, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(ui.label("darts-hub", "heading"))
        lay.addWidget(ui.label(
            tr("Steuert LED-Streifen (WLED) und Pixel-Anzeigen zu deinen Würfen und kann Punkte ansagen. Es ist ein eigenes "
               "Programm von einem anderen Entwickler, auf Englisch, und wird in seinem eigenen Fenster eingerichtet."),
            "muted", wrap=True))
        self.state = ui.label("", wrap=True)
        lay.addWidget(self.state)
        self.b_get = ui.button(tr("Installieren"), self.install)
        self.b_open = ui.button(tr("darts-hub öffnen"), self.open)
        lay.addWidget(self.b_get)
        lay.addWidget(self.b_open)
        self.auto = ui.SwitchRow(tr("Mit DartDeck starten"), tr("darts-hub startet dann im Hintergrund, samt den Programmen, die "
                                 "du dort ausgewählt hast."), self.set_auto)
        self.auto.layout().setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.auto)
        last = QHBoxLayout()
        last.setSpacing(12)
        self.b_stop = ui.button(tr("Beenden"), self.stop)
        self.b_remove = ui.button(tr("Entfernen"), self.remove, "danger")
        last.addWidget(self.b_stop)
        last.addWidget(self.b_remove)
        lay.addLayout(last)
        self.step.connect(self.state.setText)
        self.ended.connect(self.on_ended)
        self.clock = QTimer(self, interval=2000)
        self.clock.timeout.connect(self.refresh)
        self.refresh()

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()
        self.clock.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.clock.stop()

    def refresh(self):
        have = darts_hub.installed()
        on = have and darts_hub.running()
        if not self.doing:
            self.state.setText("●  " + (tr("Läuft") if on else tr("Läuft nicht") if have else tr("Nicht installiert")))
            self.state.setStyleSheet(f"color: {ui.GREEN if on else ui.MUTED}")
        self.b_get.setVisible(not have)
        for b in (self.b_open, self.auto, self.b_stop, self.b_remove):
            b.setVisible(have)
        self.auto.set(self.cfg.darts_hub, not self.doing)
        for b in (self.b_get, self.b_open, self.b_remove):
            b.setEnabled(not self.doing)
        self.b_stop.setEnabled(on and not self.doing)

    def work(self, action, text=""):
        """Im Hintergrund erledigen, solange sind die Knoepfe gesperrt."""
        self.doing = True
        self.setFocus()                    # sonst wandert der Fokus vom gesperrten Knopf weg und die Seite springt
        self.refresh()
        self.state.setStyleSheet(f"color: {ui.AMBER}")
        self.state.setText(text)

        def run():
            try:
                action()
                problem = ""
            except AppError as e:
                problem = str(e)
            except Exception as e:  # noqa: BLE001
                problem = tr("Unerwarteter Fehler: {name}: {e}", name=type(e).__name__, e=e)
            self.emit(self.ended, problem)
        threading.Thread(target=run, daemon=False).start()

    def emit(self, signal, text):
        try:
            signal.emit(text)
        except RuntimeError:               # Fenster inzwischen geschlossen
            pass

    def on_ended(self, problem):
        self.doing = False
        self.refresh()
        if problem:
            ui.tell(self.win, "darts-hub", problem, True)

    def install(self):
        if ui.ask(self.win, "darts-hub", tr("darts-hub jetzt installieren?"),
                  tr("DartDeck lädt es unverändert vom Entwickler lbormann bei GitHub, etwa 50 MB. Es gehört nicht zu DartDeck und "
                     "nicht zu Autodarts. darts-hub lädt später selbst weitere Programme nach und hält sich selbst aktuell. "
                     "Für die Ansagen meldest du es in seinem Fenster bei Autodarts an."), tr("Installieren")):
            self.work(lambda: darts_hub.install(lambda text: self.emit(self.step, text)), tr("darts-hub wird geladen …"))

    def open(self):
        self.work(darts_hub.open_window, tr("darts-hub wird geöffnet …"))

    def set_auto(self, on):
        self.cfg.darts_hub = on
        self.cfg.save()

    def stop(self):
        self.work(darts_hub.stop, tr("darts-hub wird beendet …"))

    def remove(self):
        if ui.ask(self.win, "darts-hub", tr("darts-hub entfernen?"),
                  tr("Auch seine Einstellungen und die Programme, die es geladen hat, werden gelöscht."), tr("Entfernen"), danger=True):
            self.set_auto(False)
            self.work(darts_hub.remove, tr("darts-hub wird entfernt …"))
