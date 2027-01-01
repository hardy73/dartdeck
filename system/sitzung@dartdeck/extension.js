// Nur in der DartDeck-Sitzung (system/sitzung/dartdeck.json): keine obere Leiste, keine Tasten, die Fenster verschwinden
// lassen oder Programme aus dem Dock starten. Alt+Tab und Alt+F4 bleiben, fuer die Einstellungen von Fedora.
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const ZAHLEN = [1, 2, 3, 4, 5, 6, 7, 8, 9];
// Eingebaute Kuerzel filtert GNOME nicht, sie bekommen eine leere Aktion
const EINGEBAUT = ['minimize', 'show-desktop', 'unmaximize', 'toggle-maximized', 'toggle-fullscreen', 'begin-move', 'begin-resize'];
const TASTEN = ['toggle-overview', 'toggle-application-view', 'toggle-message-tray', 'toggle-quick-settings',
    ...ZAHLEN.map(n => `switch-to-application-${n}`), ...ZAHLEN.map(n => `open-new-window-application-${n}`)];

export default class Sitzung extends Extension {
    enable() {
        const {layoutManager} = Main;
        layoutManager.untrackChrome(layoutManager.panelBox);
        layoutManager.trackChrome(layoutManager.panelBox, {affectsStruts: false, trackFullscreen: false});
        layoutManager.panelBox.hide();
        this._tasten(Shell.ActionMode.NONE);
        for (const name of EINGEBAUT)
            Meta.keybindings_set_custom_handler(name, () => {});
        // Nach dem Drehen setzt GNOME ein Vollbildfenster manchmal neben den Bildschirm
        this._schirm = layoutManager.connect('monitors-changed', () => {
            if (this._nach)
                GLib.source_remove(this._nach);
            this._nach = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 700, () => {
                this._nach = 0;
                this._gerade();
                return GLib.SOURCE_REMOVE;
            });
        });
        // Ohne Dock kaeme ein minimiertes Fenster nicht zurueck
        this._klein = global.window_manager.connect_after('minimize', (_wm, actor) => {
            const fenster = actor.meta_window;
            this._spaeter = GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                this._spaeter = 0;
                fenster.unminimize();
                // darts-hub verkleinert sich, sobald seine Programme laufen, und soll dann nicht vor DartDeck stehen
                const dartdeck = (fenster.get_wm_class() ?? '').toLowerCase().startsWith('darts-hub') &&
                    global.get_window_actors().map(a => a.meta_window).find(w => w.is_fullscreen());
                if (dartdeck)
                    fenster.lower();
                (dartdeck || fenster).activate(global.get_current_time());
                return GLib.SOURCE_REMOVE;
            });
        });
    }

    disable() {
        const {layoutManager} = Main;
        layoutManager.untrackChrome(layoutManager.panelBox);
        layoutManager.trackChrome(layoutManager.panelBox, {affectsStruts: true, trackFullscreen: true});
        layoutManager.panelBox.show();
        this._tasten(Shell.ActionMode.NORMAL);
        for (const name of EINGEBAUT)
            Meta.keybindings_set_custom_handler(name, null);
        global.window_manager.disconnect(this._klein);
        layoutManager.disconnect(this._schirm);
        if (this._nach)
            GLib.source_remove(this._nach);
        this._nach = 0;
        if (this._spaeter)
            GLib.source_remove(this._spaeter);
        this._spaeter = 0;
    }

    _gerade() {
        for (const actor of global.get_window_actors()) {
            const fenster = actor.meta_window;
            const schirm = Main.layoutManager.monitors[fenster.get_monitor()] ?? Main.layoutManager.primaryMonitor;
            const {x, y, width, height} = fenster.get_frame_rect();
            if (!fenster.is_fullscreen() || !schirm ||
                (x === schirm.x && y === schirm.y && width === schirm.width && height === schirm.height))
                continue;
            console.log(`DartDeck: Vollbild lag bei ${x},${y} ${width}x${height}, wird neu gesetzt`);
            fenster.unmake_fullscreen();
            fenster.make_fullscreen();
        }
    }

    _tasten(modus) {
        for (const name of TASTEN)
            Main.wm.allowKeybinding(name, modus);
    }
}
