#!/usr/bin/python3 -I
"""GranEye (Kamerasystem von Gran Darts) per USB an Android geben.

Android sieht nur, was in FOLDER liegt, und dort liegen nur die Geraete von GranEye. Der Ordner ist in Android nur lesbar:
Sonst legte Android beim Start selbst Zugaenge zu ALLEN USB-Geraeten an, auch zu USB-Sticks und Kameras.
Als Programm (root) gleicht diese Datei den Ordner ab: beim Hochfahren und wenn GranEye an- oder abgesteckt wird, siehe
RULE und UNIT_TEXT. Nur Standardbibliothek, kein Qt.
"""
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path
from xml.sax.saxutils import quoteattr

APP = "jp.luxza.GranDarts"                     # die einzige App dafuer
SYS = Path("/sys/bus/usb/devices")
FOLDER = Path("/run/dartdeck-usb")
NODES = Path("/var/lib/waydroid/lxc/waydroid/config_nodes")
FEATURE = Path("/var/lib/waydroid/overlay/vendor/etc/permissions/android.hardware.usb.host.xml")
FEATURE_TEXT = '<permissions><feature name="android.hardware.usb.host"/></permissions>\n'
MOUNT = f"lxc.mount.entry = {FOLDER} dev/bus/usb none bind,ro,create=dir,optional 0 0"
UNIT = Path("/etc/systemd/system/dartdeck-graneye.service")
RULES = Path("/etc/udev/rules.d/70-dartdeck-graneye.rules")
MARK = "<!-- von DartDeck -->"
GROUP = 1018                                   # "usb" in Android
LABEL, FOLDER_LABEL = b"system_u:object_r:usb_device_t:s0", b"system_u:object_r:device_t:s0"
CAMERA, CONTROL = "0525:a4a7", "1a86:7523"     # die Kennungen gibt es auch bei anderen Geraeten, siehe find()

UNIT_TEXT = """# Von DartDeck: Apps verwalten -> GranDarts -> GranEye
[Unit]
Description=DartDeck: GranEye fuer Android freigeben
Before=waydroid-container.service
StartLimitIntervalSec=0

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I /opt/dartdeck/app/dartdeck/graneye.py
TimeoutStartSec=30

[Install]
WantedBy=multi-user.target
"""
RULE = """# Von DartDeck: Apps verwalten -> GranDarts -> GranEye
SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ENV{PRODUCT}=="525/a4a7/*", RUN+="/usr/bin/systemctl --no-block restart dartdeck-graneye.service"
SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ENV{PRODUCT}=="1a86/7523/*", RUN+="/usr/bin/systemctl --no-block restart dartdeck-graneye.service"
"""


def _read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def parts():
    """[(Ordner in SYS, Kennung)] aller Teile von GranEye. Es ist ein Verteiler mit Kameramodulen und Steuerung.
    Als Kamera zaehlt nur ein Modul, das sich mit dem System der Kameras (isvp) meldet, als Steuerung nur eine am selben
    Verteiler: Beide Kennungen tragen auch ganz andere Geraete."""
    ids = {d: f"{_read(d / 'idVendor')}:{_read(d / 'idProduct')}" for d in SYS.glob("*-*") if ":" not in d.name}
    hubs = {d.name.rpartition(".")[0] for d, i in ids.items() if i == CAMERA and "isvp" in _read(d / "manufacturer")} - {""}
    return [(d, i) for d, i in ids.items() if d.name.rpartition(".")[0] in hubs and i in (CAMERA, CONTROL)]


def find():
    """{(Bus, Nummer): (major, minor)} aller Teile von GranEye."""
    out = {}
    for d, _ in parts():
        bus, number, dev = _read(d / "busnum"), _read(d / "devnum"), _read(d / "dev")
        if bus.isdigit() and number.isdigit() and re.fullmatch(r"\d+:\d+", dev):
            out[f"{int(bus):03}", f"{int(number):03}"] = tuple(map(int, dev.split(":")))
    return out


# ---------------------------------------------------------------- Rechte in Android, als Benutzer
def _devices():
    """Die Teile so, wie Android sie sich merkt (DeviceFilter): Nur wenn alles uebereinstimmt, gilt die Erlaubnis."""
    out = set()
    for d, ident in parts():
        vendor, product = (int(x, 16) for x in ident.split(":"))
        try:
            numbers = [int(_read(d / x), 16) for x in ("bDeviceClass", "bDeviceSubClass", "bDeviceProtocol")]
        except ValueError:                     # gerade abgesteckt
            continue
        row = [f'{k}="{v}"' for k, v in zip(("vendor-id", "product-id", "class", "subclass", "protocol"),
                                            (vendor, product, *numbers))]
        row += [f"{k}={quoteattr(v)}" for k, v in (("manufacturer-name", _read(d / "manufacturer")),
                                                  ("product-name", _read(d / "product")),
                                                  ("serial-number", _read(d / "serial"))) if v]
        out.add(f"<usb-device {' '.join(row)} />")
    return sorted(out)


