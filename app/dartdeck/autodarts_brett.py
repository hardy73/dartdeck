"""Eigenes Dartboard und andere Statusanzeige in Autodarts, als CSS.

Im Autodarts-Fenster von DartDeck setzt es die Erweiterung ein (autodarts_fenster/brett.js), fuer andere Browser gibt es
dieselben Regeln als Datei fuer Stylus. Es aendert nur das Aussehen: Darts, Treffer und Klicks bleiben, wie sie sind.
Den Status liest es aus der Farbe, mit der Autodarts selbst den Ring um das Board zeichnet.
"""
import base64
import json
import time

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter

from . import browser, designs, scheibe

FILE = browser.LOOK
SIDE = 1600                                # Bildpunkte des Boards
LIMIT = 700_000                            # Chromium nimmt je Nachricht hoechstens 1 MB an
RINGS = ("", "ring", "glow", "numbers", "numbers_glow", "off")     # "" = wie Autodarts
BLINKS = ("blink", "pulse", "off")
# Farbe von Autodarts -> (unsere Farbe, blinkt: gleich ist es so weit)
STATES = {"104, 211, 145": ("#1fbf4a", False),        # bereit
          "252, 211, 77": ("#ffc21a", False),         # Pfeile werden gezogen
          "251, 211, 141": ("#2a6cf0", True),         # startet oder haelt an
          "237, 137, 54": ("#f07a1a", False),         # angehalten
          "214, 188, 250": ("#a070f0", True),         # kalibriert
          "252, 129, 129": ("#e5484d", False)}        # nicht erreichbar, Fehler
BOARD = ':root [role="img"][aria-label="Dartboard"]'
DRAWN = "> svg:has(> g > path[fill-opacity])"         # das gezeichnete Board; mit Kamerabild fehlt es
HAS = ":has(> svg > g > path[fill-opacity])"          # Board, das so eins enthaelt; :has() in :has() gibt es nicht


def _data(img, quality):
    data = QBuffer()
    data.open(QIODevice.WriteOnly)
    img.save(data, "WEBP", quality)
    return "data:image/webp;base64," + base64.b64encode(bytes(data.data())).decode()


