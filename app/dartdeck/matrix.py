"""Dartroom Matrix: LED-Anzeige mit eigener Weboberflaeche im selben Netz. Finden, und ihre Erweiterung fuer Autodarts."""
import gzip
import hashlib
import http.client
import io
import json
import re
import subprocess
import urllib.request
import zipfile
import zlib

from . import browser, erweiterungen
from .core import AppError
from .sprache import tr

NAME, USUAL = "Dartroom Matrix", "dartmatrix.local"
FOLDER = "dartroom-matrix"                 # so heisst der Ordner der Erweiterung in browser.OWN
SITES = "https://play.autodarts.io/", "https://play.autodarts.com/"
# Mehr als das darf die Erweiterung nicht: Sie kommt ohne Pruefung von einem Geraet im Netz.
RIGHTS, KEYS = {"storage", "unlimitedStorage"}, {
    "manifest_version", "name", "version", "description", "permissions", "optional_host_permissions", "host_permissions",
    "background", "content_scripts", "action", "icons", "default_locale", "minimum_chrome_version"}

PLACE = "const DM_EXT = "                  # dahinter steht in der Seite die Erweiterung als JSON
MARK, WAY = "dartdeck.txt", 1              # Pruefwert dessen, was eingerichtet ist; WAY erhoehen, wenn install() anders arbeitet

direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def clean(text):
    """Aus der Eingabe die reine Adresse, "" = unbrauchbar."""
    text = re.sub(r"^https?://", "", text.strip(), flags=re.I).split("/")[0].lower()
    return text if re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?(:\d{1,5})?", text) else ""


def answers(host, wait=4):
    """Antwortet dort eine Dartroom Matrix?"""
    try:
        with direct.open(f"http://{host}/api/info", timeout=wait) as r:
            return json.loads(r.read(1 << 18)).get("name") == NAME
    except (OSError, ValueError, AttributeError):
        return False


def find(first=""):
    """Adresse der Matrix, "" = keine gefunden. Zuerst die bekannte, dann was sich im Netz meldet."""
    tried = [h for h in dict.fromkeys((first, USUAL)) if h]
    for host in tried:
        if answers(host):
            return host
    try:
        out = subprocess.run(["avahi-browse", "-rtp", "_dartroom._udp"], capture_output=True, text=True, timeout=8).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    for line in out.splitlines():
        part = line.split(";")
        if part[0] == "=" and len(part) > 7 and part[2] == "IPv4":
            for host in (clean(part[6]), clean(part[7])):      # der Name bleibt, die Nummer kann sich aendern
                if host and host not in tried and answers(host):
                    return host
    return ""



def state(host):
    """(Pruefwert der Seite, Pruefwert dessen, was an der Matrix eingestellt ist), None = antwortet gerade nicht.
    Die Seite aendert sich mit jeder Firmware. Ueber ihre Fassungsnummer ginge es nicht, die nennt die Matrix langsamer."""
    out = []
    try:
        for paths in (("",), ("api/sets", "api/layout", "api/fix")):
            value = hashlib.sha256()
            for path in paths:
                with direct.open(f"http://{host}/{path}", timeout=8) as r:
                    data = r.read(8 << 20)
                    if len(data) != int(r.headers.get("Content-Length") or len(data)):
                        return None        # abgebrochen, zum Beispiel weil sie neu startet
                    value.update(data + b"|")
            out.append(value.hexdigest())
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return tuple(out)


# ---------------------------------------------------------------- Erweiterung fuer Autodarts
def _allowed(m):
    scripts = m.get("content_scripts", [])
    return (set(m) <= KEYS and set(m.get("permissions", [])) <= RIGHTS
            and all(str(x).startswith(SITES) for s in scripts for x in s["matches"])
            and isinstance(m["background"]["service_worker"], str))


def fetch(host):
    """Die Erweiterung, die in der Seite der Matrix steckt: {Name: Text}, {} = keine, None = Matrix antwortet nicht."""
    try:
        with direct.open(f"http://{host}/", timeout=8) as r:
            data = r.read(8 << 20)
            if len(data) != int(r.headers.get("Content-Length") or len(data)):
                return None
            if r.headers.get("Content-Encoding") == "gzip":
                data = gzip.decompress(data)
        text = data.decode()
        files = json.JSONDecoder().raw_decode(text, text.index(PLACE) + len(PLACE))[0]
        return files if isinstance(files, dict) else {}
    except (OSError, EOFError, zlib.error, http.client.HTTPException):
        return None
    except ValueError:
        return {}


def install(files, host):
    """Diese Erweiterung samt Adresse der Matrix einrichten. Ergebnis: ihre Fassung, und ob sich etwas geaendert hat."""
    bad = tr("Die Erweiterung dieser Matrix passt nicht zu DartDeck. Aktualisiere die Matrix und DartDeck.")
    try:
        files = {str(k): str(v) for k, v in files.items()}
        m = json.loads(files["manifest.json"])
        if not _allowed(m):
            raise AppError(bad)
        mark = hashlib.sha256(json.dumps([WAY, host, files], sort_keys=True).encode()).hexdigest()
        try:
            if (browser.OWN / FOLDER / MARK).read_text() == mark:
                return str(m["version"]), False
        except OSError:
            pass
        work = files.pop(m["background"]["service_worker"])
        work += f"\n// von DartDeck\nchrome.storage.local.set({{ host: {json.dumps(host)} }});\n"
        # Chromium behaelt sonst das alte Skript, solange der Dateiname gleich bleibt
        name = f"hintergrund-{hashlib.sha256(work.encode()).hexdigest()[:10]}.js"
        files[name], files[MARK] = work, mark
        m["background"]["service_worker"] = name
        for part in m.get("content_scripts", []):      # Autodarts ist von .io nach .com umgezogen, vor 0.2.1 (Firmware 0.7.2) nur .io
            part["matches"] = sorted({x.replace(old, new) for x in part["matches"] for old in SITES for new in SITES
                                      if x.startswith(old)})
        m["host_permissions"] = [f"http://{host.split(':')[0]}/*"]
        files["manifest.json"] = json.dumps(m, ensure_ascii=False)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise AppError(bad) from e
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    erweiterungen.add(data, FOLDER)
    return str(m["version"]), True


def remove():
    if (browser.OWN / FOLDER).exists():
        erweiterungen.remove(FOLDER)
