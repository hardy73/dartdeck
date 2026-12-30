#!/usr/bin/python3 -I
"""Root-Helfer fuer Waydroid: laeuft per pkexec bei der Einrichtung und beim Installieren aus Dateien.

'waydroid shell' braucht root. Der Helfer nimmt deshalb nur die festen Befehle unten an (eine JSON-Zeile je
Anfrage auf stdin, eine je Antwort auf stdout) und endet, sobald stdin zugeht. Er startet mit 'python3 -I'
und nutzt nur die Standardbibliothek.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+")
GMS_DB = "/data/data/com.google.android.gms/databases/gservices.db"


def android(*args, timeout=30):
    """Befehl in Android, ohne Shell-Auswertung. stdout ist eine Pipe: waydroid aendert den Besitzer von Dateien."""
    p = subprocess.run(["/usr/bin/waydroid", "shell", "--", *args], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, check=False)
    return p.stdout.decode(errors="replace").replace("\r", "").strip()


def package(value):
    if not isinstance(value, str) or not PACKAGE.fullmatch(value):
        raise ValueError("ungültiger Paketname")
    return value


def status(_):
    if android("getprop", "sys.boot_completed", timeout=10) != "1":
        return {"boot": False}
    apps = {}
    for line in android("pm", "list", "packages", "-3", "-i").splitlines():
        if m := re.match(r"package:(\S+)\s+installer=(\S+)", line):
            apps[m[1]] = m[2] == "com.android.vending"
    return {"boot": True,
            "play": "package:" in android("pm", "path", "com.android.vending"),
            "setup": is_set_up(),
            # nur die Anzahl: Kontonamen gehen den Assistenten nichts an
            "accounts": len(re.findall(r"Account \{name=.*?, type=com\.google\}",
                                       android("dumpsys", "account").split("AccountId", 1)[0].split("History", 1)[0])),
            "apps": apps}


def device_id(_):
    value = android("sqlite3", GMS_DB, "select value from main where name='android_id';")
    return {"id": value if re.fullmatch(r"\d{10,20}", value) else ""}


def add_account(_):
    return {"out": android("am", "start", "-a", "android.settings.ADD_ACCOUNT_SETTINGS",
                           "--esa", "account_types", "com.google")}


def play(value):
    return {"out": android("am", "start", "-a", "android.intent.action.VIEW", "-p", "com.android.vending",
                           "-d", "market://details?id=" + package(value))}


def restart_play(_):
    android("am", "force-stop", "com.android.vending")
    return {}


def uninstall(value):
    return {"out": android("pm", "uninstall", package(value), timeout=60)}


IME = "com.android.inputmethod.latin/.LatinIME"


def keyboard(language, always=False):
    """Sprache der Android-Tastatur setzen: danach richtet sich auch die Belegung der echten Tastatur."""
    if not isinstance(language, str) or not re.fullmatch(r"[a-z]{2}(_[A-Z]{2})?", language) or language == "us":
        return
    have = android("settings", "get", "secure", "enabled_input_methods")
    if have != IME and not always:
        return                                 # schon eingestellt, auch vom Benutzer selbst
    m = re.search(rf"mSubtypeId=(-?\d+) mSubtypeLocale={language} ", android("dumpsys", "input_method"))
    if m:
        # Tastatur;Sprache;Sprache:andere Tastatur – was schon da ist, bleibt waehlbar
        rows = [x.split(";") for x in have.split(":") if x and x != "null"]
        old = next((x[1:] for x in rows if x[0] == IME), [])
        new = [[IME, m[1], *(x for x in old if x != m[1])], *(x for x in rows if x[0] != IME)]
        android("settings", "put", "secure", "enabled_input_methods", ":".join(";".join(x) for x in new))
        android("settings", "put", "secure", "default_input_method", IME)
        android("settings", "put", "secure", "selected_input_method_subtype", m[1])


def set_keyboard(language):
    """Nach dem Umstellen der Sprache in DartDeck."""
    keyboard(language, True)
    return {}


WIZARD = "com.google.android.setupwizard"


def is_set_up():
    return (android("settings", "get", "global", "device_provisioned") == "1"
            and android("settings", "get", "secure", "user_setup_complete") == "1")


def finish_setup():
    """Googles Ersteinrichtung beenden: Sie dreht sich in Waydroid am Schluss im Kreis (Wiederherstellen/"Sonst noch
    etwas?"). Gesetzt wird, was sie sonst selbst am Ende setzt; ein schon angemeldetes Konto bleibt erhalten."""
    if is_set_up():
        return
    android("settings", "put", "global", "device_provisioned", "1")
    android("settings", "put", "secure", "user_setup_complete", "1")
    android("pm", "disable", WIZARD + "/.SetupWizardActivity")      # sonst bleibt sie die Startseite
    android("am", "force-stop", WIZARD)
    android("am", "force-stop", "org.lineageos.setupwizard")
    android("am", "start", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME")


def prepare(language):
    """Einmalige Grundeinstellungen: Bild bleibt an, Bluetooth-Suche erlaubt, keine Hinweise ueber der App."""
    for cmd in (("settings", "put", "system", "screen_off_timeout", "2147483647"),
                ("settings", "put", "global", "stay_on_while_plugged_in", "7"),
                ("settings", "put", "secure", "location_mode", "3"),
                ("settings", "put", "secure", "immersive_mode_confirmations", "confirmed"),
                ("settings", "put", "global", "heads_up_notifications_enabled", "0"),
                ("locksettings", "set-disabled", "true")):
        android(*cmd)
    keyboard(language)
    finish_setup()
    restore_all()
    return {}


# Browser, Rechner, Kalender, Kamera, Uhr, Kontakte, Bilder, Musik, Recorder; je nach Image mit altem oder neuem Namen.
# Nicht dabei ist com.android.documentsui: Ohne sie kann keine App mehr eine Datei auswaehlen.
UNUSED = ("org.lineageos.jelly", "com.android.calculator2", "com.android.providers.calendar", "org.lineageos.etar",
          "org.lineageos.aperture", "com.android.deskclock", "com.android.contacts", "com.android.gallery3d",
          "org.lineageos.glimpse", "org.lineageos.eleven", "org.lineageos.twelve", "org.lineageos.recorder")
STORE = "com.aurora.store"


def slim(value):
    """Unbenutzte Apps abschalten (nicht loeschen) und dunkles Design; aus stellt beides zurueck."""
    on, night = value["on"] is True, value["night"]
    if night not in ("yes", "no", "auto"):
        raise ValueError("ungültiges Design")
    have = {x.removeprefix("package:") for x in android("pm", "list", "packages").splitlines()}
    if not have:
        raise ValueError("Android antwortet nicht")
    for name in UNUSED:
        if name in have:
            android("pm", *(("disable-user",) if on else ("enable",)), "--user", "0", name)
    off = {x.removeprefix("package:") for x in android("pm", "list", "packages", "-d").splitlines()}
    if any((name in off) != on for name in UNUSED if name in have):
        raise ValueError("Android hat nicht alles übernommen")
    if on:
        m = re.search(r"Night mode: (yes|no|auto)", android("cmd", "uimode", "night"))
        night = m[1] if m else "no"
    android("cmd", "uimode", "night", "yes" if on else night)
    return {"night": night}


def store_rights(_):
    """Der Aurora Store darf Apps installieren, ohne dass man das erst in den Einstellungen von Android sucht."""
    android("appops", "set", STORE, "REQUEST_INSTALL_PACKAGES", "allow")
    return {}


def repaint(_):
    """Alles zeigen und einmal neu zeichnen: erst dann oeffnet Waydroid sein Fenster."""
    android("setprop", "waydroid.active_apps", "Waydroid")
    android("service", "call", "SurfaceFlinger", "1004")
    return {}


def as_user(path):
    """Datei mit den Rechten des Aufrufers oeffnen, nicht mit denen von root."""
    uid = int(os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID") or 65534)
    os.seteuid(uid)
    try:
        return open(path, "rb")
    finally:
        os.seteuid(0)


def feed(path, *args):
    """Datei ueber eine Pipe an einen Befehl in Android geben."""
    with as_user(path) as f:
        p = subprocess.Popen(["/usr/bin/waydroid", "shell", "--", *args], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            shutil.copyfileobj(f, p.stdin, 1 << 20)
            p.stdin.close()
        except BrokenPipeError:
            pass
        out = p.stdout.read().decode(errors="replace").strip()
        p.wait(600)
        return out


def install(value):
    name, apks, obbs = package(value["package"]), value["apks"], value["obbs"]
    finish_setup()
    out = android("pm", "install-create", "-r", "-g", "--bypass-low-target-sdk-block")
    m = re.search(r"\[(\d+)\]", out)
    if not m:
        raise ValueError("Installation nicht möglich: " + out[-200:])
    for i, path in enumerate(apks):
        with as_user(path) as f:
            size = os.fstat(f.fileno()).st_size
        out = feed(path, "pm", "install-write", "-S", str(size), m[1], f"{i}.apk", "-")
        if "Success" not in out:
            android("pm", "install-abandon", m[1])
            return {"done": False, "out": out[-400:]}
    out = android("sh", "-c", f"pm install-commit {m[1]} 2>&1", timeout=600)
    if "Success" not in out:
        return {"done": False, "out": out[-400:]}
    for path in obbs:
        file = os.path.basename(path)
        if not re.fullmatch(r"[A-Za-z0-9._-]+\.obb", file):
            raise ValueError("ungültiger Name einer Zusatzdatei")
        feed(path, "sh", "-c", f"mkdir -p /sdcard/Android/obb/{name} && cat > /sdcard/Android/obb/{name}/{file}")
    rights(name)
    return {"done": True, "out": ""}


def rights(value):
    """"install -g" wirkt in Android 16 nicht; ohne diese Rechte sucht die App nicht nach dem Board."""
    for right in ("BLUETOOTH_SCAN", "BLUETOOTH_CONNECT", "ACCESS_COARSE_LOCATION", "ACCESS_FINE_LOCATION"):
        android("pm", "grant", package(value), "android.permission." + right)
    return {}


# ---------------------------------------------------------------- Wechsel zum Play Store
BACKUP = "/data/local/tmp/dartdeck-wechsel"
OBB = "/data/media/0/Android/obb"
LABELS = {"install": ("Installieren", "Install"), "update": ("Aktualisieren", "Update"),
          "installed": ("Deinstallieren", "Uninstall")}
BLOCKED = ("in deinem Land nicht verfügbar", "available in your country", "nicht mit deinem Gerät kompatibel",
           "compatible with your device", "compatible with this device", "nicht mit diesem Gerät kompatibel")


def play_fresh(value):
    """Play Store frisch auf der Seite dieser App oeffnen, damit keine andere Seite im Weg ist."""
    restart_play(None)
    return play(value)


def buttons(xml, title):
    """Knoepfe der App-Seite {Art: (x, y)}. Nur dicht unter dem Titel der App: weiter unten stehen andere Apps."""
    nodes = []
    for node in ET.fromstring(xml[max(0, xml.find("<?xml")):]).iter("node"):
        if node.get("package") == "com.android.vending":
            nodes.append((node.get("text") or node.get("content-desc") or "",
                          [int(x) for x in re.findall(r"-?\d+", node.get("bounds") or "")]))
    head = next((b for text, b in nodes if text.strip().casefold() == title.strip().casefold() and len(b) == 4), None)
    if not head:
        return {}
    found = {}
    for text, b in nodes:
        for kind, labels in LABELS.items():
            if text in labels and len(b) == 4 and head[3] <= b[1] <= head[3] + 500 and b[0] < head[0] + 600:
                found.setdefault(kind, ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2))
    if "update" not in found and any(part in text for text, _ in nodes for part in BLOCKED):
        found["blocked"] = (0, 0)
    return found


def screen():
    """Was Android gerade zeigt, als XML."""
    file = "/data/local/tmp/dartdeck-ui.xml"
    return android("sh", "-c", f"export EXTERNAL_STORAGE=/sdcard; uiautomator dump {file} >/dev/null 2>&1; "
                               f"cat {file}; rm -f {file}")


def play_progress(_):
    """Ladestand von der App-Seite, etwa "63% von 141 MB"; "" = gerade keiner zu sehen."""
    m = re.search(r'(?:text|content-desc)="(\d{1,3}\s?%[^"&]{0,40})', screen())      # bis zum Umbruch (&#10;)
    return {"text": m[1].strip() if m else ""}


def play_look(title):
    try:
        return {"buttons": buttons(screen(), title)}
    except ET.ParseError:                      # Seite bewegt sich noch
        return {"buttons": {}}


def play_press(value):
    spot = play_look(value["title"])["buttons"].get(value["kind"]) if value["kind"] in ("install", "update") else None
    if spot:
        android("input", "tap", str(spot[0]), str(spot[1]))
    return {"pressed": bool(spot)}


def installed_files(name):
    return [x[8:] for x in android("pm", "path", name).splitlines() if x.startswith("package:/data/app/")]


def detach(value):
    """App-Dateien sichern und die App entfernen, ihre Daten aber behalten (-k)."""
    name = package(value)
    files, folder = installed_files(name), f"{BACKUP}/{name}"
    if not files:
        raise ValueError("Die App ist nicht installiert.")
    android("rm", "-rf", folder)
    android("mkdir", "-p", folder)
    for i, file in enumerate(files):
        android("cp", file, f"{folder}/{i}.apk", timeout=300)
        if android("stat", "-c", "%s", file) != android("stat", "-c", "%s", f"{folder}/{i}.apk"):
            android("rm", "-rf", folder)
            raise ValueError("Die App ließ sich nicht sichern, vermutlich fehlt Speicherplatz.")
    android("mv", f"{OBB}/{name}", f"{folder}/obb")
    if "Success" not in android("sh", "-c", f"pm uninstall -k {name} 2>&1", timeout=120):
        restore(name)
        raise ValueError("Die App ließ sich nicht entfernen.")
    return {}


def restore(value):
    """Gesicherte App wieder einspielen (falls sie fehlt) und die Sicherung wegraeumen."""
    name = package(value)
    folder = f"{BACKUP}/{name}"
    apks = [x for x in android("ls", folder).split() if x.endswith(".apk")]
    if apks and not installed_files(name):
        m = re.search(r"\[(\d+)\]", android("pm", "install-create", "-r", "-g", "--bypass-low-target-sdk-block"))
        if m:
            for apk in apks:
                android("pm", "install-write", m[1], apk, f"{folder}/{apk}", timeout=300)
            android("pm", "install-commit", m[1], timeout=600)
        if not installed_files(name):          # Sicherung liegen lassen, naechster Versuch bei "prepare"
            return {"done": False}
        rights(name)
    if not android("ls", "-d", f"{OBB}/{name}"):
        android("mv", f"{folder}/obb", f"{OBB}/{name}")
    android("rm", "-rf", folder)
    return {"done": True}


def restore_all():
    """Nach einem abgebrochenen Wechsel (Absturz, Strom weg) fehlende Apps zurueckholen."""
    for name in android("ls", BACKUP).split():
        if PACKAGE.fullmatch(name):
            restore(name)


COMMANDS = {"repaint": repaint, "prepare": prepare, "keyboard": set_keyboard, "install": install, "status": status,
            "device_id": device_id, "add_account": add_account, "play": play,
            "restart_play": restart_play, "uninstall": uninstall, "rights": rights, "slim": slim,
            "store_rights": store_rights, "play_fresh": play_fresh,
            "play_look": play_look,
            "play_progress": play_progress, "play_press": play_press, "detach": detach, "restore": restore}


def main():
    print(json.dumps({"ok": True}), flush=True)
    for line in sys.stdin:
        try:
            req = json.loads(line)
            answer = {"ok": True, **COMMANDS[req["cmd"]](req.get("arg"))}
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            answer = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        except (OSError, subprocess.TimeoutExpired) as e:
            answer = {"ok": False, "error": f"Android antwortet nicht ({type(e).__name__})."}
        print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main()
