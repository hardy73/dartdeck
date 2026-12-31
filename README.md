# Dartroom Matrix – Online-Update

Dieser Branch enthält nur `latest.json`, die Versionsdatei für das Online-Update der Dartroom Matrix
(LED-Matrix-Anzeige, Waveshare ESP32-S3 mit HUB75-Panels). Die Matrix liest sie täglich; die Dateien selbst
liegen als Releases `matrix-v<Version>` in diesem Repo (nicht als „latest“ markiert, damit DartDeck-Updates
nicht betroffen sind).

Mit DartDeck selbst hat dieser Branch nichts zu tun. Erzeugt wird alles mit `tools/release_online.py`
der Matrix-Firmware.
