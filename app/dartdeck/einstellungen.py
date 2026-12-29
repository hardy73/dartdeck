"""Ansicht „Einstellungen“: jede Aenderung gilt sofort."""
import threading

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QBoxLayout, QButtonGroup, QHBoxLayout, QVBoxLayout, QWidget

from . import __version__, autodarts, core, schritte, system, ui, waydroid
from .spielen import SIZES

WIDE = 1200                                # ab dieser Breite stehen die Karten in zwei Spalten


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
    looked = Signal(object)                # autodarts.Status
    started = Signal(str)                  # Autodarts-Dienst: "" oder Fehlertext
    system_read = Signal(object)           # {Schalter: an}
    system_set = Signal(str)               # "" oder Fehlertext

    def __init__(self, win):
        super().__init__(win, "Einstellungen")
        self.switches = []                 # [(QButtonGroup, Werte, liest den aktuellen Wert)]
        self.board = win.state.board
        self.busy = self.looking = False
        self.setting = False               # eine Systemeinstellung wird gerade geaendert
        self.system_helper = waydroid.Helper("sys_helper.py")
        inner = QWidget()
        self.columns = QBoxLayout(QBoxLayout.TopToBottom, inner)
        self.columns.setContentsMargins(0, 0, 0, 0)
        self.columns.setSpacing(18)
        for cards in ((self._autodarts, self._account, self._board, self._display),
                      (self._system, self._updates, self._help)):
            column = QVBoxLayout()
            column.setSpacing(18)
            for build in cards:
                frame = ui.card()
                lay = QVBoxLayout(frame)
                lay.setContentsMargins(22, 18, 22, 20)
                lay.setSpacing(12)
                build(lay)
                column.addWidget(frame)
            column.addStretch()
            self.columns.addLayout(column, 1)
        self.box.addWidget(ui.scroll_area(inner), 1)
        self.diagnosed.connect(self.on_diagnosed)
        self.looked.connect(self.on_looked)
        self.started.connect(self.on_started)
        self.system_read.connect(self.on_system)
        self.system_set.connect(self.on_system_set)
        self.refresh()

    # ------------------------------------------------------------ Karten
    def _autodarts(self, lay):
        lay.addWidget(ui.label("Autodarts", "heading"))
        self.ad_state = ui.label("Wird geprüft …", wrap=True)
        lay.addWidget(self.ad_state)
        self.ad_hint = ui.label("", "muted", wrap=True)
        lay.addWidget(self.ad_hint)
        self.b_autodarts = ui.button("Board einrichten", self.open_board, "primary")
        lay.addWidget(self.b_autodarts)
        self.show_autodarts(None)

    def _account(self, lay):
        lay.addWidget(ui.label("Google-Konto und Play Store", "heading", wrap=True))
        lay.addWidget(ui.label("Mit einem Google-Konto in Android installiert DartDeck Apps direkt aus dem Play Store. "
                               "Ein Assistent führt dich durch die Einrichtung.", "muted", wrap=True))
        self.b_account = ui.button("Einrichten oder Konto prüfen", lambda: self.win.waydroid(), "primary")
        lay.addWidget(self.b_account)

    def _board(self, lay):
        lay.addWidget(ui.label("Board", "heading"))
        self._switch(lay, (("Virtuelles Board von DartBridge", "dartbridge"), ("Aus", "off")),
                     lambda: self.cfg.bt_mode, self.set_board)
        self.board_state = ui.label("", wrap=True)
        lay.addWidget(self.board_state)
        lay.addWidget(ui.button("DartBridge öffnen", lambda: QDesktopServices.openUrl(QUrl(self.cfg.dartbridge))))

    def _display(self, lay):
        lay.addWidget(ui.label("Anzeige", "heading"))
        modes = (("Vollbild", True), ("Fenster", False))
        lay.addWidget(ui.label("Android-Apps"))
        self._switch(lay, modes, lambda: self.cfg.fullscreen, self.set_fullscreen)
        lay.addSpacing(6)
        lay.addWidget(ui.label("DartDeck selbst (mit Tastatur auch F11)", wrap=True))
        self._switch(lay, modes, lambda: self.cfg.window_full, lambda full: self.win.set_window_full(full))
        lay.addSpacing(6)
        lay.addWidget(ui.label("Apps in „Spielen“"))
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

    def _system(self, lay):
        lay.addWidget(ui.label("System", "heading"))
        self.system_rows = {}
        for key, title, text, _, _ in SYSTEM:
            self.system_rows[key] = row = ui.SwitchRow(title, text, lambda on, k=key: self.switch_system(k, on))
            row.layout().setContentsMargins(0, 0, 0, 0)
            row.set(False, False)
            lay.addWidget(row)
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

    def _help(self, lay):
        lay.addWidget(ui.label("Hilfe", "heading"))
        self.android_state = ui.label("", "muted", wrap=True)
        lay.addWidget(self.android_state)
        lay.addWidget(ui.label("Die Diagnose packt Protokolle zur Fehlersuche in eine Datei in deinem persönlichen "
                               "Ordner. Sie wird nirgendwohin geschickt.", "muted", wrap=True))
        self.b_diagnose = ui.button("Diagnose speichern", self.diagnose)
        lay.addWidget(self.b_diagnose)
        lay.addWidget(ui.button("DartDeck beenden", self.leave, "danger"))

    def _switch(self, lay, options, read, write):
        """Umschaltknoepfe nebeneinander; write(Wert) nur, wenn der Benutzer etwas anderes waehlt."""
        group, row = QButtonGroup(self), QHBoxLayout()
        row.setSpacing(12)
        for i, (text, value) in enumerate(options):
            b = ui.button(text, lambda v=value: v != read() and write(v))
            b.setCheckable(True)
            group.addButton(b, i)
            row.addWidget(b, 1)
        lay.addLayout(row)
        self.switches.append((group, [value for _, value in options], read))

    # ------------------------------------------------------------ Anzeige
    def refresh(self):
        for group, values, read in self.switches:
            if read() in values:
                group.button(values.index(read())).setChecked(True)      # loest kein clicked aus
        size = self.tile_size()
        self.size_text.setText(f"{size} %")
        self.smaller.setEnabled(size != SIZES[0])
        self.larger.setEnabled(size != SIZES[-1])
        self.show_board()

    def tile_size(self):
        return self.cfg.tile_size if self.cfg.tile_size in SIZES else 100

    def shown(self):
        self.refresh()
        self.look()
        self.read_system()

    def look(self):
        """Autodarts nur abfragen, solange man die Karte auch sieht."""
        if self.looking or not autodarts.installed():
            return self.show_autodarts(None)
        self.looking = True

        def ask():
            status = autodarts.status(self.cfg)
            try:
                self.looked.emit(status)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=ask, daemon=True).start()

    def on_looked(self, status):
        self.looking = False
        self.show_autodarts(status)

    def show_autodarts(self, s):
        """s None = noch keine Antwort oder nicht installiert."""
        have = autodarts.installed()
        self.b_autodarts.setText("Zu „Neue Apps“" if not have else "Board einrichten" if s is None or s.running else
                                 "Autodarts starten")
        self.b_autodarts.setEnabled(not self.busy)
        if not have:
            lines, hint, color = ["Nicht installiert"], "Installieren kannst du es unter „Neue Apps“.", ui.MUTED
        elif s is None:
            return
        elif not s.running:
            lines, hint, color = ["Autodarts läuft nicht"], "Ohne Autodarts werden keine Würfe erkannt.", ui.RED
        else:
            lines = ["Board angemeldet" if s.account else "Noch kein Board angemeldet",
                     f"{s.cams} Kamera{'' if s.cams == 1 else 's'} eingerichtet" if s.cams else "Keine Kamera eingerichtet"]
            color = ui.GREEN if s.account and s.cams else ui.AMBER
            hint = ("Im Fenster, das sich öffnet: oben rechts auf „Sign in“ anmelden, dann beim Kamerasymbol die "
                    "Kameras auswählen." if color == ui.AMBER else "")
            if s.source:
                hint += ("\n" if hint else "") + (
                    "DartBridge gibt die Würfe von Autodarts an die Android-Apps weiter." if s.source == "autodarts" else
                    "DartBridge benutzt gerade ein Bluetooth-Board. Für Würfe von Autodarts dort die Quelle umstellen.")
        self.ad_state.setText("\n".join(f"●  {x}" for x in lines))
        self.ad_state.setStyleSheet(f"color: {color}")
        self.ad_hint.setText(hint)
        self.ad_hint.setVisible(bool(hint))

    def open_board(self):
        if not autodarts.installed():
            return self.win.go("neu")
        if url := autodarts.board_url():
            return self.win.open_autodarts(url)
        self.b_autodarts.setEnabled(False)
        self.ad_state.setText("●  Autodarts wird gestartet …")

        def run():
            try:
                autodarts.start()
                problem = ""
            except core.AppError as e:
                problem = str(e)
            try:
                self.started.emit(problem)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_started(self, problem):
        self.b_autodarts.setEnabled(not self.busy)
        self.look()
        if problem:
            ui.tell(self.win, "Autodarts", problem, True)

    def set_state(self, state):
        self.board = state.board
        if state.busy != self.busy:
            self.busy = state.busy
            self.b_autodarts.setEnabled(not self.busy)
            self.b_update.setEnabled(core.INSTALLED and not self.busy and not self.update_asked)
        if self.isVisible():
            self.look()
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

    def show_board(self):
        """Nach dem Umschalten ist der letzte Zustand veraltet, bis das Hauptfenster neu gefragt hat."""
        off = self.cfg.bt_mode == "off"
        if not off and self.board == "off":
            text, color = "Wird geprüft …", ui.MUTED
        else:
            state = ui.State(board="off" if off else self.board)
            text, color = state.board_text, state.board_color
        self.board_state.setText(f"●  {text}")
        self.board_state.setStyleSheet(f"color: {color}")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.columns.setDirection(QBoxLayout.LeftToRight if self.width() >= WIDE else QBoxLayout.TopToBottom)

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

    def switch_system(self, key, on):
        warn = {"autologin": ("Automatisch anmelden?", "Jeder, der den Rechner einschaltet, kommt dann an deine Daten."),
                "passwordless": ("Ohne Passwortabfragen?", "DartDeck darf dann ohne Rückfrage diese Systemeinstellungen "
                                 "ändern und Apps in Android installieren. Für andere Programme ändert sich nichts.")}
        if on and key in warn and not ui.ask(self, "System", *warn[key], "Einschalten"):
            return self.system_rows[key].set(False)
        self.setting = True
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
        if not self.setting:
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
