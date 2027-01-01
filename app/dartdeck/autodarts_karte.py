"""Karte „Autodarts“ in den Einstellungen: ganz ausschalten, loeschen oder wieder einschalten."""
import threading

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import autodarts, core, erweiterungen, ui, waydroid
from .sprache import tr

KEEP, DELETE = 1, 2


class Karte(QWidget):
    step = Signal(str)
    ended = Signal(object, str)                # neuer Zustand an/aus oder None = unveraendert, Problem oder Hinweis

    def __init__(self, view):
        super().__init__()
        self.view, self.win, self.cfg, self.busy = view, view.win, view.cfg, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.row = ui.SwitchRow(tr("Autodarts benutzen"), tr("Automatische Wurferkennung mit Kameras. Ausgeschaltet verschwindet "
                                "Autodarts überall aus DartDeck."), self.switch)
        self.row.layout().setContentsMargins(0, 0, 0, 0)
        self.text = ui.label("", "muted", wrap=True)
        lay.addWidget(self.row)
        lay.addWidget(self.text)
        self.deleted = False
        self.step.connect(self.text.setText)
        self.ended.connect(self.on_ended)
        self.refresh()

    def refresh(self):
        if self.busy:
            return
        off, have = self.cfg.autodarts_off, autodarts.installed()
        self.row.set(not off)
        self.text.setText((tr("Autodarts ist deaktiviert. Beim Einschalten ist alles wieder da.") if have else
                           tr("Beim Einschalten wird Autodarts neu installiert.")) if off else "")
        self.text.setVisible(off)

    def switch(self, on):
        delete = False
        if self.win.busy():
            self.refresh()
            return ui.tell(self.win, "Autodarts", tr("Bitte beende zuerst das laufende Spiel."))
        if not on and autodarts.installed():
            answer = ui.Message(self.win, "Autodarts", tr("Autodarts ausschalten?"), tr(
                "„Nur deaktivieren“: Die Wurferkennung läuft nicht mehr. Anmeldung, Kameras und Kalibrierung bleiben für "
                "später erhalten.\n\n"
                "„Alles löschen“: Entfernt auch das Programm, seine Einstellungen samt Anmeldung und Kalibrierung und die "
                "Browser-Erweiterungen. Das lässt sich nicht rückgängig machen.\n\n"
                "Kommen deine Würfe von Autodarts, wähle danach in DartBridge eine andere Quelle."),
                [(tr("Abbrechen"), 0, ""), (tr("Nur deaktivieren"), KEEP, "primary"), (tr("Alles löschen"), DELETE, "danger")]).exec()
            if answer not in (KEEP, DELETE):
                return self.refresh()
            delete = answer == DELETE
        self.busy = True
        self.view.hold_focus()
        self.row.b.setEnabled(False)
        self.text.setText(tr("Autodarts wird eingeschaltet …") if on else tr("Autodarts wird ausgeschaltet …"))
        self.text.show()
        threading.Thread(target=self._run, args=(on, delete), daemon=True).start()

    def _run(self, on, delete):
        helper, now, note = waydroid.Helper("sys_helper.py"), None, ""
        try:
            if on:
                new = not autodarts.installed()
                autodarts.switch_on(self._say)
                now = True
                if new and self.cfg.autodarts_ext:
                    helper.ask("extensions", dict.fromkeys(self.cfg.autodarts_ext, True))
            else:
                if delete:                     # zuerst: Lehnt der Benutzer die Freigabe ab, ist noch nichts geloescht
                    have = [k for k, active in erweiterungen.active().items() if active]
                    if have:
                        helper.ask("extensions", dict.fromkeys(have, False))
                    self.cfg.autodarts_ext = have
                autodarts.switch_off()
                now = False
                if delete:
                    autodarts.delete()
        except (core.AppError, OSError) as e:
            note = str(e)
        helper.close()
        if delete and now is False:
            self.deleted = True
        try:
            self.ended.emit(now, note)
        except RuntimeError:                   # Fenster inzwischen geschlossen
            pass

    def _say(self, text):
        try:
            self.step.emit(text)
        except RuntimeError:
            pass

    def on_ended(self, now, note):
        self.busy = False
        if self.deleted:
            self.deleted = False
            fresh = core.Config()
            for key in ("autodarts_board", "ring", "ring_size", "ring_blink", "board_cams"):
                setattr(self.cfg, key, getattr(fresh, key))
        if now is not None:
            self.win.set_autodarts(now)
        self.refresh()
        self.view.release_focus()
        if note:
            ui.tell(self.win, "Autodarts", note, True)
