"""Pfade, Einstellungen, APK-Analyse."""
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .sprache import DATA, tr

APKS, LOGS = DATA / "apks", DATA / "logs"
HERE = Path(__file__).resolve().parent
INSTALLED = Path(__file__).resolve().parent == Path("/opt/dartdeck/app/dartdeck")      # sonst Arbeitskopie
UA = "Mozilla/5.0 (X11; Linux x86_64) DartDeck/1.0"

ANDROID_API = 36                         # Android 16 im Waydroid-Image


PORTALS = (("apkpure", "APKPure"), ("winudf", "APKPure"), ("apkcombo", "APKCombo"), ("apkfab", "APKFab"),
           ("aptoide", "Aptoide"))       # Teil des Servernamens -> Portal; winudf.com liefert fuer APKPure aus


class AppError(Exception):
    """Fehler mit einer Meldung, die der Benutzer lesen soll."""


class Refused(AppError):
    """Der Benutzer hat die Freigabe fuer den Root-Helfer abgelehnt."""


class Cancelled(Exception):
    pass


# ---------------------------------------------------------------- Einstellungen
@dataclass
class App:
    package: str
    name: str
    orientation: str = "auto"        # auto | landscape | portrait
    detected: str = "landscape"
    icon: str = ""
    source: str = ""
    version: str = ""
    installed: bool = True
    url: str = ""                    # nur Browser-Apps: Adresse der Seite, siehe webapps.py


