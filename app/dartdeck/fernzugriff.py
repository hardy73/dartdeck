"""Zugriff von anderen Geraeten: Bildschirmfreigabe von GNOME (RDP), SSH und Tailscale."""
import getpass
import json
import os
import re
import secrets
import socket
import subprocess
from pathlib import Path

from . import system
from .core import AppError
from .sprache import tr

UNIT = "gnome-remote-desktop.service"
RDP = "org.gnome.desktop.remote-desktop.rdp"
CERTS = Path.home() / ".local/share/gnome-remote-desktop/certificates"
DROPINS = Path.home() / f".config/systemd/user/{UNIT}.d"
ORDER = "50-dartdeck.conf"
# Beide starten gleichzeitig; ohne diese Reihenfolge findet die Freigabe den Schluesselbund nicht und bricht ab
ORDER_TEXT = ("# Von DartDeck: Die Bildschirmfreigabe liest ihr Passwort aus dem Schluesselbund\n"
              "[Unit]\nWants=oo7-daemon.service\nAfter=oo7-daemon.service\n")
USER = "dartdeck"
LETTERS = "abcdefghijkmnpqrstuvwxyz23456789"        # ohne l, o, 0 und 1: Man tippt es am anderen Geraet ab
SHORTEST = 8                                        # Zeichen eines eigenen Passworts
WELL_KNOWN = ("autodarts",)                         # bekanntes Standardpasswort anderer Einrichtungsprogramme


class NeedPassword(Exception):
    """Der Schluesselbund braucht einmal das Fedora-Passwort; wrong = das eingegebene stimmte nicht."""
    def __init__(self, wrong):
        super().__init__()
        self.wrong = wrong


def _grd(*args, text=None):
    try:
        p = subprocess.run(["grdctl", *args], input=text, capture_output=True, text=True, timeout=30, check=False)
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def _get(key):
    return system._run("gsettings", "get", RDP, key)[1]


