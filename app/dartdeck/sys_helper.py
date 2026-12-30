#!/usr/bin/python3 -I
"""Root-Helfer fuer die Einrichtung des Rechners und die Schalter unter „System“; laeuft per pkexec.

Er kennt nur die festen Befehle unten: eine JSON-Zeile je Anfrage auf stdin. Lange Aufgaben melden zwischendurch
{"progress": Text}, die letzte Zeile hat "ok". Aus Anfragen kommen nur Ja/Nein-Werte und feste Namen, nie Pfade, Pakete oder
Befehle: Mit der Freigabe ohne Passwort darf jedes Programm des Benutzers diesen Helfer rufen.
Nur Standardbibliothek.
"""
import configparser
import hashlib
import http.client
import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ANDROID = Path(__file__).resolve().parents[2] / "android"       # Dateien fuer Waydroid, neben app/
LANGUAGES = Path(__file__).resolve().with_name("sprachen")
LOCALE = Path("/etc/locale.conf")
STATE = Path("/var/lib/dartdeck")
CONF = Path("/etc/dartdeck")
WAYDROID = Path("/var/lib/waydroid")
PREINSTALLED = Path("/etc/waydroid-extra/images")               # hier sucht Waydroid mitgelieferte Images
IMAGE = "20260717"                                              # das einzige mit DartDeck erprobte Image
IMAGE_TIME = "1784256682"                                       # dasselbe Image, wenn Waydroid es selbst geladen hat
SOURCE = "https://sourceforge.net/projects/waydroid-atv/files/images/"
FILES = (("system.img", "system/waydroid_x86_64/lineage-23.2-20260717-GAPPS-waydroid_x86_64-system.zip", 1401642604,
          "f64a746f2ec50417ebb363ad1da1104d5cc71bb39d89ff21a264b5cacaeb006a"),
         ("vendor.img", "vendor/waydroid_x86_64/lineage-23.2-20260717-MAINLINE-waydroid_x86_64-vendor.zip", 210854104,
          "28dfbd0e423dff6d5c7d2e34e15011fbaf4865da769d9923b84656d87e9f4d3c"))
# Waydroid, Browser fuer Autodarts; ab python3.14: fuer DartBridge, deren Pakete mit Python 3.15 noch nicht laufen
PACKAGES = ("waydroid", "chromium", "container-selinux", "tuned", "bluez", "python3.14", "python3.14-devel",
            "dbus-devel", "gcc", "kernel-headers")
DOCK_PACKAGE = "gnome-shell-extension-dash-to-dock"
# Vorinstallierte Apps, die ein Dartrechner nicht braucht; dieselbe Auswahl wie in SUIT
UNUSED = ("gnome-contacts", "gnome-weather", "gnome-clocks", "mediawriter", "gnome-maps", "simple-scan", "gnome-boxes",
          "libreoffice-core", "showtime", "snapshot", "gnome-characters", "gnome-tour", "yelp", "gnome-font-viewer", "papers",
          "gnome-connections", "malcontent-control", "firefox", "gnome-text-editor", "gnome-calculator", "gnome-calendar",
          "loupe", "decibels")