@dataclass
class Config:
    language: str = ""               # Schluessel aus sprache.LANGUAGES, "" = noch nie gewaehlt, dann wie Fedora
    android_language: str = ""       # diese Sprache hat Android schon uebernommen
    android_keyboard: str = ""       # ebenso seine Tastatur
    android_slim: dict = field(default_factory=dict)       # {"night": Design davor}, wenn Android aufgeraeumt ist
    bt_mode: str = "dartbridge"      # dartbridge | off
    dartbridge: str = "http://127.0.0.1:3190"
    fullscreen: bool = True          # Android-Apps im Vollbild
    menu_solid: int = 100            # Deckkraft des offenen Menues im Spiel in Prozent, ab 40
    window_full: bool = False        # DartDeck selbst im Vollbild
    pub: bool = False                # Kneipenmodus: Menues nur mit Passwort, siehe kneipe.py
    pub_key: str = ""                # Pruefwert dieses Passworts
    window_size: list = field(default_factory=list)        # letzte Groesse des Fensters [Breite, Hoehe]
    window_max: bool = False         # Fenster war zuletzt maximiert
    autostart_set: bool = False      # Autostart wurde einmal eingeschaltet, ab dann entscheidet der Benutzer
    auto_update: bool = True         # neue Fassungen von DartDeck von selbst einspielen
    beta: bool = False               # Beta-Versionen von DartDeck und DartBridge (teile.py) nehmen
    update_failed: dict = field(default_factory=dict)      # {"version", "time"} des letzten Fehlschlags
    tiles: str = "big"               # Ansicht „Spielen“: big | compact | list
    tile_size: int = 100             # Groesse der Kacheln in Prozent, siehe spielen.SIZES
    layouts: dict = field(default_factory=dict)     # eigene Anordnung in „Spielen“, siehe spielen.Grid
    background: str = "strong"       # Board im Hintergrund: strong | normal | off
    background_size: int = 100       # Groesse dieses Boards in Prozent, 100 = fuellt den Platz
    board: str = "own"               # Design des Boards: own = aus DartBridge | mine = aus designs.py | Schluessel aus
                                     # scheibe.DESIGNS (bis 4.7)
    board_file: str = ""             # zuletzt gezeichnetes Bild
    speaker_auto: bool = True        # Bluetooth-Lautsprecher nach dem Start verbinden, siehe lautsprecher.py
    speaker: str = ""                # der zuletzt verbundene (Pfad bei BlueZ)
    matrix_on: bool = False          # Dartroom Matrix hat eine eigene Seite, siehe matrix_seite.py
    matrix: str = ""                 # ihre Adresse im Netz, "" = noch nie gefunden
    matrix_linked: str = ""          # an diese Adresse schickt DartBridge die Wuerfe, siehe matrix_bruecke.py
    autodarts_off: bool = False      # Autodarts ist abgeschaltet und nirgends zu sehen, siehe autodarts_karte.py
    autodarts_ext: list = field(default_factory=list)      # Browser-Erweiterungen, die beim Loeschen eingeschaltet waren
    darts_hub: bool = False          # darts-hub mit DartDeck starten, siehe darts_hub.py
    autodarts_board: bool = False    # dieses Design auch in Autodarts
    ring: str = ""                   # Statusanzeige in Autodarts, siehe autodarts_brett.RINGS
    ring_size: int = 4               # ihre Staerke, 1 bis 10
    ring_blink: str = "blink"        # solange das Board startet oder kalibriert: blink | pulse | off
    cam_apps: list = field(default_factory=list)    # Paketnamen, die eine Webcam bekommen, siehe webcam.py
    cams: dict = field(default_factory=dict)        # {Kamera: darf Android sie haben?}, siehe webcam.py
    board_cams: list = field(default_factory=list)  # Kameras von Autodarts, nie fuer Android
    eye_asked: bool = False          # nach dem angesteckten GranEye schon gefragt; gilt bis zum Abstecken
    board_sync: bool = False         # Designs mit DartBridge abgleichen, siehe abgleich.py
    wallpaper: bool = False          # dasselbe Board auch auf dem Schreibtisch
    wallpaper_old: dict = field(default_factory=dict)      # was dort vorher eingestellt war
    apps: list = field(default_factory=list)
    web: list = field(default_factory=list)         # Browser-Apps [App], siehe webapps.py
    web_outputs: list = field(default_factory=list)        # Ausgaenge von DartBridge, die DartDeck dafuer eingeschaltet hat
    hidden: list = field(default_factory=list)      # Paketnamen, die „Spielen“ nicht zeigt
    remove: list = field(default_factory=list)      # Paketnamen, beim naechsten Start von Android entfernen
    origins: dict = field(default_factory=dict)     # {Paketname: "play" | "file"}, zuletzt von Android gemeldet

    play: dict = field(default_factory=dict)        # {Paketname: {"title", "ok", "time"}} aus finder.play_info

    @classmethod
    def load(cls):
        try:
            raw = json.loads((DATA / "config.json").read_text())
            cfg = cls(**{k: v for k, v in raw.items() if k in cls.__dataclass_fields__})
            for part in ("apps", "web"):
                setattr(cfg, part, [App(**{k: v for k, v in a.items() if k in App.__dataclass_fields__})
                                    for a in getattr(cfg, part)])
            if cfg.bt_mode not in ("dartbridge", "off"):       # Werte aus der Zeit des Emulators
                cfg.bt_mode = "dartbridge"
            return cfg
        except FileNotFoundError:
            return cls()
        except (ValueError, TypeError):
            (DATA / "config.json").replace(DATA / "config.json.defekt")
            return cls()

    def save(self):
        DATA.mkdir(parents=True, exist_ok=True)
        tmp = DATA / "config.json.tmp"
        tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False))
        tmp.replace(DATA / "config.json")

    def remember(self, app):
        old = next((a for a in self.apps if a.package == app.package), None)
        if old:
            app.orientation = old.orientation
            self.apps.remove(old)
        self.remove = [p for p in self.remove if p != app.package]
        self.apps.insert(0, app)
        self.origins[app.package] = "file"
        self.save()

    def forget(self, app):
        self.apps = [a for a in self.apps if a.package != app.package]
        if app.installed:
            self.remove.append(app.package)
        self.origins.pop(app.package, None)
        self.hidden = [p for p in self.hidden if p != app.package]
        self.save()
        icon = DATA / "icons" / app.package
        icon.unlink(missing_ok=True)

    def show(self, package, on):
        """In „Spielen“ zeigen oder ausblenden; die App bleibt installiert."""
        self.hidden = [p for p in self.hidden if p != package] + ([] if on else [package])
        self.save()

    def removed(self, package):
        """Die vorgemerkte App ist in Android jetzt wirklich weg."""
        self.remove = [p for p in self.remove if p != package]
        self.cam_apps = [p for p in self.cam_apps if p != package]
        self.save()

    def play_ready(self):
        """Der Play Store hat hier schon Apps installiert: Google-Konto und Geraet sind also eingerichtet."""
        return "play" in self.origins.values()

    def set_origins(self, apps):
        """apps {Paketname: kommt aus dem Play Store} aus Android uebernehmen."""
        new = {package: "play" if play else "file" for package, play in apps.items()}
        if new == self.origins:
            return
        self.origins = new
        for app in self.apps:
            if new.get(app.package) == "play":     # Link und Version gehoeren zur alten Datei
                app.source = app.version = ""
        self.save()

    def play_unknown(self, packages):
        """Pakete, deren Angebot im Play Store seit einem Tag nicht geprueft wurde."""
        old = time.time() - 24 * 3600
        return [p for p in packages if self.origins.get(p) != "play" and self.play.get(p, {}).get("time", 0) < old]

    def set_play(self, infos):
        """Ergebnis von finder.play_infos merken."""
        self.play.update({p: {**info, "time": time.time()} for p, info in infos.items()})
        if infos:
            self.save()

    def label(self, app):
        """Anzeigename; bei fehlenden Apps weiss ihn der Play Store besser als die alte Datei."""
        return app.name if app.installed else self.play.get(app.package, {}).get("title") or app.name

    def offered(self, package):
        """Gibt es die App im Play Store dieses Landes?"""
        return bool(self.play.get(package, {}).get("ok"))

    def can_switch(self, app):
        """Laesst sich die App in den Play Store umziehen?"""
        return app.installed and self.origins.get(app.package) != "play" and self.offered(app.package)

    def origin(self, app):
        """Woher die installierte App stammt, als Text fuer die Uebersicht."""
        if not app.installed:
            return ""
        origin = self.origins.get(app.package)
        if origin == "play":
            return tr("Aus dem Google Play Store")
        if not origin and not app.source:
            return tr("Quelle noch nicht geprüft")
        host = urllib.parse.urlsplit(app.source).hostname or "" if "://" in app.source else ""
        for part, name in PORTALS:
            if part in host:
                return tr("Von {name}", name=name)
        return tr("Von {host}", host=host) if host else tr("Aus einer Datei")

    def sync(self, present, known, icons):
        """Liste an den Stand in Android anpassen: present {Paketname: Name}, known = Dart-Apps, icons = Ordner."""
        for app in self.apps:
            app.installed = app.package in present
            app.name = present.get(app.package) or app.name       # Android kennt den richtigen Namen
        for package in known:
            if package in present and package not in self.remove and not any(a.package == package for a in self.apps):
                self.apps.append(App(package, present[package]))
        for app in self.apps:
            if not app.icon and (icon := icons / f"{app.package}.png").exists():
                app.icon = str(icon)
        self.save()


