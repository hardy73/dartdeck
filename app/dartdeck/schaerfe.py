"""Schaerfe messen, fuer „Kameras scharfstellen“. Nur Qt, ohne Zusatzpakete.

An Bildern echter Boardkameras verglichen: Die Energie der Helligkeitsspruenge (Tenengrad) in voller Aufloesung faellt schon
bei einem Bildpunkt Unschaerfe um ein Fuenftel, rauscht um 0,2 % und wird auch bei starker Unschaerfe noch kleiner. Laplace
ist nah am Ziel empfindlicher, weit weg davon aber blind. Geteilt durch die Helligkeit stoert wechselndes Licht kaum."""
import math
from statistics import median

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QImage, QPainter

BOARD, SHEET = 170, 100                    # Umkreis der Messung in mm: Doppelring, Testblatt A4
LOW, RISE, NEAR = .86, .94, .96            # Anteile vom Bestwert: klar darunter, etwas darunter, fast oben
TOP = .97                                  # so nah am Bestwert lohnt kein weiteres Stueck
GOOD, CLOSE = .88, .75                     # ab GOOD ist im kleineren Bild von Autodarts kein Unterschied mehr zu sehen
ACROSS, DOWN = 8, 2                        # Felder je Zone: Finger verdecken nur einige davon
CELLS = 6                                  # Helligkeitswerte je Feld und Richtung, daran faellt eine Hand auf
STEADY = 5                                 # so viele ruhige Bilder nacheinander sind eine Messung
SQUARE = bytes(i * i & 255 for i in range(256)), bytes(i * i >> 8 for i in range(256))


# ---------------------------------------------------------------- Wo gemessen wird
def _inverse(m):
    a, b, c, d, e, f, g, h, i = m
    return [e * i - f * h, c * h - b * i, b * f - c * e, f * g - d * i, a * i - c * g, c * d - a * f,
            d * h - e * g, b * g - a * h, a * e - b * d]


def _through(m, x, y):
    w = m[6] * x + m[7] * y + m[8]
    return (m[0] * x + m[1] * y + m[2]) / w, (m[3] * x + m[4] * y + m[5]) / w


