"""Neue Fassungen von DartDeck finden und beim Beenden oder im Leerlauf einspielen. Geprueft und installiert wird
in upd_helper.py; hier wird nur nachgesehen."""
import http.client
import json
import os
import threading
import time
from dataclasses import dataclass

from . import __version__, core, upd_helper, waydroid
from .core import AppError
from .sprache import CODE, tr

EVERY = 12 * 3600                          # so oft nachsehen
AGAIN = 600                                # nach einem Fehlschlag, etwa ohne Netz kurz nach dem Einschalten
WAIT = 24 * 3600                           # ein gescheitertes Update versucht DartDeck von selbst erst dann wieder
LAUNCHER = "/usr/local/bin/dartdeck"


@dataclass
class Offer:
    version: str
    news: str


def look(beta=False):
    """Offer, wenn es eine neuere Fassung gibt, sonst None. AppError ohne Verbindung."""
    try:
        info = json.loads(upd_helper.get("dartdeck.json", 100_000, upd_helper.pick(beta)))
        if upd_helper.key(info["version"]) <= upd_helper.key(__version__):
            return None
        return Offer(info["version"], str(info.get("news_" + CODE) or info.get("news", ""))[:1500])
    except (OSError, http.client.HTTPException) as e:
        raise AppError(tr("Die Updates sind gerade nicht erreichbar. Prüfe die Internetverbindung.")) from e
    except (ValueError, KeyError, TypeError) as e:
        raise AppError(tr("Die Angaben zum Update sind nicht lesbar.")) from e


def allowed(cfg, offer):
    """Darf DartDeck dieses Update von selbst einspielen?"""
    failed = cfg.update_failed
    return bool(offer and core.INSTALLED and cfg.auto_update and not (
        failed.get("version") == offer.version and 0 <= time.time() - failed.get("time", 0) < WAIT))


def previous():
    """Version, zu der man zurueck kann, sonst ""."""
    found = upd_helper.older() if core.INSTALLED else None
    return found[0] if found else ""


def go_back(cfg):
    """Zur aufgehobenen Fassung. Sie soll bleiben, deshalb sucht DartDeck danach nicht mehr von selbst nach Updates."""
    problem = work(tr("DartDeck wird zurückgesetzt"), "back")
    if not problem:
        cfg.auto_update = False
        cfg.save()
    return problem


def install(cfg, offer):
    """Neue Fassung einspielen. "" oder Fehlertext."""
    problem = work(tr("DartDeck wird aktualisiert"), "update-beta" if cfg.beta else "update")
    cfg.update_failed = {"version": offer.version, "time": time.time()} if problem else {}
    cfg.save()
    return problem


def work(title, command):
    """Nach dem Schliessen des Hauptfensters: kleines Fenster zeigen, den Helfer arbeiten lassen. "" oder Fehlertext."""
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

    from . import ui

    class Bridge(QObject):
        said = Signal(str)
        done = Signal(str)

    win, bridge, result = QWidget(), Bridge(), []
    win.setObjectName("root")
    win.setAttribute(Qt.WA_StyledBackground)
    win.setWindowTitle("DartDeck")
    win.setWindowFlag(Qt.WindowCloseButtonHint, False)
    win.setFixedSize(min(560, win.screen().size().width() - 24), 170)
    box = QVBoxLayout(win)
    box.setContentsMargins(32, 28, 32, 28)
    box.addWidget(ui.label(title, "title"))
    text = ui.label(tr("Bitte den Rechner nicht ausschalten."), "muted", wrap=True)
    box.addWidget(text)
    bridge.said.connect(lambda t: text.setText(t + tr(" …\nBitte den Rechner nicht ausschalten.")))
    bridge.done.connect(lambda t: (result.append(t), QApplication.exit()))

    def run():
        helper = waydroid.Helper("upd_helper.py")
        try:
            helper.ask(command, say=bridge.said.emit)
            problem = ""
        except (AppError, OSError) as e:
            problem = str(e)
        helper.close()
        bridge.done.emit(problem)
    threading.Thread(target=run, daemon=True).start()
    win.closeEvent = lambda e: e.ignore()
    win.show()
    while not result:
        QApplication.exec()
    win.hide()
    return result[0]


def restart(env):
    """Die neue Fassung starten; env = Umgebung vor den Anpassungen fuer Android."""
    os.execve(LAUNCHER, [LAUNCHER], env)
