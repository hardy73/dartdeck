#!/usr/bin/python3 -I
"""Root-Helfer, der eine App in Android beendet; laeuft per pkexec, laut de.dartdeck.policy ohne Passwort.

DartDeck zeigt Android als ein Fenster. Schliesst man es, beendet Waydroid nur dieses Fenster, die App laeuft weiter und
haelt zum Beispiel GranEye fest. Weil hier niemand nach dem Passwort gefragt wird, kann dieser Helfer nichts anderes, und
das nur bei Apps, die der Benutzer selbst installiert hat. Nur Standardbibliothek.
"""
import json
import re
import subprocess
import sys

PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+")
ALSO = {"com.android.settings"}                # oeffnet DartDeck selbst, gehoert aber zu Android


def android(*args):
    """Befehl in Android, ohne Shell-Auswertung. stdout ist eine Pipe: waydroid aendert den Besitzer von Dateien."""
    p = subprocess.run(["/usr/bin/waydroid", "shell", "--", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, timeout=15, check=False)
    return p.stdout.decode(errors="replace").replace("\r", "")


def end(name):
    if not isinstance(name, str) or len(name) > 200 or not PACKAGE.fullmatch(name):
        raise ValueError("ungültiger Paketname")
    if name not in ALSO and "package:" + name not in android("pm", "list", "packages", "-3", name).split():
        raise ValueError("keine App des Benutzers")
    android("am", "force-stop", name)


def main():
    print(json.dumps({"ok": True}), flush=True)
    line = sys.stdin.readline(1000)
    try:
        req = json.loads(line)
        if req["cmd"] != "end":
            raise ValueError("unbekannter Befehl")
        end(req["arg"])
        answer = {"ok": True}
    except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as e:
        answer = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main()
