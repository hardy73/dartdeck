"""Apps aus dem Google Play Store installieren oder dorthin wechseln, ohne Zutun des Benutzers."""
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QProgressBar, QVBoxLayout

from . import ui, waydroid
from .core import AppError, Cancelled
from .player import keyboard_layout
from .sprache import tr

RESTORE = tr("Stelle die bisherige App wieder her …")

PAGE = 45                                  # Sekunden, bis die Seite im Play Store stehen muss
INSTALL = 20 * 60                          # grosse Apps auf langsamen Leitungen


class Ablauf(QObject):
    """Arbeitet im Hintergrund. Vor dem Entfernen wird gesichert; geht etwas schief, kommt die alte App zurueck."""
    text = Signal(str, bool)               # Schritt; True = der Benutzer darf eingreifen
    android_wanted = Signal()
    origins = Signal(object)
    blocked = Signal(str)                  # Paketname
    removed = Signal(str)                  # vorgemerkte App ist jetzt wirklich entfernt
    ended = Signal(str)                    # "" = alles erledigt, sonst Fehlertext

    def __init__(self, android, apps, helper=None, remove=()):
        """apps [(Paketname, Name, Titel im Play Store)]; helper = schon freigegebener Helfer, bleibt offen;
        remove = Pakete, die der Benutzer entfernt hat und die in Android noch da sind."""
        super().__init__()
        self.android, self.apps, self.no_account = android, apps, False
        self.remove = list(remove)
        self.own, self.helper, self.stop = helper is None, helper or waydroid.Helper(), threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=False).start()

    def _wait(self, seconds):
        if self.stop.wait(seconds):
            raise Cancelled

    def _run(self):
        ask, problems = self.helper.ask, []
        try:
            self.text.emit(tr("Android startet …"), False)
            self.helper.open()
            self.android.start(self.stop.is_set)
            while not (state := ask("status"))["boot"]:
                self._wait(1)
            if self.own:
                self.helper.language(self.android.cfg)
                ask("prepare", keyboard_layout()[0])
                state = ask("status")
            if not state["accounts"]:
                self.no_account = True
                raise AppError(tr("In Android ist noch kein Google-Konto angemeldet."))
            self._wait(0)
            if self.remove:
                self.text.emit(tr("Entferne die alte App …"), False)
                self.helper.clean(self.remove, state.get("apps", {}), self.removed.emit)
            self.android_wanted.emit()
            for i, (package, name, title) in enumerate(self.apps):
                self.head = name + ("  " + tr("({number} von {count})", number=i + 1, count=len(self.apps)) if len(self.apps) > 1 else "") + "\n"
                if problem := self._one(package, title, ask("status").get("apps", {})):
                    problems.append(f"{name}: {problem}" if len(self.apps) > 1 else problem)
                    if self.stop.is_set():
                        break
        except Cancelled:
            problems.append(tr("Abgebrochen."))
        except AppError as e:
            problems.append(str(e))
        except Exception as e:  # noqa: BLE001
            problems.append(tr("Unerwarteter Fehler: {name}: {e}", name=type(e).__name__, e=e))
        try:
            if self.helper.proc:
                self.origins.emit(ask("status").get("apps"))
        except AppError:
            pass                               # die Uebersicht fragt spaeter wieder
        if self.own:
            self.helper.close()
        self.ended.emit("\n\n".join(problems))

    def _one(self, package, title, apps):
        """Eine App installieren oder wechseln. Ergebnis: "" oder was nicht geklappt hat."""
        ask, removed, result = self.helper.ask, False, ""
        try:
            if apps.get(package):              # ist schon aus dem Play Store
                return ""
            self._say(tr("Suche die App im Play Store …"))
            kind = self._page(package, title, "update", "blocked", "installed" if package in apps else "install")
            if kind == "blocked":
                self.blocked.emit(package)
                raise AppError(tr("Der Play Store bietet diese App für dein Land oder dieses Gerät nicht an. "
                               "Es wurde nichts verändert."))
            if kind == "installed":            # neueste Version ist schon da: nur ein Neuinstallieren wechselt
                self._wait(0)
                self._say(tr("Sichere die bisherige App …"))
                removed = True
                ask("detach", package)
                self._say(tr("Öffne die App im Play Store …"))
                if self._page(package, title, "blocked", "install") == "blocked":
                    self.blocked.emit(package)
                    raise AppError(tr("Der Play Store bietet diese App nicht zum Installieren an."))
                kind = "install"
            self._load(package, title, kind)
            removed = False
            ask("rights", package)
            ask("restore", package)            # die App ist da: raeumt nur noch die Sicherung weg
        except Cancelled:
            result = tr("Abgebrochen.")
        except AppError as e:
            result = str(e)
        except Exception as e:  # noqa: BLE001   # auch dann muss eine entfernte App zurueck
            result = tr("Unerwarteter Fehler: {name}: {e}", name=type(e).__name__, e=e)
        if removed:
            self._say(RESTORE)
            back = ask("restore", package)["done"]
            result += (tr("\n\nDie bisherige App ist wieder da.") if back else
                       tr("\n\nDie bisherige App ließ sich nicht wiederherstellen. Ihre Sicherung liegt noch in "
                       "Android; DartDeck versucht es erneut, sobald du „Play Store einrichten“ öffnest."))
        return result

    def _say(self, text, can_help=False):
        self.text.emit(self.head + text, can_help)

    def _page(self, package, title, *kinds):
        """App-Seite oeffnen und warten, bis einer dieser Knoepfe da ist; der erste in der Liste hat Vorrang."""
        self.helper.ask("play_fresh", package)
        end = time.monotonic() + PAGE
        seen = ""
        while time.monotonic() < end:
            self._wait(2)
            found = self.helper.ask("play_look", title)["buttons"]
            now = next((k for k in kinds if k in found), "")
            if now and now == seen:            # zweimal gleich: die Seite ist fertig geladen
                return now
            seen = now
        raise AppError(tr("Der Play Store hat die Seite der App nicht gezeigt. Prüfe die Internetverbindung und versuche "
                       "es noch einmal."))

    def _load(self, package, title, kind):
        if not self.helper.ask("play_press", {"title": title, "kind": kind})["pressed"]:
            raise AppError(tr("Der Knopf im Play Store war plötzlich weg. Bitte versuche es noch einmal."))
        start = time.monotonic()
        while time.monotonic() < start + INSTALL:
            loaded = self.helper.ask("play_progress")["text"]
            step = (tr("Der Play Store lädt die App herunter: {loaded}", loaded=loaded) if loaded else
                    tr("Der Play Store bereitet vor oder installiert …"))
            late = time.monotonic() > start + 25 and not loaded
            self._say(step + (tr("\nFragt der Play Store etwas? Dann klicke auf „Selbst bedienen“.") if late else ""), late)
            self._wait(1)
            if self.helper.ask("status").get("apps", {}).get(package):
                self._say(tr("Fertig installiert, richte Bluetooth-Rechte ein …"))
                return
        raise AppError(tr("Der Play Store ist nach 20 Minuten nicht fertig geworden."))


