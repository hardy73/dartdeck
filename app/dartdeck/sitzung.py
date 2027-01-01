"""DartDeck als Desktop: eine eigene Anmeldesitzung, in der es nur DartDeck gibt (system/sitzung). GNOME arbeitet dort
unsichtbar im Hintergrund, systemd startet DartDeck nach einem Absturz neu."""
import os
import subprocess
from pathlib import Path

from .core import DATA, AppError
from .sprache import tr

NAME, NORMAL = "dartdeck", "gnome"
FILE = Path("/usr/local/share/wayland-sessions/dartdeck.desktop")
BUTTONS = "/opt/dartdeck/bin/fensterknoepfe"
AGAIN = "/opt/dartdeck/bin/neu-anmelden"
LEAVE = 77                                 # Rueckgabe an systemd: nicht wieder starten, siehe dartdeck-sitzung.service
ACTIVE = os.environ.get("DARTDECK_SITZUNG") == "1"
ACCOUNT = ("org.freedesktop.Accounts", f"/org/freedesktop/Accounts/User{os.getuid()}")


def _run(*args, timeout=15):
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, check=False)
        return p.returncode, p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def double():
    """Der Autostart von GNOME ruft DartDeck in der eigenen Sitzung ein zweites Mal auf."""
    return not ACTIVE and os.environ.get("XDG_SESSION_DESKTOP") == NAME and bool(os.environ.get("INVOCATION_ID"))


def chosen():
    """Kommt bei der naechsten Anmeldung DartDeck?"""
    return _run("busctl", "--system", "get-property", *ACCOUNT, "org.freedesktop.Accounts.User", "Session")[1] == f's "{NAME}"'


def choose(on):
    if on and not FILE.exists():
        raise AppError(tr("Die DartDeck-Sitzung fehlt auf diesem Rechner. Bitte installiere DartDeck neu."))
    _run("systemctl", "--user", "daemon-reload")
    if _run("busctl", "--system", "call", *ACCOUNT, "org.freedesktop.Accounts.User", "SetSession", "s", NAME if on else NORMAL)[0]:
        raise AppError(tr("Der Desktop ließ sich nicht umstellen."))


def again():
    """Sitzung beenden und neu anmelden."""
    if _run("pkexec", AGAIN)[0]:
        raise AppError(tr("Der Desktop ließ sich nicht wechseln. Starte den Rechner neu."))


def buttons_back():
    """Auf dem normalen Schreibtisch: Hat ein Stromausfall die DartDeck-Sitzung beendet, fehlen den Fenstern noch Knoepfe."""
    if not ACTIVE and (DATA / "fensterknoepfe").exists():
        _run(BUTTONS, "zurueck")


# ---------------------------------------------------------------- Kneipenmodus: Fenster der Verwaltung
def terminal_busy(proc=Path("/proc")):
    """Laeuft im Terminal gerade ein Befehl? Dann hat die Shell von ptyxis ein Kind."""
    names, children = {}, {}
    for f in proc.glob("[0-9]*/stat"):
        try:
            head, _, rest = f.read_text(errors="replace").rpartition(")")
            pid, _, name = head.partition(" (")
            names[pid] = name
            children.setdefault(rest.split()[1], []).append(pid)
        except (OSError, IndexError):          # gerade beendet
            continue
    return any(children.get(shell) for agent, name in names.items() if name == "ptyxis-agent" for shell in children.get(agent, []))


def close_tools():
    """Beim Sperren: Terminal und Einstellungen von Fedora duerfen nicht vor den Gaesten stehen bleiben."""
    for args in (("-x", "ptyxis"), ("-x", "kgx"), ("-f", "^(/usr/bin/)?gnome-(control-center|system-monitor|terminal)( |$)")):
        _run("pkill", "-u", str(os.getuid()), *args)
