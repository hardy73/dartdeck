"""Ansicht „Neue Apps“: Dart-Apps aus dem Play Store oder von den Portalen holen, eigene Apps laden."""
import threading

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QBoxLayout, QFileDialog, QHBoxLayout, QLineEdit, QProgressBar, QVBoxLayout, QWidget

from . import autodarts, core, finder, ui
from .core import AppError

NARROW = 900                               # darunter stehen die Knoepfe unter dem Text


class Row:
    """Karte einer App. found: ... = noch keine Antwort, None = kein Netz, sonst [Found]."""

    def __init__(self, view, package, name, maker):
        self.view, self.package, self.name, self.found, self.have = view, package, name, ..., None
        self.card = ui.card()
        self.box = QBoxLayout(QBoxLayout.LeftToRight, self.card)
        self.box.setContentsMargins(16, 14, 16, 14)
        self.box.setSpacing(14)
        self.info = QHBoxLayout()
        self.info.setSpacing(16)
        self.icon, self.pic = None, None
        text = QVBoxLayout()
        text.setSpacing(4)
        self.state = ui.label("", "muted", wrap=True)
        for lab in (ui.label(f"{name}  –  {maker}" if maker else name, "heading", wrap=True), self.state):
            lab.setMinimumWidth(1)         # ein langes Wort darf die Karte nicht verbreitern
            text.addWidget(lab)
        self.info.addLayout(text, 1)
        self.box.addLayout(self.info, 1)
        self.tools = QHBoxLayout()
        self.tools.setSpacing(12)
        self.web = ui.button("Im Browser", lambda: view.browse(self))
        self.get = ui.button("Installieren", lambda: view.get(self))
        self.play = ui.button("Play Store", lambda: view.win.from_play(package, name), "primary")
        for b in (self.web, self.get, self.play):
            self.tools.addWidget(b)
        self.box.addLayout(self.tools)

    def picture(self):
        icon = self.have.icon if self.have else ""
        if icon != self.icon:
            if self.pic:
                self.pic.deleteLater()
            self.icon, self.pic = icon, ui.app_picture(core.App(self.package, self.name, icon=icon), 64)
            self.info.insertWidget(0, self.pic, 0, Qt.AlignVCenter)

    def fit(self, width):
        """Ein einzelner Knopf passt immer neben den Text."""
        below = width < NARROW and not (self.get.isHidden() and self.play.isHidden())
        self.box.setDirection(QBoxLayout.TopToBottom if below else QBoxLayout.LeftToRight)

    def show(self, cfg, busy):
        """Text und Knoepfe nach Einstellungen und Suchergebnis; ohne Netz."""
        have, found = self.have, self.found
        self.picture()
        google = bool(have) and cfg.origins.get(self.package) == "play"
        offered = not have and cfg.offered(self.package)
        newer = False
        if google:
            text = "Aus dem Google Play Store installiert, Updates kommen von dort"
        elif found is ...:
            text = "Suche die neueste Version …"
        elif found is None:
            text = "Keine Verbindung, neueste Version unbekannt"
        elif not found:
            text = ("Installiert, auf" if have else "Auf") + " keinem Portal gefunden"
        else:
            new = found[0].version
            newer = bool(have) and (not have.version or finder.is_newer(new, have.version))
            sites = ", ".join(dict.fromkeys(f.site for f in found
                                            if finder.version_key(f.version) == finder.version_key(new)))
            text = f"Neueste Version {new} ({sites})"
            if newer:
                text += f", installiert {have.version or 'unbekannt'}"
            elif have:
                text = f"Version {have.version} ist aktuell"
        if offered:
            text = f"Im Play Store erhältlich\n{text}"
        self.state.setText(text)
        self.play.setVisible(offered)
        self.play.setEnabled(not busy)
        self.web.setEnabled(not busy)
        self.get.setVisible(not google)
        self.get.setText("Aktualisieren" if have else "Vom Portal" if offered else "Installieren")
        self.get.setEnabled(not busy and found not in (..., None, []) and (newer or not have))
        self.fit(self.view.width())
        name = "" if offered else "primary"
        if self.get.objectName() != name:
            self.get.setObjectName(name)
            self.get.style().unpolish(self.get)
            self.get.style().polish(self.get)