def allow(data):
    """Vor dem Start von Android: GranDarts darf GranEye dauerhaft benutzen, sonst fragt Android nach jedem Start neu.
    Das Haekchen in Androids Frage hilft nicht, es gilt nur beim Anstecken. data = Datenordner von Android."""
    file = data / "system/users/0/usb_permissions.xml"
    try:
        old = file.read_bytes() if file.exists() else b""
        if old and MARK.encode() not in old:   # von Android selbst geschrieben
            return
        m = re.search(rf"(?m)^{re.escape(APP)} (\d+) ", (data / "system/packages.list").read_text())
        if not (enabled() and m):
            if old:
                file.unlink()
            return
        devices = _devices() or re.findall(r"<usb-device .*? />", old.decode())      # abgesteckt: die vom letzten Mal
        rows = [f'<permission uid="{m[1]}" granted="true">{x}</permission>\n' for x in devices]
        if rows:
            new = file.with_name(file.name + ".dartdeck-neu")
            new.touch(0o600)
            new.write_text(f"<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n{MARK}\n<permissions>\n"
                           + "".join(rows) + "</permissions>\n")
            new.replace(file)
    except (OSError, ValueError):              # der Ordner gehoert einem anderen Benutzer: dann fragt Android wie bisher
        pass


def enabled():
    return UNIT.exists()


def _label(text):
    """SELinux-Kennung fuer alles, was dieser Prozess als Naechstes anlegt; b"" = wieder normal."""
    try:
        with open("/proc/self/attr/fscreate", "wb") as f:
            f.write(text)
    except OSError:
        pass


def sync():
    """Nur Unterschiede aendern: Was gerade benutzt wird, darf nicht kurz verschwinden."""
    FOLDER.mkdir(mode=0o755, exist_ok=True)
    if not os.path.ismount(FOLDER):            # /run selbst erlaubt keine Geraete
        subprocess.run(["/usr/bin/mount", "-t", "tmpfs", "-o", "mode=755,size=64k,nosuid,noexec", "dartdeck-usb",
                        str(FOLDER)], check=True, stdin=subprocess.DEVNULL)
    try:
        os.setxattr(FOLDER, "security.selinux", FOLDER_LABEL)
    except OSError:                            # ohne SELinux
        pass
    want = find()
    for node in FOLDER.glob("*/*"):
        info = node.lstat()
        if not stat.S_ISCHR(info.st_mode) or want.get((node.parent.name, node.name)) != (
                os.major(info.st_rdev), os.minor(info.st_rdev)):
            node.unlink()
    for (bus, number), dev in want.items():
        _label(FOLDER_LABEL)
        (FOLDER / bus).mkdir(mode=0o755, exist_ok=True)
        _label(b"")
        if not (FOLDER / bus / number).exists():
            # gleich mit allen Rechten anlegen: Android oeffnet das Geraet, sobald es erscheint
            _label(LABEL)
            os.setegid(GROUP)
            old = os.umask(0o007)
            try:
                os.mknod(FOLDER / bus / number, stat.S_IFCHR | 0o660, os.makedev(*dev))
            finally:
                os.umask(old)
                os.setegid(0)
                _label(b"")
    return len(want)


def _lines(path):
    return [x for x in path.read_text().splitlines() if f" = {FOLDER} " not in x]


def container(on):
    """Ordner und USB-Funktion in Android eintragen oder austragen; gilt ab dem naechsten Start von Android."""
    if on and FEATURE.parent.is_dir() and _read(FEATURE) != FEATURE_TEXT.strip():
        FEATURE.write_text(FEATURE_TEXT)
        FEATURE.chmod(0o644)
        subprocess.run(["/usr/sbin/restorecon", str(FEATURE)], check=False, stdin=subprocess.DEVNULL)
    elif not on:
        FEATURE.unlink(missing_ok=True)
    if NODES.exists():                         # Waydroid schreibt die Datei bei eigenen Updates neu
        new = "\n".join(_lines(NODES) + ([MOUNT] if on else [])) + "\n"
        if new != NODES.read_text():
            tmp = NODES.with_name("config_nodes.dartdeck-neu")
            tmp.write_text(new)
            tmp.chmod(NODES.stat().st_mode & 0o777)
            tmp.replace(NODES)
            subprocess.run(["/usr/sbin/restorecon", str(NODES)], check=False, stdin=subprocess.DEVNULL)


def main():
    if not enabled():
        return
    time.sleep(.3)                             # GranEye meldet sich in mehreren Teilen kurz nacheinander
    container(True)
    print("GranEye: Geräte freigegeben:", sync())


if __name__ == "__main__":
    os.umask(0o022)
    sys.exit(main())
