"""Webcams fuer Android-Apps: welche USB-Kameras es gibt und wer sie benutzen darf. Nur sysfs und Dateien, kein Netz.

Jede Kamera hat genau einen Stand: Sie gehoert Autodarts (immer gesperrt), ist freigegeben, abgelehnt oder unbekannt.
Unbekannte sind gesperrt, bis der Benutzer gefragt wurde (verwalten.py). Android sieht eine freigegebene Kamera nur, solange
eine App mit eingeschaltetem Schalter laeuft (session.py, kamera_helper.py)."""
import re
import tomllib
from collections import namedtuple
from pathlib import Path

from . import autodarts

SYS, PATHS = Path("/sys/class/video4linux"), Path("/dev/v4l/by-path")
BOARD = "board"
# video6, 81:6, 12 (neu nach jedem Anstecken), C922 Pro, 046d:085c, Seriennummer, Anschluss wie bei Autodarts
Cam = namedtuple("Cam", "node dev number name model serial place")


def _read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def cameras():
    """Alle USB-Kameras. Jede hat mehrere Geraete, das Bild kommt vom ersten."""
    places = {link.resolve().name: link.name.removesuffix("-video-index0") for link in PATHS.glob("*-video-index0")
              if "-usbv" not in link.name}                     # derselbe Anschluss noch einmal
    out = []
    for v in sorted(SYS.glob("video*"), key=lambda v: int(re.sub(r"\D", "", v.name) or 0)):
        usb = (v / "device").resolve().parent
        vendor = _read(usb / "idVendor")
        if vendor and v.name in places and _read(v / "index") == "0" and re.fullmatch(r"video\d+", v.name):
            name = _read(usb / "product") or _read(v / "name").partition(":")[0]
            out.append(Cam(v.name, _read(v / "dev"), _read(usb / "devnum"), name, f"{vendor}:{_read(usb / 'idProduct')}".lower(),
                           _read(usb / "serial"), places[v.name]))
    return out


# ---------------------------------------------------------------- Kameras von Autodarts
def _configured():
    try:
        cam = tomllib.loads(autodarts.CONFIG.read_text()).get("cam") or {}
    except (OSError, ValueError):
        return []
    return [str(c) for c in cam.get("devices") or cam.get("cams") or [] if c]


def missing():
    """Wie viele Kameras von Autodarts gerade nicht angesteckt sind. Der Anschluss zaehlt nicht, nur die Bauart."""
    here, lost = [c.model for c in cameras()], 0
    for model, _, _ in map(_parts, _configured()):
        if model in here:
            here.remove(model)
        elif model:
            lost += 1
    return lost


def board(cfg):
    """Kennungen der Board-Kameras; die gemerkten gelten, solange sich die Datei von Autodarts nicht lesen laesst."""
    return (_configured() or cfg.board_cams) if autodarts.installed() else []


def remember(cfg):
    """Nur im Hauptfenster rufen: speichert die Einstellungen."""
    if (now := _configured()) and now != cfg.board_cams:
        cfg.board_cams = now
        cfg.save()


def _parts(ident):
    """(Bauart, Seriennummer, Anschluss) aus "vid=1dfc&pid=8513&serial=SN0001&location=pci-…"; "" = steht nicht drin."""
    found = dict(x.split("=", 1) for x in ident.split("&") if "=" in x)
    model = f"{found['vid']}:{found['pid']}".lower() if found.get("vid") and found.get("pid") else ""
    return model, found.get("serial", ""), found.get("location", "")


def _is_board(cam, idents):
    for model, _, place in map(_parts, idents):
        if place:
            if place == cam.place:
                return True
        elif not model or model == cam.model:  # nicht genau zuzuordnen: im Zweifel gehoert sie zum Board
            return True
    return False


def like_board(cfg, cam):
    """Gleiche Bauart wie eine Board-Kamera, oder Autodarts wartet noch auf seine Kameras."""
    idents = board(cfg)
    return any(_parts(i)[0] == cam.model for i in idents) or autodarts.installed() and not idents


# ---------------------------------------------------------------- Entscheidungen des Benutzers
def _key(cam):
    return f"{cam.model}|{cam.serial}|{cam.place}"


def _same(cfg, cam):
    """Gemerkte Eintraege mit gleicher Bauart und Seriennummer, egal an welchem Anschluss."""
    return [k for k in cfg.cams if k.startswith(f"{cam.model}|{cam.serial}|")] if cam.serial else []


def status(cfg, cam, there, idents):
    """BOARD, True = freigegeben, False = abgelehnt, None = unbekannt. there = alle angesteckten Kameras."""
    if _is_board(cam, idents):
        return BOARD
    if _key(cam) in cfg.cams:
        return cfg.cams[_key(cam)]
    # Am anderen Anschluss gilt die Antwort weiter, wenn die Seriennummer wirklich nur einmal vorkommt
    twins = [c for c in there if (c.model, c.serial) == (cam.model, cam.serial)]
    shared = any(_parts(i)[:2] == (cam.model, cam.serial) for i in idents)
    same = _same(cfg, cam)
    return cfg.cams[same[0]] if len(same) == 1 and len(twins) == 1 and not shared else None


def look(cfg):
    """[(Cam, Stand)] aller angesteckten Kameras"""
    there, idents = cameras(), board(cfg)
    return [(c, status(cfg, c, there, idents)) for c in there]


def find(cfg):
    """Die freigegebenen Webcams"""
    return [c for c, s in look(cfg) if s is True]


def decide(cfg, answers):
    """answers [(Cam, bool)] merken"""
    new, there = dict(cfg.cams), cameras()
    for cam, on in answers:
        if sum((c.model, c.serial) == (cam.model, cam.serial) for c in there) == 1:
            for k in _same(cfg, cam):          # dieselbe Kamera, nur umgesteckt
                new.pop(k, None)
        new[_key(cam)] = on
    cfg.cams = new
    cfg.save()
