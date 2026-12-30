"""Messwerte dieses Rechners fuer die Systemuebersicht, alles ohne Root aus /proc und /sys. Ohne Qt."""
import os
import re
import subprocess
import time
from pathlib import Path

ANDROID = Path("/sys/fs/cgroup/lxc.payload.waydroid/memory.stat")
CPU_SENSORS = ("k10temp", "zenpower", "coretemp", "cpu_thermal")
NET, CARDS, HWMON = Path("/sys/class/net"), Path("/sys/class/drm"), Path("/sys/class/hwmon")
TICKS, PAGE = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE")


def read(path):
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return ""


def number(path):
    try:
        return int(read(path))
    except ValueError:
        return None


def meminfo():
    """Bytes"""
    return {k: int(v.split()[0]) * 1024 for k, _, v in (x.partition(":") for x in read("/proc/meminfo").splitlines())}


def disks():
    """[(Ordner, belegt, gesamt)] der eingebauten Laufwerke; mehrere Ordner auf demselben Laufwerk zaehlen einmal."""
    found = {}
    for line in read("/proc/mounts").splitlines():
        device, folder, kind = line.split()[:3]
        if device.startswith("/dev/") and folder in ("/", "/home") and device not in found:
            s = os.statvfs(folder)
            if s.f_blocks:
                found[device] = (folder, (s.f_blocks - s.f_bfree) * s.f_frsize, (s.f_blocks - s.f_bfree + s.f_bavail) * s.f_frsize)
    return list(found.values())


