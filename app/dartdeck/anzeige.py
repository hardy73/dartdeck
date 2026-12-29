"""Bildschirme lesen, drehen und vergroessern ueber die Schnittstelle von GNOME (Mutter).

Laeuft als eigenes Programm mit dem Python von Fedora, weil nur das die GNOME-Bibliotheken (gi) hat:
    anzeige.py                          -> {"monitors": [...]}
    anzeige.py setzen < {"monitors"…}   -> stellt Drehung und Groesse ein
DartDeck ruft es ueber lesen() und setzen() auf. Nach jeder Aenderung fragt GNOME selbst "Einstellungen beibehalten?" und
nimmt sie ohne Antwort nach 20 Sekunden zurueck.
"""
import json
import subprocess
import sys
from .sprache import tr

ZIEL = ("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig")
DREHUNGEN = (0, 1, 2, 3)                       # Vierteldrehungen nach links, wie bei Wayland
STUFEN = ((tr("Normal"), 1.0), (tr("Groß"), 1.25), (tr("Sehr groß"), 1.6))


# ---------------------------------------------------------------- Teil mit gi (eigenes Programm)
def _bus(name, args, reply):
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    return bus.call_sync(*ZIEL, name, args, GLib.VariantType(reply) if reply else None, Gio.DBusCallFlags.NONE, 10000, None)


def _state():
    return _bus("GetCurrentState", None, "(ua((ssss)a(siiddada{sv})a{sv})a(iiduba(ssss)a{sv})a{sv})").unpack()


def _lesen():
    _, monitors, logical, props = _state()
    out = []
    for x, y, scale, turn, primary, members, _ in logical:
        for (connector, vendor, product, serial), modes, extra in monitors:
            if connector != members[0][0]:
                continue
            mode = next((m for m in modes if m[6].get("is-current")), None)
            if mode:
                out.append({"connector": connector, "id": [vendor, product, serial],
                            "name": str(extra.get("display-name") or product or connector), "x": x, "y": y,
                            "width": mode[1], "height": mode[2], "scale": scale, "turn": turn, "primary": primary,
                            "scales": list(mode[5]), "mirror": len(members) > 1})
    return {"monitors": out, "layout": int(props.get("layout-mode", 1))}


def _groesse(m, layout):
    w, h = (m["height"], m["width"]) if m["turn"] % 2 else (m["width"], m["height"])
    return (round(w / m["scale"]), round(h / m["scale"])) if layout == 1 else (w, h)


def _setzen(want):
    """Nur Drehung und Groesse kommen von aussen; Aufloesung und Reihenfolge bleiben, wie sie sind."""
    from gi.repository import GLib
    serial, monitors, logical, props = _state()
    layout, have = int(props.get("layout-mode", 1)), _lesen()["monitors"]
    wish = {m["connector"]: m for m in want["monitors"]}
    old = {m["connector"]: _groesse(m, layout) for m in have}
    new = {}
    for m in have:
        w = wish.get(m["connector"], m)
        if w["turn"] not in DREHUNGEN and w["turn"] != m["turn"] or min(abs(w["scale"] - s) for s in m["scales"]) > .01:
            raise ValueError(tr("Das kann der Bildschirm nicht."))
        new[m["connector"]] = {**m, "turn": w["turn"], "scale": min(m["scales"], key=lambda s, w=w: abs(s - w["scale"]))}
    config = []
    for x, y, _, _, primary, members, _ in logical:
        first = members[0][0]
        # Was rechts oder unterhalb steht, rueckt um den Zuwachs der Bildschirme davor
        dx = sum(_groesse(new[c], layout)[0] - old[c][0] for c in new
                 if c != first and next(m["x"] for m in have if m["connector"] == c) + old[c][0] <= x)
        dy = sum(_groesse(new[c], layout)[1] - old[c][1] for c in new
                 if c != first and next(m["y"] for m in have if m["connector"] == c) + old[c][1] <= y)
        parts = []
        for connector, *_ in members:
            modes = next(ms for (c, *_), ms, _ in monitors if c == connector)
            parts.append((connector, next(m[0] for m in modes if m[6].get("is-current")), {}))
        config.append((x + dx, y + dy, new[first]["scale"], new[first]["turn"], primary, parts))
    extra = {"layout-mode": GLib.Variant("u", layout)} if props.get("supports-changing-layout-mode") else {}
    _bus("ApplyMonitorsConfig", GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (serial, 2, config, extra)), None)       # 2 = merken
    return _lesen()


# ---------------------------------------------------------------- Teil fuer DartDeck
def _rufen(*args, data=None):
    from .core import AppError
    try:
        p = subprocess.run(["/usr/bin/python3", "-I", __file__, *args], input=json.dumps(data or {}), text=True,
                           capture_output=True, timeout=20, check=False)
        return json.loads(p.stdout)["monitors"]
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError) as e:
        raise AppError(tr("Der Bildschirm ließ sich nicht umstellen.")) from e


def lesen():
    """[{connector, id, name, scale, turn, scales, primary …}]"""
    return _rufen()


def setzen(monitors):
    return _rufen("setzen", data={"monitors": monitors})


def stufen(monitor):
    """[(Name, Skalierung)] mit den Groessen, die dieser Bildschirm wirklich kann, ohne doppelte.

    "Normal" haengt nur an der Aufloesung: Was GNOME empfiehlt, aendert sich mit der eingestellten Groesse."""
    short = min(monitor["width"], monitor["height"])
    normal = min((s for s in monitor["scales"] if short / s <= 1440), default=max(monitor["scales"]))
    out = []
    for name, factor in STUFEN:
        best = min(monitor["scales"], key=lambda s, f=factor: abs(s - normal * f))
        if all(abs(best - s) > .01 for _, s in out):
            out.append((name, best))
    return out


if __name__ == "__main__":
    try:
        answer = _setzen(json.load(sys.stdin)) if sys.argv[1:] == ["setzen"] else _lesen()
    except Exception as e:  # noqa: BLE001
        answer = {"error": f"{type(e).__name__}: {e}"}
    print(json.dumps(answer))
