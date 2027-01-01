"""Eigenes Chromium-Fenster fuer Autodarts und die Browser-Apps: eigenes Profil, damit DartDeck merkt, wann es zugeht."""
import json
import os
import shutil
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from . import autodarts, core
from .sprache import tr

PROFILE = core.DATA / "autodarts-browser"
EXTENSION = Path(__file__).with_name("autodarts_fenster")      # Menue: im Vollbild gibt es sonst keine Knoepfe
EXTENSION_ID = "enndikmfhmcnaldfddghghllodocgjdi"              # folgt aus "key" im manifest.json
MODE = PROFILE / "vollbild"                                    # schreibt HOST, wenn man im Fenster umschaltet
LIST = PROFILE / "erweiterungen.json"                         # was im Browser aus dem Store installiert ist, schreibt HOST
WISH = PROFILE / "erweiterungen-wunsch.json"                  # {Kennung: an}, gilt ab dem naechsten Oeffnen
MANAGE = PROFILE / "erweiterungen-zeigen"                     # gibt es sie, oeffnet sich die Verwaltung des Browsers
LOOK = PROFILE / "brett.json"                                 # Dartboard und Statusanzeige, siehe autodarts_brett.py
HOST = """#!/usr/bin/python3 -I
# Von DartDeck: Chromium startet das fuer das Menue im Autodarts-Fenster. Es merkt sich Vollbild oder Fenster und
# steuert die Wurferkennung auf diesem Rechner (Befehle aus Autodarts 2 und 3) und die Lautstaerke des Systems.
import json, os, re, select, subprocess, sys, urllib.request
MODE, PORTS, LOOK, INSTALLED, CONFIG, PUB = @MODE@, @PORTS@, @LOOK@, @INSTALLED@, @CONFIG@, @PUB@
LIST, WISH, MANAGE = @LIST@, @WISH@, @MANAGE@
DO = {"reset": ("POST", "reset"), "calibrate": ("POST", "config/calibration/auto"), "start": ("PUT", "start")}
direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(port, method, path, wait):
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/{path}", b"" if method != "GET" else None, method=method)
    with direct.open(request, timeout=wait) as r:
        return r.read()


def state(port):
    s = json.loads(call(port, "GET", "state", 2))
    return {"running": s["running"] is True, "status": str(s.get("status", "")), "event": str(s.get("event", ""))}


def board(what):
    for port in PORTS:
        try:
            now = state(port)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        ok = True
        if what in DO:
            try:
                call(port, *DO[what], 60)
                now = state(port)
            except (OSError, ValueError, KeyError, TypeError):
                ok = False
        return {"ok": ok, "state": now}
    return {"ok": False, "state": None}


def volume(percent):       # des Systems, None = nur nachsehen; WirePlumber merkt sie sich fuer jeden Ausgang
    def wpctl(what, *value):
        return subprocess.run(["wpctl", what, "@DEFAULT_AUDIO_SINK@", *value], capture_output=True, text=True, timeout=5)
    try:
        if type(percent) is int:
            wpctl("set-volume", f"{min(100, max(0, percent))}%")
            wpctl("set-mute", "0")
        now = wpctl("get-volume").stdout           # "Volume: 0.40" oder "Volume: 0.40 [MUTED]"
        return {"ok": True, "volume": 0 if "MUTED" in now else min(100, round(float(now.split()[1]) * 100))}
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return {"ok": False, "volume": None}


def solid():               # Deckkraft des Menues in Prozent, aus den Einstellungen von DartDeck
    try:
        return min(100, max(40, int(json.load(open(CONFIG)).get("menu_solid", 100))))
    except (OSError, ValueError, TypeError, AttributeError):
        return 100


def pairing():             # Kopplungscode fuer dartcade, den DartBridge gerade anbietet; "" = keiner noetig
    try:
        base = json.load(open(CONFIG)).get("dartbridge", "http://127.0.0.1:3190").rstrip("/")
        with direct.open(base + "/api/status?part=inputs", timeout=2) as r:
            text = str(json.loads(r.read())["outputs"]["dartcade"])
        code = re.search(r"Kopplungscode (\\w{4}-\\w{4})", text)
        return code[1] if code else ""
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def extensions(have, done):    # Liste merken; Antwort: was DartDeck umgeschaltet haben will
    have = [{"id": str(x["id"]), "name": str(x["name"])[:80], "on": x["on"] is True} for x in have][:200]
    with open(LIST + ".neu", "w") as f:
        json.dump(have, f)
    os.replace(LIST + ".neu", LIST)
    if done:
        try:
            os.unlink(WISH)
        except OSError:
            pass
    try:
        wish = json.load(open(WISH))
    except (OSError, ValueError):
        wish = {}
    try:
        os.unlink(MANAGE)
        return {"wish": wish, "manage": True}
    except OSError:
        return {"wish": wish, "manage": False}


def send(answer):
    answer = json.dumps(answer).encode()
    sys.stdout.buffer.write(len(answer).to_bytes(4, sys.byteorder) + answer)
    sys.stdout.buffer.flush()


def watch():               # bis die Seite zugeht: neues Dartboard und Zustand der Wurferkennung melden
    seen, said = None, None
    while True:
        try:
            now = os.stat(LOOK).st_mtime_ns
        except OSError:
            now = 0
        if now != seen:
            seen, look = now, {}
            try:
                look = json.load(open(LOOK))
            except (OSError, ValueError):
                pass
            send({"css": str(look.get("css", ""))})
        now = {"state": board("state")["state"], "installed": INSTALLED}
        if now != said:
            said = now
            send({"board": now})
        if select.select([sys.stdin], [], [], 1)[0]:
            return


size = int.from_bytes(sys.stdin.buffer.read(4), sys.byteorder)
message = json.loads(sys.stdin.buffer.read(min(size, 1 << 20)))
if "full" in message:
    open(MODE, "w").write("1" if message["full"] is True else "0")
if "watch" in message:
    try:
        watch()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
    sys.exit()
send(extensions(message["extensions"], message.get("done")) if "extensions" in message
     else board(message["board"]) if "board" in message else volume(message["volume"]) if "volume" in message
     else {"solid": solid(), "pub": PUB} if "menu" in message else {"code": pairing()} if "pairing" in message else {"ok": True})
"""
BROWSERS = ("chromium-browser", "chromium", "google-chrome", "brave-browser")


