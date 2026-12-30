"""Zustand dieses Rechners lesen und umstellen. Gelesen wird immer der echte Zustand, egal wer ihn gesetzt hat."""
import ast
import getpass
import os
import re
import subprocess
import time
from pathlib import Path

from .core import AppError
from .sys_helper import CONF, DOCK_PACKAGE, GDM, GPU_RULE, UNUSED, touchscreens, unused_state, video_swaps
from .sprache import LANGUAGES, tr

AUTOSTART = Path.home() / ".config/autostart/dartdeck.desktop"
LAUNCHER = "/usr/local/bin/dartdeck"
DESKTOP = "start@dartdeck"                     # nach der Anmeldung keine Aktivitaeten-Uebersicht
DOCK = "dash-to-dock@micxgx.gmail.com"         # aus den Paketquellen von Fedora
KEYBOARD = "tastatur@dartdeck"                 # Bildschirmtastatur auch in Chromium
FAVORITE = "dartdeck.desktop"
SESSION, POWER, SHELL = ("org.gnome.desktop.session", "org.gnome.settings-daemon.plugins.power", "org.gnome.shell")
DOCK_SCHEMA = "org.gnome.shell.extensions.dash-to-dock"
A11Y, TOUCH = "org.gnome.desktop.a11y.applications", "org.gnome.desktop.peripherals.touchscreen"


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
        raise AppError(tr("Die Einstellung ließ sich in GNOME nicht ändern."))


WALL = "org.gnome.desktop.background"


def _wall_now():
    keys = ("picture-uri", "picture-uri-dark", "picture-options", "primary-color")
    return {k: _run("gsettings", "get", WALL, k)[1].strip("'") for k in keys}


def set_wallpaper(cfg, path):
    """Bild auf den Schreibtisch legen und merken, was vorher da war; path None = das Vorherige zurueck."""
    now = _wall_now()
    ours = "/dartdeck/hintergrund/" in now["picture-uri"]
    if path is None:
        new = cfg.wallpaper_old if ours else {}            # inzwischen selbst geaendert: nicht anfassen
        cfg.wallpaper_old = {}
    else:
        if not ours:
            cfg.wallpaper_old = now
        uri = path.as_uri()
        new = {"picture-uri": uri, "picture-uri-dark": uri, "picture-options": "zoom", "primary-color": "#0c0f14"}
    cfg.save()
    for key, value in new.items():
        if value != now.get(key):
            _set(WALL, key, value)


def installed(*packages):
    return _run("rpm", "-q", *packages)[0] == 0


# ---------------------------------------------------------------- Zustaende
def performance():
    intel = list(Path("/sys/class/drm").glob("card[0-9]*/gt_RP0_freq_mhz"))
    return "throughput-performance" in _read("/etc/tuned/active_profile").split() and (
        not intel or GPU_RULE.exists())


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


def keyboard():
    """Geht die Bildschirmtastatur auf, wenn man ein Textfeld antippt?"""
    return _run("gsettings", "get", A11Y, "screen-keyboard-enabled")[1] == "true" and KEYBOARD in (_extensions() or [])


def unused():
    """Vorinstallierte Apps, die sich entfernen lassen und noch da sind."""
    have = _run("rpm", "-q", "--qf", "%{NAME}\n", *UNUSED)[1].split("\n")
    kept = unused_state()["kept"]
    return [x for x in UNUSED if x in have and x not in kept]


def desktop():
    """Kommt nach der Anmeldung gleich der Schreibtisch, ohne die Uebersicht?"""
    return DESKTOP in (_extensions() or [])


def pinned():
    return FAVORITE in (_names("favorite-apps") or [])


def dock():
    """Ist das Dock immer zu sehen, auch ausserhalb der Uebersicht?"""
    return DOCK in (_extensions() or []) and installed(DOCK_PACKAGE) and \
        _run("gsettings", "get", DOCK_SCHEMA, "dock-fixed")[1] == "true"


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


def set_keyboard(on):
    _set(A11Y, "screen-keyboard-enabled", "true" if on else "false")
    _extension(KEYBOARD, on)


def waits(extension):
    """True = GNOME kennt die Erweiterung noch nicht; das aendert sich erst mit der naechsten Anmeldung."""
    return _run("gnome-extensions", "info", extension)[0] != 0


def set_desktop(on):
    _extension(DESKTOP, on)


def set_pinned(on):
    """DartDeck als Erstes ins Dock legen oder herausnehmen; alles andere bleibt."""
    names = _names("favorite-apps")
    if names is None:
        raise AppError(tr("Die Einstellung ließ sich in GNOME nicht ändern."))
    if (FAVORITE in names) != on:
        _set(SHELL, "favorite-apps", str([FAVORITE, *names] if on else [x for x in names if x != FAVORITE]))


