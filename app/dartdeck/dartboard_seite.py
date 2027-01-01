"""Ansicht „Dartboard“: Designs waehlen, bearbeiten und speichern, in Autodarts verwenden."""
import base64
import copy
import json
import threading
import time

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (QBoxLayout, QButtonGroup, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from . import abgleich, designs, logo_editor, scheibe, ui
from .core import AppError
from .farben import Chooser, Dot, Dots, choose
from .sprache import CODE, tr

FONTS = (("Space Grotesk", "sg"), ("Oswald", "osw"), ("Chakra Petch", "cp"), ("Libre Baskerville", "lb"), ("Pacifico", "pac"),
         ("Righteous", "rig"))
FIELDS = (("dark", tr("Dunkle Felder")), ("light", tr("Helle Felder")), ("red", tr("Rot")), ("green", tr("Grün")),
          ("wire", tr("Draht")), ("surround", tr("Rand")))
RINGS = ((tr("Wie Autodarts"), ""), (tr("Ring"), "ring"), (tr("Glow"), "glow"), (tr("Zahlenring"), "numbers"),
         (tr("Zahlenring + Glow"), "numbers_glow"), (tr("Aus"), "off"))
BLINKS = ((tr("Blinken"), "blink"), (tr("Pulsieren"), "pulse"), (tr("Ruhig"), "off"))
READY = "#1fbf4a"
SCROLL = 16                                # so breit ist der Rollbalken, siehe STYLE in ui.py
TABS = (tr("Designs"), tr("Farben"), tr("Zahlen"), tr("Texte"), "Autodarts")


def picture(st, side, ink=None, pix=None):
    """Flaches Bild eines Designs."""
    d = scheibe.own(st)
    pix = pix or QPixmap(side, side)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.translate(side / 2, side / 2)
    p.scale(side / 450, side / 450)
    scheibe.flat(p, d, scheibe.logos_of(None, d), ink)
    p.end()
    return pix


def thumb(st):
    """Vorschaubild fuer DartBridge. QImage statt QPixmap: laeuft im Hintergrund"""
    out = QBuffer()
    out.open(QIODevice.WriteOnly)
    picture(st, 160, pix=QImage(160, 160, QImage.Format_ARGB32_Premultiplied)).save(out, "WEBP", 90)
    return "data:image/webp;base64," + base64.b64encode(bytes(out.data())).decode()


class Board(QWidget):
    """Grosse Vorschau, auf Wunsch mit der Statusanzeige von Autodarts."""

    def __init__(self):
        super().__init__()
        self.st, self.ring, self.size, self.pix, self.key = None, "", 4, None, None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(200, 200)

    def show_style(self, st, ring="", size=4):
        self.st, self.ring, self.size = st, ring, size
        self.update()

    def paintEvent(self, _):
        if not self.st:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        side = min(self.width(), self.height()) * .84       # ringsum Platz fuer Ring und Glow, sonst springt das Board
        ink = READY if self.ring.startswith("numbers") else None
        ratio = self.devicePixelRatio()
        key = json.dumps(self.st), round(side * ratio), ink
        if key != self.key:
            self.pix, self.key = picture(self.st, key[1], ink), key
        middle = QPointF(self.width() / 2, self.height() / 2)
        r = side / 2
        if self.ring in ("glow", "numbers_glow"):
            far = r * (1 + self.size * .018)
            light = QRadialGradient(middle, far)
            for at, alpha in ((r / far * .99, 255), (r / far + (1 - r / far) * .25, 150), (r / far + (1 - r / far) * .6, 45), (1, 0)):
                c = QColor(READY)
                c.setAlpha(alpha)
                light.setColorAt(min(1, at), c)
            p.setPen(Qt.NoPen)
            p.setBrush(light)
            p.drawEllipse(middle, far, far)
        elif self.ring == "ring":
            width = max(2, side * self.size * .0055)
            p.setPen(QPen(QColor(READY), width + 1))
            p.drawEllipse(middle, r + width / 2 - .5, r + width / 2 - .5)
        p.drawPixmap(QPointF(middle.x() - r, middle.y() - r).toPoint().x(), round(middle.y() - r), round(side), round(side),
                     self.pix)


class NameBox(ui.Dialog):
    def __init__(self, parent, title, name):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setFixedWidth(min(560, ui.room(self)[0]))
        box = QVBoxLayout(self)
        box.setContentsMargins(28, 24, 28, 24)
        box.setSpacing(16)
        box.addWidget(ui.label(tr("Name des Designs"), "heading"))
        self.name = QLineEdit(name)
        self.name.setMaxLength(20)
        self.name.selectAll()
        box.addWidget(self.name)
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(ui.button(tr("Abbrechen"), self.reject))
        ok = ui.button(tr("Speichern"), self.accept, "primary")
        ok.setDefault(True)
        row.addWidget(ok)
        box.addLayout(row)
        self.name.textChanged.connect(lambda t: ok.setEnabled(bool(t.strip())))

    @classmethod
    def ask(cls, parent, title, name):
        box = cls(parent, title, name)
        return box.name.text().strip() if box.exec() == QDialog.Accepted else ""


class Earlier(ui.Dialog):
    """Designs aus den Sicherungen des Abgleichs"""

    def __init__(self, parent, items):
        super().__init__(parent)
        self.setWindowTitle(tr("Frühere Designs"))
        wide, high = ui.room(self)
        self.resize(min(640, wide), min(620, high))
        self.chosen = None
        box = QVBoxLayout(self)
        box.setContentsMargins(28, 24, 28, 24)
        box.setSpacing(16)
        box.addWidget(ui.label(tr("Beim Abgleich ersetzte oder gelöschte Designs. Tippe eins an, um es zurückzuholen."),
                               wrap=True))
        tiles = ui.Previews([(x["id"], x["name"]) for x in items], self.take)
        for x in items:
            tiles.tiles[x["id"]].setIcon(QIcon(picture(x["st"], 2 * ui.Previews.SIZE)))
        box.addWidget(ui.scroll_area(tiles), 1)
        box.addWidget(ui.button(tr("Abbrechen"), self.reject))

    def take(self, key):
        self.chosen = key
        self.accept()


class Dartboard(ui.View):
    title, icon = tr("Dartboard"), "board"
    dim = 0                                # das Board ist hier schon gross zu sehen
    followed = Signal(object)              # Design aus DartBridge, None = nicht erreichbar
    synced = Signal(object, object)        # Ergebnis von abgleich.run, Problem

    def __init__(self, win):
        super().__init__(win, tr("Dartboard"))
        self.start = self.cfg.board if self.cfg.board in designs.NAMES else "light"
        self.d = designs.Designs(self.start)
        self.follow = self.cfg.board == "own"      # zeigt, was in DartBridge eingestellt ist
        self.asking, self.sync, self.before, self.icons, self.tiles = False, [], None, {}, None
        self.dirty = self.syncing = False
        self.last, self.left, self.turn = None, 0, 0       # Merker, uebrige Designs, wievieltes Einschalten
        self.frame = QBoxLayout(QBoxLayout.LeftToRight)
        self.frame.setSpacing(18)
        self.board = Board()
        self.frame.addWidget(self.board, 1)
        self.side = QWidget()
        lay = QVBoxLayout(self.side)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.tab_row, self.tabs, self.stack = QWidget(), QButtonGroup(self), QStackedWidget()
        self.tab_row.setMinimumWidth(1)        # sonst liesse sich das Fenster nicht schmaler ziehen
        row = QHBoxLayout(self.tab_row)
        row.setContentsMargins(0, 0, SCROLL, 0)
        row.setSpacing(8)
        self.tab_row.setStyleSheet("QPushButton { padding: 0 6px; }")
        for i, (name, build) in enumerate(zip(TABS, (self._designs, self._colors, self._numbers, self._texts, self._autodarts))):
            b = ui.button(name, lambda i=i: self.open_tab(i))
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setFocusPolicy(Qt.TabFocus)
            b.setProperty("head", True)
            self.tabs.addButton(b, i)
            row.addWidget(b, 1)
            area = ui.scroll_area(ui.Columns([[build]] if i != 3 else [[lambda l: self._slot(l, 1),
                                                                        lambda l: self._slot(l, 2)]]))
            # Auch ohne Rollbalken bleibt sein Platz frei: So sind alle Reiter gleich breit
            area.verticalScrollBar().rangeChanged.connect(
                lambda _low, high, a=area: a.setViewportMargins(0, 0, 0 if high else SCROLL, 0))
            area.setViewportMargins(0, 0, SCROLL, 0)
            self.stack.addWidget(area)
        self.side_lay = lay
        lay.addWidget(self.stack, 1)
        self.top.addWidget(self.tab_row)
        self.side.installEventFilter(self)
        self.frame.addWidget(self.side, 1)
        self.box.addLayout(self.frame, 1)
        self.saver = QTimer(self, singleShot=True, interval=600)
        self.saver.timeout.connect(self.store)
        self.drawer = QTimer(self, interval=0)     # Vorschaubilder nacheinander, damit die Seite sofort da ist
        self.drawer.timeout.connect(self.draw_tile)
        self.followed.connect(self.on_followed)
        self.synced.connect(self.on_synced)
        self.open_tab(0)
        self.show_tiles()
        self.show_all()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        tall = self.width() < 900 or self.height() > self.width()
        self.frame.setDirection(QBoxLayout.TopToBottom if tall else QBoxLayout.LeftToRight)
        self.board.setMaximumHeight(max(200, round(self.height() * .36)) if tall else 16777215)
        self.side.setMaximumWidth(16777215 if tall else 640)
        self.side.setMinimumWidth(0 if tall else 480)
        if tall == (self.top.indexOf(self.tab_row) >= 0):
            if tall:                           # untereinander: die Reiter stehen direkt ueber den Einstellungen
                self.tab_row.setMinimumWidth(1)
                self.tab_row.setMaximumWidth(ui.Columns.MOST + SCROLL)      # breiter werden auch die Karten nicht
                self.side_lay.insertWidget(0, self.tab_row)
            else:
                self.top.addWidget(self.tab_row)
            self.tab_row.show()
        self.fit_tabs()

    def fit_tabs(self):
        """Die Reiter in der Kopfleiste sind zusammen genau so breit wie die Einstellungen darunter."""
        if self.top.indexOf(self.tab_row) >= 0:
            self.tab_row.setFixedWidth(self.side.width())

    def eventFilter(self, thing, e):
        if e.type() == QEvent.Resize:
            self.fit_tabs()
        return False

    def open_tab(self, i):
        self.stack.setCurrentIndex(i)
        self.tabs.button(i).setChecked(True)
        self.show_board()

    # ------------------------------------------------------------ Bausteine
    def slider(self, lay, title, low, high, unit, read, write, step=1.0):
        """Schieberegler fuer Werte in Schritten von step."""
        row = QHBoxLayout()
        row.addWidget(ui.label(title), 1)
        value = ui.label("", "muted")
        row.addWidget(value)
        s = ui.Slider(title)
        s.setRange(round(low / step), round(high / step))

        def show(raw):
            number = raw * step
            value.setText((f"{number:g}" if step < 1 else str(round(number))).replace(".", "," if CODE == "de" else ".") + unit)

        def moved(raw):
            show(raw)
            write(raw * step if step < 1 else round(raw * step))
        s.valueChanged.connect(moved)
        lay.addLayout(row)
        lay.addWidget(s)

        def sync():
            if not s.busy():
                s.blockSignals(True)
                s.setValue(round(read() / step))
                s.blockSignals(False)
            show(s.value())
        self.sync.append(sync)
        return s

    def choices(self, lay, items, read, write, columns=0):
        """Knoepfe, von denen immer einer gilt. items [(Text, Wert)]"""
        grid, group = QGridLayout(), QButtonGroup(self)
        grid.setSpacing(10)
        for i, (text, value) in enumerate(items):
            b = ui.button(text, lambda v=value: write(v))
            b.setCheckable(True)
            b.setStyleSheet("QPushButton { padding: 0 8px; min-height: 52px; }")
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            group.addButton(b, i)
            grid.addWidget(b, *divmod(i, columns or len(items)))
        lay.addLayout(grid)
        self.sync.append(lambda: group.button(next((i for i, x in enumerate(items) if x[1] == read()), 0)).setChecked(True))
        return group

    def font_row(self, lay, title, key, name):
        """Schriftart und die drei Umschalter. name(bold | italic | outline) = Feld im Design"""
        fonts = ui.combo(FONTS, "sg")
        fonts.setAccessibleName(title)
        fonts.activated.connect(lambda _: self.change(**{key: fonts.currentData()}))
        self.sync.append(lambda: fonts.setCurrentIndex(fonts.findData(self.d.now[key])))
        lay.addWidget(fonts)
        row = QHBoxLayout()
        row.setSpacing(10)
        for text, kind in ((tr("Fett"), "bold"), (tr("Kursiv"), "italic"), (tr("Umriss"), "outline")):
            field = name(kind)
            b = ui.button(text, lambda f=field: self.change(**{f: not self.d.now[f]}))
            b.setCheckable(True)
            b.setStyleSheet("QPushButton { padding: 0 6px; min-height: 52px; }")
            row.addWidget(b, 1)
            self.sync.append(lambda b=b, f=field: b.setChecked(self.d.now[f]))
        lay.addLayout(row)

    # ------------------------------------------------------------ Reiter
    def _designs(self, lay):
        self.name = ui.label("", "heading", wrap=True)
        lay.addWidget(self.name)
        self.note = ui.label("", "muted", wrap=True)
        self.note.hide()
        lay.addWidget(self.note)
        self.b_undo = ui.button(tr("Rückgängig"), self.undo)
        lay.addWidget(self.b_undo)
        self.b_save = ui.button(tr("Speichern"), lambda: self.keep(self.d.mine()["name"], self.d.now["sel"]), "primary")
        self.b_new = ui.button(tr("Als neues Design speichern"), self.keep_new)
        lay.addWidget(self.b_save)
        lay.addWidget(self.b_new)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.b_name, self.b_drop = ui.button(tr("Umbenennen"), self.rename), ui.button(tr("Design löschen"), self.drop, "remove")
        row.addWidget(self.b_name, 1)
        row.addWidget(self.b_drop, 1)
        lay.addLayout(row)
        self.place = QVBoxLayout()
        lay.addLayout(self.place)
        self.count = ui.label("", "muted", wrap=True)
        lay.addWidget(self.count)
        self.b_back = ui.button(tr("Gelöschte Vorlagen wiederherstellen"), self.templates_back)
        lay.addWidget(self.b_back)
        lay.addSpacing(6)
        self.link = ui.SwitchRow(tr("Mit DartBridge abgleichen"), "", self.set_sync)
        self.link.layout().setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.link)
        self.b_lost = ui.button(tr("Frühere Designs …"), self.earlier)
        lay.addWidget(self.b_lost)
        self.show_link()

    def _colors(self, lay):
        lay.addWidget(ui.label(tr("Farben der Felder"), "heading", wrap=True))
        grid = QGridLayout()
        grid.setSpacing(10)
        self.fields = {}
        for i, (key, name) in enumerate(FIELDS):
            self.fields[key] = dot = Dot("", name, lambda k=key, n=name: self.pick_color(k, n), True)
            grid.addWidget(dot, *divmod(i, 2))
        lay.addLayout(grid)
        self.b_plain = ui.button(tr("Farben der Vorlage"), lambda: self.change(own={}))
        lay.addWidget(self.b_plain)
        self.sync.append(self.show_fields)

    def _numbers(self, lay):
        self.ring_title = ui.label("", "heading", wrap=True)
        lay.addWidget(self.ring_title)
        self.ring_dots = Dots(tr("Zahlenring"))
        self.ring_dots.chosen.connect(lambda c: self.change(ring=c))
        lay.addWidget(self.ring_dots)
        split = ui.SwitchRow(tr("Zahlen in anderer Farbe"), tr("Sonst haben Ring und Zahlen dieselbe Farbe."),
                             lambda on: self.change(split=on, num=self.d.now["ring"] if on else self.d.now["num"]))
        split.layout().setContentsMargins(0, 6, 0, 0)
        lay.addWidget(split)
        self.num_dots = Dots(tr("Zahlen"))
        self.num_dots.chosen.connect(lambda c: self.change(num=c))
        lay.addWidget(self.num_dots)
        lay.addSpacing(6)
        lay.addWidget(ui.label(tr("Schrift der Zahlen"), "heading", wrap=True))
        self.font_row(lay, tr("Schrift der Zahlen"), "nfont", lambda k: "n" + k)

        def sync():
            st, fit = self.d.now, scheibe.preset(self.d.now["d"])["ring"]
            self.ring_title.setText(tr("Äußerer Ring") if st["split"] else tr("Zahlenring"))
            self.ring_dots.show_color(st["ring"], fit)
            self.num_dots.show_color(st["num"], fit)
            self.num_dots.setVisible(st["split"])
            split.set(st["split"])
        self.sync.append(sync)

    def _texts(self, lay):
        """Steht in _slot, je Platz eine Karte."""

    def _slot(self, lay, n):
        key = "name" if n == 1 else "sub"
        title = tr("Platz 1") if n == 1 else tr("Platz 2 (dazwischen)")
        lay.addWidget(ui.label(title, "heading", wrap=True))
        self.choices(lay, ((tr("Text"), "text"), (tr("Logo"), "logo")), lambda: self.d.now[f"kind{n}"],
                     lambda v: self.change(**{f"kind{n}": v}))
        words, logo = QWidget(), QWidget()
        for w in (words, logo):
            box = QVBoxLayout(w)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(12)
            lay.addWidget(w)
        text = QLineEdit()
        text.setMaxLength(designs.LENGTH[key])
        text.setAccessibleName(title)
        text.textEdited.connect(lambda t: self.change(**{key: t}))
        words.layout().addWidget(text)
        self.slider(words.layout(), tr("Größe"), 5, 20, " mm", lambda: self.d.now[f"size{n}"],
                    lambda v: self.change(**{f"size{n}": v}), .5)
        self.font_row(words.layout(), title, f"font{n}", lambda k: k + str(n))
        # ---- Logo
        box = logo.layout()
        b_pick = ui.button("", lambda: self.pick_logo(n), "primary")
        box.addWidget(b_pick)
        box.addWidget(ui.button(tr("Logo bearbeiten"), lambda: self.edit_logo(n)))
        for name, low, high, unit, field, step in ((tr("Größe"), 20, 100, " %", "size", 1), (tr("Drehung"), -180, 180, "°", "rot", 1),
                                                   (tr("Innen / außen"), -8, 8, " mm", "rad", .5),
                                                   (tr("Links / rechts"), -20, 20, " mm", "side", .5)):
            self.slider(box, name, low, high, unit, lambda f=field: self.d.now[f"l{n}"][f],
                        lambda v, f=field: self.change_logo(n, **{f: v}), step)
        mono = ui.SwitchRow(tr("Einfarbig"), tr("Das ganze Logo in einer Farbe."), lambda on: self.change_logo(n, mono=on))
        mono.layout().setContentsMargins(0, 0, 0, 0)
        box.addWidget(mono)
        tint = Dot("", tr("Farbe des Logos"), lambda: choose(self, tr("Farbe des Logos"), self.d.now[f"l{n}"]["col"],
                                                             lambda c: self.change_logo(n, col=c)), True)
        box.addWidget(tint)
        b_drop = ui.button(tr("Logo entfernen"), lambda: self.change(**{f"l{n}": dict(designs.LOGO), f"lv{n}": 0}), "remove")
        box.addWidget(b_drop)

        def sync():
            st, own = self.d.now, bool(self.d.now[f"lv{n}"])
            words.setVisible(st[f"kind{n}"] == "text")
            logo.setVisible(st[f"kind{n}"] == "logo")
            if text.text() != st[key]:
                text.setText(st[key])
            b_pick.setText(tr("Anderes Logo wählen …") if own else tr("Eigenes Logo wählen …"))
            b_drop.setVisible(own)
            mono.set(st[f"l{n}"]["mono"])
            tint.setVisible(st[f"l{n}"]["mono"])
            tint.paint_color(st[f"l{n}"]["col"])
        self.sync.append(sync)

    def _autodarts(self, lay):
        self.use = ui.SwitchRow(tr("In Autodarts verwenden"), tr("Zeigt dein Design auf dem gezeichneten Board in Autodarts, "
                                "nicht auf dem Kamerabild. Gilt für das Autodarts-Fenster von DartDeck."),
                                lambda on: self.set_autodarts(autodarts_board=on))
        self.use.layout().setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.use)
        lay.addSpacing(6)
        lay.addWidget(ui.label(tr("Statusanzeige"), "heading"))
        self.rings = self.choices(lay, RINGS, lambda: self.cfg.ring, lambda v: self.set_autodarts(ring=v), 2)
        self.strength = self.slider(lay, tr("Stärke"), 1, 10, "", lambda: self.cfg.ring_size,
                                    lambda v: self.set_autodarts(ring_size=v))
        lay.addWidget(ui.label(tr("Beim Starten und Kalibrieren"), wrap=True))
        self.blinks = self.choices(lay, BLINKS, lambda: self.cfg.ring_blink, lambda v: self.set_autodarts(ring_blink=v))
        lay.addWidget(ui.label(tr("Grün: bereit. Gelb: Pfeile ziehen. Blau: startet. Lila: kalibriert. Orange: angehalten. "
                               "Rot: nicht erreichbar."), "muted", wrap=True))
        self.ring_note = ui.label(tr("Für den Zahlenring muss „In Autodarts verwenden“ an sein."), "muted", wrap=True)
        lay.addWidget(self.ring_note)
        lay.addWidget(ui.label(tr("Ändert nur das Aussehen im Browser und kommt nicht von Autodarts."), "muted", wrap=True))
        self.sync.append(self.show_autodarts)

    # ------------------------------------------------------------ Anzeigen
    def show_all(self):
        for job in self.sync:
            job()
        self.show_state()
        self.show_board()

    def show_board(self):
        on = self.stack.currentIndex() == len(TABS) - 1
        ring = self.cfg.ring if on else ""
        if ring.startswith("numbers") and not self.cfg.autodarts_board:
            ring = "glow" if ring == "numbers_glow" else "ring"
        self.board.show_style(self.d.now, ring, self.cfg.ring_size)

    def show_fields(self):
        d = scheibe.own(self.d.now)
        for key, dot in self.fields.items():
            dot.paint_color(d[key])
        self.b_plain.setEnabled(bool(self.d.now["own"]))

    def show_autodarts(self):
        cfg = self.cfg
        self.use.set(cfg.autodarts_board)
        for i, (_, value) in enumerate(RINGS):
            self.rings.button(i).setEnabled(cfg.autodarts_board or not value.startswith("numbers"))
        self.ring_note.setVisible(not cfg.autodarts_board)
        on = cfg.ring not in ("", "off")
        self.strength.setEnabled(on)
        for b in self.blinks.buttons():
            b.setEnabled(on)

    def show_state(self):
        d, mine = self.d, self.d.mine()
        changed = d.changed() and not self.follow
        if self.follow:
            self.name.setText(tr("Wie in DartBridge"))
        else:
            self.name.setText(d.name() + (" · " + tr("geändert") if changed else ""))
        self.b_save.setVisible(bool(mine) and changed)
        self.b_new.setObjectName("primary" if changed and not mine else "")
        self.b_new.style().unpolish(self.b_new)
        self.b_new.style().polish(self.b_new)
        self.b_name.setVisible(bool(mine) and not self.follow)
        self.b_drop.setVisible(not self.follow and (bool(mine) or d.selected() not in designs.FIXED))
        self.b_back.setVisible(bool(d.gone))
        self.b_undo.setVisible(self.before is not None)
        self.count.setText(tr("{count} von {most} eigenen Designs gespeichert.", count=len(d.own), most=designs.MOST))
        if self.tiles:
            self.tiles.tiles["own" if self.follow else d.selected()].setChecked(True)

    def tell(self, text, before=None):
        """Hinweis unter dem Namen. before = Stand fuer „Rueckgaengig“ """
        self.before = before
        self.note.setText(text)
        self.note.setVisible(bool(text))
        self.show_state()

    def show_tiles(self):
        """Eigene Designs zuerst, dann die Vorlagen."""
        if self.tiles:
            self.place.removeWidget(self.tiles)
            self.tiles.deleteLater()
        # Beim Abgleich haben beide dasselbe Design, dann gibt es nichts zu uebernehmen
        first = [] if self.cfg.board_sync and not self.follow else [("own", tr("Wie in DartBridge"))]
        items = first + [(x["id"], x["name"]) for x in self.d.own] + [(k, designs.NAMES[k]) for k in self.d.templates()]
        if self.d.selected() not in dict(items):       # das gewaehlte Design steckt in einer ausgeblendeten Vorlage
            items.append((self.d.selected(), designs.NAMES[self.d.selected()]))
        self.tiles = ui.Previews(items, self.pick)
        self.place.addWidget(self.tiles)
        self.waiting = [k for k, _ in items]
        self.b_lost.setVisible(bool(abgleich.lost(self.d.own, self.d.now)))
        if self.isVisible():
            self.drawer.start()

    def draw_tile(self):
        if not self.waiting:
            return self.drawer.stop()
        key = self.waiting.pop(0)
        if key not in self.tiles.tiles:
            return
        if key == "own":
            st = self.d.now if self.follow else getattr(self, "bridge", None)
            if not st:
                return
        else:
            st = self.d.mine(key)["st"] if self.d.mine(key) else designs.template(key)
        known = json.dumps(st)
        if known not in self.icons:
            self.icons[known] = QIcon(picture(st, 2 * ui.Previews.SIZE))
        self.tiles.tiles[key].setIcon(self.icons[known])

    # ------------------------------------------------------------ Aendern
    def change(self, **values):
        """Etwas am Design hat sich geaendert. Ab jetzt gilt es in DartDeck, auch wenn es aus DartBridge kam."""
        if all(self.d.now[k] == v for k, v in values.items()):
            return
        if self.follow:
            self.leave_bridge()
        self.d.now |= values
        self.before = None
        self.note.setText("")
        self.note.hide()
        self.show_all()
        self.later()

    def leave_bridge(self):
        self.follow = False
        self.tiles.tiles[self.d.selected()].setChecked(True)

    def change_logo(self, n, **values):
        self.change(**{f"l{n}": self.d.now[f"l{n}"] | values})

    def later(self):
        self.dirty = True
        self.saver.start()

    def store(self):
        """Speichern und Hintergrund, Schreibtisch und Autodarts nachziehen."""
        self.saver.stop()
        if not self.dirty:
            return
        self.dirty = False
        try:
            self.d.save()
        except OSError as e:
            return ui.tell(self, tr("Dartboard"), tr("Das Design ließ sich nicht speichern.") + f"\n\n{e}", True)
        self.win.set_board("mine")

    def pick(self, key):
        if key == "own":
            self.store()
            self.follow, self.before = True, None
            self.win.set_board("own")
            self.tell(tr("DartDeck übernimmt jede Änderung aus DartBridge nach wenigen Sekunden. Änderst du hier etwas, "
                         "gehört das Design ab dann DartDeck."))
            return self.ask_bridge()
        now = self.d.now
        lose = self.d.mine() or now["own"] or now["ring"] or now["split"]      # Texte und Schriften bleiben bei Vorlagen
        before = self.d.snapshot() if lose and self.d.changed() and not self.follow else None
        lost = self.d.name()
        if self.follow:
            self.follow = False
        self.d.pick(key)
        self.later()
        self.show_all()
        self.tell(tr("Änderungen an „{name}“ nicht gespeichert.", name=lost) if before else "", before)

    def undo(self):
        if self.before:
            self.d.restore(self.before)
            self.later()
            self.show_tiles()              # zuerst: tell markiert eine Kachel, die eben noch geloescht war
            self.tell("")
            self.show_all()

    def keep(self, name, ident=None):
        if not self.d.keep(name, ident):
            return self.tell(tr("Mehr als {most} eigene Designs gehen nicht. Lösche zuerst eins.", most=designs.MOST))
        self.follow = False
        self.later()
        self.show_tiles()
        self.show_all()
        self.tell(tr("„{name}“ gespeichert.", name=name))

    def keep_new(self):
        if len(self.d.own) >= designs.MOST:
            return self.keep("")
        name = self.d.mine()["name"] if self.d.mine() else tr("Mein Design")
        if name := NameBox.ask(self.win, tr("Als neues Design speichern"), self.d.free(name)):
            self.keep(name)

    def rename(self):
        mine = self.d.mine()
        if name := NameBox.ask(self.win, tr("Umbenennen"), mine["name"]):
            mine["name"] = name
            self.later()
            self.show_tiles()
            self.tell("")

    def drop(self):
        before, name = self.d.snapshot(), self.d.name()
        self.d.drop()
        self.later()
        self.show_tiles()
        self.show_all()
        self.tell(tr("„{name}“ gelöscht.", name=name), before)

    def templates_back(self):
        self.d.gone = []
        self.later()
        self.show_tiles()
        self.show_state()

    def pick_color(self, key, name):
        before, follow = dict(self.d.now["own"]), self.follow

        def live(color):
            self.change(own=before if color is None else {**self.d.now["own"], key: color})
        now = scheibe.own(self.d.now)[key]
        if Chooser(self.win, name, now, live).exec() != QDialog.Accepted and self.d.now["own"] != before:
            live(None)
            if follow:
                self.pick("own")

    # ------------------------------------------------------------ Logos
    def pick_logo(self, n):
        name, _ = QFileDialog.getOpenFileName(self, tr("Logo wählen"), "", tr("Bilder") + " " + logo_editor.FILES)
        if not name:
            return
        img = logo_editor.read(name)
        if img.isNull():
            return ui.tell(self, tr("Logo wählen"), tr("Dieses Bild lässt sich nicht öffnen.") + "\n\n" +
                           tr("Nimm PNG, JPG, WebP oder SVG."), True)
        self.logo_window(n, img, img, True)

    def edit_logo(self, n):
        self.logo_window(n, *logo_editor.load(self.d.now[f"lv{n}"]))

    def logo_window(self, n, src, cut, new=False):
        window = logo_editor.LogoEditor(self.win, src, cut)
        if window.exec() != QDialog.Accepted:
            return
        try:
            ident = logo_editor.store(window.src, window.img)
        except OSError as e:
            return ui.tell(self, tr("Logo bearbeiten"), tr("Das Logo ließ sich nicht speichern.") + f"\n\n{e}", True)
        values = {f"lv{n}": ident, f"kind{n}": "logo"}
        if new:
            values[f"l{n}"] = designs.LOGO | {"size": 100}
        self.change(**values)

    # ------------------------------------------------------------ Autodarts
    def set_autodarts(self, **values):
        for key, value in values.items():
            setattr(self.cfg, key, value)
        self.show_all()
        self.cfg.save()
        self.win.paint_board()

    # ------------------------------------------------------------ DartBridge
    def ask_bridge(self):
        """Design aus DartBridge holen: zum Zeigen, solange man ihm folgt, sonst fuer die Kachel."""
        if self.asking:
            return
        self.asking = True

        def run():
            try:
                st = scheibe.bridge_style(self.cfg)
            except (AppError, OSError, ValueError):
                st = None
            try:
                self.followed.emit(st)
            except RuntimeError:           # Fenster zu
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_followed(self, st):
        self.asking = False
        if st is None:
            if self.follow:
                self.tell(tr("DartBridge ist gerade nicht erreichbar. Wähle ein anderes Design, dann brauchst du es dafür nicht."))
            return
        new = st != getattr(self, "bridge", None)
        self.bridge = st
        if self.follow and self.d.now != st:
            self.d.now = copy.deepcopy(st)     # sonst aendert der Editor auch die Kachel
            self.show_all()
        if new:
            self.waiting.append("own")
            self.drawer.start()

    def refresh(self):
        off, last = self.cfg.autodarts_off, len(TABS) - 1
        self.tabs.button(last).setVisible(not off)
        if off and self.stack.currentIndex() == last:
            self.open_tab(0)

    def shown(self):
        self.asked = time.monotonic()
        self.show_all()
        if self.follow or not self.cfg.board_sync:
            self.ask_bridge()
        self.drawer.start()

    # ------------------------------------------------------------ Abgleich
    def show_link(self, problem=None):
        if not self.cfg.board_sync:
            text = tr("Beide zeigen dasselbe Design und haben dieselben eigenen Designs und Logos.")
        elif problem:
            text = str(problem) + (" " + tr("Änderungen gleicht DartDeck später ab.") if problem.gone else "")
        elif self.last is None:
            text = tr("Wird abgeglichen …")
        else:
            text = tr("DartDeck und DartBridge sind auf demselben Stand.")
            if self.left:
                text = tr("Nicht alles passt auf beide Seiten, denn mehr als {most} eigene Designs gehen nicht. Lösche "
                          "welche, dann kommt der Rest nach.", most=designs.MOST)
        self.link.set(self.cfg.board_sync)
        self.link.text.setText(text)

    def set_sync(self, on):
        self.store()
        self.cfg.board_sync = on
        self.cfg.save()
        self.last, self.left = None, 0
        self.turn += 1                     # ein laufender Abgleich zaehlt nicht mehr
        abgleich.forget()
        self.show_link()
        self.show_tiles()
        self.show_state()
        self.exchange()

    def mine(self):
        return copy.deepcopy({"now": self.d.now, "own": self.d.own, "gone": self.d.gone})

    def exchange(self):
        """Im Hintergrund abgleichen, wenn hier nichts mehr zu speichern ist."""
        if not self.cfg.board_sync or self.syncing or self.dirty:
            return
        self.syncing = True
        here, turn, follow, last = self.mine(), self.turn, self.follow, self.last

        def run():
            result = problem = None
            try:
                result = abgleich.run(self.cfg.dartbridge, here, abgleich.load(), follow, thumb, last)
            except abgleich.Again:
                result = "nochmal"
            except abgleich.Problem as e:
                problem = e
            except Exception as e:  # noqa: BLE001     sonst stuende der Abgleich still, ohne dass es jemand merkt
                problem = abgleich.Problem(f"{type(e).__name__}: {e}")
            try:
                self.synced.emit((here, turn, result), problem)
            except RuntimeError:           # Fenster zu
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_synced(self, answer, problem):
        self.syncing = False
        here, turn, result = answer
        if turn != self.turn or result == "nochmal":
            return
        if problem:
            self.last = None
        elif result:
            new, shared, self.left, self.last = result
            now = self.mine()
            if now != here:                # inzwischen ging es hier weiter: beides zusammenfuehren
                new = abgleich.merge(here, now, new)[0]
            try:
                self.take_over(now, new)
                abgleich.store(shared)
            except OSError as e:
                self.last, problem = None, abgleich.Problem(tr("Das Design ließ sich nicht speichern.") + f" {e}")
        self.show_link(problem)

    def take_over(self, now, new):
        """Den abgeglichenen Stand hier einsetzen."""
        follow, self.follow = self.follow, False
        if new == now and not follow and self.cfg.board == "mine":
            return
        self.d.now, self.d.own, self.d.gone = (copy.deepcopy(new[k]) for k in ("now", "own", "gone"))
        self.d.save()
        if follow or (new["own"], new["gone"]) != (now["own"], now["gone"]):
            self.show_tiles()
        if new != now:
            self.tell("")                  # „Rueckgaengig“ wuerde auch das Neue aus DartBridge wegnehmen
        self.show_all()
        self.win.set_board("mine")

    def earlier(self):
        items = abgleich.lost(self.d.own, self.d.now)
        window = Earlier(self.win, items)
        if not items or window.exec() != QDialog.Accepted:
            return
        if len(self.d.own) >= designs.MOST:
            return self.keep("")
        x, before = next(x for x in items if x["id"] == window.chosen), self.d.snapshot()
        self.d.now = copy.deepcopy(x["st"])
        self.keep(self.d.free(x["name"]))
        self.tell(tr("„{name}“ ist wieder da.", name=self.d.name()), before)

    def set_state(self, state):
        self.exchange()
        if self.isVisible() and self.follow and time.monotonic() - getattr(self, "asked", 0) > 2:
            self.asked = time.monotonic()
            self.ask_bridge()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.store()
