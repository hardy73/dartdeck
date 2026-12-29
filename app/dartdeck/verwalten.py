"""Ansicht „Verwalten“: je App eine Karte mit Herkunft, Bildformat, Installieren, Wechseln, Entfernen."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QBoxLayout, QButtonGroup, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from . import ui

PAD = 18                                   # Innenrand einer Karte
FORMATS = {"landscape": "Querformat", "portrait": "Hochformat"}
JOINED = """
QPushButton { border: 2px solid #263140; border-radius: 0; padding: 0 16px; }
QPushButton:checked, QPushButton:focus { border-color: #4cc38a; }
QPushButton:disabled { border-color: #1f2731; }
QPushButton#first { border-top-left-radius: 12px; border-bottom-left-radius: 12px; }
QPushButton#last { border-top-right-radius: 12px; border-bottom-right-radius: 12px; }
QPushButton:checked:disabled { background: #24382f; color: #8fa399; border-color: #3a5a4b; }
"""


class Verwalten(ui.View):
    title, icon = "Verwalten", "apps"

    def __init__(self, win):
        super().__init__(win, "Apps verwalten")
        self.locked, self.key, self.cards, self.rows = False, None, [], []
        self.store = ui.button("Play Store einrichten", lambda: self.win.waydroid())
        self.top.addWidget(self.store)
        self.hint = ui.label("Erst die laufende App schließen, dann kannst du hier etwas ändern.", "muted", wrap=True)
        self.hint.hide()
        self.box.addWidget(self.hint)
        body = QWidget()
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(14)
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
        while self.list.count():
            if w := self.list.takeAt(0).widget():
                w.hide()
                w.deleteLater()
        self.rows = []
        self.cards = [self.card(a) for a in cfg.apps] or [self.empty()]
        for c in self.cards:
            c.setEnabled(not self.locked)
            self.list.addWidget(c)
        self.list.addStretch(1)                # 1: sonst wachsen in hohen Fenstern die Karten mit
        self.fit()
        QTimer.singleShot(0, self, lambda: bar.setValue(pos))      # erst dann steht die neue Hoehe fest

    def set_state(self, state):
        if state.busy == self.locked:
            return
        self.locked = state.busy
        self.hint.setVisible(self.locked)
        self.store.setEnabled(not self.locked)
        for c in self.cards:
            c.setEnabled(not self.locked)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def fit(self):
        """Knopfreihen umbrechen, wenn die Breite nicht reicht."""
        m = self.box.contentsMargins()
        room = self.width() - m.left() - m.right() - self.area.verticalScrollBar().sizeHint().width() - 2 * PAD
        for row, width, formats, least in self.rows:
            formats.name.setVisible(least <= room)
            row.setDirection(QBoxLayout.LeftToRight if width <= room else QBoxLayout.TopToBottom)

    def empty(self):
        f = ui.card()
        box = QVBoxLayout(f)
        box.setContentsMargins(28, 28, 28, 28)
        box.setSpacing(18)
        box.addWidget(ui.label("Noch keine Apps", "heading"))
        box.addWidget(ui.label("Hol dir zuerst eine Dart-App, dann kannst du sie hier verwalten.", "muted", wrap=True))
        box.addWidget(ui.button("Neue Apps holen", lambda: self.win.go("neu"), "primary"), 0, Qt.AlignLeft)
        return f

    def card(self, app):
        cfg, f = self.cfg, ui.card()
        box = QVBoxLayout(f)
        box.setContentsMargins(PAD, PAD, PAD, PAD)
        box.setSpacing(20)
        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(ui.app_picture(app, 72), 0, Qt.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(4)
        text.addStretch()
        # Umbruch auch nach Punkten: fehlt der Name, steht dort der lange Paketname
        text.addWidget(ui.label(cfg.label(app).replace(".", ".\u200b"), "heading", wrap=True))
        info = " · ".join(x for x in (app.version, cfg.origin(app)) if x) if app.installed else "Nicht installiert"
        text.addWidget(ui.label(info, "muted", wrap=True))
        text.addStretch()
        head.addLayout(text, 1)
        head.addSpacing(12)
        # Entfernen steht allein oben rechts, weg von den uebrigen Knoepfen
        head.addWidget(ui.button("Entfernen", lambda: self.win.remove(app), "danger"), 0, Qt.AlignTop)
        box.addLayout(head)
        row = QBoxLayout(QBoxLayout.LeftToRight)
        row.setSpacing(16)
        formats = self.formats(app)
        row.addWidget(formats, 0, Qt.AlignLeft)
        width = formats.sizeHint().width()
        action = None
        if not app.installed:
            action = ui.button("Installieren", lambda: self.win.install(app), "primary")
        elif cfg.can_switch(app):
            action = ui.button("Zum Play Store wechseln", lambda: self.win.switch(app))
        if action:
            row.addWidget(action, 0, Qt.AlignLeft)
            width += row.spacing() + action.sizeHint().width()
        row.addStretch()
        box.addLayout(row)
        self.rows.append((row, width, formats, formats.sizeHint().width()))
        return f

    def formats(self, app):
        """Drei zusammenhaengende Knoepfe, genau einer ist gedrueckt."""
        w = QWidget()
        w.setStyleSheet(JOINED)
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        w.name = ui.label("Bildformat", "muted")
        w.name.setContentsMargins(0, 0, 12, 0)
        row.addWidget(w.name)
        group = QButtonGroup(w)
        auto = f"Auto ({FORMATS.get(app.detected, FORMATS['landscape'])})"
        for value, text, name in (("auto", auto, "first"), ("landscape", FORMATS["landscape"], ""),
                                  ("portrait", FORMATS["portrait"], "last")):
            b = QPushButton(text)
            b.setObjectName(name)
            b.setAccessibleName(f"Bildformat {text}")
            b.setAutoDefault(False)
            b.setCheckable(True)
            b.setChecked(value == app.orientation)
            b.clicked.connect(lambda _=False, v=value: self.set_format(app, v))
            group.addButton(b)
            row.addWidget(b)
        return w

    def set_format(self, app, value):
        if app.orientation != value:
            app.orientation = value
            self.cfg.save()