class Reader:
    """sample() liefert die Werte seit dem vorigen Aufruf; beim ersten Mal fehlen darum die Raten (None)."""

    def __init__(self):
        self.cpu = self.net = self.then = None
        self.procs, self.names, self.procs_then = {}, {}, None
        self.sensor = next((f for f in HWMON.glob("*") if read(f / "name") in CPU_SENSORS), None)
        self.cards = [c / "device" for c in CARDS.glob("card*") if (c / "device/gpu_busy_percent").exists()]

    def sample(self):
        now = time.monotonic()
        mem = meminfo()
        out = {"cpu": self._cpu(), "mem": mem["MemTotal"] - mem["MemAvailable"], "mem_total": mem["MemTotal"],
               "swap": mem["SwapTotal"] - mem["SwapFree"], "swap_total": mem["SwapTotal"], "mhz": self._mhz(),
               "temp": self._temp(self.sensor), "gpu": None, "gpu_temp": None, "down": None, "up": None}
        for card in self.cards:
            out["gpu"] = max(out["gpu"] or 0, number(card / "gpu_busy_percent") or 0)
            out["gpu_temp"] = self._temp(next(card.glob("hwmon/hwmon*"), None))
        # nur echte Anschluesse: Was Android sendet, laeuft sonst doppelt durch
        net = [sum(number(n / "statistics" / f) or 0 for n in NET.glob("*") if (n / "device").exists())
               for f in ("rx_bytes", "tx_bytes")]
        if self.net and now > self.then:
            out["down"], out["up"] = (max(0, a - b) / (now - self.then) for a, b in zip(net, self.net))
        self.net, self.then = net, now
        return out

    def _cpu(self):
        v = [int(x) for x in read("/proc/stat").split("\n", 1)[0].split()[1:9]]
        idle, total = v[3] + v[4], sum(v)
        before, self.cpu = self.cpu, (idle, total)
        if not before or total <= before[1]:
            return None
        return min(100, max(0, 100 - 100 * (idle - before[0]) / (total - before[1])))

    @staticmethod
    def _mhz():
        values = [v for f in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/cpufreq/scaling_cur_freq") if (v := number(f))]
        return max(values) // 1000 if values else None

    @staticmethod
    def _temp(folder):
        value = number(folder / "temp1_input") if folder else None
        return value / 1000 if value and value > 0 else None

    # ------------------------------------------------------------ Programme
    def _name(self, pid, comm):
        """Programme, wie man sie kennt: Android laeuft auf demselben Kernel und zeigt sonst hundert eigene Namen."""
        if "waydroid" in read(f"/proc/{pid}/cgroup"):
            return "Android"
        command = read(f"/proc/{pid}/cmdline").replace("\0", " ")
        for sign, name in (("dartdeck.main", "DartDeck"), ("dartdeck/autodarts-browser", "Autodarts (Browser)"),
                           ("QtWebEngineProcess", "DartDeck"), ("dartbridge", "DartBridge"), ("autodarts", "Autodarts"),
                           ("chromium", "Chromium"), ("firefox", "Firefox"), ("gnome-shell", "GNOME")):
            if sign in command:
                return name
        return comm

    def programs(self, count=6):
        """[(Name, CPU in Prozent des ganzen Rechners oder None, Bytes)], die groessten Verbraucher zuerst"""
        now, seen, sums = time.monotonic(), {}, {}
        cores = os.cpu_count() or 1
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                stat, pages = Path(f"/proc/{pid}/stat").read_text(), Path(f"/proc/{pid}/statm").read_text().split()
            except OSError:
                continue
            comm, rest = stat[stat.index("(") + 1:stat.rindex(")")], stat[stat.rindex(")") + 2:].split()
            if int(pages[1]) == 0:         # gehoert zum Kernel
                continue
            key, used = (pid, rest[19]), int(rest[11]) + int(rest[12])
            seen[key] = used
            if key not in self.names:
                self.names[key] = self._name(pid, comm)
            entry = sums.setdefault(self.names[key], [0, 0])
            entry[0] += max(0, used - self.procs.get(key, used))
            entry[1] += (int(pages[1]) - int(pages[2])) * PAGE      # ohne gemeinsam genutzten Speicher
        # Androids Apps teilen sich viel Speicher, einzeln zusammengezaehlt kaeme er mehrfach vor
        if "Android" in sums and (m := re.search(r"^anon (\d+)$", read(ANDROID), re.M)):
            sums["Android"][1] = int(m[1])
        span = now - self.procs_then if self.procs_then else None
        self.procs, self.procs_then = seen, now
        self.names = {k: v for k, v in self.names.items() if k in seen}
        rows = [(n, 100 * t / TICKS / span / cores if span else None, b) for n, (t, b) in sums.items()]
        return sorted(rows, key=lambda r: (-round(r[1] or 0), -r[2]))[:count]


# ---------------------------------------------------------------- Was sich nicht aendert
def cpu_name():
    m = re.search(r"^model name\s*:\s*(.+)$", read("/proc/cpuinfo"), re.M)
    return re.sub(r"\((R|TM)\)| CPU| w/ .*| with .*| @ .*| \S+-Core Processor", "", m[1]).strip() if m else ""


def gpu_name():
    try:
        out = subprocess.run(["lspci", "-mm"], capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    for line in out.splitlines():
        part = re.findall(r'"([^"]*)"', line)
        if len(part) > 2 and re.search("VGA|3D|Display", part[0]):
            maker = next((n for n in ("AMD", "Intel", "NVIDIA") if n.lower() in part[1].lower()), part[1])
            inner = re.search(r"\[([^]]+)]", part[2])
            return f"{maker} {(inner[1] if inner else part[2]).split(' / ')[0]}"
    return ""


def machine():
    """Bei Lenovo steht der Name, den man kennt, in product_version."""
    dmi = Path("/sys/class/dmi/id")
    maker = read(dmi / "sys_vendor")
    name = read(dmi / ("product_version" if maker == "LENOVO" else "product_name"))
    return " ".join(x for x in ("Lenovo" if maker == "LENOVO" else maker, name) if x)


def fedora():
    m = re.search(r'^PRETTY_NAME="?([^"\n]+)', read("/etc/os-release"), re.M)
    return m[1] if m else ""


def uptime():
    """Sekunden"""
    return float(read("/proc/uptime").split()[0])


def address():
    try:
        out = subprocess.run(["ip", "-4", "-o", "route", "get", "192.0.2.1"], capture_output=True, text=True, timeout=5,
                             check=False).stdout       # Testadresse: fragt nur die eigene Tabelle, sendet nichts
    except (OSError, subprocess.TimeoutExpired):
        return ""
    m = re.search(r"\bsrc (\S+)", out)
    return m[1] if m else ""
