"""Uebernimmt die Pakete aus pakete.txt ohne Netz aus einer alten Python-Umgebung in eine neue.

Aufruf: umgebung.py ALT NEU   (Ende 3: ALT fehlt, ist unvollstaendig oder passt nicht zu diesem Python)
Jede Datei wird mit der Pruefsumme aus dem Paket verglichen. Startskripte (bin/) enthalten alte Pfade und entfallen.
"""
import base64
import hashlib
import re
import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path

old, new = Path(sys.argv[1]), Path(sys.argv[2])


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def stop(why):
    print(f"Alte Python-Umgebung nicht verwendbar: {why}", file=sys.stderr)
    sys.exit(3)


sites = [old / lib / f"python{sys.version_info.major}.{sys.version_info.minor}/site-packages" for lib in ("lib64", "lib")]
have = {norm(d.metadata["Name"]): d for d in distributions(path=[str(s) for s in sites if s.is_dir()])}
lines = Path(__file__).with_name("pakete.txt").read_text().splitlines()
want = {norm(n): v for n, v in (x.split("==") for x in lines if x and x[0] != "#")}
for name, version in want.items():
    if name not in have or have[name].version != version:
        stop(f"{name} {version} fehlt")
    for r in have[name].requires or []:
        if "extra ==" not in r and norm(re.match(r"[\w.-]+", r)[0]) not in want:
            stop(f"{name} braucht {r}, das steht nicht in pakete.txt")
count = 0
for name in want:
    for f in have[name].files:
        if ".." in f.parts or f.suffix == ".pyc":
            continue
        src = Path(f.locate())
        if not src.is_file():
            stop(f"{src} fehlt")
        if f.hash and f.hash.mode == "sha256":
            digest = base64.urlsafe_b64encode(hashlib.sha256(src.read_bytes()).digest()).rstrip(b"=").decode()
            if digest != f.hash.value:
                stop(f"{src} ist verändert")
        dst = new / src.relative_to(old)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        count += 1
print(f"  {len(want)} Pakete, {count} Dateien übernommen")
