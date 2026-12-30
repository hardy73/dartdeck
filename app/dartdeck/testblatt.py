"""Testblatt zum Ausdrucken fuer „Kameras scharfstellen“: A4 mit schraegen Kanten und einem Stern in der Mitte."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QPolygonF

from .sprache import tr

WIDTH, HEIGHT = 210, 297                   # mm
TURN = 8                                   # Grad: Eine Kante genau laengs der Bildpunkte liesse sich nicht messen
SIDE, STEP, STAR = 24, 40, 18              # Quadrate, Abstand, Umkreis des Sterns


def draw(p):
    """Alles in Millimetern."""
    p.fillRect(QRectF(0, 0, WIDTH, HEIGHT), Qt.white)
    p.setPen(Qt.NoPen)
    p.setBrush(Qt.black)
    for row in range(-3, 4):
        for col in range(-2, 3):
            x, y = WIDTH / 2 + col * STEP, HEIGHT / 2 + row * STEP
            if (row or col) and SIDE * .6 < x < WIDTH - SIDE * .6 and SIDE * .8 < y < HEIGHT - SIDE * .8:
                p.save()
                p.translate(x, y)
                p.rotate(TURN)
                p.drawRect(QRectF(-SIDE / 2, -SIDE / 2, SIDE, SIDE))
                p.restore()
    middle, count = QPointF(WIDTH / 2, HEIGHT / 2), 18
    for i in range(count):
        a, b = 2 * math.pi * i / count, 2 * math.pi * (i + .5) / count
        p.drawPolygon(QPolygonF([middle, *(middle + QPointF(STAR * math.cos(t), STAR * math.sin(t))
                                           for t in (a, (a + b) / 2, b))]))
    p.setPen(Qt.black)
    font = QFont("Noto Sans")
    font.setPixelSize(4)
    p.setFont(font)
    p.drawText(QRectF(0, HEIGHT - 13, WIDTH, 8), Qt.AlignCenter,
               tr("DartDeck Testblatt · in Originalgröße drucken · Stern auf das Bull, flach ans Board"))


def save(path):
    """PDF schreiben; False = ging nicht."""
    pdf = QPdfWriter(str(path))
    pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, pdf.pageLayout().margins()))
    pdf.setPageMargins(pdf.pageLayout().margins() * 0)
    pdf.setResolution(600)
    pdf.setTitle("DartDeck")
    p = QPainter()
    if not p.begin(pdf):
        return False
    p.scale(600 / 25.4, 600 / 25.4)
    draw(p)
    return p.end()
