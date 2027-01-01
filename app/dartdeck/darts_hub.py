"""darts-hub (github.com/lbormann/darts-hub): fremdes Programm fuer Ansager, LEDs und Anzeigen zu Autodarts. Es steht ohne
Lizenz im Netz, deshalb liefert DartDeck es nicht mit, sondern laedt es auf Wunsch unveraendert vom Entwickler. Danach
haelt es sich selbst aktuell. Einrichten laesst es sich nur in seinem eigenen Fenster."""
import ctypes
import hashlib
import json
import os
import platform
import shutil
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

from . import core
from .core import AppError
from .sprache import tr

NAME = "darts-hub"
FOLDER = core.DATA / "darts-hub"
PROGRAM = FOLDER / "darts-hub"
SETTINGS = FOLDER / "config.json"
RELEASE = "https://api.github.com/repos/lbormann/darts-hub/releases/latest"
SOURCE = "https://github.com/lbormann/darts-hub/releases/download/"
LIMIT = 1 << 30                            # entpackt; 2026 waren es 160 MB
UNIT = "dartdeck-darts-hub"


def installed():
    return PROGRAM.is_file()


def _release():
    """(Adresse, Pruefsumme, Version) der neuesten Fassung fuer diesen Rechner"""
    arch = {"x86_64": "x64", "aarch64": "arm64"}.get(platform.machine(), "")
    request = urllib.request.Request(RELEASE, headers={"User-Agent": core.UA})
    try:
        with urllib.request.urlopen(request, timeout=20) as r:
            data = json.loads(r.read(4 << 20))
        found = next(a for a in data["assets"] if a["name"] == f"darts-hub-linux-{arch}.zip")
        url, digest = found["browser_download_url"], str(found.get("digest") or "")
    except StopIteration as e:
        raise AppError(tr("Für diesen Rechner gibt es darts-hub gerade nicht.")) from e
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise AppError(tr("darts-hub ist gerade nicht erreichbar. Prüfe die Internetverbindung.")) from e
    if not url.startswith(SOURCE) or not digest.startswith("sha256:"):
        raise AppError(tr("Der Download von darts-hub lässt sich nicht prüfen. Es wurde nichts installiert."))
    return url, digest[7:]


