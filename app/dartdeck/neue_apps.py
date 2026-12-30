"""Ansicht „Apps verwalten“, Reiter „Neue Apps“: Dart-Apps aus dem Play Store oder von den Portalen holen, eigene Apps laden."""
import threading

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLineEdit, QProgressBar, QVBoxLayout, QWidget

from . import core, finder, ui
from .sprache import tr
from .verwalten import tabs

class Row:
    """Karte einer App. found: ... = noch keine Antwort, None = kein Netz, sonst [Found]."""

    def __init__(self, view, package, name, maker):
        self.view, self.package, self.name, self.found, self.have = view, package, name, ..., None
        self.icon, self.pic = None, None
        self.state = ui.label("", "muted", wrap=True)
        self.card, box, self.info = ui.app_card(None, ui.label(name, "heading", wrap=True),
                                                [ui.label(maker, "muted", wrap=True)] * bool(maker) + [self.state])
        tools = QHBoxLayout()
        tools.setSpacing(12)
        self.web = ui.button(tr("Im Browser"), lambda: view.browse(self), "quiet")
        self.get = ui.button(tr("Installieren"), lambda: view.get(self))
        self.play = ui.button("Play Store", lambda: view.win.from_play(package, name), "primary")
        for b in (self.web, self.get, self.play):
            tools.addWidget(b, 1)
        box.addLayout(tools)

    def picture(self):
        icon = self.have.icon if self.have else ""
        if icon != self.icon:
            if self.pic:
                self.pic.deleteLater()
            self.icon, self.pic = icon, ui.app_picture(core.App(self.package, self.name, icon=icon), 88)
            self.info.insertWidget(0, self.pic, 0, Qt.AlignTop)

    def show(self, cfg, busy):
        """Text und Knoepfe nach Einstellungen und Suchergebnis; ohne Netz."""
        have, found = self.have, self.found
        self.picture()
        google = bool(have) and cfg.origins.get(self.package) == "play"
        offered = not have and cfg.offered(self.package)
        newer = False
        if google:
            text = tr("Aus dem Play Store installiert, Updates kommen von dort")
        elif found is ...:
            text = tr("Suche die neueste Version …")
        elif found is None:
            text = tr("Keine Verbindung, neueste Version unbekannt")
        elif not found:
            text = tr("Installiert, auf keinem Portal gefunden") if have else tr("Auf keinem Portal gefunden")
        else:
            new = found[0].version
            newer = bool(have) and (not have.version or finder.is_newer(new, have.version))
            sites = ", ".join(dict.fromkeys(f.site for f in found
                                            if finder.version_key(f.version) == finder.version_key(new)))
            text = tr("Neueste Version {new} ({sites})", new=new, sites=sites)
            if newer:
                text += ", " + tr("installiert {version}", version=have.version or tr("unbekannt"))
            elif have:
                text = tr("Version {version} ist aktuell", version=have.version)
        if offered:
            text = tr("Im Play Store erhältlich\n{text}", text=text)
        self.state.setText(text)
        self.play.setVisible(offered)
        self.play.setEnabled(not busy)
        self.web.setEnabled(not busy)
        self.get.setVisible(not google)
        self.get.setText(tr("Aktualisieren") if have else tr("Vom Portal") if offered else tr("Installieren"))
        self.get.setEnabled(not busy and found not in (..., None, []) and (newer or not have))
        name = "" if offered else "primary"
        if self.get.objectName() != name:
            self.get.setObjectName(name)
            self.get.style().unpolish(self.get)
            self.get.style().polish(self.get)


class NeueApps(ui.View):
    listed = Signal(object)                # [(Paketname, Name, Hersteller)]
    offers = Signal(object)                # finder.play_info je Paket
    result = Signal(str, object)
    finished = Signal()

    def __init__(self, win):
        super().__init__(win, tr("Apps verwalten"))
        self.rows, self.busy, self.searching, self.searched, self.started = {}, False, False, False, ""
        self.listed.connect(self.on_listed)
        self.offers.connect(self.on_offers)
        self.result.connect(self.on_result)
        self.finished.connect(self.on_finished)
        self.top.addWidget(ui.button(tr("Eigene App laden"), self.to_own))
        self.b_again = ui.button(tr("Neu suchen"), self.search)
        self.top.addWidget(self.b_again)
        tabs(self, "neu")
        self.box.addWidget(ui.label(
            tr("„Play Store“ installiert direkt von Google. Sonst kommt die App von APKPure, APKCombo, APKFab oder "
            "Aptoide. DartDeck prüft dabei, dass es die richtige App ist, aber nicht, ob das Portal sie verändert hat."),
            "muted", wrap=True))
        self.status = ui.label("", wrap=True)
        self.bar = QProgressBar(textVisible=False)
        self.status.hide()
        self.bar.hide()

        inner = QWidget()
        page = QVBoxLayout(inner)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(12)
        self.parts = {}                    # installiert? -> (Ueberschrift, Karten)
        for have, text in ((False, tr("Noch nicht installiert")), (True, tr("Schon installiert"))):
            head, part = ui.label(text, "heading"), ui.Cards()
            head.hide()
            page.addWidget(head)
            page.addWidget(part)
            self.parts[have] = head, part
        page.addSpacing(20)
        page.addWidget(self.own_app())
        self.own.setMaximumWidth(900)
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
        box.addWidget(ui.label(tr("Eigene App laden"), "heading"))
        box.addWidget(ui.label(tr("Mit einem direkten Link oder einer Datei auf diesem Rechner (APK, XAPK, APKS, APKM)."),
                               "muted", wrap=True))
        self.link = QLineEdit(placeholderText="https://…/app.apk")
        self.link.textChanged.connect(self.lock)
        self.link.returnPressed.connect(self.load)
        self.b_clear = ui.button(tr("Löschen"), self.link.clear)
        self.b_paste = ui.button(tr("Einfügen"), self.paste)       # am Touchscreen gibt es keinen Rechtsklick
        self.b_file = ui.button(tr("Datei wählen …"), self.pick)
        self.b_load = ui.button(tr("Laden und starten"), self.load, "primary")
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
        if not self.searched:
            self.search()

    def set_state(self, state):
        if state.busy != self.busy:
            self.busy = state.busy
            self.lock()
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
        self.say(tr("Suche Dart-Apps …"))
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
            self.rows[package] = old.get(package) or Row(self, package, name, maker)
        self.refresh()
        self.arrange()
        self.count()

    def arrange(self):
        """Was fehlt, steht oben. Die Karten selbst bleiben, damit die Liste nicht springt."""
        for have, (head, part) in self.parts.items():
            rows = [r for r in self.rows.values() if bool(r.have) == have]
            head.setVisible(bool(rows))
            part.setVisible(bool(rows))
            part.show_cards([r.card for r in rows])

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
        self.say(tr("Suche die neuesten Versionen … {done} von {count} Apps fertig", done=done, count=len(self.rows)))

    def on_finished(self):
        self.searching = False
        self.bar.hide()
        offline = any(r.found is None for r in self.rows.values())
        self.say(tr("Keine Verbindung ins Internet. Prüfe das Netzwerk und tippe dann auf „Neu suchen“.") if offline else "",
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
        name, _ = QFileDialog.getOpenFileName(self, tr("App-Datei wählen"), "",
                                              tr("Android-Apps") + " (*.apk *.xapk *.apks *.apkm)")
        if name:
            self.win.run(source=name)
