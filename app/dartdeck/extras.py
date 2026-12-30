"""Erweiterte Einstellungen fuer Android: aufraeumen, die Einstellungen von Android und der Aurora Store."""
import json
import urllib.request

from . import core, waydroid
from .core import AppError
from .sprache import tr

SETTINGS, AURORA = "com.android.settings", "com.aurora.store"
FDROID = "https://f-droid.org/"


def aurora_link():
    """Die von F-Droid empfohlene Fassung. Dort liegt immer die aktuelle, ein fester Link waere bald veraltet."""
    try:
        req = urllib.request.Request(f"{FDROID}api/v1/packages/{AURORA}", headers={"User-Agent": core.UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            return f"{FDROID}repo/{AURORA}_{int(json.load(r)['suggestedVersionCode'])}.apk"
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise AppError(tr("Der Aurora Store ließ sich nicht herunterladen. Prüfe die Internetverbindung.")) from e


def tool(name):
    """(App, Quelle falls sie in Android fehlt) fuer session.Session."""
    if name == "aurora":
        return core.App(AURORA, "Aurora Store"), aurora_link
    return core.App(SETTINGS, tr("Android-Einstellungen")), None


def set_slim(cfg, android, on):
    """Unbenutzte Apps von Android abschalten und dunkles Design an, oder beides zurueck. Startet Android bei Bedarf."""
    if android.foreign():
        raise AppError(tr("Waydroid läuft gerade außerhalb von DartDeck. Bitte beende es zuerst."))
    android.start()
    helper = waydroid.Helper()
    try:
        answer = helper.ask("slim", {"on": on, "night": cfg.android_slim.get("night", "no")})
    finally:
        helper.close()
    cfg.android_slim = {"night": answer["night"]} if on else {}
    cfg.save()
