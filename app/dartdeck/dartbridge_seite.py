"""Ansichten „DartBridge“ und „Anleitung“: Webseiten direkt im Hauptfenster."""
import json
from pathlib import Path

from PySide6.QtCore import QEvent, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from . import core, ui
from .sprache import CODE, tr

GUIDE = Path(__file__).with_name("anleitung")

SCROLL = """
::-webkit-scrollbar { width: 14px; height: 14px }
::-webkit-scrollbar-thumb { background: #364252; border: 4px solid %s; border-radius: 7px }
::-webkit-scrollbar-track, ::-webkit-scrollbar-corner { background: %s }""" % (ui.BACK, ui.BACK)

# Farben, Ecken und Raender wie in DartDeck; die Seite nutzt die ganze Breite statt hoechstens 1200 Punkte. Ihre
# Titelleiste ersetzt die Kopfleiste von DartDeck, nur das Feld „System“ daraus bleibt. In jedem anderen Browser sieht
# DartBridge aus wie immer.
LOOK = """:root { --bg: %s; --card: #1a2029; --line: #2a3441; --text: #e8edf3; --mute: #9aa7b5; --acc: %s }
body:not(.bdwin) > header { padding: 0; border: 0; background: none }
body:not(.bdwin) > header > :not(#devsec) { display: none !important }
#devsec { position: fixed; top: 0; right: 8px; max-height: calc(100vh - 12px) }
body:not(.bdwin) .offbanner { margin: 0 8px 16px 0 }
body:not(.bdwin) main { max-width: none; padding: 0 8px 16px 0 }
@media (min-width: 1040px) { body:not(.bdwin) main { grid-template-columns: repeat(3, minmax(0, 1fr)) } }
section { border-radius: 16px }
button { background: #263140; border-radius: 10px }
.slot { background: #263140 }
input[type=text], input[type=number], select, textarea { background: #0b0e13; border-radius: 10px }
body:not(.bdwin) .boardwrap:not(.big), body:not(.bdwin) .boardwrap:not(.big) #board { max-width: min(600px, max(380px, 62vh)) }""" % (ui.BACK, ui.GREEN) + SCROLL


def engine():
    """Das Modul mit dem eingebauten Browser, None = fehlt. Erst beim ersten Oeffnen geladen, es ist gross."""
    try:
        from PySide6 import QtWebEngineCore, QtWebEngineWidgets
        return QtWebEngineCore, QtWebEngineWidgets
    except ImportError:
        return None


