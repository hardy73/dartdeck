"""Farben waehlen mit dem Finger: Punkte zum Antippen und ein Fenster fuer eigene Farben."""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QDialog, QGridLayout, QHBoxLayout, QLineEdit, QSizePolicy, QVBoxLayout,
                               QWidget)

from . import designs, ui
from .sprache import tr


class Dot(QAbstractButton):
    """Farbiger Kreis, auf Wunsch mit Text rechts daneben. Gewaehlt = gruener Rand."""
    SIZE = 52

    def __init__(self, color, name, chosen, text=False):
        super().__init__()
        self.color, self.sign = color, ""
        self.setText(name if text else "")
        self.setAccessibleName(name)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedHeight(self.SIZE + 8)
        self.setSizePolicy(QSizePolicy.Expanding if text else QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.clicked.connect(lambda _=False: chosen())

    def sizeHint(self):
        return QSize(self.SIZE + 8 + (self.fontMetrics().horizontalAdvance(self.text()) + 20 if self.text() else 0),
                     self.SIZE + 8)

    def paint_color(self, color):
        if color != self.color:
            self.color = color
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        middle, r = QPointF(self.SIZE / 2 + 4, self.height() / 2), self.SIZE / 2 - 5
        if self.isChecked() or self.hasFocus():
            p.setPen(QPen(QColor(ui.GREEN if self.isChecked() else "#66727f"), 3))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(middle, r + 4, r + 4)
        p.setPen(QPen(QColor("#4a586a"), 1.5))
        p.setBrush(QColor(self.color) if self.color else QColor("#263140"))
        p.drawEllipse(middle, r, r)
        p.setPen(QColor("#e8edf3"))
        if self.sign:
            p.drawText(QRectF(middle.x() - r, middle.y() - r, 2 * r, 2 * r), Qt.AlignCenter, self.sign)
        if self.text():
            p.drawText(QRectF(self.SIZE + 20, 0, self.width() - self.SIZE - 20, self.height()),
                       Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap, self.text())


class Dots(QWidget):
    """Farben zur Auswahl. "" = passend zum Design. chosen(Farbe), auch schon waehrend man eine eigene sucht."""
    COLORS = (("", tr("Passend zum Design")), ("#f2f2f2", tr("Weiß")), ("#b9bec4", tr("Silber")), ("#7c8187", tr("Graphit")),
              ("#d4af37", tr("Gold")), ("#d3322b", tr("Rot")), ("#f07a1a", tr("Orange")), ("#f2d30c", tr("Gelb")),
              ("#22a55a", tr("Grün")), ("#2f7fe0", tr("Blau")), ("#7b4ff0", tr("Lila")), ("#ff4fa3", tr("Pink")))
    chosen = Signal(str)

    def __init__(self, title):
        super().__init__()
        self.title, self.value, self.fitting, self.count = title, "", "#ffffff", 0
        self.table = QGridLayout(self)
        self.table.setContentsMargins(0, 0, 0, 0)
        self.table.setSpacing(6)
        self.dots = [Dot(c, name, lambda c=c: self.chosen.emit(c)) for c, name in self.COLORS]
        self.more = Dot("", tr("Eigene Farbe"), self.pick)
        for d in (*self.dots, self.more):
            d.setCheckable(True)

    def pick(self):
        self.show_color(self.value, self.fitting)
        choose(self, self.title, self.value or self.fitting, self.chosen.emit, self.value)

    def show_color(self, value, fitting):
        self.value, self.fitting = value, fitting
        self.dots[0].paint_color(fitting)
        self.dots[0].sign = "A"
        known = [c for c, _ in self.COLORS]
        for c, d in zip(known, self.dots):
            d.setChecked(c == value)
        own = value not in known
        self.more.setChecked(own)
        self.more.sign = "" if own else "+"
        self.more.paint_color(value if own else "")
        self.more.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        count = max(4, (self.width() + 6) // (Dot.SIZE + 14))
        if count != self.count:
            self.count = count
            for i, d in enumerate((*self.dots, self.more)):
                self.table.addWidget(d, i // count, i % count, Qt.AlignLeft)
            for i in range(max(count + 1, self.table.columnCount())):
                self.table.setColumnStretch(i, int(i == count))

    def minimumSizeHint(self):
        return QSize(200, super().minimumSizeHint().height())


class _Field(QWidget):
    """Flaeche: rechts kraeftiger, oben heller. Oder als Streifen (bar): der Farbton."""
    moved = Signal(float, float)

    def __init__(self, bar=False):
        super().__init__()
        self.bar, self.hue, self.x, self.y = bar, 0.0, 0.0, 0.0
        self.setFixedHeight(48) if bar else self.setMinimumHeight(170)
        self.setCursor(Qt.CrossCursor)

    def set(self, hue, x, y=0.0):
        self.hue, self.x, self.y = hue, x, y
        self.update()

    def mousePressEvent(self, e):
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        self.moved.emit(min(1, max(0, e.position().x() / self.width())), min(1, max(0, e.position().y() / self.height())))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect())
        side = QLinearGradient(box.topLeft(), box.topRight())
        if self.bar:
            for i in range(13):
                side.setColorAt(i / 12, QColor.fromHsvF(i / 12 % 1, 1, 1))
        else:
            side.setColorAt(0, Qt.white)
            side.setColorAt(1, QColor.fromHsvF(self.hue, 1, 1))
        p.setPen(Qt.NoPen)
        p.setBrush(side)
        p.drawRoundedRect(box, 12, 12)
        if not self.bar:
            down = QLinearGradient(box.topLeft(), box.bottomLeft())
            down.setColorAt(0, QColor(0, 0, 0, 0))
            down.setColorAt(1, Qt.black)
            p.setBrush(down)
            p.drawRoundedRect(box, 12, 12)
        spot = QPointF(min(box.width() - 14, max(14, self.x * box.width())),
                       box.height() / 2 if self.bar else min(box.height() - 14, max(14, self.y * box.height())))
        p.setBrush(Qt.NoBrush)
        for color, width in (("#000000", 6), ("#ffffff", 3)):
            p.setPen(QPen(QColor(color), width))
            p.drawEllipse(spot, 11, 11)


class Chooser(ui.Dialog):
    def __init__(self, parent, title, color, live):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.live = live
        wide, high = ui.room(self)
        self.resize(min(520, wide), min(560, high))
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 22)
        box.setSpacing(14)
        self.field, self.bar = _Field(), _Field(True)
        self.field.moved.connect(lambda x, y: self.take(self.h, x, 1 - y))
        self.bar.moved.connect(lambda x, _: self.take(min(.9999, x), self.s, self.v))
        box.addWidget(self.field, 1)
        box.addWidget(self.bar)
        row = QHBoxLayout()
        row.setSpacing(14)
        self.sample = Dot(color, tr("Farbe"), lambda: None)
        self.sample.setFocusPolicy(Qt.NoFocus)
        self.sample.setFixedWidth(Dot.SIZE + 8)
        row.addWidget(self.sample)
        self.text = QLineEdit()
        self.text.setMaxLength(7)
        self.text.setAccessibleName(tr("Farbe als Zahl"))
        self.text.textEdited.connect(self.typed)
        row.addWidget(self.text, 1)
        box.addLayout(row)
        end = QHBoxLayout()
        end.setSpacing(14)
        end.addWidget(ui.button(tr("Abbrechen"), self.reject))
        ok = ui.button(tr("Übernehmen"), self.accept, "primary")
        end.addWidget(ok)
        box.addLayout(end)
        ok.setFocus()                      # nicht das Textfeld, sonst geht die Bildschirmtastatur auf
        self.h = 0.0
        self.start(color)

    def start(self, color):
        c = QColor(color)
        h, s, v, _ = c.getHsvF()
        self.h = h if h >= 0 else self.h       # Grau hat keinen Farbton: den letzten behalten
        self.s, self.v = s, v
        self.show_all(color)

    def show_all(self, color):
        self.field.set(self.h, self.s, 1 - self.v)
        self.bar.set(self.h, self.h)
        self.sample.paint_color(color)
        if self.text.text() != color and not self.text.hasFocus():
            self.text.setText(color)

    def take(self, h, s, v):
        self.h, self.s, self.v = h, s, v
        color = QColor.fromHsvF(h, s, v).name()
        self.text.clearFocus()
        self.show_all(color)
        self.live(color)

    def typed(self, text):
        color = designs.color(text if text.startswith("#") else "#" + text)
        if color:
            self.start(color)
            self.live(color)


def choose(parent, title, color, live, before=None):
    """Eigene Farbe suchen; live(Farbe) bei jeder Bewegung, nach „Abbrechen“ noch einmal mit before."""
    if Chooser(parent.window(), title, color, live).exec() != QDialog.Accepted:
        live(color if before is None else before)
