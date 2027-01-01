#!/usr/bin/python3 -I
"""Root-Helfer, der Webcams in das laufende Android gibt und wieder herausnimmt; laeuft per pkexec, laut
de.dartdeck.policy ohne Passwort: Der angemeldete Benutzer darf seine Kameras ohnehin benutzen.

Er nimmt nur Kameras an, die per USB angeschlossen sind, und erlaubt den Zugriff nur Apps, die der Benutzer selbst
installiert hat. Nur Standardbibliothek.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+")
SYS = Path("/sys/class/video4linux")
OWNER = "1047:1006"                            # cameraserver:camera in Android; so erkennt der Helfer seine Eintraege
CLEAR = ("for f in /dev/video*; do [ \"$(stat -c %u:%g $f 2>/dev/null)\" = " + OWNER + " ] && rm -f $f; done; ")


def android(*args):
    """Befehl in Android. stdout ist eine Pipe: waydroid aendert den Besitzer von Dateien."""
    p = subprocess.run(["/usr/bin/waydroid", "shell", "--", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, timeout=25, check=False)
    return p.stdout.decode(errors="replace").replace("\r", "")


def device(name):
    """(Name, major, minor), streng geprueft: Daraus wird ein Befehl."""
    if not isinstance(name, str) or not re.fullmatch(r"video\d{1,3}", name):
        raise ValueError("ungültiger Wert")
    v = SYS / name
    try:
        if not ((v / "device").resolve().parent / "idVendor").exists():
            raise ValueError("ungültiger Wert")
        major, minor = map(int, (v / "dev").read_text().split(":"))
    except OSError as e:
        raise ValueError("ungültiger Wert") from e
    return name, major, minor


def show(value):
    """Genau diese Kameras zeigen. Android bemerkt nur neu angelegte Eintraege, die der Kameradienst gleich oeffnen darf."""
    package, cams = value["package"], [device(x) for x in value["cams"][:8]]
    if not isinstance(package, str) or len(package) > 200 or not PACKAGE.fullmatch(package):
        raise ValueError("ungültiger Paketname")
    if "package:" + package not in android("pm", "list", "packages", "-3", package).split():
        raise ValueError("keine App des Benutzers")
    android("pm", "grant", package, "android.permission.CAMERA")
    script = CLEAR + "sleep 1; umask 0; "
    for name, major, minor in cams:
        f = "/dev/" + name                     # umount: Manche Einrichtungen haengen die Kamera des Rechners dort ein
        script += f"rm -f {f} 2>/dev/null || {{ umount {f}; rm -f {f}; }}; mknod -m 666 {f} c {major} {minor}; "
    script += "sleep 1; "
    for name, _, _ in cams:
        script += f"chown {OWNER} /dev/{name}; chmod 660 /dev/{name}; "
    script += ("for i in 1 2 3 4 5 6 7 8; do n=$(dumpsys media.camera | grep -m1 'Number of camera devices' | tr -dc 0-9); "
               f"[ \"${{n:-0}}\" -ge {len(cams)} ] && break; sleep .5; done; echo \"n=${{n:-0}}\"")
    m = re.search(r"n=(\d+)", android("sh", "-c", script))
    return {"count": int(m[1]) if m else 0}


def hide(_):
    android("sh", "-c", CLEAR)
    return {}


def main():
    print(json.dumps({"ok": True}), flush=True)
    try:
        req = json.loads(sys.stdin.readline(4000))
        answer = {"ok": True, **{"show": show, "hide": hide}[req["cmd"]](req.get("arg"))}
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.TimeoutExpired) as e:
        answer = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main()
