"""Browser-Erweiterungen fuer das Browserfenster von DartDeck.

Empfohlene (EXTENSIONS): stehen in einer Richtlinie, die nur root schreibt (sys_helper.py). Chromium laedt sie selbst aus
dem Chrome Web Store. Die Richtlinie gilt fuer jedes Chromium auf diesem Rechner, auch ausserhalb von DartDeck.
Aus dem Store: installiert der Benutzer im Browserfenster. DartDecks eigene Erweiterung darin (hintergrund-5.js) meldet
die Liste und schaltet um.
Aus Dateien: liegen entpackt in browser.OWN und kommen beim Oeffnen des Fensters dazu.
"""
import json
import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath

from . import browser, designs
from .core import AppError
from .sprache import CODE, tr
from .sys_helper import EXTENSIONS, POLICY

STORE = "https://chromewebstore.google.com/"
MOST = 200 << 20                           # entpackt; dazu hoechstens so viele Dateien:
FILES = 10_000

TEXT = {"layouts": ("Autodarts Layouts", tr("Andere Aufteilungen für die Spielseite von Autodarts.")),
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


# ---------------------------------------------------------------- aus dem Store
def _read(path, kind):
    try:
        data = json.loads(path.read_text("utf-8-sig"))
    except (OSError, ValueError):
        return kind()
    return data if isinstance(data, kind) else kind()


def from_store():
    """[(Kennung, Name, eingeschaltet)], Stand vom letzten Browserfenster und was seitdem umgeschaltet wurde."""
    wish = _read(browser.WISH, dict)
    return [(x["id"], x["name"], wish.get(x["id"], x["on"])) for x in _read(browser.LIST, list)
            if x["id"] not in EXTENSIONS.values()]


def switch_store(ident, on):
    designs.write(browser.WISH, json.dumps(_read(browser.WISH, dict) | {ident: on}))


# ---------------------------------------------------------------- aus Dateien
def _name(folder, manifest):
    """Der Name steht oft nur als „__MSG_name__“ da und je Sprache in einer Datei."""
    name = str(manifest.get("name", ""))
    if (m := re.fullmatch(r"__MSG_(\w+)__", name)):
        for code in (CODE, str(manifest.get("default_locale", "en")), "en"):
            texts = _read(folder / "_locales" / Path(code).name / "messages.json", dict)
            hit = next((v for k, v in texts.items() if k.lower() == m[1].lower()), None)
            if isinstance(hit, dict) and hit.get("message"):
                return str(hit["message"])[:80]
    return name[:80] or folder.name


def from_files():
    """[(Ordner, Name, Version, eingeschaltet)]"""
    out = []
    for m in sorted(browser.OWN.glob("*/manifest.json")):
        data = _read(m, dict)
        out.append((m.parent.name, _name(m.parent, data), str(data.get("version", "")), not _off(m.parent.name).exists()))
    return out


def _off(folder):
    return browser.OWN / f"{folder}.aus"


def switch_file(folder, on):
    if on:
        _off(folder).unlink(missing_ok=True)
    else:
        _off(folder).touch()


def remove(folder):
    shutil.rmtree(browser.OWN / folder)
    _off(folder).unlink(missing_ok=True)


def add(path, folder=""):
    """Erweiterung aus einer ZIP- oder CRX-Datei aufnehmen, eine gleichnamige wird ersetzt. Ergebnis: ihr Name.
    folder = fester Name des Ordners"""
    bad = tr("In dieser Datei steckt keine Browser-Erweiterung.")
    new = browser.OWN / ".neu"
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    try:
        with zipfile.ZipFile(path) as z:   # vor dem ZIP einer CRX-Datei steht nur die Unterschrift, das stoert nicht
            items = [i for i in z.infolist() if not i.is_dir()]
            tops = sorted((PurePosixPath(i.filename).parent for i in items if PurePosixPath(i.filename).name == "manifest.json"),
                          key=lambda p: len(p.parts))
            if not tops:
                raise AppError(bad)
            if len(items) > FILES or sum(i.file_size for i in items) > MOST:
                raise AppError(tr("Diese Erweiterung ist zu groß."))
            for i in items:
                name = PurePosixPath(i.filename)
                if not name.is_relative_to(tops[0]):
                    continue
                name = name.relative_to(tops[0])
                if name.is_absolute() or ".." in name.parts or "\\" in str(name):
                    raise AppError(bad)
                if name.parts[0] == "_metadata":       # Unterschriften des Stores: damit laedt Chromium den Ordner nicht
                    continue
                to = new / name
                to.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as source, open(to, "wb") as f:
                    shutil.copyfileobj(source, f)
        manifest = json.loads((new / "manifest.json").read_text("utf-8-sig"))
        if not isinstance(manifest, dict) or not manifest.get("name") or not manifest.get("version") or \
                any(k in manifest for k in ("theme", "app")):
            raise AppError(bad)
        if manifest.get("manifest_version") != 3:
            raise AppError(tr("Diese Erweiterung ist zu alt für den Browser (Manifest V2). Frag den Entwickler nach einer "
                              "neuen Fassung."))
        name = _name(new, manifest)
        folder = folder or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "erweiterung"
        shutil.rmtree(browser.OWN / folder, ignore_errors=True)
        new.rename(browser.OWN / folder)
        return name
    except (zipfile.BadZipFile, ValueError, NotImplementedError, RuntimeError, EOFError) as e:
        raise AppError(bad) from e
    except OSError as e:
        raise AppError(str(e)) from e
    finally:
        shutil.rmtree(new, ignore_errors=True)
