"""Kneipenmodus: In der Leiste bleiben nur „Spielen“ und „Ausschalten“, alles andere kommt mit einer PIN zurueck.
Er haelt Gaeste von den Einstellungen fern. Gegen jemanden, der sich mit Fedora auskennt, schuetzt er nicht."""
import hashlib
import hmac
import secrets
import time

from PySide6.QtCore import QRegularExpression, Qt
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import QBoxLayout, QDialog, QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from . import core, ui
from .sprache import tr

SHORTEST, LONGEST = 4, 12                  # Ziffern
TRIES, PAUSE = 5, 30                       # nach so vielen falschen Eingaben so viele Sekunden warten
RESET = core.DATA / "kneipenmodus-aus"     # legt „dartdeck --unlock“ an, wenn die PIN vergessen ist
PIN = "pin"                                # Kennzeichen im Pruefwert: nur Ziffern
AGAIN = 300                                # ohne Eingabe wieder sperren, Sekunden


def seal(password):
    """Nur ein Pruefwert kommt in die Einstellungen, die PIN selbst nicht."""
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_mix(password, salt).hex()}${PIN}"


def is_pin(sealed):
    """In 4.13.0 waren noch Passwoerter mit Buchstaben moeglich, die muessen weiter aufschliessen."""
    return sealed.endswith("$" + PIN)


def fits(password, sealed):
    try:
        salt, value = sealed.split("$")[:2]
        return hmac.compare_digest(_mix(password, bytes.fromhex(salt)), bytes.fromhex(value))
    except ValueError:
        return False


def _mix(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=1 << 14, r=8, p=1, dklen=32)


def take_reset(cfg):
    """Hat jemand „dartdeck --unlock“ aufgerufen? Dann ist der Kneipenmodus aus und die PIN weg."""
    if not RESET.exists():
        return False
    RESET.unlink(missing_ok=True)
    cfg.pub, cfg.pub_key = False, ""
    cfg.save()
    return True


class PinEdit(QLineEdit):
    """Nur Ziffern, und GNOME blendet seine Bildschirmtastatur nicht ein: Das Zahlenfeld steht daneben."""

    def __init__(self, **kw):
        super().__init__(maxLength=LONGEST, **kw)
        self.setValidator(QRegularExpressionValidator(QRegularExpression("[0-9]*"), self))

    def inputMethodQuery(self, query):
        """Qt meldet GNOME kein Textfeld. WA_InputMethodEnabled genuegt dafuer nicht."""
        return False if query == Qt.ImEnabled else super().inputMethodQuery(query)