class AutodartsCard(QWidget):
    """Autodarts laeuft direkt unter Linux, nicht in Android; deshalb eine eigene Karte."""
    step = Signal(str)
    ended = Signal(str)                    # "" = fertig, sonst Fehlertext
    looked = Signal(str, str)              # installierte und neueste Version

    def __init__(self, view):
        super().__init__()
        self.view, self.working, self.have, self.new = view, False, "", ""
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        frame = ui.card()
        box.addWidget(frame)
        row = QHBoxLayout(frame)
        row.setContentsMargins(16, 14, 16, 14)
        row.setSpacing(14)
        text = QVBoxLayout()
        text.setSpacing(4)
        self.state = ui.label("", "muted", wrap=True)
        text.addWidget(ui.label("Autodarts  –  automatische Wurferkennung mit Kameras", "heading", wrap=True))
        text.addWidget(self.state)
        row.addLayout(text, 1)
        self.setup = ui.button("Einrichten", lambda: view.win.go("einstellungen"))
        self.get = ui.button("Installieren", self.install, "primary")
        row.addWidget(self.setup)
        row.addWidget(self.get)
        self.step.connect(self.state.setText)
        self.ended.connect(self.on_ended)
        self.looked.connect(self.on_looked)
        self.show_state()

    def emit(self, signal, *args):
        try:
            signal.emit(*args)
        except RuntimeError:               # Fenster inzwischen geschlossen
            pass

    def look(self):
        threading.Thread(target=lambda: self.emit(self.looked, autodarts.version() if autodarts.installed() else "",
                                                  autodarts.newest()), daemon=True).start()

    def on_looked(self, have, new):
        self.have, self.new = have, new
        self.show_state()

    def show_state(self):
        have = autodarts.installed()
        newer = bool(have and self.have and self.new and finder.is_newer(self.new, self.have))
        if not self.working:
            self.state.setText(f"Installiert{', Version ' + self.have if self.have else ''}"
                               + (f". Neu: Version {self.new}" if newer else "") if have else
                               "Läuft direkt auf diesem Rechner. Du brauchst dafür Kameras am Board und ein "
                               "Autodarts-Konto.")
        self.setup.setVisible(have)
        self.get.setVisible(newer or not have)
        self.get.setText("Aktualisieren" if have else "Installieren")
        self.get.setEnabled(not (self.working or self.view.busy))

    def install(self):
        if not ui.ask(self.view.win, "Autodarts", "Autodarts jetzt installieren?" if not autodarts.installed() else
                      "Autodarts jetzt aktualisieren?",
                      "DartDeck lädt den offiziellen Installer von autodarts.sh und führt ihn aus. Autodarts läuft danach "
                      "im Hintergrund und startet mit, wenn du dich am Rechner anmeldest. Deine Einstellungen in "
                      "Autodarts bleiben erhalten.", "Aktualisieren" if autodarts.installed() else "Installieren"):
            return
        self.working = True
        self.show_state()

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
        self.show_state()
        self.look()
        self.view.win.look_autodarts()
        self.view.win.rebuild()
        if problem:
            ui.tell(self.view.win, "Autodarts", problem, True)
        elif ui.ask(self.view.win, "Autodarts", "Autodarts ist installiert.",
                    "Als Nächstes meldest du dein Board an und wählst die Kameras aus.", "Jetzt einrichten", "Später"):
            self.view.win.go("einstellungen")


