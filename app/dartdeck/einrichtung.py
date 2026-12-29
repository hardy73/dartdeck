"""Assistent fuer einen frischen Rechner: Art waehlen, auswaehlen, einrichten, neu starten."""
import socket
import subprocess
import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from . import schritte, ui, waydroid
from .core import AppError

KIND, CHOICE, WORK, DONE = range(4)
HEADS = ("Willkommen bei DartDeck", "Was soll eingerichtet werden?", "DartDeck richtet den Rechner ein", "Fertig")


def _label(text="", name=""):
    return ui.label(text, name, wrap=True)


class Einrichtung(QDialog):
    looked = Signal(object)                    # {Schluessel: schon erledigt}
    step = Signal(str, str, str)               # Schluessel, laeuft | gut | fehler, Text
    ended = Signal(bool)                       # alles erledigt?
    restart = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Einrichtung")
        self.setMinimumSize(680, 520)
        room = parent.size() if parent else self.screen().availableSize()
        self.resize(min(1000, room.width() - 40), min(860, room.height() - 40))
        saved = schritte.load()
        self.only_darts, self.choice = saved["only_darts"], set(saved["choice"])
        self.have, self.rows, self.lines = {}, {}, {}
        self.running, self.changed, self.closing = False, False, threading.Event()
        self.helper = waydroid.Helper("sys_helper.py")
        self.awake = None                      # haelt Bildschirmsperre und Standby auf, solange es laeuft
        box = QVBoxLayout(self)
        box.setContentsMargins(28, 24, 28, 20)
        box.setSpacing(14)
        self.head = _label("", "title")
        box.addWidget(self.head)
        self.pages = QStackedWidget()
        box.addWidget(self.pages, 1)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.b_back = ui.button("Zurück", lambda: self.go(self.pages.currentIndex() - 1))
        self.b_close = ui.button("Schließen", self.reject)
        self.b_next = ui.button("Weiter", self.next, "primary")
        row.addWidget(self.b_back)
        row.addStretch()
        row.addWidget(self.b_close)
        row.addWidget(self.b_next)
        box.addLayout(row)
        for build in (self._page_kind, self._page_choice, self._page_work, self._page_done):
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(0, 8, 0, 8)
            lay.setSpacing(14)
            build(lay)
            lay.addStretch()
            self.pages.addWidget(ui.scroll_area(page))
        self.looked.connect(self.on_looked)
        self.step.connect(self.on_step)
        self.ended.connect(self.on_ended)
        self.go(CHOICE if saved["phase"] == "laeuft" else KIND)
        self.look()

    # ------------------------------------------------------------ Seiten
    def _page_kind(self, lay):
        lay.addWidget(_label("DartDeck macht aus diesem Rechner einen Dartrechner. Android mit Play Store, DartBridge "
                             "und Chromium kommen dabei immer mit. Wofür benutzt du den Rechner?"))
        for only, title, text in (
                (True, "Nur zum Dartspielen", "Nach dem Einschalten geht es ohne Anmeldung und ohne Passwortabfragen "
                                              "direkt los. DartDeck läuft im Vollbild."),
                (False, "Auch für anderes", "Anmeldung und Passwortabfragen bleiben, wie du sie von Fedora kennst.")):
            card = ui.card()
            inner = QVBoxLayout(card)
            inner.setContentsMargins(22, 18, 22, 20)
            inner.setSpacing(10)
            inner.addWidget(_label(text, "muted"))
            inner.insertWidget(0, ui.button(title, lambda o=only: self.choose(o), "primary" if only else ""))
            lay.addWidget(card)
        lay.addWidget(_label("Auf der nächsten Seite kannst du alles einzeln ändern, später auch unter "
                             "„Einstellungen“.", "muted"))

    def _page_choice(self, lay):
        lay.addWidget(_label("Android mit Play Store, DartBridge und Chromium werden immer eingerichtet. Dafür lädt "
                             "DartDeck etwa 2,5 GB."))
        for kind, title in (("empfohlen", "Empfohlen"), ("wahl", "Auf Wunsch")):
            lay.addWidget(_label(title, "heading"))
            for s in schritte.STEPS:
                if s.kind == kind:
                    row = ui.SwitchRow(s.title, s.text, lambda on, k=s.key: self.pick(k, on))
                    self.rows[s.key] = row
                    lay.addWidget(row)
        lay.addWidget(_label("DartDeck startet außerdem nach der Anmeldung automatisch. Das kannst du in den "
                             "Einstellungen abschalten.", "muted"))

    def _page_work(self, lay):
        self.work_text = _label()
        lay.addWidget(self.work_text)
        card = ui.card()
        inner = QVBoxLayout(card)
        inner.setContentsMargins(22, 18, 22, 20)
        inner.setSpacing(12)
        for s in schritte.STEPS:
            self.lines[s.key] = _label()
            inner.addWidget(self.lines[s.key])
        lay.addWidget(card)

    def _page_done(self, lay):
        self.done_text = _label()
        lay.addWidget(self.done_text)

    # ------------------------------------------------------------ Ablauf
    def go(self, index):
        self.pages.setCurrentIndex(index)
        self.head.setText(HEADS[index])
        self.b_back.setVisible(index in (CHOICE, WORK) and not self.running)
        self.b_next.setVisible(index != KIND and not self.running)
        self.b_close.setText("Unterbrechen" if self.running else "Später" if index in (KIND, CHOICE, DONE) and (index != DONE or self.changed) else
                             "Schließen")
        self.b_next.setText({CHOICE: "Jetzt einrichten", WORK: "Noch einmal versuchen",
                             DONE: "Jetzt neu starten"}.get(index, "Weiter"))
        if index == DONE and not self.changed:
            self.b_next.hide()
        (self.b_close if self.b_next.isHidden() else self.b_next).setFocus()
        for key, row in self.rows.items():
            row.set(key in self.choice or self.have.get(key, False), not self.have.get(key))

    def next(self):
        if self.pages.currentIndex() == DONE:
            self.restart.emit()
            return self.accept()
        return self.start()

    def choose(self, only_darts):
        self.only_darts, self.choice = only_darts, schritte.preset(only_darts)
        self.go(CHOICE)

    def pick(self, key, on):
        (self.choice.add if on else self.choice.discard)(key)

    def look(self):
        """Was ist schon da? Laeuft im Hintergrund."""
        def ask():
            self._emit(self.looked, {s.key: s.done() for s in schritte.STEPS})
        threading.Thread(target=ask, daemon=True).start()

    @staticmethod
    def _emit(signal, *args):
        try:
            signal.emit(*args)
        except RuntimeError:                   # Fenster inzwischen geschlossen
            pass

    def on_looked(self, have):
        self.have = have
        if not self.running and self.pages.currentIndex() < WORK:
            self.go(self.pages.currentIndex())

    def start(self):
        todo = [s for s in schritte.STEPS if s.kind == "pflicht" or s.key in self.choice]
        self.running = True
        self.closing.clear()
        try:
            self.awake = subprocess.Popen(["gnome-session-inhibit", "--inhibit", "idle:suspend", "--app-id", "dartdeck",
                                           "--reason", "Einrichtung", "sleep", "infinity"], stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
        schritte.save("laeuft", self.choice, self.only_darts)
        self.go(WORK)
        self.work_text.setText("Je nach Internet dauert das eine halbe Stunde oder länger. Du kannst jederzeit "
                               "unterbrechen, beim nächsten Mal geht es an derselben Stelle weiter.")
        for key, line in self.lines.items():
            line.setVisible(any(s.key == key for s in todo))
            self.on_step(key, "", "")

        def run():
            good = True
            try:                               # Namensaufloesung laden, bevor dnf ihre Dateien austauscht
                socket.getaddrinfo("raw.githubusercontent.com", 443)
            except OSError:
                pass
            for s in todo:
                if self.closing.is_set():
                    return
                self._emit(self.step, s.key, "laeuft", "")
                try:
                    if not s.done():
                        s.run(self.helper, lambda text, k=s.key: self._emit(self.step, k, "laeuft", text))
                        self.changed = True
                    self._emit(self.step, s.key, "gut", "")
                except Exception as e:  # noqa: BLE001
                    good = False
                    text = str(e) if isinstance(e, AppError) else f"{type(e).__name__}: {e}"
                    self._emit(self.step, s.key, "fehler", text)
                    if s.kind == "pflicht" or "Freigabe" in text:      # der Rest baut darauf auf
                        break
            self._emit(self.ended, good)
        threading.Thread(target=run, daemon=True).start()

    def on_step(self, key, state, text):
        mark, color = {"laeuft": ("▸", ui.AMBER), "gut": ("✓", ui.GREEN), "fehler": ("✗", ui.RED)}.get(
            state, ("○", ui.MUTED))
        self.lines[key].setText(f"{mark}  {schritte.BY_KEY[key].title}" + (f"\n     {text}" if text else ""))
        self.lines[key].setStyleSheet(f"color: {color}")

    def on_ended(self, good):
        self.running = False
        self.sleep()
        self.helper.close()
        if not good:
            self.work_text.setText("Nicht alles hat geklappt. Was grün ist, bleibt erledigt.")
            return self.go(WORK)
        schritte.save("play" if self.changed else "fertig", self.choice, self.only_darts)
        self.done_text.setText(
            "Alles ist eingerichtet. Starte den Rechner jetzt einmal neu. Danach öffnet sich DartDeck von selbst und "
            "hilft dir beim Google-Konto und bei den Dart-Apps." if self.changed else
            "Es war schon alles eingerichtet, es gibt nichts zu tun.")
        self.go(DONE)

    def sleep(self):
        if self.awake:
            self.awake.terminate()
            self.awake.wait()
            self.awake = None

    def reject(self):
        if self.running:
            if not ui.ask(self, "Einrichtung", "Einrichtung unterbrechen?", "Der laufende Schritt wird im Hintergrund "
                          "noch beendet. Weitermachen kannst du unter „Einstellungen“.", "Unterbrechen"):
                return
            self.closing.set()
        self.sleep()
        self.helper.close()
        super().reject()
