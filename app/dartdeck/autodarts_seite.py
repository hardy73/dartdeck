"""Ansicht „Autodarts“: spielen, Board einrichten, aktualisieren, Browser-Erweiterungen."""
import threading

from PySide6.QtCore import Signal

from . import autodarts, browser, erweiterungen, finder, ui, waydroid
from .core import AppError


class Autodarts(ui.View):
    title, icon = "Autodarts", "target"
    looked = Signal(object)                # autodarts.Status
    started = Signal(str)                  # Dienst: "" oder Fehlertext
    versions = Signal(str, str)            # installierte und neueste Version
    step = Signal(str)
    ended = Signal(str)                    # Installation: "" oder Fehlertext
    switched = Signal(str)                 # Erweiterungen: "" oder Fehlertext

    def __init__(self, win):
        super().__init__(win, "Autodarts")
        self.busy = self.looking = self.working = self.setting = False
        self.have = self.new = ""
        self.helper = waydroid.Helper("sys_helper.py")
        self.columns = ui.Columns([[self._play, self._program], [self._extensions]])
        self.box.addWidget(ui.scroll_area(self.columns), 1)
        self.looked.connect(self.on_looked)
        self.started.connect(self.on_started)
        self.versions.connect(self.on_versions)
        self.step.connect(self.program.setText)
        self.ended.connect(self.on_ended)
        self.switched.connect(self.on_switched)
        self.refresh()

    # ------------------------------------------------------------ Karten
    def _play(self, lay):
        lay.addWidget(ui.label("Spielen", "heading"))
        self.state = ui.label("Wird geprüft …", wrap=True)
        lay.addWidget(self.state)
        self.hint = ui.label("", "muted", wrap=True)
        lay.addWidget(self.hint)
        self.b_play = ui.button("Autodarts öffnen", lambda: self.win.open_autodarts(), "primary")
        lay.addWidget(self.b_play)
        self.b_board = ui.button("Board einrichten", self.open_board)
        lay.addWidget(self.b_board)

    def _program(self, lay):
        lay.addWidget(ui.label("Programm", "heading"))
        self.program = ui.label("", "muted", wrap=True)
        lay.addWidget(self.program)
        self.b_get = ui.button("Installieren", self.install, "primary")
        lay.addWidget(self.b_get)

    def _extensions(self, lay):
        lay.addWidget(ui.label("Browser-Erweiterungen", "heading", wrap=True))
        lay.addWidget(ui.label(
            "Sie kommen aus dem Chrome Web Store von anderen Entwicklern und können mitlesen, was du auf der "
            "Spielseite tust. Der Browser hält sie aktuell. Sie gelten auch für Chromium außerhalb von DartDeck, dort "
            "steht dann „Wird von deiner Organisation verwaltet“.", "muted", wrap=True))
        self.rows = {}
        for key, (title, text) in erweiterungen.TEXT.items():
            self.rows[key] = row = ui.SwitchRow(title, text, lambda on, k=key: self.switch(k, on))
            row.layout().setContentsMargins(0, 0, 0, 0)
            lay.addWidget(row)
        self.b_plain = ui.button("Erweiterungen einstellen", self.open_plain)
        lay.addWidget(self.b_plain)
        lay.addWidget(ui.label("Öffnet Autodarts in einem Browserfenster mit Leiste. Oben rechts findest du die "
                               "Symbole der Erweiterungen.", "muted", wrap=True))

    # ------------------------------------------------------------ Zustand
    def refresh(self):
        self.show_status(None)
        self.show_program()
        self.show_extensions()

    def shown(self):
        self.refresh()
        self.look()
        threading.Thread(target=lambda: self.emit(self.versions, autodarts.version() if autodarts.installed() else "",
                                                  autodarts.newest()), daemon=True).start()

    def set_state(self, state):
        if state.busy != self.busy:
            self.busy = state.busy
            self.refresh()
        if self.isVisible():
            self.look()

    def emit(self, signal, *args):
        try:
            signal.emit(*args)
        except RuntimeError:               # Fenster inzwischen geschlossen
            pass

    def look(self):
        if self.looking or not autodarts.installed():
            return
        self.looking = True
        threading.Thread(target=lambda: self.emit(self.looked, autodarts.status(self.cfg)), daemon=True).start()

    def on_looked(self, status):
        self.looking = False
        self.show_status(status)

    def show_status(self, s):
        """s None = noch keine Antwort oder nicht installiert."""
        have = autodarts.installed()
        self.b_play.setEnabled(not self.busy)
        self.b_board.setVisible(have)
        self.b_board.setEnabled(not self.busy)
        if not have:
            lines, color = ["Wurferkennung nicht installiert"], ui.MUTED
            hint = "Spielen geht auch ohne, dann gibst du die Würfe auf der Seite von Hand ein."
        elif s is None:
            return
        elif not s.running:
            lines, hint, color = ["Autodarts läuft nicht"], "Ohne Autodarts werden keine Würfe erkannt.", ui.RED
        else:
            lines = ["Board angemeldet" if s.account else "Noch kein Board angemeldet",
                     f"{s.cams} Kamera{'' if s.cams == 1 else 's'} eingerichtet" if s.cams else "Keine Kamera eingerichtet"]
            color = ui.GREEN if s.account and s.cams else ui.AMBER
            hint = ("Tippe auf „Board einrichten“. Im Fenster, das sich öffnet: oben rechts auf „Sign in“ anmelden, dann "
                    "beim Kamerasymbol die Kameras auswählen." if color == ui.AMBER else "")
            if s.source:
                hint += ("\n" if hint else "") + (
                    "DartBridge gibt die Würfe von Autodarts an die Android-Apps weiter." if s.source == "autodarts" else
                    "DartBridge benutzt gerade ein Bluetooth-Board. Für Würfe von Autodarts dort die Quelle umstellen.")
        self.b_board.setText("Board einrichten" if s is None or s.running else "Autodarts starten")
        self.state.setText("\n".join(f"●  {x}" for x in lines))
        self.state.setStyleSheet(f"color: {color}")
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))

    def open_board(self):
        if url := autodarts.board_url():
            return self.win.open_autodarts(url)
        self.b_board.setEnabled(False)
        self.state.setText("●  Autodarts wird gestartet …")

        def run():
            try:
                autodarts.start()
                problem = ""
            except AppError as e:
                problem = str(e)
            self.emit(self.started, problem)
        threading.Thread(target=run, daemon=True).start()

    def on_started(self, problem):
        self.b_board.setEnabled(not self.busy)
        self.look()
        if problem:
            ui.tell(self.win, "Autodarts", problem, True)

    # ------------------------------------------------------------ Programm
    def on_versions(self, have, new):
        self.have, self.new = have, new
        self.show_program()

    def show_program(self):
        have = autodarts.installed()
        newer = bool(have and self.have and self.new and finder.is_newer(self.new, self.have))
        if not self.working:
            self.program.setText(f"Installiert{', Version ' + self.have if self.have else ''}"
                                 + (f". Neu: Version {self.new}" if newer else ". Das ist die neueste." if
                                    self.have and self.new else "") if have else
                                 "Automatische Wurferkennung. Sie läuft direkt auf diesem Rechner. Du brauchst dafür "
                                 "Kameras am Board und ein Autodarts-Konto.")
        self.b_get.setVisible(newer or not have)
        self.b_get.setText("Aktualisieren" if have else "Installieren")
        self.b_get.setEnabled(not (self.working or self.busy))

    def install(self):
        have = autodarts.installed()
        if not ui.ask(self.win, "Autodarts", "Autodarts jetzt aktualisieren?" if have else "Autodarts jetzt installieren?",
                      "DartDeck lädt den offiziellen Installer von autodarts.sh und führt ihn aus. Autodarts läuft danach "
                      "im Hintergrund und startet mit, wenn du dich am Rechner anmeldest. Deine Einstellungen in "
                      "Autodarts bleiben erhalten.", "Aktualisieren" if have else "Installieren"):
            return
        self.working = True
        self.show_program()

        def run():
            try:
                autodarts.install(lambda text: self.emit(self.step, text))
                problem = ""
            except AppError as e:
                problem = str(e)
            except Exception as e:  # noqa: BLE001
                problem = f"Unerwarteter Fehler: {type(e).__name__}: {e}"
            self.emit(self.ended, problem)
        threading.Thread(target=run, daemon=False).start()

    def on_ended(self, problem):
        self.working = False
        self.win.look_autodarts()
        self.win.rebuild()
        self.shown()
        if problem:
            ui.tell(self.win, "Autodarts", problem, True)

    # ------------------------------------------------------------ Erweiterungen
    def show_extensions(self):
        if self.setting:
            return
        ready = "chromium" in browser.find()
        for key, on in erweiterungen.active().items():
            self.rows[key].set(on, ready and not self.busy)
        self.b_plain.setEnabled(bool(browser.find()) and not self.busy)

    def switch(self, key, on):
        self.setting = True
        self.setFocus()
        for row in self.rows.values():
            row.b.setEnabled(False)

        def run():
            try:
                self.helper.ask("extensions", {key: on})
                problem = ""
            except (AppError, OSError) as e:
                problem = str(e)
            self.emit(self.switched, problem)
        threading.Thread(target=run, daemon=True).start()

    def on_switched(self, problem):
        self.setting = False
        if not self.isVisible():
            self.helper.close()
        self.show_extensions()             # zeigt, was wirklich gilt
        if problem:
            ui.tell(self.win, "Browser-Erweiterungen", problem, True)

    def open_plain(self):
        self.win.open_autodarts(plain=True)

    def hideEvent(self, e):
        """Der Root-Helfer laeuft nur, solange man die Schalter sieht."""
        super().hideEvent(e)
        if not self.setting:
            self.helper.close()
