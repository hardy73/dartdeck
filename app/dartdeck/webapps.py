"""Browser-Apps: Webseiten als Kacheln in „Spielen“. Fuer die beiden Spiele, die DartBridge kennt, schaltet DartDeck dort
den passenden Ausgang ein, dann kommen die Wuerfe jeder Quelle an."""
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser

from . import core
from .core import App, AppError
from .sprache import tr

PORT = 3185        # fuer die API-Simulation. Nicht 3180: Startet DartBridge zuerst, faende Autodarts seinen Port belegt vor
ICONS = core.DATA / "icons"


@dataclass(frozen=True)
class Known:
    package: str
    name: str
    url: str
    icon: str
    output: str                            # Ausgang von DartBridge
    text: str


KNOWN = (
    Known("web.arcadedarts", "Arcade Darts", "https://arcadedarts.vercel.app/", "https://arcadedarts.vercel.app/favicon.svg",
          "autodarts_api", tr("Kleine Arcade-Spiele mit Darts. DartBridge schickt die Würfe direkt an das Spiel, DartDeck "
                              "trägt die Adresse selbst ein.")),
    Known("web.dartcade", "dartcade", "https://play.dartca.de/", "https://play.dartca.de/apple-touch-icon.png",
          "dartcade", tr("Minispiele, X01, Cricket und mehr. Du brauchst ein Konto bei dartcade und koppelst dein Board "
                         "einmal mit einem Code. DartDeck zeigt ihn im Spiel an.")),
)


def known(package):
    return next((k for k in KNOWN if k.package == package), None)


