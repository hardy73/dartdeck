"""Gemeinsame Bedienelemente: Stil, Knoepfe fuer Touchscreens, Symbole, Grundlage der Ansichten."""
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QScroller, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from . import core, waydroid

TOUCH = 64                                 # Mindesthoehe von allem, was man antippt
TIGHT = 620                                # Ansichten unter dieser Breite: schmalere Raender und Knoepfe
GREEN, RED, AMBER, MUTED = "#4cc38a", "#e5695e", "#e0a030", "#9aa7b5"

STYLE = """
* { font-size: 17px; }
QWidget#root, QDialog { background: #11151b; }
QWidget#nav { background: #0b0e13; }
QLabel { color: #e8edf3; background: transparent; }
QLabel#brand { font-size: 22px; font-weight: 700; color: #4cc38a; padding: 4px 0 10px 0; }
QLabel#title { font-size: 30px; font-weight: 600; }
QLabel#heading { font-size: 20px; font-weight: 600; }
QLabel#muted { color: #9aa7b5; }
QLabel#initial { background: #263140; border-radius: 16px; font-size: 32px; font-weight: 600; }
QFrame#card { background: #1a2029; border-radius: 16px; }
QLineEdit, QComboBox { background: #0b0e13; color: #e8edf3; border: 1px solid #364252;
  border-radius: 12px; padding: 0 16px; min-height: 62px; selection-background-color: #2f8f63; }
QLineEdit:focus, QComboBox:focus { border: 2px solid #4cc38a; }
QComboBox::drop-down { border: none; width: 44px; }
QComboBox::down-arrow { image: url("@CHEVRON@"); width: 20px; height: 20px; }
QComboBox QAbstractItemView { background: #1a2029; color: #e8edf3; selection-background-color: #2f8f63; }
QComboBox QAbstractItemView::item { min-height: 56px; }
QPushButton { background: #263140; color: #e8edf3; border: 2px solid transparent; border-radius: 12px;
  padding: 0 22px; min-height: 60px; }
QPushButton:hover { background: #2d3a4b; }
QPushButton:pressed { background: #3a4a5f; }
QPushButton:focus { border: 2px solid #4cc38a; }
QPushButton:checked { background: #1d4634; border: 2px solid #4cc38a; }
QPushButton#primary { background: #4cc38a; color: #06140d; font-weight: 600; }
QPushButton#primary:pressed { background: #37a472; }
QPushButton#danger { background: #4a2327; color: #ffc9c4; }
QPushButton#danger:pressed { background: #6b2f35; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#danger:disabled { background: #1f2731; color: #66727f; }
QToolButton#nav { background: transparent; color: #9aa7b5; border: none; border-radius: 16px; font-size: 16px;
  padding: 10px 4px; }
QToolButton#nav:pressed { background: #1a2029; }
QToolButton#nav:focus { border: 2px solid #364252; }
QToolButton#nav:checked { background: #1d4634; color: #e8edf3; font-weight: 600; }
QProgressBar { background: #263140; border: none; border-radius: 5px; min-height: 10px; max-height: 10px; }
QProgressBar::chunk { background: #4cc38a; border-radius: 5px; }
QScrollBar:vertical { background: transparent; width: 16px; margin: 0 0 0 8px; }
QScrollBar::handle:vertical { background: #364252; border-radius: 4px; min-height: 60px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
"""


def stylesheet():
    return STYLE.replace("@CHEVRON@", str(Path(__file__).with_name("chevron.png")))


# ---------------------------------------------------------------- Zustand
@dataclass
class State:
    """Was die Ansichten anzeigen. board: ok | off | old | bad | missing."""
    problem: str = ""                      # Waydroid fehlt oder ist kaputt
    android: bool = False                  # Android laeuft
    board: str = "missing"
    busy: bool = False                     # eine App laeuft oder startet: nichts anderes anbieten
    ending: bool = False

    BOARD = {"ok": "Board bereit", "off": "Bluetooth aus", "old": "DartBridge braucht ein Update",
             "bad": "DartBridge nicht bereit", "missing": "DartBridge läuft nicht"}

    @classmethod
    def read(cls, cfg, android):
        """Laeuft im Hintergrund."""
        if cfg.bt_mode == "off":
            board = "off"
        elif (db := core.dartbridge(cfg)) is None:
            board = "missing"
        elif db.get("old") or not db.get("waydroid"):
            board = "old"
        else:
            board = "ok" if db["ok"] else "bad"
        return cls(waydroid.problem() or "", android.running(), board)

    @property
    def board_text(self):
        return self.BOARD[self.board]

    @property
    def board_color(self):
        return {"ok": GREEN, "off": MUTED}.get(self.board, AMBER)

    @property
    def android_text(self):
        return self.problem or ("Android läuft" if self.android else "Android startet mit der ersten App")