def set_dock(on, helper, say=lambda text: None):
    """Ergebnis: Hinweis, falls das Dock erst nach der naechsten Anmeldung kommt, sonst ""."""
    if on:
        if not installed(DOCK_PACKAGE):
            helper.ask("dock", None, say)
        _set(DOCK_SCHEMA, "dock-fixed", "true")
    _extension(DOCK, on)
    return tr("Das Dock ist eingeschaltet. Zu sehen ist es nach dem nächsten Neustart.") if on and waits(DOCK) else ""


INPUT = "org.gnome.desktop.input-sources"


def _account():
    return "org.freedesktop.Accounts", f"/org/freedesktop/Accounts/User{os.getuid()}", "org.freedesktop.Accounts.User"


def language_fits(code):
    """Spricht Fedora nach der naechsten Anmeldung diese Sprache? Das Land spielt keine Rolle."""
    own = re.search(r'"(.+)"', _run("busctl", "get-property", *_account(), "Language")[1])
    whole = re.search(r"(?m)^LANG=\"?(\w+)", _read("/etc/locale.conf"))
    return (own or whole or [""] * 2)[1][:2] == code


def set_language(code, helper, say=lambda text: None):
    """Sprache und Tastatur von Fedora umstellen. Die Tastatur gilt sofort, die Sprache ab der naechsten Anmeldung.
    Ergebnis: Hinweis, falls der Teil mit root-Rechten nicht ging, sonst ""."""
    info, note = LANGUAGES[code], ""
    if _run("busctl", "call", *_account(), "SetLanguage", "s", info["locale"])[0]:
        raise AppError(tr("Fedora hat die neue Sprache nicht angenommen."))
    layout = ("xkb", info["keyboard"])
    try:
        sources = ast.literal_eval(_run("gsettings", "get", INPUT, "sources")[1].removeprefix("@a(ss) "))
    except (ValueError, SyntaxError):
        sources = []
    _set(INPUT, "mru-sources", str([layout]))
    _set(INPUT, "sources", str([layout]))
    if others := [s for s in sources if s != layout]:
        time.sleep(1)                      # erst muss GNOME umgeschaltet haben, sonst bleibt die alte Belegung aktiv
        _set(INPUT, "sources", str([layout, *others]))         # bleibt waehlbar, auch auf der Bildschirmtastatur
    folders = Path.home() / ".config/user-dirs.locale"
    if folders.exists():                   # sonst fragt GNOME nach der Anmeldung, ob es „Bilder“ umbenennen soll
        folders.write_text(info["locale"].partition(".")[0])
    try:
        helper.ask("language", code, say)
    except AppError as e:
        note = str(e)
    return note


def _touch_path(device):
    return f"{TOUCH}:/org/gnome/desktop/peripherals/touchscreens/{device}/"


def touch_monitor():
    """[Hersteller, Modell, Seriennummer, Anschluss] des Bildschirms, dem der Touchscreen fest zugeordnet ist, sonst []."""
    for device in touchscreens():
        try:
            value = ast.literal_eval(_run("gsettings", "get", _touch_path(device), "output")[1])
        except (ValueError, SyntaxError):
            continue
        if isinstance(value, list) and any(value):
            return value
    return []


def set_touch_monitor(monitor):
    for device in touchscreens():
        _set(_touch_path(device), "output", str(list(monitor)))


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


def _names(key):
    """Liste aus den Einstellungen von GNOME, None = nicht lesbar."""
    code, text = _run("gsettings", "get", SHELL, key)
    try:
        return None if code else ast.literal_eval(text.removeprefix("@as "))
    except (ValueError, SyntaxError):
        return None


def _extensions():
    return _names("enabled-extensions")


def _extension(name, on):
    """Erweiterung ein- oder austragen; fremde Eintraege bleiben, wie sie sind."""
    names = _extensions()
    if names is not None and (name in names) != on:
        _run("gsettings", "set", SHELL, "enabled-extensions", str([*names, name] if on else [x for x in names if x != name]))
    off = _names("disabled-extensions") or []          # geht in GNOME vor
    if on and name in off:
        _run("gsettings", "set", SHELL, "disabled-extensions", str([x for x in off if x != name]))


def power(action):
    """action: poweroff | reboot"""
    if _run("systemctl", action, timeout=30)[0]:
        raise AppError((tr("Der Rechner ließ sich nicht ausschalten.") if action == "poweroff" else
                        tr("Der Rechner ließ sich nicht neu starten.")) + "\n\n" +
                       tr("Vielleicht ist noch jemand angemeldet oder eine Aktualisierung läuft."))