# ---------------------------------------------------------------- Download
def fetch(url, target, progress=lambda f: None, cancelled=lambda: False):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(target, "wb") as out:
            total, done = int(r.headers.get("Content-Length") or 0), 0
            while chunk := r.read(1 << 18):
                if cancelled():
                    raise Cancelled
                out.write(chunk)
                done += len(chunk)
                progress(done / total if total else -1)
            if total and done != total:
                raise AppError(tr("Der Download wurde unterbrochen. Bitte noch einmal versuchen."))
    except urllib.error.HTTPError as e:
        raise AppError(tr("Der Server antwortet mit Fehler {code}. Stimmt der Link noch?", code=e.code)) from e
    except (OSError, ValueError) as e:
        raise AppError(tr("Download fehlgeschlagen: {reason}", reason=getattr(e, 'reason', e))) from e


def obtain(source, workdir, progress=lambda f: None, cancelled=lambda: False):
    """Link oder lokale Datei -> geprueftes Paket im Arbeitsordner."""
    source = source.strip()
    target = Path(workdir) / "download.bin"
    try:
        parts = urllib.parse.urlsplit(source)
    except ValueError as e:
        raise AppError(tr("Der Link ist ungültig.")) from e
    if parts.scheme in ("http", "https"):
        fetch(source, target, progress, cancelled)
    else:
        path = Path(urllib.parse.unquote(parts.path) if parts.scheme == "file" else source).expanduser()
        if not path.is_file():
            raise AppError(tr("Das ist weder ein Link (https://…) noch eine vorhandene Datei."))
        shutil.copyfile(path, target)
    if not zipfile.is_zipfile(target):
        head = target.read_bytes()[:512].lower() if target.stat().st_size < 1 << 26 else b""
        if b"<html" in head or b"<!doctype" in head:
            raise AppError(tr("Der Link führt zu einer Webseite, nicht direkt zur APK-Datei.\n"
                           "Lade die Datei im Browser herunter und wähle sie unter „Apps verwalten“ über „Datei wählen …“ aus."))
        raise AppError(tr("Die Datei ist keine gültige APK."))
    return target


