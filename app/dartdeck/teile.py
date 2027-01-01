"""Weitere Teile des Dartrechners, die DartDeck unter „Updates“ mit anzeigt und aktualisiert: DartBridge und die
Dartroom Matrix. Jedes Teil kommt aus seinem eigenen Updatekanal und prueft dort selbst, was es bekommt; DartDeck
sieht nur nach und stoesst das Update an. Nur Standardbibliothek, laeuft in einem Hintergrund-Thread."""
import hashlib
import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass

from . import bridge
from .core import AppError
from .sprache import CODE, tr

ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException, AppError)
_OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({})).open     # nur fuer Geraete im eigenen Netz


class Aborted(AppError):
    """Die Matrix hat das Update nicht zu Ende gebracht und laeuft mit der alten Fassung weiter."""


@dataclass
class Part:
    key: str                             # "dartbridge" | "matrix"
    name: str
    have: str                            # installierte Version
    new: str = ""                        # neuere Version, sonst ""
    news: str = ""
    note: str = ""                       # Hinweis statt eines Updates, etwa „Daten in der Matrix-App erneuern“
    base: str = ""                       # DartBridge: Ordner im Updatekanal
    info: dict = None                    # DartBridge: Dateien aus latest.json
    host: str = ""                       # Matrix


def _key(text):
    return tuple(int(x) for x in re.findall(r"\d+", text or "")[:3])


def _json(url, data=None, timeout=3, local=True):
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "User-Agent": "DartDeck"})
    with (_OPEN if local else urllib.request.urlopen)(req, timeout=timeout) as r:
        return json.loads(r.read())


# ------------------------------------------------------------ DartBridge
def bridge_status(cfg, timeout=2):
    try:
        return _json(cfg.dartbridge.rstrip("/") + "/api/status", timeout=timeout)
    except (OSError, ValueError, http.client.HTTPException):
        return None


def set_bridge_channel(cfg, beta):
    """Auch DartBridge selbst (automatisches Update beim Start, ihre Weboberflaeche) in denselben Kanal stellen."""
    try:
        _json(cfg.dartbridge.rstrip("/") + "/api/config",
              json.dumps({"update_channel": "beta" if beta else "stable"}).encode(), timeout=5)
    except (OSError, ValueError, http.client.HTTPException):
        pass


def _bridge_channel(beta):
    """(Ordner, latest.json) – Beta, wenn es sie gibt und sie neuer ist als Stable."""
    stable = _json(bridge.CHANNEL + "latest.json", timeout=15, local=False)
    if beta:
        try:
            test = _json(bridge.CHANNEL + "beta/latest.json", timeout=15, local=False)
            if _key(test.get("version")) > _key(stable.get("version")) and (test.get("pc") or {}).get("zip"):
                return bridge.CHANNEL + "beta/", test
        except (OSError, ValueError, http.client.HTTPException):
            pass
    return bridge.CHANNEL, stable


def _news(base, have, new):
    """Abschnitte aus CHANGELOG.md zwischen installierter und neuer Version. Die englische Fassung steht
    jeweils in der Zeile darunter: <!-- en: … -->"""
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "CHANGELOG.md", headers={"User-Agent": "DartDeck"}),
                                    timeout=15) as r:
            text = r.read(400_000).decode("utf-8", "replace")
    except OSError:
        return ""
    out, take = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            take = _key(have) < _key(line) <= _key(new)
            continue
        english = re.fullmatch(r"<!-- en: (.*) -->", line.strip())
        if take and line.startswith("- "):
            out.append("• " + line[2:].replace("**", ""))
        elif take and english and out and CODE != "de":
            out[-1] = "• " + english[1].replace("**", "")
    return "\n".join(out)[:1200]