class Site(ui.View):
    """Gemeinsames beider Ansichten: eingebauter Browser, Meldungen, Laden und Entladen."""
    dim = 0                                # die Seite deckt den Hintergrund ohnehin ab
    look = store = failed_head = failed_text = ""
    keep = False                           # nach dem Entladen dieselbe Stelle wieder oeffnen
    rest_time = 60_000                     # so lange nach dem Verlassen bleibt die Seite geladen (ms)

    def __init__(self, win):
        super().__init__(win, self.title)
        self.web, self.failed, self.live = None, False, False
        self.glass = None                  # nimmt in der Seite die Eingaben an
        self.told_text = None              # weiss GNOME, dass dort gerade ein Textfeld aktiv ist?
        self.place = None                  # wo es nach dem Entladen weitergeht
        note = QWidget()
        lay = QVBoxLayout(note)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(18)
        lay.addStretch()
        self.head = ui.label("", "title", wrap=True)
        self.text = ui.label("", "muted", wrap=True)
        for lab in (self.head, self.text):
            lab.setAlignment(Qt.AlignCenter)
            lay.addWidget(lab)
        self.b_retry = ui.button(tr("Noch einmal versuchen"), lambda: self.load(), "primary")
        lay.addWidget(self.b_retry, 0, Qt.AlignCenter)
        lay.addStretch()
        self.stack = QStackedWidget()
        self.stack.addWidget(note)
        self.box.addWidget(self.stack, 1)
        self.rest = QTimer(self, singleShot=True, interval=self.rest_time)
        self.rest.timeout.connect(self.unload)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def fit(self):
        """So vergroessern, dass die Seite den Platz fuellt und ihre Schrift nie kleiner ist als die von DartDeck."""
        if self.web:
            wide, high = self.width(), self.height()
            self.web.setZoomFactor(max(min(1.13, wide / 420), min(wide / 1240, high / 860)))

    def home(self):
        raise NotImplementedError

    def inside(self, url):
        """Gehoert die Adresse zu dieser Ansicht?"""
        return url.authority() == self.home().authority()

    def outside(self, url):
        QDesktopServices.openUrl(url)

    def new_window(self, request):
        self.outside(request.requestedUrl())

    def ready(self):
        """Die Seite ist geladen."""

    def tell(self, head, text, retry=True):
        self.head.setText(head)
        self.text.setText(text)
        self.b_retry.setVisible(retry)
        self.stack.setCurrentIndex(0)

    def build(self):
        web, widgets = engine()
        view = self

        class Page(web.QWebEnginePage):
            """Bleibt bei der eigenen Seite, alles andere oeffnet sich in einem eigenen Fenster."""

            def acceptNavigationRequest(self, url, kind, main):
                if main and url.scheme() in ("http", "https") and not view.inside(url):
                    view.outside(url)
                    return False
                return super().acceptNavigationRequest(url, kind, main)

        self.web = widgets.QWebEngineView()
        if self.store:                     # merkt sich Sprache und Ansicht
            profile = web.QWebEngineProfile(self.store, self.web)
            profile.setPersistentStoragePath(str(core.DATA / f"{self.store}-browser"))
            profile.setCachePath(str(core.DATA / f"{self.store}-browser/cache"))
        else:
            profile = web.QWebEngineProfile(self.web)
        profile.setHttpAcceptLanguage(CODE)
        page = Page(profile, self.web)
        page.setBackgroundColor(QColor(ui.BACK))
        page.newWindowRequested.connect(self.new_window)
        profile.downloadRequested.connect(self.save)
        page.loadFinished.connect(self.loaded)
        page.renderProcessTerminated.connect(lambda *_: self.loaded(False))
        look = web.QWebEngineScript()
        look.setName("dartdeck")
        look.setInjectionPoint(web.QWebEngineScript.DocumentReady)
        look.setWorldId(web.QWebEngineScript.ApplicationWorld)
        look.setSourceCode("const s = document.createElement('style'); s.textContent = `" + self.look + "`;"
                           "document.head.append(s)")
        page.scripts().insert(look)
        self.web.setPage(page)
        self.fit()
        self.web.setContextMenuPolicy(Qt.NoContextMenu)
        self.stack.addWidget(self.web)

    def load(self, again=False):
        """again = still im Hintergrund, die Meldung bleibt so lange stehen."""
        if engine() is None:
            self.tell(self.title, tr("Der eingebaute Browser fehlt. Die Seite öffnet sich deshalb in einem eigenen "
                      "Fenster."), False)
            return QDesktopServices.openUrl(self.home())
        if not self.web:
            self.build()
        if not again:
            self.tell(tr("{name} wird geladen …", name=self.title), "", False)
        self.live = True
        self.web.setUrl(self.place or self.home())

    def loaded(self, ok):
        if not self.live:
            return
        self.failed = not ok
        if ok:
            self.ready()
            self.stack.setCurrentWidget(self.web)
            if (glass := self.web.focusProxy()) and glass is not self.glass:
                self.glass = glass
                glass.installEventFilter(self)
        else:
            self.tell(self.failed_head, self.failed_text)

    def eventFilter(self, thing, e):
        """Tippt man in ein Textfeld der Seite, erfaehrt GNOME es sonst nicht, und die Bildschirmtastatur bleibt zu."""
        if thing is self.glass:
            if e.type() in (QEvent.TouchEnd, QEvent.MouseButtonRelease):
                QTimer.singleShot(60, self, self.tell_keyboard)
            elif e.type() in (QEvent.FocusIn, QEvent.FocusOut):
                self.told_text = None
        return super().eventFilter(thing, e)

    def tell_keyboard(self):
        """Qt fragt nur beim Wechsel des aktiven Elements nach Text, innerhalb der Seite wechselt es nicht. Dasselbe Element
        nimmt es erst wieder an, wenn dazwischen keines aktiv war."""
        window, text = QGuiApplication.focusWindow(), bool(self.glass.inputMethodQuery(Qt.ImEnabled))
        if window and QGuiApplication.focusObject() is self.glass and text != self.told_text:
            self.told_text = text
            window.focusObjectChanged.emit(None)
            window.focusObjectChanged.emit(self.glass)

    def unload(self):
        """Die Seite zeigt laufend Neues an; im Hintergrund soll sie waehrend eines Spiels keine Leistung kosten."""
        if self.web and not self.isVisible():
            self.place = self.web.url() if self.keep and not self.failed else None
            self.live = False
            self.web.setUrl(QUrl("about:blank"))

    def save(self, item):
        folder = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        item.setDownloadDirectory(folder)
        item.isFinishedChanged.connect(lambda: ui.tell(self.win, self.title, tr("{name} "
                                                       "gespeichert\n\nDie Datei liegt in {folder}.", name=item.downloadFileName(), folder=folder)))
        item.accept()

    def shown(self):
        self.rest.stop()
        if not self.live or self.failed:
            self.load()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.rest.start()

    def set_state(self, _state):
        """Alle 3 s: Antwortet die Seite wieder, erscheint sie von selbst."""
        if self.failed and self.isVisible() and not self.web.page().isLoading():
            self.load(again=True)


