"""Zeichnet das Dartboard fuer den Hintergrund: Farben und Aufdruck wie in DartBridge, Sisal und Licht aus board-licht.jpg.

Masse in mm wie in DartBridge: Double aussen 170, Aufdruck 184,5, Zahlenring 220, Rand 226. Laeuft auch ausserhalb des
Hauptfadens, deshalb nur QImage und QRawFont, kein QPixmap.
"""
import base64
import hashlib
import json
import math
import threading
import urllib.request

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen, QRadialGradient,
                           QRawFont, QTransform)

from . import core, designs
from .sprache import tr

DESIGNS = {                                # dieselben wie in DartBridge
    "light": (tr("Light"), "#0c0c0c", "#151515", "#e6d9bb", "#d3322b", "#1d9a4b", "#a9adb2", "#f2f2f2", "#8d9297"),
    "dark": (tr("Dark"), "#0b0b0b", "#111111", "#3b3b3d", "#e14a2c", "#1f9d57", "#6c7176", "#9a9ea3", "#73777c"),
    "gold": (tr("Dark Gold"), "#0b0b0b", "#111111", "#3b3b3d", "#e14a2c", "#1f9d57", "#d4af37", "#d4af37", "#d4af37"),
    "ocean": (tr("Ocean"), "#07121f", "#0f2a47", "#dfe7ee", "#1f6fd1", "#17b0b8", "#9db0c2", "#dfe7ee", "#7f96ad"),
    "royal": (tr("Royal"), "#0d0b08", "#17140f", "#c9a86a", "#8e1f2b", "#1f5a43", "#b08d4a", "#d4af37", "#a08a5c"),
    "neon": (tr("Neon"), "#08060f", "#120d22", "#2c2248", "#ff2e88", "#19d3c5", "#6a55a8", "#b79cff", "#8a78c0"),
    "retro": (tr("Retro"), "#2a1a12", "#3a2418", "#f0dcb4", "#c8502b", "#5f7f3a", "#c9b48c", "#f0dcb4", "#a58a68"),
    "pink": (tr("Pink"), "#1d0714", "#43102d", "#ffd9e8", "#ff4fa3", "#b01465", "#f0a9c8", "#ff8fc2", "#cf7ba4"),
    "lime": (tr("Lime"), "#07120b", "#0f3a22", "#f2cf2b", "#ffe45c", "#35a83b", "#c9d98a", "#f2cf2b", "#8fae57")}
PARTS = ("surround", "dark", "light", "red", "green", "wire", "ring", "print")
REAL = {"#0c0c0c": "#141414", "#151515": "#1b1a18", "#e6d9bb": "#d8c596", "#d3322b": "#b52a22", "#1d9a4b": "#11723c",
        "#0b0b0b": "#131313", "#111111": "#181817"}      # Bildschirmfarbe -> Farbe von Sisal; sonst siehe real()
