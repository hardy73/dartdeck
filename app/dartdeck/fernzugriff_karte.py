"""Teil "Fernzugriff" der erweiterten Einstellungen, siehe fernzugriff.py."""
import threading

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from . import core, fernzugriff, ui, waydroid
from .sprache import tr


class Password(QDialog):
    """Fragt einmal nach dem Fedora-Passwort."""

    def __init__(self, parent, wrong):
        super().__init__(parent)
        self.setWindowTitle(tr("Bildschirmfreigabe"))
        self.setFixedWidth(min(560, ui.room(self)[0]))
        box = QVBoxLayout(self)
        box.setContentsMargins(32, 28, 32, 24)
        box.setSpacing(16)
        box.addWidget(ui.label(tr("Dein Fedora-Passwort"), "heading", wrap=True))
        text = tr("Damit öffnet DartDeck einmal den Schlüsselbund, in dem Fedora das Passwort der Freigabe aufhebt. Danach "
                  "öffnet er sich nach jedem Einschalten von selbst. DartDeck speichert dein Fedora-Passwort nicht.")
        box.addWidget(ui.label(text, "muted", wrap=True))
        if wrong:
            box.addWidget(ui.label("⚠  " + tr("Das Passwort stimmt nicht."), wrap=True))
        self.edit = QLineEdit(echoMode=QLineEdit.Password)
        self.edit.setAccessibleName(tr("Dein Fedora-Passwort"))
        self.edit.setMinimumHeight(54)
        box.addWidget(self.edit)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(ui.button(tr("Abbrechen"), self.reject))
        ok = ui.button(tr("Weiter"), self.accept, "primary")
        ok.setDefault(True)
        row.addWidget(ok)
        box.addLayout(row)
        self.edit.setFocus()


