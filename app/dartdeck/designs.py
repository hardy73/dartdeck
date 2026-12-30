"""Eigene Designs des Dartboards: der aktuelle Stand, gespeicherte Designs und Logos.

Alles im Format von DartBridge (config.board und /api/board/lib), damit sich beide Programme austauschen koennen. Ohne Qt.
"""
import copy
import json
import math
import re
import threading
import time

from . import core

FOLDER = core.DATA / "designs"
FILE = FOLDER / "designs.json"
MOST = 12                                  # so viele eigene Designs fasst DartBridge
FIXED = ("light", "dark")                  # diese Vorlagen bleiben immer da
COLORS = ("surround", "dark", "light", "red", "green", "wire")
FONTS = ("sg", "osw", "cp", "lb", "pac", "rig")
NAMES = {"light": "Light", "dark": "Dark", "gold": "Dark Gold", "ocean": "Ocean", "royal": "Royal", "neon": "Neon",
         "retro": "Retro", "pink": "Pink", "lime": "Lime"}
LOGO = {"size": 65, "rot": 0, "rad": 0, "side": 0, "mono": False, "col": "#e6d9bb"}
LENGTH = {"name": 24, "sub": 16}           # so lang duerfen die beiden Texte sein
_lock = threading.Lock()


def color(value):
    value = str(value or "").lower()
    return value if re.fullmatch("#[0-9a-f]{6}", value) else ""


def number(value, low, high, default):
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return max(low, min(high, value)) if ok else default


def template(key="light"):
    """Eine Vorlage als vollstaendiges Design."""
    key = key if key in NAMES else "light"
    st = {"d": key, "own": {}, "ring": "", "split": False, "num": "", "name": "DARTDECK", "sub": NAMES[key].upper(),
          "nfont": "sg", "nbold": True, "nitalic": False, "noutline": False, "sel": key}
    for n, size in ((1, 9.5), (2, 8)):
        st |= {f"font{n}": "sg", f"bold{n}": True, f"italic{n}": False, f"outline{n}": False, f"size{n}": size,
               f"kind{n}": "text", f"l{n}": dict(LOGO), f"lv{n}": 0}
    return st


def clean(o):
    """Nur bekannte und gueltige Werte uebernehmen."""
    o = o if isinstance(o, dict) else {}
    st = template(o.get("d"))
    own = o.get("own") if isinstance(o.get("own"), dict) else {}
    st["own"] = {k: c for k in COLORS if (c := color(own.get(k)))}
    st |= {"ring": color(o.get("ring")), "num": color(o.get("num")), "split": bool(o.get("split"))}
    for key, length in LENGTH.items():
        if o.get(key) is not None:
            st[key] = str(o[key])[:length]
    for n in (1, 2):                       # bis DartBridge 0.56.0 galt eine Schrift fuer beide Texte
        def get(k, n=n):
            return o.get(f"{k}{n}", o.get(k))
        if get("font") in FONTS:
            st[f"font{n}"] = get("font")
        st |= {f"bold{n}": get("bold") is not False, f"italic{n}": bool(get("italic")), f"outline{n}": bool(get("outline")),
               f"size{n}": number(o.get(f"size{n}"), 5, 20, st[f"size{n}"]),
               f"kind{n}": "logo" if o.get(f"kind{n}") == "logo" else "text",
               f"lv{n}": int(number(o.get(f"lv{n}"), 0, 1e15, 0))}
        x = o.get(f"l{n}") if isinstance(o.get(f"l{n}"), dict) else {}
        st[f"l{n}"] = {"size": number(x.get("size"), 20, 100, 65), "rot": number(x.get("rot"), -180, 180, 0),
                       "rad": number(x.get("rad"), -8, 8, 0), "side": number(x.get("side"), -20, 20, 0),
                       "mono": bool(x.get("mono")), "col": color(x.get("col")) or LOGO["col"]}
    if o.get("nfont") in FONTS:
        st["nfont"] = o["nfont"]
    st |= {"nbold": o.get("nbold") is not False, "nitalic": bool(o.get("nitalic")), "noutline": bool(o.get("noutline"))}
    sel = str(o.get("sel") or "")
    st["sel"] = sel if sel in NAMES or re.fullmatch(r"e\d+", sel) else st["d"]
    return st


def same(a, b):
    a, b = clean(a), clean(b)
    return a | {"sel": ""} == b | {"sel": ""}


def logo_file(ident):
    return FOLDER / f"l{int(ident)}.json"


