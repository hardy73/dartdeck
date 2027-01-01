"""Ansicht „Dartroom Matrix“: die Weboberflaeche der LED-Anzeige direkt im Hauptfenster."""
import json
import threading

from PySide6.QtCore import Qt, QTimer, QUrl, Signal

from . import matrix, ui
from .dartbridge_seite import SCROLL, Site, engine
from .sprache import tr

# Farben, Ecken und Raender wie in DartDeck. Name und Verbindung aus der Titelleiste fallen weg, die Bereiche bleiben als
# Reiter. „html“ davor, weil die Seite ihre Stile erst weiter unten festlegt. Die Bilder der LEDs bleiben, wie sie sind.
LOOK = """html:root { --bg: %(back)s; --card: #1a2029; --card2: #263140; --line: #2a3441; --ink: #e8edf3; --mu: #9aa7b5; --cream: %(green)s; --gold: %(green)s }
html body, html h1, html h2, html h3, html nav a { font-family: "Noto Sans", system-ui, sans-serif }
html header { background: %(back)s; border: 0; backdrop-filter: none }
html header .in { max-width: none; padding: 0 8px 12px 0 }
html header .brand, html header #conn { display: none }
html nav { order: 0; width: 100%%; gap: 8px }
html nav a { flex: 1 0 auto; text-align: center; padding: 10px 14px; border-radius: 10px; background: #1a2029; color: var(--ink); font-weight: 400 }
html nav a[aria-current] { background: #1f4a37; color: #fff }
html nav a:focus-visible { outline-offset: -3px }
html main { max-width: none; padding: 6px 8px 16px 0 }
html .head h1 { font-size: 24px } html .card { border-radius: 16px }
html .steps b { color: %(green)s }
html button.pri { background: %(green)s; border-color: %(green)s; color: #08130d }
html .note { background: #1a2029 }
html select, html input[type=text], html input[type=number], html textarea { background: #0b0e13; border-radius: 10px }
""" % {"back": ui.BACK, "green": ui.GREEN} + SCROLL

# Die Seite bietet „In DartDeck installieren“ an, sobald es window.dartdeck gibt. Ausserdem meldet sie:
# busy    Die Matrix bekommt ein Update, aus einer Datei oder aus dem Netz. Die Seite steuert es, fragt danach, ob das Geraet
#         wieder da ist, und spielt die Sicherung zurueck. Solange sie noch nachfragt, ist es nicht fertig.
# wrote   vor so vielen ms hat die Seite zuletzt selbst etwas an der Matrix geaendert
# editing Der Benutzer hat gerade etwas in Arbeit, das beim Neuladen verloren ginge
BRIDGE = """(() => {
  if (window.top !== window) return;
  const now = () => performance.now(), $ = s => [...document.querySelectorAll(s)];
  let wish = false, sending = 0, last = -1e9, wrote = -1e9, touched = -1e9;
  window.dartdeck = { installExtension() { wish = true; },
    look() { const w = wish; wish = false; const game = !!document.querySelector("section[data-v=spiel]");
      const text = document.activeElement && document.activeElement.matches("input:not([type=checkbox]):not([type=radio]):not([type=range]), textarea");
      return JSON.stringify({ wish: w, play: game && location.hash !== "#spiel", deep: location.pathname !== "/", busy: sending > 0 || now() - last < 25000, wrote: now() - wrote,
        editing: !!text || now() - touched < 60000 || $("#editor, #defForm").some(e => e.offsetParent) || $("#pnSave").some(e => !e.hidden) || $("input[type=file]").some(e => e.files.length)
          || $("textarea").some(e => !e.readOnly && e.value !== e.defaultValue) }); } };
  for (const kind of ["pointerdown", "keydown", "input"])
    addEventListener(kind, e => { if (e.isTrusted && !(e.target.closest && e.target.closest("#nav"))) touched = now(); }, true);
  const send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (body) {
    if (body) { sending++; this.addEventListener("loadend", () => { sending--; last = wrote = now(); }); }
    return send.call(this, body); };
  const get = window.fetch;
  window.fetch = function (...a) {
    const url = String(a[0] && a[0].url || a[0]), how = String(a[1] && a[1].method || "GET").toUpperCase();
    if (/\\/api\\/(online\\/install|reboot)/.test(url) || now() - last < 25000) last = now();
    const done = get.apply(this, a);
    if (how !== "GET" && !/\\/api\\/(game|test|online\\/check)/.test(url)) { wrote = now(); done.finally(() => { wrote = now(); }).catch(() => {}); }
    return done; };
})()"""
CHECK = 20_000                             # so oft vergleicht DartDeck die offene Seite mit der Matrix (ms)
OWN = 45_000                               # so lange gilt eine Aenderung als von dieser Seite selbst gemacht (ms)