class OwnPassword(QDialog):
    """Eigenes Passwort fuer die Freigabe. Sichtbar beim Tippen: Die Zugangsdaten zeigt DartDeck ohnehin an."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(tr("Bildschirmfreigabe"))
        self.setFixedWidth(min(560, ui.room(self)[0]))
        box = QVBoxLayout(self)
        box.setContentsMargins(32, 28, 32, 24)
        box.setSpacing(16)
        box.addWidget(ui.label(tr("Eigenes Passwort"), "heading", wrap=True))
        text = tr("Mindestens {count} Zeichen. Nimm keines, das du schon woanders benutzt: DartDeck zeigt es unter "
                  "„Zugangsdaten anzeigen“ an.", count=fernzugriff.SHORTEST)
        box.addWidget(ui.label(text, "muted", wrap=True))
        self.edit = QLineEdit(maxLength=64)
        self.edit.setInputMethodHints(Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData)
        self.edit.setAccessibleName(tr("Eigenes Passwort"))
        self.edit.setMinimumHeight(54)
        box.addWidget(self.edit)
        self.note = ui.label(" ", wrap=True)       # Platz bleibt frei, sonst springt das Fenster
        box.addWidget(self.note)
        self.edit.textEdited.connect(lambda: self.note.setText(" "))
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(ui.button(tr("Abbrechen"), self.reject))
        ok = ui.button(tr("Speichern"), self.save, "primary")
        ok.setDefault(True)
        row.addWidget(ok)
        box.addLayout(row)
        self.edit.setFocus()

    def save(self):
        problem = fernzugriff.problem(self.edit.text())
        if not problem:
            return self.accept()
        self.note.setText("⚠  " + problem)
        self.edit.setFocus()


class Fernzugriff(QWidget):
    was_read = Signal(object)              # fernzugriff.read()
    step = Signal(str)                     # Zwischenstand
    done = Signal(object, str)             # Ergebnis der Aufgabe, Fehlertext
    login_read = Signal(object, str)       # (Benutzer, Passwort), Adresse

    def __init__(self, view):
        super().__init__()
        self.view, self.helper, self.busy, self.state = view, waydroid.Helper("sys_helper.py"), False, {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.rows = {}
        for key, title, text in (
                ("share", tr("Bildschirmfreigabe"), tr("Andere Geräte im Heimnetz sehen diesen Bildschirm, mit einem "
                 "Programm für Remotedesktop (RDP).")),
                ("control", tr("Fernsteuerung"), tr("Wer den Bildschirm sieht, darf auch Maus, Tastatur und Touch bedienen.")),
                ("ssh", tr("SSH"), tr("Anmelden im Terminal von einem anderen Gerät, mit deinem Fedora-Passwort."))):
            row = self.rows[key] = ui.SwitchRow(title, text, lambda on, k=key: self.switch(k, on))
            row.layout().setContentsMargins(0, 0, 0, 0)
            row.b.setEnabled(False)
            lay.addWidget(row)
            if key == "share":
                self.b_login = ui.button(tr("Zugangsdaten anzeigen"), self.show_login)
                self.b_login.hide()
                lay.addWidget(self.b_login)
        self.plain = {k: row.text.text() for k, row in self.rows.items()}
        self.tail_text = ui.label(tr("Tailscale"), wrap=True)
        lay.addWidget(self.tail_text)
        self.tail_info = ui.label("", "muted", wrap=True)
        lay.addWidget(self.tail_info)
        self.b_tail = ui.button(tr("Installieren"), self.switch_tail)
        self.b_tail.setEnabled(False)
        lay.addWidget(self.b_tail)
        self.note = ui.label("", "muted", wrap=True)
        self.note.hide()
        lay.addWidget(self.note)
        self.wait = QTimer(self, interval=3000)        # nach dem Oeffnen der Anmeldeseite von Tailscale
        self.wait.timeout.connect(self.look_again)
        self.waited = 0
        self.was_read.connect(self.on_read)
        self.step.connect(self.note.setText)
        self.done.connect(self.on_done)
        self.login_read.connect(self.on_login)

    # ------------------------------------------------------------ Anzeige
    def _emit(self, signal, *values):
        try:
            signal.emit(*values)
        except RuntimeError:               # Fenster inzwischen geschlossen
            pass

    def refresh(self):
        if not self.busy:
            threading.Thread(target=lambda: self._emit(self.was_read, fernzugriff.read()), daemon=True).start()

    def on_read(self, state):
        if self.busy:
            return
        self.state = state
        for key, row in self.rows.items():
            row.set(state[key], key != "control" or state["share"])
        self.b_login.setVisible(state["share"])
        self.b_login.setEnabled(True)
        self.rows["share"].text.setText(
            "⚠  " + tr("Die Freigabe ist eingeschaltet, läuft aber nicht. Schalte sie aus und wieder ein.")
            if state["broken"] else
            "⚠  " + tr("Die Windows App auf Mac und Android bleibt beim Verbinden hängen, weil FreeRDP veraltet ist. Schalte die "
                       "Freigabe mit Internet aus und wieder ein, dann aktualisiert DartDeck es.")
            if state["outdated"] else self.plain["share"])
        self.rows["ssh"].text.setText(self.plain["ssh"] + ("\n" + fernzugriff.ssh_command(state["address"]) if state["ssh"] else ""))
        tail = state["tailscale"]
        info, name = {
            "missing": (tr("Verbindet deine Geräte auch von unterwegs mit diesem Rechner. Du brauchst ein Konto bei Tailscale."),
                        tr("Installieren")),
            "login": (tr("Installiert, aber noch nicht angemeldet."), tr("Anmelden")),
            "off": (tr("Installiert, aber nicht verbunden."), tr("Verbinden")),
        }.get(tail, (tr("Verbunden. Adresse dieses Rechners: {address}", address=tail), tr("Trennen")))
        self.tail_info.setText(info)
        self.b_tail.setText(name)
        self.b_tail.setEnabled(True)
        if tail not in ("missing", "login", "off"):
            self.wait.stop()

    def look_again(self):
        self.waited += 1
        if self.waited > 100 or not self.isVisible():
            self.wait.stop()
        self.refresh()

    # ------------------------------------------------------------ Aufgaben
    def work(self, job, text=""):
        self.busy = True
        self.view.hold_focus()
        for b in (*(row.b for row in self.rows.values()), self.b_login, self.b_tail):
            b.setEnabled(False)
        self.note.setText(text)
        self.note.setVisible(bool(text))

        def run():
            result, problem = None, ""
            try:
                result = job()
            except fernzugriff.NeedPassword as e:
                result = e
            except (core.AppError, OSError) as e:
                problem = str(e)
            self._emit(self.done, result, problem)
        threading.Thread(target=run, daemon=True).start()

    def on_done(self, result, problem):
        self.busy = False
        self.note.hide()
        self.view.release_focus()
        if not self.isVisible():
            self.helper.close()
        self.refresh()
        if problem:
            return ui.tell(self.window(), tr("Fernzugriff"), problem, True)
        if isinstance(result, fernzugriff.NeedPassword):
            ask = Password(self.window(), result.wrong)
            if ask.exec():
                self.share(ask.edit.text())
        elif result == "login":
            self.show_login()
        elif isinstance(result, dict) and result.get("url"):
            QDesktopServices.openUrl(QUrl(result["url"]))
            self.waited = 0
            self.wait.start()

    def share(self, typed=""):
        def job():
            fernzugriff.set_share(True, self.helper, typed, self.step.emit)
            return "login"
        self.work(job, tr("Die Bildschirmfreigabe wird eingerichtet …"))

    def switch(self, key, on):
        if key == "share" and on:
            return self.share()
        jobs = {"share": lambda: fernzugriff.set_share(False, self.helper), "control": lambda: fernzugriff.set_control(on),
                "ssh": lambda: self.helper.ask("ssh", on, self.step.emit) and None}
        self.work(jobs[key], tr("Wird umgestellt …") if key == "ssh" else "")

    def switch_tail(self):
        state = self.state.get("tailscale", "missing")

        def job():
            if state == "missing":
                self.helper.ask("tailscale", "install", self.step.emit)
            elif state not in ("login", "off"):
                return self.helper.ask("tailscale", "down")
            return self.helper.ask("tailscale", "up")
        self.work(job, tr("Tailscale wird umgestellt …"))

    # ------------------------------------------------------------ Zugangsdaten
    def show_login(self):
        threading.Thread(target=lambda: self._emit(self.login_read, fernzugriff.login(), fernzugriff.address()), daemon=True).start()

    def on_login(self, login, address):
        if self.busy:
            return
        text = tr("Adresse: {address}\nBenutzer: {user}\nPasswort: {password}", address=address, user=login[0], password=login[1])
        new = ui.Message(self.window(), tr("Bildschirmfreigabe"), text,
                         tr("Gib das in einem Programm für Remotedesktop auf dem anderen Gerät ein. Die Warnung zum Zertifikat "
                            "kommt, weil dieser Rechner es selbst ausgestellt hat."),
                         [("OK", 0, "primary"), (tr("Eigenes Passwort"), 2, ""), (tr("Zufallspasswort"), 1, "")]).exec()
        own = ""
        if new == 2:
            ask = OwnPassword(self.window())
            if not ask.exec():
                return self.show_login()
            own = ask.edit.text()
        if new:
            def job():
                fernzugriff.new_login(own)
                return "login"
            self.work(job)

    def close_helper(self):
        if not self.busy:
            self.helper.close()
