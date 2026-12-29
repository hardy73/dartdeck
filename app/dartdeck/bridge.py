"""DartBridge auf diesem Rechner einrichten: offizielles Paket in den Benutzerordner, Dienst ueber den Root-Helfer."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from . import core
from .core import AppError
from .sprache import tr

CHANNEL = os.environ.get("DARTDECK_DARTBRIDGE", "https://raw.githubusercontent.com/hardy73/dartbridge-updates/main/")
FOLDER = Path.home() / "dartbridge"
UNFINISHED = FOLDER / ".dartdeck-einrichtung"  # liegt nur, solange die Einrichtung nicht durch ist
NEEDED = (0, 58)                               # erste Version mit dem Board fuer Waydroid


def _key(text):
    return tuple(int(x) for x in re.findall(r"\d+", text)[:3])


def version():
    try:
        m = re.search(r'__version__ = "([^"]+)"', (FOLDER / "dartbridge/__init__.py").read_text())
    except OSError:
        return ""
    return m[1] if m else ""


def ready():
    """Eingerichtet und neu genug? Ob der Dienst gerade laeuft, zeigt die Anzeige „Board“."""
    return (_key(version()) >= NEEDED and not UNFINISHED.exists() and (FOLDER / ".venv/bin/python").exists()
            and Path("/etc/systemd/system/dartbridge.service").exists())


def _get(path, timeout=60):
    req = urllib.request.Request(urllib.parse.urljoin(CHANNEL, path), headers={"User-Agent": "DartDeck"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except OSError as e:
        raise AppError(tr("DartBridge ließ sich nicht laden. Prüfe die Internetverbindung.")) from e


def _fetch(say):
    try:
        info = json.loads(_get("latest.json"))
        new, name, sha = info["version"], info["pc"]["zip"], info["pc"]["zip_sha256"]
    except (ValueError, KeyError, TypeError) as e:
        raise AppError(tr("Der Updatekanal von DartBridge ist nicht lesbar.")) from e
    if _key(new) < NEEDED:
        raise AppError(tr("DartDeck braucht DartBridge {needed} oder neuer. Veröffentlicht ist erst "
                       "{new}. Bitte versuche es nach dem nächsten Update von DartBridge noch einmal.", needed='.'.join(map(str, NEEDED)), new=new))
    say(tr("DartBridge {new} wird geladen", new=new))
    data = _get(name)
    if hashlib.sha256(data).hexdigest() != sha:
        raise AppError(tr("Die geladene Datei von DartBridge ist beschädigt. Bitte noch einmal versuchen."))
    core.DATA.mkdir(parents=True, exist_ok=True)
    archive, new_dir = core.DATA / "dartbridge.zip", core.DATA / "dartbridge.neu"
    archive.write_bytes(data)
    shutil.rmtree(new_dir, ignore_errors=True)
    try:
        with zipfile.ZipFile(archive) as z:
            z.extractall(new_dir)
        if not (new_dir / "dartbridge/dartbridge/__init__.py").is_file():
            raise AppError(tr("Das Paket von DartBridge hat einen unerwarteten Inhalt."))
        FOLDER.mkdir(exist_ok=True)
        UNFINISHED.touch()
        shutil.copytree(new_dir / "dartbridge", FOLDER, dirs_exist_ok=True)
    except zipfile.BadZipFile as e:
        raise AppError(tr("Die geladene Datei von DartBridge ist beschädigt. Bitte noch einmal versuchen.")) from e
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(new_dir, ignore_errors=True)


def _python(*args):
    core.LOGS.mkdir(parents=True, exist_ok=True)
    try:
        with open(core.LOGS / "dartbridge.log", "ab") as log:
            return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, cwd=FOLDER,
                                  timeout=1200, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def install(helper, say):
    if FOLDER.exists() and not UNFINISHED.exists() and any(FOLDER.iterdir()):
        have = version()
        if not have:
            raise AppError(tr("Der Ordner {FOLDER} enthält etwas anderes als DartBridge. Bitte benenne ihn um.", FOLDER=FOLDER))
        if _key(have) < NEEDED:
            raise AppError(tr("DartBridge {have} ist zu alt. Bitte aktualisiere sie in ihrer eigenen Oberfläche "
                           "(http://127.0.0.1:3190) und versuche es dann noch einmal.", have=have))
    else:
        _fetch(say)
    venv = FOLDER / ".venv"
    say(tr("Python-Pakete für DartBridge werden eingerichtet"))
    if not (_python("/usr/bin/python3.14", "-m", "venv", str(venv)) and
            _python(str(venv / "bin/python"), "-m", "pip", "install", "--disable-pip-version-check", "-r",
                    str(FOLDER / "requirements.txt"))):
        raise AppError(tr("Die Python-Pakete für DartBridge ließen sich nicht einrichten. Prüfe die Internetverbindung."))
    # SELinux: systemd startet Programme aus dem Benutzerordner nur mit dieser Kennung
    _python("/usr/bin/chcon", "-R", "-h", "-t", "bin_t", str(venv / "bin"))
    say(tr("DartBridge wird gestartet"))
    helper.ask("dartbridge")
    for _ in range(40):
        if core.dartbridge(core.Config(), timeout=1):
            UNFINISHED.unlink(missing_ok=True)
            return
        time.sleep(.5)
    raise AppError(tr("DartBridge antwortet nach dem Start nicht."))
