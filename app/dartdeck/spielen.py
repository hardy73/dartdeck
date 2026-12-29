"""Ansicht „Spielen“: installierte Apps als Kacheln, ein Tipp startet."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QTextLayout, QTextOption
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QPushButton, QScroller, QScrollerProperties, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import autodarts, ui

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
        self.icon_size, _, self.pad, _, size, self.count = measures(mode, percent)
        self.type = QFont(self.font())
        self.type.setPixelSize(size)
        self.type.setWeight(QFont.DemiBold)
        self.line = QFontMetrics(self.type).height()
        self.picture = ui.app_picture(app, self.icon_size * 2).pixmap()      # doppelt: scharf auf HiDPI
        self.active = False                # diese App wurde gerade gestartet
        self.setAccessibleName(f"{app.name} starten")
        self.setAutoDefault(False)
        self.setFocusPolicy(Qt.TabFocus)   # nach einem Tipp bleibt kein Rahmen stehen

    def lines(self, width):
        used = self.icon_size + 20 + 2 * self.pad if self.mode == "list" else 20
        return wrap(self.app.name, self.type, width - used, self.count)

    def height_for(self, count):
        text = 0 if self.mode == "list" else 12 + count * self.line
        return self.icon_size + 2 * self.pad + text

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not e.isAutoRepeat():
                self.click()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        down, s = self.isDown() or self.active, self.icon_size
        if not (self.isEnabled() or down):
            p.setOpacity(.4)
        p.setPen(QPen(QColor(ui.GREEN), 3) if down or self.hasFocus() else Qt.NoPen)
        p.setBrush(QColor("#2a6a4d" if down else "#1a2029"))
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


class Grid(QWidget):
    """Ordnet die Kacheln an; so viele Spalten, wie in die Breite passen."""

    def __init__(self):
        super().__init__()
        self.tiles, self.mode, self.percent = [], "big", 100

    def arrange(self):
        if not self.tiles:
            return
        _, least, _, gap, _, _ = measures(self.mode, self.percent)
        cols = 1
        if self.mode != "list":            # wenige Apps: breitere Kacheln, aber nicht ueber ein Drittel
            cols = max(1, min((self.width() + gap) // (least + gap), max(3, len(self.tiles))))
        room = self.width() - gap * (cols - 1)
        height = self.tiles[0].height_for(max(len(t.lines(room // cols)) for t in self.tiles))
        for i, t in enumerate(self.tiles):
            row, col = divmod(i, cols)
            x, end = room * col // cols, room * (col + 1) // cols
            t.setGeometry(x + gap * col, row * (height + gap), end - x, height)
        rows = (len(self.tiles) + cols - 1) // cols
        self.setMinimumHeight(rows * (height + gap) - gap)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.arrange()


class Spielen(ui.View):
    title, icon = "Spielen", "play"

    def __init__(self, win):
        super().__init__(win, "Spielen")
        self.locked, self.look = False, None
        self.modes, self.group = {}, QButtonGroup(self)
        for mode, text in (("big", "Groß"), ("compact", "Kompakt"), ("list", "Liste")):
            b = ui.button(text, lambda m=mode: self.win.set_tiles(m))
            b.setCheckable(True)
            b.setAccessibleName(f"Darstellung {text}")
            b.setFocusPolicy(Qt.TabFocus)
            b.setStyleSheet("QPushButton:focus { border: 2px solid #e8edf3; }"      # gruen heisst hier: ausgewaehlt
                            "QPushButton:checked:disabled { background: #1a3328; border: 2px solid #2f6b50; }")
            self.group.addButton(b)
            self.top.addWidget(b)
            self.modes[mode] = b

        self.grid = Grid()
        self.area = ui.scroll_area(self.grid)
        self.area.setFocusPolicy(Qt.NoFocus)
        scroller = QScroller.scroller(self.area.viewport())
        props = scroller.scrollerProperties()      # Kachel soll sofort reagieren, nicht erst nach 0,25 s
        props.setScrollMetric(QScrollerProperties.MousePressEventDelay, .06)
        scroller.setScrollerProperties(props)

        empty = QWidget()
        box = QVBoxLayout(empty)
        box.setSpacing(18)
        box.addStretch()
        for lab in (ui.label("Noch keine App installiert", "title", wrap=True),
                    ui.label("Hol dir deine erste Dart-App, danach startest du sie hier mit einem Tipp.", "muted",
                             wrap=True)):
            lab.setAlignment(Qt.AlignCenter)
            box.addWidget(lab)
        self.fetch = ui.button("Neue Apps holen", lambda: self.win.go("neu"), "primary")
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

    def refresh(self):
        mode = self.cfg.tiles if self.cfg.tiles in MODES else "big"
        percent = self.cfg.tile_size if self.cfg.tile_size in SIZES else 100
        apps = [a for a in self.cfg.apps if a.installed]
        if autodarts.installed():
            apps.insert(0, self.win.autodarts)     # immer die erste Kachel
        self.modes[mode].setChecked(True)
        for b in self.modes.values():
            b.setVisible(bool(apps))
        self.stack.setCurrentIndex(0 if apps else 1)
        old = self.grid.tiles
        if (mode, percent) == (self.grid.mode, self.grid.percent) and len(old) == len(apps) and all(
                t.app is a and t.key == (a.name, a.icon) for t, a in zip(old, apps)):
            return
        focus = next((t.app.package for t in old if t.hasFocus()), None)
        active = next((t.app.package for t in old if t.active), None)
        self.grid.mode, self.grid.percent = mode, percent
        self.grid.tiles = [Tile(a, mode, percent, self.grid) for a in apps]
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
        else:
            self.win.run(app=tile.app)

    def set_state(self, state):
        self.locked = state.busy
        for t in self.grid.tiles:
            t.setEnabled(not state.busy)
            if t.active and not state.busy:
                t.active = False
                t.update()
        for b in (*self.modes.values(), self.fetch):
            b.setEnabled(not state.busy)
        if state.busy:
            look = ((ui.AMBER, "App wird beendet …") if state.ending else (ui.GREEN, "App läuft")) + ("", False)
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
