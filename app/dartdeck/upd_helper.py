#!/usr/bin/python3 -I
"""Root-Helfer, der DartDeck selbst aktualisiert; laeuft per pkexec, laut de.dartdeck.policy ohne Passwort.

Deshalb nimmt er nichts vom Benutzer an: Er laedt das Paket selbst, prueft die Unterschrift und spielt nur eine
neuere Fassung ein. Zurueck geht es nur zu der Fassung, die installieren.sh beim letzten Update aufgehoben hat.
Nur Standardbibliothek.
"""
import fcntl
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parent
STATE = Path("/var/lib/dartdeck")
SOURCE = "https://github.com/hardy73/dartdeck/releases/latest/download"
BETA = "https://github.com/hardy73/dartdeck/releases/download/beta"   # Release mit dem Tag „beta“, gleich unterschrieben
TEST_SOURCE = Path("/etc/dartdeck/update-quelle")      # andere Adresse fuer Tests, nur root kann sie eintragen
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIDoIIyLQOgb6j1kbsPoeNrhSGzBZQAuSw+Qbi+B0Okh1"
NAME = "dartdeck-update"                               # Zweck der Unterschrift, muss zu paket.sh passen
LIMIT = 100 << 20


class Problem(Exception):
    """Fehler mit einer Meldung fuer den Benutzer."""


def say(text):
    print(json.dumps({"progress": text}), flush=True)


def source():
    try:
        return TEST_SOURCE.read_text().strip().rstrip("/")
    except OSError:
        return SOURCE


def key(text):
    """"4.10.2" -> (4, 10, 2); alles andere ist keine Version."""
    if not re.fullmatch(r"\d{1,4}(\.\d{1,4}){2}", text):
        raise ValueError(f"keine Version: {text[:20]!r}")
    return tuple(map(int, text.split(".")))


def version(folder):
    m = re.search(r'__version__ = "([^"]+)"', (folder / "__init__.py").read_text())
    return m[1] if m else ""


def pick(beta):
    """Quelle der neuesten Fassung: im Beta-Kanal die Beta, wenn es sie gibt und sie neuer ist als die freigegebene.
    Unterschrieben sein muss beides gleich, deshalb darf der Benutzer den Kanal waehlen."""
    if not beta or source() != SOURCE:
        return source()
    try:
        new = key(json.loads(get("dartdeck.json", 100_000, BETA))["version"])
        old = key(json.loads(get("dartdeck.json", 100_000, SOURCE))["version"])
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return SOURCE
    return BETA if new > old else SOURCE


def get(name, limit=LIMIT, base=None):
    req = urllib.request.Request(f"{base or source()}/{name}", headers={"User-Agent": "DartDeck"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Datei zu groß")
    return data


def signed(data, signature, folder):
    """Stammt das Paket wirklich von uns?"""
    (folder / "erlaubt").write_text(f'{NAME} namespaces="{NAME}" {KEY}\n')
    (folder / "unterschrift").write_bytes(signature)
    return subprocess.run(["/usr/bin/ssh-keygen", "-Y", "verify", "-f", folder / "erlaubt", "-I", NAME, "-n", NAME,
                           "-s", folder / "unterschrift"], input=data, capture_output=True, timeout=30,
                          check=False).returncode == 0


def locked():
    STATE.mkdir(mode=0o755, parents=True, exist_ok=True)
    lock = open(STATE / "update.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        raise Problem("DartDeck wird gerade schon aktualisiert.") from e
    return lock


def older():
    """(Version, Ordner) der neuesten aufgehobenen Fassung, die aelter ist als diese, sonst None."""
    now, found = key(version(APP)), []
    for folder in APP.parents[1].glob("sicherung-*"):
        try:
            v = version(folder / "dartdeck")
            if (folder / ".von-installieren.sh").exists() and key(v) < now:
                found.append((folder.name, v, folder))
        except (OSError, ValueError):
            pass
    return max(found)[1:] if found else None


def back():
    """Programmdateien gegen die aufgehobene Fassung tauschen; die jetzige wird dabei selbst zur Sicherung."""
    lock = locked()
    if not (found := older()):
        raise Problem("Es ist keine ältere Fassung aufgehoben.")
    old, folder = found
    say(f"DartDeck {old} wird geprüft")
    test = ("import importlib, pathlib, dartdeck\n"
            "for f in sorted(pathlib.Path(dartdeck.__file__).parent.glob('*.py')):\n"
            "    if f.stem not in ('__init__', '__main__'):\n"
            "        importlib.import_module('dartdeck.' + f.stem)\n")
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "HOME": "/root", "PYTHONPATH": str(folder),
           "PYTHONDONTWRITEBYTECODE": "1", "QT_QPA_PLATFORM": "offscreen"}
    p = subprocess.run([str(APP.parents[1] / "venv/bin/python"), "-c", test], env=env, cwd="/", capture_output=True,
                       stdin=subprocess.DEVNULL, timeout=120, check=False)
    if p.returncode:
        raise Problem(f"DartDeck {old} läuft hier nicht mehr. DartDeck bleibt auf dem jetzigen Stand.")
    say(f"DartDeck {old} wird eingesetzt")
    keep = APP.parents[1] / time.strftime("sicherung-%Y%m%d-%H%M%S")
    keep.mkdir(mode=0o755)
    (keep / ".von-installieren.sh").touch()
    APP.rename(keep / "dartdeck")
    try:
        (folder / "dartdeck").rename(APP)
    except OSError:
        (keep / "dartdeck").rename(APP)
        raise
    shutil.rmtree(folder)
    subprocess.run(["/usr/sbin/restorecon", "-R", str(APP)], check=False)
    lock.close()
    return {"version": old}


def update(beta=False):
    lock = locked()
    folder = STATE / "update"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(mode=0o700)
    try:
        say("Update wird geladen")
        try:
            base = pick(beta)
            data, signature = get("dartdeck.tar.gz", base=base), get("dartdeck.tar.gz.sig", 10000, base)
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise Problem("Das Update ließ sich nicht laden. Prüfe die Internetverbindung.") from e
        if not signed(data, signature, folder):
            raise Problem("Das Update ist nicht richtig unterschrieben und wurde deshalb nicht installiert.")
        (folder / "paket.tar.gz").write_bytes(data)
        with tarfile.open(folder / "paket.tar.gz") as t:
            t.extractall(folder / "paket", filter="data")
        new, old = version(folder / "paket/app/dartdeck"), version(APP)
        if key(new) <= key(old):
            raise Problem(f"DartDeck {old} ist schon aktuell.")
        say(f"DartDeck {new} wird installiert")
        env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "HOME": "/root"}
        with open(STATE / "update.log", "wb") as log:
            done = subprocess.run(["/usr/bin/bash", str(folder / "paket/installieren.sh"), "update"], env=env, cwd="/",
                                  stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=900,
                                  check=False).returncode == 0
        if not done:
            raise Problem("Das Update ließ sich nicht installieren. DartDeck bleibt auf dem bisherigen Stand.")
        return {"version": new}
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        lock.close()


COMMANDS = {"update": update, "update-beta": lambda: update(True), "back": back}


def main():
    os.umask(0o022)
    print(json.dumps({"ok": True}), flush=True)
    for line in sys.stdin:
        try:
            if (command := COMMANDS.get(json.loads(line)["cmd"])) is None:
                raise Problem("unbekannter Befehl")
            answer = {"ok": True, **command()}
        except Problem as e:
            answer = {"ok": False, "error": str(e)}
        except Exception as e:  # noqa: BLE001    ein toter Helfer sagt niemandem, was los war
            answer = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main()