# ---------------------------------------------------------------- Elemente
def button(text, slot, name=""):
    """name: "" | primary | danger. slot wird ohne Argument gerufen."""
    b = QPushButton(text)
    b.setObjectName(name)
    b.setAutoDefault(False)
    b.clicked.connect(lambda _=False: slot())
    return b


def label(text="", name="", wrap=False):
    """name: "" | title | heading | muted. Immer reiner Text."""
    lab = QLabel(text)
    lab.setObjectName(name)
    lab.setTextFormat(Qt.PlainText)
    lab.setWordWrap(wrap)
    return lab


def combo(items, value):
    """items [(Text, Wert)]"""
    c = QComboBox()
    for text, data in items:
        c.addItem(text, data)
    c.setCurrentIndex(max(0, c.findData(value)))
    c.wheelEvent = lambda e: e.ignore()    # beim Blaettern nichts verstellen
    return c


def card():
    f = QFrame()
    f.setObjectName("card")
    return f


class SwitchRow(QFrame):
    """Zeile mit Text links und Schalter „An/Aus“ rechts. changed(bool) nur, wenn der Benutzer umschaltet."""

    def __init__(self, title, text, changed):
        super().__init__()
        self.setObjectName("card")
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 10, 12, 10)
        row.setSpacing(16)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(label(title, wrap=True))
        self.text = label(text, "muted", wrap=True)
        words.addWidget(self.text)
        row.addLayout(words, 1)
        self.b = button("Aus", lambda: (self.set(self.b.isChecked()), changed(self.b.isChecked())))
        self.b.setCheckable(True)
        self.b.setFixedWidth(110)
        self.b.setAccessibleName(title)
        row.addWidget(self.b)

    def set(self, on, enabled=True):
        self.b.setChecked(on)
        self.b.setText("An" if on else "Aus")
        self.b.setEnabled(enabled)


def scroll_area(widget):
    """Liste, die sich mit dem Finger (oder gedrueckter Maustaste) schieben laesst."""
    area = QScrollArea(widgetResizable=True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setWidget(widget)
    QScroller.grabGesture(area.viewport(), QScroller.LeftMouseButtonGesture)
    return area


def app_picture(app, size):
    """App-Symbol als QLabel; ohne Bild der Anfangsbuchstabe."""
    pix = QPixmap(app.icon) if app.icon else QPixmap()
    pic = label(app.name[:1].upper(), "initial" if pix.isNull() else "")
    pic.setFixedSize(size, size)
    pic.setAlignment(Qt.AlignCenter)
    if not pix.isNull():
        out = QPixmap(size, size)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, size, size), size * .2, size * .2)
        p.setClipPath(path)
        p.drawPixmap(QRectF(0, 0, size, size), pix, QRectF(pix.rect()))
        p.end()
        pic.setPixmap(out)
    return pic


