"""Kameras am Board direkt auslesen (V4L2), fuer „Kameras scharfstellen“. Nur Standardbibliothek.

Autodarts haelt die Kameras fest und laesst sie mit kleinem Bild laufen. Zum Scharfstellen macht es Pause, und DartDeck
nimmt das groesste Bild. Was an den Reglern der Kamera verstellt wird, steht vorher in MARK und kommt danach zurueck."""
import errno
import fcntl
import json
import mmap
import os
import re
import select
import struct
import time
import tomllib
from pathlib import Path

from . import autodarts, core
from .core import AppError
from .sprache import tr

MOST = 4                                   # Kameras
MARK = core.DATA / "kameras.json"          # {"autodarts": bool, "controls": {Geraet: {Regler: Wert}}}, solange umgestellt ist
CALIBRATION = autodarts.CONFIG.with_name("calibration.json")
AUTO, EXPOSURE, GAIN, SHARPNESS = 0x9A0901, 0x9A0902, 0x980913, 0x98091B
PIXELS = 9_000_000                         # mehr Bildpunkte bremsen nur
MJPG = b"MJPG"


def _code(way, number, size):
    return way << 30 | size << 16 | ord("V") << 8 | number


QUERYCTRL, G_CTRL, S_CTRL = _code(3, 36, 68), _code(3, 27, 8), _code(3, 28, 8)
FRAMESIZES, S_FMT, REQBUFS = _code(3, 74, 44), _code(3, 5, 208), _code(3, 8, 20)
QUERYBUF, QBUF, DQBUF = _code(3, 9, 88), _code(3, 15, 88), _code(3, 17, 88)
STREAMON, STREAMOFF = _code(1, 18, 4), _code(1, 19, 4)


def find():
    """[(Kennung wie in Autodarts, /dev/videoN)], hoechstens MOST. Reihenfolge wie in Autodarts, sonst nach Anschluss."""
    here = {}
    for link in sorted(Path("/dev/v4l/by-path").glob("*-video-index0")):
        if "-usbv" not in link.name:       # derselbe Anschluss noch einmal
            here[link.name.removesuffix("-video-index0")] = str(link.resolve())
    cam = {}
    if url := autodarts.board_url():
        cam = (autodarts._json(url + "api/config") or {}).get("cam") or {}
    else:
        try:
            cam = tomllib.loads(autodarts.CONFIG.read_text()).get("cam") or {}
        except (OSError, ValueError):
            pass
    wanted = [str(c) for c in cam.get("devices") or cam.get("cams") or [] if c]
    found = [(c, here[m[1]]) for c in wanted if (m := re.search(r"location=([^&]+)", c)) and m[1] in here]
    return (found or [("location=" + k, v) for k, v in here.items()])[:MOST]


def homography(ident):
    """(Breite, Hoehe, 9 Zahlen): Bildpunkt -> Board, Mitte (500, 500), 2 Punkte je mm. None = nicht kalibriert."""
    try:
        sizes = json.loads(CALIBRATION.read_text())["cameras"][ident]
        for size, value in sizes.items():
            w, h = map(int, size.split("x"))
            matrix = [float(x) for x in value["homography"]]
            if len(matrix) == 9:
                return w, h, matrix
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


# ---------------------------------------------------------------- Pause fuer Autodarts
def _mark():
    try:
        return json.loads(MARK.read_text())
    except (OSError, ValueError):
        return None


def _write(mark):
    core.DATA.mkdir(parents=True, exist_ok=True)
    part = MARK.with_suffix(".neu")
    part.write_text(json.dumps(mark))
    part.replace(MARK)


def pause():
    """Autodarts anhalten, falls es laeuft."""
    active = bool(autodarts.installed()) and autodarts.active()
    _write({"autodarts": active, "controls": {}})
    if active:
        autodarts.stop()


def resume():
    """Regler zuruecksetzen und Autodarts wieder starten. Auch nach einem Absturz, dann beim naechsten Start von DartDeck."""
    if not (mark := _mark()):
        return
    for device, values in (mark.get("controls") or {}).items():
        restore(device, values)
    if mark.get("autodarts"):
        autodarts.start()                  # AppError: Merkzettel bleibt liegen
    MARK.unlink(missing_ok=True)


def recover():
    """Beim Start von DartDeck: aufraeumen, falls es beim Scharfstellen abgebrochen ist."""
    try:
        resume()
    except (AppError, OSError):
        pass                               # „Autodarts laeuft nicht“ steht dann auf der Seite von Autodarts


def restore(device, values):
    try:
        fd = os.open(device, os.O_RDWR | os.O_NONBLOCK)
    except OSError:                        # abgezogen
        return
    try:
        for control, value in sorted(values.items(), key=lambda x: int(x[0]) == AUTO):     # Automatik zuletzt
            _set(fd, int(control), value)
    finally:
        os.close(fd)


