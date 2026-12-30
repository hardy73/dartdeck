// Groesse der oberen Leiste. DartDeck schreibt sie in Prozent nach ~/.config/dartdeck/touch.json, jede Aenderung gilt sofort.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const ORDNER = GLib.build_filenamev([GLib.get_user_config_dir(), 'dartdeck']);
const NAME = 'touch.json';

function prozent() {
    try {
        const [, bytes] = GLib.file_get_contents(GLib.build_filenamev([ORDNER, NAME]));
        const wert = Number(JSON.parse(new TextDecoder().decode(bytes)).bar);
        return wert >= 100 && wert <= 200 ? wert : 100;
    } catch {
        return 100;
    }
}

// Dieselben Formeln wie in touch.py (Vorschau). em, damit die Leiste auch mit der Schriftgroesse waechst
function stil(p) {
    const d = p / 100 - 1, schrift = 1 + .36 * d, em = n => `${(n / schrift).toFixed(3)}em`;
    return `
#panel { height: ${em(2.2 * (1 + d))}; font-size: ${(11 * schrift).toFixed(2)}pt; }
#panel .panel-button { -natural-hpadding: ${Math.round(12 * (1 + d))}px; -minimum-hpadding: ${Math.round(6 * (1 + d))}px; }
#panel .panel-button .system-status-icon { icon-size: ${em(1.091 * (1 + .75 * d))}; }
#panel .clock-display { font-size: ${(11 * schrift).toFixed(2)}pt; }
`;
}

export default class ObereLeiste extends Extension {
    enable() {
        this._datei = Gio.File.new_for_path(GLib.build_filenamev([GLib.get_user_runtime_dir(), 'dartdeck-leiste.css']));
        GLib.mkdir_with_parents(ORDNER, 0o755);
        this._wache = Gio.File.new_for_path(ORDNER).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, null);
        this._wache.connect('changed', (_wache, datei, neu) => {
            if ([datei, neu].some(f => f?.get_basename() === NAME))
                this._anwenden();
        });
        this._anwenden();
    }

    disable() {
        this._wache.cancel();
        this._wache = null;
        this._weg();
        this._datei = null;
    }

    _weg() {
        if (this._an)
            St.ThemeContext.get_for_stage(global.stage).get_theme().unload_stylesheet(this._datei);
        this._an = false;
    }

    _anwenden() {
        const p = prozent();
        if (this._an && p === this._prozent)
            return;
        this._weg();
        this._prozent = p;
        if (p === 100)
            return;
        GLib.file_set_contents(this._datei.get_path(), stil(p));
        St.ThemeContext.get_for_stage(global.stage).get_theme().load_stylesheet(this._datei);
        this._an = true;
    }
}