FONTS = {"sg": .17, "osw": .12, "cp": .15, "lb": .12, "pac": 0, "rig": .1}       # Abstand der Buchstaben in em
ONE = ("pac", "rig")                       # gibt es nur in einer Staerke
STICKS = {                               # Ansatz der Stege je Ziffer 0-9 in em: oben x, y, unten x, y; dieselbe Tabelle wie in DartBridge
        "sg7": ((0.001, 0.713, 0, -0.013), (0.037, 0.7, 0.097, 0), (0.005, 0.713, -0.001, 0), (-0.004, 0.7, -0.001,
             -0.013), (0.055, 0.7, 0.116, 0), (-0.001, 0.7, 0.002, -0.013), (0.01, 0.713, 0.004, -0.013), (0.001, 0.7,
             -0.081, 0), (0, 0.713, 0, -0.013), (-0.004, 0.713, -0.01, -0.013)),
        "sg4": ((0, 0.713, 0, -0.013), (0.043, 0.7, 0.089, 0), (0.008, 0.713, -0.001, 0), (0.002, 0.7, 0.002, -0.013),
             (0.078, 0.7, 0.125, 0), (0.002, 0.7, 0.001, -0.013), (0.008, 0.713, 0.004, -0.013), (0.001, 0.7, -0.089,
             0), (0, 0.713, 0, -0.013), (-0.003, 0.713, -0.007, -0.013)),
        "osw7": ((-0.001, 0.822, -0.001, -0.015), (0.018, 0.81, 0.024, 0), (0.011, 0.822, -0.004, 0), (0.004, 0.822,
             0.002, -0.015), (0.064, 0.81, 0.09, 0), (-0.003, 0.81, 0, -0.015), (0.008, 0.822, 0.009, -0.012),
             (-0.008, 0.81, -0.064, 0), (-0.001, 0.822, 0, -0.013), (-0.006, 0.822, -0.01, -0.012)),
        "osw4": ((0.001, 0.817, 0.001, -0.008), (0.03, 0.81, 0.036, 0), (0.009, 0.817, -0.006, 0), (0.001, 0.817,
             -0.002, -0.008), (0.064, 0.81, 0.084, 0), (0.001, 0.81, 0.001, -0.008), (0.011, 0.817, 0.007, -0.008),
             (-0.009, 0.81, -0.041, 0), (0, 0.817, 0.001, -0.008), (-0.008, 0.817, -0.012, -0.008)),
        "cp7": ((0, 0.7, 0, 0), (0.034, 0.7, 0.053, 0), (-0.002, 0.7, 0.001, 0), (-0.004, 0.7, -0.007, 0), (0.1, 0.7,
             0.126, 0), (-0.002, 0.7, 0, 0), (0.003, 0.7, 0.005, 0), (-0.01, 0.7, -0.099, 0), (0, 0.7, 0, 0), (-0.003,
             0.7, 0.002, 0)),
        "cp4": ((-0.001, 0.7, -0.001, 0), (0.026, 0.7, 0.056, 0), (-0.002, 0.7, 0.002, 0), (-0.004, 0.7, -0.007, 0),
             (0.095, 0.7, 0.129, 0), (-0.002, 0.7, 0.001, 0), (0.004, 0.7, 0.005, 0), (-0.01, 0.7, -0.089, 0), (0.001,
             0.7, 0.001, 0), (-0.002, 0.7, 0.003, 0)),
        "lb7": ((-0.001, 0.78, -0.002, -0.01), (-0.011, 0.758, 0.005, 0), (-0.003, 0.78, -0.022, 0), (-0.013, 0.78,
             -0.017, -0.01), (0.076, 0.78, 0.058, 0), (0.068, 0.762, -0.067, -0.01), (0.065, 0.78, 0.007, -0.01),
             (0.016, 0.77, -0.092, -0.01), (-0.001, 0.78, -0.004, -0.01), (-0.007, 0.78, -0.065, -0.01)),
        "lb4": ((0, 0.78, 0.001, -0.01), (-0.018, 0.758, 0.004, 0), (-0.003, 0.782, -0.02, 0), (-0.012, 0.78, -0.017,
             -0.01), (0.082, 0.78, 0.047, 0), (0.067, 0.762, -0.063, -0.01), (0.061, 0.78, 0.005, -0.01), (0.019,
             0.77, -0.097, -0.01), (0, 0.78, -0.006, -0.01), (-0.005, 0.78, -0.06, -0.01)),
        "pac4": ((0.031, 0.583, -0.015, -0.005), (0.035, 0.577, 0.01, -0.005), (0.025, 0.583, -0.001, 0.005), (0.027,
             0.583, -0.018, -0.005), (-0.02, 0.583, 0.091, -0.015), (0.033, 0.583, -0.011, -0.005), (0.055, 0.583,
             -0.004, -0.005), (0.037, 0.568, -0.059, -0.005), (0.037, 0.583, -0.008, -0.005), (0.018, 0.583, -0.042,
             -0.005)),
        "rig4": ((0, 0.71, 0.001, -0.01), (-0.016, 0.7, 0.019, 0), (-0.029, 0.7, -0.006, 0), (-0.046, 0.7, -0.047, 0),
             (-0.144, 0.7, 0.133, 0), (0.011, 0.7, -0.041, 0), (-0.024, 0.7, 0.005, -0.02), (0.004, 0.7, -0.046, 0),
             (0, 0.722, 0, -0.018), (-0.006, 0.72, 0.024, 0))}
ORDER = (20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5)
RINGS = (6.35, 15.9, 99, 107, 162, 170)
SIZE, HALF = 2000, 262.0                   # Bild in Bildpunkten, halbe Breite in mm
MIDDLE, INNER, OUTER = 184.5, 171.5, 198.5               # Aufdruck: Mitte und erlaubter Streifen
BACK = "#0c0f14"                           # wie ui.BACK
FOLDER = core.DATA / "hintergrund"
FORM = 2                                   # hochzaehlen, wenn sich das Zeichnen aendert: alte Bilder gelten dann nicht mehr