def install(say):
    """Laden, pruefen, entpacken. Erst wenn alles stimmt, kommt der Ordner an seinen Platz."""
    say(tr("darts-hub wird geladen …"))
    url, digest = _release()
    core.DATA.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=core.DATA, prefix=".darts-hub-") as tmp:
        pack, new = Path(tmp) / "pack.zip", Path(tmp) / "neu"
        last = [-1]

        def progress(part):
            if part >= 0 and (now := int(part * 20) * 5) != last[0]:
                last[0] = now
                say(tr("darts-hub wird geladen … {percent} %", percent=now))
        core.fetch(url, pack, progress)
        with open(pack, "rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise AppError(tr("Der Download von darts-hub ist beschädigt. Bitte noch einmal versuchen."))
        say(tr("darts-hub wird entpackt …"))
        try:
            with zipfile.ZipFile(pack) as z:
                if sum(i.file_size for i in z.infolist()) > LIMIT:
                    raise AppError(tr("Der Download von darts-hub ist beschädigt. Bitte noch einmal versuchen."))
                z.extractall(new)
        except (zipfile.BadZipFile, OSError) as e:
            raise AppError(tr("darts-hub ließ sich nicht entpacken: {e}", e=e)) from e
        if not (new / NAME).is_file():
            raise AppError(tr("Der Download von darts-hub ist beschädigt. Bitte noch einmal versuchen."))
        for name in (NAME, "update.sh", "config-manager.sh"):
            if (new / name).is_file():
                (new / name).chmod(0o755)
        if FOLDER.exists():                # nur Reste, sonst gaebe es den Knopf nicht
            shutil.rmtree(FOLDER)
        new.rename(FOLDER)


def _pids(everything=False):
    """Laufende Prozesse: das Programm selbst oder auch alles, was es gestartet hat"""
    found = []
    for link in Path("/proc").glob("[0-9]*/exe"):
        try:
            exe = os.readlink(link).removesuffix(" (deleted)")
        except OSError:                    # fremd oder gerade beendet
            continue
        if exe == str(PROGRAM) or everything and exe.startswith(str(FOLDER) + "/"):
            found.append(int(link.parent.name))
    return found


def running():
    return bool(_pids())


def start(quiet=False):
    """Starten. quiet = von selbst mit DartDeck: samt seinen Programmen, und das Fenster bleibt hinter DartDeck."""
    if quiet:
        _with_apps()
    # Ein eigener Bereich: darts-hub ueberlebt einen Neustart von DartDeck und darf sich beim Aktualisieren selbst neu starten
    try:
        subprocess.Popen(["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit={UNIT}-{time.time_ns()}", "--",
                          str(PROGRAM)], cwd=FOLDER, env=os.environ | {"AVALONIA_IM_MODULE": "ibus"}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        raise AppError(tr("darts-hub ließ sich nicht starten: {e}", e=e)) from e
    _arrange(Windows.back if quiet else Windows.front, 45 if quiet else 15)


def _with_apps():
    """Sein eigener Schalter „Start profile on program start“; ohne ihn ginge nur das leere Fenster auf."""
    try:
        data = json.loads(SETTINGS.read_text("utf-8-sig"))
        if data.get("StartProfileOnStart") is False:
            data["StartProfileOnStart"] = True
            tmp = SETTINGS.with_suffix(".neu")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
            tmp.replace(SETTINGS)
    except (OSError, ValueError, AttributeError):
        pass                               # noch nie geoeffnet


def stop():
    """Beenden wie mit dem Kreuz am Fenster, damit es seine Programme selbst schliesst; was bleibt, wird beendet."""
    with Windows() as x:
        for window in x.find():
            x.close(window)
    for hard in (False, True):
        for _ in range(24):
            if not (left := _pids(True)):
                return
            time.sleep(.25)
        for pid in left:
            try:
                os.kill(pid, 9 if hard else 15)
            except OSError:
                pass


def remove():
    stop()
    if FOLDER.is_symlink():
        FOLDER.unlink()
    elif FOLDER.exists():
        shutil.rmtree(FOLDER)


def open_window():
    """Starten oder sein Fenster nach vorn holen; ohne Tastatur kaeme man sonst nicht daran, wenn es hinter DartDeck liegt."""
    if not running():
        return start()
    with Windows() as x:
        for window in x.find():
            x.front(window)


def _arrange(place, seconds):
    """Erst kommt ein Startbild, dann das Fenster: jedes neue einmal an seinen Platz."""
    done, end = set(), time.monotonic() + seconds
    with Windows() as x:
        while time.monotonic() < end:
            for window in x.find():
                if window not in done:
                    done.add(window)
                    place(x, window)
            time.sleep(.3)


# Ein Fenster, das gerade verschwindet, wuerde sonst ganz DartDeck beenden. Gilt fuer das ganze Programm, bleibt also bestehen.
QUIET = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda *_: 0)


class Windows:
    """Fenster von darts-hub. Es laeuft ueber X11, auch unter Wayland; dort darf ein Programm fremde Fenster ordnen."""

    class Message(ctypes.Structure):
        _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                    ("display", ctypes.c_void_p), ("window", ctypes.c_ulong), ("message_type", ctypes.c_ulong),
                    ("format", ctypes.c_int), ("data", ctypes.c_long * 5), ("pad", ctypes.c_long * 24)]

    def __enter__(self):
        self.d = None
        try:
            self.x = x = ctypes.CDLL("libX11.so.6")
        except OSError:
            return self
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = [ctypes.c_void_p], ctypes.c_ulong
        x.XInternAtom.argtypes, x.XInternAtom.restype = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int], ctypes.c_ulong
        x.XGetWindowProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_long, ctypes.c_long,
                                         ctypes.c_int, ctypes.c_ulong] + [ctypes.c_void_p] * 5
        x.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long, ctypes.c_void_p]
        x.XLowerWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x.XMoveWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int]
        x.XTranslateCoordinates.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int, ctypes.c_int] + \
            [ctypes.c_void_p] * 3
        x.XGetClassHint.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
        for f in (x.XFree, x.XSync, x.XCloseDisplay):
            f.argtypes = [ctypes.c_void_p] + ([ctypes.c_int] if f is x.XSync else [])
        x.XSetErrorHandler.argtypes, x.XSetErrorHandler.restype = [ctypes.c_void_p], ctypes.c_void_p
        x.XSetErrorHandler(ctypes.cast(QUIET, ctypes.c_void_p))
        self.d = x.XOpenDisplay(None)
        if self.d:
            self.root = x.XDefaultRootWindow(self.d)
        return self

    def __exit__(self, *_):
        if self.d:
            self.x.XSync(self.d, 0)
            self.x.XCloseDisplay(self.d)

    def _atom(self, name):
        return self.x.XInternAtom(self.d, name.encode(), 0)

    def _numbers(self, window, name):
        kind, size, count, rest, data = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p()
        if self.x.XGetWindowProperty(self.d, window, self._atom(name), 0, 4096, 0, 0, *map(
                ctypes.byref, (kind, size, count, rest, data))) or not data:
            return []
        try:
            return list(ctypes.cast(data, ctypes.POINTER(ctypes.c_ulong))[:count.value]) if size.value == 32 else []
        finally:
            self.x.XFree(data)

    def find(self):
        if not self.d:
            return []
        return [w for w in self._numbers(self.root, "_NET_CLIENT_LIST_STACKING") if self._class(w) == NAME]

    def _class(self, window):
        """Eine Prozessnummer traegt darts-hub nicht ein, nur seinen Namen."""
        names = (ctypes.c_void_p * 2)()
        if not self.x.XGetClassHint(self.d, window, names):
            return ""
        text = ctypes.string_at(names[1]).decode(errors="replace").lower() if names[1] else ""
        for name in filter(None, names):
            self.x.XFree(name)
        return text

    def _send(self, window, name, *data):
        e = self.Message(type=33, send_event=1, display=self.d, window=window, message_type=self._atom(name), format=32)
        e.data[:len(data)] = data
        self.x.XSendEvent(self.d, self.root, 0, 0x180000, ctypes.byref(e))
        self.x.XSync(self.d, 0)

    def front(self, window):
        x, y, other = ctypes.c_int(), ctypes.c_int(), ctypes.c_ulong()
        if self.x.XTranslateCoordinates(self.d, window, self.root, 0, 0, *map(ctypes.byref, (x, y, other))) and y.value < 0:
            self.x.XMoveWindow(self.d, window, x.value, 60)      # die Bildschirmtastatur hat es hochgeschoben
        self._send(window, "_NET_ACTIVE_WINDOW", 2, 0, 0)

    def close(self, window):
        self._send(window, "_NET_CLOSE_WINDOW", 0, 2)

    def back(self, window):
        self.x.XLowerWindow(self.d, window)
        self.x.XSync(self.d, 0)
