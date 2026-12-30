#!/usr/bin/python3 -I
"""Medienlautstaerke von Android, ohne Root: spricht wie der Befehl waydroid ueber /dev/binder mit Androids Tondienst.

DartDeck startet das mit dem Python von Fedora (dort liegt gbinder) und schreibt je Zeile eine Lautstaerke in Prozent
(leer = nur nachsehen). Antwort je Zeile: die Lautstaerke jetzt. Ohne Android oder mit unbekanntem Android endet das Programm mit Fehler.
"""
import configparser
import os
import struct
import sys
import zipfile

FRAMEWORK = "/var/lib/waydroid/rootfs/system/framework/framework.jar"
SERVICE = "android.media.IAudioService"
MUSIC = 3                                # AudioManager.STREAM_MUSIC
# Android haelt die Benutzernummern von Linux fuer seine eigenen und verlangt den passenden Paketnamen: 1000 = System
PACKAGE = {1000: "android", 1001: "com.android.phone"}
NAMES = ("getStreamVolume", "getStreamMaxVolume", "getStreamMinVolume", "setStreamVolume")


def uleb(d, at):
    value = shift = 0
    while True:
        byte = d[at]
        at += 1
        value |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            return value, at


def constants(d, wanted):
    """Die Zahlen TRANSACTION_* einer Klasse aus einer dex-Datei; sie aendern sich mit jeder Android-Version."""
    strings, _, types, _, _, _, fields, _, _, _, classes = struct.unpack_from("<11I", d, 0x3c)
    count, = struct.unpack_from("<I", d, 0x60)

    def text(i):
        _, at = uleb(d, struct.unpack_from("<I", d, strings + 4 * i)[0])
        return d[at:d.index(b"\0", at)].decode(errors="replace")

    for i in range(count):
        kind, *_, data, values = struct.unpack_from("<8I", d, classes + 32 * i)
        if not data or not values or text(struct.unpack_from("<I", d, types + 4 * kind)[0]) != wanted:
            continue
        total, at = uleb(d, data)
        for _ in range(3):
            _, at = uleb(d, at)
        names, field = [], 0
        for _ in range(total):
            step, at = uleb(d, at)
            _, at = uleb(d, at)
            field += step
            names.append(text(struct.unpack_from("<I", d, fields + 8 * field + 4)[0]))
        found = {}
        size, at = uleb(d, values)
        for name in names[:size]:
            head, at = d[at], at + 1
            tag, length = head & 31, (head >> 5) + 1
            if tag in (0x1e, 0x1f):              # null, bool: ohne weitere Bytes
                continue
            if tag > 0x1b or tag == 0x1c:
                break
            if tag == 0x04:
                found[name] = int.from_bytes(d[at:at + length], "little", signed=True)
            at += length
        return found
    return {}


def codes():
    with zipfile.ZipFile(FRAMEWORK) as z:
        for name in z.namelist():
            if name.endswith(".dex"):
                d = z.read(name)
                if b"TRANSACTION_setStreamVolume\0" in d:
                    found = constants(d, "Landroid/media/IAudioService$Stub;")
                    if all("TRANSACTION_" + n in found for n in NAMES):
                        return {n: found["TRANSACTION_" + n] for n in NAMES}
    raise RuntimeError("Dieses Android kennt DartDeck nicht.")


class Audio:
    def __init__(self):
        import gbinder
        cfg = configparser.ConfigParser()
        cfg.read("/var/lib/waydroid/waydroid.cfg")
        w = cfg["waydroid"]
        self.manager = gbinder.ServiceManager("/dev/" + w.get("binder", "binder"),
                                              w.get("service_manager_protocol", "aidl3"), w.get("binder_protocol", "aidl3"))
        remote, status = self.manager.get_service_sync("audio")
        if not remote:
            raise RuntimeError(f"kein Tondienst ({status})")
        self.client = gbinder.Client(remote, SERVICE)
        self.codes = codes()
        self.low, self.high = self.call("getStreamMinVolume", MUSIC), self.call("getStreamMaxVolume", MUSIC)
        if not 0 <= self.low < self.high <= 1000:
            raise RuntimeError("unerwartete Antwort")

    def call(self, name, *args):
        request = self.client.new_request()
        for a in args:
            request.append_string16(a) if isinstance(a, str) else request.append_int32(a)
        reply, status = self.client.transact_sync_reply(self.codes[name], request)
        if status or reply is None:
            raise RuntimeError(f"{name}: {status}")
        reader = reply.init_reader()
        _, exception = reader.read_int32()
        if exception:
            raise RuntimeError(f"{name}: abgelehnt ({exception})")
        return reader.read_int32()[1] if name.startswith("get") else None

    def percent(self):
        return round((self.call("getStreamVolume", MUSIC) - self.low) * 100 / (self.high - self.low))

    def set(self, percent):
        level = self.low + round(min(100, max(0, percent)) * (self.high - self.low) / 100)
        self.call("setStreamVolume", MUSIC, level, 0, PACKAGE.get(os.getuid(), "android"))    # 0 = ohne Androids Anzeige
        if self.call("getStreamVolume", MUSIC) != level:
            raise RuntimeError("Android nimmt die Lautstaerke von diesem Benutzer nicht an.")


def main():
    audio = Audio()
    print(audio.percent(), flush=True)
    for line in sys.stdin:
        if line.strip():                 # leer = nur nachsehen
            audio.set(int(line))
        print(audio.percent(), flush=True)


if __name__ == "__main__":
    main()