UNUSED_TOO = {"unoconv"}                                         # gehoert zu LibreOffice, hat aber eine eigene Quelle
TOUCH_UNIT = Path("/etc/systemd/system/dartdeck-touch.service")
TOUCH_SCRIPT = Path("/usr/local/sbin/dartdeck-touch")
TOUCH_MARK = Path("/var/lib/dartdeck/touch-versucht")
TOUCH_BIOS = Path("/var/lib/dartdeck/touch-bios.json")           # was vorher im BIOS stand
# Idee und Ablauf aus SUIT von IteraThor (MIT, siehe THIRD_PARTY.txt)
TOUCH_UNIT_TEXT = """# Von DartDeck: Einstellungen -> Bildschirm und Touch -> Touch nach Stromausfall
[Unit]
Description=DartDeck: Touchscreen nach einem Stromausfall zurueckholen
Before=display-manager.service

[Service]
Type=oneshot
ExecStart=/bin/sh /usr/local/sbin/dartdeck-touch
TimeoutStartSec=90

[Install]
WantedBy=multi-user.target
"""
TOUCH_SCRIPT_TEXT = """#!/bin/sh
# Von DartDeck. Manche USB-Touchscreens melden sich nach einem Stromausfall erst wieder, wenn der Rechner noch einmal
# ganz aus war. Fehlt der Touchscreen beim Start, obwohl sein Bildschirm da ist, schaltet sich der Rechner aus und
# 30 Sekunden spaeter durch seine Uhr wieder ein. Hoechstens einmal hintereinander.
TOUCH=@TOUCH@
CONNECTOR=@CONNECTOR@
MARK=/var/lib/dartdeck/touch-versucht
SYS=/sys

touch_da() {
    for d in "$SYS"/bus/usb/devices/*; do
        [ "$(cat "$d/idVendor" 2>/dev/null):$(cat "$d/idProduct" 2>/dev/null)" = "$TOUCH" ] && return 0
    done
    return 1
}

# 0 = Bildschirm da, 1 = nicht da, 2 = noch nicht zu sagen
bildschirm() {
    for c in "$SYS"/class/drm/card*-"$CONNECTOR"; do
        [ -e "$c/status" ] || continue
        for a in "$c"/drm_dp_aux*; do          # DisplayPort und USB-C: Ein echter Bildschirm antwortet hier
            [ -e "$a" ] || continue
            [ "$(dd if="/dev/${a##*/}" bs=1 count=1 status=none 2>/dev/null | wc -c)" = 1 ] && return 0
            return 1
        done
        [ "$(cat "$c/status")" = connected ] && return 0
        return 1
    done
    return 2
}

i=0
weg=0
while [ $i -lt 10 ]; do
    touch_da && { rm -f "$MARK"; exit 0; }
    bildschirm
    if [ $? = 1 ]; then weg=$((weg + 1)); else weg=0; fi
    [ $weg -ge 3 ] && { echo "Bildschirm $CONNECTOR ist nicht angeschlossen"; exit 0; }
    sleep 1
    i=$((i + 1))
done
bildschirm || { echo "Bildschirm $CONNECTOR nicht sicher erkannt"; exit 0; }
if [ -e "$MARK" ]; then
    rm -f "$MARK"
    echo "Touchscreen $TOUCH fehlt auch nach dem Aus- und Einschalten"
    exit 0
fi
# Erst die Uhr stellen: Klappt das nicht, bleibt der Rechner an
echo 0 > "$SYS/class/rtc/rtc0/wakealarm" && echo +30 > "$SYS/class/rtc/rtc0/wakealarm" || exit 0
: > "$MARK" || exit 0
echo "Touchscreen $TOUCH fehlt: Rechner aus und in 30 Sekunden wieder an"
systemctl --no-block poweroff
"""
UNUSED_FILE = Path("/var/lib/dartdeck/apps-entfernt.json")
RULE = Path("/etc/polkit-1/rules.d/49-dartdeck.rules")
GDM = Path("/etc/gdm/custom.conf")
GPU_RULE = Path("/etc/udev/rules.d/90-dartdeck-gpu.rules")
LOGIN_SCREEN = Path("/etc/xdg/monitors.xml")                     # gilt fuer den Anmeldebildschirm
GREETER = Path("/var/lib/gdm/seat0/config")                      # Einstellungen seines Benutzers
BLUEZ = Path("/etc/bluetooth/main.conf")
POLICY = Path("/etc/chromium/policies/managed/dartdeck.json")
EXTENSIONS = {"layouts": "chjcoefebpojnaihcjegalpfmlblgkcf",
              "tools": "oolfddhehmbpdnlmoljmllcdggmkgihh"}       # Kennungen im Chrome Web Store
UNIT = Path("/etc/systemd/system/dartbridge.service")
UNIT_TEXT = """[Unit]
Description=DartBridge (Autodarts -> Darts-Apps)
After=network-online.target bluetooth.target

[Service]
User={user}
WorkingDirectory={home}/dartbridge
ExecStart={home}/dartbridge/.venv/bin/python -m dartbridge
Restart=always
# Erlaubt die zusätzliche Bluetooth-Werbung (Kernel-MGMT-API)
AmbientCapabilities=CAP_NET_ADMIN CAP_NET_RAW
RestartSec=3

[Install]
WantedBy=multi-user.target
"""


class Problem(Exception):
    """Fehler mit einer Meldung fuer den Benutzer."""


def say(text):
    print(json.dumps({"progress": text}), flush=True)


def caller():
    """Wer den Helfer gerufen hat; steht auch in Dateien, deshalb streng geprueft."""
    entry = pwd.getpwuid(int(os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID") or 0))
    if entry.pw_uid < 1000 or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", entry.pw_name) \
            or not re.fullmatch(r"/[A-Za-z0-9_./-]+", entry.pw_dir):
        raise Problem("Für diesen Benutzer kann DartDeck den Rechner nicht einrichten.")
    return entry


def yes(value):
    if not isinstance(value, bool):
        raise Problem("ungültiger Wert")
    return value


def log(text):
    STATE.mkdir(mode=0o755, parents=True, exist_ok=True)
    with open(STATE / "einrichtung.log", "a") as f:
        f.write(text.rstrip() + "\n")


def run(*args, timeout=120, line=None, must=""):
    """Befehl ausfuehren und protokollieren. line(Zeile) sieht die Ausgabe mit; must = Fehlertext, wenn er scheitert."""
    log(f"--- {time.strftime('%F %T')} {' '.join(args)}")
    out, end = [], time.monotonic() + timeout
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "HOME": "/root"}
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          errors="replace", env=env) as p:
        for text in p.stdout:
            out.append(text)
            log(text)
            if line:
                line(text)
            if time.monotonic() > end:
                p.kill()
    if p.returncode and must:
        raise Problem(f"{must}\n\n{''.join(out).strip()[-400:]}")
    return p.returncode, "".join(out)


