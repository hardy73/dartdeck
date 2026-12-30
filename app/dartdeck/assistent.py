"""Assistent: Android starten, Google-Konto, Geraet registrieren, Dart-Apps aus dem Play Store."""
import threading
import time

from PySide6.QtCore import Qt, QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from . import finder, system, ui, waydroid
from .core import AppError, Cancelled
from .player import keyboard_layout
from .wechsel import Wechsel
from .sprache import tr

STEPS = (tr("Android starten"), tr("Google-Konto"), tr("Gerät registrieren"), tr("Apps laden"))


def _label(text, name=""):
    return ui.label(text, name, wrap=True)


class Assistent(QDialog):
    class Bus(QObject):
        done = Signal(object, object)          # Rueckruf, Ergebnis
        failed = Signal(str)

    def __init__(self, cfg, android, player, size, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Apps aus dem Play Store"))
        self.android, self.player, self.size_px = android, player, size
        width, height = ui.room(self)
        self.setMinimumSize(440, 340)
        self.resize(min(1000, width), min(800, height))
        self.cfg, self.helper, self.closing = cfg, waydroid.Helper(), threading.Event()
        self.state, self.device_id, self.rows, self.busy = {}, "", {}, False
        self.bus = self.Bus()
        self.bus.done.connect(lambda callback, result: callback(result))
        self.bus.failed.connect(self.show_error)
        box = QVBoxLayout(self)
        box.setContentsMargins(28, 24, 28, 20)
        box.setSpacing(14)
        self.head = _label("", "title")
        self.step = _label("", "muted")
        self.pages = QStackedWidget()
        self.error_text = _label("")
        self.error_text.setStyleSheet("color:#ffb4a8")
        self.error = ui.scroll_area(self.error_text)       # mehrere Fehler auf einmal koennen lang werden
        self.error.hide()
        for w in (self.step, self.head):
            box.addWidget(w)
        box.addWidget(self.pages, 1)
        box.addWidget(self.error)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.b_back = ui.button(tr("Zurück"), lambda: self.go(self.pages.currentIndex() - 1))
        self.b_next = ui.button(tr("Weiter"), self.next, "primary")
        row.addWidget(self.b_back)
        row.addStretch()
        row.addWidget(ui.button(tr("Schließen"), self.reject))
        row.addWidget(self.b_next)
        box.addLayout(row)
        for build in (self._page_start, self._page_account, self._page_device, self._page_apps):
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(0, 8, 0, 8)
            lay.setSpacing(14)
            build(lay)
            self.pages.addWidget(ui.scroll_area(page))
        self.timer = QTimer(self, interval=3000)
        self.timer.timeout.connect(self.poll)
        self.b_start.setFocus()
        self.go(0)

    # ------------------------------------------------------------ Seiten
    def _page_start(self, lay):
        lay.addWidget(_label(tr("Der Assistent startet Android in Waydroid, hilft bei der Anmeldung bei Google und öffnet "
                             "dann die Dart-Apps nacheinander im Play Store.")))
        lay.addWidget(_label(tr("Android läuft in einem eigenen Fenster; mit Alt+Tab wechselst du hin und her.")
                             + ("" if system.passwordless() else
                                tr(" Fedora fragt gleich einmal nach deinem Passwort: Der Assistent darf dann bis zum "
                                "Schließen dieses Fensters Android steuern.")), "muted"))
        self.b_start = ui.button(tr("Android starten"), self.start, "primary")
        self.start_state = _label("")
        lay.addWidget(self.b_start, 0, Qt.AlignLeft)
        lay.addWidget(self.start_state)
        lay.addStretch()

    def _page_account(self, lay):
        self.account_text = _label("")
        lay.addWidget(self.account_text)
        lay.addWidget(_label(tr("E-Mail und Passwort gibst du nur im Android-Fenster direkt bei Google ein. "
                             "DartDeck sieht sie nicht und erfährt nur, ob ein Konto da ist."), "muted"))
        lay.addWidget(_label(tr("Du kannst dein normales Konto nehmen. Bedenke aber: Das Android-Image stammt von einer "
                             "freien Entwicklergruppe, nicht von Google, und eine Anmeldung gibt ihm Zugriff auf das "
                             "ganze Konto. Mit einem Zweitkonto ist im Ernstfall weniger betroffen."), "muted"))
        row = QHBoxLayout()
        self.b_account = ui.button(tr("Anmeldung öffnen"), self.sign_in)
        row.addWidget(self.b_account)
        row.addWidget(ui.button(tr("Android-Fenster zeigen"), self.show_android))
        row.addStretch()
        lay.addLayout(row)
        self.account_state = _label("")
        lay.addWidget(self.account_state)
        lay.addStretch()

    def _page_device(self, lay):
        lay.addWidget(_label(tr("Google prüft, ob ein Gerät bekannt ist. Falls der Play Store „Gerät nicht zertifiziert“ "
                             "meldet, trägst du dieses Android hier in deinem Google-Konto ein. Meldet er nichts, "
                             "kannst du den Schritt überspringen.")))
        lay.addWidget(_label(tr("1.  Knopf drücken: Die Gerätekennung wird kopiert, und Googles Seite öffnet sich im "
                             "Browser.\n2.  Dort mit demselben Google-Konto anmelden.\n3.  Kennung mit Strg+V "
                             "einfügen und auf „Registrieren“ klicken.\n4.  Hier auf „Play Store neu starten“ klicken. "
                             "Es kann einige Minuten dauern, bis Google das Gerät kennt.")))
        self.id_text = _label(tr("Gerätekennung: wird gelesen …"))
        self.id_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.id_text)
        row = QHBoxLayout()
        self.b_register = ui.button(tr("Kennung kopieren und Seite öffnen"), self.register, "primary")
        row.addWidget(self.b_register)
        row.addWidget(ui.button(tr("Play Store neu starten"), lambda: self.call(
            "restart_play", then=lambda _: self.device_state.setText(tr("Play Store neu gestartet.")))))
        row.addStretch()
        lay.addLayout(row)
        self.device_state = _label("")
        lay.addWidget(self.device_state)
        lay.addWidget(_label(tr("Die Registrierung macht nur den Play Store nutzbar. Apps, die ein vom Hersteller "
                             "geprüftes Gerät verlangen, können sich trotzdem weigern."), "muted"))
        lay.addStretch()

    def _page_apps(self, lay):
        self.ready = _label(tr("✓  Google-Konto und Play Store sind schon eingerichtet, hier ist nichts mehr zu tun. "
                            "Bei Bedarf kannst du unten fehlende Apps installieren."))
        self.ready.hide()
        lay.addWidget(self.ready)
        lay.addWidget(_label(tr("Ein Klick genügt: DartDeck bedient den Play Store selbst. Apps, die Google in deinem "
                             "Land nicht anbietet, findest du im Hauptfenster unter „Apps verwalten → Neue Apps“.")))
        row = QHBoxLayout()
        self.b_all = ui.button(tr("Alle installieren"), self.install_all, "primary")
        row.addWidget(self.b_all)
        row.addStretch()
        lay.addLayout(row)
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        lay.addLayout(self.list, 1)

    # ------------------------------------------------------------ Ablauf
    def work(self, job, then=None):
        """job im Hintergrund, then(Ergebnis) im Fenster."""
        def run():
            try:
                result = job()
            except Cancelled:
                return
            except AppError as e:
                text = str(e)
            except Exception as e:  # noqa: BLE001
                text = tr("Unerwarteter Fehler: {name}: {e}", name=type(e).__name__, e=e)
            else:
                text = None
            if self.closing.is_set():
                return
            try:
                if text is not None:
                    self.bus.failed.emit(text)
                elif then:
                    self.bus.done.emit(then, result)
            except RuntimeError:               # Fenster inzwischen geschlossen
                pass
        threading.Thread(target=run, daemon=True).start()

    def call(self, cmd, arg=None, then=None):
        self.error.hide()
        self.work(lambda: self.helper.ask(cmd, arg), then)

    def show_error(self, text):
        self.busy = False
        self.show_problem(text)
        if not self.state.get("boot"):
            self.b_start.setEnabled(True)
            self.start_state.setText("")

    def show_problem(self, text):
        self.error_text.setText(text)
        self.error.setFixedHeight(min(150, self.error_text.heightForWidth(self.pages.width() - 24)))
        self.error.show()

    def go(self, index):
        self.pages.setCurrentIndex(index)
        self.step.setText(tr("Schritt {number} von {count}", number=index + 1, count=len(STEPS)))
        self.head.setText(STEPS[index])
        self.error.hide()
        if index == 2 and not self.device_id:
            self.call("device_id", then=self.show_id)
        if index == 3 and not self.rows:
            self.work(self.find_apps, self.show_apps)
        self.refresh()

    def next(self):
        if self.pages.currentIndex() == len(STEPS) - 1:
            return self.accept()
        self.go(self.pages.currentIndex() + 1)

    def start(self):
        self.b_start.setEnabled(False)
        self.error.hide()
        self.start_state.setText(tr("Android startet. Beim ersten Mal kann das ein paar Minuten dauern …"))
        self.work(self.boot, self.started)

    def boot(self):
        self.helper.open()                     # zuerst die Passwortabfrage
        self.android.start(self.closing.is_set)
        state = self.helper.ask("status")
        while not state["boot"]:
            time.sleep(1)
            state = self.helper.ask("status")
        self.helper.language(self.cfg)
        self.helper.ask("prepare", keyboard_layout()[0])
        if not state["play"]:
            raise AppError(tr("Dieses Waydroid-Image enthält keinen Play Store. Es muss mit Google-Diensten (GAPPS) "
                           "eingerichtet sein."))
        self.helper.clean(self.cfg.remove, self.helper.ask("status").get("apps", {}), self.cfg.removed)
        state = self.helper.ask("status")      # neu lesen: "prepare" hat die Ersteinrichtung beendet
        for _ in range(10):                    # kurz nach dem Start kennt Android seine Konten evtl. noch nicht
            if state.get("accounts") or not self.cfg.play_ready() or self.closing.is_set():
                break
            time.sleep(1)
            state = self.helper.ask("status")
        return state

    def sign_in(self):
        self.call("add_account", then=lambda _: self.show_android())

    def show_android(self):
        self.player.open("Android", self.size_px, False, self.screen(), loading=False)
        self.awaiting = 5                      # im Ruhezustand zeichnet Android erst nach einem Anstoss
        self.nudge()

    def nudge(self):
        if self.closing.is_set() or not self.awaiting or not self.player.window.isVisible():
            return
        self.awaiting -= 1
        if self.player.has_picture() and self.awaiting < 4:
            return
        self.call("repaint", then=lambda _: QTimer.singleShot(500, self.nudge))

    def started(self, state):
        self.set_state(state)
        self.timer.start()
        if state.get("accounts") and any(state["apps"].values()):      # der Play Store hat schon installiert
            self.ready.show()
            return self.go(3)
        if state.get("accounts"):
            self.show_android()
            return self.go(2)
        self.go(1)
        self.sign_in()                         # nur noch Konto eingeben, den Rest macht der Assistent

    def poll(self):
        if self.busy:
            return
        self.busy = True
        self.work(lambda: self.helper.ask("status"), self.set_state)

    def set_state(self, state):
        self.busy = False
        if state.get("boot"):                  # waehrend eines Neustarts den letzten Stand behalten
            new = state["accounts"] and not self.state.get("accounts")
            self.state = state
            self.cfg.set_origins(state["apps"])
            if new and self.pages.currentIndex() == 1:
                self.go(2)
                self.raise_()
                self.activateWindow()
        self.refresh()

    def refresh(self):
        s, index = self.state, self.pages.currentIndex()
        account = bool(s.get("accounts"))
        self.b_back.setVisible(index > 0)
        self.b_next.setText((tr("Weiter"), tr("Weiter"), tr("Weiter"), tr("Fertig"))[index])
        self.b_next.setEnabled(bool(s.get("boot")) and (index != 1 or account))
        if s.get("boot"):
            self.start_state.setText(tr("Android läuft."))
            self.b_start.setEnabled(False)
        self.account_text.setText(
            tr("Gib im Android-Fenster dein Google-Konto ein. Alles andere an der Einrichtung hat DartDeck schon "
            "erledigt. Sobald das Konto angemeldet ist, geht es hier von selbst weiter."))
        self.b_account.setEnabled(bool(s.get("boot")))
        self.account_state.setText(tr("✓  Google-Konto angemeldet") if account else tr("Warte auf die Anmeldung …"))
        apps = s.get("apps", {})
        for package, (name, state, button) in self.rows.items():
            offered = self.cfg.offered(package)
            state.setText(tr("✓  Aus dem Play Store installiert") if apps.get(package) else
                          tr("Aus einer Datei installiert. Wechseln kannst du unter „Apps verwalten“.")
                          if package in apps and offered else
                          tr("Aus einer Datei installiert, im Play Store für dein Land nicht verfügbar")
                          if package in apps else
                          tr("Nicht installiert") if offered else tr("Im Play Store für dein Land nicht verfügbar"))
            button.setVisible(package not in apps and offered)
        self.b_all.setEnabled(bool(account and self.missing()))

    # ------------------------------------------------------------ Geraet
    def show_id(self, answer):
        self.device_id = answer["id"]
        self.b_register.setEnabled(bool(self.device_id))
        self.id_text.setText(tr("Gerätekennung: {device_id}", device_id=self.device_id) if self.device_id else
                             tr("Gerätekennung: noch keine vergeben. Bitte ein paar Minuten warten und mit „Zurück“ und "
                             "„Weiter“ erneut versuchen."))

    def register(self):
        QGuiApplication.clipboard().setText(self.device_id)
        QDesktopServices.openUrl(QUrl(waydroid.UNCERTIFIED))
        self.device_state.setText(tr("Kennung kopiert. Weiter im Browser."))

    # ------------------------------------------------------------ Apps
    def find_apps(self):
        apps = finder.dart_apps(self.cfg)
        return apps, finder.play_infos(self.cfg.play_unknown([a[0] for a in apps]))

    def show_apps(self, found):
        apps, infos = found
        self.cfg.set_play(infos)
        for package, name, maker in apps:
            card = ui.card()
            row = QHBoxLayout(card)
            row.setContentsMargins(18, 12, 12, 12)
            row.setSpacing(16)
            text = QVBoxLayout()
            text.setSpacing(4)
            text.addWidget(_label(f"{name}  –  {maker}" if maker else name))
            state = _label("", "muted")
            text.addWidget(state)
            row.addLayout(text, 1)
            button = ui.button(tr("Installieren"), lambda p=package, n=name: self.install([(p, n)]))
            row.addWidget(button)
            self.list.addWidget(card)
            self.rows[package] = (name, state, button)
        self.list.addStretch()
        self.refresh()

    def missing(self):
        """Apps, die der Play Store anbietet und die noch fehlen."""
        have = self.state.get("apps", {})
        return [(p, row[0]) for p, row in self.rows.items() if p not in have and self.cfg.offered(p)]

    def install_all(self):
        self.install(self.missing())

    def install(self, apps):
        self.error.hide()
        self.timer.stop()                      # der Ablauf fragt Android selbst
        d = Wechsel(self.cfg, self.android, self.player, self.size_px, apps, self, self.helper)
        d.finished.connect(lambda _: self.installed(d.result_text))
        d.open()

    def installed(self, problem):
        self.player.hide()
        self.timer.start()
        self.poll()
        if problem:
            self.show_problem(problem)

    def done(self, code):
        self.closing.set()
        self.timer.stop()
        self.helper.close()
        super().done(code)

