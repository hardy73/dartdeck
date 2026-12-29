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

from .core import INSTALLED, LOGS, AppError, Cancelled

UNCERTIFIED = "https://www.google.com/android/uncertified/"
SUBSURFACE = "persist.waydroid.use_subsurface"   # umgeht Abstuerze des Anzeigedienstes im Image vom Juli 2026
BLUETOOTH_PORT = 6211                            # simulierter Funkchip in Waydroid (HCI)
ICONS = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "waydroid/data/icons"


def problem():
    """Grund, warum Waydroid nicht benutzbar ist, sonst ''."""
    if not shutil.which("waydroid"):
        return "Android ist noch nicht eingerichtet (Einstellungen → System → Einrichtung öffnen)."
    if not Path("/var/lib/waydroid/waydroid.cfg").exists():
        return "Android ist noch nicht eingerichtet (Einstellungen → System → Einrichtung öffnen)."
    return ""


def tool(*args, timeout=30):
    try:
        p = subprocess.run(["waydroid", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as e:
        raise AppError("Waydroid antwortet nicht.") from e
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
                self._boot(cancelled)
                if attempt or tool("prop", "get", SUBSURFACE).splitlines()[-1:] == ["true"]:
                    return
                tool("prop", "set", SUBSURFACE, "true")       # gilt erst nach einem Neustart
                self._stop()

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
                raise AppError("Android ließ sich nicht starten:\n" + text[-500:])
            if time.monotonic() > deadline:
                self._stop()
                raise AppError(f"Android ist nach {minutes} Minuten nicht hochgefahren.")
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
        raise AppError("Android antwortet nicht auf die Frage nach den installierten Apps. "
                       "Bitte DartDeck neu starten.")

    @staticmethod
    def launch(package):
        tool("app", "launch", package)
        Android.show_all()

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
            raise AppError("Die Freigabe wurde abgelehnt. Ohne sie kann DartDeck diese Aufgabe nicht erledigen.")

    def ask(self, cmd, arg=None, say=lambda text: None):
        """say(Text) erhaelt Zwischenstaende langer Aufgaben."""
        with self.lock:
            self.open()
            try:
                self.proc.stdin.write(json.dumps({"cmd": cmd, "arg": arg}) + "\n")
                self.proc.stdin.flush()
                while "progress" in (answer := json.loads(self.proc.stdout.readline())):
                    say(answer["progress"])
            except (OSError, ValueError) as e:         # leere Zeile = Helfer ist weg
                self.proc = None
                raise AppError("Die Verbindung zum Helfer von DartDeck ist abgebrochen.") from e
        if not answer.pop("ok"):
            raise AppError(answer["error"])
        return answer

    def clean(self, packages, present, gone):
        """Vorgemerkte Apps entfernen, sonst gilt die alte App als schon installiert und verschwindet spaeter.
        present = Pakete in Android, gone(Paketname) meldet jede erledigte App."""
        for package in list(packages):
            if package in present and "Success" not in self.ask("uninstall", package)["out"]:
                raise AppError("Die vorher entfernte App ließ sich in Android nicht löschen.")
            gone(package)

    def close(self):
        if self.proc:
            try:
                self.proc.stdin.close()        # Helfer endet von selbst
            except OSError:
                pass
            self.proc = None