def find():
    return next((path for name in BROWSERS if (path := shutil.which(name))), "")


def drop_stale_lock(profile):
    """Nach Absturz oder Stromausfall bleibt die Sperre liegen, und Chromium startet nicht mehr."""
    try:
        pid = os.readlink(profile / "SingletonLock").rpartition("-")[2]
    except OSError:
        return
    try:
        if any(x in os.readlink(f"/proc/{pid}/exe") for x in ("chrom", "brave")):
            return
    except OSError:
        pass
    for f in profile.glob("Singleton*"):
        f.unlink(missing_ok=True)


OWN = core.DATA / "erweiterungen"          # aus Dateien geladene Erweiterungen, siehe erweiterungen.py


def own_folders():
    """Ordner der eingeschalteten Erweiterungen aus Dateien. Neben ausgeschalteten liegt „Name.aus“."""
    return sorted(m.parent for m in OWN.glob("*/manifest.json") if not Path(f"{m.parent}.aus").exists())


def listen(pub):
    """Chromium sagen, welches Programm die Erweiterung fuer Wurferkennung und Vollbild fragt."""
    MODE.unlink(missing_ok=True)
    host = PROFILE / "melder"
    host.write_text(HOST.replace("@MODE@", repr(str(MODE))).replace("@PORTS@", repr(autodarts.ports()))
                    .replace("@LOOK@", repr(str(LOOK))).replace("@INSTALLED@", repr(bool(autodarts.installed())))
                    .replace("@CONFIG@", repr(str(core.DATA / "config.json"))).replace("@PUB@", repr(bool(pub)))
                    .replace("@LIST@", repr(str(LIST))).replace("@WISH@", repr(str(WISH))).replace("@MANAGE@", repr(str(MANAGE))))
    host.chmod(0o700)
    folder = PROFILE / "NativeMessagingHosts"
    folder.mkdir(exist_ok=True)
    (folder / "de.dartdeck.fenster.json").write_text(json.dumps({
        "name": "de.dartdeck.fenster", "description": "DartDeck", "path": str(host), "type": "stdio",
        "allowed_origins": [f"chrome-extension://{EXTENSION_ID}/"]}))


def chosen():
    """Im Fenster umgeschaltet: True = Vollbild, False = Fenster, None = nicht umgeschaltet"""
    try:
        return MODE.read_text() == "1"
    except OSError:
        return None


def flags(url, full, plain=False):
    """plain = gewoehnliches Browserfenster mit Leiste, um Erweiterungen einzustellen."""
    # --password-store=basic: mit automatischer Anmeldung am Rechner ist der Schluesselbund zu und fragt sonst jedes Mal
    out = [f"--user-data-dir={PROFILE}", "--load-extension=" + ",".join(map(str, [EXTENSION, *own_folders()])), "--password-store=basic", "--no-first-run",
           "--no-default-browser-check", "--disable-session-crashed-bubble", "--noerrdialogs",
           "--check-for-update-interval=31536000"]
    if os.environ.get("WAYLAND_DISPLAY"):
        out.append("--ozone-platform=wayland")
    if plain:
        return out + ["--start-maximized", url]
    out.append("--kiosk" if full else "--window-size=1280,800")
    return out + [f"--app={url}"]


class Browser(QObject):
    closed = Signal(str)                   # "" oder Fehlertext

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.setStandardOutputFile(QProcess.nullDevice())
        self.proc.finished.connect(lambda *_: self.closed.emit(""))
        self.proc.errorOccurred.connect(self.on_error)

    def running(self):
        return self.proc.state() != QProcess.NotRunning

    def open(self, url, full, plain=False, pub=False):
        PROFILE.mkdir(parents=True, exist_ok=True)
        PROFILE.chmod(0o700)               # hier liegt die Anmeldung bei Autodarts
        drop_stale_lock(PROFILE)
        listen(pub)
        self.proc.start(find(), flags(url, full, plain))

    def on_error(self, error):
        if error == QProcess.FailedToStart:    # sonst folgt "finished"
            self.closed.emit(tr("Das Browserfenster ließ sich nicht öffnen."))

    def stop(self):
        self.proc.terminate()
        QTimer.singleShot(5000, self, lambda: self.running() and self.proc.kill())
