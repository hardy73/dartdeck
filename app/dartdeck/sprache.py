"""Sprache von DartDeck. Jede Sprache ist eine Datei in sprachen/: Name, Fedora-Locale, Tastatur, Android-Sprache und
Texte. Schluessel ist der deutsche Text im Programm; fehlt eine Uebersetzung, erscheint er selbst. Eine weitere Sprache
braucht nur eine weitere Datei. Umgeschaltet wird mit einem Neustart von DartDeck, deshalb steht alles beim Laden fest."""
import json
import os
import re
from pathlib import Path

DATA = Path(os.environ.get("DARTDECK_HOME")
            or Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "dartdeck")
FOLDER = Path(__file__).resolve().with_name("sprachen")
LANGUAGES = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted(FOLDER.glob("*.json"))}


def of_system(other="en"):
    """Sprache der Anmeldung, wenn DartDeck sie kann; sonst other."""
    text = next((v for v in map(os.environ.get, ("LC_ALL", "LC_MESSAGES", "LANG")) if v), "")
    return text[:2] if text[:2] in LANGUAGES else other


def chosen():
    """In DartDeck gewaehlte Sprache, "" = noch nie umgestellt."""
    try:
        code = json.loads((DATA / "config.json").read_text())["language"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return code if isinstance(code, str) and code in LANGUAGES else ""


CODE = chosen() or of_system()
INFO = LANGUAGES[CODE]
TEXTS = INFO["texts"]


def tr(text, /, **values):
    """Text in der eingestellten Sprache; values fuellt die {Platzhalter}."""
    text = TEXTS.get(text, text)
    return text.format(**values) if values else text


def _pattern(key):
    parts = re.split(r"\{(\w+)\}", key)
    return re.compile("".join(re.escape(p) if i % 2 == 0 else f"(?P<{p}>.+?)" for i, p in enumerate(parts)), re.DOTALL)


# das Muster mit dem meisten festen Text zuerst: „Installiere Paket {number} von {count}“ vor „Installiere {name}“
PATTERNS = [(_pattern(k), TEXTS[k]) for k in sorted((k for k in TEXTS if re.search(r"\{\w+\}", k)),
                                                    key=lambda k: -len(re.sub(r"\{\w+\}", "", k)))]


def incoming(text):
    """Meldung eines Root-Helfers uebersetzen: Die Helfer sprechen immer deutsch, Zahlen und Namen sind schon drin."""
    text = text.removeprefix("ValueError: ")       # so meldet wd_helper.py seine eigenen Einwaende
    if text in TEXTS or not TEXTS:
        return tr(text)
    for pattern, new in PATTERNS:
        if m := pattern.fullmatch(text):
            return new.format(**m.groupdict())
    head, gap, rest = text.partition("\n\n")       # Meldung, darunter das Protokoll eines Befehls
    return tr(head) + gap + rest


def environment():
    """Damit auch Qt, Chromium und DartBridge im eingebauten Browser die gewaehlte Sprache sprechen. Fedora selbst
    uebernimmt sie erst mit der naechsten Anmeldung."""
    if chosen() and of_system("") != CODE:
        for key in ("LC_ALL", "LC_MESSAGES"):
            os.environ.pop(key, None)
        os.environ["LANG"], os.environ["LANGUAGE"] = INFO["locale"], CODE