def write(path, text, mode=0o644):
    """Datei in einem Zug ersetzen."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".dartdeck-neu")
    tmp.write_text(text)
    tmp.chmod(mode)
    tmp.replace(path)
    run("restorecon", str(path))


# ---------------------------------------------------------------- Pakete
def dnf_line(text):
    """dnf meldet je Paket "[ 3/57] Installing …"."""
    if m := re.match(r"\[\s*(\d+)/(\d+)\]\s+(\S+)", text):
        what = {"Installing": "Installiere", "Upgrading": "Aktualisiere", "Verify": "Prüfe", "Removing": "Entferne",
                "Prepare": "Bereite vor"}.get(m[3], "Lade")
        say(f"{what} Paket {m[1]} von {m[2]}")


def dnf(*args, must):
    run("dnf", "-y", *args, timeout=3600, line=dnf_line, must=must)


def missing(names):
    return [n for n in names if run("rpm", "-q", n)[0]]


def packages(_):
    if need := missing(PACKAGES):
        say("Paketlisten werden geladen")
        dnf("install", *need, must="Die Pakete ließen sich nicht installieren. Prüfe die Internetverbindung.")
        return {"fresh": True}
    return {}


def dock(_):
    if need := missing([DOCK_PACKAGE]):
        say("Das Dock wird installiert")
        dnf("install", *need, must="Das Dock ließ sich nicht installieren. Prüfe die Internetverbindung.")
    return {}


def openssl(_):
    """Fuer das Zertifikat der Bildschirmfreigabe; Fedora bringt den Befehl nicht immer mit."""
    if need := missing(["openssl"]):
        dnf("install", *need, must="Ein Programm für die Bildschirmfreigabe ließ sich nicht installieren.")
    return {}


def freerdp(_):
    """Nur die Bibliotheken der Bildschirmfreigabe erneuern, siehe outdated() in fernzugriff.py."""
    say("Die Bildschirmfreigabe wird aktualisiert")
    dnf("--refresh", "upgrade", "freerdp-libs", "libwinpr",
        must="Die Bildschirmfreigabe ließ sich nicht aktualisieren. Prüfe die Internetverbindung.")
    return {}


def ssh(on):
    if yes(on) and (need := missing(["openssh-server"])):
        say("SSH wird installiert")
        dnf("install", *need, must="SSH ließ sich nicht installieren. Prüfe die Internetverbindung.")
    run("systemctl", "enable" if on else "disable", "--now", "sshd.service", must="SSH ließ sich nicht umschalten.")
    return {}


def tailscale(action):
    """install | up | down. up antwortet mit der Adresse zum Anmelden; sie kommt nicht ins Protokoll."""
    if action == "install":
        say("Tailscale wird installiert")
        if need := missing(["tailscale"]):
            dnf("install", *need, must="Tailscale ließ sich nicht installieren. Prüfe die Internetverbindung.")
        run("systemctl", "enable", "--now", "tailscaled.service", must="Tailscale ließ sich nicht starten.")
    elif action == "down":
        run("tailscale", "down", must="Tailscale ließ sich nicht trennen.")
    elif action == "up":
        run("systemctl", "enable", "--now", "tailscaled.service", must="Tailscale ließ sich nicht starten.")
        p = subprocess.run(["/usr/bin/tailscale", "up", "--timeout=12s"], stdin=subprocess.DEVNULL, text=True, timeout=40,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        link = re.search(r"https://login\.tailscale\.com/\S+", p.stdout)
        if p.returncode and not link:
            raise Problem("Tailscale antwortet nicht. Prüfe die Internetverbindung.")
        return {"url": link[0] if p.returncode and link else ""}
    else:
        raise Problem("ungültiger Wert")
    return {}


def unused_state():
    """removed: von DartDeck entfernte Pakete, kept: Apps, die ein anderes Programm noch braucht."""
    try:
        data = json.loads(UNUSED_FILE.read_text())
        return {key: [str(x) for x in data[key]] for key in ("removed", "kept")}
    except (OSError, ValueError, KeyError, TypeError):
        return {"removed": [], "kept": []}


def _source(package):
    return re.sub(r"-[^-]+-[^-]+$", "", run("rpm", "-q", "--qf", "%{SOURCERPM}", package)[1])


def _family(name, chosen):
    """Die App mit allen Paketen, die zu ihr gehoeren; leer, wenn ein fremdes Programm sie braucht."""
    group, source = {name}, _source(name)
    while True:
        out = run("rpm", "-e", "--test", *sorted(group))[1]
        more = {re.sub(r"-(\d+:)?[^-]+-[^-]+$", "", x) for x in re.findall(r"is needed by \(installed\) (\S+)", out)} - group
        if not more:
            return group
        if any(x not in chosen and x not in UNUSED_TOO and _source(x) != source for x in more):
            return set()
        group |= more


def unused(names):
    """Unbenutzte Apps entfernen, [] = alle. Bibliotheken bleiben: dnf naehme sonst auch Schriften und Sprachpakete mit."""
    if not isinstance(names, list) or not all(isinstance(x, str) and x in UNUSED for x in names):
        raise Problem("ungültiger Wert")
    names = names or list(UNUSED)
    gone = set(missing(names))
    names = [n for n in names if n not in gone]
    say("Unbenutzte Apps werden entfernt")
    state, remove, kept = unused_state(), set(), []
    for name in names:
        if group := _family(name, names):
            remove |= group
        else:
            kept.append(name)
    if remove:
        dnf("remove", "--no-autoremove", *sorted(remove), must="Die Apps ließen sich nicht entfernen.")
    write(UNUSED_FILE, json.dumps({"removed": sorted(remove | set(state["removed"])), "kept": sorted({*state["kept"], *kept})}))
    return {"count": len(names) - len(kept), "kept": kept}


def unused_back(_):
    """Was DartDeck entfernt hat, wieder installieren."""
    if need := missing(unused_state()["removed"]):
        say("Paketlisten werden geladen")
        dnf("install", *need, must="Die Pakete ließen sich nicht installieren. Prüfe die Internetverbindung.")
    UNUSED_FILE.unlink(missing_ok=True)
    return {}


def language(code):
    """Sprache und Tastatur fuer den ganzen Rechner, also auch den Anmeldebildschirm, und Fedoras Uebersetzungen dazu."""
    if not isinstance(code, str) or not re.fullmatch(r"[a-z]{2}", code) or not (LANGUAGES / f"{code}.json").is_file():
        raise Problem("ungültiger Wert")
    info = json.loads((LANGUAGES / f"{code}.json").read_text(encoding="utf-8"))
    say("Sprache und Tastatur werden umgestellt")
    try:
        old = LOCALE.read_text().splitlines()
    except OSError:
        old = []
    keep = [x.replace('"', "") for x in old if re.fullmatch(r'LC_(?!ALL|MESSAGES)[A-Z]+="?[\w.@-]+"?', x)]
    run("localectl", "set-locale", "LANG=" + info["locale"], *keep, must="Die Sprache von Fedora ließ sich nicht umstellen.")
    now = dict(re.findall(r"(?m)^\s*X11 (\w+): (\S+)$", run("localectl", "status")[1]))
    run("localectl", "set-x11-keymap", info["keyboard"], now.get("Model", ""), "", now.get("Options", ""),
        must="Die Tastatur ließ sich nicht umstellen.")
    if need := missing(["langpacks-" + code]):
        say("Übersetzungen von Fedora werden geladen")
        dnf("install", *need, must="Die Übersetzungen von Fedora ließen sich nicht laden. Prüfe die Internetverbindung.")
    return {}


def video_swaps():
    """[(Paket von Fedora, Ersatz von RPM Fusion)] fuer die Grafikchips in diesem Rechner."""
    known = {"0x8086": ("libva-intel-media-driver", "intel-media-driver"),
             "0x1002": ("mesa-va-drivers", "mesa-va-drivers-freeworld")}
    vendors = {f.read_text().strip() for f in Path("/sys/class/drm").glob("card[0-9]*/device/vendor")}
    return [known[v] for v in sorted(vendors) if v in known]


def video(_):
    swaps = [(old, new) for old, new in video_swaps() if missing([new])]
    if not swaps:
        return {}
    release = run("rpm", "-E", "%fedora")[1].strip()
    if not release.isdigit():
        raise Problem("Die Fedora-Version ist nicht erkennbar.")
    if need := missing(["rpmfusion-free-release", "rpmfusion-nonfree-release"]):
        say("Paketquelle RPM Fusion wird eingerichtet")
        dnf("install", *(f"https://mirrors.rpmfusion.org/{n.split('-')[1]}/fedora/{n}-{release}.noarch.rpm"
                         for n in need), must="RPM Fusion ist nicht erreichbar.")
    for old, new in swaps:
        args = ("install", new) if missing([old]) else ("swap", old, new)
        dnf(*args, "--allowerasing", must="Der Videotreiber ließ sich nicht installieren.")
    return {"fresh": True}


# ---------------------------------------------------------------- Android
def waydroid_config():
    """Abschnitt [waydroid] aus waydroid.cfg."""
    try:
        text = (WAYDROID / "waydroid.cfg").read_text()
    except OSError:
        return {}
    return dict(re.findall(r"(?m)^(\w+) *= *(.*)$", text.split("[properties]")[0]))


def ours():
    """Ist genau das erprobte Image da: von DartDeck geladen oder frueher von Waydroid selbst?"""
    try:
        mark = (STATE / "image").read_text().strip()
    except OSError:
        mark = ""
    return (mark == IMAGE or waydroid_config().get("system_datetime") == IMAGE_TIME) \
        and all((WAYDROID / "images" / name).is_file() for name, *_ in FILES)


def download(url, path, size, sha):
    """Laden mit Fortsetzen nach Abbruechen; ohne passende Pruefsumme bleibt nichts liegen."""
    part, tries, last = path.with_name(path.name + ".teil"), 0, 0.0
    while (have := part.stat().st_size if part.exists() else 0) < size:
        req = urllib.request.Request(url, headers={"User-Agent": "DartDeck", "Range": f"bytes={have}-"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r, open(part, "ab") as f:
                if have and r.status != 206:           # Server kann nicht fortsetzen
                    f.truncate(have := 0)
                while data := r.read(1 << 20):
                    f.write(data)
                    have, tries = have + len(data), 0
                    if have > size:
                        break
                    if time.monotonic() - last > .5:
                        last = time.monotonic()
                        say(f"{have >> 20} von {size >> 20} MB geladen")
        except (OSError, http.client.HTTPException) as e:
            log(f"Download: {e}")
        if part.exists() and part.stat().st_size >= size:
            break
        tries += 1
        if tries > 8:
            raise Problem("Android ließ sich nicht laden. Prüfe die Internetverbindung; beim nächsten Versuch geht es "
                          "an derselben Stelle weiter.")
        time.sleep(3)
    say("Prüfsumme wird geprüft")
    with open(part, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha:
            part.unlink()
            raise Problem("Die geladene Android-Datei ist beschädigt. Bitte noch einmal versuchen.")
    part.rename(path)


def fetch_image():
    if shutil.disk_usage("/var/lib").free < 8 << 30:
        raise Problem("Für Android sind mindestens 8 GB freier Speicherplatz nötig.")
    load, images = STATE / "laden", WAYDROID / "images"
    load.mkdir(parents=True, exist_ok=True)
    write(STATE / "image", "unfertig\n")        # ab hier gehoert der Ordner images uns, auch nach einem Abbruch
    images.mkdir(parents=True, exist_ok=True)
    for name, path, size, sha in FILES:
        archive = load / path.rpartition("/")[2]
        if not archive.exists():
            download(SOURCE + path + "/download", archive, size, sha)
        say("Android wird entpackt")
        tmp = images / (name + ".teil")
        with zipfile.ZipFile(archive) as z, z.open(name) as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        tmp.replace(images / name)
    write(STATE / "image", IMAGE + "\n")
    shutil.rmtree(load)


def overlay():
    """Unsere Dateien ueber das Image legen: Bluetooth LE, Videoformat, korrigierte Bildausgabe."""
    top = WAYDROID / "overlay"
    for src in sorted((ANDROID / "overlay").rglob("*")):
        if src.is_file():
            dst = top / src.relative_to(ANDROID / "overlay")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            dst.chmod(0o644)
    lib, tmp = top / "vendor/lib64/hw/hwcomposer.waydroid.so", STATE / "hwcomposer.so"
    run("debugfs", "-R", f"dump /lib64/hw/hwcomposer.waydroid.so {tmp}", str(WAYDROID / "images/vendor.img"))
    lib.parent.mkdir(parents=True, exist_ok=True)
    run("/usr/bin/python3", "-I", str(ANDROID / "hwcomposer-korrektur.py"), str(tmp), str(lib),
        must="Die Bildausgabe von Android ließ sich nicht anpassen.")
    lib.chmod(0o644)
    tmp.unlink()
    run("restorecon", "-R", str(top))


def android(_):
    if missing(["waydroid"]):
        raise Problem("Waydroid ist nicht installiert.")
    if re.search(r"Session:\s*RUNNING", run("waydroid", "status")[1]):
        raise Problem("Android läuft noch. Bitte beende es zuerst.")
    if not ours():
        if not (STATE / "image").exists() and (
                (WAYDROID / "images/system.img").exists() or waydroid_config().get("system_datetime", "0") != "0"):
            raise Problem("Waydroid ist auf diesem Rechner schon mit einem anderen Android eingerichtet. DartDeck "
                          "ändert daran nichts, weil deine Apps und Daten darin verloren gehen könnten.")
        fetch_image()
    if not (WAYDROID / "waydroid.cfg").exists() or not (WAYDROID / "rootfs").is_dir():
        # Als mitgeliefertes Image eintragen: Dann laedt Waydroid nichts Neueres, das noch nicht erprobt ist.
        # Die Dateien selbst bleiben im Ordner von Waydroid, nur dort passen die SELinux-Kennungen.
        if not PREINSTALLED.exists():
            PREINSTALLED.parent.mkdir(parents=True, exist_ok=True)
            PREINSTALLED.symlink_to(WAYDROID / "images")
        run("restorecon", "-R", str(WAYDROID))
        say("Android wird eingerichtet")
        run("systemctl", "stop", "waydroid-container.service")
        run("waydroid", "init", timeout=600, must="Waydroid ließ sich nicht einrichten.")
        if not (WAYDROID / "rootfs").is_dir():
            raise Problem("Waydroid ließ sich nicht einrichten.")
    say("Anpassungen für Dart-Apps werden eingespielt")
    overlay()
    if not re.search(r"(?m)^dartdeck_waydroid\b", run("semodule", "-l")[1]):
        run("semodule", "-i", str(ANDROID / "dartdeck_waydroid.cil"), timeout=300,
            must="Die SELinux-Regel für Android ließ sich nicht laden.")
    run("systemctl", "enable", "waydroid-container.service")
    run("systemctl", "restart", "waydroid-container.service", must="Der Waydroid-Dienst startet nicht.")
    write(CONF / "android", IMAGE + "\n")
    return {}


# ---------------------------------------------------------------- DartBridge
def bluez_text(text):
    """Ohne diese Rueckfragen von BlueZ verbinden sich Dart-Apps beim ersten Versuch (wie tools/bluez-tuning.sh)."""
    for section, key in (("General", "ReverseServiceDiscovery"), ("GATT", "Client")):
        value = f"{key} = false"
        if re.search(rf"(?m)^{key} *= *false", text):
            continue
        if re.search(rf"(?m)^#? *{key} *=", text):
            text = re.sub(rf"(?m)^#? *{key} *=.*$", value, text, count=1)
        elif re.search(rf"(?m)^\[{section}\]", text):
            text = re.sub(rf"(?m)^\[{section}\].*$", rf"\g<0>\n{value}", text, count=1)
        else:
            text += f"\n[{section}]\n{value}\n"
    return text


def dartbridge(_):
    """Dienst fuer DartBridge im Benutzerordner; die Dateien selbst legt DartDeck ohne root ab."""
    user = caller()
    if BLUEZ.exists() and (new := bluez_text(old := BLUEZ.read_text())) != old:
        backup = BLUEZ.with_name("main.conf.dartbridge.bak")
        if not backup.exists():
            shutil.copy2(BLUEZ, backup)
        write(BLUEZ, new, BLUEZ.stat().st_mode & 0o777)
        run("systemctl", "try-restart", "bluetooth.service")
    run("systemctl", "enable", "--now", "bluetooth.service")
    text = UNIT_TEXT.format(user=user.pw_name, home=user.pw_dir.rstrip("/"))
    if not UNIT.exists() or f"User={user.pw_name}\n" not in UNIT.read_text():
        write(UNIT, text)
    run("systemctl", "daemon-reload")
    run("systemctl", "enable", "dartbridge.service")
    run("systemctl", "restart", "dartbridge.service", must="DartBridge startet nicht.")
    return {}


# ---------------------------------------------------------------- Schalter
def performance(on):
    """Volle Leistung. Intel-Grafik taktet sonst fuer kurze Aufgaben zu spaet hoch."""
    yes(on)
    run("systemctl", "enable", "--now", "tuned.service")
    run("tuned-adm", "profile", "throughput-performance" if on else "balanced",
        must="Das Leistungsprofil ließ sich nicht umstellen.")
    cards = [c for c in Path("/sys/class/drm").glob("card[0-9]*") if (c / "gt_RP0_freq_mhz").exists()]
    if on and cards:
        write(GPU_RULE, "# Von DartDeck: Der kleinste Takt der Intel-Grafik ist ihr hoechster\n"
                        'SUBSYSTEM=="drm", ACTION!="remove", TEST=="gt_min_freq_mhz", '
                        'ATTR{gt_min_freq_mhz}="$attr{gt_RP0_freq_mhz}"\n')
    elif not on:
        GPU_RULE.unlink(missing_ok=True)
    for card in cards:
        (card / "gt_min_freq_mhz").write_text((card / ("gt_RP0_freq_mhz" if on else "gt_RPn_freq_mhz")).read_text())
    return {}


def network(skip):
    """True = beim Einschalten nicht auf das Netzwerk warten."""
    run("systemctl", "disable" if yes(skip) else "enable", "NetworkManager-wait-online.service",
        must="Der Start ließ sich nicht umstellen.")
    return {}


def gdm_text(text, user):
    """custom.conf mit automatischer Anmeldung fuer user, "" = aus. Alles andere bleibt stehen."""
    entry = f"AutomaticLoginEnable=True\nAutomaticLogin={user}\n" if user else "AutomaticLoginEnable=False\n"
    text = re.sub(r"(?m)^[ \t]*AutomaticLogin(Enable)?[ \t]*=.*\n?", "", text)
    head = re.search(r"(?m)^[ \t]*\[daemon\][ \t]*(\n|\Z)", text)
    if not head:
        return f"[daemon]\n{entry}\n{text}"
    return text[:head.start()] + "[daemon]\n" + entry + text[head.end():]


def autologin(on):
    if not GDM.parent.is_dir():
        raise Problem("Die automatische Anmeldung geht nur mit dem Anmeldebildschirm von GNOME.")
    write(GDM, gdm_text(GDM.read_text() if GDM.exists() else "", caller().pw_name if yes(on) else ""))
    return {}


def touchscreens(text=None):
    """["1234:abcd"] Kennungen der Touchscreens; Touchpads und Stifttabletts zaehlen nicht."""
    out = []
    for block in (Path("/proc/bus/input/devices").read_text(errors="replace") if text is None else text).split("\n\n"):
        bits = dict(re.findall(r"(?m)^B: (\w+)=(.*)$", block))
        ids = re.search(r"Vendor=(\w+) Product=(\w+)", block)
        try:
            words = bits["ABS"].split()                # 64-Bit-Woerter, das hoechste zuerst
            multi = int(words[-1], 16) >> 0x35 & 1     # ABS_MT_POSITION_X
            direct = int(bits["PROP"].split()[-1], 16) >> 1 & 1
        except (KeyError, ValueError, IndexError):
            continue
        if multi and direct and ids:
            out.append(f"{ids[1]}:{ids[2]}".lower())
    return out


def usb_touchscreens():
    """Die Touchscreens, die per USB angeschlossen sind; andere fallen nach einem Stromausfall nicht aus."""
    usb = set()
    for d in Path("/sys/bus/usb/devices").glob("*"):
        try:
            usb.add(f"{(d / 'idVendor').read_text().strip()}:{(d / 'idProduct').read_text().strip()}".lower())
        except OSError:
            continue
    return [x for x in touchscreens() if x in usb]


def drm_connector(name):
    """Anschluss aus GNOME ("HDMI-1") so, wie der Kernel ihn nennt ("HDMI-A-1"); "" = gibt es nicht."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,31}", name):
        raise Problem("ungültiger Wert")
    have = {re.sub(r"^card\d+-", "", c.name) for c in Path("/sys/class/drm").glob("card*-*")}
    return next((x for x in (name, re.sub(r"^HDMI-(\d+)$", r"HDMI-A-\1", name), re.sub(r"^DVI-(\d+)$", r"DVI-D-\1", name))
                 if x in have), "")


