"""Ansicht „Einstellungen“: jede Aenderung gilt sofort."""
import threading

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from . import __version__, anzeige, core, scheibe, schritte, system, ui, updates, waydroid
from .spielen import SIZES

WIDE = 820                                 # ab dieser Breite steht die Liste der Bereiche links, sonst eine Auswahl oben

TURNS = (("Quer", 0), ("Kopfüber", 2), ("Hochkant links", 1), ("Hochkant rechts", 3))
TEXT = {s.key: (s.title, s.text) for s in schritte.STEPS}
# (Schalter, Titel, Text, liest den Zustand, stellt um); None = ueber den Root-Helfer
SYSTEM = (("autostart", "DartDeck startet automatisch", "Öffnet sich nach der Anmeldung von selbst.",
           system.autostart, system.set_autostart),
          ("performance", *TEXT["performance"], system.performance, None),
          ("screen", *TEXT["screen"], system.screen, system.set_screen),
          ("network", *TEXT["network"], system.network, None),
          ("autologin", *TEXT["autologin"], system.autologin, None),
          ("passwordless", *TEXT["passwordless"], system.passwordless, None))


class Einstellungen(ui.View):
    title, icon = "Einstellungen", "gear"
    diagnosed = Signal(str, bool)          # Meldung, True = Fehler
    system_read = Signal(object)           # {Schalter: an}
    previewed = Signal(str, str)           # Vorschau: Design, Pfad
    system_set = Signal(str)               # "" oder Fehlertext
    screens_read = Signal(object, object)  # Bildschirme (anzeige.py), sonst: Touchscreen, Tastatur, Zuordnung
    screens_set = Signal(str)              # "" oder Fehlertext

    def __init__(self, win):
        super().__init__(win, "Einstellungen")
        self.switches = []                 # [(QButtonGroup, Werte, liest den aktuellen Wert)]
        self.board = win.state.board
        self.busy = False
        self.setting = False               # eine Systemeinstellung wird gerade geaendert
        self.system_helper = waydroid.Helper("sys_helper.py")
        self.monitors, self.monitor, self.screens_busy = [], None, False
        self.sizes, self.size_group, self.touch_state = None, None, {}
        self.focused = None
        self.section_group, self.stack = QButtonGroup(self), QStackedWidget()
        side = self.side = QWidget()
        side.setFixedWidth(270)
        names = QVBoxLayout(side)
        names.setContentsMargins(0, 0, 12, 0)
        names.setSpacing(6)
        sections = (("Anzeige", [[self._tiles], [self._windows]]),
                    ("Hintergrund", [[self._designs], [self._background]]),
                    ("Bildschirm und Touch", [[self._screens], [self._keyboard]]),
                    ("Board", [[self._board]]),
                    ("Google und Apps", [[self._account]]),
                    ("System", [[self._system], [self._machine]]),
                    ("Updates", [[self._updates], [self._older]]),
                    ("Hilfe", [[self._help], [self._leave]]))
        self.pick = ui.combo([(name, i) for i, (name, _) in enumerate(sections)], 0)
        self.pick.activated.connect(self.open_section)
        for i, (name, columns) in enumerate(sections):
            b = ui.button(name, lambda n=i: self.open_section(n), "section")
            b.setCheckable(True)
            self.section_group.addButton(b, i)
            names.addWidget(b)
            self.stack.addWidget(ui.scroll_area(ui.Columns(columns)))
        names.addStretch()
        self.box.addWidget(self.pick)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(side)
        row.addWidget(self.stack, 1)
        self.box.addLayout(row, 1)
        self.open_section(0)
        self.looking = False               # Vorschaubilder werden gerade geholt
        self.previewed.connect(self.designs.show_picture)
        self.diagnosed.connect(self.on_diagnosed)
        self.system_read.connect(self.on_system)
        self.system_set.connect(self.on_system_set)
        self.screens_read.connect(self.on_screens)
        self.screens_set.connect(self.on_screens_set)
        self.screens_timer = QTimer(self, singleShot=True, interval=700)      # GNOME meldet jede Aenderung mehrfach
        self.screens_timer.timeout.connect(self.read_screens)
        qt = QGuiApplication.instance()
        for signal in (qt.screenAdded, qt.screenRemoved, qt.primaryScreenChanged):
            signal.connect(lambda *_: self.watch_screens())
        self.watch_screens()
        self.refresh()

    # ------------------------------------------------------------ Karten
    def _account(self, lay):
        lay.addWidget(ui.label("Google-Konto und Play Store", "heading", wrap=True))
        lay.addWidget(ui.label("Mit einem Google-Konto in Android installiert DartDeck Apps direkt aus dem Play Store. "
                               "Ein Assistent führt dich durch die Einrichtung.", "muted", wrap=True))
        self.b_account = ui.button("Einrichten oder Konto prüfen", lambda: self.win.waydroid(), "primary")
        lay.addWidget(self.b_account)

    def _board(self, lay):
        lay.addWidget(ui.label("Würfe in Android-Apps", "heading", wrap=True))
        self.board_row = ui.SwitchRow("Virtuelles Board von DartBridge", "DartBridge meldet sich in Android als Bluetooth-"
                                      "Dartboard. Die Apps verbinden sich damit und bekommen deine Würfe, erkannt von "
                                      "Autodarts oder einem Board mit Bluetooth.",
                                      lambda on: self.set_board("dartbridge" if on else "off"))
        self.board_row.layout().setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.board_row)
        lay.addWidget(ui.label("Ausgeschaltet findet keine App ein Board, dann gibst du die Würfe in der App von Hand ein. "
                               "Autodarts im Browser läuft davon unabhängig.", "muted", wrap=True))
        self.board_state = ui.label("", wrap=True)
        lay.addWidget(self.board_state)
        lay.addWidget(ui.label("Woher die Würfe kommen, stellst du in DartBridge unter „Quelle“ ein.", "muted", wrap=True))
        lay.addWidget(ui.button("DartBridge öffnen", lambda: self.win.go("dartbridge")))
        lay.addWidget(ui.button("In eigenem Browser öffnen", lambda: QDesktopServices.openUrl(QUrl(self.cfg.dartbridge))))

    def _tiles(self, lay):
        lay.addWidget(ui.label("Apps in „Spielen“", "heading", wrap=True))
        self._switch(lay, (("Große Kacheln", "big"), ("Kompakt", "compact"), ("Liste", "list")),
                     lambda: self.cfg.tiles, lambda mode: self.win.set_tiles(mode))
        lay.addSpacing(6)
        lay.addWidget(ui.label("Größe der Kacheln"))
        row = QHBoxLayout()
        row.setSpacing(12)
        self.smaller = ui.button("−  Kleiner", lambda: self.step_size(-1))
        self.larger = ui.button("+  Größer", lambda: self.step_size(1))
        self.size_text = ui.label("", "heading")
        self.size_text.setAlignment(Qt.AlignCenter)
        for w in (self.smaller, self.size_text, self.larger):
            row.addWidget(w, 1)
        lay.addLayout(row)
        lay.addSpacing(6)
        lay.addWidget(ui.label("Auf einem Raster verschieben und ausrichten kannst du die Kacheln unter „Spielen“ mit "
                               "„Anordnen“. Vollbild und Fenster merken sich ihre Anordnung getrennt.", "muted",
                               wrap=True))

    def _windows(self, lay):
        modes = (("Vollbild", True), ("Fenster", False))
        lay.addWidget(ui.label("Vollbild oder Fenster", "heading", wrap=True))
        lay.addWidget(ui.label("DartDeck selbst (mit Tastatur auch F11)", wrap=True))
        self._switch(lay, modes, lambda: self.cfg.window_full, lambda full: self.win.set_window_full(full))
        lay.addSpacing(6)
        lay.addWidget(ui.label("Android-Apps und Autodarts", wrap=True))
        self._switch(lay, modes, lambda: self.cfg.fullscreen, self.set_fullscreen)

    def _designs(self, lay):
        lay.addWidget(ui.label("Design des Dartboards", "heading", wrap=True))
        self.designs = ui.Previews([("own", "Wie in DartBridge")] + [(key, d[0]) for key, d in scheibe.DESIGNS.items()],
                                   self.pick_design)
        lay.addWidget(self.designs)
        lay.addWidget(ui.label("Das erste Bild zeigt das Design, das gerade in DartBridge eingestellt ist. Ist es gewählt, "
                               "übernimmt DartDeck jede Änderung nach wenigen Sekunden.", "muted", wrap=True))
        lay.addWidget(ui.button("Design in DartBridge ändern", lambda: self.win.go("dartbridge")))

    def _background(self, lay):
        lay.addWidget(ui.label("Dartboard im Hintergrund", "heading", wrap=True))
        self._switch(lay, (("Kräftig", "strong"), ("Dezent", "normal"), ("Aus", "off")),
                     lambda: self.cfg.background, lambda force: self.win.set_background(force))
        self.wall_row = ui.SwitchRow("Auch auf dem Schreibtisch", "Legt das Board als Hintergrundbild von Fedora fest. "
                                     "Ausgeschaltet kommt das vorherige Bild zurück.", self.win.set_wallpaper)
        self.wall_row.layout().setContentsMargins(0, 6, 0, 0)
        lay.addWidget(self.wall_row)

    def _keyboard(self, lay):
        lay.addWidget(ui.label("Tastatur", "heading"))
        self.keyboard_row = ui.SwitchRow(*TEXT["keyboard"], self.set_keyboard)
        self.keyboard_row.layout().setContentsMargins(0, 0, 0, 0)
        self.keyboard_row.set(False, False)
        lay.addWidget(self.keyboard_row)

    def _screens(self, lay):
        lay.addWidget(ui.label("Bildschirm", "heading"))
        self.no_screens = ui.label("Größe und Drehung stellst du hier nur unter GNOME ein.", "muted", wrap=True)
        lay.addWidget(self.no_screens)
        self.screens_box = QWidget()
        box = QVBoxLayout(self.screens_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        self.which = ui.combo([], None)
        self.which.activated.connect(self.pick_monitor)
        box.addWidget(self.which)
        box.addWidget(ui.label("Größe von allem auf dem Bildschirm", wrap=True))
        self.size_row = QHBoxLayout()
        self.size_row.setSpacing(12)
        box.addLayout(self.size_row)
        box.addSpacing(6)
        box.addWidget(ui.label("Bild drehen"))
        self.turns = self._switch(box, TURNS, lambda: self.monitor and self.monitor["turn"],
                                  lambda turn: self.change_screen(turn=turn), 2)
        box.addWidget(ui.label("Nach jeder Änderung fragt Fedora, ob sie bleiben soll. Ohne Antwort ist nach 20 "
                               "Sekunden alles wie vorher.", "muted", wrap=True))
        self.b_touch = ui.button("Touchscreen gehört zu diesem Bildschirm", self.set_touch_monitor)
        self.b_touch.setCheckable(True)
        box.addWidget(self.b_touch)
        self.b_login = ui.button("Für die Anmeldung übernehmen", self.set_login_screen)
        box.addWidget(self.b_login)
        self.screens_box.hide()
        lay.addWidget(self.screens_box)

    def _system(self, lay):
        lay.addWidget(ui.label("System", "heading"))
        self.system_rows = {}
        for key, title, text, _, _ in SYSTEM:
            self.system_rows[key] = row = ui.SwitchRow(title, text, lambda on, k=key: self.switch_system(k, on))
            row.layout().setContentsMargins(0, 0, 0, 0)
            row.set(False, False)
            lay.addWidget(row)

    def _machine(self, lay):
        lay.addWidget(ui.label("Rechner", "heading"))
        lay.addWidget(ui.label("Die Einrichtung installiert, was noch fehlt, und lässt alles Fertige in Ruhe.", "muted",
                               wrap=True))
        self.b_setup = ui.button("Einrichtung öffnen", lambda: self.win.setup())
        lay.addWidget(self.b_setup)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(ui.button("Neu starten", lambda: self.power("reboot")), 1)
        row.addWidget(ui.button("Ausschalten", lambda: self.power("poweroff"), "danger"), 1)
        lay.addLayout(row)

    def _updates(self, lay):
        lay.addWidget(ui.label("Updates", "heading"))
        self.update_state = ui.label(f"DartDeck {__version__}", wrap=True)
        lay.addWidget(self.update_state)
        self.update_hint = ui.label("", "muted", wrap=True)
        lay.addWidget(self.update_hint)
        row = ui.SwitchRow("Automatisch aktualisieren", "DartDeck lädt neue Fassungen selbst und spielt sie ein, wenn "
                           "gerade niemand spielt oder beim Beenden.", self.set_auto_update)
        row.layout().setContentsMargins(0, 0, 0, 0)
        row.set(self.cfg.auto_update)
        lay.addWidget(row)
        self.b_update = ui.button("Nach Updates suchen", self.update_now)
        lay.addWidget(self.b_update)
        self.update_asked = False
        self.show_update()

    def _older(self, lay):
        lay.addWidget(ui.label("Vorherige Version", "heading", wrap=True))
        self.back_text = ui.label("", "muted", wrap=True)
        lay.addWidget(self.back_text)
        self.b_back = ui.button("Zurück", self.go_back)
        lay.addWidget(self.b_back)
        self.show_older()

    def _help(self, lay):
        lay.addWidget(ui.label("Fehlersuche", "heading"))
        self.android_state = ui.label("", "muted", wrap=True)
        lay.addWidget(self.android_state)
        lay.addWidget(ui.label("Die Diagnose packt Protokolle zur Fehlersuche in eine Datei in deinem persönlichen "
                               "Ordner. Sie wird nirgendwohin geschickt.", "muted", wrap=True))
        self.b_diagnose = ui.button("Diagnose speichern", self.diagnose)
        lay.addWidget(self.b_diagnose)

    def _leave(self, lay):
        lay.addWidget(ui.label(f"DartDeck {__version__}", "heading"))
        lay.addWidget(ui.label("github.com/hardy73/dartdeck", "muted", wrap=True))
        lay.addWidget(ui.button("DartDeck beenden", self.leave, "danger"))

    def _switch(self, lay, options, read, write, columns=0):
        """Umschaltknoepfe nebeneinander; write(Wert) nur, wenn der Benutzer etwas anderes waehlt."""
        group, row = QButtonGroup(self), QGridLayout()
        columns = columns or len(options)
        row.setSpacing(12)
        for i, (text, value) in enumerate(options):
            b = ui.button(text, lambda v=value: v != read() and write(v))
            b.setCheckable(True)
            group.addButton(b, i)
            row.addWidget(b, i // columns, i % columns)
            row.setColumnStretch(i % columns, 1)
        lay.addLayout(row)
        self.switches.append((group, [value for _, value in options], read))
        return group

    # ------------------------------------------------------------ Anzeige
    def open_section(self, index):
        self.stack.setCurrentIndex(index)
        self.section_group.button(index).setChecked(True)
        self.pick.setCurrentIndex(index)
        if hasattr(self, "looking"):
            self.look_designs()

    def refresh(self):
        for group, values, read in self.switches:
            if read() in values:
                group.button(values.index(read())).setChecked(True)      # loest kein clicked aus
        self.designs.tiles[self.cfg.board if self.cfg.board in self.designs.tiles else "own"].setChecked(True)
        self.look_designs()
        self.wall_row.set(self.cfg.wallpaper)
        size = self.tile_size()
        self.size_text.setText(f"{size} %")
        self.smaller.setEnabled(size != SIZES[0])
        self.larger.setEnabled(size != SIZES[-1])
        self.show_board()

    def tile_size(self):
        return self.cfg.tile_size if self.cfg.tile_size in SIZES else 100

    def shown(self):
        self.refresh()
        self.show_older()
        self.read_system()
        self.read_screens()

    def set_state(self, state):
        self.board = state.board
        if state.busy != self.busy:
            self.busy = state.busy
            self.b_update.setEnabled(core.INSTALLED and not self.busy and not self.update_asked)
        self.b_account.setEnabled(not state.busy)
        self.b_setup.setEnabled(not state.busy)
        self.android_state.setText(state.android_text)
        self.refresh()

    def show_update(self, problem=""):
        offer = self.win.offer
        if self.update_asked and not self.win.seeking:
            self.update_asked = False
            hint = problem or ("" if offer else "DartDeck ist aktuell.")
        else:
            hint = ""
        if offer:
            hint = f"DartDeck {offer.version} ist da.\n{offer.news}".strip()
        self.update_hint.setText(hint)
        self.update_hint.setVisible(bool(hint))
        self.b_update.setText("Jetzt aktualisieren" if offer else "Nach Updates suchen")
        self.b_update.setEnabled(core.INSTALLED and not self.busy and not self.update_asked)

    def show_older(self):
        version = updates.previous()
        self.back_text.setText(
            f"DartDeck {version} ist noch aufgehoben, falls etwas nicht mehr so läuft wie vorher. Deine Apps und "
            "Einstellungen bleiben." if version else "Nach dem nächsten Update kannst du hier zur Version davor zurück.")
        self.b_back.setText(f"Zurück zu {version}")
        self.b_back.setVisible(bool(version))

    def show_board(self):
        """Nach dem Umschalten ist der letzte Zustand veraltet, bis das Hauptfenster neu gefragt hat."""
        off = self.cfg.bt_mode == "off"
        if not off and self.board == "off":
            text, color = "Wird geprüft …", ui.MUTED
        else:
            state = ui.State(board="off" if off else self.board)
            text, color = state.board_text, state.board_color
        self.board_row.set(not off)
        self.board_state.setText(f"●  {text}")
        self.board_state.setStyleSheet(f"color: {color}")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.side.setVisible(self.width() >= WIDE)
        self.pick.setVisible(self.width() < WIDE)

    def hold_focus(self):
        """Vor dem Sperren von Knoepfen: Sonst wandert der Fokus zum naechsten freien, und die Seite blaettert mit."""
        self.focused = self.focusWidget()
        self.setFocus()

    def release_focus(self):
        if self.focused and self.hasFocus():
            self.focused.setFocus()
        self.focused = None

    # ------------------------------------------------------------ Aktionen
    def set_auto_update(self, on):
        self.cfg.auto_update = on
        self.cfg.save()

    def update_now(self):
        if not self.win.offer:
            self.update_asked = True
            self.b_update.setEnabled(False)
            self.b_update.setText("Wird gesucht …")
            return self.win.seek_update()
        if ui.ask(self, "Update", f"DartDeck {self.win.offer.version} jetzt installieren?",
                  "DartDeck startet dabei neu, Android wird beendet.", "Installieren"):
            self.win.asked_update = True
            self.win.leave_for("update")

    def go_back(self):
        version = updates.previous()
        if version and ui.ask(self, "Vorherige Version", f"Zurück zu DartDeck {version}?",
                              "DartDeck startet dabei neu, Android wird beendet. Automatische Updates sind danach aus, "
                              "sonst käme die neue Version gleich wieder. Die Anordnung der Kacheln kann verloren gehen.",
                              "Zurück"):
            self.win.leave_for("back")

    def pick_design(self, key):
        self.win.set_board(key)
        self.refresh()

    def look_designs(self):
        """Vorschaubilder holen, solange man sie sieht; das Design aus DartBridge jedes Mal neu."""
        if self.looking or not self.designs.isVisible():
            return
        self.looking = True
        keys = ["own"] + [k for k in scheibe.DESIGNS if k not in self.designs.paths]

        def run():
            try:
                for key in keys:
                    self.previewed.emit(key, scheibe.preview(self.cfg, key))
            except (RuntimeError, core.AppError, OSError):     # Fenster zu oder Platte voll: dann ohne Bild
                pass
            self.looking = False
        threading.Thread(target=run, daemon=True).start()

    def set_board(self, mode):
        self.cfg.bt_mode = mode
        self.cfg.save()
        self.show_board()

    def step_size(self, step):
        i = SIZES.index(self.tile_size()) + step
        if 0 <= i < len(SIZES):
            self.win.set_tile_size(SIZES[i])
            self.refresh()

    def set_fullscreen(self, full):
        self.cfg.fullscreen = full
        self.cfg.save()

    def diagnose(self):
        self.b_diagnose.setEnabled(False)
        self.b_diagnose.setText("Diagnose wird gespeichert …")

        def run():
            try:
                text, bad = f"Diagnose gespeichert\n\n{core.save_diagnosis()}", False
            except Exception as e:  # noqa: BLE001
                text, bad = f"Die Diagnose ließ sich nicht speichern.\n\n{e}", True
            try:
                self.diagnosed.emit(text, bad)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_diagnosed(self, text, bad):
        self.b_diagnose.setEnabled(True)
        self.b_diagnose.setText("Diagnose speichern")
        ui.tell(self, "Diagnose", text, bad)

    # ------------------------------------------------------------ Bildschirm und Touch
    def watch_screens(self):
        """Auch wenn GNOME eine Aenderung zuruecknimmt, sollen die Knoepfe stimmen."""
        for s in QGuiApplication.screens():
            s.geometryChanged.connect(self.screens_timer.start, Qt.UniqueConnection)
            s.physicalDotsPerInchChanged.connect(self.screens_timer.start, Qt.UniqueConnection)
        self.screens_timer.start()

    def read_screens(self):
        if self.screens_busy or not self.isVisible():
            return

        def ask():
            try:
                monitors = anzeige.lesen()
            except core.AppError:
                monitors = []              # kein GNOME: Karte zeigt nur die Tastatur
            state = {"touch": bool(system.touchscreens()), "keyboard": system.keyboard(),
                     "assigned": system.touch_monitor(), "autologin": system.autologin()}
            try:
                self.screens_read.emit(monitors, state)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=ask, daemon=True).start()

    def on_screens(self, monitors, state):
        if self.screens_busy:
            return
        self.keyboard_row.set(state["keyboard"])
        chosen = self.monitor and self.monitor["connector"]
        self.monitors, self.touch_state = monitors, state
        self.monitor = next((m for m in monitors if m["connector"] == chosen),
                            next((m for m in monitors if m["primary"]), monitors[0] if monitors else None))
        self.which.clear()
        for m in monitors:
            twin = sum(m["name"] == x["name"] for x in monitors) > 1
            self.which.addItem(f"{m['name']} ({m['connector']})" if twin else m["name"], m["connector"])
        self.show_monitor()

    def pick_monitor(self, index):
        self.monitor = self.monitors[index]
        self.show_monitor()

    def show_monitor(self):
        m = self.monitor
        self.screens_box.setVisible(m is not None)
        self.no_screens.setVisible(m is None)
        if m is None:
            return
        several = len(self.monitors) > 1
        self.which.setCurrentIndex(self.monitors.index(m))
        self.which.setVisible(several)
        sizes = anzeige.stufen(m)
        if self.sizes != sizes:                # andere Bildschirme koennen andere Groessen
            self.sizes, self.focused = sizes, None
            while item := self.size_row.takeAt(0):
                item.widget().deleteLater()
            self.size_group = QButtonGroup(self)
            for i, (name, scale) in enumerate(sizes):
                b = ui.button(name, lambda s=scale: self.change_screen(scale=s))
                b.setCheckable(True)
                self.size_group.addButton(b, i)
                self.size_row.addWidget(b, 1)
        self._check(self.size_group, next((i for i, (_, s) in enumerate(sizes) if abs(s - m["scale"]) < .01), -1))
        self._check(self.turns, next((i for i, (_, t) in enumerate(TURNS) if t == m["turn"]), -1))
        self.b_touch.setVisible(several and self.touch_state["touch"])
        self.b_touch.setChecked(self.touch_state["assigned"] == [*m["id"], m["connector"]])
        self.b_login.setVisible(not self.touch_state["autologin"])
        for w in (self.which, self.b_touch, self.b_login, *self.size_group.buttons(), *self.turns.buttons()):
            w.setEnabled(True)
        self.release_focus()

    @staticmethod
    def _check(group, index):
        """Knopf index zeigen; -1 = eine Einstellung, die DartDeck nicht anbietet."""
        group.setExclusive(False)
        for i, b in enumerate(group.buttons()):
            b.setChecked(i == index)
        group.setExclusive(True)

    def change_screen(self, **new):
        m = self.monitor
        if all(abs(m[k] - v) < .01 for k, v in new.items()):
            return self.show_monitor()

        def job():
            if len(self.monitors) == 1:        # nur ein fest zugeordneter Touchscreen dreht sich mit
                system.set_touch_monitor([*m["id"], m["connector"]])
            anzeige.setzen([{**x, **new} if x is m else x for x in self.monitors])
        self.screens_job(job)

    def set_keyboard(self, on):
        def job():
            system.set_keyboard(on)
            if on and system.keyboard_waits():
                return "Die Tastatur ist eingeschaltet.\n\nVollständig arbeitet sie nach dem nächsten Neustart."
            return ""
        self.screens_job(job)

    def set_touch_monitor(self):
        monitor = [*self.monitor["id"], self.monitor["connector"]] if self.b_touch.isChecked() else ["", "", ""]
        self.screens_job(lambda: system.set_touch_monitor(monitor))

    def set_login_screen(self):
        def job():
            self.system_helper.ask("login_screen")
            return "Bei der Anmeldung sind Größe und Drehung jetzt wie hier."
        self.screens_job(job)

    def screens_job(self, job):
        """job laeuft im Hintergrund; gibt er Text zurueck, wird er angezeigt."""
        self.screens_busy = True
        self.hold_focus()
        for w in (self.keyboard_row.b, self.which, self.b_touch, self.b_login, *self.turns.buttons(),
                  *(self.size_group.buttons() if self.size_group else [])):
            w.setEnabled(False)

        def run():
            try:
                result = job()
                text = result if isinstance(result, str) else ""
            except (core.AppError, OSError) as e:
                text = f"⚠  {e}"
            try:
                self.screens_set.emit(text)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_screens_set(self, text):
        self.screens_busy = False
        if not self.isVisible():
            self.system_helper.close()
        self.read_screens()                # zeigt, was wirklich gilt
        if text:
            ui.tell(self.win, "Bildschirm und Touch", text)

    # ------------------------------------------------------------ System
    def read_system(self):
        def ask():
            state = {key: read() for key, _, _, read, _ in SYSTEM}
            try:
                self.system_read.emit(state)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        if not self.setting:
            threading.Thread(target=ask, daemon=True).start()

    def on_system(self, state):
        if not self.setting:
            for key, on in state.items():
                self.system_rows[key].set(on)
            self.release_focus()

    def switch_system(self, key, on):
        warn = {"autologin": ("Automatisch anmelden?", "Jeder, der den Rechner einschaltet, kommt dann an deine Daten."),
                "passwordless": ("Ohne Passwortabfragen?", "DartDeck darf dann ohne Rückfrage diese Systemeinstellungen "
                                 "ändern und Apps in Android installieren. Für andere Programme ändert sich nichts.")}
        if on and key in warn and not ui.ask(self, "System", *warn[key], "Einschalten"):
            return self.system_rows[key].set(False)
        self.setting = True
        self.hold_focus()
        for row in self.system_rows.values():
            row.b.setEnabled(False)
        write = next(w for k, _, _, _, w in SYSTEM if k == key)

        def run():
            try:
                if write:
                    write(on)
                else:
                    self.system_helper.ask(key, on)
                problem = ""
            except (core.AppError, OSError) as e:
                problem = str(e)
            try:
                self.system_set.emit(problem)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_system_set(self, problem):
        self.setting = False
        if not self.isVisible():
            self.system_helper.close()
        self.read_system()                 # zeigt, was wirklich gilt
        if problem:
            ui.tell(self.win, "System", problem, True)

    def hideEvent(self, e):
        """Der Root-Helfer laeuft nur, solange man die Schalter sieht."""
        super().hideEvent(e)
        if not self.setting and not self.screens_busy:
            self.system_helper.close()

    def power(self, action):
        off = action == "poweroff"
        if ui.ask(self, "Rechner", "Rechner ausschalten?" if off else "Rechner neu starten?",
                  "Android und laufende Spiele werden dabei beendet.", "Ausschalten" if off else "Neu starten",
                  danger=True):
            self.win.leave_for(action)

    def leave(self):
        if ui.ask(self, "DartDeck beenden", "DartDeck wirklich beenden?", "Android wird dabei heruntergefahren.",
                  "Beenden", danger=True):
            self.win.close()