def _set(fd, control, value):
    try:
        fcntl.ioctl(fd, S_CTRL, bytearray(struct.pack("Ii", control, value)))
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- Kamera
class Camera:
    """Bilder einer Kamera als JPEG. Benutzen mit „with“, alles in einem Thread."""

    def __init__(self, device):
        self.device, self.fd, self.buffers, self.running = device, -1, [], False
        self.width = self.height = 0

    def __enter__(self):
        try:
            self.fd = os.open(self.device, os.O_RDWR | os.O_NONBLOCK)
            self._begin()
        except OSError as e:
            self.close()
            raise AppError(tr("Die Kamera wird gerade von einem anderen Programm benutzt.") if e.errno == errno.EBUSY else
                           tr("Die Kamera antwortet nicht. Prüfe das Kabel.")) from e
        except AppError:
            self.close()
            raise
        return self

    def __exit__(self, *_):
        self.close()

    def _begin(self):
        sizes = []
        for i in range(64):
            b = bytearray(struct.pack("I4sIII", i, MJPG, 0, 0, 0).ljust(44, b"\0"))
            try:
                fcntl.ioctl(self.fd, FRAMESIZES, b)
            except OSError:
                break
            kind, w, h = struct.unpack_from("III", b, 8)
            if kind == 1 and w * h <= PIXELS:
                sizes.append((w * h, w, h))
        if not sizes:
            raise AppError(tr("Diese Kamera liefert kein passendes Bild."))
        _, w, h = max(sizes)
        b = bytearray(208)
        struct.pack_into("I", b, 0, 1)
        struct.pack_into("II4sI", b, 8, w, h, MJPG, 1)
        fcntl.ioctl(self.fd, S_FMT, b)
        self.width, self.height, kind = struct.unpack_from("II4s", b, 8)
        if kind != MJPG:
            raise AppError(tr("Diese Kamera liefert kein passendes Bild."))
        b = bytearray(struct.pack("IIIII", 4, 1, 1, 0, 0))
        fcntl.ioctl(self.fd, REQBUFS, b)
        for i in range(struct.unpack_from("I", b)[0]):
            b = self._buffer(i)
            fcntl.ioctl(self.fd, QUERYBUF, b)
            offset, length = struct.unpack_from("I", b, 64)[0], struct.unpack_from("I", b, 72)[0]
            self.buffers.append(mmap.mmap(self.fd, length, offset=offset))
            fcntl.ioctl(self.fd, QBUF, self._buffer(i))
        fcntl.ioctl(self.fd, STREAMON, struct.pack("i", 1))
        self.running = True

    @staticmethod
    def _buffer(index):
        b = bytearray(88)
        struct.pack_into("II", b, 0, index, 1)
        struct.pack_into("I", b, 60, 1)    # V4L2_MEMORY_MMAP
        return b

    def frame(self, wait=3.0):
        """Neuestes Bild; aeltere, die inzwischen warten, fallen weg."""
        end, data = time.monotonic() + wait, b""
        try:
            while not data:
                left = end - time.monotonic()
                if left <= 0 or not select.select([self.fd], [], [], left)[0]:
                    raise AppError(tr("Die Kamera antwortet nicht. Prüfe das Kabel."))
                while True:
                    b = self._buffer(0)
                    try:
                        fcntl.ioctl(self.fd, DQBUF, b)
                    except BlockingIOError:
                        break
                    index, _, used, flags = struct.unpack_from("IIII", b)
                    if used and not flags & 0x40:                  # 0x40 = beschaedigt uebertragen
                        data = self.buffers[index][:used]
                    fcntl.ioctl(self.fd, QBUF, self._buffer(index))
        except OSError as e:
            raise AppError(tr("Die Kamera antwortet nicht. Prüfe das Kabel.")) from e
        return data

    def get(self, control):
        b = bytearray(struct.pack("Ii", control, 0))
        try:
            fcntl.ioctl(self.fd, G_CTRL, b)
        except OSError:
            return None
        return struct.unpack("Ii", b)[1]

    def least(self, control):
        """Kleinster Wert eines Reglers, None = gibt es nicht."""
        b = bytearray(struct.pack("I", control).ljust(68, b"\0"))
        try:
            fcntl.ioctl(self.fd, QUERYCTRL, b)
        except OSError:
            return None
        return None if struct.unpack_from("I", b, 56)[0] & 1 else struct.unpack_from("i", b, 40)[0]

    def set(self, control, value):
        return _set(self.fd, control, value)

    def prepare(self):
        """Regler merken, dann: Belichtung fest, kein Nachschaerfen in der Kamera (es taeuscht Schaerfe vor)."""
        mark = _mark() or {"autodarts": False, "controls": {}}
        if self.device not in mark["controls"]:
            now = {c: self.get(c) for c in (EXPOSURE, GAIN, SHARPNESS, AUTO)}
            mark["controls"][self.device] = {str(c): v for c, v in now.items() if v is not None}
            _write(mark)
        self.set(AUTO, 1)
        if (least := self.least(SHARPNESS)) is not None:
            self.set(SHARPNESS, least)

    def darker(self):
        """Eine Stufe dunkler, erst die Verstaerkung, dann die Belichtungszeit. False = geht nicht weiter."""
        for control, floor in ((GAIN, self.least(GAIN)), (EXPOSURE, 20)):
            value = self.get(control)
            if floor is not None and value is not None and value > floor:
                return self.set(control, max(floor, int(value * .7)))
        return False

    def put_back(self):
        if mark := _mark():
            restore(self.device, mark["controls"].get(self.device) or {})

    def close(self):
        if self.running:
            try:
                fcntl.ioctl(self.fd, STREAMOFF, struct.pack("i", 1))
            except OSError:
                pass
            self.running = False
        for b in self.buffers:
            b.close()
        self.buffers = []
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1
