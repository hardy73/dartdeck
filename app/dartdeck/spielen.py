"""Ansicht „Spielen“: installierte Apps als Kacheln, ein Tipp startet."""
from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QTextLayout, QTextOption
from PySide6.QtWidgets import (QBoxLayout, QButtonGroup, QHBoxLayout, QPushButton, QScroller, QScrollerProperties, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import autodarts, ui
from .sprache import tr

# Darstellung: (Symbol, Mindestbreite, Rand, Abstand, Schriftgroesse, Zeilen fuer den Namen)
MODES = {"big": (128, 210, 20, 16, 20, 2), "compact": (72, 120, 12, 12, 16, 2), "list": (64, 0, 14, 12, 22, 1)}
SIZES = (75, 100, 125, 150, 175, 200)      # Prozent, in den Einstellungen waehlbar


def measures(mode, percent):
    """Zeile aus MODES in der gewaehlten Groesse; Schrift und Breite bleiben auch klein brauchbar."""
    icon, least, pad, gap, font, count = MODES[mode]
    return (icon * percent // 100, least and max(110, least * percent // 100), pad, gap,
            max(15, font * percent // 100), count)


def wrap(text, font, width, count):
    """Text auf hoechstens count Zeilen verteilen, der Rest wird mit … gekuerzt."""
    layout = QTextLayout(text, font)
    layout.setTextOption(QTextOption(Qt.AlignLeft))
    layout.beginLayout()
    starts = []
    while (line := layout.createLine()).isValid():
        line.setLineWidth(max(1, width))
        starts.append(line.textStart())
    layout.endLayout()
    parts = [text[a:b].strip() for a, b in zip(starts, starts[1:] + [len(text)])]
    if len(parts) > count:
        parts[count - 1:] = [text[starts[count - 1]:]]
    fm = QFontMetrics(font)
    return [fm.elidedText(part, Qt.ElideRight, width) for part in parts]


class Tile(QPushButton):
    """Eine App; die ganze Flaeche ist der Knopf."""

    def __init__(self, app, mode, percent, parent):
        super().__init__(parent)
        self.app, self.key, self.mode = app, (app.name, app.icon), mode
        self.kind = tr("Browser") if app.url else "Android"
        self.icon_size, _, self.pad, _, size, self.count = measures(mode, percent)
        self.type = QFont(self.font())
        self.type.setPixelSize(size)
        self.type.setWeight(QFont.DemiBold)
        self.line = QFontMetrics(self.type).height()
        self.picture = ui.app_picture(app, self.icon_size * 2).pixmap()      # doppelt: scharf auf HiDPI
        self.active = False                # diese App wurde gerade gestartet
        self.setAccessibleName(tr("{name} starten", name=app.name) + f" ({self.kind})")
        self.setAutoDefault(False)
        self.setFocusPolicy(Qt.TabFocus)   # nach einem Tipp bleibt kein Rahmen stehen

    def lines(self, width):
        used = self.icon_size + 110 + 2 * self.pad if self.mode == "list" else 20      # rechts steht das Schild
        return wrap(self.app.name, self.type, width - used, self.count)

    def height_for(self, count):
        text = 0 if self.mode == "list" else 12 + count * self.line
        return self.icon_size + 2 * self.pad + text

    # Beim Anordnen gehoert die Kachel dem Raster: ziehen statt starten
    def grid(self):
        return self.parentWidget()

    def mousePressEvent(self, e):
        if not self.grid().editing:
            super().mousePressEvent(e)
        elif e.button() == Qt.LeftButton:
            self.grid().grab_tile(self, e.position().toPoint())

    def mouseMoveEvent(self, e):
        if not self.grid().editing:
            super().mouseMoveEvent(e)
        elif self.grid().held is self:
            self.grid().drag_to(self.mapToParent(e.position().toPoint()))

    def mouseReleaseEvent(self, e):
        if not self.grid().editing:
            super().mouseReleaseEvent(e)
        elif self.grid().held is self:
            self.grid().drop()

    def keyPressEvent(self, e):
        step = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}.get(e.key())
        if self.grid().editing:
            if step:
                self.grid().push(self, *step)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not e.isAutoRepeat():
                self.click()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        held = self.grid().held is self
        down, s = self.isDown() or self.active or held, self.icon_size
        if not (self.isEnabled() or down):
            p.setOpacity(.4)
        p.setPen(QPen(QColor(ui.GREEN), 3) if down or self.hasFocus() else Qt.NoPen)
        p.setBrush(QColor(42, 106, 77, 235) if down else QColor(26, 32, 41, 232))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 16, 16)
        row = self.mode == "list"
        pic = QRectF(self.pad if row else (self.width() - s) / 2, self.pad, s, s)
        if self.picture.isNull():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#263140"))
            p.drawRoundedRect(pic, s * .2, s * .2)
            font = QFont(self.type)
            font.setPixelSize(s // 2)
            p.setFont(font)
            p.setPen(QColor("#e8edf3"))
            p.drawText(pic, Qt.AlignCenter, self.app.name[:1].upper())
        else:
            p.drawPixmap(pic, self.picture, QRectF(self.picture.rect()))
        self.badge(p, pic, row)
        p.setFont(self.type)
        p.setPen(QColor("#e8edf3"))
        lines = self.lines(self.width())
        if row:
            left = pic.right() + 20
            p.drawText(QRectF(left, 0, self.width() - left, self.height()), Qt.AlignVCenter | Qt.TextSingleLine,
                       lines[0] if lines else "")
        else:
            for i, text in enumerate(lines):
                p.drawText(QRectF(0, pic.bottom() + 12 + i * self.line, self.width(), self.line),
                           Qt.AlignCenter | Qt.TextSingleLine, text)


    def badge(self, p, pic, row):
        """Schild „Android“ oder „Browser“: auf dem unteren Rand des Symbols, in der Liste rechts."""
        font = QFont(self.font())
        font.setPixelSize(14 if row else 12)
        font.setWeight(QFont.DemiBold)
        fm = QFontMetrics(font)
        w, h = fm.horizontalAdvance(self.kind) + 18, fm.height() + 4
        box = (QRectF(self.width() - self.pad - w, (self.height() - h) / 2, w, h) if row
               else QRectF((self.width() - w) / 2, pic.bottom() - h + 8, w, h))
        p.setPen(QPen(QColor("#141922"), 2))
        p.setBrush(QColor("#2b62b8" if self.app.url else "#23754f"))
        p.drawRoundedRect(box, h / 2, h / 2)
        p.setFont(font)
        p.setPen(QColor("#ffffff"))
        p.drawText(box, Qt.AlignCenter, self.kind)


class Grid(QWidget):
    """Kacheln auf einem Raster. Ohne eigene Anordnung liegen sie der Reihe nach, sonst dort, wo der Benutzer sie
    hingelegt hat, Luecken eingeschlossen. cells {Paketname: [Spalte, Zeile]}, align left | center | fill."""
    moved = Signal()                       # der Benutzer hat eine Kachel verschoben
    EDGE = 70                              # so nah am Rand blaettert das Raster beim Ziehen mit

    def __init__(self):
        super().__init__()
        self.tiles, self.mode, self.percent = [], "big", 100
        self.cells, self.align, self.editing = {}, "fill", False
        self.held, self.offset, self.target = None, QPoint(), None
        self.cols, self.rows, self.height_, self.edges = 1, 1, 1, []
        self.area = None                   # Rollbereich, von Spielen gesetzt
        self.scroll = QTimer(self, interval=16)
        self.scroll.timeout.connect(self.scroll_on)

    def places(self, cols):
        """[(Spalte, Zeile)] je Kachel. Passt die Anordnung nicht in die Breite, ruecken alle der Reihe nach auf."""
        mine = {t: tuple(self.cells[t.app.package]) for t in self.tiles if t.app.package in self.cells}
        if any(c >= cols for c, _ in mine.values()):
            order = {t: i for i, t in enumerate(sorted(mine, key=lambda t: mine[t][::-1]))}
            mine = {t: (i % cols, i // cols) for t, i in order.items()}
        used, out = set(), {}
        for t, cell in mine.items():
            if cell not in used:
                used.add(cell)
                out[t] = cell
        last = max((r * cols + c for c, r in used), default=-1)
        for t in self.tiles:               # neue Apps kommen ans Ende, Luecken bleiben
            if t not in out:
                last += 1
                out[t] = last % cols, last // cols
        return [out[t] for t in self.tiles]

    def arrange(self):
        if not self.tiles:
            return
        _, least, _, gap, _, _ = measures(self.mode, self.percent)
        width, cols = self.width(), 1
        if self.mode != "list":
            cols = max(1, (width + gap) // (least + gap))
            if self.align == "fill" and not self.cells and not self.editing:
                cols = min(cols, max(3, len(self.tiles)))      # wenige Apps: breitere Kacheln, hoechstens ein Drittel
        room = width - gap * (cols - 1)
        left = 0
        if self.align != "fill":
            each = least or min(width, 620 * max(100, self.percent) // 100)
            room = min(room, each * cols)
            left = (width - room - gap * (cols - 1)) // 2 if self.align == "center" else 0
        self.edges = [(left + room * c // cols + gap * c, left + room * (c + 1) // cols + gap * c) for c in range(cols)]
        self.cols, self.gap = cols, gap
        self.height_ = self.tiles[0].height_for(max(len(t.lines(room // cols)) for t in self.tiles))
        self.at = dict(zip(self.tiles, self.places(cols)))
        self.rows = max(r for _, r in self.at.values()) + 1
        if self.align == "center" and not self.editing:        # in die Mitte gehoeren die Kacheln, nicht das leere Raster
            used = [c for c, _ in self.at.values()]
            a, b = self.edges[min(used)][0], self.edges[max(used)][1]
            self.edges = [(x + (width - a - b) // 2, y + (width - a - b) // 2) for x, y in self.edges]
        if self.editing:                   # freie Zeilen zum Ablegen
            view = self.area.viewport().height() if self.area else 0
            self.rows = max(self.rows + 1, (view + gap) // (self.height_ + gap))
        for t, cell in self.at.items():
            if t is not self.held:
                t.setGeometry(self.rect_of(cell))
        self.setMinimumHeight(self.rows * (self.height_ + gap) - gap)
        self.update()

    def rect_of(self, cell):
        a, b = self.edges[cell[0]]
        return QRect(a, cell[1] * (self.height_ + self.gap), b - a, self.height_)

    def cell_at(self, point):
        """Feld, dessen Mitte am naechsten liegt."""
        col = min(range(self.cols), key=lambda c: abs(sum(self.edges[c]) / 2 - point.x()))
        return col, max(0, min(self.rows - 1, round((point.y() - self.height_ / 2) / (self.height_ + self.gap))))

    # ------------------------------------------------------------ Verschieben
    def grab_tile(self, tile, point):
        self.held, self.offset, self.target = tile, point, self.at[tile]
        tile.raise_()
        tile.update()
        self.scroll.start()

    def drag_to(self, point):
        corner = point - self.offset
        self.held.move(corner)
        self.target = self.cell_at(corner + QPoint(self.held.width() // 2, self.held.height() // 2))
        self.update()

    def scroll_on(self):
        """Am oberen oder unteren Rand weiterblaettern."""
        if not (self.area and self.held):
            return
        bar, view = self.area.verticalScrollBar(), self.area.viewport()
        y = view.mapFromGlobal(self.held.mapToGlobal(self.offset)).y()
        step = -12 if y < self.EDGE else 12 if y > view.height() - self.EDGE else 0
        old = bar.value()
        bar.setValue(old + step)
        if bar.value() != old:
            self.drag_to(self.held.pos() + self.offset + QPoint(0, bar.value() - old))

    def drop(self):
        tile, self.held = self.held, None
        self.scroll.stop()
        tile.update()
        self.put(tile, self.target)

    def push(self, tile, dx, dy):
        c, r = self.at[tile]
        if 0 <= c + dx < self.cols and 0 <= r + dy < self.rows:
            self.put(tile, (c + dx, r + dy))

    def put(self, tile, cell):
        """Ablegen; liegt dort schon eine Kachel, tauschen beide. In der Liste ruecken die anderen auf."""
        old = self.at[tile]
        if cell != old:
            if self.cols == 1 and self.mode == "list":
                order = sorted((t for t in self.tiles if t is not tile), key=lambda t: self.at[t][1])
                order.insert(min(cell[1], len(order)), tile)
                self.at = {t: (0, i) for i, t in enumerate(order)}
            else:
                other = next((t for t, at in self.at.items() if at == cell), None)
                if other:
                    self.at[other] = old
                self.at[tile] = cell
            self.cells = {t.app.package: list(at) for t, at in self.at.items()}
            self.moved.emit()
        self.arrange()

    def paintEvent(self, _):
        if not self.editing or not self.tiles:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for r in range(self.rows):
            for c in range(self.cols):
                aim = self.held is not None and (c, r) == self.target
                p.setPen(QPen(QColor(ui.GREEN if aim else "#8593a3"), 3 if aim else 1.5, Qt.SolidLine if aim else Qt.DashLine))
                p.setBrush(QColor(12, 15, 20, 150))
                p.drawRoundedRect(QRectF(self.rect_of((c, r))).adjusted(2, 2, -2, -2), 16, 16)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.arrange()


class Spielen(ui.View):
    title, icon = tr("Spielen"), "play"
    dim = 1

    def __init__(self, win):
        super().__init__(win, tr("Spielen"))
        self.locked, self.look, self.editing, self.known = False, None, False, None
        self.modes, self.group = {}, QButtonGroup(self)
        for mode, text in (("big", tr("Groß")), ("compact", tr("Kompakt")), ("list", tr("Liste"))):
            b = ui.button(text, lambda m=mode: self.win.set_tiles(m))
            b.setCheckable(True)
            b.setAccessibleName(tr("Darstellung {text}", text=text))
            b.setFocusPolicy(Qt.TabFocus)
            b.setStyleSheet("QPushButton:focus { border: 2px solid #e8edf3; }"      # gruen heisst hier: ausgewaehlt
                            "QPushButton:checked:disabled { background: #1a3328; border: 2px solid #2f6b50; }")
            self.group.addButton(b)
            self.top.addWidget(b)
            self.modes[mode] = b
        self.b_edit = ui.button(tr("Anordnen"), lambda: self.edit(True))
        self.b_edit.setFocusPolicy(Qt.TabFocus)
        self.top.addWidget(self.b_edit)

        self.tools = ui.card()             # nur beim Anordnen
        bar = self.bar = QBoxLayout(QBoxLayout.LeftToRight, self.tools)
        bar.setContentsMargins(18, 12, 12, 12)
        bar.setSpacing(12)
        self.tip = ui.label("", wrap=True)
        bar.addWidget(self.tip, 1)
        aligns, self.aligns, self.align_group = QHBoxLayout(), {}, QButtonGroup(self)
        aligns.setSpacing(8)
        for align, text in (("left", tr("Links")), ("center", tr("Mittig")), ("fill", tr("Ganze Breite"))):
            b = ui.button(text, lambda a=align: self.set_align(a))
            b.setCheckable(True)
            self.align_group.addButton(b)
            aligns.addWidget(b)
            self.aligns[align] = b
        bar.addLayout(aligns)
        ends = QHBoxLayout()
        ends.setSpacing(8)
        self.b_reset = ui.button(tr("Zurücksetzen"), self.reset)
        ends.addWidget(self.b_reset)
        ends.addWidget(ui.button(tr("Fertig"), lambda: self.edit(False), "primary"))
        bar.addLayout(ends)
        self.tools.hide()
        self.box.addWidget(self.tools)

        self.grid = Grid()
        self.area = ui.scroll_area(self.grid)
        self.area.setFocusPolicy(Qt.NoFocus)
        self.grid.area = self.area
        self.grid.moved.connect(self.keep)
        scroller = QScroller.scroller(self.area.viewport())
        props = scroller.scrollerProperties()      # Kachel soll sofort reagieren, nicht erst nach 0,25 s
        props.setScrollMetric(QScrollerProperties.MousePressEventDelay, .06)
        scroller.setScrollerProperties(props)

        empty = QWidget()
        box = QVBoxLayout(empty)
        box.setSpacing(18)
        box.addStretch()
        self.none, self.none_more = ui.label("", "title", wrap=True), ui.label("", "muted", wrap=True)
        for lab in (self.none, self.none_more):
            lab.setAlignment(Qt.AlignCenter)
            box.addWidget(lab)
        self.fetch = ui.button(tr("Neue Apps holen"), self.to_apps, "primary")
        self.fetch.setStyleSheet("min-width: 280px; min-height: 84px; font-size: 22px;")
        box.addSpacing(8)
        box.addWidget(self.fetch, 0, Qt.AlignCenter)
        box.addStretch()

        self.stack = QStackedWidget()
        self.stack.addWidget(self.area)
        self.stack.addWidget(empty)
        self.box.addWidget(self.stack, 1)

        self.status = ui.card()
        row = QHBoxLayout(self.status)
        row.setContentsMargins(18, 14, 18, 14)
        row.setSpacing(12)
        self.dot, self.board, self.android = ui.label(), ui.label(), ui.label(name="muted", wrap=True)
        self.dot.setFixedSize(16, 16)
        row.addWidget(self.dot)
        row.addWidget(self.board)
        row.addSpacing(16)
        row.addWidget(self.android, 1)
        self.box.addWidget(self.status)
        self.set_state(win.state if hasattr(win, "state") else ui.State())

    # ------------------------------------------------------------ Anordnen
    def place(self):
        """Vollbild und Fenster und jede Darstellung haben ihre eigene Anordnung."""
        return f"{'full' if self.win.full() else 'window'}/{self.grid.mode}"

    def load(self):
        saved = self.cfg.layouts.get(self.place()) or {}
        cells = saved.get("cells") or {}
        self.grid.cells = {k: v for k, v in cells.items() if isinstance(v, list) and len(v) == 2
                           and all(isinstance(x, int) and x >= 0 for x in v)}
        self.grid.align = saved.get("align") if saved.get("align") in self.aligns else "fill"
        self.aligns[self.grid.align].setChecked(True)
        self.b_reset.setEnabled(bool(saved))
        self.tip.setText(tr("Ziehe die Einträge in die gewünschte Reihenfolge.") if self.grid.mode == "list" else
                         tr("Ziehe die Kacheln dorthin, wo du sie haben willst. Lücken sind erlaubt."))

    def keep(self):
        """cells von Apps, die gerade fehlen, bleiben gemerkt, solange ihr Feld frei ist."""
        old = (self.cfg.layouts.get(self.place()) or {}).get("cells") or {}
        used = [list(v) for v in self.grid.cells.values()]
        cells = {**{k: v for k, v in old.items() if list(v) not in used}, **self.grid.cells}
        self.cfg.layouts[self.place()] = {"cells": cells, "align": self.grid.align}
        self.cfg.save()
        self.b_reset.setEnabled(True)

    def set_align(self, align):
        self.grid.align = align
        self.keep()
        self.grid.arrange()

    def reset(self):
        self.cfg.layouts.pop(self.place(), None)
        self.cfg.save()
        self.load()
        self.grid.arrange()

    def edit(self, on):
        self.editing = self.grid.editing = on
        self.grid.held = None
        self.grid.scroll.stop()
        self.tools.setVisible(on)
        self.show_buttons()
        if on:                             # sonst blaettert der Finger, statt die Kachel zu ziehen
            QScroller.ungrabGesture(self.area.viewport())
        else:
            self.touch_scroll()
        self.load()
        self.grid.arrange()
        QTimer.singleShot(0, self, self.grid.arrange)      # erst dann steht die neue Hoehe des Bereichs fest

    def touch_scroll(self):
        QScroller.grabGesture(self.area.viewport(), QScroller.LeftMouseButtonGesture)

    def show_buttons(self):
        some = bool(self.grid.tiles)
        for b in self.modes.values():      # wenig Platz: die Darstellung gibt es auch in den Einstellungen
            b.setVisible(some and not self.editing and not self.win.guarded and self.width() >= ui.TIGHT)
        self.b_edit.setVisible(some and not self.editing and not self.win.guarded)
        self.fetch.setVisible(not self.win.guarded)
        self.tip.setVisible(self.height() >= 700)
        self.status.setHidden(self.editing and self.height() < 700)

    def hideEvent(self, e):
        super().hideEvent(e)
        if self.editing:
            self.edit(False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.show_buttons()
        self.bar.setDirection(QBoxLayout.LeftToRight if self.width() >= 1100 else QBoxLayout.TopToBottom)

    def refresh(self):
        mode = self.cfg.tiles if self.cfg.tiles in MODES else "big"
        percent = self.cfg.tile_size if self.cfg.tile_size in SIZES else 100
        apps = [a for a in self.cfg.apps if a.installed] + self.cfg.web
        if autodarts.installed():
            apps.insert(0, self.win.autodarts)     # ohne eigene Anordnung die erste Kachel
        some = self.some = bool(apps)
        apps = [a for a in apps if a.package not in self.cfg.hidden]
        self.none.setText(tr("Alle Apps sind ausgeblendet") if some else tr("Noch keine App installiert"))
        self.none_more.setText(tr("Unter „Apps verwalten“ blendest du sie wieder ein.") if some else
                               tr("Hol dir deine erste Dart-App, danach startest du sie hier mit einem Tipp."))
        self.fetch.setText(tr("Apps verwalten") if some else tr("Neue Apps holen"))
        self.modes[mode].setChecked(True)
        self.stack.setCurrentIndex(0 if apps else 1)
        old, place = self.grid.tiles, (self.win.full(), mode)
        if place == self.known and (mode, percent) == (self.grid.mode, self.grid.percent) and len(old) == len(apps) and all(
                t.app is a and t.key == (a.name, a.icon) for t, a in zip(old, apps)):
            return
        self.known = place
        focus = next((t.app.package for t in old if t.hasFocus()), None)
        active = next((t.app.package for t in old if t.active), None)
        self.grid.mode, self.grid.percent = mode, percent
        self.grid.held = None
        self.grid.tiles = [Tile(a, mode, percent, self.grid) for a in apps]
        self.load()
        self.show_buttons()
        for t in self.grid.tiles:
            t.clicked.connect(lambda _=False, tile=t: self.start(tile))
            t.setEnabled(not self.locked)
            t.active = t.app.package == active
            t.show()
        self.grid.arrange()
        for t in self.grid.tiles:
            if t.app.package == focus:
                t.setFocus()
        for t in old:
            t.hide()
            t.deleteLater()

    def start(self, tile):
        tile.active = True                 # bleibt hervorgehoben, bis die App wieder zu ist
        tile.update()
        if tile.app is self.win.autodarts:
            self.win.open_autodarts()
        elif tile.app.url:
            self.win.open_web(tile.app)
        else:
            self.win.run(app=tile.app)

    def to_apps(self):
        self.win.go("verwalten")
        if not self.some:
            self.win.views["verwalten"].to_new()

    def set_state(self, state):
        self.locked = state.busy
        if state.busy and self.editing:
            self.edit(False)
        for t in self.grid.tiles:
            t.setEnabled(not state.busy)
            if t.active and not state.busy:
                t.active = False
                t.update()
        for b in (*self.modes.values(), self.b_edit, self.fetch):
            b.setEnabled(not state.busy)
        if state.busy:
            look = ((ui.AMBER, tr("App wird beendet …")) if state.ending else (ui.GREEN, tr("App läuft"))) + ("", False)
        else:
            look = (state.board_color, state.board_text, state.android_text, bool(state.problem))
        if look == self.look:
            return
        self.look = look
        color, board, android, problem = look
        self.dot.setStyleSheet(f"background: {color}; border-radius: 8px;")
        self.board.setStyleSheet(f"color: {color};")
        self.board.setText(board)
        self.board.setVisible(not problem)         # das Problem braucht den Platz und die Aufmerksamkeit
        self.dot.setVisible(not problem)
        self.android.setText(f"⚠  {android}" if problem else android)
        self.android.setStyleSheet("color: #ffc9c4; font-size: 20px; font-weight: 600;" if problem else "")
        self.status.setStyleSheet(f"QFrame#card {{ background: #4a2327; border: 2px solid {ui.RED}; }}"
                                  if problem else "")
