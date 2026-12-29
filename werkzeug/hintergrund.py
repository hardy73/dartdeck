"""Zeichnet app/dartdeck/board-licht.jpg: nur Licht und Oberflaeche eines Dartboards, also Sisal, Draht, Schatten, Lampe.

Aufruf: hintergrund.py ZIEL.jpg     (braucht numpy, scipy und PySide6; nur zum Bauen, DartDeck selbst braucht es nicht)
Graustufen: 128 heisst „Farbe bleibt“, heller und dunkler entsprechend. DartDeck malt das Board in den gewuenschten
Farben und multipliziert es mit diesem Bild (scheibe.py). Masse in mm wie in DartBridge: Double aussen 170, Rand 226.
"""
import sys

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen
from scipy.ndimage import gaussian_filter as blur
from scipy.ndimage import shift

OUT, FINE, HALF = 2000, 2, 262.0           # Kantenlaenge des Bildes, Ueberabtastung, halbe Breite in mm
N = OUT * FINE
MM = N / (2 * HALF)                        # Bildpunkte je mm
RINGS = (6.35, 15.9, 99, 107, 162, 170)
rng = np.random.default_rng(180)
f32 = np.float32


def noise(sigma):
    n = blur(rng.standard_normal((N, N), dtype=f32), sigma)
    return n / n.std()


def soft(d, width=.12):
    """1 innerhalb (d < 0), 0 ausserhalb, dazwischen weich."""
    return np.clip(.5 - d / width, 0, 1).astype(f32)


def painted(draw):
    """Maske aus QPainter, Einheit mm, Mitte 0."""
    img = QImage(N, N, QImage.Format_Grayscale8)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    p.translate(N / 2, N / 2)
    p.scale(MM, MM)
    draw(p)
    p.end()
    return np.frombuffer(img.constBits(), np.uint8).reshape(N, img.bytesPerLine())[:, :N].astype(f32) / 255


def spider(p):
    p.setPen(QPen(QColor("white"), 1.15))
    for i in range(20):
        a = (i - .5) * np.pi / 10
        s, c = np.sin(a), -np.cos(a)
        p.drawLine(QPointF(15.9 * s, 15.9 * c), QPointF(173 * s, 173 * c))
    for r in RINGS:
        p.drawEllipse(QPointF(0, 0), r, r)


def moved(mask, dx, dy, sigma):
    return blur(shift(mask, (dy * MM, dx * MM), order=1, mode="nearest"), sigma * MM)


def main():
    app = QGuiApplication([])
    axis = (np.arange(N, dtype=f32) + .5) / MM - HALF
    x, y = np.meshgrid(axis, axis)
    r = np.hypot(x, y)
    even = (np.floor(np.arctan2(x, -y) / (np.pi / 10) + .5).astype(int) % 2) == 0
    dark = even & (r > 15.9) & (r < 170) & ~((r > 99) & (r < 107)) & (r < 162)

    # Sisal: Faserenden von oben, dazu Buendel und Gebrauchsspuren
    fibre, clump, cloud = noise(.16 * MM), noise(.55 * MM), noise(9 * MM)
    grain = .15 * fibre + .10 * clump + .05 * cloud
    grain = np.where(r > 170, grain * .55, grain)
    light = np.clip(1 + 1.25 * grain, .25, 2.2)
    light += np.clip(fibre - 1.7, 0, 1) * np.where(dark, 1.1, .03)          # helle Fasern, auf Schwarz gut zu sehen

    # Licht von links oben; Hoehen fuer Fasern und Draht
    wire, body = painted(spider), soft(r - 226, .4)
    smooth = 1 - np.clip(blur(wire, .25 * MM) * 1.6, 0, 1)                  # Metall hat keine Fasern
    height = (.035 * fibre + .06 * clump) * smooth + .55 * blur(wire, .22 * MM)
    height -= 5 * np.clip((r - 221) / 5, 0, 1) ** 2                         # gerundeter Rand
    gy, gx = np.gradient(height, 1 / MM)
    inv = 1 / np.sqrt(1 + gx ** 2 + gy ** 2)
    nx, ny, nz = -gx * inv, -gy * inv, inv
    lx, ly, lz = -.46, -.62, .64
    diffuse = np.clip(nx * lx + ny * ly + nz * lz, 0, None) / lz
    hx, hy, hz = np.array([lx, ly, lz + 1]) / np.linalg.norm([lx, ly, lz + 1])
    gloss = np.clip(nx * hx + ny * hy + nz * hz, 0, 1)
    shade = 1 - .62 * np.clip(moved(wire, .75, 1.0, .35), 0, 1) - .10 * np.clip(blur(wire, 1.6 * MM) * 2, 0, 1)
    light *= np.clip(shade, .1, 1) * diffuse
    light = light * (1 - wire) + wire * (.10 + .55 * diffuse + 2.2 * gloss ** 28)
    light *= 1.4 * np.exp(-((x + 85) ** 2 + (y + 120) ** 2) / (2 * 165 ** 2)) + .12          # Lampe wie in scheibe.py

    # Wand: ruhiger Schein um das Board, am Bildrand unveraendert
    fade = np.clip((HALF - np.maximum(abs(x), abs(y))) / 34, 0, 1)
    fade = fade * fade * (3 - 2 * fade)
    away = np.hypot(x - 7, y - 10)
    wall = 1 + 2.1 * np.exp(-((r - 226) / 16) ** 2) * fade * (1 - .75 * soft(away - 230, 14))
    wall *= 1 - .75 * soft(away - 229, 16) * fade
    light = light * body + wall * (1 - body)

    light = np.clip(light, 0, 4.55) ** (1 / 2.2) * 128                      # 4,55 = 255/128 in linearem Licht
    data = np.clip(light.reshape(OUT, FINE, OUT, FINE).mean((1, 3)) + .5, 0, 255).astype(np.uint8).copy()
    img = QImage(data.data, OUT, OUT, OUT, QImage.Format_Grayscale8)
    if not img.save(sys.argv[1], "JPG", 88):
        sys.exit("Speichern fehlgeschlagen")
    del app


main()
