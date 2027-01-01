"""Ansicht „Einstellungen“: jede Aenderung gilt sofort."""
import threading

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from . import __version__, anzeige, aufraeumen, core, extras, kneipe, schritte, sitzung, system, teile, touch, ui, updates, waydroid
from .autodarts_karte import Karte
from .fernzugriff_karte import Fernzugriff
from .matrix import NAME as MATRIX
from .matrix_karte import Karte as Matrix
from .rechner import System
from .sitzung_karte import Karte as Desktop
from .spielen import SIZES
from .sprache import CODE, LANGUAGES, tr
from .sys_helper import TOUCH_UNIT, unused_state, usb_touchscreens
from .vorschau import Vorschau

WIDE = 820                                 # ab dieser Breite steht die Liste der Bereiche links, sonst eine Auswahl oben

TURNS = ((tr("Quer"), 0), (tr("Kopfüber"), 2), (tr("Hochkant links"), 1), (tr("Hochkant rechts"), 3))
TEXT = {s.key: (s.title, s.text) for s in schritte.STEPS}
# (Schalter, Titel, Text, liest den Zustand, stellt um); None = ueber den Root-Helfer
SYSTEM = (("autostart", tr("DartDeck startet automatisch"), tr("Öffnet sich nach der Anmeldung von selbst."),
           system.autostart, system.set_autostart),
          ("desktop", *TEXT["desktop"], system.desktop, system.set_desktop),
          ("pinned", *TEXT["pinned"], system.pinned, system.set_pinned),
          ("dock", *TEXT["dock"], system.dock, None),
          ("performance", *TEXT["performance"], system.performance, None),
          ("screen", *TEXT["screen"], system.screen, system.set_screen),
          ("network", *TEXT["network"], system.network, None),
          ("autologin", *TEXT["autologin"], system.autologin, None),
          ("passwordless", *TEXT["passwordless"], system.passwordless, None))


