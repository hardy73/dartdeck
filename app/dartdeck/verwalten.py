"""Ansicht „Apps verwalten“: installierte Apps, dann alles, was es noch gibt, zuletzt eigene Apps. Android- und Browser-Apps."""
import threading
import time
import urllib.parse

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QBoxLayout, QButtonGroup, QFileDialog, QHBoxLayout, QLineEdit, QProgressBar, QPushButton, QVBoxLayout,
                               QDialog, QWidget)

from . import autodarts, core, finder, graneye, ui, waydroid, webapps, webcam
from .sprache import tr

GRANDARTS = graneye.APP
FORMATS = {"landscape": tr("Quer"), "portrait": tr("Hoch")}
KINDS = {"android": tr("Android-App"), "web": tr("Browser-App")}
JOINED = """
QPushButton { border: 2px solid #263140; border-radius: 0; padding: 0 10px; min-height: 48px; }
QPushButton:checked, QPushButton:focus { border-color: #4cc38a; }
QPushButton:disabled { border-color: #1f2731; }
QPushButton#first { border-top-left-radius: 12px; border-bottom-left-radius: 12px; }
QPushButton#last { border-top-right-radius: 12px; border-bottom-right-radius: 12px; }
QPushButton:checked:disabled { background: #24382f; color: #8fa399; border-color: #3a5a4b; }
"""


class CamBox(ui.Dialog):
    """Neue Kameras: Welche darf Android haben, und beim ersten Mal, welche Apps?"""

    def __init__(self, win, cams, apps):
        """cams [(webcam.Cam, sieht aus wie eine Board-Kamera?)], apps [(Paketname, Name)] oder [] = schon gewaehlt"""
        super().__init__(win)
        self.setWindowTitle(tr("Webcam"))
        width, height = ui.room(self)
        self.setFixedWidth(min(660, width))
        box = QVBoxLayout(self)
        box.setContentsMargins(32, 28, 32, 24)
        box.setSpacing(18)
        one = len(cams) == 1
        self.cams = [c for c, _ in cams]
        head = tr("{name} ist angeschlossen", name=cams[0][0].name) if one else tr("Neue Kameras sind angeschlossen")
        if one:
            text = tr("Welche Apps dürfen sie benutzen?") if apps else tr("Dürfen die Apps mit eingeschalteter Webcam sie benutzen?")
            if cams[0][1]:
                text = tr("Gleiche Bauart wie deine Autodarts-Kameras. Gehört sie ans Board, wähle „Nein“.") + "\n" + text
        else:
            text = tr("Welche dürfen Android-Apps als Webcam benutzen? Kameras für dein Board lässt du aus.")
        text += "\n" + tr("Eine App sieht die Webcam nur, solange sie läuft. Unter „Apps verwalten“ änderst du das jederzeit.")
        for lab in (ui.label(head, "heading", wrap=True), ui.label(text, "muted", wrap=True)):
            box.addWidget(lab)
            lab.ensurePolished()
            lab.setMinimumHeight(lab.heightForWidth(self.width() - 64))
        inner = QWidget()
        self.rows = QVBoxLayout(inner)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(4)
        self.of_cams, self.of_apps = [], {}
        if not one:
            for cam, board in cams:
                self.of_cams.append(self.add(cam.name, not board, tr("Gleiche Bauart wie am Board") if board else ""))
            if apps:
                self.rows.addSpacing(8)
                self.rows.addWidget(ui.label(tr("Für diese Apps:"), "muted"))
        for package, title in apps:
            self.of_apps[package] = self.add(title, True)
        lines = len(self.of_cams) + len(apps)
        if lines:
            area = ui.scroll_area(inner)
            inner.ensurePolished()
            area.setFixedHeight(max(100, min(inner.sizeHint().height() + 4, height - 360)))
            box.addWidget(area)
        last = QHBoxLayout()
        last.setSpacing(16)
        last.addStretch()
        last.addWidget(ui.button(tr("Nein"), self.reject))
        self.b_ok = ui.button(tr("Freigeben"), self.accept, "primary")
        last.addWidget(self.b_ok)
        box.addLayout(last)
        self.count()

    def add(self, title, on, note=""):
        row, words, t = QHBoxLayout(), QVBoxLayout(), ui.Toggle(title, lambda _: self.count())
        words.setSpacing(0)
        words.addWidget(ui.label(title, wrap=True))
        if note:
            words.addWidget(ui.label(note, "small"))
        t.setChecked(on)
        row.addLayout(words, 1)
        row.addWidget(t)
        self.rows.addLayout(row)
        return t

    def count(self):
        self.b_ok.setEnabled((not self.of_cams or any(t.isChecked() for t in self.of_cams))
                             and (not self.of_apps or bool(self.apps())))

    def apps(self):
        return [p for p, t in self.of_apps.items() if t.isChecked()]

    def answers(self, yes):
        return [(c, yes and (not self.of_cams or self.of_cams[i].isChecked())) for i, c in enumerate(self.cams)]