class Wechsel(QDialog):
    """Fortschritt fuer eine oder mehrere Apps [(Paketname, Name)]; result_text "" = alles erledigt."""

    def __init__(self, cfg, android, player, size, apps, parent=None, helper=None):
        super().__init__(parent)
        self.cfg, self.player, self.size_px = cfg, player, size
        self.result_text, self.running, self.awaiting = None, True, 0
        self.setWindowTitle("Google Play Store")
        self.setMinimumWidth(min(640, ui.room(self)[0]))
        box = QVBoxLayout(self)
        box.setContentsMargins(32, 28, 32, 24)
        box.setSpacing(18)
        self.label = ui.label(wrap=True)
        self.label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.label.setMinimumHeight(110)       # vier Zeilen: das Fenster soll nicht springen
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        self.b_cancel = ui.button(tr("Abbrechen"), self.reject)
        self.b_cancel.setMinimumWidth(150)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.b_cancel)
        box.addWidget(self.label)
        box.addWidget(bar)
        box.addLayout(row)
        self.job = Ablauf(android, [(p, n, cfg.play[p]["title"]) for p, n in apps], helper, cfg.remove)
        self.job.text.connect(self.show_step)
        self.job.android_wanted.connect(self.show_android)
        self.job.origins.connect(lambda apps: apps is not None and cfg.set_origins(apps))
        self.job.blocked.connect(self.not_offered)
        self.job.removed.connect(cfg.removed)
        self.job.ended.connect(self.on_ended)
        player.busy = self
        self.job.start()

    def show_step(self, text, can_help=False):
        if self.job.stop.is_set() and RESTORE not in text:    # nur noch das Zurueckholen ist wichtig
            return
        self.label.setText(text)
        self.player.set_remote(text, can_help)

    def show_android(self):
        self.player.set_remote(self.label.text())
        self.player.open("Android", self.size_px, False, self.screen(), loading=False)
        self.awaiting = 5                      # im Ruhezustand zeichnet Android erst nach einem Anstoss
        self.nudge()

    def nudge(self):
        if not self.running or not self.awaiting or self.player.has_picture():
            return
        self.awaiting -= 1
        threading.Thread(target=self._repaint, daemon=True).start()
        QTimer.singleShot(1500, self.nudge)

    def _repaint(self):
        try:
            self.job.helper.ask("repaint")
        except AppError:
            pass

    def not_offered(self, package):
        self.cfg.play[package]["ok"] = False
        self.cfg.save()

    def on_ended(self, text):
        self.running, self.result_text = False, text
        self.player.busy = None
        self.player.set_remote("")
        super().reject() if text else self.accept()

    def reject(self):                          # auch Escape und das Schliessen des Fensters
        if self.running:
            self.b_cancel.setEnabled(False)
            self.show_step(tr("Wird abgebrochen …"))
            self.job.stop.set()
        else:
            super().reject()