def real(color):
    """Leuchtende Bildschirmfarbe so gedaempft, wie sie auf Sisal aussieht."""
    if color in REAL:
        return QColor(REAL[color])
    c = QColor(color)
    return QColor(*(round(max(16, v) * .87) for v in (c.red(), c.green(), c.blue())))


# ---------------------------------------------------------------- Design
def _hex(value):
    value = str(value or "").lower()
    return value if len(value) == 7 and value[0] == "#" and all(x in "0123456789abcdef" for x in value[1:]) else ""


def _num(value, low, high, default):
    return max(low, min(high, float(value))) if isinstance(value, (int, float)) and math.isfinite(value) else default


def preset(key):
    """Eins der fertigen Designs, mit DARTDECK und seinem Namen als Aufdruck."""
    key = key if key in DESIGNS else "light"
    d = dict(zip(PARTS, DESIGNS[key][1:]))
    slots = [{"text": t, "size": s, "font": "sg", "bold": True, "italic": False, "outline": False}
             for t, s in (("DARTDECK", 9.5), (DESIGNS[key][0].upper(), 8))]
    return {**d, "num": d["ring"], "slots": slots, "nfont": ("sg", True, False, False)}


def own(board, rename=False):
    """Design aus DartBridge (config.board) oder aus designs.py, streng gelesen. rename: den Namen ersetzen, den
    DartBridge von sich aus aufdruckt"""
    if not isinstance(board, dict):
        board = {}
    d = preset(board.get("d"))
    mine = board.get("own") if isinstance(board.get("own"), dict) else {}
    d.update({k: c for k in PARTS[:6] if (c := _hex(mine.get(k)))})
    d["num"] = d["ring"]
    if ring := _hex(board.get("ring")):
        d["num"] = d["ring"] = ring
    if board.get("split"):
        d["num"] = _hex(board.get("num")) or dict(zip(PARTS, DESIGNS.get(board.get("d"), DESIGNS["light"])[1:]))["ring"]
    for n, slot in enumerate(d["slots"], 1):
        get = lambda k, n=n: board.get(f"{k}{n}", board.get(k))
        text = board.get("name" if n == 1 else "sub")
        if text is not None:
            slot["text"] = str(text).strip()[:24 if n == 1 else 16]
        if rename and slot["text"] == "DARTBRIDGE":
            slot["text"] = "DARTDECK"
        slot["size"] = _num(board.get(f"size{n}"), 5, 20, slot["size"])
        if get("font") in FONTS:
            slot["font"] = get("font")
        slot.update(bold=get("bold") is not False, italic=bool(get("italic")), outline=bool(get("outline")))
        if board.get(f"kind{n}") == "logo":
            o = board.get(f"l{n}") if isinstance(board.get(f"l{n}"), dict) else {}
            slot["logo"] = {"id": int(_num(board.get(f"lv{n}"), 0, 1e15, 0)), "size": _num(o.get("size"), 20, 100, 65),
                            "rot": _num(o.get("rot"), -180, 180, 0), "rad": _num(o.get("rad"), -8, 8, 0),
                            "side": _num(o.get("side"), -20, 20, 0),
                            "color": (_hex(o.get("col")) or "#e6d9bb") if o.get("mono") else ""}
    d["nfont"] = (board.get("nfont") if board.get("nfont") in FONTS else "sg", board.get("nbold") is not False,
                  bool(board.get("nitalic")), bool(board.get("noutline")))
    return d


def _json(cfg, path):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(cfg.dartbridge.rstrip("/") + path,
                                                                               timeout=3) as r:
            return json.loads(r.read(4 << 20))
    except (OSError, ValueError):
        return None


def _bridge(cfg):
    answer = _json(cfg, "/api/status")
    conf = answer.get("config") if isinstance(answer, dict) else None
    return conf.get("board") or {} if isinstance(conf, dict) else None


def bridge(cfg):
    """Das Design, das gerade in DartBridge eingestellt ist, None = nicht erreichbar."""
    board = _bridge(cfg)
    return None if board is None else own(board, True)


