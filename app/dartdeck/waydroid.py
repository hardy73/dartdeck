"""Waydroid: Android starten und beenden, Apps bedienen, Root-Helfer ansprechen."""
import json
import os
import re
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import graneye
from .core import INSTALLED, LOGS, AppError, Cancelled, Refused
from .sprache import INFO, incoming, tr

UNCERTIFIED = "https://www.google.com/android/uncertified/"
SUBSURFACE = "persist.waydroid.use_subsurface"   # umgeht Abstuerze des Anzeigedienstes im Image vom Juli 2026
LOCALE = "persist.sys.locale"
BLUETOOTH_PORT = 6211                            # simulierter Funkchip in Waydroid (HCI)
ICONS = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "waydroid/data/icons"


def problem():
    """Grund, warum Waydroid nicht benutzbar ist, sonst ''."""
    if not shutil.which("waydroid"):
        return tr("Android ist noch nicht eingerichtet (Einstellungen → System → Einrichtung öffnen).")
    if not Path("/var/lib/waydroid/waydroid.cfg").exists():
        return tr("Android ist noch nicht eingerichtet (Einstellungen → System → Einrichtung öffnen).")
    return ""


def tool(*args, timeout=30):
    try:
        p = subprocess.run(["waydroid", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as e:
        raise AppError(tr("Waydroid antwortet nicht.")) from e
    return p.stdout.decode(errors="replace").strip()


def status():
    return {k.strip(): v.strip() for k, _, v in (x.partition(":") for x in tool("status").splitlines())}


def parse_apps(text):
    """{Paketname: Name} aus 'waydroid app list'."""
    return {pkg: name for name, pkg in re.findall(r"(?m)^Name: (.*)\npackageName: (\S+)$", text)}


class Android:
    """Die Waydroid-Sitzung im Fenster von DartDeck. Laeuft weiter, bis DartDeck endet."""

    def __init__(self, display):
        self.display, self.proc, self.density = display, None, 240
        self.lock = threading.Lock()
        self.cfg = None                        # fuer die Sprache, siehe _wanted

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def foreign(self):
        """Laeuft Waydroid schon ausserhalb von DartDeck?"""
        s = status()
        return not self.running() and s.get("Session") == "RUNNING" and s.get("Wayland display") != self.display

    def start(self, cancelled=lambda: False):
        with self.lock:
            if self.running():
                return
            if why := problem():
                raise AppError(why)
            for attempt in range(2):
                if status().get("Session") == "RUNNING":      # fremde oder nach einem Absturz verwaiste Sitzung
                    tool("session", "stop", timeout=60)
                graneye.allow(ICONS.parent)
                self._boot(cancelled)
                wrong = self._wrong()
                if attempt or not wrong:
                    break
                for name, value in wrong.items():             # gilt erst nach einem Neustart
                    tool("prop", "set", name, value)
                self._stop()
            if self.cfg and self.cfg.language:
                self.cfg.android_language = self.cfg.language
                self.cfg.save()

    def _wrong(self):
        """Eigenschaften von Android, die noch nicht stimmen. Die Sprache nur einmal nach jeder Umstellung in DartDeck:
        Danach darf man sie in Android auch anders einstellen."""
        want = {SUBSURFACE: "true"}
        if self.cfg and self.cfg.language and self.cfg.android_language != self.cfg.language:
            want[LOCALE] = INFO["android"]

        def now(name):
            return "".join(tool("prop", "get", name).splitlines()[-1:])
        return {k: v for k, v in want.items() if (now(k) or (now("ro.product.locale") if k == LOCALE else "")) != v}

    def _boot(self, cancelled):
        LOGS.mkdir(parents=True, exist_ok=True)
        path = LOGS / "waydroid.log"
        with open(path, "wb") as log:
            self.proc = subprocess.Popen(
                ["waydroid", "session", "start"], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True,
                env={**os.environ, "WAYLAND_DISPLAY": self.display, "GRID_UNIT_PX": str(self.density // 20)})
        minutes = 2 if any(ICONS.glob("*")) else 6           # beim allerersten Start legt Android erst seine Daten an
        deadline = time.monotonic() + minutes * 60
        while "is ready" not in (text := path.read_text(errors="replace")):
            if cancelled():
                self._stop()
                raise Cancelled
            if self.proc.poll() is not None:
                raise AppError(tr("Android ließ sich nicht starten:\n") + text[-500:])
            if time.monotonic() > deadline:
                self._stop()
                raise AppError(tr("Android ist nach {minutes} Minuten nicht hochgefahren.", minutes=minutes))
            time.sleep(0.3)

    def _stop(self):
        try:
            tool("session", "stop", timeout=60)
            if self.proc:
                self.proc.wait(20)
        except (AppError, subprocess.TimeoutExpired):
            if self.proc:
                self.proc.terminate()
        self.proc = None

    def stop(self):
        with self.lock:
            if self.running():
                self._stop()

    def address(self):
        ip = status().get("IP address", "")
        return ip if re.fullmatch(r"\d+(\.\d+){3}", ip) else ""

    @staticmethod
    def apps():
        for _ in range(15):                    # die Abfrage kommt selten einmal leer zurueck; Android hat immer Apps
            out = tool("app", "list")
            if found := parse_apps(out):
                return found
            with open(LOGS / "waydroid.log", "a") as log:
                log.write(f"App-Liste leer: {out[-300:]!r}\n")
            time.sleep(1)
        raise AppError(tr("Android antwortet nicht auf die Frage nach den installierten Apps. "
                       "Bitte DartDeck neu starten."))

    @staticmethod
    def launch(package):
        tool("app", "launch", package)
        Android.show_all()

    @staticmethod
    def cameras(package, nodes):
        """Genau diese Webcams in Android zeigen, [] = keine. Ergebnis: Hat Android sie alle angenommen?"""
        if not INSTALLED and "DARTDECK_WD_ROOT" not in os.environ:
            return False
        helper = Helper("kamera_helper.py")
        try:
            if nodes:
                return helper.ask("show", {"package": package, "cams": nodes})["count"] >= len(nodes)
            helper.ask("hide")
            return True
        except (AppError, OSError):
            return False
        finally:
            helper.close()

    @staticmethod
    def end(package):
        """App in Android wirklich beenden, siehe ende_helper.py. False = ging nicht, dann laeuft sie weiter wie frueher."""
        if not INSTALLED and "DARTDECK_WD_ROOT" not in os.environ:
            return False                       # Arbeitskopie: die Freigabe ohne Passwort gilt nur fuer /opt
        helper = Helper("ende_helper.py")
        try:
            helper.ask("end", package)
            return True
        except (AppError, OSError):
            return False
        finally:
            helper.close()

    @staticmethod
    def boots():
        """Wie oft die Android-Oberflaeche seit dem Start hochgefahren ist ("" = antwortet gerade nicht)."""
        try:
            last = tool("prop", "get", "sys.system_server.start_count", timeout=20).splitlines()[-1:]
        except AppError:
            return ""
        return last[0] if last and last[0].isdigit() else ""

    @staticmethod
    def show_all():
        """Alles zeigen, nicht nur Fenster einer App: sonst fehlen Dialoge und Anmeldeseiten anderer Apps."""
        tool("prop", "set", "waydroid.active_apps", "Waydroid")

    @staticmethod
    def refresh():
        tool("show-full-ui")               # zwingt Android, ein neues Bild zu zeichnen

    @staticmethod
    def remove(package):
        tool("app", "remove", package, timeout=60)


class Helper:
    """Root-Helfer: ein pkexec-Aufruf je Aufgabe, also hoechstens eine Passwortabfrage.
    file: wd_helper.py steuert Android, sys_helper.py richtet den Rechner ein."""

    def __init__(self, file="wd_helper.py"):
        self.proc, self.lock, self.file = None, threading.Lock(), Path(__file__).resolve().with_name(file)

    def open(self):
        if self.proc and self.proc.poll() is None:
            return
        cmd = shlex.split(os.environ.get("DARTDECK_WD_ROOT", "pkexec"))
        # installiert: direkt aufrufen, dann gelten Text und Freigabe aus de.dartdeck.policy
        if cmd != ["pkexec"] or not INSTALLED:
            cmd += ["/usr/bin/python3", "-I"]
        self.proc = subprocess.Popen([*cmd, str(self.file)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True)
        if not self.proc.stdout.readline():
            self.proc = None
            raise Refused(tr("Die Freigabe wurde abgelehnt. Ohne sie kann DartDeck diese Aufgabe nicht erledigen."))

    def ask(self, cmd, arg=None, say=lambda text: None):
        """say(Text) erhaelt Zwischenstaende langer Aufgaben."""
        with self.lock:
            self.open()
            try:
                self.proc.stdin.write(json.dumps({"cmd": cmd, "arg": arg}) + "\n")
                self.proc.stdin.flush()
                while "progress" in (answer := json.loads(self.proc.stdout.readline())):
                    say(incoming(answer["progress"]))
            except (OSError, ValueError) as e:         # leere Zeile = Helfer ist weg
                self.proc = None
                raise AppError(tr("Die Verbindung zum Helfer von DartDeck ist abgebrochen.")) from e
        if not answer.pop("ok"):
            raise AppError(incoming(answer["error"]))
        return answer

    def language(self, cfg):
        """Tastatur in Android einmal nach jeder Umstellung der Sprache anpassen; Android muss laufen."""
        if cfg.language and cfg.android_keyboard != cfg.language:
            self.ask("keyboard", INFO["android_keyboard"])
            cfg.android_keyboard = cfg.language
            cfg.save()

    def clean(self, packages, present, gone):
        """Vorgemerkte Apps entfernen, sonst gilt die alte App als schon installiert und verschwindet spaeter.
        present = Pakete in Android, gone(Paketname) meldet jede erledigte App."""
        for package in list(packages):
            if package in present and "Success" not in self.ask("uninstall", package)["out"]:
                raise AppError(tr("Die vorher entfernte App ließ sich in Android nicht löschen."))
            gone(package)

    def close(self):
        if self.proc:
            try:
                self.proc.stdin.close()        # Helfer endet von selbst
            except OSError:
                pass
            self.proc = None
