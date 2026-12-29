# DartDeck

Macht aus einem Rechner mit Fedora Workstation einen Dartrechner: DartDeck richtet Android (Waydroid), DartBridge und auf
Wunsch Autodarts ein und startet alles aus einer Oberfläche.

## Installieren

Nötig sind Fedora Workstation 45 oder neuer, ein Prozessor von Intel oder AMD (64 Bit) und 12 GB freier Speicherplatz.
Im Terminal:

```
curl -fsSL https://raw.githubusercontent.com/hardy73/dartdeck/main/install.sh | bash
```

Danach öffnet sich DartDeck, ein Assistent führt durch den Rest.

## Touchscreen

DartDeck lässt sich ganz mit dem Finger bedienen. Unter „Einstellungen → Bildschirm und Touch“ gibt es eine
Bildschirmtastatur, drei Größen für die Darstellung und das Drehen des Bildes, zum Beispiel für einen hochkant
aufgehängten Bildschirm.

## Updates

DartDeck aktualisiert sich selbst, wenn gerade niemand spielt oder beim Beenden. Abschalten lässt sich das unter
„Einstellungen → Updates“. Installiert werden nur Fassungen mit gültiger Unterschrift.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Verwendete Software anderer: [THIRD_PARTY.txt](app/THIRD_PARTY.txt).
DartBridge, Waydroid, Autodarts und die Dart-Apps haben eigene Lizenzen und werden von DartDeck nur geladen.
