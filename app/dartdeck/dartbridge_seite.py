"""Ansicht „DartBridge“: ihre Oberflaeche direkt im Hauptfenster."""
from PySide6.QtCore import QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from . import core, ui
from .sprache import CODE, tr

REST = 60_000                              # so lange nach dem Verlassen bleibt die Seite geladen (ms)

# Farben, Ecken und Raender wie in DartDeck; die Seite nutzt die ganze Breite statt hoechstens 1200 Punkte
LOOK = """:root { --bg: %s; --card: #1a2029; --line: #2a3441; --text: #e8edf3; --mute: #9aa7b5; --acc: %s }
header { padding: 16px 24px }
body:not(.bdwin) main { max-width: none; padding: 16px 24px }
@media (min-width: 1040px) { body:not(.bdwin) main { grid-template-columns: repeat(3, minmax(0, 1fr)) } }
section { border-radius: 16px }
button { background: #263140; border-radius: 10px }
.slot { background: #263140 }
input[type=text], input[type=number], select, textarea { background: #0b0e13; border-radius: 10px }
body:not(.bdwin) .boardwrap:not(.big), body:not(.bdwin) .boardwrap:not(.big) #board { max-width: min(600px, max(380px, 62vh)) }
::-webkit-scrollbar { width: 14px; height: 14px }
::-webkit-scrollbar-thumb { background: #364252; border: 4px solid var(--bg); border-radius: 7px }
::-webkit-scrollbar-track, ::-webkit-scrollbar-corner { background: var(--bg) }""" % (ui.BACK, ui.GREEN)


def engine():
    """Das Modul mit dem eingebauten Browser, None = fehlt. Erst beim ersten Oeffnen geladen, es ist gross."""
    try:
        from PySide6 import QtWebEngineCore, QtWebEngineWidgets
        return QtWebEngineCore, QtWebEngineWidgets
    except ImportError:
        return None


class DartBridge(ui.View):
    title, icon = "DartBridge", "bridge"
    dim = 0                                # die Seite deckt den Hintergrund ohnehin ab

    def __init__(self, win):
        super().__init__(win, "DartBridge")
        self.web, self.failed, self.live = None, False, False
        self.box.setContentsMargins(0, 0, 0, 0)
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
        self.top_row(False)
        self.rest = QTimer(self, singleShot=True, interval=REST)
        self.rest.timeout.connect(self.unload)

    def top_row(self, on):
        for i in range(self.top.count()):
            if w := self.top.itemAt(i).widget():
                w.setVisible(on)

    def resizeEvent(self, e):
        QWidget.resizeEvent(self, e)       # ohne die Raender der anderen Ansichten
        self.fit()

    def fit(self):
        """So vergroessern, dass die Seite den Platz fuellt und ihre Schrift nie kleiner ist als die von DartDeck."""
        if self.web:
            wide, high = self.width(), self.height()
            self.web.setZoomFactor(max(min(1.13, wide / 420), min(wide / 1240, high / 860)))

    def tell(self, head, text, retry=True):
        self.head.setText(head)
        self.text.setText(text)
        self.b_retry.setVisible(retry)
        self.stack.setCurrentIndex(0)

    def build(self):
        web, widgets = engine()

        class Page(web.QWebEnginePage):
            """Bleibt bei DartBridge, alles andere oeffnet sich in einem eigenen Fenster."""

            def acceptNavigationRequest(self, url, kind, main):
                if main and url.scheme() in ("http", "https") and url.authority() != home.authority():
                    outside(url)
                    return False
                return super().acceptNavigationRequest(url, kind, main)

        def outside(url):
            if url.host() == home.host() and url.authority() != home.authority():
                self.win.open_autodarts(url.toString())        # die Einrichtung des Boards auf diesem Rechner
            else:
                QDesktopServices.openUrl(url)

        home = QUrl(self.cfg.dartbridge)
        self.web = widgets.QWebEngineView()
        profile = web.QWebEngineProfile("dartbridge", self.web)        # merkt sich Sprache und Ansicht
        profile.setPersistentStoragePath(str(core.DATA / "dartbridge-browser"))
        profile.setCachePath(str(core.DATA / "dartbridge-browser/cache"))
        profile.setHttpAcceptLanguage(CODE)
        page = Page(profile, self.web)
        page.setBackgroundColor(QColor(ui.BACK))
        page.newWindowRequested.connect(lambda r: outside(r.requestedUrl()))
        profile.downloadRequested.connect(self.save)
        page.loadFinished.connect(self.loaded)
        page.renderProcessTerminated.connect(lambda *_: self.loaded(False))
        look = web.QWebEngineScript()
        look.setName("dartdeck")
        look.setInjectionPoint(web.QWebEngineScript.DocumentReady)
        look.setWorldId(web.QWebEngineScript.ApplicationWorld)
        look.setSourceCode("const s = document.createElement('style'); s.textContent = `" + LOOK + "`;"
                           "document.head.append(s)")
        page.scripts().insert(look)
        self.web.setPage(page)
        self.fit()
        self.web.setContextMenuPolicy(Qt.NoContextMenu)
        self.stack.addWidget(self.web)

    def load(self, again=False):
        """again = still im Hintergrund, die Meldung bleibt so lange stehen."""
        if engine() is None:
            self.tell("DartBridge", tr("Der eingebaute Browser fehlt. DartBridge öffnet sich deshalb in einem eigenen "
                      "Fenster."), False)
            return QDesktopServices.openUrl(QUrl(self.cfg.dartbridge))
        if not self.web:
            self.build()
        if not again:
            self.tell(tr("DartBridge wird geladen …"), "", False)
        self.live = True
        self.web.setUrl(QUrl(self.cfg.dartbridge))

    def loaded(self, ok):
        if not self.live:
            return
        self.failed = not ok
        if ok and self.cfg.language and self.cfg.dartbridge_language != self.cfg.language:
            self.cfg.dartbridge_language = self.cfg.language
            self.cfg.save()
            if CODE in ("de", "en"):           # die Seite merkt es sich und laedt sich neu
                self.web.page().runJavaScript(f"if (LANG !== '{CODE}') setLang('{CODE}')")
        if ok:
            self.stack.setCurrentWidget(self.web)
        else:
            self.tell(tr("DartBridge antwortet nicht"), tr("Nach dem Einschalten dauert es einen Moment. Bleibt es dabei, "
                      "öffne „Einstellungen → System → Einrichtung öffnen“."))

    def unload(self):
        """Die Seite zeigt laufend Neues an; im Hintergrund soll sie waehrend eines Spiels keine Leistung kosten."""
        if self.web and not self.isVisible():
            self.live = False
            self.web.setUrl(QUrl("about:blank"))

    def save(self, item):
        folder = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        item.setDownloadDirectory(folder)
        item.isFinishedChanged.connect(lambda: ui.tell(self.win, "DartBridge", tr("{name} "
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
        """Alle 3 s: Antwortet DartBridge wieder, erscheint die Seite von selbst."""
        if self.failed and self.isVisible() and not self.web.page().isLoading():
            self.load(again=True)
