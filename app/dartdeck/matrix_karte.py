"""Karte „Dartroom Matrix“ in den Einstellungen: benutzen oder nicht, und ihre Adresse."""
import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from . import matrix, ui
from .sprache import tr


class Karte(QWidget):
    found = Signal(str, bool)              # Adresse oder "", war es eine Eingabe des Benutzers?

    def __init__(self, win, cfg):
        super().__init__()
        self.win, self.cfg, self.busy = win, cfg, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(ui.label(matrix.NAME, "heading"))
        self.row = ui.SwitchRow(tr("Dartroom Matrix benutzen"), tr("LED-Anzeige am Board für Punkte und Animationen. Eingeschaltet "
                                "bekommt sie eine eigene Seite in der Leiste."), self.switch)
        self.row.layout().setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.row)
        self.more = QWidget()
        more = QVBoxLayout(self.more)
        more.setContentsMargins(0, 0, 0, 0)
        more.setSpacing(12)
        more.addWidget(ui.label(tr("Adresse im Netz")))
        line = QHBoxLayout()
        line.setSpacing(12)
        self.edit = QLineEdit(maxLength=120)
        self.edit.setInputMethodHints(Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase)
        self.edit.setPlaceholderText(matrix.USUAL)
        self.edit.setAccessibleName(tr("Adresse der Matrix"))
        self.edit.setMinimumHeight(48)
        self.edit.returnPressed.connect(self.save)
        self.b_save = ui.button(tr("Speichern"), self.save)
        line.addWidget(self.edit, 1)
        line.addWidget(self.b_save)
        more.addLayout(line)
        self.b_find = ui.button(tr("Im Netz suchen"), lambda: self.look("", False))
        self.b_open = ui.button(tr("Dartroom Matrix öffnen"), lambda: self.win.go("matrix"), "primary")
        more.addWidget(self.b_find)
        more.addWidget(self.b_open)
        lay.addWidget(self.more)
        self.state = ui.label("", wrap=True)
        lay.addWidget(self.state)
        self.ext = ui.label("", "muted", wrap=True)
        lay.addWidget(self.ext)
        self.bridge = ui.label("", "muted", wrap=True)
        lay.addWidget(self.bridge)
        self.found.connect(self.on_found)
        self.refresh()

    def refresh(self):
        on = self.cfg.matrix_on
        self.row.set(on, not self.busy)
        self.more.setVisible(on)
        if not self.edit.hasFocus():
            self.edit.setText(self.cfg.matrix)
        for b in (self.b_save, self.b_find, self.b_open):
            b.setEnabled(not self.busy)
        self.state.setVisible(bool(self.state.text()))
        keeper = getattr(self.win, "pflege", None)     # entsteht erst nach den Ansichten
        self.ext.setText(keeper.text if keeper else "")
        self.ext.setVisible(on and bool(self.ext.text()))
        link = getattr(self.win, "bruecke", None)
        self.bridge.setText(link.text if link else "")
        self.bridge.setVisible(on and bool(self.bridge.text()))

    def tell(self, text):
        self.state.setText(text)
        self.refresh()

    def switch(self, on):
        self.win.set_matrix(on)
        self.tell("")
        if on:
            self.look(self.cfg.matrix, False)

    def save(self):
        host = matrix.clean(self.edit.text())
        self.setFocus()                    # die Bildschirmtastatur geht zu
        if not host:
            return self.tell("⚠  " + tr("Das ist keine gültige Adresse. Beispiel: {name}", name=matrix.USUAL))
        self.look(host, True)

    def look(self, host, typed):
        if self.busy:
            return
        self.busy = True
        self.setFocus()                    # sonst springt er vom gesperrten Knopf ins Textfeld, und die Tastatur geht auf
        self.tell(tr("Die Matrix wird gesucht …"))

        def run():
            try:
                self.found.emit((host if matrix.answers(host) else "") if typed else matrix.find(host), typed)
            except RuntimeError:           # Fenster inzwischen zu
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_found(self, host, typed):
        self.busy = False
        if not host and typed:
            return self.tell("⚠  " + tr("Unter dieser Adresse antwortet keine Matrix. Es bleibt bei der bisherigen."))
        if not host:
            return self.tell("⚠  " + tr("Keine Matrix gefunden. Ist sie eingeschaltet und im selben Netz? Sonst trage ihre "
                                        "Adresse ein."))
        if host != self.cfg.matrix:
            self.win.set_matrix(self.cfg.matrix_on, host)
        self.edit.setText(host)
        self.tell("✓  " + tr("Die Matrix antwortet."))
