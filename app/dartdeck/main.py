"""Hauptfenster und Kommandozeile."""
import argparse
import fcntl
import os
import sys
import threading
import time
from pathlib import Path

from . import __version__, autodarts, autodarts_brett, core, darts_hub, extras, finder, kamera, kneipe, scheibe, schritte, sitzung, sprache, system, teile, touch, updates, waydroid, webapps
from .core import AppError
from .sprache import tr


def build_window(cfg):
    from PySide6.QtCore import QBuffer, QIODevice, Qt, QTimer, Signal
    from PySide6.QtGui import QColor, QKeySequence, QPainter, QPixmap, QShortcut
    from PySide6.QtQuickWidgets import QQuickWidget
    from PySide6.QtWidgets import QApplication, QBoxLayout, QButtonGroup, QStackedWidget, QWidget

    from . import ui
    from .assistent import Assistent
    from .autodarts_seite import Autodarts
    from .browser import Browser, chosen, find
    from .dartbridge_seite import DartBridge, Guide
    from .lautsprecher import Lautsprecher
    from .matrix_anzeige import Anzeige
    from .matrix_bruecke import Bruecke
    from .matrix_pflege import Pflege
    from .matrix_seite import Matrix
    from .dartboard_seite import Dartboard
    from .einrichtung import Einrichtung
    from .einstellungen import Einstellungen
    from .player import DISPLAY, Player, display_size
    from .session import Session
    from .spielen import Spielen
    from .statusleiste import Leiste
    from .verwalten import Verwalten
    from .wechsel import Wechsel

    class Window(QWidget):
        """Leiste links, Ansicht rechts. Die Ansichten rufen nur die Methoden unter „Aktionen“ auf."""
        android_stopped = Signal()
        synced = Signal(object)
        offered = Signal(object)           # finder.play_infos
        checked = Signal(object)           # ui.State
        icon_loaded = Signal()
        web_ready = Signal(object, str, str, str)          # Browser-App, Adresse, eingeschalteter Ausgang, Fehlertext
        painted = Signal(str, str)         # Bild des Boards, Fehlertext
        update_seen = Signal(object, list, str, bool)      # updates.Offer | None, teile.Part, Fehlertext, Beta

        def __init__(self):
            super().__init__()
            self.setObjectName("root")
            self.setAttribute(Qt.WA_StyledBackground)
            self.setWindowTitle(f"DartDeck {__version__}")
            self.setMinimumSize(480, 400)      # kleiner Bildschirm mit „Sehr groß“; mehr verlangt sonst das Layout
            self.resize(*self.last_size())
            self.size_timer = QTimer(self, singleShot=True, interval=500)
            self.size_timer.timeout.connect(self.keep_size)
            self.cfg = cfg
            self.session = None
            self.player = Player(self)     # ein Fenster fuer die ganze Laufzeit: Android zeichnet hinein
            # Unsichtbarer Platzhalter: Kommt das erste Bauteil mit eigener Grafik (der Browser fuer DartBridge) erst
            # spaeter dazu, baut Qt das ganze Fenster neu auf; es verschwaende kurz und kaeme woanders wieder.
            QQuickWidget(self).hide()
            self.android = waydroid.Android(DISPLAY)
            self.android.cfg = cfg
            self.browser = Browser(self)
            self.browser.closed.connect(self.on_browser)
            self.autodarts = core.App("autodarts", "Autodarts", url=autodarts.PLAY)       # Kachel, keine Android-App
            self.web_ready.connect(self.on_web_ready)
            self.stopping = self.checking = False
            kneipe.take_reset(cfg)             # vor dem ersten Zeigen, sonst bleibt das Fenster im Vollbild
            self.guarded, self.gate = cfg.pub, kneipe.Gate(cfg)        # Kneipenmodus: Menues sind gerade gesperrt
            self.opening = False           # eine Browser-App wird vorbereitet
            self.error = ""
            self.quit_after = False
            self.after = ""                # nach dem Beenden: poweroff | reboot | desktop | restart | update | back
            self.offer = None              # updates.Offer
            self.parts = []                # teile.Part: DartBridge und Matrix, auch ohne neue Version
            self.asked_update = False      # der Benutzer hat das Update selbst gestartet
            self.seeking = False
            self.seek_at = time.monotonic() + 15       # erster Blick nach Updates; nach dem Einschalten fehlt oft das Netz
            self.state = ui.State()
            box = self.frame = QBoxLayout(QBoxLayout.LeftToRight, self)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
            side = QWidget()
            side.setObjectName("nav")
            side.setAttribute(Qt.WA_StyledBackground)
            nav = self.nav = QBoxLayout(QBoxLayout.TopToBottom, side)
            nav.setContentsMargins(12, 16, 12, 16)
            nav.setSpacing(10)
            self.logo = ui.logo(48)
            head = QBoxLayout(QBoxLayout.TopToBottom)
            head.setSpacing(4)
            head.addWidget(self.logo)
            name = self.brand = ui.label("DartDeck", "brand")
            name.setAlignment(Qt.AlignCenter)
            head.addWidget(name)
            nav.addLayout(head)
            self.pages, self.group, self.views = QStackedWidget(), QButtonGroup(self), {}
            self.back_key, self.back = None, QPixmap()
            self.painting, self.wall, self.paint_problem = threading.Lock(), None, ""
            self.panels = None             # Hoehe von oberer Leiste und Dock, None = neu nachsehen
            for key, view in (("spielen", Spielen(self)), ("autodarts", Autodarts(self)), ("dartboard", Dartboard(self)),
                              ("dartbridge", DartBridge(self)), ("matrix", Matrix(self)), ("verwalten", Verwalten(self)),
                              ("anleitung", Guide(self)),
                              ("einstellungen", Einstellungen(self))):
                if key == "anleitung":
                    nav.addStretch()
                self.views[key], page = view, self.pages.addWidget(view)
                b = ui.nav_button(view.short or view.title, view.icon)
                b.clicked.connect(lambda _=False, k=key: self.go(k))
                self.group.addButton(b, page)
                nav.addWidget(b)
            self.b_lock = ui.nav_button(tr("Freischalten"), "lock")        # nur im Kneipenmodus
            self.b_lock.setCheckable(False)
            self.b_lock.clicked.connect(self.toggle_lock)
            nav.addWidget(self.b_lock)
            self.b_power = ui.nav_button(tr("Ausschalten"), "power")       # keine Ansicht, deshalb nicht in der Gruppe
            self.b_power.setCheckable(False)
            self.b_power.clicked.connect(self.ask_power)
            nav.addWidget(self.b_power)
            box.addWidget(side)
            self.main = QWidget()
            main = QBoxLayout(QBoxLayout.TopToBottom, self.main)
            main.setContentsMargins(0, 0, 0, 0)
            main.setSpacing(0)
            self.bar = Leiste(self)
            main.addWidget(self.pages, 1)
            main.addWidget(self.bar)
            box.addWidget(self.main, 1)
            QShortcut(QKeySequence("F11"), self).activated.connect(lambda: self.guarded or sitzung.ACTIVE or self.set_window_full(not cfg.window_full))
            p = self.player
            p.close_requested.connect(self.on_close)
            p.diagnose.connect(self.on_diagnose)
            p.mode_changed.connect(self.on_mode)
            self.android_stopped.connect(self.on_android_stopped)
            self.synced.connect(self.sync)
            self.pflege, self.speaker, self.bruecke = Pflege(self, cfg), Lautsprecher(self, cfg), Bruecke(self, cfg)
            self.anzeige = Anzeige(self, cfg)      # Name der offenen App auf der Matrix
            self.pflege.changed.connect(self.views["einstellungen"].matrix.refresh)
            self.pflege.changed.connect(self.views["matrix"].show_extension)
            self.bruecke.changed.connect(self.views["einstellungen"].matrix.refresh)
            self.offered.connect(self.on_offered)
            self.checked.connect(self.on_checked)
            self.painted.connect(self.on_painted)
            self.icon_loaded.connect(self.rebuild)
            self.show_lock()
            self.rebuild()
            self.go("spielen")
            self.lock_timer = QTimer(self, interval=20000)
            self.lock_timer.timeout.connect(self.lock_tick)
            self.lock_timer.start()
            self.poll = QTimer(self, interval=3000)
            self.poll.timeout.connect(self.refresh_state)
            self.poll.start()
            self.update_seen.connect(self.on_update_seen)
            self.update_timer = QTimer(self, interval=10000)
            self.update_timer.timeout.connect(self.update_tick)
            if core.INSTALLED:
                self.update_timer.start()
            QTimer.singleShot(0, self, self.begin)

        def begin(self):
            """Erst wenn das Fenster fertig aufgebaut ist, fangen die Hintergrundaufgaben an."""
            self.refresh_state()
            self.paint_board()
            self.look_up()
            self.look_autodarts()
            if kamera.MARK.exists():           # beim Scharfstellen abgebrochen: Kameras und Autodarts wie vorher
                threading.Thread(target=kamera.recover, daemon=True).start()

        def resizeEvent(self, e):
            """Hochkant liegt die Leiste unten, dort nimmt sie den Ansichten keine Breite weg."""
            super().resizeEvent(e)
            self.size_timer.start()            # waehrend des Ziehens kommen viele Groessen
            self.fit_nav()

        def fit_nav(self):
            tall = self.height() > self.width()
            self.frame.setDirection(QBoxLayout.BottomToTop if tall else QBoxLayout.LeftToRight)
            self.nav.setDirection(QBoxLayout.LeftToRight if tall else QBoxLayout.TopToBottom)
            count = sum(not b.isHidden() for b in [*self.group.buttons(), self.b_lock, self.b_power])
            small = self.width() < 860 if tall else self.height() < 40 + 100 * max(8, count)
            self.brand.setHidden(tall or self.height() < 640)
            self.logo.setHidden(tall or self.height() < 740)
            self.nav.setSpacing(4 if small else 10)
            self.nav.setContentsMargins(*((6, 6, 6, 6) if small else (12, 16, 12, 16)))
            for view in self.views.values():   # so sitzen Ueberschrift und Knoepfe mittig zum Logo
                view.lift(6 if small and not tall else 16)
            for b in [*self.group.buttons(), self.b_lock, self.b_power]:
                ui.shrink_nav(b, small)
                b.setMinimumWidth(52 if tall and self.width() < 600 else 68)

        def paintEvent(self, _):
            """Board im Hintergrund: hinter „Spielen“ kraeftig, hinter den anderen Seiten nur angedeutet."""
            p = QPainter(self)
            p.fillRect(self.rect(), QColor(ui.BACK))
            force = {"strong": .8, "normal": .5}.get(cfg.background, 0) * self.pages.currentWidget().dim
            if not force:
                return
            area = self.main.geometry()
            below = self.bar.sizeHint().height()
            free = area.adjusted(0, 0, 0, -below)
            side = round(min(free.width(), free.height()) * scheibe.FIT * max(50, min(150, cfg.background_size)) / 100)
            ratio = self.devicePixelRatioF()
            if self.back_key != (cfg.board_file, side, ratio):
                full = QPixmap(cfg.board_file)
                if full.isNull():              # wird gerade erst gezeichnet
                    return
                self.back = full.scaled(round(side * ratio), round(side * ratio), Qt.IgnoreAspectRatio,
                                        Qt.SmoothTransformation)
                self.back.setDevicePixelRatio(ratio)
                self.back_key = cfg.board_file, side, ratio
            p.setOpacity(force)
            p.setClipRect(area)
            p.drawPixmap(free.center().x() - side // 2, free.center().y() - side // 2, self.back)

        # ------------------------------------------------------- Aktionen
        def go(self, key):
            """Ansicht wechseln: spielen | autodarts | dartbridge | matrix | verwalten | anleitung | einstellungen."""
            if self.guarded:
                key = "spielen"
            view = self.views[key]
            self.pages.setCurrentWidget(view)
            self.group.button(self.pages.indexOf(self.views[key])).setChecked(True)
            self.setFocus()                # kein Rahmen um den zuletzt benutzten Knopf
            view.shown()
            self.update()                  # der Hintergrund ist je Ansicht verschieden stark

        def show_bar(self):
            """Beim Anordnen auf kleinen Bildschirmen weicht die Statusleiste den Kacheln."""
            if hasattr(self, "bar"):           # die Ansichten entstehen vorher
                self.bar.setHidden(self.views["spielen"].editing and self.height() < 700)

        def busy(self):
            return self.session is not None or self.browser.running() or self.opening

        # ------------------------------------------------------- Kneipenmodus
        def full(self):
            return cfg.window_full or self.guarded or sitzung.ACTIVE

        def show_lock(self):
            hidden = {"autodarts": cfg.autodarts_off, "matrix": not cfg.matrix_on}
            for key, view in self.views.items():
                self.group.button(self.pages.indexOf(view)).setVisible(key == "spielen" if self.guarded else not hidden.get(key))
            self.b_lock.setVisible(cfg.pub)
            self.b_lock.setText(tr("Freischalten") if self.guarded else tr("Sperren"))
            self.b_lock.setIcon(ui.symbol("lock" if self.guarded else "open"))
            self.player.set_pub(self.guarded or sitzung.ACTIVE)
            self.fit_nav()

        def set_autodarts(self, on):
            """Autodarts ueberall zeigen oder verstecken; den Dienst schaltet autodarts_karte.py."""
            cfg.autodarts_off = not on
            cfg.save()
            self.show_lock()
            self.rebuild()
            self.look_autodarts()
            self.bar.set_state(self.state)
            self.refresh_state()

        def set_matrix(self, on, host=""):
            """Seite „Dartroom Matrix“ zeigen oder verstecken, host = neue Adresse."""
            cfg.matrix_on, cfg.matrix = on, host or cfg.matrix
            cfg.save()
            if host or not on:
                self.views["matrix"].moved()
            self.pflege.look() if on else self.pflege.drop()
            self.bruecke.look()
            self.show_lock()

        def set_pub(self, on):
            """Kneipenmodus ein- oder ausschalten; eingeschaltet ist gleich gesperrt."""
            cfg.pub = on
            cfg.save()
            self.guard(on)

        def guard(self, on):
            was, self.guarded = self.full(), on
            self.show_lock()
            self.views["einstellungen"].pub.refresh()
            self.views["spielen"].refresh()
            self.views["spielen"].show_buttons()
            if on:
                self.go("spielen")
                if sitzung.ACTIVE:
                    threading.Thread(target=sitzung.close_tools, daemon=True).start()
            if was != self.full() and not self.busy():
                self.appear()

        def toggle_lock(self):
            if self.guarded:
                self.ask_unlock()
            else:
                self.guard(True)

        def ask_unlock(self):
            if self.guarded and not QApplication.activeModalWidget() and self.gate.ask(self):
                self.guard(False)

        def lock_tick(self):
            """Vergisst jemand das Sperren, sperrt DartDeck nach fuenf Minuten ohne Eingabe selbst."""
            if cfg.pub and not self.guarded and not (QApplication.activeModalWidget() or self.working()) \
                    and system.idle() >= kneipe.AGAIN and not (sitzung.ACTIVE and sitzung.terminal_busy()):
                self.guard(True)

        def look_reset(self):
            """„dartdeck --unlock“ im Terminal: PIN vergessen."""
            if kneipe.take_reset(cfg):
                self.guard(False)

        def set_window_full(self, full):
            """DartDeck selbst im Vollbild oder als Fenster."""
            cfg.window_full = full
            cfg.save()
            self.appear()
            self.views["einstellungen"].refresh()
            self.views["spielen"].refresh()        # Vollbild und Fenster haben eigene Anordnungen

        def set_tiles(self, mode):
            """Kacheln in „Spielen“: big | compact | list."""
            cfg.tiles = mode
            cfg.save()
            self.views["spielen"].refresh()

        def set_tile_size(self, percent):
            """Groesse der Kacheln in „Spielen“, gilt fuer jede Darstellung."""
            cfg.tile_size = percent
            cfg.save()
            self.views["spielen"].refresh()

        def set_menu_solid(self, percent):
            """Deckkraft des Menues im Spiel; Autodarts liest sie selbst, siehe browser.HOST."""
            cfg.menu_solid = percent
            cfg.save()
            self.player.set_solid(percent)

        def set_background_size(self, percent):
            """Schon waehrend des Ziehens am Regler; gespeichert wird beim Loslassen."""
            cfg.background_size = percent
            self.update()

        def set_background(self, force):
            cfg.background = force
            cfg.save()
            self.update()

        def set_board(self, key):
            """Design des Boards im Hintergrund."""
            cfg.board = key
            cfg.save()
            self.paint_board()

        def set_wallpaper(self, on):
            cfg.wallpaper = on
            cfg.save()
            self.wall = self.panels = None
            if on:
                return self.paint_board()

            def restore():
                with self.painting:            # sonst legt ein laufender Auftrag das Board gleich wieder hin
                    system.set_wallpaper(cfg, None)
            threading.Thread(target=self.quietly, args=(restore,), daemon=True).start()

        def quietly(self, job):
            try:
                job()
                problem = ""
            except (AppError, OSError) as e:
                problem = str(e)
            if problem:
                try:
                    self.painted.emit("", problem)
                except RuntimeError:           # Fenster inzwischen geschlossen
                    pass

        def paint_board(self):
            """Bild zum eingestellten Design holen oder zeichnen. Das eigene Design kann sich in DartBridge jederzeit
            aendern, deshalb laeuft das auch mit jeder Abfrage des Zustands mit."""
            screen = QApplication.primaryScreen()
            ratio = screen.devicePixelRatio()
            size = screen.size() * ratio

            def job():
                with self.painting:
                    if path := scheibe.picture(cfg):
                        self.painted.emit(path, "")
                    wall = (path or cfg.board_file, size.width(), size.height())
                    if cfg.wallpaper and wall[0]:
                        self.panels = self.panels or touch.panels()
                        wall += tuple(round(x * ratio) for x in self.panels)
                    if cfg.wallpaper and wall[0] and wall != self.wall:
                        system.set_wallpaper(cfg, scheibe.desktop(Path(wall[0]), *wall[1:]))
                        self.wall = wall
                    autodarts_brett.publish(cfg)
            threading.Thread(target=self.quietly, args=(job,), daemon=True).start()

        def panels_changed(self):
            """Obere Leiste oder Dock sind jetzt anders gross: Das Board auf dem Schreibtisch passt sich an."""
            self.panels = None
            self.paint_board()

        def on_painted(self, path, problem):
            if problem:
                if problem != self.paint_problem:      # nicht bei jedem Versuch neu melden
                    self.paint_problem = problem
                    ui.tell(self, tr("Hintergrund"), problem, True)
            elif path != cfg.board_file:
                cfg.board_file = path
                cfg.save()
                self.update()

        def last_size(self):
            """Groesse vom letzten Mal, aber nie groesser als der Bildschirm."""
            try:
                wide, high = (int(x) for x in cfg.window_size)
            except (TypeError, ValueError):
                wide, high = 1180, 760
            room = QApplication.primaryScreen().availableSize()
            return min(max(wide, 480), room.width()), min(max(high, 400), room.height())

        def keep_size(self):
            """Groesse des Fensters merken. Den Platz auf dem Bildschirm vergibt GNOME, den erfaehrt DartDeck nicht."""
            if not self.isVisible() or self.isFullScreen() or self.isMinimized() or self.full():
                return
            big = self.isMaximized()
            size = cfg.window_size if big else [self.width(), self.height()]
            if (big, size) != (cfg.window_max, cfg.window_size):
                cfg.window_max, cfg.window_size = big, size
                cfg.save()

        def appear(self):
            if self.full():
                self.showFullScreen()
            elif cfg.window_max:
                self.showMaximized()
            else:
                self.showNormal()

        def look_up(self):
            """Einmal am Tag nachsehen, welche Apps es im Play Store gibt."""
            names = cfg.play_unknown([a.package for a in cfg.apps])

            def ask():
                infos = finder.play_infos(names)
                try:
                    self.offered.emit(infos)
                except RuntimeError:       # Fenster inzwischen geschlossen
                    pass
            if names:
                threading.Thread(target=ask, daemon=True).start()

        def on_offered(self, infos):
            cfg.set_play(infos)
            self.rebuild()

        def rebuild(self):
            """Liste der Apps hat sich geaendert."""
            self.autodarts.icon = str(autodarts.ICON) if autodarts.ICON.exists() else ""
            for view in self.views.values():
                view.refresh()

        def refresh_state(self):
            """Zustand im Hintergrund abfragen; DartBridge darf die Oberflaeche nicht aufhalten."""
            self.look_reset()
            if self.checking:
                return
            self.checking = True

            known = self.state.autodarts if self.busy() else None      # im Spiel sieht niemand die Leiste

            def ask():
                state = ui.State.read(cfg, self.android, known)
                try:
                    self.checked.emit(state)
                except RuntimeError:       # Fenster inzwischen geschlossen
                    pass
            threading.Thread(target=ask, daemon=True).start()

        def on_checked(self, state):
            self.checking, self.state = False, state
            self.show_state()

        def show_state(self):
            self.state.busy = self.busy()
            if not self.painting.locked() and (cfg.board == "own" or not cfg.board_file):
                self.paint_board()
            self.state.ending = bool(self.session and self.session.stop_event.is_set())
            for view in self.views.values():
                view.set_state(self.state)
            self.bar.set_state(self.state)

        def look_autodarts(self):
            """Symbol der Kachel holen, falls es noch fehlt."""
            def ask():
                if autodarts.load_icon():
                    try:
                        self.icon_loaded.emit()
                    except RuntimeError:       # Fenster inzwischen geschlossen
                        pass
            if autodarts.installed():
                threading.Thread(target=ask, daemon=True).start()

        def open_autodarts(self, url=autodarts.PLAY, plain=False, name=""):
            """Spielseite oder Oberflaeche des Boards im eigenen Fenster; plain = mit Browserleiste. name = Browser-App."""
            if self.busy():
                return
            if not find():
                self.show_state()              # die Kachel wieder freigeben
                return ui.tell(self, tr("Browser"), tr("Dafür fehlt der Browser Chromium.\n\nDartDeck installiert ihn unter "
                               "„Einstellungen → System → Einrichtung öffnen“."), True)
            if url == autodarts.PLAY and not plain:
                name = "Autodarts"
            if name:
                self.anzeige.start(name, soon=4000)

            def go():
                self.opening = False
                only = self.guarded or sitzung.ACTIVE
                self.browser.open(url, cfg.fullscreen or only, plain, only)
                self.show_state()
            self.opening = self.pflege.before(go)
            self.show_state() if self.opening else go()

        def on_browser(self, problem):
            self.anzeige.end()
            if (full := chosen()) not in (None, cfg.fullscreen):
                self.on_mode(full)
            if self.quit_after:
                return self.close()
            self.appear()
            self.activateWindow()
            self.show_state()
            self.views["autodarts"].show_extensions()      # vielleicht kam im Browser eine dazu
            self.pflege.look()
            if problem:
                ui.tell(self, tr("Browser"), problem, True)

        # ------------------------------------------------------- Browser-Apps
        def open_web(self, app):
            """Browser-App starten; DartBridge wird vorher dafuer eingestellt."""
            if self.busy():
                return
            self.opening = True
            self.show_state()

            def job():
                url, new, problem = app.url, "", ""
                try:
                    url, new = webapps.connect(cfg, app)
                except AppError as e:
                    problem = str(e)
                try:
                    self.web_ready.emit(app, url, new, problem)
                except RuntimeError:       # Fenster inzwischen geschlossen
                    pass
            threading.Thread(target=job, daemon=True).start()

        def on_web_ready(self, app, url, new, problem):
            self.opening = False
            if new and new not in cfg.web_outputs:
                cfg.web_outputs.append(new)
                cfg.save()
            if problem and not ui.ask(self, app.name, "⚠  " + problem.partition("\n\n")[0], problem.partition("\n\n")[2],
                                      tr("Trotzdem öffnen")):
                return self.show_state()
            self.open_autodarts(url, name=app.name)

        def add_web(self, app):
            webapps.add(cfg, app)
            self.rebuild()


        def start_hub(self):
            """darts-hub im Hintergrund; nach einem Neustart von DartDeck laeuft es meist noch."""
            def run():
                try:
                    if darts_hub.installed() and not darts_hub.running():
                        darts_hub.start(quiet=True)
                except AppError as e:
                    print(e, file=sys.stderr)
            threading.Thread(target=run, daemon=True).start()

        def first_start(self):
            """Beim Programmstart: Autostart einmal einschalten, Einrichtung anbieten oder fortsetzen."""
            if not cfg.autostart_set and core.INSTALLED:
                try:
                    system.set_autostart(True)
                    cfg.autostart_set = True
                    cfg.save()
                except OSError:
                    pass                       # beim naechsten Start noch einmal
            if cfg.darts_hub and not cfg.autodarts_off:
                QTimer.singleShot(8000, self, self.start_hub)      # nach Autodarts
            QTimer.singleShot(5000, self, self.pflege.look)
            QTimer.singleShot(9000, self, self.bruecke.look)       # DartBridge startet gleichzeitig mit dem Rechner
            if self.guarded:
                return
            saved = schritte.load()
            if saved["phase"] == "sprache":        # im Assistenten wurde die Sprache gewechselt: dort weitermachen
                schritte.save("fertig" if schritte.ready() else "", saved["choice"])
                self.setup()
            elif saved["phase"] == "play":
                schritte.save("fertig", saved["choice"])
                # nach einer erneuten Einrichtung ist bei Google schon alles fertig
                if not cfg.play_ready() and ui.ask(
                          self, tr("Einrichtung"), tr("Der Rechner ist eingerichtet. Jetzt das Google-Konto anmelden und "
                          "Dart-Apps installieren?"), tr("Das geht später auch unter „Einstellungen“."), tr("Weiter"), tr("Später")):
                    self.waydroid()
            elif saved["phase"] == "laeuft" or not saved["phase"] and not schritte.ready():
                self.setup()

        def setup(self):
            """Assistent, der den Rechner einrichtet."""
            if self.busy():
                return
            if self.android.running():
                return ui.tell(self, tr("Einrichtung"), tr("Bitte beende DartDeck und starte es neu.\n\nDie Einrichtung geht "
                               "nur, solange Android nicht läuft."))
            d = Einrichtung(self)
            d.restart.connect(lambda: self.leave_for("reboot"))
            d.finished.connect(lambda _: self.on_setup(d))
            d.open()

        def on_setup(self, d):
            if d.changed and d.first and not cfg.window_full:
                self.set_window_full(True)
                self.set_wallpaper(True)
            self.refresh_state()
            self.look_autodarts()
            self.rebuild()
            self.views["einstellungen"].read_system()

        # ------------------------------------------------------- Updates
        def update_tick(self):
            if time.monotonic() >= self.seek_at:
                self.seek_update()
            if updates.allowed(cfg, self.offer) and self.unused() and not self.views["einstellungen"].parts_busy:
                self.leave_for("update")

        def unused(self):
            """Seit zwei Minuten nichts getan und nichts offen: Ein Neustart von DartDeck stoert niemanden."""
            return not (self.busy() or self.android.running() or QApplication.activeModalWidget() or self.working()
                        or system.idle() < 120)

        def working(self):
            """Der Benutzer oder DartDeck ist mitten in etwas, das man nicht unterbrechen darf."""
            return (self.views["einstellungen"].setting or self.views["einstellungen"].remote.busy
                    or self.views["einstellungen"].autodarts.busy
                    or self.views["autodarts"].setting or self.views["autodarts"].working or self.views["spielen"].editing
                    or self.views["verwalten"].eye_busy or self.views["matrix"].working)

        def seek_update(self):
            if self.seeking:
                return
            self.seeking, beta = True, cfg.beta

            def ask():
                offer, problem = None, ""
                try:
                    offer = updates.look(beta)
                except AppError as e:
                    problem = str(e)
                parts = teile.look(cfg, beta)      # DartBridge und Matrix; wer nicht antwortet, fehlt
                try:
                    self.update_seen.emit(offer, parts, problem, beta)
                except RuntimeError:       # Fenster inzwischen geschlossen
                    pass
            threading.Thread(target=ask, daemon=True).start()

        def on_update_seen(self, offer, parts, problem, beta):
            self.seeking = False
            if beta != cfg.beta:           # inzwischen umgeschaltet
                return self.seek_update()
            self.parts = parts
            self.seek_at = time.monotonic() + (updates.AGAIN if problem else updates.EVERY)
            if not problem:
                self.offer = offer
            self.views["einstellungen"].show_update(problem)

        def ask_power(self):
            action = ui.Message(self, tr("Rechner"), tr("Rechner ausschalten oder neu starten?"),
                                tr("Android und laufende Spiele werden dabei beendet."),
                                [(tr("Abbrechen"), 0, ""), (tr("Neu starten"), 1, ""), (tr("Ausschalten"), 2, "danger")]).exec()
            if action in (1, 2):
                self.leave_for("reboot" if action == 1 else "poweroff")

        def leave_for(self, action):
            """DartDeck samt Android beenden, danach den Rechner ausschalten oder neu starten oder DartDeck erneuern."""
            self.after = action
            self.close()

        def waydroid(self):
            """Assistent fuer Google-Konto und Play Store."""
            d = Assistent(cfg, self.android, self.player, self.android_size(), self)
            d.finished.connect(self.on_assistent)
            d.open()                       # nur dieses Fenster sperren, Android bleibt bedienbar

        def switch(self, app):
            if ui.ask(self, tr("Zum Play Store wechseln"), tr("{name} wirklich zum Google Play Store wechseln?", name=app.name),
                      tr("DartDeck erledigt alles selbst: Meist genügt ein Update aus dem Play Store. Sonst wird die App "
                      "gesichert, entfernt und aus dem Play Store neu installiert. Klappt das nicht, kommt die bisherige "
                      "Version zurück.\n\n"
                      "Achtung: Die Daten der App sollen dabei erhalten bleiben, garantieren lässt sich das nicht. Im "
                      "schlimmsten Fall sind Einstellungen und Spielstände weg, die nur auf diesem Rechner liegen, und "
                      "du musst dich in der App neu anmelden."), tr("Wechseln")):
                self.from_play(app.package, app.name)

        def install(self, app):
            """App aus der Liste, die in Android fehlt: aus dem Play Store, sonst von den Portalen."""
            if cfg.offered(app.package):
                self.from_play(app.package, cfg.label(app))
            else:
                self.go("verwalten")

        def from_play(self, package, name):
            d = Wechsel(cfg, self.android, self.player, self.android_size(), [(package, name)], self)
            d.finished.connect(lambda _: self.on_play_done(name, d))
            d.open()

        def on_play_done(self, name, d):
            self.on_assistent(0)
            problem = d.result_text
            if d.job.no_account:
                problem += (tr(" Der Assistent hilft dir jetzt bei der Anmeldung, danach kannst du es noch einmal "
                            "versuchen."))
            ui.tell(self, "Google Play Store", problem or tr("{name} ist aus dem Google Play Store installiert.", name=name),
                    bool(problem))
            if d.job.no_account:
                self.waydroid()

        def on_assistent(self, _):
            self.player.hide()
            self.rebuild()
            self.sync()

        def android_size(self, orientation="landscape"):
            ratio, g = self.screen().devicePixelRatio(), self.screen().geometry()
            size, self.android.density = display_size(orientation, (int(g.width() * ratio), int(g.height() * ratio)))
            return size

        def sync(self, present=None):
            if present is None:
                def ask():
                    try:
                        self.synced.emit(self.android.apps())
                    except AppError:
                        pass                   # Liste bleibt, wie sie ist
                if self.android.running():
                    threading.Thread(target=ask, daemon=True).start()
                return
            cfg.sync(present, [a[0] for a in finder.BUILTIN], waydroid.ICONS)
            self.rebuild()
            self.look_up()

        def remove(self, app):
            if app.url:
                if ui.ask(self, tr("App entfernen"), tr("{name} entfernen?", name=app.name),
                          tr("Anmeldung und Spielstände bleiben im Browser gespeichert."), tr("Entfernen"), danger=True):
                    webapps.forget(cfg, app)
                    game = webapps.known(app.package)
                    if game and game.output in cfg.web_outputs:        # nur, was DartDeck selbst eingeschaltet hat
                        cfg.web_outputs.remove(game.output)
                        cfg.save()
                        threading.Thread(target=webapps.disconnect, args=(cfg, game.output), daemon=True).start()
                    self.rebuild()
                return
            if ui.ask(self, tr("App entfernen"), tr("{name} mit allen Daten entfernen?", name=app.name), "", tr("Entfernen"), danger=True):
                cfg.forget(app)
                self.rebuild()

        # -------------------------------------------------------- Sitzung
        def open_tool(self, name):
            """Hilfsprogramm in Android oeffnen, siehe extras.py."""
            app, missing = extras.tool(name)
            self.run(app=app, tool=True, missing=missing)

        def run(self, source=None, app=None, expect="", tool=False, missing=None):
            if self.busy():
                return
            self.error = ""
            if app:
                orientation = app.detected if app.orientation == "auto" else app.orientation
            else:
                orientation = "landscape"
            s, p = Session(cfg, self.android, source, app, expect, tool, missing), self.player
            self.session = s
            s.progress.connect(p.set_progress)
            s.ready.connect(p.set_ready)
            s.notice.connect(p.notify)
            s.question.connect(self.on_question)
            s.failed.connect(self.on_failed)
            s.installed.connect(self.on_installed)
            s.synced.connect(self.sync)
            s.finished.connect(self.on_finished)
            if app and not tool:
                self.anzeige.start(app.name)
                s.ready.connect(self.anzeige.open)
            p.set_solid(cfg.menu_solid)
            p.open(app.name if app else "DartDeck", self.android_size(orientation), cfg.fullscreen or self.guarded or sitzung.ACTIVE, self.screen(),
                   bridge=cfg.dartbridge if app and not tool and cfg.bt_mode == "dartbridge" else "")
            self.picture = QTimer(self, interval=200)
            self.picture.timeout.connect(lambda: s.see(p.has_picture()))
            self.picture.start()
            self.show_state()
            s.start()

        def hide_player(self):
            self.player.close_android()    # beendet die App; Android laeuft fuer den naechsten Start weiter
            self.player.hide()
            if not self.quit_after:
                self.appear()
                self.activateWindow()
            self.show_state()

        def on_close(self):
            self.anzeige.end()             # gleich, nicht erst wenn Android aufgeraeumt hat
            if self.session:
                self.session.stop()
                self.hide_player()
            elif self.player.busy:         # Fernsteuerung: Schliessen heisst abbrechen
                self.player.busy.reject()
            else:                          # Android-Fenster des Assistenten
                self.player.hide()

        def on_mode(self, full):
            if sitzung.ACTIVE:
                return
            cfg.fullscreen = full
            cfg.save()

        def on_diagnose(self):
            image = self.player.window.grabWindow()
            data = QBuffer()
            data.open(QIODevice.WriteOnly)
            image.save(data, "PNG")
            self.player.notify(tr("Diagnose gespeichert: {path}", path=core.save_diagnosis({'bild.png': bytes(data.data())})))

        def on_question(self, title, text, yes_text, no_text):
            self.player.hide()             # die Frage soll nicht hinter dem Vollbild stecken
            yes = ui.ask(self, title, text, "", yes_text, no_text)
            if self.session:
                if yes:
                    self.player.root.present()
                self.session.answer.put(yes)

        def can_ask(self):
            """Darf jetzt eine Frage kommen, die der Benutzer nicht selbst ausgeloest hat? Ein laufendes Android-Spiel
            unterbricht sie, einen Ladevorgang nicht. Ueber dem Vollbild des Browsers waere sie nicht zu sehen."""
            s = self.session
            return not (self.guarded or self.browser.running() or self.opening or self.working() or self.player.busy
                        or QApplication.activeModalWidget() or s and (s.stop_event.is_set() or self.player.loading()))

        def over_game(self, ask, resume=False):
            """Rueckfrage auch mitten im Android-Spiel. Bei Nein geht es dort weiter, mit resume in jedem Fall."""
            s = self.session
            if s:
                self.player.hide()
            yes = ask()
            if resume or not yes:
                self.resume_game(s)
            return yes

        def resume_game(self, session):
            if session and session is self.session and not session.stop_event.is_set():
                self.player.resume()

        def on_failed(self, text):
            self.error = text

        def on_installed(self, app):
            cfg.remember(app)
            self.rebuild()
            self.look_up()

        def on_finished(self):
            self.picture.stop()
            self.anzeige.end()
            tool, self.session = self.session.tool, None
            self.hide_player()
            if self.quit_after:
                return self.close()
            if tool:                       # dort kann man Apps installiert oder entfernt haben
                self.sync()
            if self.error:
                ui.tell(self, "DartDeck", self.error, True)

        def closeEvent(self, e):
            self.keep_size()
            if self.guarded and e.spontaneous():       # Fenster von aussen geschlossen, nicht ueber „Ausschalten“
                e.ignore()
                QTimer.singleShot(0, self, self.ask_unlock)
                return
            if sitzung.ACTIVE and e.spontaneous():     # Alt+F4: Dahinter waere nichts
                return e.ignore()
            if self.session:               # erst App und Board abmelden
                self.quit_after = True
                self.session.stop()
                self.player.hide()
                self.hide()
                e.ignore()
            elif self.browser.running():
                self.quit_after = True
                self.browser.stop()
                self.hide()
                e.ignore()
            elif self.android.running():   # dann Android herunterfahren
                e.ignore()
                self.hide()
                if not self.stopping:
                    self.stopping = True
                    threading.Thread(target=lambda: (self.android.stop(), self.android_stopped.emit()),
                                     daemon=False).start()
            else:
                e.accept()
                QApplication.quit()

        def on_android_stopped(self):
            from PySide6.QtWidgets import QApplication
            QApplication.quit()

    return Window()


def gui():
    if sitzung.double():
        return 0
    sitzung.buttons_back()
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from . import ui
    from .player import prepare_environment
    env = dict(os.environ)
    sprache.environment()
    prepare_environment()
    qt = QApplication(sys.argv[:1])
    qt.setApplicationName("DartDeck")
    qt.setDesktopFileName("dartdeck")
    qt.setQuitOnLastWindowClosed(False)
    qt.setStyle("Fusion")
    qt.setStyleSheet(ui.stylesheet())
    core.DATA.mkdir(parents=True, exist_ok=True)
    lock = open(core.DATA / "lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        ui.tell(None, "DartDeck", tr("DartDeck läuft bereits."))
        return 0
    cfg = core.Config.load()
    win = build_window(cfg)
    win.appear()
    QTimer.singleShot(0, win.first_start)
    code = qt.exec()
    if win.after == "back":
        if problem := updates.go_back(cfg):
            ui.tell(None, tr("Alte Version"), problem, True)
        updates.restart(env)
    if win.offer and (win.after == "update" or updates.allowed(cfg, win.offer)):
        problem = updates.install(cfg, win.offer)
        if problem and win.asked_update:
            ui.tell(None, tr("Update"), problem, True)
        if win.after == "update":
            updates.restart(env)
    if win.after == "restart":
        updates.restart(env)
    if win.after:
        try:
            sitzung.again() if win.after == "desktop" else system.power(win.after)
            return sitzung.LEAVE if sitzung.ACTIVE else 0
        except AppError as e:
            ui.tell(None, "DartDeck", str(e), True)
    return code


def check():
    db = core.dartbridge(core.Config.load(), timeout=3)
    why = waydroid.problem()
    rows = [
        (not why, "Waydroid", why),
        (bool(db and db["ok"] and db.get("waydroid")), tr("DartBridge mit Waydroid-Anschluss"),
         (db or {}).get("error") or (tr("bitte aktualisieren") if db else tr("läuft nicht (nur für das virtuelle Board nötig)"))),
    ]
    for ok, name, hint in rows:
        print(f"  [{'OK' if ok else 'FEHLT'}] {name}{'' if ok else ' – ' + hint}")
    return 0 if rows[0][0] else 1


def main():
    p = argparse.ArgumentParser(prog="dartdeck", description=tr("Dart-Apps für Android in Waydroid"))
    p.add_argument("--check", action="store_true", help=tr("Voraussetzungen prüfen"))
    p.add_argument("--diagnose", action="store_true", help=tr("Protokolle zur Fehlersuche in eine Datei packen"))
    p.add_argument("--unlock", action="store_true", help=tr("Kneipenmodus ausschalten, wenn die PIN vergessen ist"))
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args()
    try:
        if a.diagnose:
            print(tr("Gespeichert:"), core.save_diagnosis())
            return 0
        if a.unlock:
            core.DATA.mkdir(parents=True, exist_ok=True)
            kneipe.RESET.touch()
            print(tr("Der Kneipenmodus ist aus. Läuft DartDeck gerade, dauert es ein paar Sekunden."))
            return 0
        if a.check:
            return check()
        return gui()
    except AppError as e:
        print(f"\nFehler: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
