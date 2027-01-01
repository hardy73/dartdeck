"""Ablauf einer App: laden, Android starten, installieren, oeffnen, wieder schliessen."""
import queue
import re
import shutil
import tempfile
import threading
import urllib.parse
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import core, webcam
from .core import AppError, Cancelled
from .waydroid import BLUETOOTH_PORT, Helper
from .sprache import tr

REASONS = {
    "INSTALL_FAILED_NO_MATCHING_ABIS": tr("Die App unterstützt den Prozessortyp nicht."),
    "INSTALL_FAILED_UPDATE_INCOMPATIBLE": tr("Die App ist schon mit anderer Signatur installiert. "
        "Bitte zuerst in der Liste entfernen."),
    "INSTALL_FAILED_VERSION_DOWNGRADE": tr("Es ist bereits eine neuere Version installiert."),
    "INSTALL_FAILED_INSUFFICIENT_STORAGE": tr("Zu wenig Speicher in Android."),
    "INSTALL_FAILED_MISSING_SPLIT": tr("Diese APK ist nur ein Teilpaket. Bitte die vollständige "
        "Version (XAPK/APKS) verwenden."),
}


class Session(QObject):
    progress = Signal(str, float)          # Text, Anteil (-1 = unbestimmt)
    ready = Signal()
    notice = Signal(str)
    question = Signal(str, str, str, str)  # Titel, Text, Ja, Nein
    failed = Signal(str)
    finished = Signal()
    installed = Signal(object)             # core.App
    synced = Signal(object)                # {Paketname: Name} in Android

    def __init__(self, cfg, android, source=None, app=None, expect="", tool=False, missing=None):
        super().__init__()
        self.cfg, self.android, self.source, self.app = cfg, android, source, app
        self.expect = expect               # Paketname, den die geladene Datei haben muss
        self.tool = tool                   # Hilfsprogramm statt Dart-App: kein Board, keine Kachel
        self.missing = missing             # liefert den Link, falls die App in Android fehlt
        self.stop_event = threading.Event()
        self.answer = queue.Queue()
        self.picture = threading.Event()   # setzt das Hauptfenster, sobald Android ein Bild liefert
        self.lost = threading.Event()      # das Bild war zwischendurch weg
        self.board = self.opened = False
        self.cams = []                     # diese Webcams sieht Android gerade

    def start(self):
        threading.Thread(target=self._run, daemon=False).start()

    def see(self, picture):
        """Meldet das Hauptfenster laufend: Ist ein Android-Fenster da?"""
        if picture:
            self.picture.set()
        elif self.picture.is_set():
            self.picture.clear()
            self.lost.set()

    def stop(self):
        self.stop_event.set()
        self.answer.put(False)

    # ------------------------------------------------------------ Hilfen
    def check(self):
        if self.stop_event.is_set():
            raise Cancelled

    def wait(self, seconds):
        if self.stop_event.wait(seconds):
            raise Cancelled

    def ask(self, title, text, yes, no):
        self.question.emit(title, text, yes, no)
        if not self.answer.get():
            raise Cancelled

    # ------------------------------------------------------------ Ablauf
    def _run(self):
        try:
            with tempfile.TemporaryDirectory(prefix="dartdeck-", dir=self._workspace()) as tmp:
                package = None
                if self.source:
                    self.progress.emit(tr("Lade App herunter"), -1)
                    package, link = self._load(tmp)
                    old = next((a for a in self.cfg.apps if a.package == package.package), None)
                    self.app = core.App(package.package, package.name, old.orientation if old else "auto",
                                        package.detected, source=link, version=package.version)
                self.check()
                self._start_android()
                if self.missing and self.app.package not in self.android.apps():
                    self.progress.emit(tr("Lade App herunter"), -1)
                    self.source, self.expect = self.missing(), self.app.package
                    package, _ = self._load(tmp)
                if package:
                    self._install(package)
            boots = self._boots_again()        # vor dem Oeffnen: gerade dabei stuerzt Android am ehesten ab
            self._cameras()                    # vor dem Oeffnen: Manche Apps suchen nur beim Start nach einer Kamera
            self._launch()
            self._connect_board()
            self.ready.emit()
            repairs = 0
            while not self.stop_event.wait(1):
                if not self.android.running():
                    raise AppError(tr("Android wurde unerwartet beendet."))
                self._cameras()
                if self.lost.is_set():
                    self.lost.clear()
                    now = self._boots_again()
                    if now != boots:
                        repairs += 1
                        if repairs > 3:
                            raise AppError(tr("Android stürzt immer wieder ab. Bitte DartDeck neu starten."))
                        self._recover()
                    boots = now
        except Cancelled:
            pass
        except AppError as e:
            self.failed.emit(str(e))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(tr("Unerwarteter Fehler: {name}: {e}", name=type(e).__name__, e=e))
        finally:
            if self.board:
                core.dartbridge(self.cfg, {"on": False}, timeout=20)
            if self.cams and self.android.running():
                self.android.cameras(self.app.package, [])
            if self.opened and self.android.running():
                self.android.end(self.app.package)     # sonst laeuft sie unsichtbar weiter und haelt etwa GranEye fest
            self.finished.emit()

    def _cameras(self):
        """Webcams zeigen, wenn der Schalter der App an ist; auch wenn man sie erst waehrend des Spiels ansteckt."""
        want = webcam.find(self.cfg) if not self.tool and self.app.package in self.cfg.cam_apps else []
        if want != self.cams:
            self.cams = want
            if not self.android.cameras(self.app.package, [c.node for c in want]):
                self.notice.emit(tr("Android hat die Webcam nicht angenommen."))

    def _boots_again(self):
        """Startzaehler von Android; wartet, solange die Oberflaeche gerade neu hochfaehrt."""
        for _ in range(30):
            if now := self.android.boots():
                return now
            self.wait(1)
        raise AppError(tr("Android antwortet nicht mehr. Bitte DartDeck neu starten."))

    def _recover(self):
        """Die Android-Oberflaeche ist abgestuerzt und neu gestartet: App und Board wieder verbinden."""
        self.notice.emit(tr("Android wurde neu gestartet. {name} wird wieder geöffnet …", name=self.app.name))
        for _ in range(20):                # die App-Liste ist direkt nach dem Neustart noch unvollstaendig
            self.wait(2)
            if self.app.package in self.android.apps():
                break
        self.wait(3)                       # auch Bluetooth braucht noch einen Moment
        if self.board:
            core.dartbridge(self.cfg, {"on": False}, timeout=20)
        self._launch()
        self._connect_board()
        self.lost.clear()

    def _load(self, tmp):
        """Laedt die App. Bei mehreren Links (Suche) gilt der erste, der wirklich die erwartete App liefert."""
        links = [self.source] if isinstance(self.source, str) else list(self.source)
        errors = []
        for i, link in enumerate(links):
            work = Path(tmp) / str(i)
            work.mkdir()
            try:
                f = core.obtain(link, work, lambda p: self.progress.emit(tr("Lade App herunter"), p),
                                self.stop_event.is_set)
                self.progress.emit(tr("Prüfe App"), -1)
                package = core.analyse(f, work)
                if self.expect and package.package != self.expect:
                    raise AppError(tr("Die geladene Datei ist eine andere App ({package}).", package=package.package))
                return package, link
            except AppError as e:
                errors.append(f"{urllib.parse.urlsplit(link).hostname or tr('Datei')}: {e}")
                shutil.rmtree(work, ignore_errors=True)
                if not self.expect:
                    raise
        raise AppError(tr("Die App ließ sich von keinem Portal automatisch laden.\n"
                       "Öffne unter „Apps verwalten“ bei der App „Info → Webseite öffnen“, lade die Datei dort und wähle sie "
                       "über „Datei wählen …“ aus.\n\n") + "\n".join(errors))

    def _workspace(self):
        core.APKS.mkdir(parents=True, exist_ok=True)
        for old in core.APKS.glob("dartdeck-*"):
            shutil.rmtree(old, ignore_errors=True)
        return core.APKS

    def _start_android(self):
        if not self.android.running():
            if self.android.foreign():
                self.ask(tr("Android läuft schon"), tr("Waydroid läuft gerade außerhalb von DartDeck. Es muss dafür neu "
                         "gestartet werden; offene Android-Apps werden dabei beendet."), tr("Neu starten"), tr("Abbrechen"))
            self.progress.emit(tr("Android startet"), -1)
            self.android.start(self.stop_event.is_set)
        if self.cfg.language and self.cfg.android_keyboard != self.cfg.language:
            helper = Helper()
            try:
                helper.language(self.cfg)
            except AppError as e:
                self.cfg.android_keyboard = self.cfg.language      # nicht bei jedem Start wieder fragen
                self.cfg.save()
                self.notice.emit(tr("Die Tastatur in Android ließ sich nicht umstellen: {e}", e=e))
            finally:
                helper.close()
        self.check()
        for package in list(self.cfg.remove):
            self.android.remove(package)
            self.cfg.remove.remove(package)
            self.cfg.save()
        self.synced.emit(self.android.apps())

    def _install(self, package):
        self.check()
        self.progress.emit(tr("Installiere {name}", name=package.name), -1)
        helper = Helper()
        try:
            answer = helper.ask("install", {"package": package.package, "apks": [str(f) for f in package.apks],
                                            "obbs": [str(f) for f in package.obbs]})
            if self.tool and answer["done"]:
                helper.ask("store_rights")
        finally:
            helper.close()
        if not answer["done"]:
            reason = re.search(r"INSTALL_[A-Z_]+", answer["out"])
            raise AppError(REASONS.get(reason[0] if reason else "", tr("Installation fehlgeschlagen:\n") + answer["out"]))
        if self.tool:
            return
        if package.icon:
            icons = core.DATA / "icons"
            icons.mkdir(exist_ok=True)
            (icons / package.package).write_bytes(package.icon)
            self.app.icon = str(icons / package.package)
        self.installed.emit(self.app)

    def _launch(self):
        self.check()
        self.progress.emit(tr("Öffne {name}", name=self.app.name), -1)
        if self.app.package not in self.android.apps():
            raise AppError(tr("{name} ist in Waydroid nicht installiert. Lade die App unter „Apps verwalten“ "
                           "oder über einen Link.", name=self.app.name))
        for again in range(2):
            self.opened = True
            self.android.launch(self.app.package)
            for attempt in range(3):           # im Ruhezustand zeichnet Android erst nach einem Anstoss
                for _ in range(20):
                    if self.picture.is_set():
                        return
                    self.wait(0.25)
                self.android.refresh()
            # Lief die App noch, hat sie nichts neu zu zeichnen: beenden und frisch oeffnen
            if again or not self.android.end(self.app.package):
                break
        raise AppError(tr("Android läuft, liefert aber kein Bild. Bitte DartDeck neu starten."))

    def _connect_board(self):
        """DartBridge meldet sein Board im simulierten Funkraum von Waydroid an."""
        if self.tool or self.cfg.bt_mode == "off":
            return
        self.progress.emit(tr("Verbinde DartBridge mit Android"), -1)
        state = core.dartbridge(self.cfg, timeout=3)
        if state is None:
            why = tr("DartBridge läuft nicht auf diesem Rechner.")
        elif not state["ok"]:
            why = state["error"]
        elif not state.get("waydroid"):
            why = tr("Dieses DartBridge kennt Waydroid noch nicht. Bitte DartBridge aktualisieren.")
        else:
            self.board = True
            state = core.dartbridge(self.cfg, {"on": True, "host": self.android.address(), "port": BLUETOOTH_PORT,
                                               "package": self.app.package}, timeout=45)
            if state and state["ok"]:
                return
            why = state["error"] if state else tr("DartBridge antwortet nicht.")
        self.check()
        self.notice.emit(tr("Kein virtuelles Board: {why}", why=why))
