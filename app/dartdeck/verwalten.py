"""Ansicht „Apps verwalten“, Reiter „Installiert“: je App eine Karte mit Herkunft, Bildformat, Installieren, Wechseln, Entfernen."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from . import ui
from .sprache import tr

FORMATS = {"landscape": tr("Quer"), "portrait": tr("Hoch")}
JOINED = """
QPushButton { border: 2px solid #263140; border-radius: 0; padding: 0 10px; min-height: 48px; }
QPushButton:checked, QPushButton:focus { border-color: #4cc38a; }
QPushButton:disabled { border-color: #1f2731; }
QPushButton#first { border-top-left-radius: 12px; border-bottom-left-radius: 12px; }
QPushButton#last { border-top-right-radius: 12px; border-bottom-right-radius: 12px; }
QPushButton:checked:disabled { background: #24382f; color: #8fa399; border-color: #3a5a4b; }
"""


def tabs(view, key):
    """Reiter ueber „Apps verwalten“; beide sind eigene Ansichten. key = Reiter dieser Ansicht"""
    row = QHBoxLayout()
    row.setSpacing(12)
    for name, text in (("verwalten", tr("Installiert")), ("neu", tr("Neue Apps"))):
        b = ui.button(text, lambda n=name: view.win.go(n))
        b.setCheckable(True)
        b.setChecked(name == key)
        b.clicked.connect(lambda _=False, b=b, on=name == key: b.setChecked(on))     # gilt je Ansicht fest
        row.addWidget(b, 1)
    view.box.addLayout(row)


class Verwalten(ui.View):
    title, icon = tr("Apps verwalten"), "apps"

    def __init__(self, win):
        super().__init__(win, tr("Apps verwalten"))
        self.locked, self.key, self.cards = False, None, []
        self.store = ui.button(tr("Play Store einrichten"), lambda: self.win.waydroid())
        self.top.addWidget(self.store)
        tabs(self, "verwalten")
        self.hint = ui.label(tr("Erst die laufende App schließen, dann kannst du hier etwas ändern."), "muted", wrap=True)
        self.hint.hide()
        self.box.addWidget(self.hint)
        body = QWidget()
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.none = self.empty()
        self.grid = ui.Cards()
        self.list.addWidget(self.none)
        self.list.addWidget(self.grid)
        self.list.addStretch(1)                # 1: sonst wachsen in hohen Fenstern die Karten mit
        self.area = ui.scroll_area(body)
        self.box.addWidget(self.area, 1)

    def refresh(self):
        # id(app): nach einer Neuinstallation steht ein neues Objekt in der Liste. Das Bildformat fehlt hier mit
        # Absicht, es aendert sich nur ueber die Knoepfe selbst.
        cfg = self.cfg
        key = [(id(a), cfg.label(a), a.version, a.installed, cfg.origin(a), cfg.can_switch(a), a.detected, a.icon)
               for a in cfg.apps]
        if key == self.key:
            return
        self.key = key
        bar = self.area.verticalScrollBar()
        pos = bar.value()
        old, self.cards = self.cards, [self.card(a) for a in cfg.apps]
        for c in self.cards:
            c.setEnabled(not self.locked)
        self.grid.show_cards(self.cards)
        for c in old:
            c.hide()
            c.deleteLater()
        self.none.setVisible(not self.cards)
        QTimer.singleShot(0, self, lambda: bar.setValue(pos))      # erst dann steht die neue Hoehe fest

    def set_state(self, state):
        if state.busy == self.locked:
            return
        self.locked = state.busy
        self.hint.setVisible(self.locked)
        self.store.setEnabled(not self.locked)
        for c in self.cards:
            c.setEnabled(not self.locked)

    def empty(self):
        f = ui.card()
        box = QVBoxLayout(f)
        box.setContentsMargins(28, 28, 28, 28)
        box.setSpacing(18)
        box.addWidget(ui.label(tr("Noch keine Apps"), "heading"))
        box.addWidget(ui.label(tr("Hol dir zuerst eine Dart-App, dann kannst du sie hier verwalten."), "muted", wrap=True))
        box.addWidget(ui.button(tr("Neue Apps holen"), lambda: self.win.go("neu"), "primary"), 0, Qt.AlignLeft)
        return f

    def card(self, app):
        cfg = self.cfg
        info = " · ".join(x for x in (app.version, cfg.origin(app)) if x) if app.installed else tr("Nicht installiert")
        # Umbruch auch nach Punkten: fehlt der Name, steht dort der lange Paketname
        name = ui.label(cfg.label(app).replace(".", ".\u200b"), "heading", wrap=True)
        f, box, _ = ui.app_card(ui.app_picture(app, 88), name, [ui.label(info, "muted", wrap=True)])
        box.addWidget(ui.label(tr("Bildformat"), "muted"))
        box.addWidget(self.formats(app))
        row = QHBoxLayout()
        row.setSpacing(12)
        if not app.installed:
            row.addWidget(ui.button(tr("Installieren"), lambda: self.win.install(app), "primary"), 1)
        elif cfg.can_switch(app):
            row.addWidget(ui.button(tr("Zum Play Store"), lambda: self.win.switch(app)), 1)
        else:
            row.addStretch(1)
        row.addWidget(ui.button(tr("Entfernen"), lambda: self.win.remove(app), "remove"))
        box.addLayout(row)
        return f

    def formats(self, app):
        """Drei zusammenhaengende Knoepfe, genau einer ist gedrueckt."""
        w = QWidget()
        w.setStyleSheet(JOINED)
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        group = QButtonGroup(w)
        auto = f"Auto ({FORMATS.get(app.detected, FORMATS['landscape'])})"
        for value, text, name in (("auto", auto, "first"), ("landscape", FORMATS["landscape"], ""),
                                  ("portrait", FORMATS["portrait"], "last")):
            b = QPushButton(text)
            b.setObjectName(name)
            b.setAccessibleName(tr("Bildformat {text}", text=text))
            b.setAutoDefault(False)
            b.setCheckable(True)
            b.setChecked(value == app.orientation)
            b.clicked.connect(lambda _=False, v=value: self.set_format(app, v))
            group.addButton(b)
            row.addWidget(b, 1)
        return w

    def set_format(self, app, value):
        if app.orientation != value:
            app.orientation = value
            self.cfg.save()
