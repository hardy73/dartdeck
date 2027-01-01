"""Ansicht „Autodarts“: spielen, Board einrichten, aktualisieren, Browser-Erweiterungen."""
import threading

from PySide6.QtCore import QStandardPaths, QTimer, Signal
from PySide6.QtWidgets import QFileDialog, QGridLayout, QVBoxLayout

from . import autodarts, browser, darts_hub_karte, erweiterungen, finder, fokus, matrix, ui, waydroid
from .core import AppError
from .sprache import tr


class Autodarts(ui.View):
    title, icon = "Autodarts", "target"
    looked = Signal(object)                # autodarts.Status
    started = Signal(str)                  # Dienst: "" oder Fehlertext
    versions = Signal(str, str)            # installierte und neueste Version
    step = Signal(str)
    read = Signal(str)                     # Zustand der Wurferkennung, siehe autodarts.state()
    did = Signal(str, str)                 # Befehl, "" oder Fehlertext
    ended = Signal(str)                    # Installation: "" oder Fehlertext
    switched = Signal(str)                 # Erweiterungen: "" oder Fehlertext

    def __init__(self, win):
        super().__init__(win, "Autodarts")
        self.busy = self.looking = self.working = self.setting = self.reading = False
        self.doing, self.now = "", None   # laufender Befehl, letzter Zustand (None = noch keiner)
        self.have = self.new = ""
        self.helper = waydroid.Helper("sys_helper.py")
        self.columns = ui.Columns([[self._play, self._control, self._cameras, self._program, self._hub], [self._extensions]])
        self.box.addWidget(ui.scroll_area(self.columns), 1)
        self.looked.connect(self.on_looked)
        self.read.connect(self.on_read)
        self.did.connect(self.on_did)
        self.clock = QTimer(self, interval=1000)
        self.clock.timeout.connect(self.watch)
        self.started.connect(self.on_started)
        self.versions.connect(self.on_versions)
        self.step.connect(self.program.setText)
        self.ended.connect(self.on_ended)
        self.switched.connect(self.on_switched)
        self.refresh()

    # ------------------------------------------------------------ Karten
    def _play(self, lay):
        lay.addWidget(ui.label(tr("Spielen"), "heading"))
        self.state = ui.label(tr("Wird geprüft …"), wrap=True)
        lay.addWidget(self.state)
        self.hint = ui.label("", "muted", wrap=True)
        lay.addWidget(self.hint)
        self.b_play = ui.button(tr("Autodarts öffnen"), lambda: self.win.open_autodarts(), "primary")
        lay.addWidget(self.b_play)
        self.b_board = ui.button(tr("Board einrichten"), self.open_board)
        lay.addWidget(self.b_board)

    def _control(self, lay):
        self.control_card = lay.parentWidget()
        lay.addWidget(ui.label(tr("Steuerung"), "heading"))
        self.live = ui.label("", wrap=True)
        lay.addWidget(self.live)
        grid = QGridLayout()
        grid.setSpacing(10)
        self.controls = {}
        for n, (what, text) in enumerate((("start", tr("Start")), ("stop", tr("Stop")), ("reset", tr("Reset")),
                                          ("calibrate", tr("Kalibrieren")))):
            self.controls[what] = b = ui.button(text, lambda w=what: self.control(w))
            grid.addWidget(b, n // 2, n % 2)
        lay.addLayout(grid)

    LIVE = (("start", tr("Startet …"), ui.AMBER), ("stopping", tr("Hält an …"), ui.AMBER), ("stop", tr("Angehalten"), ui.RED),
            ("calib", tr("Kalibriert …"), ui.AMBER), ("takeout", tr("Pfeile ziehen"), ui.AMBER),
            ("error", tr("Autodarts meldet einen Fehler"), ui.RED), ("offline", tr("Keine Verbindung zu Autodarts"), ui.RED))
    DOING = {"start": tr("Startet …"), "stop": tr("Hält an …"), "reset": tr("Wird zurückgesetzt …"),
             "calibrate": tr("Kalibriert …")}

    def watch(self):
        """Jede Sekunde, solange man die Seite sieht."""
        if self.reading or not autodarts.installed():
            return
        self.reading = True
        threading.Thread(target=lambda: self.emit(self.read, autodarts.state()), daemon=True).start()

    def on_read(self, state):
        self.reading = False
        changed = self.now is not None and bool(state) != bool(self.now)
        self.now = state
        self.show_control()
        if changed:
            self.look()

    def show_control(self):
        self.control_card.setVisible(autodarts.installed())
        now = self.now or ""
        text, color = (tr("Bereit"), ui.GREEN) if now else (tr("Autodarts läuft nicht"), ui.RED)
        text, color = next(((t, c) for key, t, c in self.LIVE if now.startswith(key)), (text, color))
        if self.now is None:
            text, color = tr("Wird geprüft …"), ui.MUTED
        if self.doing:
            text, color = self.DOING[self.doing], ui.AMBER
        self.live.setText("●  " + text)
        self.live.setStyleSheet(f"color: {color}")
        free = not (self.busy or self.working or self.doing or self.now is None)
        halted = not now or now.startswith(("stop", "error", "offline"))
        for what, b in self.controls.items():
            b.setEnabled(free and (halted if what == "start" else bool(now) and not now.startswith("stop")))

    def control(self, what):
        if what == "calibrate" and not ui.ask(self.win, tr("Kalibrieren"), tr("Autodarts jetzt kalibrieren?"), tr(
                "Zieh vorher alle Pfeile aus dem Board und schalte das Licht am Board ein."), tr("Kalibrieren")):
            return
        self.doing = what
        self.show_control()

        def run():
            try:
                autodarts.control(what)
                problem = ""
            except AppError as e:
                problem = str(e)
            self.emit(self.did, what, problem)
        threading.Thread(target=run, daemon=True).start()

    def on_did(self, what, problem):
        self.doing = ""
        self.show_control()
        self.watch()
        if problem:
            ui.tell(self.win, "Autodarts", problem, True)
        elif what == "calibrate":
            ui.tell(self.win, tr("Kalibrieren"), tr("Autodarts ist neu kalibriert"))

    def _cameras(self, lay):
        lay.addWidget(ui.label(tr("Kameras scharfstellen"), "heading", wrap=True))
        lay.addWidget(ui.label(tr("Du drehst an der Linse, DartDeck misst mit und sagt dir, wann das Bild am schärfsten ist. "
                                  "Autodarts macht solange Pause."), "muted", wrap=True))
        self.b_focus = ui.button(tr("Scharfstellen"), self.focus)
        lay.addWidget(self.b_focus)

    def focus(self):
        """Autodarts anhalten, Fenster zeigen, danach alles zuruecksetzen."""
        if ui.ask(self.win, tr("Kameras scharfstellen"), tr("Kameras jetzt scharfstellen?"), tr(
                "Autodarts macht Pause, bis du fertig bist. Zieh vorher die Pfeile aus dem Board und schalte das Licht am "
                "Board ein. Drehst du an einer Linse, musst du Autodarts danach neu kalibrieren."), tr("Los geht’s")):
            fokus.Fokus(self.win).exec()
            self.look()

    def _program(self, lay):
        lay.addWidget(ui.label(tr("Programm"), "heading"))
        self.program = ui.label("", "muted", wrap=True)
        lay.addWidget(self.program)
        self.b_get = ui.button(tr("Installieren"), self.install, "primary")
        lay.addWidget(self.b_get)

    def _hub(self, lay):
        lay.addWidget(darts_hub_karte.Karte(self.win, self.cfg))

    def _extensions(self, lay):
        lay.addWidget(ui.label(tr("Browser-Erweiterungen"), "heading", wrap=True))
        lay.addWidget(ui.label(
            tr("Sie kommen aus dem Chrome Web Store von anderen Entwicklern und können mitlesen, was du auf der "
            "Spielseite tust. Der Browser hält sie aktuell. Sie gelten auch für Chromium außerhalb von DartDeck, dort "
            "steht dann „Wird von deiner Organisation verwaltet“."), "muted", wrap=True))
        self.rows = {}
        for key, (title, text) in erweiterungen.TEXT.items():
            self.rows[key] = row = ui.SwitchRow(title, text, lambda on, k=key: self.switch(k, on))
            row.layout().setContentsMargins(0, 0, 0, 0)
            lay.addWidget(row)
        self.more, self.more_known = QVBoxLayout(), None
        self.more.setSpacing(12)
        lay.addSpacing(6)
        lay.addWidget(ui.label(tr("Weitere Erweiterungen"), "heading", wrap=True))
        lay.addWidget(ui.label(
            tr("Im Chrome Web Store tippst du bei der Erweiterung auf „Hinzufügen“, der Hinweis auf Chrome stört nicht. "
               "Danach schließt du das Fenster, und sie steht hier. Aus Dateien (ZIP oder CRX) geladene Erweiterungen "
               "aktualisieren sich nicht selbst. Beide gelten nur im Browserfenster von DartDeck."), "muted", wrap=True))
        lay.addLayout(self.more)
        self.b_store = ui.button(tr("Chrome Web Store öffnen"), lambda: self.win.open_autodarts(erweiterungen.STORE, plain=True))
        self.b_file = ui.button(tr("Aus Datei laden …"), self.pick_extension)
        self.b_manage = ui.button(tr("Im Browser verwalten"), self.manage)
        for b in (self.b_store, self.b_file, self.b_manage):
            lay.addWidget(b)
        lay.addSpacing(6)
        self.b_plain = ui.button(tr("Erweiterungen einstellen"), self.open_plain)
        lay.addWidget(self.b_plain)
        lay.addWidget(ui.label(tr("Öffnet Autodarts in einem Browserfenster mit Leiste. Oben rechts findest du die "
                               "Symbole der Erweiterungen."), "muted", wrap=True))

    # ------------------------------------------------------------ Zustand
    def refresh(self):
        self.show_status(None)
        self.show_control()
        self.show_program()
        self.show_extensions()

    def shown(self):
        self.refresh()
        self.look()
        self.watch()
        self.clock.start()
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
        self.b_focus.setEnabled(not self.busy and not self.working)
        if not have:
            lines, color = [tr("Wurferkennung nicht installiert")], ui.MUTED
            hint = tr("Spielen geht auch ohne, dann gibst du die Würfe auf der Seite von Hand ein.")
        elif s is None:
            return
        elif not s.running:
            lines, hint, color = [tr("Autodarts läuft nicht")], tr("Ohne Autodarts werden keine Würfe erkannt."), ui.RED
        else:
            lines = [tr("Board angemeldet") if s.account else tr("Noch kein Board angemeldet"),
                     tr("Keine Kamera eingerichtet") if not s.cams else tr("1 Kamera eingerichtet") if s.cams == 1 else
                     tr("{cams} Kameras eingerichtet", cams=s.cams)]
            color = ui.GREEN if s.account and s.cams else ui.AMBER
            hint = (tr("Tippe auf „Board einrichten“. Im Fenster, das sich öffnet: oben rechts auf „Sign in“ anmelden, dann "
                    "beim Kamerasymbol die Kameras auswählen.") if color == ui.AMBER else "")
            if s.source:
                hint += ("\n" if hint else "") + (
                    tr("DartBridge gibt die Würfe von Autodarts an die Android-Apps weiter.") if s.source == "autodarts" else
                    tr("DartBridge benutzt gerade ein Bluetooth-Board. Für Würfe von Autodarts dort die Quelle umstellen."))
        self.b_board.setText(tr("Autodarts starten") if not (s is None or s.running) else
                             tr("Boardmanager") if s and s.account and s.cams else tr("Board einrichten"))
        self.state.setText("\n".join(f"●  {x}" for x in lines))
        self.state.setStyleSheet(f"color: {color}")
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))

    def open_board(self):
        if url := autodarts.board_url():
            return self.win.open_autodarts(url)
        self.b_board.setEnabled(False)
        self.state.setText(tr("●  Autodarts wird gestartet …"))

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
            self.program.setText((tr("Installiert, Version {have}", have=self.have) if self.have else tr("Installiert"))
                                 + (tr(". Neu: Version {new}", new=self.new) if newer else tr(". Das ist die neueste.") if
                                    self.have and self.new else "") if have else
                                 tr("Automatische Wurferkennung. Sie läuft direkt auf diesem Rechner. Du brauchst dafür "
                                 "Kameras am Board und ein Autodarts-Konto."))
        self.b_get.setVisible(newer or not have)
        self.b_get.setText(tr("Aktualisieren") if have else tr("Installieren"))
        self.b_get.setEnabled(not (self.working or self.busy))
        self.b_focus.setEnabled(not (self.working or self.busy))

    def install(self):
        have = autodarts.installed()
        if not ui.ask(self.win, "Autodarts", tr("Autodarts jetzt aktualisieren?") if have else tr("Autodarts jetzt installieren?"),
                      tr("DartDeck lädt den offiziellen Installer von autodarts.sh und führt ihn aus. Autodarts läuft danach "
                      "im Hintergrund und startet mit, wenn du dich am Rechner anmeldest. Deine Einstellungen in "
                      "Autodarts bleiben erhalten."), tr("Aktualisieren") if have else tr("Installieren")):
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
                problem = tr("Unerwarteter Fehler: {name}: {e}", name=type(e).__name__, e=e)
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
        free = bool(browser.find()) and not self.busy
        for b in (self.b_plain, self.b_store, self.b_file, self.b_manage):
            b.setEnabled(free)
        self.show_more()

    def show_more(self):
        """Zeilen fuer selbst geladene Erweiterungen; neu gebaut nur, wenn sich etwas geaendert hat."""
        store, files = erweiterungen.from_store(), erweiterungen.from_files()
        self.b_manage.setVisible(bool(store))
        if (store, files, self.cfg.matrix_on) == self.more_known:
            return
        self.more_known = store, files, self.cfg.matrix_on
        while self.more.count():
            w = self.more.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for ident, name, on in store:
            self.more_row(name, tr("Aus dem Chrome Web Store"), on, lambda on, i=ident: erweiterungen.switch_store(i, on))
        for folder, name, version, on in files:
            matrix_ = folder == matrix.FOLDER and self.cfg.matrix_on       # die haelt matrix_pflege.py aktuell
            row = self.more_row(name, tr("Gehört zur Dartroom Matrix, Version {version}", version=version) if matrix_ else
                                tr("Aus einer Datei, Version {version}", version=version), on,
                                lambda on, f=folder: erweiterungen.switch_file(f, on))
            if matrix_:
                continue
            b = ui.button(tr("Entfernen"), lambda f=folder, n=name: self.drop_extension(f, n), "remove")
            b.setAccessibleName(tr("{name} entfernen", name=name))
            row.layout().insertWidget(1, b)

    def more_row(self, name, text, on, change):
        def changed(on):
            try:
                change(on)
            except OSError as e:
                ui.tell(self.win, tr("Browser-Erweiterungen"), str(e), True)
            QTimer.singleShot(0, self, self.show_more)
        row = ui.SwitchRow(name, text, changed)
        row.layout().setContentsMargins(0, 0, 0, 0)
        row.set(on)
        self.more.addWidget(row)
        return row

    def pick_extension(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Erweiterung wählen"),
                                              QStandardPaths.writableLocation(QStandardPaths.DownloadLocation), tr("Browser-Erweiterungen") + " (*.zip *.crx)")
        if not path:
            return
        try:
            name = erweiterungen.add(path)
        except AppError as e:
            return ui.tell(self.win, tr("Browser-Erweiterungen"), str(e), True)
        self.show_more()
        ui.tell(self.win, tr("Browser-Erweiterungen"), tr("„{name}“ ist geladen und eingeschaltet.", name=name))

    def drop_extension(self, folder, name):
        if ui.ask(self.win, tr("Browser-Erweiterungen"), tr("„{name}“ entfernen?", name=name),
                  tr("Die Datei, aus der du sie geladen hast, bleibt."), tr("Entfernen"), danger=True):
            try:
                erweiterungen.remove(folder)
            except OSError as e:
                ui.tell(self.win, tr("Browser-Erweiterungen"), str(e), True)
            self.show_more()

    def manage(self):
        """Seite des Browsers mit allen Erweiterungen, dort lassen sie sich auch entfernen."""
        browser.PROFILE.mkdir(parents=True, exist_ok=True)
        browser.MANAGE.touch()
        self.win.open_autodarts("about:blank", plain=True)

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
            ui.tell(self.win, tr("Browser-Erweiterungen"), problem, True)

    def open_plain(self):
        self.win.open_autodarts(plain=True)

    def hideEvent(self, e):
        """Der Root-Helfer laeuft nur, solange man die Schalter sieht."""
        super().hideEvent(e)
        self.clock.stop()
        if not self.setting:
            self.helper.close()
