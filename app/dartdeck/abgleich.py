"""Abgleich der Designs mit DartBridge in beide Richtungen: aktuelles Design, eigene Designs, Vorlagen und Logos.

Verglichen wird mit dem Stand, den beide zuletzt gemeinsam hatten. So ist klar, welche Seite etwas geaendert oder
geloescht hat. Haben beide dasselbe Design geaendert, bleiben beide Fassungen. Bevor etwas ersetzt oder geloescht wird,
kommt es in eine Sicherung. Ohne Qt; nur das Vorschaubild fuer DartBridge zeichnet jemand anderes (thumb).
"""
import copy
import json
import re
import time
import urllib.error
import urllib.request

from . import designs
from .designs import FIXED, FOLDER, MOST, NAMES, clean
from .sprache import tr

BASE = FOLDER / "abgleich.json"            # letzter gemeinsamer Stand
BACKUPS = 10
LOGO_MOST = 600_000                        # groessere nimmt DartBridge nicht an
PICTURE = re.compile(r"data:image/(webp|png|jpeg);base64,[A-Za-z0-9+/=]+")
OURS, THEIRS = "DARTDECK", "DARTBRIDGE"    # jedes Programm schreibt von Haus aus seinen eigenen Namen aufs Board


class Problem(Exception):
    """Der Abgleich ging nicht. gone = DartBridge antwortet nicht"""

    def __init__(self, text, gone=False):
        super().__init__(text)
        self.gone = gone


# ---------------------------------------------------------------- Rechnen
def _plain(st):
    st = clean(st)
    del st["sel"]
    return st


def _same(a, b):
    """Zwei gespeicherte Designs mit demselben Namen und Inhalt"""
    return a is not None and b is not None and a["name"] == b["name"] and _plain(a["st"]) == _plain(b["st"])


def _age(x):
    return -int(x["id"][1:])               # die Kennung ist die Zeit, neue stehen vorn


def _new_id(taken):
    n = int(time.time() * 1000)
    while f"e{n}" in taken:
        n += 1
    return f"e{n}"


def _free(name, taken):
    out, i = name[:20], 2
    while out in taken:
        out, i = f"{name[:17]} {i}", i + 1
    return out


def unsaved(side):
    """Hat das aktuelle Design dieser Seite Aenderungen, die in keinem gespeicherten stecken?"""
    now = _plain(side["now"])
    return all(now != _plain(x["st"]) for x in side["own"]) and all(now != _plain(designs.template(k)) for k in NAMES)


def _title(side):
    sel = side["now"]["sel"]
    return next((x["name"] for x in side["own"] if x["id"] == sel), NAMES[side["now"]["d"]])