class Matrix(Site):
    title, icon, store, look, keep = matrix.NAME, "matrix", "matrix", LOOK, True
    short = "Matrix"
    compared = Signal(int, object)         # Nummer des Ladens, matrix.state
    failed_head = tr("Die Matrix antwortet nicht")
    failed_text = tr("Ist sie eingeschaltet und im selben Netz? Nach dem Einschalten dauert es einen Moment. Ihre Adresse "
                     "steht unter „Einstellungen → Dartroom Matrix“.")

    def __init__(self, win):
        super().__init__(win)
        self.b_back = ui.button(tr("Zurück"), self.back)       # von den Einstellungen der Matrix, dort fehlt so ein Knopf
        self.b_back.setFocusPolicy(Qt.TabFocus)
        self.b_back.hide()
        self.b_new = ui.button(tr("Neu laden"), self.reload, "primary")       # nur, wenn die Seite nicht mehr stimmt
        self.b_new.setFocusPolicy(Qt.TabFocus)
        self.b_new.setToolTip(tr("Die Matrix hat sich geändert, diese Seite ist nicht mehr aktuell."))
        self.b_new.hide()
        self.b_play = ui.button(tr("Ohne Autodarts spielen"), self.play)
        self.b_play.setFocusPolicy(Qt.TabFocus)
        self.b_play.hide()
        self.add_top(self.b_new, self.b_back, self.b_play)
        self.count, self.base, self.old, self.said = 0, None, False, {}
        self.comparing = False
        self.compared.connect(self.on_compared)
        self.check = QTimer(self, interval=CHECK)
        self.check.timeout.connect(self.compare)
        self.asked = set()                 # diese neuen Fassungen der Erweiterung sind schon angeboten
        self.working = False               # die Matrix bekommt gerade ein Update
        self.watch = QTimer(self, interval=1000)
        self.watch.timeout.connect(self.ask_page)

    def build(self):
        super().build()
        web = engine()[0]
        script = web.QWebEngineScript()
        script.setName("dartdeck-matrix")
        script.setInjectionPoint(web.QWebEngineScript.DocumentCreation)
        script.setWorldId(web.QWebEngineScript.MainWorld)
        script.setSourceCode(BRIDGE)
        self.web.page().scripts().insert(script)

    def home(self):
        return QUrl(f"http://{self.cfg.matrix or matrix.USUAL}/")

    def play(self):
        """Zur Seite „Spiel“ der Matrix, es gibt sie ab Firmware 0.9.3."""
        if self.web and self.live and not self.failed:
            self.web.page().runJavaScript("location.hash = '#spiel'")

    def back(self):
        self.web.setUrl(self.home())

    def moved(self):
        """Neue Adresse oder abgeschaltet: beim naechsten Oeffnen von vorn."""
        self.place = None
        if self.web:
            self.live = self.working = False
            self.web.setUrl(QUrl("about:blank"))

    def shown(self):
        super().shown()
        self.watch.start()
        self.check.start()
        self.compare()                     # seit dem letzten Mal kann sich etwas geaendert haben

    def hideEvent(self, e):
        super().hideEvent(e)
        self.check.stop()

    # ------------------------------------------------------------ Ist die Seite noch aktuell?
    def compare(self):
        """Firmware, Saetze oder Panels koennen sich auch ausserhalb von DartDeck aendern; die Seite merkt das nicht."""
        if self.comparing or self.old or self.working or self.failed or not self.live or not self.web \
                or self.stack.currentWidget() is not self.web:
            return
        self.comparing = True
        count, host = self.count, self.cfg.matrix or matrix.USUAL

        def run():
            now = matrix.state(host)
            try:
                self.compared.emit(count, now)
            except RuntimeError:           # Fenster inzwischen zu
                pass
        threading.Thread(target=run, daemon=True).start()

    def on_compared(self, count, now):
        self.comparing = False
        if count != self.count:            # inzwischen neu geladen
            return self.compare()
        if not now or self.working:
            return
        if not self.base or now[0] == self.base[0] and self.said.get("wrote", OWN) < OWN:
            self.base = now                # erster Vergleich, oder die Aenderung kam von dieser Seite
        elif now != self.base:
            self.old = True
            self.freshen()

    def freshen(self):
        """Veraltete Seite neu laden, aber nicht mitten in der Arbeit: Dann entscheidet der Benutzer ueber den Knopf."""
        if self.old and self.isVisible() and not self.working:
            if self.said.get("editing") or self.said.get("deep"):
                self.b_new.show()
            else:
                self.reload()

    def reload(self):
        """Dieselbe Stelle, aber frisch von der Matrix."""
        self.old = False
        self.b_new.hide()
        self.place = self.web.url()        # startet sie gerade neu, geht es danach dort weiter
        self.web.page().triggerAction(engine()[0].QWebEnginePage.ReloadAndBypassCache)

    def ask_page(self):
        if self.web and self.live and not self.failed:
            self.web.page().runJavaScript("window.dartdeck ? dartdeck.look() : ''", 0, self.heard)
        else:
            self.working = False
            if not self.isVisible():
                self.watch.stop()

    def heard(self, answer):
        said = json.loads(answer) if answer else {}
        self.said = said
        self.working = bool(said.get("busy"))
        self.freshen()
        self.b_back.setVisible(bool(said.get("deep")))
        self.b_play.setVisible(bool(said.get("play")))
        if said.get("wish"):               # „In DartDeck installieren“; geschieht sonst von selbst
            self.win.pflege.look()

    def loaded(self, ok):
        if self.live:
            self.count, self.base, self.old = self.count + 1, None, False
            self.b_new.hide()
        super().loaded(ok)
        if ok:
            self.compare()

    def ready(self):
        self.win.pflege.look()             # neue Firmware? Dann gehoert dazu auch ihre Erweiterung

    def show_extension(self):
        """Auf der Seite „Erweiterung“ steht, dass DartDeck sich darum kuemmert."""
        if self.web and self.live and not self.failed:
            self.web.page().runJavaScript(f"{{ const e = document.getElementById('extMsg'); if (e) e.textContent = {json.dumps(self.win.pflege.text)}; }}")

    def unload(self):
        if self.working:                   # sonst braeche das Update mittendrin ab
            return self.rest.start()
        super().unload()