class CamList(ui.Dialog):
    """Alle angesteckten Kameras, jede laesst sich freigeben oder sperren."""

    def __init__(self, win):
        super().__init__(win)
        self.cfg, self.seen = win.cfg, None
        self.setWindowTitle(tr("Webcams"))
        width, self.most = ui.room(self)
        self.setFixedWidth(min(720, width))
        box = QVBoxLayout(self)
        box.setContentsMargins(32, 28, 32, 24)
        box.setSpacing(18)
        text = ui.label(tr("Freigegebene Webcams bekommen alle Apps, bei denen der Webcam-Schalter an ist. Kameras von "
                           "Autodarts bleiben immer gesperrt."), "muted", wrap=True)
        box.addWidget(text)
        text.ensurePolished()
        text.setMinimumHeight(text.heightForWidth(self.width() - 64))
        self.area = ui.scroll_area(QWidget())
        box.addWidget(self.area)
        box.addWidget(ui.button(tr("Schließen"), self.accept, "primary"), 0, Qt.AlignRight)
        self.fill()
        self.timer = QTimer(self, interval=1500)
        self.timer.timeout.connect(self.fill)
        self.timer.start()

    def fill(self):
        now = webcam.look(self.cfg)
        if now == self.seen:
            return
        self.seen = now
        inner = QWidget()
        rows = QVBoxLayout(inner)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(8)
        for cam, state in now:
            text = {webcam.BOARD: tr("Von Autodarts benutzt"), True: tr("Für Android-Apps freigegeben"),
                    False: tr("Gesperrt")}.get(state, tr("Noch nicht freigegeben"))
            if state is not webcam.BOARD and webcam.like_board(self.cfg, cam):
                text += " · " + tr("Gleiche Bauart wie am Board")
            row = ui.SwitchRow(cam.name, text, lambda on, c=cam: self.switch(c, on))
            row.set(state is True, state is not webcam.BOARD)
            rows.addWidget(row)
        if not now:
            rows.addWidget(ui.label(tr("Es ist keine Webcam angeschlossen."), wrap=True))
        rows.addStretch()
        self.area.setWidget(inner)
        inner.ensurePolished()
        self.area.setFixedHeight(max(90, min(inner.sizeHint().height() + 4, self.most - 220)))
        QTimer.singleShot(0, self, self.adjustSize)

    def switch(self, cam, on):
        webcam.decide(self.cfg, [(cam, on)])
        QTimer.singleShot(0, self, self.fill)  # erst wenn der Schalter fertig ist: fill ersetzt ihn


