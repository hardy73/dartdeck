"""Schluesselbund von Fedora (oo7) so einrichten, dass er sich auch nach der automatischen Anmeldung selbst oeffnet.

Ohne das kommt die Bildschirmfreigabe nach dem Einschalten nicht an ihr Passwort. oo7 oeffnet ihn beim Start mit einem
Passwort, das systemd verschluesselt fuer diesen Benutzer aufhebt (ImportCredential in oo7-daemon.service). Eigenes
Skript fuer das Python von Fedora, weil es gi braucht: liest {"password"} von stdin und schreibt {"state"}:
ok | password (Fedora-Passwort noetig) | wrong | failed. Eintraege im Schluesselbund bleiben erhalten.
"""
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

NAME = "oo7.keyring-encryption-password"
FILE = Path.home() / ".config/credstore.encrypted" / NAME
BUS, ROOT = "org.freedesktop.secrets", "/org/freedesktop/secrets"
SERVICE = "org.freedesktop.Secret.Service"
MASTER = "org.gnome.keyring.InternalUnsupportedGuiltRiddenInterface"


def run(*args, text=None):
    return subprocess.run(args, input=text, capture_output=True, text=True, timeout=60, check=False)


def stored():
    if not FILE.is_file():
        return ""
    p = run("systemd-creds", "decrypt", "--user", f"--name={NAME}", str(FILE), "-")
    return p.stdout if p.returncode == 0 else ""


def store(password):
    FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = FILE.with_name(NAME + ".neu")
    tmp.unlink(missing_ok=True)
    p = run("systemd-creds", "encrypt", "--user", f"--name={NAME}", "-", str(tmp), text=password)
    if p.returncode:
        raise OSError(p.stderr.strip())
    tmp.chmod(0o600)
    tmp.replace(FILE)


class Ring:
    def __init__(self):
        from gi.repository import Gio, GLib
        self.GLib, self.error = GLib, GLib.Error
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.session = self.call(ROOT, SERVICE, "OpenSession", GLib.Variant("(sv)", ("plain", GLib.Variant("s", ""))))[1]

    def call(self, path, face, name, args=None):
        return self.bus.call_sync(BUS, path, face, name, args, None, 0, 20000, None).unpack()

    def login(self):
        path = self.call(ROOT, SERVICE, "ReadAlias", self.GLib.Variant("(s)", ("default",)))[0]
        return "" if path == "/" else path

    def locked(self, path):
        return self.call(path, "org.freedesktop.DBus.Properties", "Get",
                         self.GLib.Variant("(ss)", ("org.freedesktop.Secret.Collection", "Locked")))[0]

    def change(self, path, old, new):
        """False = der Schluesselbund hat nicht das Passwort old."""
        try:
            self.call(ROOT, MASTER, "ChangeWithMasterPassword", self.GLib.Variant("(o(oayays)(oayays))", (
                path, *((self.session, b"", x.encode(), "text/plain") for x in (old, new)))))
            return True
        except self.error:
            return False


def opens():
    """Wie beim Einschalten: oo7 neu starten; ist der Schluesselbund danach offen?"""
    if run("systemctl", "--user", "restart", "oo7-daemon.service").returncode:
        return False
    for _ in range(10):
        try:
            ring = Ring()
            if (path := ring.login()) and not ring.locked(path):
                return True
        except Exception:  # noqa: BLE001 - gi meldet eigene Fehler; der Dienst ist evtl. noch nicht so weit
            pass
        time.sleep(0.5)
    return False


def setup(typed):
    if not Path("/usr/libexec/oo7-daemon").exists():
        return "ok"                            # anderer Schluesselbund: nichts daran aendern
    password = stored()
    if password and (ring := Ring()) and (path := ring.login()) and not ring.locked(path):
        return "ok"
    if not password:
        password = secrets.token_urlsafe(24)
    ring = Ring()
    path = ring.login()
    if path and any((Path.home() / ".local/share/keyrings/v1").glob("*.keyring")):
        if not any(ring.change(path, old, password) for old in (password, "", *([typed] if typed else []))):
            return "wrong" if typed else "password"
    store(password)
    return "ok" if opens() else "failed"


if __name__ == "__main__":
    os.umask(0o077)
    print(json.dumps({"state": setup(json.load(sys.stdin).get("password") or "")}))
