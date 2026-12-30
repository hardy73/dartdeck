"""Was die Einrichtung erledigt. Jeder Schritt prueft den echten Zustand; deshalb darf man jederzeit abbrechen und
spaeter weitermachen, und fertige Schritte kosten nichts."""
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import autodarts, bridge, core, erweiterungen, sprache, system, touch
from .sys_helper import CONF, PACKAGES, waydroid_config, IMAGE_TIME
from .sprache import tr

FILE = core.DATA / "einrichtung.json"


@dataclass
class Step:
    key: str
    title: str
    done: Callable                             # () -> bool, darf etwas dauern
    run: Callable                              # (Helper, say)
    kind: str = "wahl"                         # pflicht | empfohlen | wahl
    text: str = ""                             # Erklaerung bei der Auswahl


def android_ready():
    rc = Path("/var/lib/waydroid/overlay/vendor/etc/init/dartdeck-video.rc")
    return rc.exists() and Path("/var/lib/waydroid/rootfs").is_dir() and (
        (CONF / "android").exists() or waydroid_config().get("system_datetime") == IMAGE_TIME)


def _root(cmd, arg=None):
    return lambda helper, say: helper.ask(cmd, arg, say)


def _language(helper, say):
    if note := system.set_language(sprache.CODE, helper, say):
        raise core.AppError(note)


STEPS = (
    # zuerst: Bricht spaeter etwas ab, fragt der naechste Versuch nicht noch einmal
    Step("passwordless", tr("Ohne Passwortabfragen"), system.passwordless, _root("passwordless", True), "wahl",
         tr("DartDeck fragt nie nach dem Passwort. Das gilt nur für DartDeck, andere Programme fragen weiterhin.")),
    Step("packages", tr("Programme installieren"), lambda: system.installed(*PACKAGES), _root("packages"), "pflicht"),
    Step("language", tr("Sprache und Tastatur"), lambda: not sprache.chosen() or system.language_fits(sprache.CODE),
         _language, "pflicht"),
    Step("android", tr("Android mit Play Store einrichten"), android_ready, _root("android"), "pflicht"),
    Step("dartbridge", tr("DartBridge einrichten"), bridge.ready, bridge.install, "pflicht"),
    Step("performance", tr("Volle Leistung"), system.performance, _root("performance", True), "empfohlen",
         tr("Der Rechner spart keinen Strom, dafür laufen Apps und Wurferkennung flüssiger.")),
    Step("screen", tr("Bildschirm bleibt an"), system.screen, lambda helper, say: system.set_screen(True), "empfohlen",
         tr("Kein Abdunkeln, keine Sperre und kein Standby, während du spielst.")),
    Step("keyboard", tr("Bildschirmtastatur"), system.keyboard, lambda helper, say: system.set_keyboard(True), "wahl",
         tr("Tippst du mit dem Finger auf ein Textfeld, öffnet sich eine Tastatur. Nur sinnvoll mit einem Touchscreen.")),
    Step("touch", tr("Größer für den Finger"), touch.is_finger, lambda helper, say: touch.finger(), "wahl",
         tr("Schrift, obere Leiste und Fensterknöpfe von Fedora werden größer. Nur sinnvoll mit einem Touchscreen.")),
    Step("desktop", tr("Direkt zum Schreibtisch"), system.desktop, lambda helper, say: system.set_desktop(True), "empfohlen",
         tr("Nach der Anmeldung zeigt Fedora gleich den Schreibtisch statt der Aktivitätenübersicht.")),
    Step("pinned", tr("DartDeck im Dock"), system.pinned, lambda helper, say: system.set_pinned(True), "empfohlen",
         tr("DartDeck steht im Dock an erster Stelle.")),
    Step("dock", tr("Dock immer sichtbar"), system.dock, lambda helper, say: system.set_dock(True, helper, say), "empfohlen",
         tr("Das Dock steht unten auf dem Schreibtisch, nicht nur in der Aktivitätenübersicht. Im Vollbild ist es weg.")),
    Step("network", tr("Schneller starten"), system.network, _root("network", True), "empfohlen",
         tr("Beim Einschalten wartet der Rechner nicht auf das Netzwerk.")),
    Step("video", tr("Videotreiber"), system.video, _root("video"), "empfohlen",
         tr("Der Grafikchip spielt Videos ab, nicht der Prozessor. Kommt aus der Paketquelle RPM Fusion.")),
    Step("autodarts", "Autodarts", autodarts.installed, lambda helper, say: autodarts.install(say), "wahl",
         tr("Automatische Wurferkennung mit Kameras. Nur sinnvoll, wenn du Kameras am Board hast.")),
    Step("extensions", tr("Browser-Erweiterungen für Autodarts"), erweiterungen.all_active,
         _root("extensions", dict.fromkeys(erweiterungen.EXTENSIONS, True)), "wahl",
         tr("Stylus, Autodarts Layouts und Tools for Autodarts, aus dem Chrome Web Store. Sie kommen von anderen Entwicklern "
         "und können mitlesen, was du auf der Spielseite tust.")),
    Step("unused", tr("Unbenutzte Apps entfernen"), lambda: not system.unused(), _root("unused", []), "wahl",
         tr("Entfernt vorinstallierte Programme wie LibreOffice, Firefox, Karten, Kalender und Texteditor. Deine Dateien "
         "bleiben. Zurückholen kannst du sie unter „Einstellungen → System → Dartrechner“.")),
    Step("autologin", tr("Automatische Anmeldung"), system.autologin, _root("autologin", True), "wahl",
         tr("Nach dem Einschalten ist der Rechner sofort spielbereit. Jeder, der ihn einschaltet, kommt an deine Daten.")),
)
BY_KEY = {s.key: s for s in STEPS}


def preset(only_darts):
    """Vorauswahl nach der Art des Rechners."""
    return {s.key for s in STEPS if s.kind == "empfohlen"} | ({"passwordless", "autologin", "unused"} if only_darts else set()) \
        | ({"keyboard", "touch"} if system.touchscreens() else set())


def ready():
    """Ist alles Unverzichtbare da?"""
    return all(s.done() for s in STEPS if s.kind == "pflicht")


def load():
    """{"phase": "auswahl" | "sprache" | "laeuft" | "play" | "fertig", "choice": [...], "only_darts": bool}"""
    try:
        data = json.loads(FILE.read_text())
        return {"phase": str(data["phase"]), "only_darts": bool(data["only_darts"]),
                "choice": [k for k in data["choice"] if k in BY_KEY]}
    except (OSError, ValueError, KeyError, TypeError):
        return {"phase": "", "only_darts": True, "choice": sorted(preset(True))}


def save(phase, choice, only_darts):
    core.DATA.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"phase": phase, "choice": sorted(choice), "only_darts": only_darts}))
    tmp.replace(FILE)
