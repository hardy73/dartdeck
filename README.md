# DartDeck

[English](README.en.md)

Macht aus einem Rechner mit Fedora Workstation einen Dartrechner: DartDeck richtet Android (Waydroid), DartBridge und auf
Wunsch Autodarts ein und startet alles aus einer Oberfläche.

## Installieren

Nötig sind Fedora Workstation 45 oder neuer, ein Prozessor von Intel oder AMD (64 Bit) und 12 GB freier Speicherplatz.
Im Terminal:

```
curl -fsSL https://raw.githubusercontent.com/hardy73/dartdeck/main/install.sh | bash
```

Danach öffnet sich DartDeck, ein Assistent führt durch den Rest.

## Spielen

Unter „Spielen“ startet ein Tipp auf die Kachel die App. Mit „Anordnen“ schiebst du die Kacheln auf einem Raster dorthin,
wo du sie haben willst; Vollbild und Fenster merken sich ihre Anordnung getrennt. DartBridge ist in DartDeck eingebaut.
Mehr dazu steht in der Leiste unter „Anleitung“.

Autodarts hat eine eigene Seite: spielen, Board einrichten, aktualisieren und auf Wunsch Browser-Erweiterungen
(Autodarts Layouts, Tools for Autodarts). Diese kommen aus dem Chrome Web Store und von anderen Entwicklern. DartDeck
trägt sie als Richtlinie für Chromium ein, deshalb zeigt der Browser „Wird von deiner Organisation verwaltet“ an.

Unter „Dartboard“ gestaltest du dein eigenes Board mit Farben, Texten, Schriften und Logos oder übernimmst das Design aus
DartBridge. Es hängt im Hintergrund, auf Wunsch auch auf dem Schreibtisch und auf dem gezeichneten Board in Autodarts.
Auf Wunsch gleicht DartDeck deine Designs und Logos in beide Richtungen mit DartBridge ab.

## Touchscreen

DartDeck lässt sich ganz mit dem Finger bedienen. Unter „Einstellungen → Bildschirm und Touch“ gibt es eine
Bildschirmtastatur, Schieberegler mit Vorschau für die Größe von Bild, Schrift, Leiste und Fensterknöpfen und das Drehen
des Bildes, zum Beispiel für einen hochkant aufgehängten Bildschirm.

## Sprache

DartDeck spricht Deutsch und Englisch. Unter „Einstellungen → Sprache“ stellst du alles auf einmal um: DartDeck, Fedora,
DartBridge, Android und die Tastatur. Fedora zeigt die neue Sprache nach einem Neustart des Rechners.

Eine weitere Sprache braucht nur eine weitere Datei in [app/dartdeck/sprachen](app/dartdeck/sprachen), am einfachsten
eine übersetzte Kopie von `en.json`. `werkzeug/sprachen.py` meldet fehlende Texte. Damit DartDeck den Play Store in dieser
Sprache bedienen kann, gehören dessen Knöpfe außerdem in `LABELS` und `BLOCKED` in `wd_helper.py`.

## Updates

DartDeck aktualisiert sich selbst, wenn gerade niemand spielt oder beim Beenden. Abschalten lässt sich das unter
„Einstellungen → Updates und Hilfe“. Installiert werden nur Fassungen mit gültiger Unterschrift.
Dort geht es auch zurück zur vorherigen Version.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Verwendete Software anderer: [THIRD_PARTY.txt](app/THIRD_PARTY.txt).
DartBridge, Waydroid, Autodarts und die Dart-Apps haben eigene Lizenzen und werden von DartDeck nur geladen.
