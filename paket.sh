#!/bin/bash
# Baut eine Veroeffentlichung nach paket/. Alle vier Dateien gehoeren in das Release auf GitHub:
#   dartdeck.tar.gz, .sha256 (fuer install.sh), .sig (Unterschrift fuer upd_helper.py), dartdeck.json (Version und Neues)
# Der geheime Schluessel liegt nur auf dem Rechner des Entwicklers. Ohne ihn nimmt kein DartDeck ein Update an.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
schluessel=${DARTDECK_SCHLUESSEL:-$HOME/.config/dartdeck-signatur/schluessel}
version=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' app/dartdeck/__init__.py)
neues=$(awk -v v="## $version" '$0 == v {an = 1; next} /^## / {an = 0} an' NEUES.md)
englisch=$(awk -v v="## $version" '$0 == v {an = 1; next} /^## / {an = 0} an' NEWS.en.md)
[ -n "$englisch" ] || { echo "In NEWS.en.md fehlt der Abschnitt $version." >&2; exit 1; }
python3 werkzeug/sprachen.py || { echo "Die Sprachdateien sind nicht vollständig." >&2; exit 1; }
[ -n "$neues" ] || { echo "In NEUES.md fehlt der Abschnitt $version." >&2; exit 1; }
grep -qF "$(cut -d' ' -f2 "$schluessel.pub")" app/dartdeck/upd_helper.py ||
    { echo "Der Schlüssel passt nicht zu upd_helper.py." >&2; exit 1; }
rm -rf paket
mkdir paket
tar --sort=name --owner=0 --group=0 --numeric-owner --exclude=__pycache__ --exclude=dartbridge-vorher.sha256 \
    -czf paket/dartdeck.tar.gz app android system installieren.sh LICENSE
cd paket
sha256sum dartdeck.tar.gz > dartdeck.tar.gz.sha256
ssh-keygen -q -Y sign -f "$schluessel" -n dartdeck-update dartdeck.tar.gz
python3 -c 'import json, sys; print(json.dumps({"version": sys.argv[1], "news": sys.argv[2].strip(), "news_en": sys.argv[3].strip()}, ensure_ascii=False))' \
    "$version" "$neues" "$englisch" > dartdeck.json
cat dartdeck.json