def symbol(name, size=40):
    """Gezeichnetes Symbol fuer die Leiste: play | apps | plus | gear."""
    icon = QIcon()
    for color, state in ((MUTED, QIcon.Off), (GREEN, QIcon.On)):
        pix = QPixmap(size * 2, size * 2)
        pix.setDevicePixelRatio(2)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 40, size / 40)
        p.setPen(QPen(QColor(color), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if name == "play":                 # Dartscheibe
            for r in (16, 9):
                p.drawEllipse(QPointF(20, 20), r, r)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(20, 20), 2, 2)
        elif name == "apps":
            for x in (6, 23):
                for y in (6, 23):
                    p.drawRoundedRect(QRectF(x, y, 11, 11), 3, 3)
        elif name == "plus":
            p.drawRoundedRect(QRectF(5, 5, 30, 30), 8, 8)
            p.drawLine(20, 13, 20, 27)
            p.drawLine(13, 20, 27, 20)
        elif name == "gear":
            p.drawEllipse(QPointF(20, 20), 6, 6)
            p.drawEllipse(QPointF(20, 20), 12, 12)
            p.translate(20, 20)
            for _ in range(8):
                p.drawLine(0, -13, 0, -17)
                p.rotate(45)
        p.end()
        icon.addPixmap(pix, QIcon.Normal, state)
    return icon


class NavButton(QToolButton):
    def sizeHint(self):
        return self.maximumSize()


def nav_button(text, icon):
    b = NavButton()
    b.setObjectName("nav")
    b.setText(text)
    b.setIcon(symbol(icon))
    b.setIconSize(QSize(40, 40))
    b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
    b.setCheckable(True)
    b.setMinimumSize(100, 76)              # auf kleinen Bildschirmen enger
    b.setMaximumSize(136, 104)
    b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    return b


# ---------------------------------------------------------------- Rueckfragen
def room(dialog):
    """(Breite, Hoehe), die ein Fenster hoechstens haben darf: etwas Rand vom Hauptfenster, Titelzeile und GNOMEs Leiste."""
    size = (dialog.parentWidget() or dialog.screen()).size()
    return max(440, size.width() - 24), max(340, size.height() - 90)


class Message(QDialog):
    def __init__(self, parent, title, text, info, buttons):
        """buttons [(Text, Ergebnis, Name)]; der erste ist vorgewaehlt."""
        super().__init__(parent)
        self.setWindowTitle(title)
        width = min(660, room(self)[0])
        self.setFixedWidth(width)
        box = QVBoxLayout(self)
        box.setContentsMargins(32, 28, 32, 24)
        box.setSpacing(18)
        for lab in [label(text, "heading", wrap=True)] + ([label(info, "muted", wrap=True)] if info else []):
            box.addWidget(lab)
            lab.ensurePolished()           # erst mit der richtigen Schrift stimmt die Hoehe; sonst wird Text beschnitten
            lab.setMinimumHeight(lab.heightForWidth(width - 64))
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addStretch()
        for i, (caption, value, name) in enumerate(buttons):
            b = button(caption, lambda v=value: self.done(v), name)
            b.setMinimumWidth(150)
            row.addWidget(b)
            if not i:
                b.setFocus()
        box.addLayout(row)


def ask(parent, title, text, info="", yes="Ja", no="Abbrechen", danger=False):
    """Rueckfrage; „Abbrechen“ ist vorgewaehlt. Ergebnis True nur bei Zustimmung."""
    return Message(parent, title, text, info, [(no, 0, ""), (yes, 1, "danger" if danger else "primary")]).exec() == 1


def tell(parent, title, text, warning=False):
    """Meldung mit OK. Warnungen koennen laenger sein und stehen deshalb in normaler Schrift."""
    head, _, rest = text.partition("\n\n")
    Message(parent, title, ("⚠  " if warning else "") + head, rest, [("OK", 1, "primary")]).exec()


# ---------------------------------------------------------------- Ansichten
class View(QWidget):
    """Eine Seite des Hauptfensters. win = Hauptfenster (siehe „Aktionen“ in main.py)."""
    title, icon = "", ""                   # Text und Symbol in der Leiste

    def __init__(self, win, heading):
        super().__init__()
        self.win, self.cfg = win, win.cfg
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(28, 24, 28, 20)
        self.box.setSpacing(18)
        self.top = QHBoxLayout()           # Ueberschrift links, rechts Platz fuer Knoepfe
        self.top.setSpacing(12)
        self.top.addWidget(label(heading, "title"))
        self.top.addStretch()
        self.box.addLayout(self.top)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        tight = "QPushButton { padding: 0 8px; }" if self.width() < TIGHT else ""
        if tight != self.styleSheet():
            self.setStyleSheet(tight)
            side = 16 if tight else 28
            self.box.setContentsMargins(side, 24, side, 20)

    def refresh(self):
        """Apps oder Einstellungen haben sich geaendert."""

    def set_state(self, state):
        """Alle 3 s und bei jedem Start/Ende einer App: State."""

    def shown(self):
        """Der Benutzer hat diese Ansicht geoeffnet."""