class Row:
    """Karte einer App. have = installiert, app = Eintrag in den Einstellungen oder ein Platzhalter."""

    def __init__(self, view, app, kind, have, maker=""):
        self.view, self.app, self.kind, self.have, self.maker = view, app, kind, have, maker
        cfg, win = view.cfg, view.win
        self.special = app is win.autodarts
        self.known = cfg.label(app) if kind == "android" else app.name
        # Umbruch auch nach Punkten: fehlt der Name, steht dort der lange Paketname
        name = ui.label(self.known.replace(".", ".\u200b"), "heading", wrap=True)
        self.state = ui.label("", "muted", wrap=True)
        self.card, box, head = ui.app_card(ui.app_picture(app, 88), name, [ui.label(KINDS[kind], "muted"), self.state])
        if have and kind == "android":
            box.addWidget(ui.label(tr("Bildformat"), "muted"))
            box.addWidget(self.formats())
        self.play = ui.button("Play Store", lambda: win.from_play(app.package, self.known), "primary")
        self.get = ui.button(tr("Installieren"), lambda: view.get(self))
        self.switch = ui.button(tr("Zum Play Store"), lambda: win.switch(app))
        self.setup = ui.button(tr("Einrichten") if have else tr("Installieren"), lambda: win.go("autodarts"),
                               "" if have else "primary")
        self.remove = ui.button(tr("Entfernen"), lambda: win.remove(app), "remove")
        info = ui.button(tr("Info"), lambda: view.info(self), "quiet")
        corner = QVBoxLayout()
        corner.setSpacing(0)
        if have:
            self.shown = ui.Toggle(tr("{name} unter „Spielen“ zeigen", name=self.known), lambda _: self.toggle())
            self.shown_text = ui.label("", "small")
            corner.addWidget(self.shown, 0, Qt.AlignRight)
            corner.addWidget(self.shown_text, 0, Qt.AlignRight)
            for b in (self.get, self.switch):      # je eine Zeile: nur da, wenn es etwas zu tun gibt
                box.addWidget(b)
        self.eye = None
        if app.package == GRANDARTS and (have or graneye.enabled()):       # ohne die App nur noch zum Ausschalten
            self.eye = ui.Toggle(tr("GranEye über USB"), view.set_eye)
            self.eye_text = ui.label("", "small")
            corner.addWidget(self.eye, 0, Qt.AlignRight)
            corner.addWidget(self.eye_text, 0, Qt.AlignRight)
        self.cam = None
        if have and kind == "android":
            self.cam = ui.Toggle(tr("Webcam für {name}", name=self.known), lambda on: view.set_cam(app.package, on))
            self.cam_text = ui.label("", "small")
            corner.addWidget(self.cam, 0, Qt.AlignRight)
            corner.addWidget(self.cam_text, 0, Qt.AlignRight)
        corner.addStretch()
        head.addLayout(corner)
        last = QHBoxLayout()
        last.setSpacing(12)
        box.addLayout(last)
        last.addWidget(info, 1)
        for b in (self.setup,) if have else (self.play, self.get, self.setup):
            last.addWidget(b, 1)
        last.addWidget(self.remove, 1)
        for b in (self.play, self.get, self.switch, self.setup, self.remove):
            b.hide()

    def same(self, app, have):
        """Passt die Karte noch? Nach einer Neuinstallation steht ein neues Objekt in der Liste."""
        name = self.view.cfg.label(app) if self.kind == "android" else app.name
        return self.key(app) == self.old and self.have == have and name == self.known

    def key(self, app):
        return id(app) if self.have else 0, app.icon, app.detected

    # ------------------------------------------------------------ Zustand
    def newer(self):
        """Neue Fassung auf einem Portal; Apps aus dem Play Store aktualisiert Google."""
        found = self.view.found.get(self.app.package, ...)
        if self.kind != "android" or not self.have or found in (..., None, []) \
                or self.view.cfg.origins.get(self.app.package) == "play":
            return ""
        new = found[0].version
        return new if not self.app.version or finder.is_newer(new, self.app.version) else ""

    def search_text(self):
        """Was die Suche auf den Portalen ergeben hat."""
        found = self.view.found.get(self.app.package, ...)
        if found is ...:
            return tr("Suche die neueste Version …") if self.view.searching else tr("Neueste Version unbekannt")
        if found is None:
            return tr("Keine Verbindung, neueste Version unbekannt")
        if not found:
            return tr("Auf keinem Portal gefunden")
        new = found[0].version
        sites = ", ".join(dict.fromkeys(f.site for f in found if finder.version_key(f.version) == finder.version_key(new)))
        return tr("Neueste Version {new} ({sites})", new=new, sites=sites)

    def show(self):
        """Text und Knoepfe nach Einstellungen und Suchergebnis; ohne Netz."""
        cfg, app, view = self.cfg, self.app, self.view
        if self.have:
            on = app.package not in cfg.hidden
            self.shown.setChecked(on)
            self.shown_text.setText(tr("Sichtbar") if on else tr("Ausgeblendet"))
        if self.cam:
            on = app.package in cfg.cam_apps
            self.cam.setChecked(on)
            self.cam.setEnabled(bool(view.cams))       # behaelt abgesteckt seine Stellung
            self.cam_text.setText(tr("Webcam an") if on else tr("Webcam aus"))
        eye = ""
        if self.eye:
            on = graneye.enabled()
            self.eye.setChecked(on)
            self.eye.setEnabled(view.eye_there and not view.eye_busy)      # behaelt abgesteckt seine Stellung
            self.eye_text.setText(tr("GranEye an") if on else tr("GranEye aus"))
            if view.eye_busy:
                eye = "\n" + tr("Android wird umgestellt. Das kann eine Minute dauern …")
            elif not view.eye_there:
                eye = "\n" + tr("GranEye ist nicht angeschlossen")
        if self.special:
            self.state.setText(tr("Wurferkennung und Spielseite") if self.have else tr("Noch nicht installiert"))
            self.setup.show()
            return
        # was fehlt und trotzdem angeboten wird, laesst sich nicht aus der Liste nehmen
        self.remove.setVisible(self.have or app in cfg.apps and app.package not in {a[0] for a in view.offered})
        if self.kind == "web":
            game = webapps.known(app.package)
            self.state.setText(tr("Bekommt Würfe von DartBridge") if game else urllib.parse.urlsplit(app.url).hostname or "")
            self.get.setVisible(not self.have)
            self.style(self.get, "primary")
            return
        found = view.found.get(app.package, ...)
        if self.have:
            new = self.newer()
            text = " · ".join(x for x in (app.version, cfg.origin(app)) if x)
            self.state.setText(text + ("\n" + tr("Neue Version {new} verfügbar", new=new) if new else "") + eye)
            self.get.setText(tr("Aktualisieren"))
            self.style(self.get, "primary")
            self.get.setVisible(bool(new))
            self.switch.setVisible(cfg.can_switch(app))
            return
        offered = cfg.offered(app.package)
        self.state.setText(tr("Im Play Store erhältlich") if offered else self.search_text())
        self.state.setText(self.state.text() + eye)
        self.play.setVisible(offered)
        self.get.setVisible(not offered or found not in (..., None, []))
        self.get.setText(tr("Vom Portal") if offered else tr("Installieren"))
        self.get.setEnabled(found not in (..., None, []))
        self.style(self.get, "" if offered else "primary")

    @property
    def cfg(self):
        return self.view.cfg

    @staticmethod
    def style(b, name):
        if b.objectName() != name:
            b.setObjectName(name)
            b.style().unpolish(b)
            b.style().polish(b)

    def toggle(self):
        self.cfg.show(self.app.package, self.app.package in self.cfg.hidden)
        self.show()
        self.view.win.views["spielen"].refresh()

    # ------------------------------------------------------------ Bildformat
    def formats(self):
        """Drei zusammenhaengende Knoepfe, genau einer ist gedrueckt."""
        app, w = self.app, QWidget()
        w.setStyleSheet(JOINED)
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        group = QButtonGroup(w)
        auto = f"Auto ({FORMATS.get(app.detected, FORMATS['landscape'])})"
        for value, text, name in (("auto", auto, "first"), ("landscape", FORMATS["landscape"], ""),
                                  ("portrait", FORMATS["portrait"], "last")):
            b = QPushButton(text)
            b.setObjectName(name)
            b.setAccessibleName(tr("Bildformat {text}", text=text))
            b.setAutoDefault(False)
            b.setCheckable(True)
            b.setChecked(value == app.orientation)
            b.clicked.connect(lambda _=False, v=value: self.set_format(v))
            group.addButton(b)
            row.addWidget(b, 1)
        return w

    def set_format(self, value):
        if self.app.orientation != value:
            self.app.orientation = value
            self.cfg.save()


