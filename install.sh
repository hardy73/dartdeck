#!/bin/bash
# Installiert DartDeck auf Fedora Workstation (auch zum Aktualisieren):
#   curl -fsSL https://raw.githubusercontent.com/hardy73/dartdeck/main/install.sh | bash
# Alles Weitere (Android, DartBridge, Einstellungen) erledigt danach der Assistent in DartDeck.
set -euo pipefail
QUELLE=${DARTDECK_QUELLE:-https://github.com/hardy73/dartdeck/releases/latest/download}

# In einer Funktion: Bricht der Download dieses Skripts ab, laeuft nichts halb
haupt() {
    fehler() { printf '\nDartDeck kann nicht installiert werden: %s\n' "$*" >&2; exit 1; }
    [ "$(id -u)" != 0 ] || fehler "Bitte ohne sudo aufrufen."
    # shellcheck source=/dev/null
    . /etc/os-release
    [ "${ID:-}" = fedora ] || fehler "Es läuft nur unter Fedora Workstation."
    [ "${VERSION_ID:-0}" -ge 45 ] || fehler "Nötig ist Fedora 45 oder neuer, hier läuft ${VERSION_ID:-?}."
    [ "$(uname -m)" = x86_64 ] || fehler "Nötig ist ein Rechner mit Intel- oder AMD-Prozessor (64 Bit)."
    grep -qw sse4_2 /proc/cpuinfo || fehler "Der Prozessor ist zu alt für Android (SSE4.2 fehlt)."
    command -v rpm-ostree >/dev/null && fehler "Fedora Silverblue und Kinoite gehen nicht, nötig ist Fedora Workstation."
    command -v gnome-shell >/dev/null || fehler "Der GNOME-Desktop fehlt, nötig ist Fedora Workstation."
    [ "$(df --output=avail -B1G / | tail -1)" -ge 12 ] || fehler "Es sind mindestens 12 GB freier Speicherplatz nötig."
    [ "$(awk '/MemTotal/ {print int($2 / 1000000)}' /proc/meminfo)" -ge 4 ] ||
        echo "Hinweis: Der Rechner hat weniger als 4 GB Arbeitsspeicher. Android kann langsam laufen."
    sudo -v || fehler "Dieser Benutzer darf keine Programme installieren (Administrator nötig)."

    ordner=$(mktemp -d)
    trap 'rm -rf -- "${ordner:?}"' EXIT
    echo "DartDeck wird geladen …"
    for datei in dartdeck.tar.gz dartdeck.tar.gz.sha256; do
        curl -fsSL --retry 3 -o "$ordner/$datei" "$QUELLE/$datei" || fehler "Der Download ist nicht erreichbar."
    done
    (cd "$ordner" && sha256sum --quiet -c dartdeck.tar.gz.sha256) || fehler "Die geladene Datei ist beschädigt."
    mkdir "$ordner/paket"
    tar -xzf "$ordner/dartdeck.tar.gz" -C "$ordner/paket" --no-same-owner
    bash "$ordner/paket/installieren.sh" neu </dev/null

    if [ -n "${WAYLAND_DISPLAY:-}" ]; then
        echo "DartDeck startet jetzt und führt dich durch den Rest."
        setsid -f /usr/local/bin/dartdeck >/dev/null 2>&1 </dev/null
    else
        echo "Öffne jetzt DartDeck im Startmenü, es führt dich durch den Rest."
    fi
}
haupt "$@"
