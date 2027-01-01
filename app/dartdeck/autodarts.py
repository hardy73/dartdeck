"""Autodarts auf diesem Rechner: installieren, Zustand abfragen."""
import json
import os
import platform
import shutil
import subprocess
import time
import tomllib
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import core
from .core import AppError
from .sprache import tr

PLAY = "https://play.autodarts.com/"
INSTALLER = "https://autodarts.sh"
INDEX = "https://releases.autodarts.com/headless/downloads/latest.stable.json"
ICON = core.DATA / "autodarts.png"
BINARY = Path.home() / ".local/share/autodarts/autodarts"
CONFIG = Path.home() / ".config/autodarts/config.toml"
UNIT = Path.home() / ".config/systemd/user/autodarts.service"
OLD_UNIT = Path("/etc/systemd/system/autodarts.service")       # Autodarts v1 lief als Systemdienst
SERVICE = """# Von DartDeck angelegt
[Unit]
Description=Autodarts (Wurferkennung)
Wants=network-online.target
After=network-online.target

[Service]
Type=notify
WatchdogSec=30
ExecStart=%h/.local/share/autodarts/autodarts run
StateDirectory=autodarts
StateDirectoryMode=0700
Restart=always
RestartSec=5
TimeoutStopSec=20

[Install]
WantedBy=default.target
"""


@dataclass
class Status:
    """Was die Einstellungen anzeigen; Zugangsdaten bleiben in Autodarts."""
    running: bool = False
    account: bool = False                  # ein Board ist angemeldet
    cams: int = 0
    source: str = ""                       # Quelle von DartBridge: autodarts | granboard | "" = unbekannt


def installed():
    return os.access(BINARY, os.X_OK)


def _open(url, timeout):
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=timeout)


def _load(url, timeout):
    """Datei aus dem Netz; Pythons Standardkennung weist der Server von Autodarts ab."""
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "DartDeck"}), timeout=timeout)


def _json(url, timeout=1.0):
    """Antwort eines Dienstes auf diesem Rechner, None = keine."""
    try:
        with _open(url, timeout) as r:
            return json.loads(r.read())
    except (OSError, ValueError):
        return None


def ports():
    try:
        conf = tomllib.loads(CONFIG.read_text())
    except (OSError, ValueError):
        conf = {}
    for part in ("api", "host"):
        if isinstance(section := conf.get(part), dict) and str(section.get("port", "")).isdigit():
            return [int(section["port"])]
    return [3180, 3182]


def board_url():
    """Oberflaeche des Boards (Anmeldung, Kameras, Kalibrierung); "" = Autodarts antwortet nicht."""
    for port in ports():
        if isinstance(_json(f"http://127.0.0.1:{port}/api/config"), dict):
            return f"http://127.0.0.1:{port}/"
    return ""


def status(cfg):
    """Laeuft im Hintergrund."""
    s = Status()
    if url := board_url():
        conf = _json(url + "api/config") or {}
        auth, cam = conf.get("auth") or {}, conf.get("cam") or {}
        s.running = True
        s.account = bool(auth.get("boardId") or auth.get("board_id"))
        s.cams = sum(bool(c) for c in cam.get("devices") or cam.get("cams") or [])
    bridge = _json(cfg.dartbridge.rstrip("/") + "/api/status")
    if isinstance(bridge, dict):
        s.source = str((bridge.get("inputs") or {}).get("source") or "")
    return s