def zones(width, height, found, radius=BOARD):
    """[hinten, Mitte, vorn] als QRect. found = kamera.homography(); ohne gilt der uebliche Ausschnitt."""
    box = None
    if found and abs(found[0] / found[1] - width / height) < .02:
        try:
            back, k = _inverse(found[2]), width / found[0]
            ring = [_through(back, 500 + 2 * radius * math.cos(t / 16 * math.pi), 500 + 2 * radius * math.sin(t / 16 * math.pi))
                    for t in range(32)]
            box = QRectF(min(p[0] for p in ring) * k, min(p[1] for p in ring) * k, 0, 0)
            box.setRight(max(p[0] for p in ring) * k)
            box.setBottom(max(p[1] for p in ring) * k)
            if not (box.width() > width * .15 and box.height() > height * .1 and box.left() > -width * .2 and
                    box.right() < width * 1.2 and box.top() > -height * .2 and box.bottom() < height * 1.2):
                box = None                 # verrutschte Kalibrierung
        except ZeroDivisionError:
            box = None
    if box is None:
        part = radius / BOARD
        box = QRectF(width * (.5 - .34 * part), height * (.6 - .27 * part), width * .68 * part, height * .54 * part)
    out = []
    for top, bottom in ((.02, .30), (.36, .64), (.70, .98)):
        r = QRectF(box.left() + box.width() * .15, box.top() + box.height() * top, box.width() * .7,
                   box.height() * (bottom - top)).toRect().intersected(QRect(0, 0, width, height))
        r.setWidth(max(8, r.width() // 4 * 4))          # Zeilen ohne Fuellbytes
        out.append(r)
    return out


# ---------------------------------------------------------------- Messen
def gray(image, rect):
    return image.copy(rect).convertToFormat(QImage.Format_Grayscale8)


def _jumps(g, dx, dy):
    """Unterschied jedes Bildpunkts zum uebernaechsten"""
    w, h = g.width() - dx, g.height() - dy
    a = g.copy(QRect(0, 0, w, h))
    p = QPainter(a)
    p.setCompositionMode(QPainter.CompositionMode_Difference)
    p.drawImage(0, 0, g, dx, dy, w, h)
    p.end()
    return a


def _bytes(g, rect):
    """Bildpunkte eines Ausschnitts; dessen Breite muss durch 4 teilbar sein, sonst haengen Fuellbytes an den Zeilen."""
    return bytes(g.copy(rect).constBits())


def look(g):
    """Eine Zone (grau) in Feldern: [(Schaerfe-Energie, [Helligkeiten])]. Qt und bytes rechnen, Python fasst zusammen."""
    beside, below = _jumps(g, 2, 0), _jumps(g, 0, 2)
    w, h = g.width() // ACROSS // 4 * 4 - 4, g.height() // DOWN - 2
    small = g.scaled(ACROSS * CELLS, DOWN * CELLS, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    small = small.convertToFormat(QImage.Format_Grayscale8)
    line, light = small.bytesPerLine(), bytes(small.constBits())
    out = []
    for row in range(DOWN):
        for col in range(ACROSS):
            rect = QRect(col * (w + 4), row * (h + 2), w, h)
            energy = 0
            for jumps in (beside, below):
                data = _bytes(jumps, rect)
                energy += sum(data.translate(SQUARE[0])) + 256 * sum(data.translate(SQUARE[1]))
            mean = max(1, sum(_bytes(g, rect)) / (w * h))
            out.append((energy / (w * h) / mean ** 2,
                        [light[(row * CELLS + y) * line + col * CELLS + x] for y in range(CELLS) for x in range(CELLS)]))
    return out


class Eye:
    """Macht aus den Feldern Werte je Zone und merkt, ob eine Hand im Bild ist oder die Kamera noch wackelt.

    Das erste ruhige Bild ist der Vergleich: Felder, die ploetzlich anders hell sind, verdeckt eine Hand. Sie zaehlen nicht."""

    def __init__(self):
        self.first, self.before, self.calm, self.strange, self.recent = None, None, 0, 0, []
        self.state = "first"               # first | hand | moving | steady
        self.fresh = False                 # gerade eben zur Ruhe gekommen: das ist eine neue Messung

    def add(self, zones):
        """zones = [look(Zone), …]; Ergebnis: Werte je Zone oder None, wenn zu viel verdeckt ist."""
        self.fresh = False
        light = [v for zone in zones for _, cells in zone for v in cells]
        energy = [[e for e, _ in zone] for zone in zones]
        still = self.before is not None and self._quiet(light, energy)
        self.before = light, energy
        self.calm = self.calm + 1 if still else 0
        if self.first is None:
            if self.calm >= STEADY:
                self.first = zones
            return None
        hidden = [[self._hidden(now[1], then[1]) for now, then in zip(zone, first)] for zone, first in zip(zones, self.first)]
        share = sum(map(sum, hidden)) / sum(map(len, hidden))
        self.strange = self.strange + 1 if share > .1 and self.calm else 0
        if self.strange >= 40:             # seit Sekunden voellig ruhig: keine Hand, die Kamera steht jetzt anders
            old = self.first               # der Massstab der Schaerfe bleibt, nur die Helligkeiten sind neu
            self.first = [[(a[0], b[1]) for a, b in zip(x, y)] for x, y in zip(old, zones)]
            self.strange = 0
        values = []
        for now, then, cover in zip(energy, self.first, hidden):
            free = [(e, t[0]) for e, t, c in zip(now, then, cover) if not c]
            if len(free) * 2 < len(now):
                values = None
                break
            values.append(math.sqrt(sum(e for e, _ in free) / sum(t for _, t in free)))
        old = self.state
        self.state = "hand" if share > .1 else "steady" if self.calm >= STEADY else "moving"
        self.fresh = self.state == "steady" and old != "steady"
        if values is None:
            self.recent = []
            return None
        self.recent = [*self.recent[-5:], values]
        if self.state == "steady":
            return values
        # Wackeln macht nur unschaerfer, nie schaerfer: der zweitbeste der letzten Werte kommt der Wahrheit am naechsten
        return [sorted(v[i] for v in self.recent)[-2 if len(self.recent) > 1 else -1] for i in range(len(values))]

    def _quiet(self, light, energy):
        lights, energies = self.before
        if sum(abs(a - b) for a, b in zip(light, lights)) / len(light) > 1.2:
            return False
        return all(abs(sum(a) - sum(b)) <= .04 * sum(b) for a, b in zip(energy, energies))

    @staticmethod
    def _hidden(now, then):
        """Anders hell? Unschaerfe und ein leicht verschobener Arm aendern nur wenig, eine Hand viel."""
        return sum(abs(a - b) for a, b in zip(now, then)) / len(now) > 12 + .22 * sum(then) / len(then)


def bright(g):
    """Anteil ueberstrahlter Bildpunkte"""
    data = bytes(g.constBits())
    return sum(data.count(i) for i in range(250, 256)) / len(data)


class Search:
    """Fuehrt zum schaerfsten Punkt. Der steht fest, wenn es auf beiden Seiten davon unschaerfer war.

    Richtungen kennt DartDeck nur aus dem Verlauf: Wird es schlechter und fehlt noch die andere Seite, muss man umkehren."""

    def __init__(self, count=3):
        self.rests, self.now = [], None    # Messungen in Ruhe, eine je Drehung; now = letzter Wert
        self.best, self.top, self.done = [0.0] * count, 1.0, False
        self.hint = "start"                # start | on | wrong | good | more | back | near | far
        self.since, self.missed, self.peak = 0, 0, 0.0
        self.rising = self.over = self.blind = self.asked = False  # blind = Umkehr nur, weil nichts zu sehen war
        self.turned, self.patience = 0, 4  # Messung der letzten Umkehr; so lange darf danach nichts zu sehen sein

    def rest(self, values):
        """Eine Messung in Ruhe, nach dem Drehen."""
        self.rests.append(tuple(values))
        self.now = self.rests[-1]
        if not self.done:
            self.best = [max(v) for v in zip(*self.rests)]
            self.done = all(self._side(i) == 3 for i in range(len(self.best)))
            if self.done:
                self.since = len(self.rests) - 1
        if self.done:
            self._goal()
        self.hint = self._hint()

    def add(self, values):
        """Weiter in Ruhe, nichts gedreht: nur die Anzeige folgt."""
        self.now = tuple(values)

    def _side(self, i):
        """Wie viel vom Gipfel einer Zone bekannt ist: 0 nichts, 1 war darunter, 2 von dort hinauf, 3 und wieder hinunter"""
        state, best = 0, self.best[i]
        for v in self.rests:
            part = v[i] / best
            if state == 2 and part <= LOW:
                return 3
            if state < 2 and part <= RISE:
                state = 1
            elif state == 1 and part >= NEAR:
                state = 2
        return state

    def _goal(self):
        """Bestwerte nachfuehren. Dreimal darueber gedreht und nie hingekommen: Dann war der alte Bestwert falsch."""
        self.best = [max(b, v) for b, v in zip(self.best, self.now)]
        self.top = max(self.balance(v) for v in self.rests)
        if len(self.rests) - 1 == self.since:
            return
        trend = self.trend()
        if trend > 0:
            self.rising = True
        self.peak = max(self.peak, self.balance(self.now)) if trend >= 0 else self.peak
        if trend < 0 and self.rising:      # ueber einen Gipfel hinweg
            self.missed = self.missed + 1 if self.peak < GOOD * self.top else 0
            self.rising, self.peak = False, 0.0
            if self.missed >= 3:
                self.rests, self.missed, self.since = self.rests[self.since:], 0, 0
                self.best = [max(v) for v in zip(*self.rests)]
                self.top = max(self.balance(v) for v in self.rests)

    def balance(self, values):
        """Die schwaechste Zone zaehlt: hinten und vorn sind nie gleichzeitig ganz scharf."""
        return min(v / b for v, b in zip(values, self.best))

    def total(self, values):
        return sum(v / b for v, b in zip(values, self.best)) / len(values)

    @property
    def percent(self):
        """Anteil vom besten Ausgleich, None = noch unbekannt"""
        return min(1.0, self.balance(self.now) / self.top) if self.done else None

    def trend(self):
        """-1 schlechter, 0 gleich, 1 besser als bei der Messung davor"""
        if len(self.rests) < 2:
            return 0
        value = self.balance if self.done else self.total
        now, before = value(self.rests[-1]), value(self.rests[-2])
        return 0 if abs(now - before) < .02 * before else 1 if now > before else -1

    def _same(self):
        """Dieselbe Stelle wie bei der Messung davor? Ohne Drehen schwankt es um etwa ein halbes Prozent."""
        return len(self.rests) > 1 and all(abs(a - b) < .012 * b for a, b in zip(self.rests[-1], self.rests[-2]))

    def _hint(self):
        trend = self.trend()
        if self._same() and (self.hint == "back" or self.hint == "wrong" and not self.blind):
            return self.hint               # nur die Hand war im Bild, umgekehrt ist noch niemand
        if self._same() and self.hint == "more" and not self.asked:
            self.asked = True              # einmal nachhaken: am Gipfel aendert auch ein Dreh kaum etwas
            return "more"
        self.asked = False
        if self.done:
            part = self.percent
            if part >= GOOD:               # im Steigen: der beste Punkt kann noch ein kleines Stueck weiter liegen
                if self.hint == "more" and trend == 0 and part < TOP:
                    return "more"          # es geht noch besser
                return "more" if trend > 0 and not self.over else "good"
            if trend < 0 and self.since < len(self.rests) - 1:
                self.over = True           # auf dem Rueckweg darueber hinaus: jetzt ist der Gipfel genau bekannt
            if trend < 0 or self.since == len(self.rests) - 1:
                return "back"
            return "near" if part >= CLOSE else "far"
        total = [self.total(v) for v in self.rests]
        way = total[self.turned:]          # seit der letzten Umkehr
        if len(way) > self.patience and way[-1] < way[0] * 1.02 and max(way) < way[0] * 1.04:
            # weit weg vom scharfen Punkt aendert sich kaum etwas: dann eben die andere Richtung, und laenger
            self.turned, self.patience, self.blind = len(total) - 1, self.patience * 2 + 1, True
            return "wrong"
        if len(total) < 2 or trend == 0:
            # nichts zu sehen: der Rat bleibt. Nur umkehren soll man nicht zweimal
            return "on" if self.hint == "wrong" else self.hint
        if trend > 0:
            return "on"
        if total[-1] < .93 * max(total) and any(self._side(i) < 2 for i in range(len(self.best))):
            self.turned, self.blind = len(total) - 1, False
            return "wrong"                 # es faellt, und von der anderen Seite fehlt noch etwas
        return self.hint if self.hint == "wrong" else "on"


# ---------------------------------------------------------------- Kante auf dem Testblatt
def edge_width(g, spot, side=56):
    """Breite des Uebergangs von Schwarz nach Weiss (10 bis 90 %) in Bildpunkten, None = hier ist keine gerade Kante.

    Wie bei der Messung nach ISO 12233 liegt die Kante schraeg: Jede Zeile trifft sie an einer anderen Stelle, zusammen
    ergibt das eine Kurve, die feiner ist als die Bildpunkte."""
    x0, y0 = int(spot[0] - side / 2), int(spot[1] - side / 2)
    if x0 < 0 or y0 < 0 or x0 + side > g.width() or y0 + side > g.height():
        return None
    line, data = g.bytesPerLine(), bytes(g.constBits())
    rows = [data[(y0 + y) * line + x0:(y0 + y) * line + x0 + side] for y in range(side)]
    across = sum(abs(r[x + 1] - r[x]) for r in rows for x in range(side - 1))
    down = sum(abs(rows[y + 1][x] - rows[y][x]) for y in range(side - 1) for x in range(side))
    if down > across:
        rows = [bytes(r[x] for r in rows) for x in range(side)]
    dark, light = _ends(rows)
    if light - dark < 50 or light > 249:
        return None
    middle, points = (dark + light) / 2, []
    rising = sum(r[-1] for r in rows) > sum(r[0] for r in rows)
    for y, r in enumerate(rows):           # wo jede Zeile die Mitte zwischen Schwarz und Weiss kreuzt
        cross = [x + (middle - r[x]) / (r[x + 1] - r[x]) for x in range(side - 1)
                 if (r[x] < middle <= r[x + 1] if rising else r[x] >= middle > r[x + 1])]
        if len(cross) != 1:
            return None
        points.append((y, cross[0]))
    n, sy = len(points), sum(p[0] for p in points) / len(points)
    sx = sum(p[1] for p in points) / n
    slope = sum((y - sy) * (x - sx) for y, x in points) / sum((y - sy) ** 2 for y, _ in points)
    if max(abs(x - sx - slope * (y - sy)) for y, x in points) > 1.5:
        return None                        # krumm: Draht, Zahl oder Ecke
    level = 1 / math.hypot(1, slope)
    bins = {}
    for y, r in enumerate(rows):
        for x, v in enumerate(r):
            away = (x - sx - slope * (y - sy)) * level * (1 if rising else -1)
            bins.setdefault(round(away * 4), []).append(v)
    reach = min(-min(bins), max(bins))
    curve = [(k / 4, sum(bins[k]) / len(bins[k])) for k in sorted(bins) if abs(k) <= reach]
    fifth = max(3, len(curve) // 6)
    low, high = sum(v for _, v in curve[:fifth]) / fifth, sum(v for _, v in curve[-fifth:]) / fifth

    def at(part):
        goal = low + (high - low) * part
        best = None
        for (xa, a), (xb, b) in zip(curve, curve[1:]):
            if a < goal <= b and (best is None or abs(xa) < abs(best)):
                best = xa + (goal - a) / (b - a) * (xb - xa)
        return best
    first, last = at(.1), at(.9)
    return last - first if first is not None and last is not None and last > first else None


def _ends(rows):
    """Helligkeit der dunklen und der hellen Seite"""
    left = sorted(v for r in rows for v in r[:8])
    right = sorted(v for r in rows for v in r[-8:])
    a, b = left[len(left) // 2], right[len(right) // 2]
    return min(a, b), max(a, b)


def edges(g):
    """Mittlere Kantenbreite in einer Zone des Testblatts, None = kein Testblatt zu sehen."""
    step = 8
    small = g.scaled(max(1, g.width() // step), max(1, g.height() // step))
    small = small.convertToFormat(QImage.Format_Grayscale8)
    w, h, line, data = small.width(), small.height(), small.bytesPerLine(), bytes(small.constBits())
    spots = []
    for y in range(4, h - 4):
        for x in range(4, w - 4):
            i = y * line + x
            gx, gy = abs(data[i + 1] - data[i - 1]), abs(data[i + line] - data[i - line])
            if max(gx, gy) > 60 and max(gx, gy) > 2 * min(gx, gy):
                spots.append((max(gx, gy), x, y))
    spots.sort(reverse=True)
    used, widths = [], []
    for _, x, y in spots:
        if any(abs(x - a) < 5 and abs(y - b) < 5 for a, b in used):
            continue
        used.append((x, y))
        if (value := edge_width(g, ((x + .5) * step, (y + .5) * step))) is not None:
            widths.append(value)
        if len(widths) >= 8 or len(used) >= 60:
            break
    return median(widths) if len(widths) >= 2 else None
