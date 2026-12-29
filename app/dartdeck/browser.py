"""Eigenes Chromium-Fenster fuer Autodarts: eigenes Profil, damit DartDeck merkt, wann es zugeht."""
import os
import shutil
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from . import core
from .sprache import tr

PROFILE = core.DATA / "autodarts-browser"
EXTENSION = Path(__file__).with_name("autodarts_fenster")      # Knopf zum Beenden: im Vollbild gibt es sonst keinen
BROWSERS = ("chromium-browser", "chromium", "google-chrome", "brave-browser")


def find():
    return next((path for name in BROWSERS if (path := shutil.which(name))), "")


def drop_stale_lock(profile):
    """Nach Absturz oder Stromausfall bleibt die Sperre liegen, und Chromium startet nicht mehr."""
    try:
        pid = os.readlink(profile / "SingletonLock").rpartition("-")[2]
    except OSError:
        return
    try:
        if any(x in os.readlink(f"/proc/{pid}/exe") for x in ("chrom", "brave")):
            return
    except OSError:
        pass
    for f in profile.glob("Singleton*"):
        f.unlink(missing_ok=True)


def flags(url, full, plain=False):
    """plain = gewoehnliches Browserfenster mit Leiste, um Erweiterungen einzustellen."""
    # --password-store=basic: mit automatischer Anmeldung am Rechner ist der Schluesselbund zu und fragt sonst jedes Mal
    out = [f"--user-data-dir={PROFILE}", f"--load-extension={EXTENSION}", "--password-store=basic", "--no-first-run",
           "--no-default-browser-check", "--disable-session-crashed-bubble", "--noerrdialogs",
           "--check-for-update-interval=31536000"]
    if os.environ.get("WAYLAND_DISPLAY"):
        out.append("--ozone-platform=wayland")
    if plain:
        return out + ["--start-maximized", url]
    out.append("--kiosk" if full else "--window-size=1280,800")
    return out + [f"--app={url}"]


class Browser(QObject):
    closed = Signal(str)                   # "" oder Fehlertext

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.setStandardOutputFile(QProcess.nullDevice())
        self.proc.finished.connect(lambda *_: self.closed.emit(""))
        self.proc.errorOccurred.connect(self.on_error)

    def running(self):
        return self.proc.state() != QProcess.NotRunning

    def open(self, url, full, plain=False):
        PROFILE.mkdir(parents=True, exist_ok=True)
        PROFILE.chmod(0o700)               # hier liegt die Anmeldung bei Autodarts
        drop_stale_lock(PROFILE)
        self.proc.start(find(), flags(url, full, plain))

    def on_error(self, error):
        if error == QProcess.FailedToStart:    # sonst folgt "finished"
            self.closed.emit(tr("Das Fenster für Autodarts ließ sich nicht öffnen."))

    def stop(self):
        self.proc.terminate()
        QTimer.singleShot(5000, self, lambda: self.running() and self.proc.kill())
