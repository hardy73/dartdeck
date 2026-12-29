// GNOME oeffnet seine Bildschirmtastatur erst, wenn ein Programm sie anfordert (text-input-v3, Fassung 2). Chromium 159
// kennt nur Fassung 1 und fordert nie. Deshalb: Hat ein kurzer Fingertipp ein Textfeld getroffen, Tastatur oeffnen.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const TIPP_MS = 600;            // laenger gedrueckt ist kein Tipp mehr
const WEG = 20;                 // weiter bewegt ist Blaettern
const HOEHE = 30;               // Rand eines Textfelds ueber und unter der Schreibmarke
const WARTEN_MS = 150;          // so lange braucht ein Programm, um das Textfeld zu melden

export default class Tastatur extends Extension {
    enable() {
        this._finger = this._marke = null;
        Main.inputMethod.connectObject('cursor-location-changed', (_quelle, marke) => {
            this._marke = marke;
        }, this);
        this._stage = global.stage.connect('captured-event', (_stage, event) => {
            this._sehen(event);
            return Clutter.EVENT_PROPAGATE;
        });
    }

    disable() {
        global.stage.disconnect(this._stage);
        Main.inputMethod.disconnectObject(this);
        if (this._timer)
            GLib.source_remove(this._timer);
        this._stage = this._timer = this._finger = this._marke = null;
    }

    _sehen(event) {
        const art = event.type();
        if (art === Clutter.EventType.TOUCH_BEGIN) {
            const ziel = global.stage.get_event_actor(event);
            this._finger = Main.layoutManager.keyboardBox.contains(ziel) ? null
                : {zeit: event.get_time(), ort: event.get_coords()};
        } else if (art === Clutter.EventType.TOUCH_CANCEL) {
            this._finger = null;
        } else if (art === Clutter.EventType.TOUCH_END && this._finger) {
            const {zeit, ort} = this._finger, [x, y] = event.get_coords();
            this._finger = null;
            if (event.get_time() - zeit < TIPP_MS && Math.hypot(x - ort[0], y - ort[1]) < WEG)
                this._pruefen(y);
        }
    }

    // In DartDeck (Qt) bleibt ein Textfeld aktiv, auch wenn man danebentippt; dort zaehlt nur die Hoehe der Schreibmarke
    _daneben(y) {
        const m = this._marke;
        return global.display.focus_window?.wm_class === 'dartdeck' && m &&
            (y < m.origin.y - HOEHE || y > m.origin.y + m.size.height + HOEHE);
    }

    _pruefen(y) {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, WARTEN_MS, () => {
            this._timer = null;
            const feld = Main.inputMethod.currentFocus;
            // Eigene Textfelder von GNOME (ClutterTextInputFocus) gelten manchmal weiter, obwohl sie laengst zu sind
            if (feld && !this._daneben(y) && !`${feld}`.includes('ClutterTextInputFocus') && !Main.keyboard.visible)
                Main.keyboard.open(Main.layoutManager.focusIndex);
            return GLib.SOURCE_REMOVE;
        });
    }
}