def write(path, text):
    """Ganz oder gar nicht, auch wenn der Strom ausfaellt."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".neu")
    tmp.write_text(text)
    tmp.replace(path)


class Designs:
    """now = aktueller Stand, own = [{"id", "name", "st"}], gone = ausgeblendete Vorlagen"""

    def __init__(self, start="light"):
        try:
            raw = json.loads(FILE.read_text())
            raw = raw if isinstance(raw, dict) else {}
        except FileNotFoundError:
            raw = {}
        except (OSError, ValueError):      # beschaedigt: aufheben statt ueberschreiben
            FILE.replace(FILE.with_suffix(".defekt"))
            raw = {}
        self.now = clean(raw["now"]) if raw.get("now") else template(start)
        self.own, seen = [], set()
        for x in raw.get("own") if isinstance(raw.get("own"), list) else []:
            if isinstance(x, dict) and re.fullmatch(r"e\d+", str(x.get("id"))) and x["id"] not in seen:
                seen.add(x["id"])
                self.own.append({"id": x["id"], "name": str(x.get("name") or "?")[:20], "st": clean(x.get("st"))})
        gone = raw.get("gone") if isinstance(raw.get("gone"), list) else []
        self.gone = [k for k in NAMES if k in gone and k not in FIXED]

    def save(self):
        with _lock:
            write(FILE, json.dumps({"now": self.now, "own": self.own, "gone": self.gone}, indent=1, ensure_ascii=False))

    # ------------------------------------------------------------ Nachsehen
    def mine(self, ident=None):
        """Das gewaehlte eigene Design, None = eine Vorlage ist gewaehlt."""
        ident = self.now["sel"] if ident is None else ident
        return next((x for x in self.own if x["id"] == ident), None)

    def selected(self):
        return self.now["sel"] if self.mine() or self.now["sel"] in NAMES else self.now["d"]

    def name(self):
        mine = self.mine()
        return mine["name"] if mine else NAMES[self.selected()]

    def changed(self):
        mine = self.mine()
        return not same(self.now, mine["st"] if mine else template(self.selected()))

    def templates(self):
        return [k for k in NAMES if k not in self.gone]

    def free(self, name):
        """Ein Name, den es noch nicht gibt."""
        out, i = name[:20], 2
        while any(x["name"] == out for x in self.own):
            out, i = f"{name[:17]} {i}", i + 1
        return out

    # ------------------------------------------------------------ Aendern
    def snapshot(self):
        return copy.deepcopy((self.now, self.own, self.gone))

    def restore(self, before):
        self.now, self.own, self.gone = copy.deepcopy(before)

    def pick(self, key):
        """Ein eigenes Design bringt alles mit, eine Vorlage aendert nur die Farben."""
        if mine := self.mine(key):
            self.now = copy.deepcopy(mine["st"]) | {"sel": key}
        elif key in NAMES:
            old = NAMES[self.now["d"]].upper()
            self.now |= {"d": key, "sel": key, "own": {}, "ring": "", "split": False, "num": ""}
            if self.now["sub"] == old:
                self.now["sub"] = NAMES[key].upper()

    def keep(self, name, ident=None):
        """Aktuellen Stand speichern, ohne ident als neues Design. False = kein Platz mehr."""
        mine = self.mine(ident) if ident else None
        if not mine:
            if len(self.own) >= MOST:
                return False
            number_ = int(time.time() * 1000)
            while self.mine(f"e{number_}"):
                number_ += 1
            mine = {"id": f"e{number_}"}
            self.own.insert(0, mine)
        self.now["sel"] = mine["id"]
        mine |= {"name": name[:20], "st": clean(self.now)}
        return True

    def drop(self):
        """Gewaehltes Design loeschen oder die Vorlage ausblenden; danach gilt Light."""
        key = self.selected()
        if mine := self.mine():
            self.own.remove(mine)
            self.now = template()
        elif key not in FIXED:
            self.gone.append(key)
            self.pick("light")

    # ------------------------------------------------------------ Logos
    def tidy(self):
        """Logos loeschen, die seit einer Stunde kein Design mehr benutzt; so lange geht noch „Rueckgaengig“."""
        used = {st[k] for st in [self.now, *(x["st"] for x in self.own)] for k in ("lv1", "lv2")}
        for f in FOLDER.glob("l*.json"):
            if f.stem[1:].isdigit() and int(f.stem[1:]) not in used and time.time() - f.stat().st_mtime > 3600:
                f.unlink(missing_ok=True)
