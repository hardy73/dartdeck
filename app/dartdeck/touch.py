"""Bedienung mit dem Finger: Schrift, obere Leiste und Fensterknoepfe von GNOME groesser machen.

Alle Groessen in Prozent, 100 = wie von Fedora vorgesehen. Gelesen wird der echte Zustand.
"""
import json
import re
from pathlib import Path

from . import sitzung, system
from .core import DATA, AppError
from .sprache import tr

BAR = "touch@dartdeck"                         # Erweiterung fuer die obere Leiste
FACE, WINDOWS = "org.gnome.desktop.interface", "org.gnome.desktop.wm.preferences"
KEPT = DATA / "fensterknoepfe"                 # von system/sitzung/fensterknoepfe
FILE = Path.home() / ".config/dartdeck/touch.json"
CSS = tuple(Path.home() / f".config/gtk-{n}.0/gtk.css" for n in (3, 4))
START, END = "/* --- DartDeck: Fensterknoepfe --- */", "/* --- DartDeck: Ende --- */"
RANGES = {"text": (100, 150), "bar": (100, 200), "buttons": (100, 200)}
FINGER = {"text": 120, "bar": 160, "buttons": 140}       # Vorschlag fuer Touchscreens


def _saved():
    try:
        data = json.loads(FILE.read_text())
        return {k: int(data[k]) for k in ("bar", "buttons") if k in data}
    except (OSError, ValueError, TypeError):
        return {}


def _save(key, value):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({**_saved(), key: value}))
    tmp.replace(FILE)


def _text(path):
    try:
        return path.read_text()
    except OSError:
        return ""


def _buttons():
    """Knoepfe der Fenster auf dem normalen Schreibtisch; in der DartDeck-Sitzung liegen sie so lange in einer Datei."""
    kept = _text(KEPT).strip() if sitzung.ACTIVE else ""
    return (kept or system._run("gsettings", "get", WINDOWS, "button-layout")[1]).strip("'")


def read():
    """{"text", "bar", "buttons": Prozent, "extra": Minimieren und Maximieren da?}"""
    saved = _saved()
    try:
        text = round(float(system._run("gsettings", "get", FACE, "text-scaling-factor")[1]) * 100)
    except ValueError:
        text = 100
    return {"text": text, "bar": saved.get("bar", 100) if BAR in (system._extensions() or []) else 100,
            "buttons": saved.get("buttons", 100) if START in _text(CSS[1]) else 100,
            "extra": "maximize" in _buttons()}


def panels():
    """Hoehe von oberer Leiste und Dock auf dem Schreibtisch, in Bildpunkten vor der Vergroesserung des Bildschirms"""
    now, shell = read(), "org.gnome.shell.extensions.dash-to-dock"
    top = round(32.3 * now["text"] / 100 * now["bar"] / 100)       # 2,2 Schrifthoehen
    icon = system._run("gsettings", "get", shell, "dash-max-icon-size")[1]
    below = system.dock() and "BOTTOM" in system._run("gsettings", "get", shell, "dock-position")[1]
    return top, int(icon) + 40 if below and icon.isdigit() else 0


def set_text(value):
    system._set(FACE, "text-scaling-factor", str(value / 100))


def set_bar(value):
    """Ergebnis: Hinweis, falls GNOME die Erweiterung erst nach der naechsten Anmeldung kennt, sonst ""."""
    _save("bar", value)
    system._extension(BAR, value > 100)
    return tr("Die obere Leiste ändert sich nach dem nächsten Neustart.") if value > 100 and system.waits(BAR) else ""


def _button_css(version, value):
    f = value / 100
    size = f"  min-width: {round(24 * f)}px;\n  min-height: {round(24 * f)}px;\n"
    if version == 3:                           # GTK 3 kennt keine Symbolgroesse, nur Vergroessern
        return (f"headerbar button.titlebutton,\n.titlebar button.titlebutton {{\n{size}}}\n"
                f"headerbar button.titlebutton image,\n.titlebar button.titlebutton image {{\n"
                f"  -gtk-icon-transform: scale({f});\n}}\n")
    return (f"windowcontrols > button {{\n{size}}}\n"
            f"windowcontrols > button > image {{\n  -gtk-icon-size: {round(16 * f)}px;\n  padding: {round(4 * f)}px;\n}}\n")


def set_buttons(value):
    """Eigener Abschnitt in den gtk.css des Benutzers; alles andere darin bleibt."""
    _save("buttons", value)
    for version, path in zip((3, 4), CSS):
        old = _text(path)
        rest = re.sub(re.escape(START) + ".*?(" + re.escape(END) + r"\n?|\Z)", "", old, flags=re.S).rstrip("\n")
        new = "\n\n".join(x for x in (rest, f"{START}\n{_button_css(version, value)}{END}" if value > 100 else "") if x)
        try:
            if new:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(new + "\n")    # nicht ersetzen: koennte ein Verweis in eine Sicherung sein
            elif old:
                path.unlink()
        except OSError as e:
            raise AppError(tr("Die Fensterknöpfe ließen sich nicht ändern.")) from e
    return ""


def set_extra(on):
    """Minimieren und Maximieren neben dem Schliessen-Knopf; die Seite im Fenster bleibt."""
    now = _buttons()
    left, _, right = now.partition(":")
    sides = [[x for x in side.split(",") if x and x not in ("minimize", "maximize", "close")] for side in (left, right)]
    names = ["minimize", "maximize", "close"] if on else ["close"]
    if "close" in left.split(","):
        sides[0] = [*(reversed(names)), *sides[0]]
    else:
        sides[1] += names
    new = ":".join(",".join(s) for s in sides)
    if sitzung.ACTIVE:
        KEPT.write_text(f"'{new}'\n")
    else:
        system._set(WINDOWS, "button-layout", new)


def finger(say=None):
    """Alles auf die Groessen fuer Touchscreens, ohne Groesseres zu verkleinern."""
    now = read()
    for key, write in (("text", set_text), ("bar", set_bar), ("buttons", set_buttons)):
        if now[key] < FINGER[key]:
            write(FINGER[key])
    set_extra(True)


def is_finger():
    now = read()
    return now["extra"] and all(now[k] >= FINGER[k] for k in FINGER)