def address():
    """Adresse im Heimnetz. Es wird nichts gesendet; das System waehlt nur den Weg."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return socket.gethostname()


def tailscale():
    """"missing" | "off" | "login" | Adresse im Tailscale-Netz"""
    if not os.path.exists("/usr/bin/tailscale"):
        return "missing"
    code, out = system._run("tailscale", "status", "--json")
    try:
        data = json.loads(out)
    except ValueError:
        return "off"
    if data.get("BackendState") == "Running":
        return next(iter(data.get("Self", {}).get("TailscaleIPs") or []), "off")
    return "login" if data.get("BackendState") == "NeedsLogin" else "off"


def outdated():
    """FreeRDP 3.32 haelt die Verbindung mit Microsofts Apps fuer Mac und Android an (FreeRDP #13549, behoben in 3.33)."""
    return system._run("rpm", "-q", "--qf", "%{VERSION}\\n", "freerdp-libs")[1].startswith("3.32.")


def read():
    share = _get("enable") == "true" and system._run("systemctl", "--user", "is-enabled", UNIT)[1] == "enabled"
    return {"share": share, "control": _get("view-only") == "false",
            "ssh": system._run("systemctl", "is-active", "sshd.service")[1] == "active",
            "tailscale": tailscale(), "address": address(),
            "outdated": share and outdated(),
            "broken": share and system._run("systemctl", "--user", "is-active", UNIT)[1] != "active"}


def login():
    """(Benutzer, Passwort) der Bildschirmfreigabe, ("", "") = keine"""
    rdp = _grd("status", "--show-credentials")[1].partition("RDP:")[2].partition("\nVNC:")[0]
    found = [re.search(rf"(?m)^\s*{key}:[ \t]*(.*)$", rdp) for key in ("Username", "Password")]
    values = [m[1].strip() if m else "" for m in found]
    return tuple(values) if all(values) and "(empty)" not in values and "(null)" not in values else ("", "")


def problem(password):
    """Warum sich password nicht als eigenes Passwort eignet, "" = es eignet sich"""
    if len(password) < SHORTEST:
        return tr("Nimm mindestens {count} Zeichen.", count=SHORTEST)
    if password != password.strip() or not password.isprintable():
        return tr("Am Anfang und am Ende darf kein Leerzeichen stehen.")
    if password.lower() in (*WELL_KNOWN, USER, "password", "passwort", "12345678", "123456789") or len(set(password)) < 3:
        return tr("Dieses Passwort ist zu leicht zu erraten.")
    return ""


def new_login(password=""):
    """Eigenes Passwort, sonst ein zufaelliges. Ueber stdin, sonst staende es in der Prozessliste (ohne USER stuerzt grdctl 51 ab)."""
    password = password or "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(3))
    _grd("rdp", "set-credentials", USER, text=password)
    if login() != (USER, password):
        raise AppError(tr("Fedora hat das Passwort für die Bildschirmfreigabe nicht gespeichert."))


def _keyring(typed):
    try:
        p = subprocess.run(["/usr/bin/python3", "-I", str(Path(__file__).with_name("schluesselbund.py"))],
                           input=json.dumps({"password": typed}), capture_output=True, text=True, timeout=120, check=False)
        state = json.loads(p.stdout)["state"]
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        state = "failed"
    if state in ("password", "wrong"):
        raise NeedPassword(state == "wrong")
    if state != "ok":
        raise AppError(tr("Der Schlüsselbund von Fedora ließ sich nicht einrichten."))


def _certificate(helper):
    paths = [Path(_get(k).strip("'")) for k in ("tls-cert", "tls-key")]
    if all(p.is_file() for p in paths):
        return
    if not os.path.exists("/usr/bin/openssl"):
        helper.ask("openssl")
    CERTS.mkdir(mode=0o700, parents=True, exist_ok=True)
    crt, key = CERTS / "rdp-tls.crt", CERTS / "rdp-tls.key"
    if system._run("openssl", "req", "-new", "-newkey", "rsa:3072", "-days", "3650", "-nodes", "-x509", "-subj", "/CN=DartDeck",
                   "-keyout", str(key), "-out", str(crt), timeout=60)[0]:
        raise AppError(tr("Die Bildschirmfreigabe ließ sich nicht einrichten."))
    key.chmod(0o600)
    _grd("rdp", "set-tls-key", str(key))
    _grd("rdp", "set-tls-cert", str(crt))


def set_share(on, helper, typed="", say=lambda text: None):
    """NeedPassword, falls der Schluesselbund das Fedora-Passwort braucht; dann noch einmal mit typed."""
    if not on:
        _grd("rdp", "disable")
        system._run("systemctl", "--user", "disable", "--now", UNIT, timeout=60)
        return
    if not os.path.exists("/usr/bin/grdctl"):
        raise AppError(tr("Auf diesem Rechner fehlt die Bildschirmfreigabe von GNOME."))
    _keyring(typed)
    _certificate(helper)
    if outdated():
        try:
            helper.ask("freerdp", say=say)
        except AppError:                   # ohne Internet: Andere Programme kommen trotzdem durch, die Karte weist darauf hin
            pass
    if login()[1] in ("", *WELL_KNOWN):
        new_login()
    DROPINS.mkdir(parents=True, exist_ok=True)
    (DROPINS / ORDER).write_text(ORDER_TEXT)
    system._run("systemctl", "--user", "daemon-reload")
    _grd("rdp", "enable")
    system._run("systemctl", "--user", "enable", UNIT)
    system._run("systemctl", "--user", "restart", UNIT, timeout=60)
    if read()["broken"]:
        raise AppError(tr("Die Bildschirmfreigabe ließ sich nicht starten."))


def set_control(on):
    if _grd("rdp", "disable-view-only" if on else "enable-view-only")[0]:
        raise AppError(tr("Die Einstellung ließ sich in GNOME nicht ändern."))


def ssh_command(where):
    return f"ssh {getpass.getuser()}@{where}"