def _touch_bios(off):
    """USB-C-Buchsen bei ausgeschaltetem Rechner stromlos machen, wo das BIOS (HP) das zulaesst, oder zuruecknehmen."""
    try:
        old = json.loads(TOUCH_BIOS.read_text())
    except (OSError, ValueError):
        old = {}
    for a in Path("/sys/class/firmware-attributes").glob("*/attributes/*USB Type-C Downstream Charging*"):
        try:
            now = (a / "current_value").read_text().strip()
            want = "Disable" if off else old.get(a.name)
            if want and want != now and want in [x.strip() for x in (a / "possible_values").read_text().split(";")]:
                (a / "current_value").write_text(want)
                old.setdefault(a.name, now)
                log(f"BIOS {a.name}: {now} -> {want}")
        except OSError as e:                   # zum Beispiel mit BIOS-Passwort: dann bleibt es, wie es ist
            log(f"BIOS {a.name}: {e}")
    if off and old:
        write(TOUCH_BIOS, json.dumps(old))
    elif not off:
        TOUCH_BIOS.unlink(missing_ok=True)


def touch_power(connector):
    """Pruefung beim Start einrichten; connector = Anschluss des Touchscreens, None = Pruefung entfernen."""
    if connector is None:
        run("systemctl", "disable", TOUCH_UNIT.name)
        for f in (TOUCH_UNIT, TOUCH_SCRIPT, TOUCH_MARK):
            f.unlink(missing_ok=True)
        run("systemctl", "daemon-reload")
        _touch_bios(False)
        return {}
    port, found = drm_connector(connector), usb_touchscreens()
    if not port or not found:
        raise Problem("Es ist kein Touchscreen mit USB angeschlossen.")
    write(TOUCH_SCRIPT, TOUCH_SCRIPT_TEXT.replace("@TOUCH@", found[0]).replace("@CONNECTOR@", port), 0o755)
    write(TOUCH_UNIT, TOUCH_UNIT_TEXT)
    run("systemctl", "daemon-reload")          # nur fuer die naechsten Starts, jetzt gleich koennte es den Rechner ausschalten
    run("systemctl", "enable", TOUCH_UNIT.name, must="Der Start ließ sich nicht umstellen.")
    _touch_bios(True)
    return {}


