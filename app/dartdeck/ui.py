"""Gemeinsame Bedienelemente: Stil, Knoepfe fuer Touchscreens, Symbole, Grundlage der Ansichten."""
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QBoxLayout, QButtonGroup, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QListView, QPushButton, QScrollArea, QScroller, QSizePolicy, QSlider, QToolButton,
                               QVBoxLayout, QWidget)

from . import autodarts, core, waydroid, webcam
from .sprache import tr

TOUCH = 64                                 # Mindesthoehe von allem, was man antippt
TIGHT = 620                                # Ansichten unter dieser Breite: schmalere Raender und Knoepfe
BACK = "#0c0f14"                           # Hintergrund, zugleich der Rand von board.jpg
GREEN, RED, AMBER, MUTED = "#4cc38a", "#e5695e", "#e0a030", "#9aa7b5"

STYLE = """
* { font-size: 17px; }
QDialog { background: #11151b; }
QWidget#root { background: #0c0f14; }
QWidget#nav { background: rgba(8, 10, 14, 225); }
QLabel { color: #e8edf3; background: transparent; }
QLabel#brand { font-size: 22px; font-weight: 700; color: #4cc38a; padding: 0 0 10px 0; }
QLabel#title { font-size: 30px; font-weight: 600; }
QLabel#heading { font-size: 20px; font-weight: 600; }
QLabel#muted { color: #9aa7b5; }
QLabel#small { color: #9aa7b5; font-size: 14px; }
QLabel#initial { background: #263140; border-radius: 16px; font-size: 32px; font-weight: 600; }
QFrame#card { background: rgba(26, 32, 41, 236); border-radius: 16px; }
QLineEdit, QComboBox { background: #0b0e13; color: #e8edf3; border: 1px solid #364252;
  border-radius: 12px; padding: 0 16px; min-height: 62px; selection-background-color: #2f8f63; }
QLineEdit:focus, QComboBox:focus { border: 2px solid #4cc38a; }
QComboBox::drop-down { border: none; width: 44px; }
QComboBox::down-arrow { image: url("@CHEVRON@"); width: 20px; height: 20px; }
QComboBox QAbstractItemView { background: #1a2029; color: #e8edf3; selection-background-color: #2f8f63; }
QComboBox QAbstractItemView::item { min-height: 46px; padding: 0 12px; }
QPushButton { background: #263140; color: #e8edf3; border: 2px solid transparent; border-radius: 12px;
  padding: 0 22px; min-height: 60px; }
QPushButton[head="true"] { min-height: 44px; padding: 0 18px; }
QPushButton:hover { background: #2d3a4b; }
QPushButton:pressed { background: #3a4a5f; }
QPushButton:focus { border: 2px solid #4cc38a; }
QPushButton:checked { background: #1d4634; border: 2px solid #4cc38a; }
QPushButton#primary { background: #4cc38a; color: #06140d; font-weight: 600; }
QPushButton#primary:pressed { background: #37a472; }
QPushButton#danger { background: #4a2327; color: #ffc9c4; }
QPushButton#danger:pressed { background: #6b2f35; }
QPushButton#quiet { background: transparent; color: #c3ccd6; border: 2px solid #364252; }
QPushButton#quiet:pressed { background: #263140; }
QPushButton#remove { background: transparent; color: #e5897f; border: 2px solid #5a3236; }
QPushButton#remove:pressed { background: #4a2327; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#danger:disabled { background: #1f2731; color: #66727f; }
QToolButton#nav { background: transparent; color: #9aa7b5; border: none; border-radius: 16px; font-size: 16px;
  padding: 10px 4px; }
QToolButton#nav:pressed { background: #1a2029; }
QToolButton#nav:focus { border: 2px solid #364252; }
QToolButton#nav:checked { background: #1d4634; color: #e8edf3; font-weight: 600; }
QToolButton#nav[small="true"] { font-size: 13px; padding: 4px 0; border-radius: 12px; }
QPushButton#panel { background: rgba(26, 32, 41, 236); border-radius: 16px; }
QPushButton#tray { background: transparent; border-radius: 12px; padding: 0 6px; min-height: 44px; }
QPushButton#tray[clock="true"] { font-size: 20px; font-weight: 600; }
QPushButton#tray:pressed { background: #263140; }
QPushButton#panel:pressed { background: #263140; }
QPushButton#panel:focus { border: 2px solid #364252; }
QToolButton#preview { background: transparent; color: #c3ccd6; border: 2px solid transparent; border-radius: 14px;
  padding: 8px 2px; font-size: 16px; }
QToolButton#preview:pressed { background: #263140; }
QToolButton#preview:focus { border: 2px solid #364252; }
QToolButton#preview:checked { background: #1d4634; color: #e8edf3; border: 2px solid #4cc38a; }
QPushButton#section { background: transparent; color: #c3ccd6; text-align: left; padding: 0 18px; }
QPushButton#section:pressed { background: #263140; }
QPushButton#section:checked { background: #1d4634; color: #e8edf3; font-weight: 600; }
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
    """Was die Ansichten anzeigen. board: ok | off | old | bad | missing. autodarts: "" = gibt es hier nicht, sonst ok |
    setup | camera | none oder der Anfang von autodarts.state()."""
    problem: str = ""                      # Waydroid fehlt oder ist kaputt
    android: bool = False                  # Android laeuft
    board: str = "missing"
    autodarts: str = ""
    busy: bool = False                     # eine App laeuft oder startet: nichts anderes anbieten
    ending: bool = False

    BOARD = {"ok": tr("DartBridge bereit"), "off": tr("DartBridge: Bluetooth aus"), "old": tr("DartBridge braucht ein Update"),
             "bad": tr("DartBridge nicht bereit"), "missing": tr("DartBridge läuft nicht")}
    AUTODARTS = {"ok": (tr("Autodarts bereit"), GREEN), "setup": (tr("Autodarts nicht eingerichtet"), AMBER),
                 "camera": (tr("Autodarts: Kamera fehlt"), RED), "none": (tr("Autodarts läuft nicht"), RED),
                 "start": (tr("Autodarts startet …"), AMBER), "stopping": (tr("Autodarts hält an …"), AMBER),
                 "stop": (tr("Autodarts angehalten"), AMBER), "calib": (tr("Autodarts kalibriert …"), AMBER),
                 "takeout": (tr("Autodarts: Pfeile ziehen"), AMBER), "error": (tr("Autodarts meldet einen Fehler"), RED),
                 "offline": (tr("Keine Verbindung zu Autodarts"), RED)}

    @classmethod
    def read(cls, cfg, android, known=None):
        """Laeuft im Hintergrund. known: Zustand von Autodarts, falls er nicht neu gefragt werden soll."""
        if cfg.bt_mode == "off":
            board = "off"
        elif (db := core.dartbridge(cfg)) is None:
            board = "missing"
        elif db.get("old") or not db.get("waydroid"):
            board = "old"
        else:
            board = "ok" if db["ok"] else "bad"
        return cls(waydroid.problem() or "", android.running(), board, cls.read_autodarts(cfg) if known is None else known)

    @classmethod
    def read_autodarts(cls, cfg):
        if cfg.autodarts_off or not autodarts.installed():
            return ""
        now, s = autodarts.state(), autodarts.status(cfg)
        if not now:
            return "none"
        if not (s.account and s.cams):
            return "setup"
        return "camera" if webcam.missing() else next((k for k in cls.AUTODARTS if now.startswith(k)), "ok")

    @property
    def autodarts_look(self):
        text, color = self.AUTODARTS[self.autodarts]
        return text, "Autodarts", color

    @property
    def board_text(self):
        return self.BOARD[self.board]

    @property
    def board_color(self):
        return {"ok": GREEN, "off": MUTED}.get(self.board, AMBER)

    @property
    def android_text(self):
        return self.problem or (tr("Android läuft") if self.android else tr("Android startet mit der ersten App"))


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
    c.setView(QListView())                 # sonst gilt die Mindesthoehe der Eintraege aus STYLE nicht
    for text, data in items:
        c.addItem(text, data)
    c.setCurrentIndex(max(0, c.findData(value)))
    c.wheelEvent = lambda e: e.ignore()    # beim Blaettern nichts verstellen
    return c


def card():
    f = QFrame()
    f.setObjectName("card")
    return f


class Toggle(QAbstractButton):
    """Schiebeschalter fuer eine Ecke; changed(bool) nur, wenn der Benutzer umschaltet."""

    def __init__(self, name, changed):
        super().__init__()
        self.setCheckable(True)
        self.setAccessibleName(name)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFixedSize(68, 44)          # groesser als gezeichnet, damit der Finger ihn trifft
        self.clicked.connect(lambda on: changed(on))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(.45)
        on, box = self.isChecked(), QRectF(11, 6, 56, 32)
        p.setPen(QPen(QColor("#e8edf3" if self.hasFocus() else GREEN if on else "#56677b"), 2))
        p.setBrush(QColor("#2f8f63" if on else "#1a2029"))
        p.drawRoundedRect(box, 16, 16)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff" if on else "#9aa7b5"))
        p.drawEllipse(QPointF(box.right() - 16 if on else box.left() + 16, 22), 11, 11)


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
        self.b = button(tr("Aus"), lambda: (self.set(self.b.isChecked()), changed(self.b.isChecked())))
        self.b.setCheckable(True)
        self.b.setFixedWidth(110)
        self.b.setAccessibleName(title)
        row.addWidget(self.b)

    def set(self, on, enabled=True):
        self.b.setChecked(on)
        self.b.setText(tr("An") if on else tr("Aus"))
        self.b.setEnabled(enabled)


class Slider(QSlider):
    """Schieberegler fuer den Finger. chosen(Wert) kommt erst beim Loslassen, valueChanged schon beim Ziehen."""
    chosen = Signal(int)
    KNOB = 38

    def __init__(self, name):
        super().__init__(Qt.Horizontal)
        self.setAccessibleName(name)
        self.setFixedHeight(TOUCH - 8)
        self.setFocusPolicy(Qt.StrongFocus)
        self.keys = QTimer(self, singleShot=True, interval=600)      # Pfeiltasten: erst, wenn man fertig ist
        self.keys.timeout.connect(lambda: self.chosen.emit(self.value()))
        self.held = False

    def _at(self, x):
        room = max(1, self.width() - self.KNOB)
        part = min(1, max(0, (x - self.KNOB / 2) / room))
        step = self.singleStep()
        self.setValue(self.minimum() + round(part * (self.maximum() - self.minimum()) / step) * step)

    def mousePressEvent(self, e):
        self.held = True
        self.keys.stop()
        self._at(e.position().x())

    def mouseMoveEvent(self, e):
        if self.held:
            self._at(e.position().x())

    def mouseReleaseEvent(self, e):
        if self.held:
            self.held = False
            self.chosen.emit(self.value())

    def wheelEvent(self, e):                   # beim Blaettern soll sich nichts verstellen
        e.ignore()

    def keyPressEvent(self, e):
        old = self.value()
        super().keyPressEvent(e)
        if self.value() != old:
            self.keys.start()

    def busy(self):
        """Der Benutzer ist gerade dabei, ihn zu verstellen."""
        return self.held or self.keys.isActive()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, r, y = self.isEnabled(), self.KNOB / 2, self.height() / 2
        part = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        x = r + part * (self.width() - 2 * r)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#364252"))
        p.drawRoundedRect(QRectF(r / 2, y - 5, self.width() - r, 10), 5, 5)
        p.setBrush(QColor(GREEN if on else "#3a5a4b"))
        p.drawRoundedRect(QRectF(r / 2, y - 5, x - r / 2, 10), 5, 5)
        p.setBrush(QColor("#e8edf3" if on else "#66727f"))
        if self.hasFocus():
            p.setPen(QPen(QColor(GREEN), 4))
        p.drawEllipse(QPointF(x, y), r - 3, r - 3)


class _SliderGuard(QObject):
    """Auf einem Schieberegler zieht der Finger diesen und blaettert nicht."""
    def eventFilter(self, viewport, e):
        if e.type() == QEvent.Type.ScrollPrepare:
            w = viewport.childAt(e.startPos().toPoint())
            if isinstance(w, Slider) and w.isEnabled():
                e.ignore()
                return True
        return False


class Columns(QWidget):
    """Karten in bis zu so vielen Spalten wie Listen; reicht die Breite nicht, untereinander.
    columns [[build(Layout der Karte), …], …]; Karten werden nie breiter, als sich gut lesen laesst."""
    LEAST, MOST, GAP = 460, 760, 18

    def __init__(self, columns):
        super().__init__()
        self.row = QBoxLayout(QBoxLayout.TopToBottom, self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(self.GAP)
        self.parts = []
        for builds in columns:
            part = QWidget()
            column = QVBoxLayout(part)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(self.GAP)
            for build in builds:
                frame = card()
                lay = QVBoxLayout(frame)
                lay.setContentsMargins(22, 18, 22, 20)
                lay.setSpacing(12)
                build(lay)
                column.addWidget(frame)
            self.parts.append(part)
            self.row.addWidget(part, 0, Qt.AlignTop)
        self.row.addStretch(1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        n = len(self.parts)
        wide = n > 1 and self.width() >= n * self.LEAST + (n - 1) * self.GAP
        self.row.setDirection(QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom)
        width = min(self.MOST, (self.width() - (n - 1) * self.GAP) // n if wide else self.width())
        for part in self.parts:
            part.setFixedWidth(width)
        # Untereinander rechnet Qt die Hoehe sonst fuer die ganze Breite aus: Bei schmaleren Karten fehlen dann Zeilen
        self.row.setContentsMargins(0, 0, 0 if wide else self.width() - width, 0)

    def minimumSizeHint(self):             # die Breite gibt der Rollbereich vor, nicht die Karten
        return QSize(200, super().minimumSizeHint().height())


class Cards(QWidget):
    """Gleich grosse Karten nebeneinander, so viele, wie in die Breite passen."""
    LEAST, GAP = 430, 16

    def __init__(self):
        super().__init__()
        self.cards, self.count = [], 0
        self.table = QGridLayout(self)
        self.table.setContentsMargins(0, 0, 0, 0)
        self.table.setSpacing(self.GAP)

    def show_cards(self, cards):
        for c in self.cards:
            self.table.removeWidget(c)
        self.cards, self.count = list(cards), 0
        self.arrange()

    def arrange(self):
        count = max(1, min(4, (self.width() + self.GAP) // (self.LEAST + self.GAP)))
        if count == self.count:
            return
        for i in range(max(count, self.table.columnCount())):
            self.table.setColumnStretch(i, int(i < count))
        self.count = count
        for i, c in enumerate(self.cards):
            self.table.addWidget(c, i // count, i % count)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.arrange()

    def minimumSizeHint(self):             # die Breite gibt der Rollbereich vor
        return QSize(200, super().minimumSizeHint().height())


class Previews(QWidget):
    """Auswahl aus Bildern. items [(Schluessel, Text)]; chosen(Schluessel) nur, wenn der Benutzer waehlt."""
    LEAST, SIZE = 150, 112

    def __init__(self, items, chosen):
        super().__init__()
        self.group, self.tiles, self.paths, self.count = QButtonGroup(self), {}, {}, 0
        self.table = QGridLayout(self)
        self.table.setContentsMargins(0, 0, 0, 0)
        self.table.setSpacing(8)
        for key, text in items:
            b = QToolButton()
            b.setObjectName("preview")
            b.setText(text)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIconSize(QSize(self.SIZE, self.SIZE))
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.setMinimumHeight(self.SIZE + 46)
            b.clicked.connect(lambda _=False, k=key: chosen(k))
            self.group.addButton(b)
            self.tiles[key] = b

    def show_picture(self, key, path):
        if path and self.paths.get(key) != path:
            self.paths[key] = path
            self.tiles[key].setIcon(QIcon(path))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        count = max(2, self.width() // self.LEAST)
        if count != self.count:
            for i in range(max(count, self.table.columnCount())):
                self.table.setColumnStretch(i, int(i < count))
            self.count = count
            for i, b in enumerate(self.tiles.values()):
                self.table.addWidget(b, i // count, i % count)

    def minimumSizeHint(self):
        return QSize(200, super().minimumSizeHint().height())


def app_card(picture, name, info):
    """(Karte, Layout darunter fuer Knoepfe, Zeile mit dem Bild): Bild und Text oben, Knoepfe immer am unteren Rand."""
    f = card()
    f.setStyleSheet("QPushButton { padding: 0 18px; min-height: 52px; }")
    box = QVBoxLayout(f)
    box.setContentsMargins(20, 20, 20, 20)
    box.setSpacing(14)
    head = QHBoxLayout()
    head.setSpacing(18)
    if picture:
        head.addWidget(picture, 0, Qt.AlignTop)
    text = QVBoxLayout()
    text.setSpacing(4)
    for lab in (name, *info):
        lab.setMinimumWidth(1)             # ein langes Wort darf die Karte nicht verbreitern
        text.addWidget(lab)
    text.addStretch()
    head.addLayout(text, 1)
    box.addLayout(head)
    box.addStretch()
    return f, box, head


def scroll_area(widget):
    """Liste, die sich mit dem Finger (oder gedrueckter Maustaste) schieben laesst."""
    area = QScrollArea(widgetResizable=True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setWidget(widget)
    area.guard = _SliderGuard(area)
    area.viewport().installEventFilter(area.guard)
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


def draw_logo(p, box, color, parts):
    """Logo in einer Farbe: ein D mit Punkt, davor ein Balken (DartBridge, parts 1) oder drei Karten (DartDeck, 3)."""
    p.save()
    p.translate(box.topLeft())
    p.scale(box.width() / 64, box.height() / 64)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    if parts == 1:
        p.drawRoundedRect(QRectF(8, 8, 9, 48), 1.5, 1.5)
    else:
        for y in (8, 25.5, 43):
            p.drawRoundedRect(QRectF(6, y, 11, 13), 1.8, 1.8)
    p.drawEllipse(QPointF(30, 32), 5.5, 5.5)
    arc = QPainterPath(QPointF(23, 12.5))
    arc.lineTo(30, 12.5)
    arc.arcTo(QRectF(10.5, 12.5, 39, 39), 90, -180)
    arc.lineTo(23, 51.5)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(color), 9, Qt.SolidLine, Qt.FlatCap))
    p.drawPath(arc)
    p.restore()


def logo(size):
    """Logo von DartDeck in Gruen, ohne den Rand der Vorlage: Der ist rechts breiter, das Logo saesse sonst zu weit links."""
    pix = QPixmap(size * 3, size * 3)
    pix.setDevicePixelRatio(3)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    k = size / 48                          # die Zeichnung reicht von 6 bis 54 und von 8 bis 56
    draw_logo(p, QRectF(-6 * k, -8 * k, 64 * k, 64 * k), GREEN, 3)
    p.end()
    pic = QLabel()
    pic.setPixmap(pix)
    pic.setAlignment(Qt.AlignCenter)
    return pic


def symbol(name, size=40):
    """Gezeichnetes Symbol fuer die Leiste: play | target | board | bridge | matrix | apps | book | gear | lock | open | power |
    sound0-2 | wifi1-3 | wired | offline."""
    icon = QIcon()
    for color, state in ((MUTED, QIcon.Off), (GREEN, QIcon.On)):
        pix = QPixmap(size * 2, size * 2)
        pix.setDevicePixelRatio(2)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 40, size / 40)
        p.setPen(QPen(QColor(color), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if name == "play":                 # Abspielen
            p.drawEllipse(QPointF(20, 20), 16, 16)
            p.drawPolygon([QPointF(16, 13), QPointF(27, 20), QPointF(16, 27)])
        elif name == "bridge":             # Logo von DartBridge
            draw_logo(p, QRectF(1.6, 1, 38, 38), color, 1)      # Zeichnung von 8 bis 54: so sitzt sie mittig
        elif name == "matrix":             # Anzeige aus Leuchtpunkten
            p.drawRoundedRect(QRectF(4, 9, 32, 22), 4, 4)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(color))
            for x in (11, 17, 23, 29):
                for y in (15, 20, 25):
                    p.drawEllipse(QPointF(x, y), 1.7, 1.7)
        elif name == "target":             # Dartscheibe
            for r in (16, 9):
                p.drawEllipse(QPointF(20, 20), r, r)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(20, 20), 2, 2)
        elif name == "board":              # Segment mit Ringen, wie ein Farbfaecher
            p.drawEllipse(QPointF(20, 20), 16, 16)
            for a in range(8):
                p.save()
                p.translate(20, 20)
                p.rotate(22.5 + a * 45)
                p.drawLine(QPointF(0, -7), QPointF(0, -16))
                p.restore()
            p.drawEllipse(QPointF(20, 20), 5, 5)
        elif name == "apps":
            for x in (6, 23):
                for y in (6, 23):
                    p.drawRoundedRect(QRectF(x, y, 11, 11), 3, 3)
        elif name == "book":               # aufgeschlagenes Buch
            for x in (-1, 1):
                page = QPainterPath(QPointF(20, 11))
                page.cubicTo(20 + 4 * x, 7, 20 + 10 * x, 7, 20 + 16 * x, 8)
                page.lineTo(20 + 16 * x, 31)
                page.cubicTo(20 + 10 * x, 30, 20 + 4 * x, 30, 20, 34)
                p.drawPath(page)
            p.drawLine(20, 11, 20, 34)
        elif name in ("lock", "open"):     # Vorhaengeschloss, zu oder offen
            p.drawRoundedRect(QRectF(8, 18, 24, 17), 4, 4)
            p.drawLine(QPointF(20, 25), QPointF(20, 28))
            arch = QPainterPath(QPointF(13, 18))
            arch.lineTo(13, 12)
            arch.cubicTo(13, 2.5, 27, 2.5, 27, 12)
            if name == "lock":
                arch.lineTo(27, 18)
            p.drawPath(arch)
        elif name == "power":
            p.drawArc(QRectF(6, 7, 28, 28), -230 * 16, 280 * 16)
            p.drawLine(20, 4, 20, 18)
        elif name == "gear":
            p.drawEllipse(QPointF(20, 20), 6, 6)
            p.drawEllipse(QPointF(20, 20), 12, 12)
            p.translate(20, 20)
            for _ in range(8):
                p.drawLine(0, -13, 0, -17)
                p.rotate(45)
        elif name.startswith("sound"):     # Lautsprecher mit 0 bis 2 Wellen, 0 = stumm
            p.drawPolygon([QPointF(5, 15), QPointF(11, 15), QPointF(19, 8), QPointF(19, 32), QPointF(11, 25), QPointF(5, 25)])
            if name == "sound0":
                p.drawLine(26, 16, 34, 24)
                p.drawLine(34, 16, 26, 24)
            for i in range(int(name[-1])):
                r = 7 + 7 * i
                p.drawArc(QRectF(20 - r, 20 - r, 2 * r, 2 * r).translated(3, 0), -50 * 16, 100 * 16)
        elif name.startswith("wifi"):      # Punkt mit 1 bis 3 Boegen; die fehlenden bleiben blass
            p.save()
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(20, 31), 1.5, 1.5)
            p.restore()
            for i in range(3):
                p.setOpacity(1 if i < int(name[-1]) else .25)
                r = 8 + 7 * i
                p.drawArc(QRectF(20 - r, 31 - r, 2 * r, 2 * r), 45 * 16, 90 * 16)
        elif name in ("wired", "offline"):     # Netzwerk mit Kabel; durchgestrichen = keines
            for x, y in ((14, 5), (4, 25), (24, 25)):
                p.drawRoundedRect(QRectF(x, y, 12, 10), 2, 2)
            for a, b, c, d in ((20, 15, 20, 20), (10, 20, 30, 20), (10, 20, 10, 25), (30, 20, 30, 25)):
                p.drawLine(a, b, c, d)
            if name == "offline":
                p.setPen(QPen(QColor(RED), 4, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(5, 35, 35, 5)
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
    b.setMinimumSize(68, 54)               # auf kleinen Bildschirmen enger, siehe shrink_nav
    b.setMaximumSize(136, 104)
    b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    return b


def shrink_nav(b, small):
    """Kleine Bildschirme: Symbol und Schrift kleiner, damit alle Knoepfe nebeneinander passen."""
    if b.property("small") == small:
        return
    b.setProperty("small", small)
    b.setIconSize(QSize(26, 26) if small else QSize(40, 40))
    b.style().unpolish(b)
    b.style().polish(b)


# ---------------------------------------------------------------- Rueckfragen
def room(dialog):
    """(Breite, Hoehe), die ein Fenster hoechstens haben darf: etwas Rand vom Hauptfenster, Titelzeile und GNOMEs Leiste."""
    size = (dialog.parentWidget() or dialog.screen()).size()
    return max(440, size.width() - 24), max(340, size.height() - 90)


class Dialog(QDialog):
    """Fenster, das GNOME mittig setzt. Dafuer muss die Groesse schon beim Oeffnen feststehen, sonst sitzt nur die Oberkante in
    der Mitte und unten ragt das Fenster aus dem Bild. Danach gelten wieder die eigenen Grenzen."""

    limits = None

    def setVisible(self, on):
        if on and not self.isVisible() and not self.windowState():
            self.limits = self.limits or (self.minimumSize(), self.maximumSize())      # vor adjustSize: ohne die des Inhalts
            if not self.testAttribute(Qt.WA_Resized):
                self.adjustSize()
            self.setFixedSize(self.size())
            QTimer.singleShot(400, self, self.release)
        super().setVisible(on)

    def release(self):
        self.setMinimumSize(self.limits[0])
        self.setMaximumSize(self.limits[1])
        if self.layout():                  # waechst der Inhalt, waechst das Fenster wieder mit
            self.layout().invalidate()
            self.layout().activate()


class Message(Dialog):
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
        needed = 0
        for i, (caption, value, name) in enumerate(buttons):
            b = button(caption, lambda v=value: self.done(v), name)
            b.setMinimumWidth(150)
            row.addWidget(b)
            b.ensurePolished()
            needed += max(150, b.sizeHint().width()) + (16 if i else 0)
            if not i:
                b.setFocus()
        if needed > width - 64:            # schmales Fenster: Knoepfe untereinander
            row.setDirection(QBoxLayout.TopToBottom)
        box.addLayout(row)


def ask(parent, title, text, info="", yes=tr("Ja"), no=tr("Abbrechen"), danger=False):
    """Rueckfrage; „Abbrechen“ ist vorgewaehlt. Ergebnis True nur bei Zustimmung."""
    return Message(parent, title, text, info, [(no, 0, ""), (yes, 1, "danger" if danger else "primary")]).exec() == 1


def tell(parent, title, text, warning=False):
    """Meldung mit OK. Warnungen koennen laenger sein und stehen deshalb in normaler Schrift."""
    head, _, rest = text.partition("\n\n")
    Message(parent, title, ("⚠  " if warning else "") + head, rest, [("OK", 1, "primary")]).exec()


# ---------------------------------------------------------------- Ansichten
HEAD = 48                                  # Hoehe der Kopfleiste, so hoch wie ein Knopf


class View(QWidget):
    """Eine Seite des Hauptfensters. win = Hauptfenster (siehe „Aktionen“ in main.py)."""
    title, icon = "", ""                   # Text und Symbol in der Leiste
    short = ""                             # kuerzerer Text fuer die Leiste
    above = 16                             # Rand ueber der Kopfleiste, siehe fit_nav in main.py
    dim = .35                              # Kraft des Hintergrunds, 1 = wie unter „Spielen“

    def __init__(self, win, heading):
        super().__init__()
        self.win, self.cfg = win, win.cfg
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(28, self.above, 28, 2)         # darunter liegt die Statusleiste
        self.box.setSpacing(14)
        self.top = QHBoxLayout()           # Kopfleiste: Ueberschrift links, rechts Knoepfe
        self.top.setSpacing(12)
        self.top.addStrut(HEAD)            # auch ohne Knoepfe gleich hoch, so beginnt jede Seite an derselben Stelle
        self.top.addWidget(label(heading, "title"))
        self.top.addStretch()
        self.box.addLayout(self.top)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        tight = "QPushButton { padding: 0 8px; } QLabel#title { font-size: 24px; }" if self.width() < TIGHT else ""
        if tight != self.styleSheet():
            self.setStyleSheet(tight)
            self.lift(self.above)

    def lift(self, above):
        self.above, side = above, 16 if self.styleSheet() else 28
        self.box.setContentsMargins(side, above, side, 2)

    def add_top(self, *buttons):
        """Knoepfe rechts in die Kopfleiste."""
        for b in buttons:
            b.setProperty("head", True)
            self.top.addWidget(b)

    def refresh(self):
        """Apps oder Einstellungen haben sich geaendert."""

    def set_state(self, state):
        """Alle 3 s und bei jedem Start/Ende einer App: State."""

    def shown(self):
        """Der Benutzer hat diese Ansicht geoeffnet."""
