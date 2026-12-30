"""Vorschau in echter Groesse: ein Stueck Schreibtisch mit oberer Leiste und einem Fenster."""
from PySide6.QtCore import QDateTime, QLocale, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .sprache import CODE, tr

INK, SOFT = QColor("#f2f3f5"), QColor("#b9bec6")


class Vorschau(QWidget):
    """show_sizes(scale=1.25, text=120 …): scale ist die Groesse des ganzen Bildschirms, der Rest in Prozent."""
    def __init__(self):
        super().__init__()
        self.setFixedHeight(290)
        self.sizes = {"scale": None, "text": 100, "bar": 100, "buttons": 100, "extra": False}
        self.setAccessibleName(tr("Vorschau"))

    def show_sizes(self, **new):
        if {**self.sizes, **new} != self.sizes:
            self.sizes.update(new)
            self.update()

    def paintEvent(self, _):
        s = self.sizes
        zoom = (s["scale"] or self.devicePixelRatioF()) / self.devicePixelRatioF()
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        frame = QPainterPath()
        frame.addRoundedRect(QRectF(self.rect()), 14, 14)
        p.setClipPath(frame)
        p.fillRect(self.rect(), QColor("#24405a"))
        p.scale(zoom, zoom)
        self.width_, self.height_ = self.width() / zoom, self.height() / zoom
        text = s["text"] / 100
        bar = self._bar(p, s["bar"] / 100, text)
        self._window(p, bar, s["buttons"] / 100, text, s["extra"])
        p.end()

    @staticmethod
    def _font(p, points, text, bold=False):
        font = QFont(p.font())
        font.setPixelSize(max(1, round(points * 96 / 72 * text)))
        font.setWeight(QFont.DemiBold if bold else QFont.Normal)
        p.setFont(font)

    def _bar(self, p, size, text):
        """Dieselben Formeln wie in system/touch@dartdeck/extension.js."""
        grow = size - 1
        high = 11 * 96 / 72 * text * 2.2 * size
        p.fillRect(QRectF(0, 0, self.width_, high), QColor("#000000"))
        self._font(p, 11 * (1 + .36 * grow), text, True)
        p.setPen(INK)
        icon, step = 16 * text * (1 + .75 * grow), 12 * size
        room = self.width_ - 2 * (step + 3 * icon + 16 * size + 10)       # Mitte zwischen Knopf und Symbolen
        for form in ("ddd d. MMM  HH:mm" if CODE == "de" else "MMM d  HH:mm", "HH:mm"):
            clock = QLocale(CODE).toString(QDateTime.currentDateTime(), form)
            if p.fontMetrics().horizontalAdvance(clock) <= room:
                p.drawText(QRectF(0, 0, self.width_, high), Qt.AlignCenter, clock)
                break
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        p.drawRoundedRect(QRectF(step, high / 2 - icon * .22, icon * 1.7, icon * .44), icon * .22, icon * .22)
        x = self.width_ - step - icon
        for draw in (self._power, self._sound, self._net):
            draw(p, QRectF(x, (high - icon) / 2, icon, icon))
            x -= icon + 8 * size
        return high

    @staticmethod
    def _pen(p, r):
        p.setPen(QPen(INK, r.width() * .12, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)

    def _power(self, p, r):
        self._pen(p, r)
        p.drawArc(r.adjusted(*[r.width() * v for v in (.14, .16, -.14, -.12)]), 125 * 16, 290 * 16)
        p.drawLine(QPointF(r.center().x(), r.top() + r.height() * .06), QPointF(r.center().x(), r.center().y()))

    def _sound(self, p, r):
        w = r.width()
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        horn = QPainterPath(QPointF(r.x() + .06 * w, r.y() + .36 * w))
        for a, b in ((.26, .36), (.5, .14), (.5, .86), (.26, .64), (.06, .64)):
            horn.lineTo(r.x() + a * w, r.y() + b * w)
        p.drawPath(horn)
        self._pen(p, r)
        p.drawArc(QRectF(r.x() + .4 * w, r.y() + .28 * w, .36 * w, .44 * w), -60 * 16, 120 * 16)

    def _net(self, p, r):
        self._pen(p, r)
        w = r.width()
        for i in (.84, .5):
            p.drawArc(QRectF(r.center().x() - i * w / 1.7, r.y() + (.85 - i * .95) * w + .08 * w, i * w * 1.18, i * w * 1.18),
                      48 * 16, 84 * 16)
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        p.drawEllipse(QPointF(r.center().x(), r.y() + .82 * w), .1 * w, .1 * w)

    def _window(self, p, bar, size, text, extra):
        left, top = 28, bar + 18
        box = QRectF(left, top, self.width_ - 2 * left, self.height_ - top + 30)
        shape = QPainterPath()
        shape.addRoundedRect(box, 14, 14)
        p.fillPath(shape, QColor("#222226"))
        high = max(47, 24 * size + 23)                 # Kopfleiste von GNOME: waechst mit den Knoepfen
        head = QPainterPath()
        head.addRect(QRectF(box.x(), box.y(), box.width(), high))
        p.fillPath(head.intersected(shape), QColor("#2e2e32"))
        self._font(p, 11, text, True)
        p.setPen(INK)
        taken = 12 + (3 if extra else 1) * (24 * size + 13)
        name = QRectF(box.x(), box.y(), box.width(), high)
        if p.fontMetrics().horizontalAdvance(tr("Fenster")) > box.width() - 2 * taken:      # wird es eng, rueckt der Titel
            name = name.adjusted(16, 0, -taken, 0)
        fits = p.fontMetrics().horizontalAdvance(tr("Fenster")) <= name.width()
        p.drawText(name, Qt.AlignCenter, tr("Fenster") if fits else "")
        round_, x = 24 * size, box.right() - 12 - 24 * size
        for sign in ("close", "maximize", "minimize") if extra else ("close",):
            r = QRectF(x, box.y() + (high - round_) / 2, round_, round_)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#434347"))
            p.drawEllipse(r)
            c, h = r.center(), 4 * size
            p.setPen(QPen(INK, 1.7 * size, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            if sign == "close":
                p.drawLine(c - QPointF(h, h), c + QPointF(h, h))
                p.drawLine(c + QPointF(h, -h), c + QPointF(-h, h))
            elif sign == "maximize":
                p.drawRect(QRectF(c.x() - h, c.y() - h, 2 * h, 2 * h))
            else:
                p.drawLine(c + QPointF(-h, h), c + QPointF(h, h))
            x -= round_ + 13
        y = box.y() + high + 14
        p.setPen(INK)
        self._font(p, 11, text)
        line = p.fontMetrics().height()
        room = QRectF(box.x() + 20, y, box.width() - 40, line * 2.2)
        p.drawText(room, Qt.TextWordWrap, tr("So groß ist die Schrift in Programmen und Menüs."))
        y += p.fontMetrics().boundingRect(room.toRect(), int(Qt.TextWordWrap), tr("So groß ist die Schrift in Programmen und Menüs.")).height()
        p.setPen(SOFT)
        self._font(p, 9, text)
        p.drawText(QPointF(box.x() + 20, y + line * .95), tr("Kleine Schrift, zum Beispiel für Hinweise"))
