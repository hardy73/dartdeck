"""Zustand dieses Rechners lesen und umstellen. Gelesen wird immer der echte Zustand, auch wenn ihn SUIT gesetzt hat."""
import ast
import getpass
import re
import subprocess
from pathlib import Path

from .core import AppError
from .sys_helper import CONF, GDM, GPU_RULE, GPU_RULE_SUIT, video_swaps

AUTOSTART = Path.home() / ".config/autostart/dartdeck.desktop"
LAUNCHER = "/usr/local/bin/dartdeck"
EXTENSION = "start@dartdeck"                   # nach der Anmeldung keine Aktivitaeten-Uebersicht vor DartDeck
SAME_EXTENSIONS = ("no-overview@suit", "no-overview@fthx")
SESSION, POWER, SHELL = ("org.gnome.desktop.session", "org.gnome.settings-daemon.plugins.power", "org.gnome.shell")


def _run(*args, timeout=15):
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, check=False)
        return p.returncode, p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def _read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def _set(schema, key, value):
    if _run("gsettings", "set", schema, key, value)[0]:
        raise AppError("Die Einstellung ließ sich in GNOME nicht ändern.")


def installed(*packages):
    return _run("rpm", "-q", *packages)[0] == 0


# ---------------------------------------------------------------- Zustaende
def performance():
    intel = list(Path("/sys/class/drm").glob("card[0-9]*/gt_RP0_freq_mhz"))
    return "throughput-performance" in _read("/etc/tuned/active_profile").split() and (
        not intel or GPU_RULE.exists() or GPU_RULE_SUIT.exists())


def screen():
    """Bleibt der Bildschirm an?"""
    return (_run("gsettings", "get", SESSION, "idle-delay")[1] == "uint32 0"
            and _run("gsettings", "get", POWER, "sleep-inactive-ac-type")[1] == "'nothing'")


def network():
    """Startet der Rechner, ohne auf das Netzwerk zu warten?"""
    return _run("systemctl", "is-enabled", "NetworkManager-wait-online.service")[1] in ("disabled", "masked")


def autologin():
    text = _read(GDM)
    return bool(re.search(r"(?mi)^\s*AutomaticLoginEnable\s*=\s*(true|1)\s*$", text)
                and re.search(rf"(?m)^\s*AutomaticLogin\s*=\s*{re.escape(getpass.getuser())}\s*$", text))


def passwordless():
    return _read(CONF / "ohne-passwort") == getpass.getuser()


def video():
    """Sind die vollstaendigen Videotreiber da (oder hier gar nicht noetig)?"""
    return all(installed(new) for _, new in video_swaps())


def autostart():
    text = _read(AUTOSTART)
    return bool(text) and not re.search(r"(?mi)^(Hidden\s*=\s*true|X-GNOME-Autostart-enabled\s*=\s*false)", text)


# ---------------------------------------------------------------- Umstellen ohne root
def set_screen(on):
    _set(SESSION, "idle-delay", "0" if on else "900")
    _set(POWER, "idle-dim", "false" if on else "true")
    for key in ("sleep-inactive-ac-type", "sleep-inactive-battery-type"):
        _set(POWER, key, "nothing" if on else "suspend")


def idle():
    """Sekunden seit der letzten Eingabe am Rechner; 0, wenn GNOME nicht antwortet."""
    text = _run("gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor", "--object-path",
                "/org/gnome/Mutter/IdleMonitor/Core", "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime", timeout=3)[1]
    m = re.fullmatch(r"\(uint64 (\d+),\)", text)
    return int(m[1]) // 1000 if m else 0


def set_autostart(on):
    if on:
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART.write_text("[Desktop Entry]\nType=Application\nName=DartDeck\n"
                             f"Exec={LAUNCHER}\nIcon=dartdeck\nTerminal=false\n")
    else:
        AUTOSTART.unlink(missing_ok=True)
    _overview(on)


def _overview(skip):
    """Erweiterung fuer GNOME ein- oder austragen; fremde Eintraege bleiben, wie sie sind."""
    code, text = _run("gsettings", "get", SHELL, "enabled-extensions")
    try:
        names = ast.literal_eval(text.removeprefix("@as "))
    except (ValueError, SyntaxError):
        return
    if code or (EXTENSION in names) == skip or skip and any(x in names for x in SAME_EXTENSIONS):
        return
    new = [*names, EXTENSION] if skip else [x for x in names if x != EXTENSION]
    _run("gsettings", "set", SHELL, "enabled-extensions", str(new))


def power(action):
    """action: poweroff | reboot"""
    if _run("systemctl", action, timeout=30)[0]:
        raise AppError("Der Rechner ließ sich nicht " +
                       ("ausschalten." if action == "poweroff" else "neu starten.") +
                       "\n\nVielleicht ist noch jemand angemeldet oder eine Aktualisierung läuft.")