class Einstellungen(ui.View):
    title, icon = tr("Einstellungen"), "gear"
    diagnosed = Signal(str, bool)          # Meldung, True = Fehler
    system_read = Signal(object)           # {Schalter: an}
    language_step = Signal(str)            # Zwischenstand beim Umstellen der Sprache
    language_set = Signal(str, str, bool)  # Sprache, Hinweis oder Fehlertext, umgestellt?
    unused_step = Signal(str)              # Zwischenstand beim Entfernen von Apps
    system_set = Signal(str, bool)         # Hinweis, True = Fehler
    screens_read = Signal(object, object)  # Bildschirme (anzeige.py), sonst: Touchscreen, Tastatur, Zuordnung
    sizes_set = Signal(str)                # "" oder Hinweis
    screens_set = Signal(str)              # "" oder Fehlertext
    slim_set = Signal(str)                 # "" oder Fehlertext
    parts_step = Signal(str)               # Zwischenstand beim Aktualisieren von DartBridge und Matrix
    parts_done = Signal(str)               # "" oder Fehlertext
    parts_now = Signal(object)             # teile.versions: gerade installierte Versionen

    def __init__(self, win):
        super().__init__(win, tr("Einstellungen"))
        self.parts_busy = False            # DartBridge oder Matrix werden gerade aktualisiert
        self.switches = []                 # [(QButtonGroup, Werte, liest den aktuellen Wert)]
        self.board = win.state.board
        self.busy = False
        self.setting = False               # eine Systemeinstellung wird gerade geaendert
        self.slimming = False              # Android wird gerade aufgeraeumt
        self.system_helper = waydroid.Helper("sys_helper.py")
        self.monitors, self.monitor, self.screens_busy = [], None, False
        self.scales, self.sliders, self.touch_state = [], {}, {}
        self.size_jobs, self.sizing = {}, False
        self.focused = None
        self.section_group, self.stack = QButtonGroup(self), QStackedWidget()
        side = self.side = QWidget()
        side.setFixedWidth(270)
        names = QVBoxLayout(side)
        names.setContentsMargins(0, 0, 12, 0)
        names.setSpacing(6)
        sections = ((tr("Anzeige"), [[self._tiles] if sitzung.ACTIVE else [self._tiles, self._windows], [self._menu, self._background, self._design]]),
                    (tr("Bildschirm und Touch"), [[self._sizes], [self._screens, self._keyboard]]),
                    ("DartBridge", [[self._board]]),
                    (MATRIX, [[self._matrix]]),
                    ("Android", [[self._account, self._aurora], [self._android]]),
                    (tr("Sprache"), [[self._language]]),
                    (tr("System"), [[self._system], [self._autodarts, self._pub, self._desktop, self._machine, self._unused, self._remote]]),
                    (tr("Updates und Hilfe"), [[self._updates, self._older], [self._help, self._leave]]))
        self.pick = ui.combo([(name, i) for i, (name, _) in enumerate(sections)], 0)
        self.pick.activated.connect(self.open_section)
        for i, (name, columns) in enumerate(sections):
            b = ui.button(name, lambda n=i: self.open_section(n), "section")
            b.setCheckable(True)
            self.section_group.addButton(b, i)
            names.addWidget(b)
            if columns[0][0] == self._system:
                self.machine = System(columns)
                self.stack.addWidget(self.machine)
            else:
                self.stack.addWidget(ui.scroll_area(ui.Columns(columns)))
        names.addStretch()
        self.box.addWidget(self.pick)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(side)
        row.addWidget(self.stack, 1)
        self.box.addLayout(row, 1)
        self.open_section(0)
        self.diagnosed.connect(self.on_diagnosed)
        self.parts_step.connect(lambda t: (self.update_hint.setText(t), self.update_hint.setVisible(True)))
        self.parts_done.connect(self.on_parts_done)
        self.system_read.connect(self.on_system)
        self.slim_set.connect(self.on_slim_set)
        self.unused_step.connect(self.unused_text.setText)
        self.system_set.connect(self.on_system_set)
        self.language_step.connect(lambda text: self.language_text.setText(text + " …"))
        self.language_set.connect(self.on_language_set)
        self.screens_read.connect(self.on_screens)
        self.sizes_set.connect(self.on_sizes_set)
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
        lay.addWidget(ui.label(tr("Google-Konto und Play Store"), "heading", wrap=True))
        lay.addWidget(ui.label(tr("Mit einem Google-Konto in Android installiert DartDeck Apps direkt aus dem Play Store. "
                               "Ein Assistent führt dich durch die Einrichtung."), "muted", wrap=True))
        self.b_account = ui.button(tr("Einrichten oder Konto prüfen"), lambda: self.win.waydroid(), "primary")
        lay.addWidget(self.b_account)

    def _board(self, lay):
        lay.addWidget(ui.label(tr("Würfe in Android-Apps"), "heading", wrap=True))
        self.board_row = ui.SwitchRow(tr("Virtuelles Board von DartBridge"), tr("DartBridge meldet sich in Android als Bluetooth-"
                                      "Dartboard. Die Apps verbinden sich damit und bekommen deine Würfe, erkannt von "
                                      "Autodarts oder einem Board mit Bluetooth."),
                                      lambda on: self.set_board("dartbridge" if on else "off"))
        self.board_row.layout().setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.board_row)
        lay.addWidget(ui.label(tr("Ausgeschaltet findet keine App ein Board, dann gibst du die Würfe in der App von Hand ein. "
                               "Autodarts im Browser läuft davon unabhängig."), "muted", wrap=True))
        self.board_state = ui.label("", wrap=True)
        lay.addWidget(self.board_state)
        lay.addWidget(ui.label(tr("Woher die Würfe kommen, stellst du in DartBridge unter „Quelle“ ein."), "muted", wrap=True))
        lay.addWidget(ui.button(tr("DartBridge öffnen"), lambda: self.win.go("dartbridge")))
        lay.addWidget(ui.button(tr("In eigenem Browser öffnen"), lambda: QDesktopServices.openUrl(QUrl(self.cfg.dartbridge))))

    def _matrix(self, lay):
        self.matrix = Matrix(self.win, self.cfg)
        lay.addWidget(self.matrix)

    def _tiles(self, lay):
        lay.addWidget(ui.label(tr("Apps in „Spielen“"), "heading", wrap=True))
        self._switch(lay, ((tr("Große Kacheln"), "big"), (tr("Kompakt"), "compact"), (tr("Liste"), "list")),
                     lambda: self.cfg.tiles, lambda mode: self.win.set_tiles(mode))
        lay.addSpacing(6)
        lay.addWidget(ui.label(tr("Größe der Kacheln")))
        row = QHBoxLayout()
        row.setSpacing(12)
        self.smaller = ui.button(tr("−  Kleiner"), lambda: self.step_size(-1))
        self.larger = ui.button(tr("+  Größer"), lambda: self.step_size(1))
        self.size_text = ui.label("", "heading")
        self.size_text.setAlignment(Qt.AlignCenter)
        for w in (self.smaller, self.size_text, self.larger):
            row.addWidget(w, 1)
        lay.addLayout(row)
        lay.addSpacing(6)
        lay.addWidget(ui.label(tr("Auf einem Raster verschieben und ausrichten kannst du die Kacheln unter „Spielen“ mit "
                               "„Anordnen“. Vollbild und Fenster merken sich ihre Anordnung getrennt."), "muted",
                               wrap=True))

    def _windows(self, lay):
        modes = ((tr("Vollbild"), True), (tr("Fenster"), False))
        lay.addWidget(ui.label(tr("Vollbild oder Fenster"), "heading", wrap=True))
        lay.addWidget(ui.label(tr("DartDeck selbst (mit Tastatur auch F11)"), wrap=True))
        self._switch(lay, modes, lambda: self.cfg.window_full, lambda full: self.win.set_window_full(full))
        lay.addSpacing(6)
        lay.addWidget(ui.label(tr("Android-Apps und Autodarts"), wrap=True))
        self._switch(lay, modes, lambda: self.cfg.fullscreen, self.set_fullscreen)

    def _menu(self, lay):
        lay.addWidget(ui.label(tr("Menü im Spiel"), "heading", wrap=True))
        self._slider(lay, "menu", tr("Deckkraft des Menüs"), 40, 100,
                     moved=lambda v: self.sliders["menu"][1].setText(f"{v} %"), chosen=self.win.set_menu_solid)
        lay.addWidget(ui.label(tr("Gilt für das Menü am rechten Rand in Android-Apps und in Autodarts. Unter 100 % scheint das "
                               "Spiel durch."), "muted", wrap=True))

    def _design(self, lay):
        lay.addWidget(ui.label(tr("Design des Dartboards"), "heading", wrap=True))
        lay.addWidget(ui.label(tr("Farben, Zahlen, Texte und Logos stellst du unter „Dartboard“ ein. Dasselbe Design gilt für den "
                               "Hintergrund, den Schreibtisch und auf Wunsch für Autodarts."), "muted", wrap=True))
        lay.addWidget(ui.button(tr("Dartboard gestalten"), lambda: self.win.go("dartboard")))

    def _background(self, lay):
        lay.addWidget(ui.label(tr("Dartboard im Hintergrund"), "heading", wrap=True))
        self._switch(lay, ((tr("Kräftig"), "strong"), (tr("Dezent"), "normal"), (tr("Aus"), "off")),
                     lambda: self.cfg.background, lambda force: self.win.set_background(force))
        self._slider(lay, "board", tr("Größe in DartDeck"), 50, 150, moved=self.size_board, chosen=lambda _: self.cfg.save())
        lay.addWidget(ui.label(tr("Bei 100 % ist die ganze Scheibe zu sehen, darüber wird sie am Rand abgeschnitten."), "muted",
                               wrap=True))
        self.wall_row = ui.SwitchRow(tr("Auch auf dem Schreibtisch"), tr("Legt das Board als Hintergrundbild von Fedora fest. "
                                     "Ausgeschaltet kommt das vorherige Bild zurück."), self.win.set_wallpaper)
        self.wall_row.layout().setContentsMargins(0, 6, 0, 0)
        lay.addWidget(self.wall_row)

    def size_board(self, percent):
        self.sliders["board"][1].setText(f"{percent} %")
        if percent != self.cfg.background_size:
            self.win.set_background_size(percent)

    def _sizes(self, lay):
        lay.addWidget(ui.label(tr("Größen"), "heading"))
        self.which = ui.combo([], None)
        self.which.activated.connect(self.pick_monitor)
        self.which.hide()
        lay.addWidget(self.which)
        self.preview = Vorschau()
        lay.addWidget(self.preview)
        lay.addWidget(ui.label(tr("Die Vorschau zeigt alles so groß, wie es wird. Umgestellt wird beim Loslassen."), "muted",
                               wrap=True))
        self._slider(lay, "scale", tr("Alles auf dem Bildschirm"), 0, 1, 1)
        self._slider(lay, "text", tr("Schrift"), *touch.RANGES["text"])
        self._slider(lay, "bar", tr("Obere Leiste"), *touch.RANGES["bar"])
        self.sliders["bar"][2].setHidden(sitzung.ACTIVE)       # dort gibt es sie nicht
        self._slider(lay, "buttons", tr("Knöpfe an Fenstern"), *touch.RANGES["buttons"])
        lay.addWidget(ui.label(tr("Offene Programme übernehmen die Knöpfe erst, wenn du sie neu öffnest. DartDeck selbst ändert "
                               "sich nur mit „Alles auf dem Bildschirm“."), "muted", wrap=True))
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(ui.button(tr("Normal"), lambda: self.set_sizes(dict.fromkeys(touch.FINGER, 100))), 1)
        row.addWidget(ui.button(tr("Für Touchscreen"), lambda: self.set_sizes(touch.FINGER)), 1)
        lay.addLayout(row)

    def _slider(self, lay, key, title, least, most, step=5, moved=None, chosen=None):
        """moved(Wert) beim Ziehen, chosen(Wert) beim Loslassen; ohne sie eine der Groessen von GNOME"""
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        head = QHBoxLayout()
        head.addWidget(ui.label(title), 1)
        value = ui.label("100 %")
        head.addWidget(value)
        col.addLayout(head)
        slider = ui.Slider(title)
        slider.setRange(least, most)
        slider.setSingleStep(step)
        slider.setPageStep(step)
        slider.valueChanged.connect(moved or (lambda v: self.show_size(key, v)))
        slider.chosen.connect(chosen or (lambda v: self.set_size(key, v)))
        col.addWidget(slider)
        lay.addWidget(box)
        self.sliders[key] = slider, value, box

    def _keyboard(self, lay):
        lay.addWidget(ui.label(tr("Bedienung mit dem Finger"), "heading", wrap=True))
        self.keyboard_row = ui.SwitchRow(*TEXT["keyboard"], self.set_keyboard)
        self.extra_row = ui.SwitchRow(tr("Minimieren und Maximieren"), tr("Zwei weitere Knöpfe an Fenstern, neben dem Schließen."),
                                      lambda on: self.screens_job(lambda: touch.set_extra(on)))
        self.power_row = ui.SwitchRow(tr("Touch nach Stromausfall"), tr("Manche Touchscreens reagieren nach einem Stromausfall "
                                      "nicht mehr. Fehlt er beim Start, schaltet sich der Rechner einmal aus und nach 30 Sekunden "
                                      "wieder ein."), self.set_touch_power)
        for row in (self.keyboard_row, self.extra_row, self.power_row):
            row.layout().setContentsMargins(0, 0, 0, 0)
            row.set(False, False)
            lay.addWidget(row)
        self.power_row.hide()
        self.extra_row.setVisible(not sitzung.ACTIVE)          # dort haben Fenster nur den Knopf zum Schliessen

    def _screens(self, lay):
        self.screen_name = ui.label(tr("Bildschirm"), "heading", wrap=True)
        lay.addWidget(self.screen_name)
        self.no_screens = ui.label(tr("Größe und Drehung stellst du hier nur unter GNOME ein."), "muted", wrap=True)
        lay.addWidget(self.no_screens)
        self.screens_box = QWidget()
        box = QVBoxLayout(self.screens_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        box.addWidget(ui.label(tr("Bild drehen")))
        self.turns = self._switch(box, TURNS, lambda: self.monitor and self.monitor["turn"],
                                  lambda turn: self.change_screen(turn=turn), 2)
        box.addWidget(ui.label(tr("Drehst du das Bild oder änderst „Alles auf dem Bildschirm“, fragt Fedora, ob es so bleiben "
                               "soll. Ohne Antwort ist nach 20 Sekunden alles wie vorher."), "muted", wrap=True))
        self.b_touch = ui.button(tr("Touchscreen gehört zu diesem Bildschirm"), self.set_touch_monitor)
        self.b_touch.setCheckable(True)
        box.addWidget(self.b_touch)
        self.b_login = ui.button(tr("Für die Anmeldung übernehmen"), self.set_login_screen)
        box.addWidget(self.b_login)
        self.screens_box.hide()
        lay.addWidget(self.screens_box)

    def _language(self, lay):
        lay.addWidget(ui.label("Sprache · Language", "heading"))
        self.languages = self._switch(lay, [(info["name"], code) for code, info in LANGUAGES.items()], lambda: CODE,
                                      self.set_language, 2)
        self.language_text = ui.label("", "muted", wrap=True)
        lay.addWidget(self.language_text)
        self.b_language = ui.button(tr("Fedora und Android angleichen"), lambda: self.set_language(CODE))
        lay.addWidget(self.b_language)
        self.show_language()

    def show_language(self):
        self.language_text.setText(tr(
            "Die Sprache gilt für DartDeck, Fedora, DartBridge und Android, die Tastatur wechselt mit. Die bisherige "
            "Tastatur bleibt in Fedora wählbar. Stimmt etwas nicht überein, hilft der Knopf darunter."))

    def set_language(self, code):
        if self.setting or not ui.ask(
                self, tr("Sprache"), tr("Alles auf {name} umstellen?", name=LANGUAGES[code]["name"]),
                tr("Die Tastatur wechselt sofort. DartDeck startet danach neu, Android wird dabei beendet und kommt beim "
                   "nächsten Start in der neuen Sprache. Fedora zeigt sie erst nach einem Neustart des Rechners."),
                tr("Umstellen")):
            return self.refresh()
        self.setting = True
        self.hold_focus()
        for b in (*self.languages.buttons(), self.b_language, *(row.b for row in self.system_rows.values())):
            b.setEnabled(False)
        self.language_step.emit(tr("Sprache und Tastatur werden umgestellt"))

        def run():
            try:
                note, good = system.set_language(code, self.system_helper, self.language_step.emit), True
                core.dartbridge_language(self.cfg, code)
            except (core.AppError, OSError) as e:
                note, good = str(e), False
            try:
                self.language_set.emit(code, note, good)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_language_set(self, code, note, good):
        self.setting = False
        for b in (*self.languages.buttons(), self.b_language):
            b.setEnabled(True)
        self.system_helper.close()
        self.read_system()
        self.show_language()
        if not good:
            self.refresh()
            return ui.tell(self.win, tr("Sprache"), note, True)
        cfg = self.cfg
        cfg.language, cfg.android_language, cfg.android_keyboard = code, "", ""
        cfg.play = {}                      # Titel und Angebot aus dem Play Store sind je Sprache verschieden
        cfg.save()
        text = tr("Die Sprache ist umgestellt. Den Rechner jetzt neu starten?")
        info = tr("Erst dann zeigt auch Fedora die neue Sprache. Sonst startet nur DartDeck neu.")
        if note:
            info = tr("Nicht alles in Fedora ließ sich umstellen: {note}", note=note) + "\n\n" + info
        self.win.leave_for("reboot" if ui.ask(self, tr("Sprache"), text, info, tr("Rechner neu starten"),
                                              tr("Nur DartDeck")) else "restart")

    def _system(self, lay):
        lay.addWidget(ui.label(tr("System"), "heading"))
        self.system_rows = {}
        for key, title, text, _, _ in SYSTEM:
            self.system_rows[key] = row = ui.SwitchRow(title, text, lambda on, k=key: self.switch_system(k, on))
            row.layout().setContentsMargins(0, 0, 0, 0)
            row.set(False, False)
            lay.addWidget(row)
            if sitzung.ACTIVE and key in ("autostart", "desktop", "pinned", "dock"):
                row.hide()                 # wirken nur auf dem normalen Schreibtisch
        row = ui.SwitchRow(tr("Bluetooth-Lautsprecher verbinden"), tr("Verbindet den zuletzt benutzten Lautsprecher nach dem Start von "
                           "selbst. Gekoppelt wird er einmal in den Fedora-Einstellungen."), self.set_speaker)
        row.layout().setContentsMargins(0, 0, 0, 0)
        row.set(self.cfg.speaker_auto)
        lay.addWidget(row)

    def set_speaker(self, on):
        self.cfg.speaker_auto = on
        self.cfg.save()
        self.win.speaker.again()

    def _autodarts(self, lay):
        lay.addWidget(ui.label("Autodarts", "heading"))
        self.autodarts = Karte(self)
        lay.addWidget(self.autodarts)

    def _desktop(self, lay):
        lay.addWidget(ui.label(tr("DartDeck als Desktop"), "heading", wrap=True))
        lay.addWidget(Desktop(self))

    def _pub(self, lay):
        lay.addWidget(ui.label(tr("Kneipenmodus"), "heading", wrap=True))
        self.pub = kneipe.Karte(self)
        lay.addWidget(self.pub)

    def _machine(self, lay):
        lay.addWidget(ui.label(tr("Einrichtung"), "heading", wrap=True))
        lay.addWidget(ui.label(tr("Die Einrichtung installiert, was noch fehlt, und lässt alles Fertige in Ruhe."), "muted",
                               wrap=True))
        self.b_setup = ui.button(tr("Einrichtung öffnen"), lambda: self.win.setup())
        lay.addWidget(self.b_setup)

    def _unused(self, lay):
        lay.addWidget(ui.label(tr("Unbenutzte Apps"), "heading", wrap=True))
        self.unused_text = ui.label("", "muted", wrap=True)
        lay.addWidget(self.unused_text)
        self.b_unused = ui.button(tr("Apps auswählen"), self.pick_unused)
        self.b_unused_back = ui.button(tr("Wieder installieren"), lambda: self.change_unused("unused_back", None))
        lay.addWidget(self.b_unused)
        lay.addWidget(self.b_unused_back)
        self.show_unused([], False)

    def _remote(self, lay):
        lay.addWidget(ui.label(tr("Fernzugriff"), "heading", wrap=True))
        self.remote = Fernzugriff(self)
        lay.addWidget(self.remote)

    def _android(self, lay):
        """Android, das Waydroid ausfuehrt."""
        lay.addWidget(ui.label(tr("Android anpassen"), "heading", wrap=True))
        self.slim_row = ui.SwitchRow(tr("Android aufräumen"), tr("Schaltet Apps ab, die beim Dartspielen nur Speicher "
                                     "brauchen, etwa Browser, Kalender und Kamera. Android wird dunkel."), self.set_slim)
        self.slim_row.layout().setContentsMargins(0, 0, 0, 0)
        self.slim_row.set(bool(self.cfg.android_slim))
        lay.addWidget(self.slim_row)
        self.slim_text = ui.label("", "muted", wrap=True)
        self.slim_text.hide()
        lay.addWidget(self.slim_text)
        self.b_android = ui.button(tr("Android-Einstellungen"), lambda: self.win.open_tool("settings"))
        lay.addWidget(self.b_android)

    def _aurora(self, lay):
        lay.addWidget(ui.label("Aurora Store", "heading", wrap=True))
        lay.addWidget(ui.label(tr("Der Aurora Store lädt Android-Apps ohne Google-Konto. Fehlt er, installiert DartDeck ihn. "
                                  "Manche Dart-Apps laufen nur aus dem Google Play Store."), "muted", wrap=True))
        self.b_aurora = ui.button(tr("Aurora Store öffnen"), lambda: self.win.open_tool("aurora"))
        lay.addWidget(self.b_aurora)

    def _updates(self, lay):
        lay.addWidget(ui.label(tr("Updates"), "heading"))
        self.update_state = ui.label(f"DartDeck {__version__}", wrap=True)
        lay.addWidget(self.update_state)
        self.update_hint = ui.label("", "muted", wrap=True)
        lay.addWidget(self.update_hint)
        row = ui.SwitchRow(tr("Automatisch aktualisieren"), tr("DartDeck lädt neue Fassungen selbst und spielt sie ein, wenn "
                           "gerade niemand spielt oder beim Beenden."), self.set_auto_update)
        row.layout().setContentsMargins(0, 0, 0, 0)
        row.set(self.cfg.auto_update)
        lay.addWidget(row)
        row = ui.SwitchRow(tr("Beta-Versionen"), tr("Neue Versionen von DartDeck und DartBridge zum Testen, bevor sie für "
                           "alle freigegeben sind. Sie können noch Fehler haben."), self.set_beta)
        row.layout().setContentsMargins(0, 0, 0, 0)
        row.set(self.cfg.beta)
        lay.addWidget(row)
        self.b_update = ui.button(tr("Nach Updates suchen"), self.update_now)
        lay.addWidget(self.b_update)
        self.b_again = ui.button(tr("Erneut suchen"), self.search_again)      # solange der Knopf darueber installiert
        lay.addWidget(self.b_again)
        self.update_asked = self.comparing = False
        self.compared = None               # teile.versions, fuer die zuletzt neu gesucht wurde
        self.updates_page = lay.parentWidget()
        self.parts_now.connect(self.on_parts_now)
        self.compare = QTimer(self, interval=15_000)
        self.compare.timeout.connect(self.compare_parts)
        self.compare.start()
        self.show_update()

    def _older(self, lay):
        lay.addWidget(ui.label(tr("Vorherige Version"), "heading", wrap=True))
        self.back_text = ui.label("", "muted", wrap=True)
        lay.addWidget(self.back_text)
        self.b_back = ui.button(tr("Zurück"), self.go_back)
        lay.addWidget(self.b_back)
        self.show_older()

    def _help(self, lay):
        lay.addWidget(ui.label(tr("Fehlersuche"), "heading"))
        self.android_state = ui.label("", "muted", wrap=True)
        lay.addWidget(self.android_state)
        lay.addWidget(ui.label(tr("Die Diagnose packt Protokolle zur Fehlersuche in eine Datei in deinem persönlichen "
                               "Ordner. Sie wird nirgendwohin geschickt."), "muted", wrap=True))
        self.b_diagnose = ui.button(tr("Diagnose speichern"), self.diagnose)
        lay.addWidget(self.b_diagnose)

    def _leave(self, lay):
        lay.addWidget(ui.label(f"DartDeck {__version__}", "heading"))
        lay.addWidget(ui.label("github.com/hardy73/dartdeck", "muted", wrap=True))
        if not sitzung.ACTIVE:
            lay.addWidget(ui.button(tr("DartDeck beenden"), self.leave, "danger"))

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
        QTimer.singleShot(0, self, self.compare_parts)

    def refresh(self):
        for group, values, read in self.switches:
            if read() in values:
                group.button(values.index(read())).setChecked(True)      # loest kein clicked aus
        self.wall_row.set(self.cfg.wallpaper)
        self.autodarts.refresh()
        slider = self.sliders["board"][0]
        slider.setEnabled(self.cfg.background != "off")
        if not slider.busy():
            slider.setValue(self.cfg.background_size)
        slider = self.sliders["menu"][0]
        if not slider.busy():
            slider.setValue(self.cfg.menu_solid)
        size = self.tile_size()
        self.size_text.setText(f"{size} %")
        self.smaller.setEnabled(size != SIZES[0])
        self.larger.setEnabled(size != SIZES[-1])
        self.show_board()

    def tile_size(self):
        return self.cfg.tile_size if self.cfg.tile_size in SIZES else 100

    def shown(self):
        self.compare_parts()
        self.refresh()
        self.show_older()
        self.read_system()
        self.read_screens()

    def set_state(self, state):
        self.board = state.board
        self.machine.overview.set_idle(not state.busy)
        if state.busy != self.busy:
            self.busy = state.busy
            self.b_update.setEnabled(core.INSTALLED and not self.busy and not self.update_asked)
        self.b_account.setEnabled(not state.busy)
        self.b_setup.setEnabled(not state.busy and not self.setting)
        for b in (self.b_android, self.b_aurora, self.slim_row.b):
            b.setEnabled(not state.busy and not self.slimming)
        self.android_state.setText(state.android_text)
        self.refresh()

    def show_update(self, problem=""):
        if self.parts_busy:
            return
        offer, parts = self.win.offer, self.win.parts
        news = [p for p in parts if p.new]
        lines = [f"DartDeck {__version__}" + (f"  →  {offer.version}" if offer else "")]
        lines += [f"{p.name} {p.have}" + (f"  →  {p.new}" if p.new else "") for p in parts]
        self.update_state.setText("\n".join(lines))
        if self.update_asked and not self.win.seeking:
            self.update_asked = False
            hint = problem or ("" if offer or news else tr("Alles ist aktuell."))
        else:
            hint = ""
        blocks = [tr("DartDeck {version} ist da.\n{news}", version=offer.version, news=offer.news).strip()] if offer else []
        blocks += [tr("{name} {version} ist da.\n{news}", name=p.name, version=p.new, news=p.news).strip() for p in news]
        blocks += [p.note for p in parts if p.note] + ([hint] if problem and hint else [])
        if blocks:
            hint = "\n\n".join(blocks)
        self.update_hint.setText(hint)
        self.update_hint.setVisible(bool(hint))
        self.b_update.setText(tr("Alles aktualisieren") if offer or news else tr("Nach Updates suchen"))
        self.b_update.setEnabled(core.INSTALLED and not self.busy and not self.update_asked)
        self.b_again.setText(tr("Erneut suchen"))
        self.b_again.setVisible(bool(offer or news))
        self.b_again.setEnabled(not self.update_asked)

    def search_again(self):
        self.update_asked = True
        for b in (self.b_update, self.b_again):
            b.setEnabled(False)
        self.b_again.setText(tr("Wird gesucht …"))
        self.win.seek_update()

    def compare_parts(self):
        """Matrix und DartBridge koennen sich auch ausserhalb dieser Seite aendern: Ist sie offen, von selbst nachziehen."""
        if self.comparing or self.parts_busy or self.win.seeking or not self.updates_page.isVisible():
            return
        self.comparing = True

        def run():
            now = teile.versions(self.cfg)
            try:
                self.parts_now.emit(now)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_parts_now(self, now):
        self.comparing = False
        shown = {p.key: p.have for p in self.win.parts}
        if now != self.compared and any(shown.get(key) != have for key, have in now.items()) and not self.parts_busy:
            self.compared = now            # je Aenderung einmal, auch wenn die Suche nichts daran aendert
            self.win.seek_update()

    def show_older(self):
        version = updates.previous()
        self.back_text.setText(
            tr("DartDeck {version} ist noch aufgehoben, falls etwas nicht mehr so läuft wie vorher. Deine Apps und "
            "Einstellungen bleiben.", version=version) if version else tr("Nach dem nächsten Update kannst du hier zur Version davor zurück."))
        self.b_back.setText(tr("Zurück zu {version}", version=version))
        self.b_back.setVisible(bool(version))

    def show_board(self):
        """Nach dem Umschalten ist der letzte Zustand veraltet, bis das Hauptfenster neu gefragt hat."""
        off = self.cfg.bt_mode == "off"
        if not off and self.board == "off":
            text, color = tr("Wird geprüft …"), ui.MUTED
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

    def set_beta(self, on):
        self.cfg.beta = on
        self.cfg.save()
        self.win.offer, self.win.parts = None, []          # galten fuer den anderen Kanal
        self.update_asked = True
        self.b_update.setEnabled(False)
        self.b_update.setText(tr("Wird gesucht …"))
        self.b_again.hide()
        threading.Thread(target=lambda: teile.set_bridge_channel(self.cfg, on), daemon=True).start()
        self.win.seek_update()

    def update_now(self):
        offer, news = self.win.offer, [p for p in self.win.parts if p.new]
        if not offer and not news:
            self.update_asked = True
            self.b_update.setEnabled(False)
            self.b_update.setText(tr("Wird gesucht …"))
            return self.win.seek_update()
        names = [f"{p.name} {p.new}" for p in news] + ([f"DartDeck {offer.version}"] if offer else [])
        info = tr("DartBridge und die Matrix starten dabei kurz neu.") if news else ""
        if offer:
            info = (info + " " + tr("DartDeck startet dabei neu, Android wird beendet.")).strip()
        if not ui.ask(self, tr("Update"), tr("Jetzt installieren: {names}?", names=", ".join(names)), info,
                      tr("Installieren")):
            return
        if not news:
            self.win.asked_update = True
            return self.win.leave_for("update")
        self.parts_busy = True
        self.b_update.setEnabled(False)
        self.b_again.setEnabled(False)
        self.b_back.setEnabled(False)

        def run():
            problem = ""
            for part in news:
                try:
                    teile.install(self.cfg, part, self.parts_step.emit)
                except teile.ERRORS as e:          # die anderen trotzdem aktualisieren
                    problem += ("\n\n" if problem else "") + tr("{name}: {error}", name=part.name, error=str(e))
            try:
                self.parts_done.emit(problem)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_parts_done(self, problem):
        self.parts_busy = False
        self.b_back.setEnabled(True)
        self.win.pflege.look()             # neue Firmware der Matrix? Dann gehoert dazu auch ihre Erweiterung
        if problem:
            ui.tell(self, tr("Update"), problem, True)
        if self.win.offer and not self.win.busy():      # DartDeck zuletzt, weil es neu startet, aber nie mitten im Spiel
            self.win.asked_update = True
            return self.win.leave_for("update")
        self.update_asked = True
        self.win.seek_update()

    def go_back(self):
        version = updates.previous()
        if version and ui.ask(self, tr("Vorherige Version"), tr("Zurück zu DartDeck {version}?", version=version),
                              tr("DartDeck startet dabei neu, Android wird beendet. Automatische Updates sind danach aus, "
                              "sonst käme die neue Version gleich wieder. Die Anordnung der Kacheln kann verloren gehen."),
                              tr("Zurück")):
            self.win.leave_for("back")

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
        self.b_diagnose.setText(tr("Diagnose wird gespeichert …"))

        def run():
            try:
                text, bad = tr("Diagnose gespeichert\n\n{path}", path=core.save_diagnosis()), False
            except Exception as e:  # noqa: BLE001
                text, bad = tr("Die Diagnose ließ sich nicht speichern.\n\n{e}", e=e), True
            try:
                self.diagnosed.emit(text, bad)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_diagnosed(self, text, bad):
        self.b_diagnose.setEnabled(True)
        self.b_diagnose.setText(tr("Diagnose speichern"))
        ui.tell(self, tr("Diagnose"), text, bad)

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
                     "assigned": system.touch_monitor(), "autologin": system.autologin(), "sizes": touch.read(),
                     "power": TOUCH_UNIT.exists(), "usb": bool(usb_touchscreens())}
            try:
                self.screens_read.emit(monitors, state)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=ask, daemon=True).start()

    def on_screens(self, monitors, state):
        if self.screens_busy:
            return
        self.keyboard_row.set(state["keyboard"])
        self.extra_row.set(state["sizes"]["extra"])
        self.power_row.set(state["power"])
        self.power_row.setVisible(state["power"] or state["usb"])
        self.preview.show_sizes(extra=state["sizes"]["extra"] and not sitzung.ACTIVE)
        for key in touch.RANGES:
            self.put_slider(key, state["sizes"][key])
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
        self.sliders["scale"][2].setVisible(m is not None and len(anzeige.groessen(m)) > 1)
        self.no_screens.setVisible(m is None)
        if m is None:
            return
        several = len(self.monitors) > 1
        self.which.setCurrentIndex(self.monitors.index(m))
        self.which.setVisible(several)
        self.screen_name.setText(tr("Bildschirm: {name}", name=self.which.currentText()) if several else tr("Bildschirm"))
        scales = anzeige.groessen(m)
        if scales != self.scales:              # andere Bildschirme koennen andere Groessen
            self.scales = scales
            slider = self.sliders["scale"][0]
            slider.blockSignals(True)
            slider.setRange(0, len(scales) - 1)
            slider.blockSignals(False)
        self.put_slider("scale", min(range(len(scales)), key=lambda i: abs(scales[i] - m["scale"])))
        self._check(self.turns, next((i for i, (_, t) in enumerate(TURNS) if t == m["turn"]), -1))
        self.b_touch.setVisible(several and self.touch_state["touch"])
        self.b_touch.setChecked(self.touch_state["assigned"] == [*m["id"], m["connector"]])
        self.b_login.setVisible(not self.touch_state["autologin"])
        for w in (self.which, self.b_touch, self.b_login, *self.turns.buttons()):
            w.setEnabled(True)
        self.release_focus()

    # Groessen: beim Ziehen aendert sich nur die Vorschau
    def put_slider(self, key, value):
        """Zeigt, was wirklich gilt, ausser der Benutzer stellt gerade etwas ein."""
        slider = self.sliders[key][0]
        slider.setEnabled(True)
        if not slider.busy() and key not in self.size_jobs and not self.sizing:
            slider.setValue(value)
            self.show_size(key, value)

    def show_size(self, key, value):
        if key == "scale":
            if not self.scales:
                return
            value = self.scales[value]
            self.preview.show_sizes(scale=value)
            value = round(value * 100)
        else:
            self.preview.show_sizes(**{key: value})
        self.sliders[key][1].setText(f"{value} %")

    def set_size(self, key, value):
        if key == "scale":
            return self.change_screen(scale=self.scales[value])
        self.size_jobs[key] = value
        self.work_sizes()

    def set_sizes(self, sizes):
        for key, value in sizes.items():
            self.sliders[key][0].setValue(value)
            self.size_jobs[key] = value
        self.work_sizes()

    def work_sizes(self):
        """Eine nach der anderen im Hintergrund; was inzwischen dazukommt, folgt danach."""
        if self.sizing or not self.size_jobs:
            return
        self.sizing, jobs = True, self.size_jobs
        self.size_jobs = {}
        write = {"text": touch.set_text, "bar": touch.set_bar, "buttons": touch.set_buttons}

        def run():
            notes = []
            for key, value in jobs.items():
                try:
                    notes.append(write[key](value) or "")
                except (core.AppError, OSError) as e:
                    notes.append(f"⚠  {e}")
            try:
                self.sizes_set.emit("\n\n".join(x for x in notes if x))
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_sizes_set(self, text):
        self.sizing = False
        if self.size_jobs:
            return self.work_sizes()
        self.read_screens()                # zeigt, was wirklich gilt
        self.win.panels_changed()
        if text:
            ui.tell(self.win, tr("Bildschirm und Touch"), text)

    def set_touch_power(self, on):
        port = (self.touch_state["assigned"] or [""])[-1] or (self.monitors[0]["connector"] if len(self.monitors) == 1 else "")
        if on and not port:
            self.power_row.set(False)
            return ui.tell(self.win, tr("Touch nach Stromausfall"), tr("Ordne den Touchscreen zuerst einem Bildschirm zu."))
        if on and not ui.ask(self, tr("Touch nach Stromausfall"), tr("Darf sich der Rechner beim Start selbst aus- und wieder "
                             "einschalten?"), tr("Das passiert nur, wenn der Bildschirm da ist, der Touchscreen aber fehlt, und "
                             "höchstens einmal hintereinander. Bei Rechnern von HP schaltet DartDeck dafür außerdem im BIOS das "
                             "Laden über USB-C bei ausgeschaltetem Rechner ab. Schaltest du das hier wieder aus, stellt "
                             "DartDeck es zurück."), tr("Einschalten")):
            return self.power_row.set(False)
        self.screens_job(lambda: self.system_helper.ask("touch_power", port if on else None))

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
            if on and system.waits(system.KEYBOARD):
                return tr("Die Tastatur ist eingeschaltet.\n\nVollständig arbeitet sie nach dem nächsten Neustart.")
            return ""
        self.screens_job(job)

    def set_touch_monitor(self):
        monitor = [*self.monitor["id"], self.monitor["connector"]] if self.b_touch.isChecked() else ["", "", ""]
        self.screens_job(lambda: system.set_touch_monitor(monitor))

    def set_login_screen(self):
        def job():
            self.system_helper.ask("login_screen")
            return tr("Bei der Anmeldung sind Größe und Drehung jetzt wie hier.")
        self.screens_job(job)

    def screens_job(self, job):
        """job laeuft im Hintergrund; gibt er Text zurueck, wird er angezeigt."""
        self.screens_busy = True
        self.hold_focus()
        for w in (self.keyboard_row.b, self.extra_row.b, self.power_row.b, self.which, self.b_touch, self.b_login,
                  *self.turns.buttons(), self.sliders["scale"][0]):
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
        self.win.panels_changed()
        if text:
            ui.tell(self.win, tr("Bildschirm und Touch"), text)

    # ------------------------------------------------------------ System
    def read_system(self):
        self.remote.refresh()

        def ask():
            state = {key: read() for key, _, _, read, _ in SYSTEM}
            state["unused"] = system.unused(), bool(unused_state()["removed"])
            try:
                self.system_read.emit(state)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        if not self.setting:
            threading.Thread(target=ask, daemon=True).start()

    def on_system(self, state):
        if not self.setting:
            self.show_unused(*state.pop("unused"))
            for key, on in state.items():
                self.system_rows[key].set(on)
            self.release_focus()

    def switch_system(self, key, on):
        warn = {"autologin": (tr("Automatisch anmelden?"), tr("Jeder, der den Rechner einschaltet, kommt dann an deine Daten.")),
                "passwordless": (tr("Ohne Passwortabfragen?"), tr("DartDeck darf dann ohne Rückfrage diese Systemeinstellungen "
                                 "ändern und Apps in Android installieren. Für andere Programme ändert sich nichts."))}
        if on and key in warn and not ui.ask(self, tr("System"), *warn[key], tr("Einschalten")):
            return self.system_rows[key].set(False)
        self.setting = True
        self.hold_focus()
        for row in self.system_rows.values():
            row.b.setEnabled(False)
        write = next(w for k, _, _, _, w in SYSTEM if k == key)

        def run():
            text, bad = "", False
            try:
                if key == "dock":
                    text = system.set_dock(on, self.system_helper)
                elif write:
                    write(on)
                else:
                    self.system_helper.ask(key, on)
            except (core.AppError, OSError) as e:
                text, bad = str(e), True
            try:
                self.system_set.emit(text, bad)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def set_slim(self, on):
        self.slimming = True
        self.hold_focus()
        for b in (self.b_android, self.b_aurora, self.slim_row.b):
            b.setEnabled(False)
        self.slim_text.setText(tr("Android wird umgestellt. Das kann eine Minute dauern …"))
        self.slim_text.show()
        self.win.android_size()            # setzt die Schriftgroesse, falls Android erst startet

        def run():
            problem = ""
            try:
                extras.set_slim(self.cfg, self.win.android, on)
            except (core.AppError, OSError) as e:
                problem = str(e)
            try:
                self.slim_set.emit(problem)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_slim_set(self, problem):
        self.slimming = False
        self.slim_text.hide()
        self.slim_row.set(bool(self.cfg.android_slim))
        for b in (self.b_android, self.b_aurora, self.slim_row.b):
            b.setEnabled(not self.busy)
        self.release_focus()
        if problem:
            ui.tell(self.win, tr("Android aufräumen"), problem, True)

    def show_unused(self, have, gone):
        self.unused = have
        self.unused_text.setText(
            tr("Vorinstallierte Programme wie LibreOffice, Karten und Kalender braucht ein Dartrechner nicht. Hier kannst du "
               "sie entfernen.") if have else tr("Hier gibt es nichts mehr zu entfernen."))
        self.b_unused.setVisible(bool(have))
        self.b_unused_back.setVisible(gone)
        for b in (self.b_unused, self.b_unused_back):
            b.setEnabled(True)

    def pick_unused(self):
        window = aufraeumen.Aufraeumen(self, self.unused)
        if window.exec():
            self.change_unused("unused", sorted(window.chosen))

    def change_unused(self, cmd, names):
        """Entfernen oder zurueckholen; der Text zeigt solange, wie weit es ist."""
        self.setting = True
        self.hold_focus()
        for b in (self.b_unused, self.b_unused_back, self.b_setup, *(row.b for row in self.system_rows.values())):
            b.setEnabled(False)

        def run():
            try:
                answer = self.system_helper.ask(cmd, names, self.unused_step.emit)
                text, bad = tr("Die Apps sind wieder da.") if cmd == "unused_back" else tr("Die Apps sind entfernt."), False
                if answer.get("kept"):
                    text = tr("Diese Apps bleiben, weil ein anderes Programm sie braucht: {names}",
                              names=", ".join(aufraeumen.NAMES[x] for x in answer["kept"]))
            except (core.AppError, OSError) as e:
                text, bad = str(e), True
            except RuntimeError:           # Fenster inzwischen geschlossen
                return
            try:
                self.system_set.emit(text, bad)
            except RuntimeError:
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_system_set(self, text, bad):
        self.setting = False
        if not self.isVisible():
            self.system_helper.close()
        self.read_system()                 # zeigt, was wirklich gilt
        self.win.panels_changed()
        if text:
            ui.tell(self.win, tr("System"), text, bad)

    def hideEvent(self, e):
        """Der Root-Helfer laeuft nur, solange man die Schalter sieht."""
        super().hideEvent(e)
        self.remote.close_helper()
        if not self.setting and not self.screens_busy:
            self.system_helper.close()

    def leave(self):
        if ui.ask(self, tr("DartDeck beenden"), tr("DartDeck wirklich beenden?"), tr("Android wird dabei heruntergefahren."),
                  tr("Beenden"), danger=True):
            self.win.close()
