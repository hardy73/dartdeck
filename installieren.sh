#!/bin/bash
# Spielt die Arbeitskopie ein. Aufruf: installieren.sh neu | update | umzug | dartdeck | dartbridge | waydroid-overlay | alt-loeschen [--ja]
#   neu               frischer Rechner: nur DartDeck selbst, den Rest macht der Assistent (wiederholbar)
#   update            wie neu, als root durch upd_helper.py; DartDeck wartet so lange
#   umzug             DartDeck vollstaendig einrichten und Daten von ApkStation uebernehmen (wiederholbar)
#   dartdeck          Programmdateien und Symbol aktualisieren, alter Stand in /opt/dartdeck/sicherung-<Zeit>
#   dartbridge        geaenderte Dateien nach ~/dartbridge
#   waydroid-overlay  Dateien fuer Android (Bluetooth, Video, Bildausgabe)
#   alt-loeschen      ApkStation entfernen, fragt vorher nach
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

# Nur fuer Tests: DARTDECK_WURZEL verlegt alle Pfade in einen Sandkasten, attrappen/ darin ersetzt Systembefehle
W=${DARTDECK_WURZEL:-}
if [ -n "$W" ]; then
    if [[ $W != /*/* || ! -x $W/attrappen/sudo ]]; then echo "DARTDECK_WURZEL ist kein Sandkasten." >&2; exit 1; fi
    HOME=$W$HOME PATH=$W/attrappen:$PATH
fi
if [ "$(id -u)" = 0 ] && [ "${1:-}" = update ]; then
    sudo() { "$@"; }
elif [ "$(id -u)" = 0 ]; then echo "Bitte ohne sudo aufrufen / please run without sudo" >&2; exit 1; fi

NEU=$W/opt/dartdeck
ALT=$W/opt/apkstation
BIN=$W/usr/local/bin
MENUE=$W/usr/local/share/applications
SYMBOL=$W/usr/local/share/icons/hicolor/scalable/apps
ERWEITERUNGEN=$W/usr/local/share/gnome-shell/extensions
RECHTE=$W/usr/share/polkit-1/actions
DIENSTE=$W/usr/local/lib/systemd/user
TEILE=$W/usr/local/share
OVERLAY=$W/var/lib/waydroid/overlay
RC=vendor/etc/init
DATEN=${HOME:?}/.local/share/dartdeck
ALTDATEN=${HOME:?}/.local/share/apkstation
stamp=$(date +%Y%m%d-%H%M%S)
schritt="" b="" getauscht=""

# Text in der Sprache des Benutzers: t "deutsch" "englisch"
t() { case ${LC_ALL:-${LC_MESSAGES:-${LANG:-}}} in de*) echo "$1" ;; *) echo "$2" ;; esac; }
fehler() { echo "$*" >&2; exit 1; }
melde() { schritt=$1; echo "== $1"; }

ende() {
    local rc=$?
    trap - EXIT
    if [ $rc != 0 ] && [ -n "$schritt" ]; then
        # Tausch der Programmdateien halb fertig: alten Stand zurueckholen
        if [ -n "$b" ] && [ -d "$b/dartdeck" ] && [ ! -e "$NEU/app/dartdeck" ]; then
            sudo mv "$b/dartdeck" "$NEU/app/dartdeck" && t "Der vorige Stand von DartDeck ist wieder da." "The previous version of DartDeck is back." >&2
        fi
        if [ -z "$getauscht" ] && [ -d "$NEU/venv.alt" ]; then           # Pakete gehoeren zum vorigen Stand
            if [ -d "$NEU/venv" ]; then sudo mv "$NEU/venv" "$NEU/venv.verworfen"; fi
            sudo mv "$NEU/venv.alt" "$NEU/venv"
            sudo rm -rf -- "${NEU:?}/venv.verworfen"
        fi
        echo "$(t "ABGEBROCHEN bei" "ABORTED at"): $schritt" >&2
        if [ "$aufruf" = umzug ] && [ -d "$ALT" ]; then echo "ApkStation ist weiter benutzbar." >&2; fi
        t "Nach dem Beheben einfach erneut aufrufen." "Once this is fixed, simply run it again." >&2
    fi
    exit $rc
}

laeuft_nicht() {
    if pgrep -u "$(id -u)" -f '^[^ ]*python[0-9.]*( -[^ ]+)* -m (apkstation|dartdeck)\.main( |$)' >/dev/null; then
        fehler "$(t "Bitte zuerst ApkStation und DartDeck schließen." "Please close ApkStation and DartDeck first.")"
    fi
}

waydroid_aus() {
    local s
    s=$(waydroid status 2>&1 || true)
    if [[ $s =~ Session:[[:space:]]*RUNNING ]]; then fehler "Waydroid läuft noch."; fi
}

quelle_pruefen() {
    local f
    for f in app/dartdeck/{main.py,core.py,upd_helper.py,fenster.qml,sprachen/en.json} app/THIRD_PARTY.txt LICENSE \
             system/{dartdeck,dartdeck.desktop,dartdeck.svg,de.dartdeck.policy,umgebung.py,pakete.txt} \
             system/{start,tastatur,touch,sitzung}@dartdeck/{metadata.json,extension.js} \
             system/sitzung/{anmeldung.desktop,dartdeck.session,dartdeck.json,ziel.conf,ohne.conf,oberflaeche.conf,anmeldefenster,notausgang,neu-anmelden,fensterknoepfe} \
             system/sitzung/dartdeck-{sitzung,notausgang}.service android/{dartdeck_waydroid.cil,hwcomposer-korrektur.py} \
             android/overlay/$RC/dartdeck-video.rc; do
        [ -s "$f" ] || fehler "$(t "In der Arbeitskopie fehlt $f." "$f is missing from the package.")"
    done
}

# sudo in Schleifen mit </dev/null, damit es nicht die Dateiliste liest
dateien() { (cd "$1" && find . -type f -not -path '*/__pycache__/*' -printf '%P\0' | sort -z); }

# Startprobe: Import aller Module und Aufruf --check. $1 = Ordner, der das Paket dartdeck enthaelt
probe() {
    (cd / && PYTHONPATH=$1 PYTHONDONTWRITEBYTECODE=1 QT_QPA_PLATFORM=offscreen "$NEU/venv/bin/python" - <<'PY'
import importlib
import pathlib
import dartdeck
top = pathlib.Path(dartdeck.__file__).parent
for f in sorted(top.rglob("*.py")):
    if f.name not in ("__init__.py", "__main__.py"):
        importlib.import_module(".".join(f.relative_to(top.parent).with_suffix("").parts))
print(f"  DartDeck {dartdeck.__version__}: OK")
PY
    )
    if [[ $aufruf = neu || $aufruf = update ]]; then return; fi       # Waydroid und DartBridge kommen erst mit dem Assistenten
    (cd / && PYTHONPATH=$1 PYTHONDONTWRITEBYTECODE=1 "$NEU/venv/bin/python" -m dartdeck.main --check)
}

# Der eingebaute Browser fehlt hier mit Absicht: Umgebungen von vor 4.2 gehen den sicheren Weg ueber umgebung_erneuern
umgebung_gut() {
    [ -e "$NEU/venv/vollstaendig" ] &&
        (cd / && "$NEU/venv/bin/python" -I -c 'import PySide6.QtQuick, PySide6.QtWidgets, pyaxmlparser, apksearch') 2>/dev/null
}

# Andere Paketfassungen: daneben aufbauen und erst tauschen, wenn alles geladen ist
umgebung_erneuern() {
    local n=$NEU/venv.neu
    t "  Lade neue Pakete aus dem Netz" "  Downloading new packages"
    sudo rm -rf -- "${NEU:?}/venv.neu" "${NEU:?}/venv.alt"
    sudo python3 -I -m venv "$n"
    sudo "$n/bin/python" -I -m pip install --quiet --no-cache-dir --disable-pip-version-check \
        --only-binary :all: -r system/pakete.txt
    (cd / && "$n/bin/python" -I -c 'import PySide6.QtQuick, PySide6.QtWebEngineWidgets, PySide6.QtWidgets, pyaxmlparser, apksearch')
    sudo install -m644 system/pakete.txt "$n/pakete.txt"
    sudo touch "$n/vollstaendig"
    sudo restorecon -R "$n"
    sudo mv "$NEU/venv" "$NEU/venv.alt"
    sudo mv "$n" "$NEU/venv"
}

umgebung() {
    local rc=0
    if umgebung_gut; then
        # Umgebungen von vor 4.0 haben keine Liste, enthalten aber dieselben Fassungen
        if [ ! -e "$NEU/venv/pakete.txt" ]; then sudo install -m644 system/pakete.txt "$NEU/venv/pakete.txt"; fi
        if cmp -s system/pakete.txt "$NEU/venv/pakete.txt"; then t "  schon vorhanden" "  already present"; else umgebung_erneuern; fi
        return
    fi
    sudo rm -rf -- "${NEU:?}/venv"
    sudo python3 -I -m venv --without-pip "$NEU/venv"
    # Aus der alten Umgebung uebernehmen (ohne Netz, dieselben erprobten Dateien), sonst aus dem Netz
    if [ -d "$ALT/venv" ]; then
        sudo python3 -I system/umgebung.py "$ALT/venv" "$NEU/venv" || rc=$?
    else
        rc=3
    fi
    if [ $rc = 3 ]; then
        t "  Lade die Pakete aus dem Netz" "  Downloading the packages"
        sudo rm -rf -- "${NEU:?}/venv"
        sudo python3 -I -m venv "$NEU/venv"
        sudo "$NEU/venv/bin/python" -I -m pip install --quiet --no-cache-dir --disable-pip-version-check \
            --only-binary :all: -r system/pakete.txt
    elif [ $rc != 0 ]; then
        return $rc
    fi
    sudo restorecon -R "$NEU/venv"
    sudo install -m644 system/pakete.txt "$NEU/venv/pakete.txt"
    sudo touch "$NEU/venv/vollstaendig"
    umgebung_gut || fehler "$(t "Die neue Python-Umgebung funktioniert nicht." "The new Python environment does not work.")"
}

# Neue Fassung erst daneben ablegen und pruefen, dann tauschen
programm() {
    local f
    sudo rm -rf -- "${NEU:?}/app.neu"
    dateien app/dartdeck | while IFS= read -r -d '' f; do
        sudo install -D -m644 "app/dartdeck/$f" "$NEU/app.neu/dartdeck/$f" </dev/null
    done
    sudo chmod 755 "$NEU/app.neu/dartdeck/"{ende,kamera,sys,upd,wd}_helper.py       # ruft pkexec direkt auf
    probe "$NEU/app.neu"
    sudo install -D -m644 app/THIRD_PARTY.txt "$NEU/app/THIRD_PARTY.txt"
    sudo install -D -m644 LICENSE "$NEU/app/LICENSE"
    if [ -d "$NEU/app/dartdeck" ]; then
        if diff -rq -x __pycache__ "$NEU/app/dartdeck" "$NEU/app.neu/dartdeck" >/dev/null; then
            sudo rm -rf -- "${NEU:?}/app.neu"
            t "  Programmdateien sind schon aktuell" "  Program files are already up to date"
            return
        fi
        b=$NEU/sicherung-$stamp
        sudo mkdir "$b"
        sudo touch "$b/.von-installieren.sh"
        sudo mv "$NEU/app/dartdeck" "$b/dartdeck"
    fi
    sudo mv "$NEU/app.neu/dartdeck" "$NEU/app/dartdeck"
    getauscht=1
    sudo rmdir "$NEU/app.neu"
    sudo restorecon -R "$NEU/app"
    [ -n "$b" ] || return 0
    t "  Alter Stand: $b" "  Previous version: $b"
    # Nur selbst angelegte Sicherungen loeschen, die letzten 3 bleiben
    find "$NEU" -mindepth 1 -maxdepth 1 -type d -name 'sicherung-*' -printf '%f\n' | sort -r |
        while IFS= read -r f; do
            if [[ $f =~ ^sicherung-[0-9]{8}-[0-9]{6}$ && -e $NEU/$f/.von-installieren.sh ]]; then echo "$f"; fi
        done | tail -n +4 | while IFS= read -r f; do sudo rm -rf -- "${NEU:?}/${f:?}" </dev/null; done
}

daten() {
    if [ ! -d "$ALTDATEN" ]; then echo "  keine Daten von ApkStation vorhanden"; return; fi
    if [ -d "$DATEN" ]; then
        # Ein Probelauf vor dem Umzug legt eine leere App-Liste an, die nicht gelten soll
        if python3 -I - "$DATEN/config.json" <<'PY'
import json
import sys
try:
    sys.exit(0 if json.load(open(sys.argv[1]))["apps"] else 1)
except (OSError, ValueError, KeyError, TypeError):
    sys.exit(1)
PY
        then echo "  DartDeck hat schon eigene Daten, sie bleiben unverändert"; return; fi
        mv -- "$DATEN" "$DATEN.leer-$stamp"
        echo "  Leere Daten beiseitegelegt: $DATEN.leer-$stamp"
    fi
    rm -rf -- "${HOME:?}/.local/share/dartdeck.umzug"
    cp -a -- "$ALTDATEN" "$DATEN.umzug"
    rm -f -- "${HOME:?}/.local/share/dartdeck.umzug/lock"
    python3 -I - "$DATEN.umzug/config.json" "$ALTDATEN" "$DATEN" <<'PY'
import json
import os
import sys
file, old, new = sys.argv[1:]
if not os.path.exists(file):
    sys.exit()


def walk(x):
    if isinstance(x, dict):
        return {k: walk(v) for k, v in x.items()}
    if isinstance(x, list):
        return [walk(v) for v in x]
    if isinstance(x, str) and (x == old or x.startswith(old + "/")):
        return new + x[len(old):]
    return x


with open(file, encoding="utf-8") as f:
    data = json.load(f)
with open(file, "w", encoding="utf-8") as f:
    json.dump(walk(data), f, indent=2, ensure_ascii=False)
PY
    mv -T -- "$DATEN.umzug" "$DATEN"
}

system_eintraege() {
    sudo mkdir -p "$BIN"
    sudo ln -sfn "$NEU/bin/dartdeck" "$BIN/dartdeck"
    local f
    sudo install -D -m755 system/dartdeck "$NEU/bin/dartdeck"
    dateien android | while IFS= read -r -d '' f; do
        sudo install -D -m644 "android/$f" "$NEU/android/$f" </dev/null
    done
    for f in {start,tastatur,touch,sitzung}@dartdeck/{metadata.json,extension.js}; do
        sudo install -D -m644 "system/$f" "$ERWEITERUNGEN/$f"
    done
    sudo install -D -m644 system/de.dartdeck.policy "$RECHTE/de.dartdeck.policy"
    sudo restorecon -R "$NEU/bin" "$NEU/android" "$ERWEITERUNGEN"/{start,tastatur,touch,sitzung}@dartdeck "$RECHTE/de.dartdeck.policy"
    sudo install -D -m644 system/dartdeck.svg "$SYMBOL/dartdeck.svg"
    sudo install -D -m644 system/dartdeck.desktop "$MENUE/dartdeck.desktop"
    sudo restorecon "$BIN/dartdeck" "$SYMBOL/dartdeck.svg" "$MENUE/dartdeck.desktop"
    sitzung
    anmeldefenster || t "  Die Bildschirmtastatur im Anmeldefenster ließ sich nicht einschalten" "  Could not turn on the on-screen keyboard for the sign-in screen"
}

# Anmeldesitzung „DartDeck“ ohne den Schreibtisch von GNOME. Sie steht nur zur Wahl, einschalten kann man sie in DartDeck
sitzung() {
    local f
    sudo install -m755 system/sitzung/{notausgang,neu-anmelden,fensterknoepfe} "$NEU/bin/"
    sudo install -D -m644 system/sitzung/anmeldung.desktop "$TEILE/wayland-sessions/dartdeck.desktop"
    sudo install -D -m644 system/sitzung/dartdeck.session "$TEILE/gnome-session/sessions/dartdeck.session"
    sudo install -D -m644 system/sitzung/dartdeck.json "$TEILE/gnome-shell/modes/dartdeck.json"
    sudo install -D -m644 system/sitzung/ziel.conf "$DIENSTE/gnome-session@dartdeck.target.d/dartdeck.conf"
    sudo install -D -m644 system/sitzung/oberflaeche.conf "$DIENSTE/org.gnome.Shell@dartdeck.service.d/dartdeck.conf"
    for f in gnome-software localsearch-3; do
        sudo install -D -m644 system/sitzung/ohne.conf "$DIENSTE/$f.service.d/dartdeck.conf"
    done
    sudo install -m644 system/sitzung/dartdeck-{sitzung,notausgang}.service "$DIENSTE/"
    sudo restorecon -R "$NEU/bin" "$DIENSTE" "$TEILE"/{wayland-sessions,gnome-session,gnome-shell/modes}
}

# Ohne Tastatur kaeme man sonst nicht am Anmeldefenster vorbei. Wer sie dort ausschaltet, behaelt seine Wahl
anmeldefenster() {
    local db=$W/etc/dconf/db
    [ -d "$db/gdm.d" ] || return 0
    python3 -I -c 'import sys; sys.path.insert(0, "app"); from dartdeck.sys_helper import touchscreens; sys.exit(not touchscreens())' || return 0
    sudo install -m644 system/sitzung/anmeldefenster "$db/gdm.d/90-dartdeck" && sudo dconf update && sudo restorecon -R "$db"
}

# Stylus gehoert seit 4.8.0 nicht mehr dazu. Ohne Schalter koennte man es sonst nie mehr loswerden
stylus_austragen() {
    local f=$W/etc/chromium/policies/managed/dartdeck.json
    grep -qs clngdbkpkpeebahjckkjfobafhncgmne "$f" || return 0
    sudo python3 -I - "$f" <<'PY' || t "  Stylus ließ sich nicht austragen" "  Could not remove Stylus"
import json
import os
import sys
path = sys.argv[1]
with open(path) as f:
    data = json.load(f)
data["ExtensionSettings"].pop("clngdbkpkpeebahjckkjfobafhncgmne", None)
if data["ExtensionSettings"]:
    with open(path + ".neu", "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.chmod(path + ".neu", 0o644)
    os.replace(path + ".neu", path)
else:
    os.unlink(path)
PY
}

selinux_modul() {
    local liste prio
    sudo semodule -i android/dartdeck_waydroid.cil
    liste=$(sudo semodule -lfull)
    grep -Eq '^[0-9]+ +dartdeck_waydroid( |$)' <<<"$liste" || fehler "Das SELinux-Modul wurde nicht geladen."
    prio=$(awk '$2 == "apkstation_waydroid" {print $1; exit}' <<<"$liste")
    if [ -n "$prio" ]; then sudo semodule -X "$prio" -r apkstation_waydroid; fi
}

overlay_video() {
    sudo install -D -m644 "android/overlay/$RC/dartdeck-video.rc" "$OVERLAY/$RC/dartdeck-video.rc"
    sudo rm -f -- "${OVERLAY:?}/vendor/etc/init/apkstation-video.rc"
    sudo restorecon -R "$OVERLAY"
}

vollstaendig() {
    local f
    umgebung_gut || fehler "Die Python-Umgebung von DartDeck ist unvollständig. Zuerst: installieren.sh umzug"
    for f in "$NEU/app/dartdeck/main.py" "$NEU/bin/dartdeck" "$BIN/dartdeck" "$MENUE/dartdeck.desktop" \
             "$SYMBOL/dartdeck.svg" "$OVERLAY/$RC/dartdeck-video.rc"; do
        [ -s "$f" ] || fehler "$f fehlt. Zuerst: installieren.sh umzug"
    done
    if [ -e "$ALTDATEN/config.json" ] && [ ! -s "$DATEN/config.json" ]; then
        fehler "Die App-Liste ist noch nicht übernommen. Zuerst: installieren.sh umzug"
    fi
    if grep -qF "\"$ALTDATEN/" "$DATEN/config.json" 2>/dev/null; then
        fehler "$DATEN/config.json verweist noch auf den alten Ordner."
    fi
    probe "$NEU/app"
    "$BIN/dartdeck" --check >/dev/null
}

aufruf=${1:-}
case "$aufruf" in
neu|umzug|dartdeck|waydroid-overlay|alt-loeschen) laeuft_nicht ;;
dartbridge) ;;
update) [ "$(id -u)" = 0 ] || [ -n "$W" ] || fehler "Diesen Aufruf benutzt nur DartDeck selbst." ;;
*) sed -n '2,9s/^# \?//p' "$0"; exit 1 ;;
esac
trap ende EXIT
trap 'exit 130' INT TERM HUP

case "$aufruf" in
neu|update)
    quelle_pruefen
    melde "$(t "Freigabe für Systemdateien" "Permission for system files")"
    sudo mkdir -p "$NEU/app" "$NEU/bin"
    melde "$(t "Python-Umgebung" "Python environment")"
    umgebung
    melde "$(t "Programmdateien und Startprobe" "Program files and start test")"
    programm
    melde "$(t "Startmenü" "Start menu")"
    system_eintraege
    stylus_austragen
    sudo rm -rf -- "${NEU:?}/venv.alt"
    t "DartDeck ist installiert." "DartDeck is installed." ;;
umzug)
    quelle_pruefen
    waydroid_aus
    melde "$(t "Freigabe für Systemdateien" "Permission for system files")"
    sudo mkdir -p "$NEU/app" "$NEU/bin"
    melde "$(t "Python-Umgebung" "Python environment")"
    umgebung
    melde "$(t "Programmdateien und Startprobe" "Program files and start test")"
    programm
    melde "Einstellungen und App-Liste"
    daten
    melde "$(t "Startmenü" "Start menu")"
    system_eintraege
    melde "SELinux-Modul"
    selinux_modul
    melde "Videoeinstellung für Android"
    overlay_video
    melde "Abschließende Startprobe"
    vollstaendig
    echo "DartDeck ist eingerichtet."
    if [ -d "$ALT" ]; then echo "ApkStation ist noch da. Nach einem Probestart entfernen mit: ./installieren.sh alt-loeschen"; fi ;;
dartdeck)
    quelle_pruefen
    umgebung_gut || fehler "DartDeck ist noch nicht eingerichtet. Zuerst: installieren.sh umzug"
    melde "$(t "Programmdateien und Startprobe" "Program files and start test")"
    programm
    melde "Startmenü und Symbol"
    system_eintraege
    echo "Fertig." ;;
dartbridge)
    d=$HOME/dartbridge q=dartbridge-kopie s=$HOME/dartbridge/sicherung-$stamp
    neu=" README.md CHANGELOG.md requirements.txt dartbridge/app.py "
    grep -q '"0.58.0"' "$d/dartbridge/__init__.py" || fehler "DartBridge hat eine andere Version, Abbruch."
    # Jede Datei muss dem Stand vor der Umbenennung entsprechen; die vier geaenderten duerfen schon neu sein
    offen=()
    while read -r summe f; do
        [ -f "$d/$f" ] || fehler "$d/$f fehlt, Abbruch."
        ist=$(sha256sum <"$d/$f")
        if [[ $neu == *" $f "* ]]; then
            if cmp -s "$q/$f" "$d/$f"; then continue; fi
            offen+=("$f")
        fi
        [ "${ist%% *}" = "$summe" ] || fehler "$d/$f wurde inzwischen geändert, Abbruch."
    done <system/dartbridge-vorher.sha256
    schritt="DartBridge aktualisieren"
    if [ ${#offen[@]} = 0 ]; then
        echo "Die Dateien sind schon aktuell, DartBridge wird nur neu gestartet."
    else
        mkdir "$s"
        for f in "${offen[@]}"; do cp -p "$d/$f" "$s/"; done
        for f in "${offen[@]}"; do cp "$q/$f" "$d/$f"; done
        echo "Alter Stand: $s"
    fi
    sudo systemctl restart dartbridge
    echo "Installiert." ;;
waydroid-overlay)
    quelle_pruefen
    waydroid_aus
    schritt="Dateien für Android"
    dateien android/overlay | while IFS= read -r -d '' f; do
        sudo install -D -m644 "android/overlay/$f" "$OVERLAY/$f" </dev/null
        echo "Installiert: $OVERLAY/$f"
    done
    overlay_video
    # Bildausgabe: Original aus dem Image holen, Kopie korrigieren; bei unbekanntem Image das Original behalten
    t=$(mktemp -d); so=vendor/lib64/hw/hwcomposer.waydroid.so
    debugfs -R "dump /lib64/hw/hwcomposer.waydroid.so $t/alt.so" "$W/var/lib/waydroid/images/vendor.img" 2>/dev/null
    [ -s "$t/alt.so" ] || fehler "Das Waydroid-Image ist nicht lesbar."
    rc=0; python3 -I android/hwcomposer-korrektur.py "$t/alt.so" "$t/neu.so" || rc=$?
    if [ $rc = 0 ]; then
        sudo install -D -m644 "$t/neu.so" "$OVERLAY/$so"
        echo "Installiert: $OVERLAY/$so"
    elif [ $rc = 3 ]; then
        sudo rm -f -- "${OVERLAY:?}/vendor/lib64/hw/hwcomposer.waydroid.so"
        echo "Anderes Waydroid-Image: Bildausgabe bleibt im Original."
    else
        fehler "Die Korrektur der Bildausgabe ist fehlgeschlagen."
    fi
    rm -f -- "${t:?}/alt.so" "${t:?}/neu.so"
    rmdir -- "$t"
    sudo restorecon -R "$OVERLAY" ;;
alt-loeschen)
    schritt="Prüfung von DartDeck"
    vollstaendig
    liste=()
    for f in "$ALT" "$BIN/apkstation" "$MENUE/apkstation.desktop" "$SYMBOL/apkstation.svg" "$ALTDATEN"; do
        if [ -e "$f" ] || [ -L "$f" ]; then liste+=("$f"); fi
    done
    if [ ${#liste[@]} = 0 ]; then echo "Von ApkStation ist nichts mehr da."; exit 0; fi
    echo "Das wird gelöscht:"
    du -sh -- "${liste[@]}"
    if [ "$ALTDATEN/config.json" -nt "$DATEN/config.json" ]; then
        echo "Achtung: ApkStation wurde nach dem Umzug noch benutzt. Neuere Einstellungen dort gehen verloren."
    fi
    if [ "${2:-}" != --ja ]; then
        read -r -p "Endgültig löschen? [j/N] " antwort || antwort=""
        if [[ $antwort != [jJ]* ]]; then schritt=""; echo "Nichts gelöscht."; exit 1; fi
    fi
    schritt="Löschen von ApkStation"
    sudo rm -f -- "${MENUE:?}/apkstation.desktop" "${SYMBOL:?}/apkstation.svg" "${BIN:?}/apkstation"
    sudo rm -rf -- "${ALT:?}"
    rm -rf -- "${HOME:?}/.local/share/apkstation"
    echo "ApkStation ist entfernt." ;;
esac