class NeueApps(ui.View):
    title, icon = "Neue Apps", "plus"
    listed = Signal(object)                # [(Paketname, Name, Hersteller)]
    offers = Signal(object)                # finder.play_info je Paket
    result = Signal(str, object)
    finished = Signal()

    def __init__(self, win):
        super().__init__(win, "Neue Apps")
        self.rows, self.busy, self.searching, self.searched, self.started = {}, False, False, False, ""
        self.listed.connect(self.on_listed)
        self.offers.connect(self.on_offers)
        self.result.connect(self.on_result)
        self.finished.connect(self.on_finished)
        self.top.addWidget(ui.button("Eigene App laden", self.to_own))
        self.b_again = ui.button("Neu suchen", self.search)
        self.top.addWidget(self.b_again)
        self.box.setSpacing(14)
        self.box.addWidget(ui.label(
            "„Play Store“ installiert direkt von Google. Sonst kommt die App von APKPure, APKCombo, APKFab oder "
            "Aptoide. DartDeck prüft dabei, dass es die richtige App ist, aber nicht, ob das Portal sie verändert hat.",
            "muted", wrap=True))
        self.status = ui.label("", wrap=True)
        self.bar = QProgressBar(textVisible=False)
        self.status.hide()
        self.bar.hide()

        inner = QWidget()
        page = QVBoxLayout(inner)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(12)
        self.autodarts = AutodartsCard(self)
        page.addWidget(self.autodarts)
        self.parts = {}                    # installiert? -> (Ueberschrift, Layout)
        for have, text in ((False, "Noch nicht installiert"), (True, "Schon installiert")):
            head, part = ui.label(text, "heading"), QVBoxLayout()
            part.setSpacing(12)
            head.hide()
            page.addWidget(head)
            page.addLayout(part)
            self.parts[have] = head, part
        page.addSpacing(20)
        page.addWidget(self.own_app())
        page.addStretch()
        self.area = ui.scroll_area(inner)
        self.box.addWidget(self.area, 1)
        self.box.addWidget(self.status)    # unten, damit die Liste nicht rutscht, wenn die Suche fertig ist
        self.box.addWidget(self.bar)

    def own_app(self):
        self.own = ui.card()
        box = QVBoxLayout(self.own)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(12)
        box.addWidget(ui.label("Eigene App laden", "heading"))
        box.addWidget(ui.label("Mit einem direkten Link oder einer Datei auf diesem Rechner (APK, XAPK, APKS, APKM).",
                               "muted", wrap=True))
        self.link = QLineEdit(placeholderText="https://…/app.apk")
        self.link.textChanged.connect(self.lock)
        self.link.returnPressed.connect(self.load)
        self.b_clear = ui.button("Löschen", self.link.clear)
        self.b_paste = ui.button("Einfügen", self.paste)       # am Touchscreen gibt es keinen Rechtsklick
        self.b_file = ui.button("Datei wählen …", self.pick)
        self.b_load = ui.button("Laden und starten", self.load, "primary")
        for widgets in ((self.link, self.b_clear), (self.b_file, self.b_paste, self.b_load)):
            row = QHBoxLayout()
            row.setSpacing(12)
            for w in widgets:
                row.addWidget(w)
            box.addLayout(row)
        self.lock()
        return self.own

    # ------------------------------------------------------------ Hauptfenster
    def shown(self):
        self.autodarts.look()
        if not self.searched:
            self.search()

    def set_state(self, state):
        if state.busy != self.busy:
            self.busy = state.busy
            self.lock()
            self.autodarts.show_state()
            for row in self.rows.values():
                row.show(self.cfg, self.busy)

    def refresh(self):
        have = {a.package: a for a in self.cfg.apps if a.installed}
        moved = False
        for row in self.rows.values():
            new = have.get(row.package)
            moved |= bool(new) != bool(row.have)
            row.have = new
            row.show(self.cfg, self.busy)
        if moved:
            self.arrange()
        if self.started and any(a.source == self.started for a in self.cfg.apps):
            if self.link.text().strip() == self.started:
                self.link.clear()
            self.started = ""

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for row in self.rows.values():
            row.fit(self.width())

    def lock(self, _=None):
        text = bool(self.link.text().strip())
        self.b_again.setEnabled(not self.busy and not self.searching)
        self.b_clear.setEnabled(bool(self.link.text()))
        self.b_file.setEnabled(not self.busy)
        self.b_load.setEnabled(text and not self.busy)

    # ------------------------------------------------------------ Suche
    def search(self):
        if self.searching:
            return
        self.searching = self.searched = True
        self.lock()
        for row in self.rows.values():
            row.found = ...
            row.show(self.cfg, self.busy)
        self.bar.setRange(0, 0)            # laeuft hin und her, bis die Liste da ist
        self.bar.show()
        self.say("Suche Dart-Apps …")
        threading.Thread(target=self.find, daemon=True).start()

    def find(self):
        """Laeuft im Hintergrund."""
        def play():
            names = self.cfg.play_unknown(names_all)
            self.offers.emit(finder.play_infos(names))

        def portals():
            finder.side_by_side(one, names_all, 3)

        def one(package):
            found = None
            try:
                found = finder.search(package)
            finally:
                self.result.emit(package, found)
        try:
            apps = finder.dart_apps(self.cfg)
            names_all = [a[0] for a in apps]
            self.listed.emit(apps)
            finder.side_by_side(lambda job: job(), (play, portals), 2)
            self.finished.emit()
        except RuntimeError:               # Fenster inzwischen geschlossen
            pass

    def say(self, text, color=ui.MUTED):
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {color};")
        self.status.setVisible(bool(text))

    def on_listed(self, apps):
        for package in self.rows.keys() - {a[0] for a in apps}:
            self.rows.pop(package).card.deleteLater()
        old, self.rows = self.rows, {}
        for package, name, maker in apps:
            self.rows[package] = row = old.get(package) or Row(self, package, name, maker)
        self.refresh()
        self.arrange()
        self.count()

    def arrange(self):
        """Was fehlt, steht oben. Die Karten selbst bleiben, damit die Liste nicht springt."""
        for have, (head, part) in self.parts.items():
            rows = [r for r in self.rows.values() if bool(r.have) == have]
            head.setVisible(bool(rows))
            for r in rows:
                for _, other in self.parts.values():
                    other.removeWidget(r.card)
                part.addWidget(r.card)

    def on_offers(self, infos):
        self.cfg.set_play(infos)
        for row in self.rows.values():
            row.show(self.cfg, self.busy)

    def on_result(self, package, found):
        if row := self.rows.get(package):
            row.found = found
            row.show(self.cfg, self.busy)
            self.count()

    def count(self):
        done = sum(r.found is not ... for r in self.rows.values())
        self.bar.setRange(0, len(self.rows))
        self.bar.setValue(done)
        self.say(f"Suche die neuesten Versionen … {done} von {len(self.rows)} Apps fertig")

    def on_finished(self):
        self.searching = False
        self.bar.hide()
        offline = any(r.found is None for r in self.rows.values())
        self.say("Keine Verbindung ins Internet. Prüfe das Netzwerk und tippe dann auf „Neu suchen“." if offline else "",
                 ui.AMBER)
        self.lock()

    # ------------------------------------------------------------ Knoepfe
    def browse(self, row):
        page = next((f.page for f in row.found or [] if f.page), "") if row.found is not ... else ""
        QDesktopServices.openUrl(QUrl(page or finder.PLAY + row.package))

    def get(self, row):
        self.win.run(source=finder.candidates(row.found), expect=row.package)

    def to_own(self):
        bar = self.area.verticalScrollBar()
        bar.setValue(bar.maximum())
        # erst nach dem Blaettern, damit die Bildschirmtastatur die richtige Stelle des Feldes erfaehrt
        QTimer.singleShot(200, self.link, self.link.setFocus)

    def paste(self):
        if text := QGuiApplication.clipboard().text().strip():
            self.link.setText(text.splitlines()[0])

    def load(self):
        if self.b_load.isEnabled():
            self.started = self.link.text().strip()
            self.win.run(source=self.started)

    def pick(self):
        name, _ = QFileDialog.getOpenFileName(self, "App-Datei wählen", "",
                                              "Android-Apps (*.apk *.xapk *.apks *.apkm)")
        if name:
            self.win.run(source=name)