def graneye(on):
    """GranEye ueber USB fuer Android freigeben, siehe graneye.py. Android muss dafuer aus sein."""
    if re.search(r"Session:\s*RUNNING", run("waydroid", "status")[1]):
        raise Problem("Android läuft noch. Bitte beende es zuerst.")
    sys.path.insert(0, str(Path(__file__).resolve().parent))       # -I laesst den eigenen Ordner weg
    try:
        import graneye as usb
    finally:
        sys.path.pop(0)
    if on is True:
        if not usb.NODES.exists():
            raise Problem("Waydroid ist nicht installiert.")
        write(usb.UNIT, usb.UNIT_TEXT)
        write(usb.RULES, usb.RULE)
        run("systemctl", "daemon-reload")
        run("udevadm", "control", "--reload")
        run("systemctl", "enable", usb.UNIT.name, must="Der Start ließ sich nicht umstellen.")
        run("systemctl", "restart", usb.UNIT.name, must="GranEye ließ sich nicht freigeben.")
        return {}
    run("systemctl", "disable", usb.UNIT.name)
    for f in (usb.UNIT, usb.RULES):
        f.unlink(missing_ok=True)
    run("systemctl", "daemon-reload")
    run("udevadm", "control", "--reload")
    usb.container(False)
    if usb.FOLDER.is_mount():
        run("umount", str(usb.FOLDER))
    return {}