# ---------------------------------------------------------------- APK-Analyse
@dataclass
class Package:
    package: str
    name: str
    apks: list
    obbs: list
    detected: str
    icon: bytes = b""
    version: str = ""


ABI_RANK = ("x86_64", "arm64-v8a", "x86", "armeabi-v7a", "armeabi")
NS = "{http://schemas.android.com/apk/res/android}"


def native_abis(path):
    with zipfile.ZipFile(path) as z:
        return {n.split("/")[1] for n in z.namelist() if re.match(r"lib/[^/]+/.+\.so$", n)}


def launcher_orientation(manifest):
    for act in list(manifest.iter("activity")) + list(manifest.iter("activity-alias")):
        if any(c.get(NS + "name") == "android.intent.category.LAUNCHER" for c in act.iter("category")):
            if act.tag == "activity-alias":
                want = act.get(NS + "targetActivity")
                act = next((a for a in manifest.iter("activity") if a.get(NS + "name") == want), act)
            raw = str(act.get(NS + "screenOrientation") or "-1")
            try:
                val = int(raw, 0)
            except ValueError:
                val = -1
            return "portrait" if val in (1, 7, 9, 12) else "landscape"
    return "landscape"


def analyse(path, workdir):
    from pyaxmlparser import APK
    workdir, obbs = Path(workdir), []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if "AndroidManifest.xml" in names:
            files = [Path(path).rename(workdir / "base.apk")]
        else:                                    # XAPK / APKS / APKM
            files = []
            for i, n in enumerate(n for n in names if n.lower().endswith((".apk", ".obb"))):
                out = workdir / (f"{i}.apk" if n.lower().endswith(".apk") else Path(n).name)
                with z.open(n) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                (files if out.suffix == ".apk" else obbs).append(out)
            if not files:
                raise AppError(tr("In der Datei steckt keine Android-App."))
    base, splits = None, []
    for f in files:
        try:
            apk = APK(str(f))
            if not apk.is_valid_APK():
                raise ValueError
            manifest = apk.get_android_manifest_xml()
        except Exception as e:  # noqa: BLE001 - Parser wirft vieles
            raise AppError(tr("Die APK ist beschädigt oder kann nicht gelesen werden.")) from e
        if manifest.get("split"):
            splits.append(f)
        elif base is None:
            base = (f, apk, manifest)
    if base is None:
        raise AppError(tr("Dem Paket fehlt die Haupt-APK (nur Teilpakete gefunden)."))
    f, apk, manifest = base

    abis = {s: native_abis(s) for s in [f, *splits]}
    have = set().union(*abis.values())
    best = next((a for a in ABI_RANK if a in have), None)
    if have and not best:
        raise AppError(tr("Die App unterstützt keinen passenden Prozessortyp: ") + ", ".join(sorted(have)))
    splits = [s for s in splits if not abis[s] or best in abis[s]]
    if best in ("armeabi-v7a", "armeabi"):
        raise AppError(tr("Das ist eine reine 32-Bit-ARM-App. Die kann Waydroid nicht ausführen."))
    try:
        min_sdk = int(apk.get_min_sdk_version() or 1)
    except ValueError:
        min_sdk = 1
    if min_sdk > ANDROID_API:
        raise AppError(tr("Die App braucht mindestens Android-API {min_sdk}, Waydroid bietet {ANDROID_API}.", min_sdk=min_sdk, ANDROID_API=ANDROID_API))

    def quiet(fn, default):
        try:
            return fn() or default
        except Exception:  # noqa: BLE001
            return default
    icon = quiet(lambda: apk.icon_data, b"")
    if not icon.startswith((b"\x89PNG", b"RIFF", b"\xff\xd8")):
        icon = b""
    if not re.fullmatch(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+", apk.packagename or ""):
        raise AppError(tr("Die APK enthält keinen gültigen Paketnamen."))
    return Package(apk.packagename, quiet(lambda: apk.application, apk.packagename),
                   [f, *splits], obbs, launcher_orientation(manifest), icon,
                   str(quiet(lambda: apk.version_name, "")))


# ---------------------------------------------------------------- System
def dartbridge(cfg, body=None, timeout=0.6):
    """Schnittstelle von DartBridge auf diesem Rechner. None = laeuft nicht; sonst dict mit "ok"."""
    req = urllib.request.Request(cfg.dartbridge.rstrip("/") + "/api/android",
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (404, 405):
            return {"ok": False, "old": True, "error": tr("DartBridge ist zu alt und kann das Board noch nicht "
                                                       "in Android einblenden. Bitte DartBridge aktualisieren.")}
        return {"ok": False, "error": tr("DartBridge meldet Fehler {code}.", code=e.code)}
    except (OSError, ValueError):
        return None


def dartbridge_language(cfg, code):
    """DartBridge und ihre Displays umstellen; kennt sie die Sprache nicht oder laeuft sie nicht, bleibt alles."""
    if code not in ("de", "en"):
        return
    req = urllib.request.Request(cfg.dartbridge.rstrip("/") + "/api/config", data=json.dumps({"lang": code}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5).close()
    except (OSError, ValueError):
        pass


def save_diagnosis(extra=None):
    """Alles Noetige zur Fehlersuche in eine Datei im persoenlichen Ordner."""
    target = Path.home() / "dartdeck-diagnose.zip"

    def run(*cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False).stdout
        except (OSError, subprocess.TimeoutExpired) as e:
            return str(e)
    from . import __version__
    info = [f"DartDeck {__version__}", run("uname", "-a"),
            "\n".join(f"{k}={os.environ.get(k, '')}" for k in ("XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP", "DISPLAY",
                                                              "WAYLAND_DISPLAY")),
            "\n".join(x for x in run("lspci", "-nnk").splitlines() if re.search(r"VGA|3D|Display|driver in use", x)),
            run("waydroid", "--version"), run("waydroid", "status"), f"RAM: {ram_mb()} MB"]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("info.txt", "\n\n".join(map(str, info)))
        for f in LOGS.glob("*.log"):
            z.write(f, f.name)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return target


def ram_mb():
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") >> 20