def _image():
    img = QImage(SIDE, SIDE, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.translate(SIDE / 2, SIDE / 2)
    p.scale(SIDE / 450, SIDE / 450)
    return img, p


def board_image(d, logos):
    for quality in (92, 80, 60, 40):
        img, p = _image()
        scheibe.flat(p, d, logos)
        p.end()
        if len(out := _data(img, quality)) < LIMIT * .75:
            break
    return out


def numbers_image(d):
    """Nur Ring und Zahlen, als Schablone fuer die Statusfarbe."""
    img, p = _image()
    p.setRenderHint(QPainter.Antialiasing)
    ring, digits, rim, outline = scheibe.numbers(d)
    for path in (ring, rim):
        p.fillPath(path, Qt.white)
    if outline:
        p.setCompositionMode(QPainter.CompositionMode_Clear)
    p.fillPath(digits, Qt.white)
    p.end()
    return _data(img, 60)


def css(d, logos, use, ring, size, blink):
    """d = Design wie aus scheibe.own, use = Design einsetzen, ring und blink siehe oben, size = Staerke 1 bis 10"""
    out = []
    if use:
        out.append(f"""{BOARD} {DRAWN} {{ background: url("{board_image(d, logos)}") center / 100% 100% no-repeat !important }}
{BOARD} {DRAWN} > g > circle {{ fill-opacity: 0 !important }}
{BOARD} {DRAWN} > g > path[fill-opacity] {{ fill: #01040b !important; fill-opacity: 0 !important }}
{BOARD} {DRAWN} > g > path[fill-opacity]:not([fill-opacity="1"]):not([d*="A500,500"]) {{ fill-opacity: .8 !important }}
{BOARD} {DRAWN} > g > g {{ display: none !important }}
{BOARD}{HAS} > svg[aria-hidden="true"]:not(:has(filter)),
{BOARD}{HAS} > div > svg[aria-hidden="true"]:not(:has(filter)) {{ display: none !important }}""")
    if not use and ring.startswith("numbers"):         # ohne eigenes Design passen unsere Zahlen nicht auf die von Autodarts
        ring = "glow" if ring == "numbers_glow" else "ring"
    if ring == "off":
        out.append(f"{BOARD} {{ box-shadow: none !important }}")
    elif ring:
        known = ":is(" + ", ".join(f'[style*="{rgb}"]' for rgb in STATES) + ")"
        out.append('@property --dd-a { syntax: "<number>"; inherits: true; initial-value: 1 }\n'
                   "@keyframes dd-blink { 0%, 49.9% { --dd-a: 1 } 50%, 100% { --dd-a: 0 } }\n"
                   "@keyframes dd-pulse { 0%, 100% { --dd-a: 1 } 50% { --dd-a: .12 } }")
        for rgb, (color, waits) in STATES.items():
            move = {"blink": "dd-blink 1s infinite", "pulse": "dd-pulse 2s ease-in-out infinite"}.get(blink if waits else "")
            out.append(f'{BOARD}[style*="{rgb}"] {{ --dd-s: {color}' + (f"; animation: {move}" if move else "") + " }")
        # Pfeile stecken noch: fuer Autodarts "bereit", die Erweiterung fragt deshalb die Wurferkennung
        out.append(f'html[data-dartdeck-board="takeout"]{BOARD}[style*="104, 211, 145"] {{ --dd-s: #ffc21a }}')
        now = "color-mix(in srgb, var(--dd-s) calc(var(--dd-a) * 100%), transparent)"
        soft = "color-mix(in srgb, var(--dd-s) calc(var(--dd-a) * 55%), transparent)"
        px = lambda percent: f"calc(var(--dd, 400px) * {percent / 100:.4f})"      # --dd = Breite des Boards, von brett.js
        line, room = f"0 0 0 max(2px, {px(size * .55)}) {now}", size * .011
        glow = f"0 0 {px(size * .9)} {px(size * .3)} {now}, 0 0 {px(size * 2.6)} {px(size * .8)} {soft}"
        shadow = {"ring": line, "glow": glow, "numbers": "none", "numbers_glow": glow}[ring]
        out.append(f"{BOARD}{known} {{ box-shadow: {shadow} !important; transition: none !important }}")
        if ring != "ring":
            room = 0 if ring == "numbers" else min(.12, size * .018)
        if room:                           # der Rahmen und nicht das Board: Autodarts misst Klicks an ihm
            out.append(f':root :has(> [role="img"][aria-label="Dartboard"]{known}) {{ scale: {1 - room:.3f} }}')
        if ring.startswith("numbers"):
            image = f'url("{numbers_image(d)}") center / 100% 100% no-repeat'
            out.append(f"{BOARD}{known}{HAS}::after {{ content: \"\"; position: absolute; inset: 0; pointer-events: none; "
                       f"background: {now}; -webkit-mask: {image}; mask: {image} }}")
            # mit Kamerabild gibt es keine Zahlen zum Einfaerben
            if ring == "numbers":
                out.append(f"{BOARD}{known}:not({HAS}) {{ box-shadow: {line} !important }}")
    return "\n".join(out)


def _rules(cfg):
    use = cfg.autodarts_board
    ring = cfg.ring if cfg.ring in RINGS else ""
    if not use and not ring:
        return ""
    d = scheibe.current(cfg) or scheibe.preset("light")
    return css(d, scheibe.logos_of(cfg, d), use, ring, max(1, min(10, cfg.ring_size)), cfg.ring_blink)


_last = None                               # wofuer die Datei zuletzt geschrieben wurde


def publish(cfg, d=None):
    """Datei fuer die Erweiterung schreiben, wenn sich etwas geaendert hat. d = Design, sonst selbst nachsehen; ist
    DartBridge gerade nicht da, bleibt das letzte. Laeuft im Hintergrund."""
    global _last
    if cfg.autodarts_board and (d := d or scheibe.current(cfg)) is None and FILE.exists():
        return
    key = json.dumps([d if cfg.autodarts_board else None, cfg.autodarts_board, cfg.ring, cfg.ring_size, cfg.ring_blink])
    if key == _last and FILE.exists():
        return
    text = json.dumps({"css": _rules(cfg), "status": cfg.ring not in ("", "off")})
    try:
        old = FILE.read_text()
    except OSError:
        old = ""
    if text != old:
        designs.write(FILE, text)
    _last = key


def stylus(cfg):
    """Dieselben Regeln als Stil fuer die Browser-Erweiterung Stylus."""
    rules = _rules(cfg)
    stamp = time.strftime("%y%m%d.%H%M%S").replace(".0", ".")
    return f"""/* ==UserStyle==
@name           DartDeck Board
@namespace      dartdeck
@version        1.{stamp}
@description    Eigenes Dartboard fuer Autodarts, erstellt mit DartDeck. Kein Produkt von Autodarts.
@author         DartDeck
==/UserStyle== */
@-moz-document domain("play.autodarts.com"), domain("play.autodarts.io") {{
{rules}
}}
"""
