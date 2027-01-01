// GNOME oeffnet seine Bildschirmtastatur erst, wenn ein Programm sie anfordert (text-input-v3, Fassung 2). Chromium 159
// kennt nur Fassung 1 und fordert nie. Deshalb: Hat ein kurzer Fingertipp ein Textfeld getroffen, Tastatur oeffnen.
// Programme ueber X11 (darts-hub) melden ihre Textfelder nur an IBus.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {getIBusManager} from 'resource:///org/gnome/shell/misc/ibusManager.js';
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
        // Textfelder in Webseiten wuenschen Kleinbuchstaben. GNOME springt dann nach jedem Zeichen von den Ziffern zurueck
        // auf die Buchstaben, sogar noch in anderen Programmen.
        Main.inputMethod.connectObject('notify::content-hints', () => this._ohneKlein(), this);
        this._ohneKlein();
        this._x11 = {feld: false, y: null};
        this._ibus = getIBusManager();
        this._ibus.connectObject(
            'focus-in', () => (this._x11.feld = true),
            'focus-out', () => (this._x11 = {feld: false, y: null}),
            'set-cursor-location', (_quelle, {y, height}) => (this._x11.y = y + height / 2), this);
        this._stage = global.stage.connect('captured-event', (_stage, event) => {
            this._sehen(event);
            return Clutter.EVENT_PROPAGATE;
        });
    }

    disable() {
        global.stage.disconnect(this._stage);
        Main.inputMethod.disconnectObject(this);
        this._ibus.disconnectObject(this);
        if (this._timer)
            GLib.source_remove(this._timer);
        this._stage = this._timer = this._finger = this._marke = this._ibus = this._x11 = null;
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

    _ohneKlein() {
        const wunsch = Main.inputMethod.content_hints, klein = Clutter.InputContentHintFlags.LOWERCASE;
        if (wunsch & klein)
            Main.inputMethod.content_hints = wunsch & ~klein;
    }

    _feldInX11(y) {
        return this._x11.feld && (this._x11.y === null || Math.abs(y - this._x11.y) < HOEHE);
    }

    // Mit Wortvorschlaegen waehlt dort eine Ziffer den Vorschlag dieser Nummer, eine IP-Adresse kaeme nie an. GNOME
    // schaltet sie beim Oeffnen ein, ausser es haelt sie schon fuer eingeschaltet. Beim Schliessen raeumt es das selbst auf.
    _ohneVorschlaege() {
        const tasten = Main.keyboard.keyboardActor?._keyboardController;
        if (tasten)
            tasten._oskCompletionEnabled = true;
    }

    _pruefen(y) {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, WARTEN_MS, () => {
            this._timer = null;
            if (global.display.focus_window?.get_client_type() === Meta.WindowClientType.X11) {
                if (this._feldInX11(y) && !Main.keyboard.visible) {
                    this._ohneVorschlaege();
                    Main.keyboard.open(Main.layoutManager.focusIndex);
                }
                return GLib.SOURCE_REMOVE;
            }
            const feld = Main.inputMethod.currentFocus;
            // Eigene Textfelder von GNOME (ClutterTextInputFocus) gelten manchmal weiter, obwohl sie laengst zu sind
            if (feld && !this._daneben(y) && !`${feld}`.includes('ClutterTextInputFocus') && !Main.keyboard.visible)
                Main.keyboard.open(Main.layoutManager.focusIndex);
            return GLib.SOURCE_REMOVE;
        });
    }
}