def merge(base, here, there, follow=False):
    """Beide Seiten zusammenfuehren: (hier, dort, gemeinsam, uebrig). Jede Seite ist {"now", "own", "gone"}, there["now"]
    darf None sein. base None = erster Abgleich; dann bleibt alles erhalten, und das aktuelle Design kommt von hier, mit
    follow aus DartBridge. uebrig = so viele Designs passen nicht mehr auf beide Seiten."""
    here, there = copy.deepcopy(here), copy.deepcopy(there)
    first = base is None
    base = base or {"now": None, "own": [], "gone": []}
    h, t, b = ({x["id"]: x for x in side["own"]} for side in (here, there, base))
    renamed = {}
    if first:                              # dasselbe Design unter zwei Kennungen
        for ident, x in list(h.items()):
            twin = next((k for k, y in t.items() if k not in h and _same(x, y)), None)
            if twin and ident not in t:
                h[twin] = {**h.pop(ident), "id": twin}
                renamed[ident] = twin
    both, clash = {}, []                   # both: was nachher auf beiden Seiten stehen soll
    for ident in {**h, **t}:
        x, y, z = h.get(ident), t.get(ident), b.get(ident)
        if x and y:
            if _same(x, y) or _same(y, z):
                both[ident] = x
            elif _same(x, z):
                both[ident] = y
            else:
                clash.append(ident)
        elif not _same(x or y, z):         # neu oder hier geaendert und dort geloescht: behalten
            both[ident] = x or y
    left = 0
    for i, ident in enumerate(clash):
        if len(both) + len(clash) - i + 1 > MOST:
            left += 1                      # kein Platz fuer beide Fassungen: vorerst behaelt jede Seite ihre
            continue
        both[ident] = t[ident]
        copy_id = _new_id({*both, *h, *t})
        both[copy_id] = {**h[ident], "id": copy_id, "name": _free(h[ident]["name"], {x["name"] for x in both.values()})}
        renamed[ident] = copy_id
        h[copy_id] = both[copy_id]
    stuck = [i for i in clash if i not in both]

    # Das aktuelle Design
    mine, theirs, old = here["now"], there["now"], base["now"]
    if mine["sel"] in renamed and (first or not theirs or theirs["sel"] != mine["sel"] or clean(mine) != clean(theirs)):
        mine = {**mine, "sel": renamed[mine["sel"]]}
    if theirs is None or clean(here["now"]) == clean(theirs) or (old and clean(theirs) == clean(old)):
        now = mine
    elif (follow and first) or (old and clean(here["now"]) == clean(old)):
        now = theirs
    else:
        now = mine                         # beide geaendert: hier gilt, was hier zu sehen ist
    if theirs is not None and now is mine and _plain(theirs) != _plain(old or here["now"]) \
            and _plain(mine) != _plain(theirs) and unsaved(there) and len(both) + len(stuck) < MOST:
        ident = _new_id({*both, *h, *t})
        both[ident] = {"id": ident, "name": _free(_title(there), {x["name"] for x in both.values()}), "st": clean(theirs)}

    # Mehr als zwoelf: Jede Seite behaelt zuerst, was sie schon hat
    def side(has):
        out = [has[i] for i in stuck]
        order = sorted(both.values(), key=lambda x: (x["id"] not in has, _age(x)))
        return sorted(out + order[:MOST - len(out)], key=_age)
    own_h, own_t = side(h), side(t)
    common = {x["id"] for x in own_h} & {x["id"] for x in own_t} & set(both)
    left += len(both) - len(common)
    gone = [k for k in NAMES if k not in FIXED and _gone(k, base["gone"], here["gone"], there["gone"], first)]
    shared = [x for x in own_h if x["id"] in common] + [b[i] for i in stuck if i in b]
    return ({"now": now, "own": own_h, "gone": gone}, {"now": now, "own": own_t, "gone": gone},
            {"now": now, "own": sorted(shared, key=_age), "gone": gone}, left)


def _gone(key, old, a, b, first):
    if (key in a) == (key in b):
        return key in a
    return not first and key not in old    # nur eine Seite hat geschaltet; beim ersten Mal lieber zeigen


def loses(before, after):
    """Verliert diese Seite gespeicherte Designs oder ein ungespeichertes aktuelles?"""
    kept = [_plain(x["st"]) for x in after["own"]]
    return any(_plain(x["st"]) not in kept for x in before["own"])


# ---------------------------------------------------------------- Uebertragen
def _named(st, old, new):
    return {**st, "name": new} if st["name"] == old else st


def _side(now, own, gone, old, new):
    return {"now": now and _named(clean(now), old, new),
            "own": [{"id": x["id"], "name": x["name"], "st": _named(clean(x["st"]), old, new)} for x in own], "gone": gone}