def monitors_text(raw):
    """monitors.xml eines Benutzers streng gelesen und neu geschrieben: Den Anmeldebildschirm liest ein anderer Benutzer."""
    if len(raw) > 100_000 or b"<!" in raw.replace(b"<!--", b""):
        raise ValueError
    root = ET.fromstring(raw)
    if root.tag != "monitors" or root.get("version") != "2" or root.find("configuration") is None:
        raise ValueError

    def copy(old, depth=0):
        if depth > 8 or not re.fullmatch(r"[a-z_]{1,30}", old.tag):
            raise ValueError
        new = ET.Element(old.tag)
        new.text = re.sub(r"[^\w .,:;+()/&'\"-]", "", (old.text or "").strip())[:120]
        new.extend(copy(x, depth + 1) for x in old if isinstance(x.tag, str))
        return new
    clean = copy(root)
    clean.set("version", "2")
    ET.indent(clean)
    return "<!-- Von DartDeck: Bildschirm bei der Anmeldung -->\n" + ET.tostring(clean, encoding="unicode") + "\n"


def login_touch(text):
    """dconf-Eintraege fuer den Anmeldebildschirm: Touchscreen dreht mit, Tastatur geht auf. {} = kein Touchscreen."""
    devices = touchscreens()
    if not devices:
        return {}
    out = {"org/gnome/desktop/a11y/applications": {"screen-keyboard-enabled": "true"}}
    here = sorted(p.parent.name.split("-", 1)[1].replace("HDMI-A-", "HDMI-") for p in Path("/sys/class/drm").glob("card*-*/status")
                  if p.read_text().strip() == "connected")
    for config in ET.fromstring(text).findall("configuration"):
        specs = {s.findtext("connector"): s for s in config.iter("monitorspec")}
        first = next((m for m in config.findall("logicalmonitor") if m.findtext("primary") == "yes"), None)
        if sorted(specs) == here and first is not None:
            spec = first.find("monitor/monitorspec")
            values = [re.sub(r"['\\\\]", "", spec.findtext(k) or "") for k in ("vendor", "product", "serial", "connector")]
            for d in devices:
                out[f"org/gnome/desktop/peripherals/touchscreens/{d}"] = {"output": str(values)}
    return out


