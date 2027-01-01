"""Leiste unten auf jeder Seite: DartBridge, Autodarts, Android und in der DartDeck-Sitzung Lautstaerke, Netz und Uhr."""
from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from . import sitzung, ui
from .anzeige_leiste import Anzeige
from .sprache import tr


class Leiste(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.look = win, None
        around = self.around = QHBoxLayout(self)
        self.card = ui.card()
        around.addWidget(self.card)
        row = self.row = QHBoxLayout(self.card)
        row.setSpacing(8)
        self.parts = {}                        # Seite: (Knopf, langer Text, kurzer Text, alles gut)
        self.chips = {}
        for key in ("dartbridge", "autodarts"):
            b = self.chips[key] = QPushButton()
            b.setObjectName("tray")
            b.setFocusPolicy(Qt.TabFocus)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, k=key: self.open(k))
            row.addWidget(b)
        self.text = ui.label("", "muted")      # Android oder "App läuft"
        self.trouble = ui.label("", wrap=True)
        self.trouble.setStyleSheet("color: #ffc9c4; font-size: 18px; font-weight: 600;")
        row.addSpacing(4)
        row.addWidget(self.text)
        row.addWidget(self.trouble, 1)
        row.addStretch()
        self.tray = Anzeige(win) if sitzung.ACTIVE else None
        if self.tray:
            row.addWidget(self.tray)
            self.tray.installEventFilter(self)     # Knoepfe darin kommen und gehen
        self.set_state(win.state)

    def open(self, key):
        if not self.win.guarded:               # Kneipenmodus: nur ansehen
            self.win.go(key)

    def set_state(self, s):
        if s.problem:
            look = (), "", f"⚠  {s.problem}"
        elif s.busy:
            look = (), tr("App wird beendet …") if s.ending else tr("App läuft"), ""
        else:
            parts = [("dartbridge", s.board_text, "DartBridge", s.board_color)]
            if s.autodarts and not self.win.cfg.autodarts_off:
                parts.append(("autodarts", *s.autodarts_look))
            look = tuple(parts), s.android_text, ""
        if look == self.look:
            return
        self.look = look
        parts, text, trouble = look
        for key, b in self.chips.items():
            part = next((p for p in parts if p[0] == key), None)
            b.setVisible(bool(part))
            if part:
                b.setStyleSheet(f"color: {part[3]};")
                b.setAccessibleName(part[1])
        self.text.setText(text)
        self.trouble.setText(trouble)
        self.trouble.setVisible(bool(trouble))
        self.card.setStyleSheet(f"QFrame#card {{ background: #4a2327; border: 2px solid {ui.RED}; }}" if trouble else "")
        self.fit()

    def fit(self):
        """Reicht die Breite nicht, faellt zuerst Android weg, dann der Text zu allem, was in Ordnung ist, dann jeder."""
        if not self.look:
            return
        low = self.window().height() < 700
        side = 16 if self.width() < ui.TIGHT else 28
        self.around.setContentsMargins(side, 6 if low else 14, side, 8 if low else 20)
        self.row.setContentsMargins(10, 2 if low else 6, 12, 2 if low else 6)
        if self.tray:
            self.tray.narrow(self.width() < 540)
        self.row.setSpacing(2 if self.width() < 540 else 8)
        parts, text, _ = self.look
        room = self.width() - 2 * side - 22 - 4 * self.row.spacing() - (self.tray.sizeHint().width() if self.tray else 0)

        def wide(words):
            for (key, *_rest), word in zip(parts, words, strict=True):
                self.chips[key].setText("●  " + word)
                self.chips[key].ensurePolished()
            return sum(self.chips[key].sizeHint().width() + self.row.spacing() for key, *_rest in parts)
        long = [p[1] for p in parts]
        used = wide(long)
        self.text.setVisible(bool(text) and (not parts or used + self.text.sizeHint().width() <= room))
        if used > room and wide([p[2] if p[3] == ui.GREEN else p[1] for p in parts]) > room:
            wide([p[2] for p in parts])

    def minimumSizeHint(self):
        return QSize(200, super().minimumSizeHint().height())     # sonst liesse sich das Fenster nicht schmaler ziehen

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def eventFilter(self, _thing, e):
        if e.type() == QEvent.LayoutRequest:
            self.fit()
        return False