class Verwalten(ui.View):
    title, icon = tr("Apps verwalten"), "apps"
    listed = Signal(object)                # [(Paketname, Name, Hersteller)]
    offers = Signal(object)                # finder.play_info je Paket
    result = Signal(str, object)
    finished = Signal()
    eye_end = Signal()                     # GranEye: laufendes Spiel jetzt beenden
    eye_set = Signal(str)                  # GranEye: "" oder Fehlertext
    icons = Signal()                       # Symbole der bekannten Browser-Apps sind da
    page = Signal(object, str)             # eigene Seite: core.App | None, Fehlertext

    def __init__(self, win):
        super().__init__(win, tr("Apps verwalten"))
        self.rows, self.found = {}, {}     # je Paket: Karte; ... = noch keine Antwort, None = kein Netz, sonst [Found]
        self.offered = list(finder.BUILTIN)
        self.eye_busy = False              # Android wird gerade fuer GranEye umgestellt
        self.eye_there, self.eye_gone = bool(graneye.find()), 0        # angesteckt? sonst: seit wie vielen Blicken weg
        self.cams, self.unknown = webcam.find(self.cfg), []        # freigegebene und unbekannte Kameras
        self.eye_set.connect(self.on_eye_set)
        self.eye_end.connect(win.on_close)
        self.busy = self.searching = self.searched = self.adding = False
        self.started = ""
        self.listed.connect(self.on_listed)
        self.offers.connect(self.on_offers)
        self.result.connect(self.on_result)
        self.finished.connect(self.on_finished)
        self.icons.connect(self.refresh)
        self.page.connect(self.on_page)
        self.b_own = ui.button(tr("Eigene App laden"), self.to_own)
        self.add_top(self.b_own)
        self.b_cams = ui.button(tr("Webcams"), self.list_cams)
        self.add_top(self.b_cams)
        self.b_again = ui.button(tr("Neu suchen"), self.search)
        self.add_top(self.b_again)
        self.hint = ui.label(tr("Erst die laufende App schließen, dann kannst du hier etwas ändern."), "muted", wrap=True)
        self.hint.hide()
        self.box.addWidget(self.hint)
        self.status = ui.label("", wrap=True)
        self.bar = QProgressBar(textVisible=False)
        self.status.hide()
        self.bar.hide()

        self.inner = QWidget()
        page = QVBoxLayout(self.inner)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(12)
        self.parts = {}                    # installiert? -> (Ueberschrift, Karten, weitere Teile)
        self.store = ui.button(tr("Play Store einrichten"), lambda: self.win.waydroid())
        notes = ui.label(
            tr("„Play Store“ installiert direkt von Google. Sonst kommt die App von APKPure, APKCombo, APKFab oder "
            "Aptoide. DartDeck prüft dabei, dass es die richtige App ist, aber nicht, ob das Portal sie verändert hat."),
            "muted", wrap=True)
        for have, text, more in ((True, tr("Installiert"), ()), (False, tr("Nicht installiert"), (notes, self.store))):
            head, part = ui.label(text, "heading"), ui.Cards()
            page.addWidget(head)
            for w in more:
                page.addWidget(w, 0, Qt.AlignLeft if w is self.store else Qt.Alignment())
            page.addWidget(part)
            page.addSpacing(16)
            self.parts[have] = head, part, more
        page.addWidget(self.own_app())
        self.own.setMaximumWidth(900)
        page.addStretch(1)                 # sonst wachsen in hohen Fenstern die Karten mit
        self.area = ui.scroll_area(self.inner)
        self.box.addWidget(self.area, 1)
        self.box.addWidget(self.status)    # unten, damit die Liste nicht rutscht, wenn die Suche fertig ist
        self.box.addWidget(self.bar)

    def own_app(self):
        self.own = ui.card()
        box = QVBoxLayout(self.own)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(12)
        box.addWidget(ui.label(tr("Eigene App laden"), "heading"))
        box.addWidget(ui.label(tr("Android-App: direkter Link oder Datei auf diesem Rechner (APK, XAPK, APKS, APKM).\n"
                                  "Browser-App: Adresse einer Webseite. Sie bekommt eine Kachel unter „Spielen“."),
                               "muted", wrap=True))
        self.link = QLineEdit(placeholderText="https://…")
        self.link.textChanged.connect(self.lock)
        self.b_clear = ui.button(tr("Löschen"), self.link.clear)
        self.b_paste = ui.button(tr("Einfügen"), self.paste)       # am Touchscreen gibt es keinen Rechtsklick
        self.b_file = ui.button(tr("Datei wählen …"), self.pick)
        self.b_web = ui.button(tr("Als Browser-App"), self.add_page, "primary")
        self.b_load = ui.button(tr("Android-App laden"), self.load, "primary")
        for widgets in ((self.link, self.b_clear, self.b_paste), (self.b_file, self.b_web, self.b_load)):
            row = self.own_row = QBoxLayout(QBoxLayout.LeftToRight)       # die untere, siehe resizeEvent
            row.setSpacing(12)
            for w in widgets:
                row.addWidget(w)
            box.addLayout(row)
        self.lock()
        return self.own

    # ------------------------------------------------------------ Hauptfenster
    def resizeEvent(self, e):
        super().resizeEvent(e)
        tight = self.width() < 700
        self.b_own.setHidden(self.width() < 900)        # sonst fehlt der Platz fuer die Ueberschrift
        self.own_row.setDirection(QBoxLayout.TopToBottom if tight else QBoxLayout.LeftToRight)

    def shown(self):
        self.show_eye()
        if not self.searched:
            self.search()

    def to_new(self):
        """Von „Spielen“ aus: gleich zu den Apps, die noch fehlen."""
        QTimer.singleShot(50, self, lambda: self.area.verticalScrollBar().setValue(self.parts[False][0].y()))

    def set_state(self, state):
        self.look_eye()
        self.look_cam()
        if state.busy == self.busy:
            return
        self.busy = state.busy
        self.hint.setVisible(self.busy)
        self.lock()

    def wanted(self):
        """[(App, Art, installiert, Hersteller)] in der Reihenfolge der Anzeige."""
        cfg = self.cfg
        makers = {p: maker for p, _, maker in self.offered}
        out = [] if cfg.autodarts_off else [(self.win.autodarts, "web", autodarts.installed(), "Autodarts")]
        out += [(a, "android", a.installed, makers.get(a.package, "")) for a in cfg.apps]
        out += [(a, "web", True, "") for a in cfg.web]
        there = {a.package for a in cfg.apps + cfg.web}
        out += [(self.blank(p, name), "android", False, maker) for p, name, maker in self.offered if p not in there]
        out += [(self.blank(k.package, k.name, k.url), "web", False, "") for k in webapps.KNOWN if k.package not in there]
        return out

    def blank(self, package, name, url=""):
        icon = core.DATA / "icons" / f"{package}.png"
        return core.App(package, name, installed=False, url=url, icon=str(icon) if url and icon.exists() else "")

    def refresh(self):
        old, self.rows = self.rows, {}
        for app, kind, have, maker in self.wanted():
            row = old.get(app.package)
            if not (row and row.same(app, have)):
                row = Row(self, app, kind, have, maker)
                row.old = row.key(app)
            row.maker = maker or row.maker
            self.rows[app.package] = row
            row.show()
        if list(old.values()) != list(self.rows.values()):
            bar = self.area.verticalScrollBar()
            pos = bar.value()
            for have, (head, part, more) in self.parts.items():
                rows = [r for r in self.rows.values() if r.have == have]
                part.show_cards([r.card for r in rows])
                for w in (head, part, *more):
                    w.setVisible(bool(rows))
            for row in old.values():
                if self.rows.get(row.app.package) is not row:
                    row.card.hide()
                    row.card.deleteLater()
            QTimer.singleShot(0, self, lambda: bar.setValue(pos))      # erst dann steht die neue Hoehe fest
        self.store.setVisible(not self.cfg.play_ready() and any(r.kind == "android" and not r.have for r in self.rows.values()))
        self.lock()
        if self.started and any(a.source == self.started for a in self.cfg.apps):
            if self.link.text().strip() == self.started:
                self.link.clear()
            self.started = ""

    def lock(self, _=None):
        text = self.link.text().strip()
        for row in self.rows.values():
            row.card.setEnabled(not self.busy)
        self.store.setEnabled(not self.busy)
        self.b_again.setEnabled(not self.busy and not self.searching)
        self.b_clear.setEnabled(bool(text))
        self.b_file.setEnabled(not self.busy)
        self.b_load.setEnabled(bool(text) and not self.busy)
        self.b_web.setEnabled(bool(webapps.address(text)) and not self.busy and not self.adding)

    # ------------------------------------------------------------ GranEye
    def show_eye(self):
        if row := self.rows.get(GRANDARTS):
            row.show()

    def look_eye(self):
        """Alle paar Sekunden: GranEye an- oder abgesteckt? Ist es neu da und der Schalter aus, einmal nachfragen."""
        there = bool(graneye.find())
        self.eye_gone = 0 if there else self.eye_gone + 1
        if self.eye_gone == 2 and self.cfg.eye_asked:      # nicht schon, wenn es sich nur kurz neu anmeldet
            self.cfg.eye_asked = False
            self.cfg.save()
        if there != self.eye_there:
            self.eye_there = there
            self.show_eye()
        if self.may_ask():
            QTimer.singleShot(0, self, self.offer_eye)

    def may_ask(self):
        row = self.rows.get(GRANDARTS)
        return bool(self.eye_there and not self.cfg.eye_asked and row and row.have and not graneye.enabled()
                    and self.win.can_ask())

    def offer_eye(self):
        if self.may_ask():
            self.set_eye(True, tr("GranEye ist angeschlossen. An GranDarts weitergeben?"))

    def set_eye(self, on, question=tr("GranEye an Android weitergeben?")):
        """Gilt erst nach einem Neustart von Android; das faehrt mit der naechsten App von selbst wieder hoch."""
        if not self.cfg.eye_asked:         # auch wer selbst ausschaltet, will nicht gleich gefragt werden
            self.cfg.eye_asked = True
            self.cfg.save()
        game = self.win.session            # gibt es nur bei der Frage von selbst, sonst ist die Karte gesperrt
        if on and not self.win.over_game(lambda: ui.ask(self.win, tr("GranEye über USB"), question, tr(
                "Das laufende Spiel und Android werden dafür beendet. Öffne danach GranDarts.") if game else tr(
                "Android wird dafür beendet und startet mit der nächsten App neu."), tr("Einschalten"), tr("Nein"))):
            return self.show_eye()
        self.eye_busy = True
        self.show_eye()

        def run():
            problem, helper = "", waydroid.Helper("sys_helper.py")
            try:
                if self.win.android.foreign():
                    raise core.AppError(tr("Waydroid läuft gerade außerhalb von DartDeck. Bitte beende es zuerst."))
                helper.open()              # erst das Passwort, dann Android beenden
                if game:
                    self.eye_end.emit()
                    end = time.monotonic() + 45
                    while self.win.session is game and time.monotonic() < end:
                        time.sleep(.2)
                self.win.android.stop()
                helper.ask("graneye", on)
            except (core.AppError, OSError) as e:
                problem = str(e)
            finally:
                helper.close()
            self.eye_game = game
            try:
                self.eye_set.emit(problem)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_eye_set(self, problem):
        self.eye_busy = False
        self.show_eye()
        game, self.eye_game = self.eye_game, None
        if problem:
            ui.tell(self.win, tr("GranEye über USB"), problem, True)
        self.win.resume_game(game)         # laeuft noch, wenn das Passwort abgelehnt wurde

    # ------------------------------------------------------------ Webcam
    def look_cam(self):
        """Alle paar Sekunden: Was ist angesteckt, und ist etwas Unbekanntes dabei?"""
        webcam.remember(self.cfg)
        now = webcam.look(self.cfg)
        cams, unknown = [c for c, s in now if s is True], [c for c, s in now if s is None]
        changed, calm = bool(cams) != bool(self.cams), unknown == self.unknown
        self.cams, self.unknown = cams, unknown
        if changed:
            self.show_cams()
        if calm and self.may_ask_cam():        # erst wenn sich alle gemeldet haben: mehrere zugleich, eine Frage
            QTimer.singleShot(0, self, self.offer_cam)

    def show_cams(self):
        for row in self.rows.values():
            if row.cam:
                row.show()

    def may_ask_cam(self):
        return bool(self.unknown and any(r.cam for r in self.rows.values()) and self.win.can_ask())

    def offer_cam(self):
        if not self.may_ask_cam():
            return
        apps = [(p, r.known) for p, r in self.rows.items() if r.cam]
        chosen = any(p in self.cfg.cam_apps for p, _ in apps)
        window = CamBox(self.win, [(c, webcam.like_board(self.cfg, c)) for c in self.unknown], [] if chosen else apps)
        yes = self.win.over_game(lambda: window.exec() == QDialog.Accepted, True)
        if yes and window.of_apps:
            self.cfg.cam_apps = window.apps()
        webcam.decide(self.cfg, window.answers(yes))       # ein laufendes Spiel bekommt sie gleich, siehe session.py
        self.look_cam()
        self.show_cams()

    def list_cams(self):
        CamList(self.win).exec()
        self.look_cam()
        self.show_cams()

    def set_cam(self, package, on):
        self.cfg.cam_apps = [p for p in self.cfg.cam_apps if p != package] + ([package] if on else [])
        self.cfg.save()
        self.show_cams()

    # ------------------------------------------------------------ Suche
    def search(self):
        if self.searching:
            return
        self.searching = self.searched = True
        self.found = {}
        self.refresh()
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

        def pictures():
            if any([webapps.save_icon(k.package, k.icon) for k in webapps.KNOWN]):
                self.icons.emit()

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
            finder.side_by_side(lambda job: job(), (play, portals, pictures), 3)
            self.finished.emit()
        except RuntimeError:               # Fenster inzwischen geschlossen
            pass

    def say(self, text, color=ui.MUTED):
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {color};")
        self.status.setVisible(bool(text))

    def on_listed(self, apps):
        self.offered = list(apps)
        self.refresh()
        self.count()

    def on_offers(self, infos):
        self.cfg.set_play(infos)
        self.refresh()

    def on_result(self, package, found):
        self.found[package] = found
        if row := self.rows.get(package):
            row.show()
        self.count()

    def count(self):
        self.bar.setRange(0, len(self.offered))
        self.bar.setValue(len(self.found))
        self.say(tr("Suche die neuesten Versionen … {done} von {count} Apps fertig", done=len(self.found),
                    count=len(self.offered)))

    def on_finished(self):
        self.searching = False
        self.bar.hide()
        offline = any(f is None for f in self.found.values())
        self.say(tr("Keine Verbindung ins Internet. Prüfe das Netzwerk und tippe dann auf „Neu suchen“.") if offline else "",
                 ui.AMBER)
        self.refresh()

    # ------------------------------------------------------------ Knoepfe
    def info(self, row):
        """Alles Weitere zur App; die Webseite oeffnet sich im normalen Browser."""
        app, cfg = row.app, self.cfg
        game = webapps.known(app.package)
        url = app.url
        lines = [(tr("Art"), KINDS[row.kind]), (tr("Hersteller"), row.maker)]
        text = ""
        if row.special:
            url = autodarts.PLAY
            text = tr("Erkennt deine Würfe mit Kameras. Gespielt wird auf der Seite von Autodarts.")
        elif row.kind == "web":
            text = game.text if game else ""
        else:
            found = self.found.get(app.package) or []
            url = finder.PLAY + app.package if cfg.offered(app.package) or cfg.origins.get(app.package) == "play" \
                else next((f.page for f in found if f.page), "") or finder.PLAY + app.package
            lines += [(tr("Version"), app.version if row.have else ""), (tr("Quelle"), cfg.origin(app)),
                      (tr("Im Netz"), row.search_text() if app.package in {a[0] for a in self.offered} else ""),
                      (tr("Paketname"), app.package)]
        if row.kind == "web":
            lines.append((tr("Adresse"), url))
        text += ("\n\n" if text else "") + "\n".join(f"{name}: {value}" for name, value in lines if value)
        if ui.Message(self.win, tr("Info"), row.known, text,
                      [(tr("Schließen"), 0, ""), (tr("Webseite öffnen"), 1, "")]).exec() == 1:
            QDesktopServices.openUrl(QUrl(url))

    def get(self, row):
        if row.kind == "web":
            row.app.installed = True
            self.win.add_web(row.app)
        else:
            self.win.run(source=finder.candidates(self.found.get(row.app.package)), expect=row.app.package)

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

    def add_page(self):
        url = webapps.address(self.link.text())
        if any(a.url == url for a in self.cfg.web):
            return ui.tell(self.win, tr("Browser-App"), tr("Diese Seite hast du schon als App."))
        self.adding = True
        self.b_web.setText(tr("Moment …"))
        self.lock()

        def job():
            app, problem = None, ""
            try:
                app = webapps.look(url)
            except core.AppError as e:
                problem = str(e)
            except Exception as e:  # noqa: BLE001 - fremde Seiten koennen alles enthalten
                problem = tr("Die Seite ließ sich nicht lesen: {e}", e=e)
            try:
                self.page.emit(app, problem)
            except RuntimeError:           # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=job, daemon=True).start()

    def on_page(self, app, problem):
        self.adding = False
        self.b_web.setText(tr("Als Browser-App"))
        self.lock()
        if problem:
            return ui.tell(self.win, tr("Browser-App"), problem, True)
        self.link.clear()
        self.win.add_web(app)
        ui.tell(self.win, tr("Browser-App"), tr("{name} liegt jetzt unter „Spielen“.", name=app.name))