def greeter_settings(new):
    """Eintraege in die dconf-Datei des Anmeldebildschirms setzen, als dessen Benutzer; dessen Nummer vergibt GDM selbst."""
    owner = GREETER.stat()
    with tempfile.TemporaryDirectory(prefix="dartdeck-") as tmp:
        tmp = Path(tmp)
        tmp.chmod(0o755)
        (tmp / "profil").write_text("user-db:user\n")          # nur seine eigenen Werte, keine Vorgaben
        (tmp / "werte").mkdir()

        def greeter(*args):
            return subprocess.run(["setpriv", f"--reuid={owner.st_uid}", f"--regid={owner.st_gid}", "--clear-groups", "env",
                                   "-i", "PATH=/usr/bin", f"HOME={GREETER.parent}", f"XDG_CONFIG_HOME={GREETER}",
                                   f"DCONF_PROFILE={tmp / 'profil'}", *args], stdin=subprocess.DEVNULL, text=True, cwd="/",
                                  timeout=20, capture_output=True, check=True).stdout
        keys = configparser.RawConfigParser(delimiters="=", comment_prefixes=("#",), strict=False)
        keys.optionxform = str
        keys.read_string(greeter("dconf", "dump", "/"))
        keys.read_dict(new)
        with open(tmp / "werte/alle", "w") as f:
            keys.write(f, space_around_delimiters=False)
        greeter("mkdir", "-p", "-m700", str(GREETER / "dconf"))
        greeter("dconf", "compile", str(GREETER / "dconf/user"), str(tmp / "werte"))


