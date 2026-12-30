"""Fenster „Unbenutzte Apps“: je App waehlen, ob sie entfernt wird oder bleibt."""
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

from . import ui
from .sprache import tr

NAMES = {
    "gnome-contacts": tr("Kontakte"), "gnome-weather": tr("Wetter"), "gnome-clocks": tr("Uhren"),
    "mediawriter": "Fedora Media Writer", "gnome-maps": tr("Karten"), "simple-scan": tr("Dokumentenscanner"),
    "gnome-boxes": tr("Boxen (virtuelle Maschinen)"), "libreoffice-core": "LibreOffice", "showtime": tr("Videoplayer"),
    "snapshot": tr("Kamera"), "gnome-characters": tr("Zeichen"), "gnome-tour": tr("Einführung in GNOME"),
    "yelp": tr("Hilfe zu GNOME"), "gnome-font-viewer": tr("Schriften"), "papers": tr("Dokumentenbetrachter (PDF)"),
    "gnome-connections": tr("Verbindungen (Fernzugriff)"), "malcontent-control": tr("Kindersicherung"), "firefox": "Firefox",
    "gnome-text-editor": tr("Texteditor"), "gnome-calculator": tr("Taschenrechner"), "gnome-calendar": tr("Kalender"),
    "loupe": tr("Bildbetrachter"), "decibels": tr("Audioplayer")}


class Row(ui.SwitchRow):
    def set(self, on, enabled=True):
        super().set(on, enabled)
        self.b.setText(tr("Entfernen") if on else tr("Behalten"))


class Aufraeumen(QDialog):
    def __init__(self, parent, packages):
        super().__init__(parent)
        self.setWindowTitle(tr("Unbenutzte Apps"))
        width, height = ui.room(self)
        self.setMinimumSize(440, 340)
        self.resize(min(760, width), min(860, height))
        self.chosen = set(packages)
        box = QVBoxLayout(self)
        box.setContentsMargins(28, 24, 28, 20)
        box.setSpacing(14)
        box.addWidget(ui.label(tr("Welche Apps sollen weg?"), "title", wrap=True))
        box.addWidget(ui.label(tr("Grün markierte Apps werden entfernt. Tippe auf den Knopf, wenn du eine behalten willst. Deine "
                               "Dateien bleiben."), "muted", wrap=True))
        body = QWidget()
        rows = QVBoxLayout(body)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(8)
        for name in sorted(packages, key=lambda p: NAMES[p].lower()):
            row = Row(NAMES[name], "", lambda on, n=name: self.pick(n, on))
            row.text.hide()
            row.b.setFixedWidth(150)
            row.set(True)
            rows.addWidget(row)
        rows.addStretch()
        box.addWidget(ui.scroll_area(body), 1)
        last = QHBoxLayout()
        last.setSpacing(16)
        last.addStretch()
        last.addWidget(ui.button(tr("Abbrechen"), self.reject))
        self.b_go = ui.button("", self.accept, "danger")
        last.addWidget(self.b_go)
        box.addLayout(last)
        self.pick("", False)

    def pick(self, name, on):
        (self.chosen.add if on else self.chosen.discard)(name)
        self.b_go.setText(tr("{count} Apps entfernen", count=len(self.chosen)) if len(self.chosen) != 1 else tr("1 App entfernen"))
        self.b_go.setEnabled(bool(self.chosen))
