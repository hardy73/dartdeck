#!/bin/bash
# Installiert DartDeck auf Fedora Workstation (auch zum Aktualisieren):
#   curl -fsSL https://raw.githubusercontent.com/hardy73/dartdeck/main/install.sh | bash
# Alles Weitere (Android, DartBridge, Einstellungen) erledigt danach der Assistent in DartDeck.
set -euo pipefail
QUELLE=${DARTDECK_QUELLE:-https://github.com/hardy73/dartdeck/releases/latest/download}

# In einer Funktion: Bricht der Download dieses Skripts ab, laeuft nichts halb
haupt() {
    # Text in der Sprache des Benutzers: t "deutsch" "englisch"
    t() { case ${LC_ALL:-${LC_MESSAGES:-${LANG:-}}} in de*) echo "$1" ;; *) echo "$2" ;; esac; }
    fehler() { printf '\n%s: %s\n' "$(t "DartDeck kann nicht installiert werden" "DartDeck cannot be installed")" "$*" >&2; exit 1; }
    [ "$(id -u)" != 0 ] || fehler "$(t "Bitte ohne sudo aufrufen." "Please run without sudo.")"
    # shellcheck source=/dev/null
    . /etc/os-release
    [ "${ID:-}" = fedora ] || fehler "$(t "Es läuft nur unter Fedora Workstation." "It only runs on Fedora Workstation.")"
    [ "${VERSION_ID:-0}" -ge 45 ] || fehler "$(t "Nötig ist Fedora 45 oder neuer, hier läuft ${VERSION_ID:-?}." "Fedora 45 or newer is required, this is ${VERSION_ID:-?}.")"
    [ "$(uname -m)" = x86_64 ] || fehler "$(t "Nötig ist ein Rechner mit Intel- oder AMD-Prozessor (64 Bit)." "A computer with an Intel or AMD processor (64-bit) is required.")"
    grep -qw sse4_2 /proc/cpuinfo || fehler "$(t "Der Prozessor ist zu alt für Android (SSE4.2 fehlt)." "The processor is too old for Android (SSE4.2 is missing).")"
    command -v rpm-ostree >/dev/null && fehler "$(t "Fedora Silverblue und Kinoite gehen nicht, nötig ist Fedora Workstation." "Fedora Silverblue and Kinoite do not work, Fedora Workstation is required.")"
    command -v gnome-shell >/dev/null || fehler "$(t "Der GNOME-Desktop fehlt, nötig ist Fedora Workstation." "The GNOME desktop is missing, Fedora Workstation is required.")"
    [ "$(df --output=avail -B1G / | tail -1)" -ge 12 ] || fehler "$(t "Es sind mindestens 12 GB freier Speicherplatz nötig." "At least 12 GB of free disk space are required.")"
    [ "$(awk '/MemTotal/ {print int($2 / 1000000)}' /proc/meminfo)" -ge 4 ] ||
        t "Hinweis: Der Rechner hat weniger als 4 GB Arbeitsspeicher. Android kann langsam laufen." "Note: this computer has less than 4 GB of memory. Android may run slowly."
    sudo -v || fehler "$(t "Dieser Benutzer darf keine Programme installieren (Administrator nötig)." "This user may not install programs (administrator required).")"

    ordner=$(mktemp -d)
    trap 'rm -rf -- "${ordner:?}"' EXIT
    t "DartDeck wird geladen …" "Downloading DartDeck …"
    for datei in dartdeck.tar.gz dartdeck.tar.gz.sha256; do
        curl -fsSL --retry 3 -o "$ordner/$datei" "$QUELLE/$datei" || fehler "$(t "Der Download ist nicht erreichbar." "The download cannot be reached.")"
    done
    (cd "$ordner" && sha256sum --quiet -c dartdeck.tar.gz.sha256) || fehler "$(t "Die geladene Datei ist beschädigt." "The downloaded file is damaged.")"
    mkdir "$ordner/paket"
    tar -xzf "$ordner/dartdeck.tar.gz" -C "$ordner/paket" --no-same-owner
    bash "$ordner/paket/installieren.sh" neu </dev/null

    if [ -n "${WAYLAND_DISPLAY:-}" ]; then
        t "DartDeck startet jetzt und führt dich durch den Rest." "DartDeck is starting now and guides you through the rest."
        setsid -f /usr/local/bin/dartdeck >/dev/null 2>&1 </dev/null
    else
        t "Öffne jetzt DartDeck im Startmenü, es führt dich durch den Rest." "Now open DartDeck from the start menu, it guides you through the rest."
    fi
}
haupt "$@"
