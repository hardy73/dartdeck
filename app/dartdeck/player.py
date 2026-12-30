"""Android-Fenster: laedt fenster.qml und haelt es fuer die ganze Laufzeit von DartDeck bereit."""
import ast
import os
import subprocess
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QProcess, QSize, QUrl, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow

from .core import AppError
from .sprache import TEXTS, tr

DISPLAY = "dartdeck-0"                   # wie socketName in fenster.qml
DENSITIES = (160, 180, 200, 220, 240, 280, 320, 400, 480)


def prepare_environment():
    """Vor QApplication aufrufen."""
    from PySide6.QtCore import QCoreApplication, Qt
    os.environ["QT_WAYLAND_HARDWARE_INTEGRATION"] = "linux-dmabuf-unstable-v1"
    os.environ["QT_WAYLAND_IGNORE_BIND_DISPLAY"] = "1"      # neues Mesa hat eglBindWaylandDisplayWL nicht mehr
    os.environ.setdefault("QT_XCB_GL_INTEGRATION", "xcb_egl")
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)


def keyboard_layout():
    """(Belegung, Variante) der Tastatur, etwa ("de", "nodeadkeys"): Android uebernimmt sie von uns."""
    def run(*cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False).stdout
        except (OSError, subprocess.TimeoutExpired):
            return ""
    for key in ("mru-sources", "sources"):         # GNOME: zuletzt benutzte Belegung, sonst die erste der Liste
        try:
            out = run("gsettings", "get", "org.gnome.desktop.input-sources", key)
            for kind, name in ast.literal_eval(out.removeprefix("@a(ss) ").strip() or "[]"):
                if kind == "xkb":
                    layout, _, variant = name.partition("+")
                    return layout, variant
        except (ValueError, SyntaxError, TypeError):
            continue
    found = {k.strip(): v.strip() for k, _, v in (x.partition(":") for x in run("localectl", "status").splitlines())}
    return found.get("X11 Layout", "").split(",")[0], found.get("X11 Variant", "").split(",")[0]


def text_scale():
    """Schriftvergroesserung von Fedora, 1.0 = normal"""
    try:
        out = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "text-scaling-factor"],
                             capture_output=True, text=True, timeout=5, check=False).stdout
        return min(2.0, max(1.0, float(out)))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 1.0


def display_size(orientation, screen):
    """Android-Aufloesung passend zum Bildschirmformat, laengste Seite max. 1920."""
    long, short = max(screen), min(screen)
    scale = min(1, 1920 / long)
    long, short = int(long * scale) // 8 * 8, int(short * scale) // 8 * 8
    short = max(short, long * 9 // 21 // 8 * 8)
    density = min(DENSITIES, key=lambda d: abs(d - short * 320 / 1080))
    return ((short, long) if orientation == "portrait" else (long, short)), density


class Fingers(QObject):
    """Qt meldet nach jedem Fingertipp an derselben Stelle auch eine schwebende Maus. Android bricht den Tipp dann ab.
    Darum nehmen die Bilder von Android das Schweben nur an, solange wirklich eine Maus benutzt wird."""

    def __init__(self, window):
        super().__init__(window)
        self.scene = next(i for i in window.contentItem().childItems() if i.objectName() == "scene")
        self.touching = False
        window.installEventFilter(self)

    def eventFilter(self, _window, event):
        kind = event.type()
        if kind == QEvent.Type.TouchBegin or (kind == QEvent.Type.MouseMove and self.touching):
            self.touching = kind == QEvent.Type.TouchBegin
            self.hover(self.scene, not self.touching)       # jedes Mal: Android oeffnet staendig neue Bilder
        return False

    def hover(self, item, on):
        for child in item.childItems():
            child.setAcceptHoverEvents(on)
            self.hover(child, on)


class Volume(QObject):
    """Medienlautstaerke von Android fuer den Regler im Menue; Android merkt sie sich selbst. Siehe ton_helper.py."""
    changed = Signal(int)                  # Prozent, -1 = laesst sich gerade nicht stellen

    def __init__(self, parent):
        super().__init__(parent)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ForwardedErrorChannel)
        self.proc.readyReadStandardOutput.connect(self.read)
        self.proc.finished.connect(lambda *_: self.changed.emit(-1))

    def start(self):
        if self.proc.state() == QProcess.NotRunning:
            self.proc.start("/usr/bin/python3", ["-I", str(Path(__file__).with_name("ton_helper.py"))])

    def ask(self, percent):
        """-1 = nur nachsehen"""
        self.start()
        self.proc.write(b"%d\n" % percent if percent >= 0 else b"\n")

    def read(self):
        if lines := bytes(self.proc.readAllStandardOutput()).split():
            self.changed.emit(int(lines[-1]))

    def stop(self):
        self.proc.closeWriteChannel()      # dann endet es von selbst


