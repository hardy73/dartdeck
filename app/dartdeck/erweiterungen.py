"""Browser-Erweiterungen fuer Autodarts: Chromium laedt sie selbst aus dem Chrome Web Store und haelt sie aktuell.

Welche das sind, steht in einer Richtlinie, die nur root schreibt (sys_helper.py). Sie gilt fuer jedes Chromium auf
diesem Rechner, auch ausserhalb von DartDeck.
"""
import json

from .sys_helper import EXTENSIONS, POLICY
from .sprache import tr

TEXT = {"stylus": ("Stylus", tr("Ändert das Aussehen von Webseiten, etwa das Board im Design aus DartBridge.")),
        "layouts": ("Autodarts Layouts", tr("Andere Aufteilungen für die Spielseite von Autodarts.")),
        "tools": ("Tools for Autodarts", tr("Animationen, Ansagen, Caller und weitere Funktionen für Autodarts."))}


def active():
    """{Schluessel: eingeschaltet}"""
    try:
        have = json.loads(POLICY.read_text())["ExtensionSettings"]
    except (OSError, ValueError, KeyError, TypeError):
        have = {}
    return {key: ident in have for key, ident in EXTENSIONS.items()}


def all_active():
    return all(active().values())