class Bridge:
    """Die Designs in DartBridge"""

    def __init__(self, address, thumb):
        self.address, self.thumb = address.rstrip("/"), thumb
        self.board, self.raw = {}, {}

    def ask(self, path, body=None, missing=False):
        """Antwort als Bytes; missing: None statt Fehler, wenn es das nicht gibt"""
        req = urllib.request.Request(self.address + path, data=body,
                                     headers={"Content-Type": "application/json"} if body else {})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=6) as r:
                return r.read(12 << 20)
        except urllib.error.HTTPError as e:
            if e.code == 404 and missing:
                return None
            if e.code == 507:
                raise Problem(tr("Der Speicher von DartBridge ist voll.")) from e
            raise Problem(tr("DartBridge hat die Designs nicht angenommen ({error}).", error=e.code)) from e
        except OSError as e:
            raise Problem(tr("DartBridge ist gerade nicht erreichbar."), True) from e

    def look(self):
        try:
            board = json.loads(self.ask("/api/status"))["config"].get("board")
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise Problem(tr("DartBridge ist gerade nicht erreichbar."), True) from e
        self.board = board if isinstance(board, dict) else {}
        return self.board

    def library(self):
        data = self.ask("/api/board/lib", missing=True) if self.board.get("lib") else None
        try:
            raw = json.loads(data) if data else {}
        except ValueError as e:
            raise Problem(tr("Die Designs von DartBridge sind nicht lesbar.")) from e
        return raw if isinstance(raw, dict) else {}

    def read(self):
        self.raw = self.library()
        own, seen = [], set()
        for x in self.raw.get("own") if isinstance(self.raw.get("own"), list) else []:
            if isinstance(x, dict) and re.fullmatch(r"e\d+", str(x.get("id"))) and x["id"] not in seen:
                seen.add(x["id"])
                own.append({"id": x["id"], "name": str(x.get("name") or "?")[:20],
                            "st": {"name": THEIRS} | (x["st"] if isinstance(x.get("st"), dict) else {})})
        gone = self.raw.get("gone") if isinstance(self.raw.get("gone"), list) else []
        now = {"name": THEIRS} | self.board if self.board.get("d") else None
        return _side(now, own, [k for k in NAMES if k in gone and k not in FIXED], THEIRS, OURS)

    # ------------------------------------------------------------ Logos
    def fetch_logos(self, styles):
        """Fehlende Logos holen, bevor hier ein Design darauf verweist."""
        for ident, n in _logos(styles):
            f = designs.logo_file(ident)
            if f.exists():
                continue
            data = self.ask(f"/api/board/logo?id={ident}", missing=True) or self.ask(f"/api/board/logo?n={n}", missing=True)
            try:
                o = json.loads(data) if data else {}
                if PICTURE.fullmatch(o["src"]) and PICTURE.fullmatch(o["cut"]):
                    designs.write(f, json.dumps({"src": o["src"], "cut": o["cut"]}, separators=(",", ":")))
            except (ValueError, KeyError, TypeError):
                pass                       # dann steht dort das Zeichen von DartDeck

    def send_logos(self, styles):
        for ident, _ in _logos(styles):
            try:
                o = json.loads(designs.logo_file(ident).read_text())
                body = json.dumps({"src": o["src"], "cut": o["cut"]}, separators=(",", ":")).encode()
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if len(body) <= LOGO_MOST and self.ask(f"/api/board/logo?id={ident}", missing=True) is None:
                self.ask(f"/api/board/logo?id={ident}", body)

    # ------------------------------------------------------------ Schreiben
    def write(self, before, after):
        """Aus before soll after werden. Liegt inzwischen etwas Neues da, bleibt alles, wie es ist."""
        lib = (before["own"], before["gone"]) != (after["own"], after["gone"])
        now = before["now"] is None or clean(before["now"]) != clean(after["now"])
        if not lib and not now:
            return
        known = [x["st"] for x in before["own"]] + ([before["now"]] if before["now"] else [])
        self.send_logos([x for x in [after["now"], *(x["st"] for x in after["own"])] if x not in known])
        old, stamp = dict(self.board), self.board.get("lib") or 0
        body = None
        if lib:
            pics = {x["id"]: x.get("pic") for x in self.raw.get("own", []) if isinstance(x, dict) and "id" in x}
            was = {x["id"]: x["st"] for x in before["own"]}
            own = []
            for x in after["own"]:
                pic = pics.get(x["id"]) if was.get(x["id"]) == x["st"] else None
                st = _named(clean(x["st"]), OURS, THEIRS)
                del st["sel"]
                own.append({"id": x["id"], "name": x["name"], "st": st, "pic": pic or self.thumb(x["st"])})
            body = json.dumps({"own": own, "gone": after["gone"]}, ensure_ascii=False, separators=(",", ":")).encode()
        if self.look() != old:
            raise Again
        patch = {"rev": int(time.time() * 1000) % 1_000_000_000}
        if lib:
            self.ask("/api/board/lib", body)
            patch["lib"] = stamp = max(int(time.time()), int(stamp) + 1)
        if now:                            # DartBridge fuehrt zusammen: leer = Farbe der Vorlage
            st = _named(clean(after["now"]), OURS, THEIRS)
            patch |= st | {"own": {k: st["own"].get(k, "") for k in designs.COLORS}}
        self.ask("/api/config", json.dumps({"board": patch}).encode())
        self.look()


