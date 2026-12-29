#!/usr/bin/python3
"""Prueft die Sprachdateien: Fehlen Texte, sind welche ueberfluessig, stimmen Platzhalter und Raender?"""
import ast
import json
import pathlib
import re
import sys

APP = pathlib.Path(__file__).resolve().parents[1] / "app/dartdeck"
# Meldungen der Helfer mit eingesetzten Werten; der Pruefer kann sie nicht selbst ableiten
HELPER = re.compile(r"Paket \{number\}|\{done\} von \{size\} MB|^DartDeck \{(old|new)\}|^Android antwortet nicht \(|^Installation nicht möglich: ")


def wanted():
    found = set(re.findall(r'root\.tr\("([^"]+)"\)', (APP / "fenster.qml").read_text()))
    for path in APP.glob("*.py"):
        for n in ast.walk(ast.parse(path.read_text())):
            if not isinstance(n, ast.Call):
                continue
            name, args = getattr(n.func, "id", ""), []
            if name == "tr":
                args = n.args[:1]
            elif path.name.endswith("_helper.py"):
                args = (n.args if name in ("say", "Problem", "ValueError") else []) + [
                    k.value for k in n.keywords if k.arg == "must"]
            found |= {a.value for a in args if isinstance(a, ast.Constant) and a.value}
    return found


def main():
    need, bad = wanted(), 0
    for path in sorted((APP / "sprachen").glob("*.json")):
        data = json.loads(path.read_text())
        texts = data["texts"]
        if not texts:                          # Deutsch steht im Programm
            continue
        problems = [f"fehlt: {k!r}" for k in sorted(need - texts.keys())]
        problems += [f"ueberfluessig: {k!r}" for k in texts if k not in need and not HELPER.search(k)]
        for k, v in texts.items():
            if set(re.findall(r"\{\w+\}", k)) != set(re.findall(r"\{\w+\}", v)):
                problems.append(f"Platzhalter: {k!r}")
            if [len(k) - len(k.lstrip()), len(k) - len(k.rstrip())] != [len(v) - len(v.lstrip()), len(v) - len(v.rstrip())]:
                problems.append(f"Rand: {k!r}")
        print(f"{path.stem}: {len(texts)} Texte, {len(problems)} Probleme", *problems, sep="\n  ")
        bad += len(problems)
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