class Player(QObject):
    close_requested = Signal()
    diagnose = Signal()
    mode_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = QQmlApplicationEngine(self)
        self.problems = []
        self.busy = None                       # Dialog, der Android gerade fernsteuert
        self.engine.warnings.connect(lambda ws: self.problems.extend(w.toString() for w in ws))
        layout, variant = keyboard_layout()
        self.engine.setInitialProperties({"keyboardLayout": layout, "keyboardVariant": variant, "words": TEXTS})
        self.engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("fenster.qml"))))
        if not self.engine.rootObjects():
            raise AppError(tr("Das Android-Fenster lässt sich nicht öffnen:\n") + "\n".join(self.problems[-3:]))
        self.root = self.engine.rootObjects()[0]
        # property("window") kann PySide nicht umwandeln, die Fensterliste schon
        self.window = next(w for w in QGuiApplication.topLevelWindows() if isinstance(w, QQuickWindow)
                           and any(i.objectName() == "scene" for i in w.contentItem().childItems()))
        self.fingers = Fingers(self.window)
        self.root.closeRequested.connect(self.close_requested)
        self.root.diagnoseRequested.connect(self.diagnose)
        self.root.modeChanged.connect(self.mode_changed)
        self.volume = Volume(self)
        self.volume.changed.connect(lambda percent: self.root.setProperty("volume", percent))
        self.root.volumeWanted.connect(self.volume.ask)

    def open(self, title, size, fullscreen, screen, loading=True, bridge=""):
        """bridge = Adresse von DartBridge, dann hat das Menue die Knoepfe fuer Autodarts"""
        self.window.setTitle(title)
        self.window.setScreen(screen)
        for name, value in (("loading", loading), ("fraction", -1.0), ("text", tr("Startet")), ("notice", ""),
                            ("bridge", bridge), ("board", None), ("misses", 0), ("boardGone", False),
                            ("grow", text_scale()),
                            ("fullscreen", fullscreen), ("android", QSize(*size))):
            self.root.setProperty(name, value)
        self.root.present()

    def set_solid(self, percent):
        """Deckkraft des offenen Menues"""
        self.root.setProperty("solid", max(40, min(100, percent)) / 100)

    def set_pub(self, on):
        """Kneipenmodus: kein Weg aus dem Vollbild heraus"""
        self.root.setProperty("pub", on)

    def set_progress(self, text, fraction):
        self.root.setProperty("text", text)
        self.root.setProperty("fraction", fraction)

    def set_ready(self):
        self.root.setProperty("loading", False)
        self.volume.start()

    def set_remote(self, text, can_help=False):
        """Android ist gesperrt und zeigt diesen Schritt; "" = der Benutzer bedient es wieder selbst."""
        self.root.setProperty("remoteHelp", can_help)
        self.root.setProperty("remote", text)

    def notify(self, text):
        self.root.notify(text)

    def has_picture(self):
        return bool(self.root.property("picture"))

    def loading(self):
        return bool(self.root.property("loading"))

    def resume(self):
        """Nach hide() mitten im Spiel wieder zeigen."""
        self.root.present()
        self.volume.start()

    def close_android(self):
        self.root.closeAndroid()

    def hide(self):
        self.window.hide()
        self.volume.stop()