class Ask(QDialog):
    """Ein oder zwei Felder fuer die PIN mit Zahlenfeld, darum ohne Bildschirmtastatur. letters: altes Passwort.
    check(*Texte) gibt "" oder das Problem zurueck."""

    PAD = 220

    def __init__(self, parent, title, text, fields, yes, check, letters=False):
        super().__init__(parent)
        self.check = check
        self.setWindowTitle(tr("Kneipenmodus"))
        width = min(720, ui.room(self)[0])
        side = width >= 600                # Zahlenfeld neben den Feldern, sonst darunter
        self.setFixedWidth(width)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 24, 32, 24)
        outer.setSpacing(14)
        both = QBoxLayout(QBoxLayout.LeftToRight if side else QBoxLayout.TopToBottom)
        both.setSpacing(24)
        outer.addLayout(both)
        box = QVBoxLayout()
        box.setSpacing(12)
        both.addLayout(box, 1)
        both.addWidget(self.pad(), 0, Qt.AlignTop)
        for lab in (ui.label(title, "heading", wrap=True), ui.label(text, "muted", wrap=True)):
            box.addWidget(lab)
            lab.ensurePolished()           # erst mit der richtigen Schrift stimmt die Hoehe
            lab.setMinimumHeight(lab.heightForWidth(width - 64 - (24 + self.PAD if side else 0)))
        self.edits = []
        for name in fields:
            look = {"echoMode": QLineEdit.Password, "placeholderText": name}
            edit = QLineEdit(maxLength=64, **look) if letters else PinEdit(**look)
            edit.setAccessibleName(name)
            edit.textEdited.connect(lambda: self.note.setText(" "))
            box.addWidget(edit)
            self.edits.append(edit)
        self.note = ui.label(" ", wrap=True)       # Platz bleibt frei, sonst springt das Fenster
        box.addWidget(self.note)
        box.addStretch()
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addStretch()
        row.addWidget(ui.button(tr("Abbrechen"), self.reject))
        self.ok = ui.button(yes, self.done_typing, "primary")
        self.ok.setDefault(True)
        row.addWidget(self.ok)
        outer.addLayout(row)
        self.edits[0].setFocus()

    def pad(self):
        w = QWidget()
        w.setFixedWidth(self.PAD)
        w.setStyleSheet("QPushButton { min-height: 52px; padding: 0; font-size: 22px; }")
        table = QGridLayout(w)
        table.setContentsMargins(0, 0, 0, 0)
        table.setSpacing(8)
        for i, key in enumerate("123456789⌫0↵"):
            b = ui.button(key, lambda k=key: self.press(k))
            b.setFocusPolicy(Qt.NoFocus)   # getippt wird in das Feld, das gerade dran ist
            b.setAccessibleName({"⌫": tr("Löschen"), "↵": tr("Weiter")}.get(key, key))
            table.addWidget(b, i // 3, i % 3)
        return w

    def press(self, key):
        edit = next((e for e in self.edits if e.hasFocus()), self.edits[0])
        self.note.setText(" ")
        if key == "⌫":
            edit.backspace()
        elif key == "↵":
            self.done_typing()
        else:
            edit.insert(key)

    def done_typing(self):
        texts = [e.text() for e in self.edits]
        if len(texts) > 1 and texts[0] and not texts[1]:
            return self.edits[1].setFocus()
        problem = self.check(*texts)
        if not problem:
            return self.accept()
        self.note.setText("⚠  " + problem)
        self.edits[-1].clear()
        self.edits[-1].setFocus()


class Gate:
    """Prueft die PIN und bremst beim Raten."""

    def __init__(self, cfg):
        self.cfg, self.wrong, self.until = cfg, 0, 0

    def check(self, password):
        left = self.until - time.monotonic()
        if left > 0:
            return tr("Zu viele Versuche. Warte noch {n} Sekunden.", n=int(left) + 1)
        if fits(password, self.cfg.pub_key):
            self.wrong = 0
            if not is_pin(self.cfg.pub_key) and password.isascii() and password.isdigit():
                self.cfg.pub_key = seal(password)      # war schon eine PIN, nur ohne Kennzeichen
                self.cfg.save()
            return ""
        self.wrong += 1
        if self.wrong % TRIES == 0:
            self.until = time.monotonic() + PAUSE
        return tr("Die PIN stimmt nicht.") if is_pin(self.cfg.pub_key) else tr("Das Passwort stimmt nicht.")

    def ask(self, parent):
        pin = is_pin(self.cfg.pub_key)
        text = tr("Gib die PIN für den Kneipenmodus ein.") if pin else tr("Gib das Passwort für den Kneipenmodus ein.")
        return bool(Ask(parent, tr("Menüs freischalten"), text, [tr("PIN") if pin else tr("Passwort")],
                        tr("Freischalten"), self.check, not pin).exec())


def new_pin(parent):
    """Neue PIN festlegen. Ergebnis: Pruefwert, "" = abgebrochen."""
    def check(first, second):
        if len(first) < SHORTEST:
            return tr("Nimm mindestens {count} Ziffern.", count=SHORTEST)
        return "" if first == second else tr("Die beiden Eingaben sind verschieden.")
    d = Ask(parent, tr("PIN für den Kneipenmodus"), tr("Mindestens {count} Ziffern. Merk sie dir gut: "
            "Ohne die PIN kommst du nicht mehr an die Menüs.", count=SHORTEST),
            [tr("Neue PIN"), tr("Noch einmal")], tr("Speichern"), check)
    return seal(d.edits[0].text()) if d.exec() else ""


class Karte(QWidget):
    """Karte unter „Einstellungen → System → Dartrechner“."""

    def __init__(self, view):
        super().__init__()
        self.view, self.cfg = view, view.cfg
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.row = ui.SwitchRow(tr("Menüs sperren"), tr("In der Leiste bleiben nur „Spielen“ und „Ausschalten“. Alles andere "
                                "gibt es erst nach der PIN. DartDeck läuft im Vollbild."), self.switch)
        self.row.layout().setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.row)
        self.b_word = ui.button("", self.change)
        lay.addWidget(self.b_word)
        self.refresh()

    def refresh(self):
        self.row.set(self.cfg.pub)
        self.b_word.setText(tr("PIN ändern") if is_pin(self.cfg.pub_key) else tr("PIN festlegen"))

    def change(self):
        if key := new_pin(self.view.win):
            self.cfg.pub_key = key
            self.cfg.save()
            self.refresh()
            return True
        return False

    def switch(self, on):
        if on and not (is_pin(self.cfg.pub_key) or self.change()):
            return self.refresh()
        if on and not ui.ask(self.view.win, tr("Kneipenmodus"), tr("Kneipenmodus einschalten?"), tr("DartDeck sperrt die Menüs "
                             "sofort und nach jedem Start. Mit „Freischalten“ und deiner PIN kommst du wieder hierher."),
                             tr("Einschalten")):
            return self.refresh()
        self.view.win.set_pub(on)