def login_screen(_):
    """Drehung und Groesse des Benutzers auch fuer den Anmeldebildschirm."""
    user = caller()
    try:
        fd = os.open(Path(user.pw_dir) / ".config/monitors.xml", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with open(fd, "rb") as f:
            info = os.fstat(fd)
            if info.st_uid != user.pw_uid or not stat.S_ISREG(info.st_mode):
                raise ValueError
            text = monitors_text(f.read(100_001))
    except FileNotFoundError:
        LOGIN_SCREEN.unlink(missing_ok=True)   # Benutzer hat nichts umgestellt
        return {}
    except (OSError, ValueError, ET.ParseError) as e:
        raise Problem("Die Einstellungen des Bildschirms sind nicht lesbar.") from e
    write(LOGIN_SCREEN, text)
    settings = login_touch(text)
    if settings and GREETER.is_dir():
        try:
            greeter_settings(settings)
        except (OSError, subprocess.SubprocessError, configparser.Error) as e:
            log(f"Anmeldebildschirm: {e} {getattr(e, 'stderr', '')}")
            raise Problem("Größe und Drehung gelten jetzt auch bei der Anmeldung, aber der Touchscreen ließ sich dort nicht "
                          "zuordnen.") from e
    return {}


def passwordless(on):
    """Nur die beiden Helfer von DartDeck, nur fuer diesen Benutzer und nur an diesem Bildschirm."""
    user, mark = caller().pw_name, CONF / "ohne-passwort"
    if yes(on):
        write(RULE, f"""// Von DartDeck angelegt: Einstellungen -> System -> Ohne Passwortabfragen
polkit.addRule(function(action, subject) {{
    if ((action.id == "de.dartdeck.android" || action.id == "de.dartdeck.system") &&
        subject.user == "{user}" && subject.local && subject.active)
        return polkit.Result.YES;
}});
""")
        write(mark, user + "\n")               # die Regel selbst darf der Benutzer nicht lesen
    else:
        RULE.unlink(missing_ok=True)
        mark.unlink(missing_ok=True)
    return {}


def extensions(wanted):
    """Browser-Erweiterungen fuer Autodarts ein- oder ausschalten: {Schluessel: Ja/Nein}. Chromium laedt sie selbst."""
    if not isinstance(wanted, dict) or not set(wanted) <= set(EXTENSIONS):
        raise Problem("ungültiger Wert")
    try:
        have = json.loads(POLICY.read_text())["ExtensionSettings"]
    except (OSError, ValueError, KeyError, TypeError):
        have = {}
    on = [key for key, ident in EXTENSIONS.items() if yes(wanted.get(key, ident in have))]
    if not on:
        POLICY.unlink(missing_ok=True)
        return {}
    # normal_installed: Der Benutzer darf sie im Browser abschalten, aber nicht entfernen
    write(POLICY, json.dumps({"ExtensionSettings": {EXTENSIONS[key]: {
        "installation_mode": "normal_installed", "toolbar_pin": "force_pinned",
        "update_url": "https://clients2.google.com/service/update2/crx"} for key in on}}, indent=2) + "\n")
    return {}


COMMANDS = {"packages": packages, "language": language, "android": android, "dartbridge": dartbridge, "video": video,
            "performance": performance, "login_screen": login_screen, "network": network, "autologin": autologin,
            "passwordless": passwordless, "extensions": extensions, "dock": dock,
            "unused": unused, "unused_back": unused_back,
            "touch_power": touch_power, "graneye": graneye, "openssl": openssl, "freerdp": freerdp, "ssh": ssh, "tailscale": tailscale}


def main():
    os.umask(0o022)
    if sys.argv[1:] != ["weiter"]:
        print(json.dumps({"ok": True}), flush=True)
    for line in sys.stdin:
        try:
            req = json.loads(line)
            answer = {"ok": True, **COMMANDS[req["cmd"]](req.get("arg"))}
        except Problem as e:
            answer = {"ok": False, "error": str(e)}
        except Exception as e:  # noqa: BLE001    ein toter Helfer sagt niemandem, was los war
            answer = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            try:
                log(traceback.format_exc())
            except OSError:
                pass
        print(json.dumps(answer), flush=True)
        if answer.get("fresh"):                # dnf kann Python selbst erneuert haben: mit dem neuen weitermachen
            os.execv("/usr/bin/python3", ["/usr/bin/python3", "-I", __file__, "weiter"])


if __name__ == "__main__":
    main()