# ---------------------------------------------------------------- DartBridge
def _bridge(cfg, path, body=None, timeout=5):
    """Antwort von DartBridge auf diesem Rechner, None = keine."""
    req = urllib.request.Request(cfg.dartbridge.rstrip("/") + path, None if body is None else json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as r:
            answer = json.loads(r.read())
        return answer if isinstance(answer, dict) else None
    except (OSError, ValueError):
        return None


def _output(status, name):
    """(Einstellungen, Zustand als Text) eines Ausgangs; Einstellungen None = kennt diese DartBridge nicht."""
    conf = ((status.get("config") or {}).get("outputs") or {}).get(name)
    return conf if isinstance(conf, dict) else None, str((status.get("outputs") or {}).get(name) or "")


def connect(cfg, app):
    """Ausgang fuer dieses Spiel einschalten, falls er aus ist. Laeuft im Hintergrund.
    Ergebnis: (Adresse zum Oeffnen, Ausgang, den DartDeck gerade eingeschaltet hat, oder "")"""
    game, new = known(app.package), ""
    if not game:
        return app.url, new
    status = _bridge(cfg, "/api/status")
    if status is None:
        raise AppError(tr("DartBridge antwortet nicht. Ohne DartBridge bekommt {name} keine Würfe.", name=game.name))
    conf, text = _output(status, game.output)
    if conf is None:
        raise AppError(tr("Diese DartBridge kennt {name} noch nicht. Bitte aktualisiere DartBridge.", name=game.name))
    if not conf.get("enabled"):
        change = {"enabled": True}
        if game.output == "autodarts_api" and not conf.get("port"):
            change["port"] = PORT
        status = _bridge(cfg, "/api/config", {"outputs": {game.output: change}}, 15)
        if status is None:
            raise AppError(tr("DartBridge ließ sich nicht für {name} einstellen.", name=game.name))
        new = game.output
        conf, text = _output(status, game.output)
    if game.output == "dartcade":
        if not (conf or {}).get("paired") and "abgelaufen" in text:
            _bridge(cfg, "/api/dartcade/pair", {}, 15)         # beim Koppeln laufen die Codes irgendwann aus
        return game.url, new
    port = re.search(r"Port (\d+)", text)
    if not port or text.startswith("Fehler"):
        raise AppError(tr("DartBridge kann die Würfe gerade nicht an {name} schicken.", name=game.name) + (f"\n\n{text}" if text else ""))
    return f"{game.url}#dartdeck=localhost:{port[1]}", new      # brett.js traegt sie im Spiel ein


def disconnect(cfg, output):
    """Ausgang wieder ausschalten. Laeuft im Hintergrund."""
    _bridge(cfg, "/api/config", {"outputs": {output: {"enabled": False}}}, 15)


# ---------------------------------------------------------------- Seiten aus dem Netz
class Head(HTMLParser):
    """Titel und Symbole einer Seite."""

    def __init__(self):
        super().__init__()
        self.title, self.site, self.icons, self.inside = "", "", [], False

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        self.inside = tag == "title" and not self.title
        if tag == "meta" and (a.get("name") == "application-name" or a.get("property") == "og:site_name"):
            self.site = self.site or a.get("content", "").strip()
        rel = a.get("rel", "").lower().split()
        if tag == "link" and a.get("href"):
            if "apple-touch-icon" in rel:
                self.icons.insert(0, a["href"])
            elif "icon" in rel:
                self.icons.append(a["href"])

    def handle_endtag(self, _):
        self.inside = False

    def handle_data(self, data):
        if self.inside:
            self.title += data


def _load(url, limit, timeout=15):
    """(Inhalt, endgueltige Adresse)"""
    req = urllib.request.Request(url, headers={"User-Agent": core.UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit), r.url


def _image(data):
    """Bild lesen, SVG gross genug; leer, wenn nichts zu sehen ist."""
    from PySide6.QtCore import QBuffer, QByteArray, QSize, Qt
    from PySide6.QtGui import QImage, QImageReader
    store = QByteArray(data)
    buffer = QBuffer(store)
    reader = QImageReader(buffer)
    size = reader.size()
    if size.isValid() and bytes(reader.format()) in (b"svg", b"svgz"):
        reader.setScaledSize(size.scaled(QSize(256, 256), Qt.KeepAspectRatio))     # scharf statt 32 Punkte gross
    image = reader.read()
    small = image.scaled(16, 16)
    seen = any(small.pixelColor(x, y).alpha() > 20 for x in range(small.width()) for y in range(small.height()))
    return image if seen else QImage()


def save_icon(package, url):
    """Symbol als PNG ablegen. Ergebnis: Pfad, "" = nichts Brauchbares."""
    target = ICONS / f"{package}.png"
    if target.exists():
        return str(target)
    if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        return ""
    try:
        data = _load(url, 2 << 20)[0]
    except (OSError, ValueError):
        return ""
    image = _image(data)
    if image.isNull() and b"<svg" in data:         # Farben in "style" und Masken versteht Qt nicht
        image = _image(re.sub(rb'\sstyle="[^"]*"|<mask.*?</mask>|<g mask=.*(?=</svg>)', b"", data, flags=re.S))
    if image.isNull():
        return ""
    ICONS.mkdir(parents=True, exist_ok=True)
    return str(target) if image.save(str(target), "PNG") else ""


def address(text):
    """Eingabe zu einer Adresse machen, "" = keine."""
    text = text.strip()
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urllib.parse.urlsplit(text)
        good = parts.scheme in ("http", "https") and re.fullmatch(r"[\w.-]+", parts.hostname or "") and "." in parts.hostname
        return text if good and parts.port != 0 and not re.search(r"\s", text) else ""
    except ValueError:
        return ""


def look(url):
    """Eigene Seite als App vorbereiten. Laeuft im Hintergrund."""
    try:
        data, final = _load(url, 1 << 20)
    except urllib.error.HTTPError as e:
        raise AppError(tr("Die Seite antwortet mit Fehler {code}. Stimmt die Adresse?", code=e.code)) from e
    except (OSError, ValueError) as e:
        raise AppError(tr("Die Seite ist nicht erreichbar. Prüfe die Adresse und das Internet.")) from e
    if data.startswith(b"PK"):
        raise AppError(tr("Das ist eine Datei und keine Webseite. Nimm dafür „Android-App laden“."))
    head = Head()
    head.feed(data.decode(errors="replace"))
    host = urllib.parse.urlsplit(url).hostname.removeprefix("www.")
    name = head.site or re.split(r"\s+[|–—-]\s+", " ".join(head.title.split()))[0] or host
    package = "web." + hashlib.sha256(url.encode()).hexdigest()[:12]
    icon = ""
    for link in [*head.icons[:3], "/favicon.ico"]:
        if icon := save_icon(package, urllib.parse.urljoin(final, link)):
            break
    return App(package, name[:40], icon=icon, url=url)


# ---------------------------------------------------------------- Liste
def add(cfg, app):
    cfg.web = [a for a in cfg.web if a.package != app.package] + [app]
    cfg.save()


def forget(cfg, app):
    cfg.web = [a for a in cfg.web if a.package != app.package]
    cfg.hidden = [p for p in cfg.hidden if p != app.package]
    cfg.save()
    if not known(app.package):             # das Symbol der bekannten Spiele zeigt „Apps verwalten“ weiter
        (ICONS / f"{app.package}.png").unlink(missing_ok=True)