def bridge_style(cfg):
    """Dasselbe im Format von designs.py zum Weiterbearbeiten; holt auch die Logos."""
    board = _bridge(cfg)
    if board is None:
        return None
    st = designs.clean({"name": "DARTDECK"} | board)
    if st["name"].strip() == "DARTBRIDGE":
        st["name"] = "DARTDECK"
    logos_of(cfg, own(st))
    return st


def current(cfg):
    """Design laut Einstellungen. Ist DartBridge nicht erreichbar, None: Dann bleibt das letzte Bild."""
    if cfg.board == "mine":
        return own(designs.Designs().now)
    d = bridge(cfg) if cfg.board == "own" else preset(cfg.board)
    return d or (None if cfg.board_file else preset("light"))     # beim ersten Start laeuft DartBridge vielleicht noch nicht


def logo(cfg, n, slot):
    """Eigenes Logo, von hier oder aus DartBridge, sonst ihr Zeichen; ohne leeren Rand. cfg None = nur hier nachsehen"""
    ident = slot["logo"]["id"]
    answer = None
    if ident:
        try:
            answer = json.loads(designs.logo_file(ident).read_text())
        except (OSError, ValueError):
            answer = cfg and (_json(cfg, f"/api/board/logo?id={ident}") or _json(cfg, f"/api/board/logo?n={n}"))
            if isinstance(answer, dict) and answer.get("cut"):      # aufheben: DartBridge ist nicht immer da
                designs.write(designs.logo_file(ident), json.dumps(answer))
    img = trimmed(picture_of(answer.get("cut") if isinstance(answer, dict) else ""))
    return standard_logo() if img.isNull() else img


def picture_of(data):
    """Bild aus einer data:-Adresse"""
    data = str(data or "")
    if data.startswith("data:image/"):
        try:
            return QImage.fromData(base64.b64decode(data.partition(",")[2]))
        except ValueError:
            pass
    return QImage()


def trimmed(img):
    """Ohne leeren Rand, damit die Groesse zum sichtbaren Teil passt. Leeres Bild, wenn nichts zu sehen ist."""
    if img.isNull():
        return img
    alpha = img.convertToFormat(QImage.Format_Alpha8)
    rows, step = bytes(alpha.constBits()), alpha.bytesPerLine()
    seen = bytes(int(v > 12) for v in range(256))
    lines = [rows[y * step:y * step + alpha.width()].translate(seen) for y in range(alpha.height())]
    used = [y for y, line in enumerate(lines) if 1 in line]
    if not used:
        return QImage()
    left = min(lines[y].index(1) for y in used)
    right = max(lines[y].rindex(1) for y in used)
    return img.copy(QRect(left, used[0], right - left + 1, used[-1] - used[0] + 1))


def standard_logo():
    """Zeichen von DartBridge"""
    img = QImage(460, 480, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(10, 10)
    p.translate(-8, -8)
    green = QColor("#2fbf71")
    p.setPen(Qt.NoPen)
    p.setBrush(green)
    p.drawRoundedRect(QRectF(8, 8, 9, 48), 1.5, 1.5)
    p.drawEllipse(QPointF(30, 32), 5.5, 5.5)
    path = QPainterPath(QPointF(23, 12.5))
    path.lineTo(30, 12.5)
    path.arcTo(QRectF(10.5, 12.5, 39, 39), 90, -180)
    path.lineTo(23, 51.5)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(green, 9, Qt.SolidLine, Qt.FlatCap))
    p.drawPath(path)
    p.end()
    return img


# ---------------------------------------------------------------- Schrift als Umriss
class Letters:
    """Buchstaben einer Schrift, Einheit em, Grundlinie bei 0."""

    def __init__(self, key, bold):
        name = key + ("7" if bold and key not in ONE else "4")
        folder = core.HERE / "schriften"
        self.fonts = [QRawFont(str(folder / f"{name}{x}.ttf"), 100) for x in ("", "x")]
        self.cap = -self.glyph("H")[0].boundingRect().top()

    def glyph(self, char):
        """(Umriss, Breite)"""
        for font in self.fonts:
            if font.isValid() and font.supportsCharacter(ord(char)):
                index = font.glyphIndexesForString(char)
                path, width = font.pathForGlyph(index[0]), font.advancesForGlyphIndexes(index)[0].x()
                break
        else:                              # andere Schriften: was der Rechner hat
            font = QRawFont.fromFont(QFont("sans-serif", 100))
            index = font.glyphIndexesForString(char)
            if not index:
                return QPainterPath(), .3
            k = 100 / font.pixelSize()
            path, width = _turned(font.pathForGlyph(index[0]), scale=k), font.advancesForGlyphIndexes(index)[0].x() * k
        return _turned(path, scale=.01), width / 100


