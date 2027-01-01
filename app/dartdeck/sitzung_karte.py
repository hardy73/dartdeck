"""Karte „DartDeck als Desktop“ in den Einstellungen."""
import shutil

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import core, sitzung, ui
from .sprache import tr


class Karte(QWidget):
    def __init__(self, view):
        super().__init__()
        self.win = view.win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.row = ui.SwitchRow(tr("Nur DartDeck zeigen"), tr("Der Rechner startet direkt in DartDeck, immer im Vollbild. Leiste, "
                                "Dock und Schreibtisch von GNOME sind nicht zu sehen."), self.switch)
        self.row.layout().setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.row)
        if sitzung.ACTIVE:
            lay.addWidget(ui.label(tr("Für die Verwaltung. Schließe das Terminal, um zu DartDeck zurückzukehren."), "muted", wrap=True))
            lay.addWidget(ui.button(tr("Terminal öffnen"), self.terminal))
        self.refresh()

    def refresh(self):
        self.row.set(sitzung.ACTIVE)

    def switch(self, on):
        self.refresh()
        if not ui.ask(self.win, tr("DartDeck als Desktop"),
                      tr("Jetzt zu „Nur DartDeck“ wechseln?") if on else tr("Jetzt zum normalen Schreibtisch wechseln?"),
                      tr("Alle Programme werden geschlossen, und der Rechner meldet sich neu an. Ohne automatische Anmeldung "
                         "brauchst du dafür dein Passwort. Zurück kommst du mit demselben Schalter."), tr("Wechseln")):
            return
        try:
            sitzung.choose(on)
        except core.AppError as e:
            return ui.tell(self.win, tr("DartDeck als Desktop"), str(e), True)
        self.win.leave_for("desktop")

    def terminal(self):
        for command in (["ptyxis", "--new-window"], ["gnome-terminal"], ["kgx"]):
            if shutil.which(command[0]) and QProcess.startDetached(command[0], command[1:])[0]:
                return
        ui.tell(self.win, tr("DartDeck als Desktop"), tr("Hier ist kein Terminal installiert."), True)
