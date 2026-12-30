"""Fenster „Logo bearbeiten“: Hintergrund entfernen, zuschneiden, radieren, drehen."""
import base64
import json
import time

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QImageReader, QPainter, QPen, QTransform
from PySide6.QtWidgets import QBoxLayout, QButtonGroup, QDialog, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from . import designs, scheibe, ui
from .sprache import tr

MOST = 900                                 # groesste Kante in Bildpunkten, wie in DartBridge
FILES = "(*.png *.jpg *.jpeg *.webp *.svg *.gif *.bmp)"


def read(path):
    """Bilddatei oeffnen, hoechstens MOST gross; leeres Bild, wenn das nicht geht."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and (max(size.width(), size.height()) > MOST or reader.format() in (b"svg", b"svgz")):
        reader.setScaledSize(size.scaled(QSize(MOST, MOST), Qt.KeepAspectRatio))
    img = reader.read()
    if not img.isNull() and max(img.width(), img.height()) > MOST:
        img = img.scaled(MOST, MOST, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return img


def store(src, cut):
    """Original und Bearbeitung ablegen wie DartBridge; Ergebnis ist die Nummer des Logos."""
    def data(img, side):
        out = QBuffer()
        out.open(QIODevice.WriteOnly)
        if max(img.width(), img.height()) > side:
            img = img.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        img.save(out, "WEBP", 90)
        return "data:image/webp;base64," + base64.b64encode(bytes(out.data())).decode()
    for side in (MOST, 700, 500, 350):     # mehr als 250 kB nimmt DartBridge nicht an
        text = json.dumps({"src": data(src, side), "cut": data(cut, side)}, separators=(",", ":"))
        if len(text) <= 250_000:
            break
    ident = int(time.time())
    while designs.logo_file(ident).exists():
        ident += 1
    designs.write(designs.logo_file(ident), text)
    return ident


def load(ident):
    """(Original, Bearbeitung) eines Logos; ohne eigenes das Zeichen von DartBridge."""
    try:
        o = json.loads(designs.logo_file(ident).read_text()) if ident else {}
        src, cut = scheibe.picture_of(o.get("src")), scheibe.picture_of(o.get("cut"))
        if not src.isNull() and not cut.isNull() and src.size() == cut.size():
            return src, cut
        if not cut.isNull():
            return cut, cut
    except (OSError, ValueError, AttributeError):
        pass
    img = scheibe.standard_logo()
    return img, img


def _region(mask, w, h, seeds):
    """Zusammenhaengende Flaeche ab den Punkten seeds. mask, Ergebnis: je Bildpunkt 0 oder 1"""
    m, out, stack = bytearray(mask), bytearray(w * h), list(seeds)
    while stack:
        i = stack.pop()
        if not m[i]:
            continue
        row = i // w * w
        left = m.rfind(0, row, i) + 1 or row
        right = m.find(0, i, row + w)
        right = row + w if right < 0 else right
        out[left:right] = b"\1" * (right - left)
        m[left:right] = bytes(right - left)
        for near in (row - w, row + w):
            if not 0 <= near < w * h:
                continue
            j, end = m.find(1, near + left - row, near + right - row), near + right - row
            while j >= 0:
                stack.append(j)
                j = m.find(0, j, end)
                j = m.find(1, j, end) if j >= 0 else -1
    return bytes(out)


def without(img, seeds, tolerance, joined):
    """Bild ohne die Farben an den Punkten seeds [(x, y)]. joined = nur zusammenhaengende Flaechen"""
    img = img.convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    raw, step = bytes(img.constBits()), img.bytesPerLine()
    if step != w * 4:
        raw = b"".join(raw[y * step:y * step + w * 4] for y in range(h))
    planes, gone = [raw[k::4] for k in range(4)], 0

    def number(data):
        return int.from_bytes(data, "little")
    clear = number(planes[3].translate(bytes(int(v < 10) for v in range(256))))
    for x, y in seeds:
        at = y * w + x
        if planes[3][at] < 10:
            continue
        hit = None
        for plane in planes[:3]:
            near = number(plane.translate(bytes(int(abs(v - plane[at]) <= tolerance * 1.5) for v in range(256))))
            hit = near if hit is None else hit & near
        hit |= clear
        gone |= number(_region(hit.to_bytes(w * h, "little"), w, h, [at])) if joined else hit
    if not gone:
        return img
    keep = gone.to_bytes(w * h, "little").translate(bytes([255, 0]) + bytes(254))
    mask = QImage(keep, w, h, w, QImage.Format_Alpha8).copy()
    out = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
    p.drawImage(0, 0, mask)
    p.drawImage(0, 0, scheibe.soft(mask.convertToFormat(QImage.Format_ARGB32_Premultiplied), 2))      # weicher Rand
    p.end()
    return out


class Canvas(QWidget):
    """Das Bild auf Karomuster; meldet Tippen und Ziehen in Bildpunkten."""

    def __init__(self, editor):
        super().__init__()
        self.editor, self.frame = editor, None
        self.setMinimumSize(260, 220)
        self.setCursor(Qt.CrossCursor)

    def place(self):
        img = self.editor.img
        k = min((self.width() - 8) / img.width(), (self.height() - 8) / img.height())
        return QRectF((self.width() - img.width() * k) / 2, (self.height() - img.height() * k) / 2, img.width() * k,
                      img.height() * k), k

    def spot(self, e):
        box, k = self.place()
        return QPointF((e.position().x() - box.x()) / k, (e.position().y() - box.y()) / k)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        box, _k = self.place()
        p.save()
        p.setClipRect(box)
        for y in range(int(box.height() / 16) + 1):
            for x in range(int(box.width() / 16) + 1):
                p.fillRect(QRectF(box.x() + x * 16, box.y() + y * 16, 16, 16), QColor("#39424f" if (x + y) % 2 else "#2a323d"))
        p.drawImage(box, self.editor.img)
        p.restore()
        if self.frame:
            p.setPen(QPen(QColor(ui.GREEN), 3, Qt.DashLine))
            p.drawRect(self.frame)

    def mousePressEvent(self, e):
        self.start = e.position()
        self.editor.press(self.spot(e))

    def mouseMoveEvent(self, e):
        if self.editor.tool == "crop":
            self.frame = QRectF(self.start, e.position()).normalized() & self.place()[0]
            self.update()
        else:
            self.editor.drag(self.spot(e))

    def mouseReleaseEvent(self, e):
        if self.frame:
            box, k = self.place()
            f, self.frame = self.frame, None
            self.editor.crop(QRectF((f.x() - box.x()) / k, (f.y() - box.y()) / k, f.width() / k, f.height() / k))
        self.editor.last = None


class LogoEditor(QDialog):
    HINTS = {"fill": tr("Auf die Farbe tippen, die verschwinden soll."),
             "crop": tr("Rahmen um den Teil ziehen, der bleiben soll."),
             "erase": tr("Mit dem Finger oder der Maus wegradieren."),
             "restore": tr("Übermalen holt das Original zurück.")}

    def __init__(self, parent, src, cut):
        super().__init__(parent)
        self.setWindowTitle(tr("Logo bearbeiten"))
        self.src, self.img = (x.convertToFormat(QImage.Format_ARGB32_Premultiplied) for x in (src, cut))
        self.back, self.fill, self.last, self.tool = [], None, None, "fill"
        wide, high = ui.room(self)
        self.resize(min(1060, wide), min(720, high))
        tall = self.width() < 760
        box = QBoxLayout(QBoxLayout.TopToBottom if tall else QBoxLayout.LeftToRight, self)
        box.setContentsMargins(20, 20, 20, 20)
        box.setSpacing(18)
        self.canvas = Canvas(self)
        box.addWidget(self.canvas, 1)
        side = QWidget()
        side.setStyleSheet("QPushButton { padding: 0 10px; min-height: 50px; }")
        if not tall:
            side.setFixedWidth(390)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(ui.button(tr("Hintergrund automatisch entfernen"), self.auto, "primary"))
        grid, self.tools = QGridLayout(), QButtonGroup(self)
        grid.setSpacing(10)
        for i, (key, text) in enumerate((("fill", tr("Farbe antippen")), ("crop", tr("Zuschneiden")),
                                         ("erase", tr("Radierer")), ("restore", tr("Zurückholen")))):
            b = ui.button(text, lambda k=key: self.choose(k))
            b.setCheckable(True)
            b.setChecked(key == "fill")
            self.tools.addButton(b)
            grid.addWidget(b, i // 2, i % 2)
        lay.addLayout(grid)
        self.what = ui.label("", wrap=True)
        lay.addWidget(self.what)
        self.amount = ui.Slider(tr("Toleranz"))
        self.amount.valueChanged.connect(self.moved)
        lay.addWidget(self.amount)
        self.joined = ui.button(tr("Nur zusammenhängende Fläche"), self.refill)
        self.joined.setCheckable(True)
        self.joined.setChecked(True)
        lay.addWidget(self.joined)
        self.note = ui.label("", "muted", wrap=True)
        lay.addWidget(self.note)
        lay.addStretch()
        self.values = {"fill": 25, "brush": max(8, min(200, round(max(self.img.width(), self.img.height()) / 18)))}
        row = QGridLayout()
        row.setSpacing(10)
        self.b_undo = ui.button(tr("Rückgängig"), self.undo)
        for i, b in enumerate((ui.button(tr("↺ Drehen"), lambda: self.turn(-90)), ui.button(tr("↻ Drehen"), lambda: self.turn(90)),
                               self.b_undo, ui.button(tr("Original"), self.original))):
            row.addWidget(b, i // 2, i % 2)
        lay.addLayout(row)
        end = QHBoxLayout()
        end.setSpacing(10)
        end.addWidget(ui.button(tr("Abbrechen"), self.reject))
        end.addWidget(ui.button(tr("Übernehmen"), self.finish, "primary"))
        lay.addLayout(end)
        box.addWidget(side)
        self.choose("fill")

    def choose(self, tool):
        self.tool, self.fill = tool, None
        brush = tool in ("erase", "restore")
        self.amount.blockSignals(True)
        self.amount.setRange(*((4, 200) if brush else (2, 100)))
        self.amount.setValue(self.values["brush" if brush else "fill"])
        self.amount.blockSignals(False)
        for w in (self.what, self.amount):
            w.setVisible(tool != "crop")
        self.joined.setVisible(tool == "fill")
        self.show_state(self.HINTS[tool])

    def show_state(self, note=None):
        value = self.amount.value()
        self.what.setText(f"{tr('Toleranz')}  {value}" if self.tool == "fill" else f"{tr('Pinselgröße')}  {value}")
        self.b_undo.setEnabled(bool(self.back))
        if note is not None:
            self.note.setText(note)
        self.canvas.update()

    def moved(self, value):
        self.values["brush" if self.tool in ("erase", "restore") else "fill"] = value
        self.refill()

    def keep(self):
        self.back = (self.back + [(QImage(self.src), QImage(self.img))])[-12:]

    def undo(self):
        if self.back:
            self.src, self.img = self.back.pop()
            self.fill = None
            self.show_state(self.HINTS[self.tool])

    def original(self):
        self.keep()
        self.img, self.fill = QImage(self.src), None
        self.show_state(self.HINTS[self.tool])

    def turn(self, angle):
        self.keep()
        self.src, self.img = (x.transformed(QTransform().rotate(angle)) for x in (self.src, self.img))
        self.fill = None
        self.show_state()

    def auto(self):
        self.tools.buttons()[0].setChecked(True)
        self.choose("fill")
        w, h = self.img.width() - 1, self.img.height() - 1
        self.start_fill([(0, 0), (w, 0), (0, h), (w, h)])

    def start_fill(self, seeds):
        seeds = [s for s in seeds if self.img.pixelColor(*s).alpha() >= 10]
        if not seeds:
            return self.show_state(tr("Hier ist schon alles durchsichtig."))
        self.keep()
        self.fill = QImage(self.img), seeds
        self.refill()
        self.show_state(tr("Zu viel oder zu wenig weg? Toleranz verschieben."))

    def refill(self):
        if self.fill:
            self.img = without(*self.fill, self.amount.value(), self.joined.isChecked())
        self.show_state()

    def press(self, spot):
        if self.tool == "fill":
            x, y = int(spot.x()), int(spot.y())
            if 0 <= x < self.img.width() and 0 <= y < self.img.height():
                self.start_fill([(x, y)])
        elif self.tool != "crop":
            self.keep()
            self.last = spot
            self.drag(spot)

    def drag(self, spot):
        if self.last is None:
            return
        p = QPainter(self.img)
        p.setRenderHint(QPainter.Antialiasing)
        if self.tool == "erase":
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            brush = Qt.black
        else:
            p.setCompositionMode(QPainter.CompositionMode_Source)
            brush = QBrush(self.src)
        p.setPen(QPen(brush, self.amount.value(), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(self.last, spot + QPointF(.01, 0))
        p.end()
        self.last = spot
        self.show_state()

    def crop(self, part):
        part = part.toAlignedRect() & self.img.rect()
        if part.width() < 6 or part.height() < 6:
            return
        self.keep()
        out = QImage(self.img.size(), QImage.Format_ARGB32_Premultiplied)
        out.fill(0)
        p = QPainter(out)
        p.drawImage(part, self.img, part)
        p.end()
        self.img = out
        self.show_state()

    def finish(self):
        if scheibe.trimmed(self.img).isNull():
            return self.show_state(tr("Vom Logo ist nichts mehr übrig. Bitte „Rückgängig“ drücken."))
        self.accept()