_here = threading.local()


def letters_of(key, bold):
    """Schriften nur einmal je Faden laden: QRawFont darf nicht in einem anderen benutzt werden."""
    if not hasattr(_here, "letters"):
        _here.letters = {}
    if (key, bold) not in _here.letters:
        _here.letters[key, bold] = Letters(key, bold)
    return _here.letters[key, bold]


def _turned(path, dx=0.0, dy=0.0, scale=1.0, angle=0.0, slant=False):
    t = QTransform()
    t.rotate(angle)
    t.translate(dx, dy)
    t.scale(scale, scale)
    if slant:
        t.shear(-.21, 0)
    return t.map(path)


def _thicker(path, width):
    pen = QPainterPathStroker()
    pen.setWidth(width)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen.createStroke(path)


# ---------------------------------------------------------------- Aufdruck
def _text_slot(slot):
    if not slot["text"]:
        return None
    letters, gap = letters_of(slot["font"], slot["bold"]), FONTS[slot["font"]]
    glyphs = [letters.glyph(c) for c in slot["text"]]
    boxes = [g.boundingRect() for g, _ in glyphs if not g.isEmpty()]
    if not boxes:
        return None
    up, down = max(-b.top() for b in boxes), max(b.bottom() for b in boxes)
    size = min(slot["size"], (OUTER - MIDDLE) / max(.1, up - letters.cap / 2),
               (MIDDLE - INNER) / max(.1, down + letters.cap / 2))
    return {"glyphs": glyphs, "gap": gap, "cap": letters.cap, "size": size, "slot": slot,
            "w": (sum(w for _, w in glyphs) + gap * (len(glyphs) - 1)) * size}


