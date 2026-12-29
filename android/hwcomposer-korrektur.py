"""Behebt drei Abstuerze in Waydroids Bildausgabe hwcomposer.waydroid.so (Image 20260717).

1. Bildebene ohne Puffer (get_wl_buffer): Absturz beim Start einer App, Android startet neu.
2. Bildebene mit schon freigegebenem Puffer: dessen Datei ist geschlossen oder gehoert
   schon einem anderen, kleineren Puffer; libwayland oder DartDeck bricht die Verbindung
   ab ("dup failed: Bad file descriptor") und Android startet ebenfalls neu.
3. configureRpcThreadpool(1) in hwc_binder_thread: Wettlauf beim Hochfahren
   ("Binder threadpool cannot be shrunk after starting"), manchmal bleibt das Bild weg.

1 und 3 sind im Quelltext von WayDroid-ATV (android_hardware_waydroid) inzwischen genauso behoben. Bei einem
neueren Image greift diese Datei nicht mehr; dann neu pruefen, ob 2 noch auftritt.

Aufruf: hwcomposer-korrektur.py ORIGINAL ZIEL   (Ende 3: unbekannte Version, nichts geschrieben)
"""
import hashlib
import struct
import sys

SHA = "9908498c71cbe8e52ec4bc4b532ebebcd6f55c0342590ecb63358c240757b931"
GET_WL_BUFFER, CAVE, CALLS = 0x39680, 0x37011, (0x3937D, 0x3A072)

data = bytearray(open(sys.argv[1], "rb").read())
if hashlib.sha256(data).hexdigest() != SHA:
    sys.exit(3)
# cmp qword [rsi+0x10], 0 ; jne get_wl_buffer ; xor eax, eax ; ret
stub = b"\x48\x83\x7e\x10\x00\x0f\x85" + struct.pack("<i", GET_WL_BUFFER - (CAVE + 11)) + b"\x31\xc0\xc3"
assert data[CAVE:CAVE + len(stub)] == b"\xcc" * len(stub)
data[CAVE:CAVE + len(stub)] = stub
for call in CALLS:
    assert data[call:call + 5] == b"\xe8" + struct.pack("<i", GET_WL_BUFFER - (call + 5))
    data[call + 1:call + 5] = struct.pack("<i", CAVE - (call + 5))
NOP5 = b"\x0f\x1f\x44\x00\x00"
SHRINK, PLT = 0x3D57D, 0x6E1D0
assert data[SHRINK:SHRINK + 5] == b"\xe8" + struct.pack("<i", PLT - (SHRINK + 5))
data[SHRINK:SHRINK + 5] = NOP5
# Vor dem Anlegen eines Puffers (call [rbx+0x118], rcx = handle): native_handle gueltig, mindestens eine Datei,
# und diese gross genug fuer Hoehe x Breite x 4 (lseek SEEK_END; Groesse nur bei RGBA, RGBX, BGRA)? Sonst leeres Ergebnis; die Ebene fehlt dann nur in diesem einen Bild.
CHECK = bytes.fromhex("83390c7554837904017c4e575652518b790c31f6ba02000000b8080000000f05595a5e5f4885c07830448b420c4183f801740c4183f80274064183f8057514448b02448b4a044d0fafc149c1e0024c39c07c06ffa31801000048c70700000000c3")
CREATE, SPACE, SEGMENT = 0x397FD, 0x6F2A0, 0x40 + 2 * 56      # dritter Programmkopf: ausfuehrbarer Teil
assert data[CREATE:CREATE + 6] == bytes.fromhex("ff9318010000") and not any(data[0x6F290:0x70000])
data[SPACE:SPACE + len(CHECK)] = CHECK
data[CREATE:CREATE + 6] = b"\xe8" + struct.pack("<i", SPACE - (CREATE + 5)) + b"\x90"
assert struct.unpack_from("<QQ", data, SEGMENT + 32) == (0x38290, 0x38290)
struct.pack_into("<QQ", data, SEGMENT + 32, 0x39000, 0x39000)
open(sys.argv[2], "wb").write(data)