def version():
    """Installierte Version, "" = unbekannt."""
    try:
        out = subprocess.run([BINARY, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             timeout=10, check=False).stdout.strip().lstrip("v")
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out if out[:1].isdigit() and len(out.split()) == 1 else ""


def newest():
    """Neueste stabile Version fuer diesen Rechner, "" = unbekannt."""
    arch = {"x86_64": "linux-amd64", "aarch64": "linux-arm64"}.get(platform.machine(), "")
    try:
        with _load(INDEX, 10) as r:
            return str(json.loads(r.read())["platforms"][arch]["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def load_icon():
    """Symbol der Spielseite einmal holen. True = jetzt neu da."""
    if ICON.exists():
        return False
    try:
        with _load(PLAY + "apple-touch-icon.png", 10) as r:
            data = r.read(1 << 20)
        if not data.startswith(b"\x89PNG"):
            return False
        ICON.parent.mkdir(parents=True, exist_ok=True)
        ICON.write_bytes(data)
        return True
    except OSError:
        return False


def _systemctl(*args):
    try:
        p = subprocess.run(["systemctl", "--user", *args], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=40, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise AppError(tr("Der Autodarts-Dienst ließ sich nicht einrichten: {e}", e=e)) from e
    if p.returncode:
        raise AppError(tr("Der Autodarts-Dienst ließ sich nicht einrichten:\n") + p.stderr.strip()[-400:])


def active():
    """Laeuft der Dienst?"""
    try:
        return subprocess.run(["systemctl", "--user", "is-active", "--quiet", "autodarts.service"], stdin=subprocess.DEVNULL,
                              timeout=10, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def stop():
    """Anhalten, bis jemand start() ruft; die Kameras sind danach frei."""
    _systemctl("stop", "autodarts.service")


def start():
    """Dienst starten und warten, bis Autodarts antwortet."""
    _systemctl("start", "autodarts.service")
    for _ in range(40):
        if board_url():
            return
        time.sleep(.5)
    raise AppError(tr("Autodarts antwortet nicht. Starte den Rechner neu und versuche es noch einmal."))


DO = {"start": ("PUT", "start"), "stop": ("PUT", "stop"), "reset": ("POST", "reset"),
      "calibrate": ("POST", "config/calibration/auto")}


def state():
    """Zustand der Wurferkennung in Kleinbuchstaben: throw | takeout | starting | stopped | calibrating … "" = keine Antwort."""
    for port in ports():
        now = _json(f"http://127.0.0.1:{port}/api/state")
        if isinstance(now, dict) and "running" in now:
            text = str(now.get("status", "")).lower()
            return text if now["running"] is True or text.startswith(("start", "stop", "calib", "error", "offline")) else "stopped"
    return ""


def control(what):
    """Wurferkennung steuern (DO). Laeuft im Hintergrund; Kalibrieren dauert einige Sekunden."""
    url = board_url()
    if not url and what == "start":
        start()                            # der Dienst selbst war aus
        url = board_url()
    if not url:
        raise AppError(tr("Autodarts antwortet nicht. Tippe auf „Start“."))
    method, path = DO[what]
    try:
        with _open(urllib.request.Request(url + "api/" + path, b"", method=method), 60):
            pass
    except (OSError, ValueError) as e:
        raise AppError(tr("Die Kalibrierung hat nicht geklappt. Zieh alle Pfeile, schalte das Licht am Board ein und versuche es "
                          "noch einmal.") if what == "calibrate" else tr("Autodarts hat das nicht angenommen: {e}", e=e)) from e


def install(say):
    """Installieren oder aktualisieren mit dem offiziellen Installer, ohne root; Anmeldung und Kameras bleiben."""
    if OLD_UNIT.exists():
        raise AppError(tr("Hier ist noch ein altes Autodarts (Version 1) als Systemdienst eingerichtet. Bitte entferne es "
                       "zuerst, sonst streiten sich beide um die Kameras."))
    say(tr("Autodarts wird geladen und installiert …"))
    try:
        with _load(INSTALLER, 20) as r:
            script = r.read(4 << 20)
            safe = r.url.startswith("https://")
    except OSError as e:
        raise AppError(tr("Der Installer von Autodarts ist nicht erreichbar. Prüfe die Internetverbindung.")) from e
    if not safe or not script.startswith(b"#!"):
        raise AppError(tr("Unter autodarts.sh liegt gerade kein Installer. Bitte versuche es später noch einmal."))
    # eigene Sitzung: ohne Terminal kann der Installer nicht unbemerkt auf eine Antwort warten
    try:
        p = subprocess.run(["bash", "-s", "--", "--headless", "--stable"], input=script, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=900, check=False, start_new_session=True, cwd=Path.home(),
                           env={k: v for k, v in os.environ.items() if k != "XDG_DATA_HOME"})
    except subprocess.TimeoutExpired as e:
        raise AppError(tr("Der Installer von Autodarts ist nach 15 Minuten nicht fertig geworden.")) from e
    out = p.stdout.decode(errors="replace")
    core.LOGS.mkdir(parents=True, exist_ok=True)
    (core.LOGS / "autodarts.log").write_text(out)
    if p.returncode or not installed():
        raise AppError(tr("Autodarts ließ sich nicht installieren.\n\n") + out.strip()[-500:])
    switch_on(say)


def enabled():
    """Startet der Dienst von selbst?"""
    try:
        return subprocess.run(["systemctl", "--user", "is-enabled", "--quiet", "autodarts.service"], stdin=subprocess.DEVNULL,
                              timeout=10, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def switch_on(say):
    """Dienst einschalten; fehlt Autodarts, wird es vorher installiert."""
    if not installed():
        return install(say)
    say(tr("Autodarts wird gestartet …"))
    if not UNIT.exists():
        UNIT.parent.mkdir(parents=True, exist_ok=True)
        UNIT.write_text(SERVICE)
    _systemctl("daemon-reload")
    _systemctl("enable", "autodarts.service")
    start()


def switch_off():
    """Beenden und nicht mehr von selbst starten; alle Einstellungen bleiben."""
    if UNIT.exists():
        _systemctl("disable", "--now", "autodarts.service")


def delete():
    """Programm, Einstellungen, Anmeldung und Kalibrierung loeschen, wie „--headless --purge“ des Installers, nur ohne
    Internet. Vorher switch_off(). Autodarts Desktop, ein eigenes Programm, bleibt."""
    for name in ("autodarts", "ad"):
        link = Path.home() / ".local/bin" / name
        if link.is_symlink() and link.resolve() == BINARY:
            link.unlink()
    UNIT.unlink(missing_ok=True)
    _systemctl("daemon-reload")
    for folder in (BINARY.parent, CONFIG.parent, Path.home() / ".local/state/autodarts"):
        if folder.is_symlink():
            folder.unlink()
        elif folder.exists():
            shutil.rmtree(folder)
