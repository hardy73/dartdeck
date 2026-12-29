// Nach der Anmeldung soll gleich DartDeck zu sehen sein. GNOME zeigt beim Hochfahren sonst zuerst die Uebersicht der
// Fenster. Solange der Start laeuft, geben wir deshalb an, dass es keine Uebersicht gibt. War GNOME schneller als diese
// Erweiterung, ist sie schon offen und wird am Ende des Starts geschlossen.
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

export default class OhneUebersicht extends Extension {
    enable() {
        const start = Main.layoutManager;
        if (!start._startingUp)
            return;
        this._vorher = Main.sessionMode.hasOverview;
        if (!Main.overview.visible)
            Main.sessionMode.hasOverview = false;
        this._fertig = start.connect('startup-complete', () => {
            this.disable();
            Main.overview.hide();
        });
    }

    disable() {
        if (!this._fertig)
            return;
        Main.layoutManager.disconnect(this._fertig);
        Main.sessionMode.hasOverview = this._vorher;
        this._fertig = 0;
    }
}
