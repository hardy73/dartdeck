#!/bin/bash
# Startet DartDeck aus der Arbeitskopie. DARTDECK_HOME kann einen anderen Datenordner nennen.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
PY=/opt/dartdeck/venv/bin/python
[ -x "$PY" ] || { echo "Die Python-Umgebung fehlt. Bitte zuerst ./installieren.sh umzug aufrufen." >&2; exit 1; }
export PYTHONPATH=$PWD/app PYTHONDONTWRITEBYTECODE=1
exec "$PY" -m dartdeck.main "$@"