def _logo_slot(slot, img):
    """So gross, wie das gedrehte Bild in den Streifen passt."""
    o, w, h = slot["logo"], img.width(), img.height()
    a, r0 = math.radians(o["rot"]), MIDDLE + .5 + o["rad"]

    def fits(s):
        p = [(x * w * s / 2 * math.cos(a) - y * h * s / 2 * math.sin(a),
              x * w * s / 2 * math.sin(a) + y * h * s / 2 * math.cos(a) - r0) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for (x, y), (x2, y2) in zip(p, p[1:] + p[:1]):
            dx, dy = x2 - x, y2 - y
            t = max(0, min(1, -(x * dx + y * dy) / (dx * dx + dy * dy or 1)))
            if math.hypot(x, y) > OUTER or math.hypot(x + t * dx, y + t * dy) < INNER:
                return False
        return True
    low, high = 0.0, 200 / max(w, h)
    for _ in range(24):
        q = (low + high) / 2
        low, high = (q, high) if fits(q) else (low, q)
    s = low * o["size"] / 100
    return {"logo": o, "img": img, "s": s, "w": (abs(w * math.cos(a)) + abs(h * math.sin(a))) * s}


def prints(d, logos):
    """Teile des Aufdrucks: fuenfmal der erste Platz, dazwischen der zweite; zu Breites wird verkleinert.
    [("text", erster Winkel, Umriss, Rand oder None, nur Umriss?) oder ("logo", erster Winkel, Bild, QTransform, Farbe)];
    ein Logo liegt mit seiner Mitte bei 0"""
    parts = [_logo_slot(s, logos[n]) if s.get("logo") else _text_slot(s) for n, s in enumerate(d["slots"])]
    both = all(parts)
    total = sum(x["w"] for x in parts if x) / (2 if both else 1)
    k = min(1, (MIDDLE * math.radians(36 if both else 72) - 8) / max(1, total))
    out = []
    for n, part in enumerate(parts):
        if not part:
            continue
        if "img" in part:
            o, s = part["logo"], part["s"] * k
            t = QTransform()
            t.rotate(math.degrees(o["side"] / MIDDLE))
            t.translate(0, -(MIDDLE + .5 + o["rad"]))
            t.rotate(o["rot"])
            t.scale(s, s)
            out.append(("logo", n * 36, part["img"], t, o["color"]))
            continue
        shape = QPainterPath()
        slot, size, gap = part["slot"], part["size"] * k, part["gap"]
        at = -part["w"] * k / 2
        for path, width in part["glyphs"]:
            angle = math.degrees((at + width * size / 2) / MIDDLE)
            shape.addPath(_turned(path, -width * size / 2, -MIDDLE + size * part["cap"] / 2, size, angle, slot["italic"]))
            at += (width + gap) * size
        edge = max(1, size * (.15 if slot["bold"] else .1)) if slot["outline"] else \
            size * .05 if slot["bold"] and slot["font"] in ONE else 0
        rim = _thicker(shape, edge) if edge else None
        shape.setFillRule(Qt.WindingFill)
        if rim:
            rim.setFillRule(Qt.WindingFill)
        out.append(("text", n * 36, shape, rim, slot["outline"]))
    return out


def tinted(img, color):
    img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    q = QPainter(img)
    q.setCompositionMode(QPainter.CompositionMode_SourceIn)
    q.fillRect(img.rect(), color)
    q.end()
    return img


def _print(p, d, logos, tone):
    """tone(Farbe) = Farbe, mit der gemalt wird"""
    for kind, first, shape, extra, last in prints(d, logos):
        if kind == "logo" and last:
            shape = tinted(shape, tone(last))
        for i in range(5):
            p.save()
            p.rotate(first + i * 72)
            if kind == "logo":
                p.setTransform(extra, True)
                w, h = shape.width(), shape.height()
                p.drawImage(QRectF(-w / 2, -h / 2, w, h), shape)
            else:
                p.setPen(Qt.NoPen)
                if extra:
                    p.fillPath(extra, tone(d["print"]))
                p.fillPath(shape, tone(d["surround"] if last else d["print"]))
            p.restore()


# ---------------------------------------------------------------- Zahlenring
def numbers(d):
    """(Ring mit Stegen, Zahlen, deren Rand, nur Umriss?)"""
    key, bold, italic, outline = d["nfont"]
    letters, points = letters_of(key, bold), STICKS[key + ("7" if bold and key not in ONE else "4")]
    one = -letters.glyph("1")[0].boundingRect().top()      # Pacifico: Ziffern niedriger als Grossbuchstaben
    ring_r, thick, cap = 220, 2.2, 8.05
    middle = ring_r - thick / 2 - 2.83 - cap
    circle = QPainterPath()
    circle.addEllipse(QPointF(0, 0), ring_r, ring_r)
    ring, digits = _thicker(circle, thick), QPainterPath()
    ring.setFillRule(Qt.WindingFill)
    digits.setFillRule(Qt.WindingFill)
    for i, number in enumerate(ORDER):
        deg = i * 18
        flip = 90 < deg < 270
        glyphs, wide = zip(*(letters.glyph(c) for c in str(number)))
        boxes = [g.boundingRect() for g in glyphs]
        size = 2 * cap / one
        widths, gap = [b.width() * size for b in boxes], 2.4
        at = -(sum(widths) + gap * (len(widths) - 1)) / 2
        for c, g, b, w, whole in zip(str(number), glyphs, boxes, widths, wide):
            path = _turned(g, at - b.left() * size, cap, size, 0, italic)
            digits.addPath(_turned(_turned(path, angle=180 if flip else 0), 0, -middle, 1, deg))
            # Steg: vom Strich der Ziffer (Mitte oben, bei den unteren Zahlen Mitte unten) gerade zum Ring
            x, y = points[int(c)][2 if flip else 0], points[int(c)][3 if flip else 1]
            x = at + (whole / 2 + x + (.21 * y if italic else 0) - b.left()) * size
            start = middle + (y * size - cap) * (-1 if flip else 1) - (0 if outline else .8)
            end = math.sqrt(ring_r ** 2 - x ** 2)
            stick = QPainterPath()
            stick.addRect(QRectF((-x if flip else x) - .75, -end, 1.5, end - start))
            ring.addPath(_turned(stick, angle=deg))
            at += w + gap
    width = (3.4 if bold else 2.2) if outline else .1
    rim = _thicker(digits, width)
    rim.setFillRule(Qt.WindingFill)
    return ring, digits, rim, outline


def soft(img, times):
    """Weichzeichnen durch Verkleinern und Vergroessern."""
    size = img.size()
    small = img.scaled(size / times, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return small.scaled(size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def _layer():
    img = QImage(SIZE, SIZE, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    return img


def _pen(img):
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.translate(SIZE / 2, SIZE / 2)
    p.scale(SIZE / 2 / HALF, SIZE / 2 / HALF)
    return p


def _metal(shape, inside):
    """Aufgesetzte Teile des Zahlenrings mit Licht von links oben. shape [(Umriss, Farbe)], inside = Farbe der Flaeche
    innerhalb von Umrisszahlen."""
    img = _layer()
    p = _pen(img)
    for path, color in shape:
        p.fillPath(path, color)
        p.save()                           # helle Kante links oben, dunkle rechts unten
        p.setClipPath(path)
        for shift, tint in ((.45, QColor(255, 255, 255, 120)), (-.5, QColor(0, 0, 0, 130))):
            edge = QPainterPath()
            edge.addRect(QRectF(-HALF, -HALF, 2 * HALF, 2 * HALF))
            edge = edge.subtracted(path.translated(shift * .75, shift))
            p.fillPath(edge, tint)
        p.restore()
    if inside:
        p.fillPath(*inside)
    lamp = QRadialGradient(QPointF(-85, -120), 495)
    for i in range(11):
        light = 1.4 * math.exp(-(i * 49.5) ** 2 / (2 * 165 ** 2)) + .12
        v = min(255, round(235 * light ** (1 / 2.2)))
        lamp.setColorAt(i / 10, QColor(v, v, v))
    p.setCompositionMode(QPainter.CompositionMode_Multiply)
    cover = QPainterPath()                 # nur, wo schon etwas ist
    for path, _ in shape:
        cover.addPath(path)
    if inside:
        cover.addPath(inside[0])
    cover.setFillRule(Qt.WindingFill)
    p.fillPath(cover, lamp)
    p.end()
    return img


def draw(d, logos=(None, None)):
    """Fertiges Bild, SIZE x SIZE; der Rand hat genau die Farbe BACK."""
    img = QImage(SIZE, SIZE, QImage.Format_RGBX64)
    img.fill(QColor(BACK))
    p = _pen(img)
    c = {k: real(d[k]) for k in PARTS}
    p.setPen(Qt.NoPen)
    p.setBrush(c["surround"])
    p.drawEllipse(QPointF(0, 0), 226, 226)
    for i in range(20):
        field, ring = (c["dark"], c["red"]) if i % 2 == 0 else (c["light"], c["green"])
        for r, color in ((170, ring), (162, field), (107, ring), (99, field)):
            p.setBrush(color)
            p.drawPie(QRectF(-r, -r, 2 * r, 2 * r), round((81 - i * 18) * 16), 18 * 16)
    for r, color in ((15.9, c["green"]), (6.35, c["red"])):
        p.setBrush(color)
        p.drawEllipse(QPointF(0, 0), r, r)
    _print(p, d, logos, real)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(c["wire"], 1.15))
    for i in range(20):
        a = (i - .5) * math.pi / 10
        s, k = math.sin(a), -math.cos(a)
        p.drawLine(QPointF(15.9 * s, 15.9 * k), QPointF(173 * s, 173 * k))
    for r in RINGS:
        p.drawEllipse(QPointF(0, 0), r, r)
    p.end()
    # Licht: 128 in der Karte heisst unveraendert, deshalb nach dem Multiplizieren verdoppeln
    p = QPainter(img)
    p.setCompositionMode(QPainter.CompositionMode_Multiply)
    p.drawImage(0, 0, QImage(str(core.HERE / "board-licht.jpg")).convertToFormat(QImage.Format_RGB32))
    twice = img.copy()
    p.setCompositionMode(QPainter.CompositionMode_Plus)
    p.drawImage(0, 0, twice)
    p.end()

    ring, digits, rim, outline = numbers(d)
    shape = [(ring, real(d["ring"])), (rim.united(digits), real(d["num"]))]
    shadow = _layer()
    p = _pen(shadow)
    for path, _ in shape:
        p.fillPath(path.translated(1.5, 2.0), QColor(0, 0, 0, 200))
    p.end()
    p = QPainter(img)
    p.drawImage(0, 0, soft(shadow, 5))
    p.drawImage(0, 0, _metal(shape, (digits, real(d["surround"])) if outline else None))
    p.end()
    return img.convertToFormat(QImage.Format_RGB32)


# ---------------------------------------------------------------- Flach: Vorschau im Editor, Bild fuer Autodarts
def flat(p, d, logos, ink=None):
    """Ohne Sisal und Licht in den Farben des Designs, 450 x 450 mm um die Mitte. ink = andere Farbe fuer Zahlen und Ring"""
    def tone(color):
        return QColor(color)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.setPen(Qt.NoPen)
    p.setBrush(tone(d["surround"]))
    p.drawEllipse(QPointF(0, 0), 225, 225)
    for i in range(20):
        field, ring = (d["dark"], d["red"]) if i % 2 == 0 else (d["light"], d["green"])
        for r, color in ((170, ring), (162, field), (107, ring), (99, field)):
            p.setBrush(tone(color))
            p.drawPie(QRectF(-r, -r, 2 * r, 2 * r), round((81 - i * 18) * 16), 18 * 16)
    for r, color in ((15.9, d["green"]), (6.35, d["red"])):
        p.setBrush(tone(color))
        p.drawEllipse(QPointF(0, 0), r, r)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(tone(d["wire"]), .9))
    for i in range(20):
        a = (i - .5) * math.pi / 10
        s, k = math.sin(a), -math.cos(a)
        p.drawLine(QPointF(15.9 * s, 15.9 * k), QPointF(170 * s, 170 * k))
    for r in RINGS:
        p.drawEllipse(QPointF(0, 0), r, r)
    _print(p, d, logos, tone)
    ring, digits, rim, outline = numbers(d)
    p.setPen(Qt.NoPen)
    p.fillPath(ring, QColor(ink or d["ring"]))
    p.fillPath(rim, QColor(ink or d["num"]))
    p.fillPath(digits, tone(d["surround"]) if outline else QColor(ink or d["num"]))


# ---------------------------------------------------------------- Dateien
def _path(kind, d):
    name = hashlib.sha256(json.dumps([FORM, d], sort_keys=True).encode()).hexdigest()[:16]
    return FOLDER / f"{kind}-{name}.{'png' if kind == 'klein' else 'jpg'}"


def logos_of(cfg, d):
    return [logo(cfg, n, s) if s.get("logo") else None for n, s in enumerate(d["slots"], 1)]


def _drawn(cfg, d):
    FOLDER.mkdir(parents=True, exist_ok=True)
    return draw(d, logos_of(cfg, d))


FIT = .95 / .86                                # das Board fuellt 86 % seines Bildes und soll 95 % des Platzes fuellen


def picture(cfg):
    """Pfad des Bildes zum eingestellten Design, "" = unbekannt. Schon gezeichnete Bilder werden wieder benutzt."""
    d = current(cfg)
    if d is None:
        return ""
    path = _path("board", d)
    if not path.exists():
        _store(_drawn(cfg, d), path)
        _tidy("board-*.jpg", 12)
    return str(path)


def desktop(board, width, height, top=0, bottom=0):
    """Dasselbe Board als Hintergrund fuer den Schreibtisch in der Groesse des Bildschirms, ganz zu sehen zwischen oberer
    Leiste und Dock. top, bottom = deren Hoehe"""
    path = FOLDER / f"{board.stem.replace('board', 'desktop')}-{width}x{height}-{top}-{bottom}.jpg"
    if not path.exists():
        img = QImage(width, height, QImage.Format_RGB32)
        img.fill(QColor(BACK))
        free = height - top - bottom
        side = round(min(width, free) * FIT)
        p = QPainter(img)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRect((width - side) // 2, top + (free - side) // 2, side, side),
                    QImage(str(board)).scaled(side, side, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        p.end()
        _store(img, path)
        _tidy("desktop-*.jpg", 4)
    return path


def _store(img, path):
    tmp = path.with_suffix(".neu")
    if not img.save(str(tmp), "PNG" if path.suffix == ".png" else "JPG", -1 if path.suffix == ".png" else 90):
        raise core.AppError(tr("Das Hintergrundbild ließ sich nicht speichern."))
    tmp.replace(path)


def _tidy(pattern, keep):
    for old in sorted(FOLDER.glob(pattern), key=lambda f: f.stat().st_mtime, reverse=True)[keep:]:
        old.unlink(missing_ok=True)
