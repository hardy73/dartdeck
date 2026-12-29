"""Sucht aktuelle APK-Versionen der Dart-Apps auf mehreren Portalen (Bibliothek: apksearch).

Jedes Portal laeuft in einem eigenen Prozess mit Zeitlimit: apksearch kennt keines, und ein Portal,
das haengt oder sein Seitenformat aendert, darf die anderen nicht aufhalten.
"""
import html
import json
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from . import sprache

UA = "Mozilla/5.0 (X11; Linux x86_64) DartDeck/1.0"
SITES = ("APKPure", "APKCombo", "APKFab", "Aptoide")
TIMEOUT = 30
PLAY = "https://play.google.com/store/apps/details?id="

# Stand der DartBridge-Profile; laeuft DartBridge, gilt deren aktuelle Liste
BUILTIN = (
    ("jp.luxza.granboard", "GranBoard", "LUXZA"), ("jp.luxza.GranDarts", "GranDarts", "LUXZA"),
    ("com.spoplatform.homedartsbeat", "DartsBeat Home", "SpoPlatform"),
    ("com.dartslive.dlhome", "DARTSLIVE Home", "DARTSLIVE"),
    ("com.genkontech.guzv3", "Guz World", "The Darts Factory"),
    ("com.sdbplay2.sdb", "SDBplay 2", "Winscend Tech"),
    ("tw.com.letswin.vdartsgame", "VDartsGame", "Letswin (VDarts)"),
)


@dataclass
class Found:
    version: str
    url: str
    site: str
    page: str


def version_key(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:5])


def is_newer(new, old):
    a, b = version_key(new), version_key(old)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def dart_apps(cfg):
    """[(Paketname, Name, Hersteller)] aus DartBridge, sonst die eingebaute Liste."""
    apps = {}
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(cfg.dartbridge.rstrip("/") + "/api/status", timeout=3) as r:
            for profile in json.loads(r.read()).get("profiles") or []:
                for a in profile.get("apps") or []:
                    q = urllib.parse.parse_qs(urllib.parse.urlsplit(str(a.get("android", ""))).query)
                    pkg = (q.get("id") or [""])[0]
                    if re.fullmatch(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+", pkg):
                        apps[pkg] = (pkg, str(a.get("name") or pkg), str(a.get("maker") or ""))
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return sorted(apps.values() or BUILTIN, key=lambda a: a[1].casefold())


def play_info(package):
    """{"title", "ok"} von Googles Webseite; ok = in diesem Land zu installieren. None = gerade nicht zu klaeren."""
    req = urllib.request.Request(PLAY + package + "&hl=" + sprache.CODE, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            page = r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return {"title": "", "ok": False} if e.code == 404 else None
    except (OSError, ValueError):
        return None
    m = re.search(r'<meta property="og:title" content="([^"]*)"', page)
    if not m:
        return None
    title = re.sub(r"\s+[–-]\s+Apps (bei|on|auf) Google Play$", "", html.unescape(m[1])).strip()
    return {"title": title, "ok": f'aria-label="{sprache.INFO["play_install"]}"' in page}


def side_by_side(work, items, limit):
    """Wie ThreadPoolExecutor.map, aber mit Daemon-Threads: Auf die Threads aus concurrent.futures wartet Python beim
    Beenden, DartDeck haengt dann an laufenden Netzanfragen. Was schiefgeht, ergibt None."""
    items = list(items)
    out, todo = [None] * len(items), iter(range(len(items)))

    def worker():
        for i in todo:
            try:
                out[i] = work(items[i])
            except Exception:  # noqa: BLE001 - auch RuntimeError, wenn das Fenster schon zu ist
                pass
    threads = [threading.Thread(target=worker, daemon=True) for _ in range(min(limit, len(items)))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def play_infos(packages):
    """{Paketname: play_info}; was gerade nicht zu klaeren ist, fehlt."""
    return {p: i for p, i in zip(packages, side_by_side(play_info, packages, 4)) if i}


def online():
    try:
        with urllib.request.urlopen(urllib.request.Request(PLAY, headers={"User-Agent": UA}), timeout=8):
            return True
    except urllib.error.HTTPError:         # der Server antwortet, also gibt es Netz
        return True
    except (OSError, ValueError):
        return False


def ask_site(site, package):
    """Ein Portal fragen: [Found], neueste zuerst. Leere Liste, wenn es die App nicht hat."""
    try:
        p = subprocess.run([sys.executable, "-m", "dartdeck.finder", site, package],
                           capture_output=True, text=True, timeout=TIMEOUT, check=False)
        rows = json.loads(p.stdout.strip().splitlines()[-1])
    except (subprocess.TimeoutExpired, ValueError, IndexError, OSError):
        return []
    return [Found(v, u, site, page) for v, u, page in rows]


def search(package):
    """Treffer aller Portale, neueste Version zuerst (bei Gleichstand Reihenfolge von SITES). None = kein Netz."""
    if online():
        parts = side_by_side(lambda site: ask_site(site, package), SITES, len(SITES))
        rows = sorted((f for part in parts for f in part or []), key=lambda f: version_key(f.version), reverse=True)
        if rows or online():
            return rows
    return None


def candidates(found):
    """Links der neuesten Version, zum Durchprobieren."""
    if not found:
        return []
    best = version_key(found[0].version)
    return list(dict.fromkeys(f.url for f in found if version_key(f.version) == best))


def worker(site, package):
    import apksearch
    api = getattr(apksearch, site)(package)
    hit = api.search_apk()
    if not hit:
        return []
    link = hit[1] or ""
    page = link if link.startswith("https://") else ""
    rows = []
    for entry in api.find_versions(link) or []:
        version, url = (entry, link) if isinstance(entry, str) else entry
        if version_key(version) and str(url).startswith("https://"):
            rows.append((str(version).strip(), str(url), page))
    rows.sort(key=lambda r: version_key(r[0]), reverse=True)
    return rows[:3]


if __name__ == "__main__":
    if sys.argv[1] not in SITES:
        raise SystemExit(2)
    print(json.dumps(worker(sys.argv[1], sys.argv[2])))