# Was die Titelleiste von DartBridge gerade zeigt. Fehlt etwas (andere Fassung), fehlt hier auch der Knopf dazu.
HEADER = """(() => { const e = i => document.getElementById(i), on = e("bridgeon"), dev = e("devbtn"), sec = e("devsec"), conn = e("conn");
return JSON.stringify({on: on ? on.checked : null, wait: !!(on && on.disabled), lost: !!(conn && conn.classList.contains("off")),
 system: dev && sec && typeof toggleDev === "function" && dev.style.display !== "none" ? sec.style.display !== "none" : null,
 help: e("helpbtn") ? e("helpbtn").href : ""}) })()"""


class DartBridge(Site):
    title, icon, store, look = "DartBridge", "bridge", "dartbridge", LOOK
    failed_head = tr("DartBridge antwortet nicht")
    failed_text = tr("Nach dem Einschalten dauert es einen Moment. Bleibt es dabei, "
                     "öffne „Einstellungen → System → Einrichtung öffnen“.")

    def __init__(self, win):
        super().__init__(win)
        self.told, self.help = False, ""
        self.b_on = ui.button("", lambda: self.press("document.getElementById('bridgeon').click()"))
        self.b_system = ui.button(tr("System"), lambda: self.press("toggleDev()"))
        self.b_help = ui.button(tr("Anleitung"), lambda: self.outside(QUrl(self.help)))
        self.b_help.setAccessibleName(tr("Anleitung zu DartBridge"))
        for b in (self.b_on, self.b_system):
            b.setCheckable(True)
        for b in (self.b_on, self.b_system, self.b_help):
            b.setFocusPolicy(Qt.TabFocus)      # sonst bleibt nach dem Tippen ein gruener Rahmen wie bei „an“
            self.add_top(b)
        self.watch = QTimer(self, interval=1000)
        self.watch.timeout.connect(self.look_header)
        self.show_header(None)

    def press(self, script):
        """Knopf der Kopfleiste: loest dasselbe auf der Seite aus; gezeigt wird, was die Seite daraus macht."""
        self.web.page().runJavaScript(script)
        self.look_header()

    def look_header(self):
        if self.web and self.live and self.isVisible() and self.stack.currentWidget() is self.web:
            self.web.page().runJavaScript(HEADER, self.show_header)
        else:
            self.show_header(None)

    def show_header(self, answer):
        s = json.loads(answer) if answer else {}
        on, system, self.help = s.get("on"), s.get("system"), s.get("help", "")
        if s.get("lost"):                      # Verbindung weg: Die Seite zeigt nur noch den letzten Stand
            on = system = None
        self.b_on.setVisible(on is not None)
        self.b_on.setChecked(bool(on))
        if self.width() < 700:                 # sonst fehlt der Platz fuer die Ueberschrift
            self.b_on.setText(tr("An") if on else tr("Aus"))
        else:
            self.b_on.setText(tr("Eingeschaltet") if on else tr("Ausgeschaltet"))
        self.b_on.setAccessibleName(tr("DartBridge ein- oder ausschalten"))
        self.b_on.setEnabled(not s.get("wait"))
        self.b_system.setVisible(system is not None)
        self.b_system.setChecked(bool(system))
        self.b_help.setVisible(bool(self.help))

    def shown(self):
        super().shown()
        self.look_header()
        self.watch.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.watch.stop()

    def loaded(self, ok):
        super().loaded(ok)
        self.look_header()

    def home(self):
        return QUrl(self.cfg.dartbridge)

    def outside(self, url):
        if url.host() == self.home().host():
            self.win.open_autodarts(url.toString())            # die Einrichtung des Boards auf diesem Rechner
        else:
            super().outside(url)

    def ready(self):
        if not self.told and CODE in ("de", "en"):      # die Seite merkt es sich und laedt sich neu
            self.told = True
            self.web.page().runJavaScript(f"if (LANG !== '{CODE}') setLang('{CODE}')")


class Guide(Site):
    """Anleitung zu DartDeck; sie liegt dem Programm bei und braucht kein Internet."""
    title, icon, look, keep = tr("Anleitung"), "book", SCROLL + """
.page { max-width: none; margin: 0; padding: 0 } nav { padding-top: 0 }
nav :focus-visible { outline-offset: -3px }
@media (min-width: 861px) { main { padding-top: 0 } }""", True

    def home(self):
        page = GUIDE / f"{CODE}.html"
        return QUrl.fromLocalFile(str(page if page.exists() else GUIDE / "en.html"))