def look_bridge(cfg, beta):
    st = bridge_status(cfg)
    have = (st or {}).get("version") or bridge.version()
    if not have:
        return None                      # keine DartBridge auf diesem Rechner
    part = Part("dartbridge", "DartBridge", have)
    if st and not ((st.get("system") or {}).get("updatable", True)):
        part.note = tr("DartBridge lässt sich hier nicht über DartDeck aktualisieren.")
        return part
    base, info = _bridge_channel(beta)
    new = str(info.get("version", ""))
    if _key(new) > _key(have) and (info.get("pc") or {}).get("zip"):
        if not st:                       # sie spielt das Update selbst ein, muss also laufen
            part.note = tr("DartBridge läuft gerade nicht. Starte sie, dann lässt sie sich aktualisieren.")
            return part
        part.new, part.base, part.info = new, base, info["pc"]
        part.news = _news(base, have, new)
    return part


def install_bridge(cfg, part, say):
    say(tr("DartBridge {new} wird geladen", new=part.new))
    try:
        with urllib.request.urlopen(urllib.request.Request(part.base + part.info["zip"] + "?v=" + part.new,
                                                           headers={"User-Agent": "DartDeck"}), timeout=300) as r:
            data = r.read(200_000_000)
    except (OSError, http.client.HTTPException) as e:
        raise AppError(tr("DartBridge ließ sich nicht laden. Prüfe die Internetverbindung.")) from e
    if (part.info.get("zip_size") and len(data) != part.info["zip_size"]) or \
            hashlib.sha256(data).hexdigest() != part.info.get("zip_sha256"):
        raise AppError(tr("Die geladene Datei von DartBridge ist beschädigt. Bitte noch einmal versuchen."))
    say(tr("DartBridge {new} wird installiert", new=part.new))
    mark = uuid.uuid4().hex
    body = (f"--{mark}\r\nContent-Disposition: form-data; name=\"update\"; filename=\"dartbridge-{part.new}.zip\"\r\n"
            f"Content-Type: application/zip\r\n\r\n").encode() + data + f"\r\n--{mark}--\r\n".encode()
    req = urllib.request.Request(cfg.dartbridge.rstrip("/") + "/api/update", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={mark}"})
    try:
        with _OPEN(req, timeout=600) as r:
            answer = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            answer = json.loads(e.read())
        except ValueError:
            answer = {"error": f"HTTP {e.code}"}
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise AppError(tr("DartBridge antwortet nicht.")) from e
    if not answer.get("ok"):
        raise AppError(tr("DartBridge meldet: {error}", error=str(answer.get("error", ""))[:300]))
    say(tr("DartBridge startet neu"))
    for _ in range(90):                  # Neustart, danach meldet sie die neue Version
        time.sleep(1)
        if ((bridge_status(cfg, 1) or {}).get("version")) == part.new:
            return
    raise AppError(tr("DartBridge antwortet nach dem Update nicht. Sieh in ihrer Oberfläche nach (http://127.0.0.1:3190)."))


# ------------------------------------------------------------ Dartroom Matrix
def look_matrix(cfg):
    host = cfg.matrix if cfg.matrix_on else ""          # Adresse wie auf der Seite „Matrix“ (matrix.py)
    if not host:
        return None
    url = f"http://{host}/api/online"
    try:
        try:
            _json(url + "/check", b"", timeout=25)              # die Matrix fragt selbst bei GitHub nach
        except urllib.error.HTTPError:
            pass                                                # steht dann als Fehler in /api/online
        info = _json(url, timeout=4)
    except (OSError, ValueError, http.client.HTTPException):
        return None                      # keine Matrix im Netz
    part = Part("matrix", "Dartroom Matrix", str(info.get("current", "")), host=host)
    if info.get("state") != 2:
        part.note = tr("Die Matrix erreicht GitHub gerade nicht.") if info.get("error") else ""
        return part
    if info.get("needApp"):
        part.new, part.news = str(info.get("latest", "")), str(info.get("notes", ""))[:600]
    if info.get("needData"):
        part.note = tr("Die Matrix braucht danach neue Daten (Schriften, Sätze). Spiele sie in ihrer App unter "
                       "„Einstellungen → Online-Update“ ein, dort werden deine Einstellungen gesichert.")
    return part


def install_matrix(part, say):
    """Ein Abbruch laesst die alte Firmware stehen, also darf es einen zweiten Versuch geben, etwa bei schwachem WLAN."""
    url = f"http://{part.host}/api/online"
    try:
        return _load_matrix(part, say, url)
    except Aborted:
        say(tr("Das Update der Matrix wurde unterbrochen, zweiter Versuch"))
    try:
        _json(url + "/check", b"", timeout=25)       # nach einem Neustart kennt sie die neue Fassung nicht mehr
    except ERRORS:
        pass
    _load_matrix(part, say, url)


def _load_matrix(part, say, url):
    say(tr("Dartroom Matrix {new} wird geladen", new=part.new))
    try:
        answer = _json(url + "/install?part=app", b"", timeout=15)
    except urllib.error.HTTPError as e:
        try:
            answer = json.loads(e.read())
        except ValueError:
            answer = {"error": f"HTTP {e.code}"}
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise AppError(tr("Die Matrix antwortet nicht.")) from e
    if not answer.get("ok"):
        raise AppError(tr("Die Matrix meldet: {error}", error=str(answer.get("error", ""))[:300]))
    done, quiet, idle = False, 0, 0
    for _ in range(600):                 # Laden und Schreiben dauert meist ein bis zwei Minuten
        time.sleep(1)
        try:
            info = _json(url, timeout=3)
            quiet = 0
        except (OSError, ValueError, http.client.HTTPException):
            quiet += 1                   # waehrend des Neustarts antwortet sie nicht
            if done or quiet < 60:
                continue
            raise AppError(tr("Die Matrix antwortet nicht mehr. Schalte sie aus und wieder ein."))
        if info.get("current") == part.new:
            return
        upd = info.get("update") or {}
        if upd.get("state") == 3:
            raise Aborted(tr("Die Matrix meldet: {error}", error=str(upd.get("error", ""))[:300]))
        idle = 0 if upd.get("state") else idle + 1
        if idle > 2:                     # sie laedt nicht mehr und hat noch die alte Fassung
            raise Aborted(tr("Das Update wurde unterbrochen, auf der Matrix läuft weiter Version {have}. Steht sie weit vom "
                             "Router weg, kann schwaches WLAN der Grund sein. Versuche es noch einmal.", have=part.have))
        if upd.get("state") == 1 and upd.get("total"):
            say(tr("Dartroom Matrix {new} wird geladen: {percent} %", new=part.new,
                   percent=int(100 * upd.get("done", 0) / upd["total"])))
        if upd.get("state") == 2:
            done = True
            say(tr("Dartroom Matrix startet neu"))
    raise AppError(tr("Das Update der Matrix dauert zu lange. Sieh in ihrer App nach."))


# ------------------------------------------------------------ zusammen
def versions(cfg):
    """Nur die installierten Versionen, schnell und ohne Internet: {key: Version}; wer nicht antwortet, fehlt."""
    found = {}
    if have := str((bridge_status(cfg, 2) or {}).get("version", "")):
        found["dartbridge"] = have
    if cfg.matrix_on and cfg.matrix:
        try:
            info = _json(f"http://{cfg.matrix}/api/online", timeout=4)
            if not (info.get("update") or {}).get("state"):
                found["matrix"] = str(info.get("current", ""))
        except ERRORS:
            pass
    return found


def look(cfg, beta):
    """Teile, die es auf diesem Rechner und im Netz gibt; ein Teil, das nicht antwortet, fehlt einfach."""
    found = []
    for get in (lambda: look_bridge(cfg, beta), lambda: look_matrix(cfg)):
        try:
            if part := get():
                found.append(part)
        except ERRORS:
            pass
    return found


def install(cfg, part, say):
    if part.key == "dartbridge":
        install_bridge(cfg, part, say)
    else:
        install_matrix(part, say)