class Again(Exception):
    """In DartBridge hat sich waehrenddessen etwas geaendert: beim naechsten Mal"""


def _logos(styles):
    return sorted({(st[f"lv{n}"], n) for st in styles for n in (1, 2) if st[f"lv{n}"]})


# ---------------------------------------------------------------- Merken
def load():
    try:
        o = json.loads(BASE.read_text())
        return {"now": clean(o["now"]), "own": [{**x, "st": clean(x["st"])} for x in o["own"]], "gone": list(o["gone"])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def store(base):
    designs.write(BASE, json.dumps(base, ensure_ascii=False))


def forget():
    """Abgleich aus: Der naechste ist wieder ein erster und loescht nichts."""
    BASE.unlink(missing_ok=True)


def back_up(here, there):
    name = FOLDER / f"sicherung-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() // 1000 % 1_000_000:06}.json"
    designs.write(name, json.dumps({"here": here, "there": there}, ensure_ascii=False))
    for f in sorted(FOLDER.glob("sicherung-*.json"))[:-BACKUPS]:
        f.unlink(missing_ok=True)


def lost(own, now):
    """Designs aus den Sicherungen, die es nicht mehr gibt, die neuesten zuerst: [{"id", "name", "st"}]"""
    seen = [_plain(now)] + [_plain(x["st"]) for x in own] + [_plain(designs.template(k)) for k in NAMES]
    out = []
    for f in sorted(FOLDER.glob("sicherung-*.json"), reverse=True):
        try:
            sides = json.loads(f.read_text())
            for side in (sides["there"], sides["here"]):
                now = [{"id": "", "name": _title(side), "st": side["now"]}] if side["now"] else []
                for x in side["own"] + now:
                    if _plain(x["st"]) not in seen:
                        seen.append(_plain(x["st"]))
                        out.append({"id": f"v{len(out)}", "name": str(x["name"])[:20], "st": clean(x["st"])})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out[:MOST]


# ---------------------------------------------------------------- Ablauf
def run(address, here, base, follow, thumb, last=None):
    """Einmal abgleichen. Ergebnis (neuer Stand hier, gemeinsamer Stand, uebrig, Merker) oder None = nichts zu tun.
    last = Merker vom letzten Mal: Hat sich seitdem auf keiner Seite etwas getan, genuegt eine Abfrage."""
    bridge = Bridge(address, thumb)
    board = bridge.look()
    if last == (here, board):
        return None
    there = bridge.read()
    new_here, new_there, shared, left = merge(base, here, there, follow)
    bridge.fetch_logos([new_here["now"], *(x["st"] for x in new_here["own"])])
    overrun = there["now"] and clean(new_there["now"]) != clean(there["now"]) and unsaved(there) \
        and (base is None or clean(there["now"]) != clean(base["now"]))
    if (base is None and (here["own"] or there["own"] or overrun)) or loses(here, new_here) or loses(there, new_there) \
            or overrun:
        back_up(here, there)
    bridge.write(there, new_there)
    return new_here, shared, left, (new_here, bridge.board)
