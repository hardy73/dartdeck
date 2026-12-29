"""Ansicht „DartBridge“: ihre Oberflaeche direkt im Hauptfenster."""
from PySide6.QtCore import QLocale, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from . import core, ui

REST = 60_000                              # so lange nach dem Verlassen bleibt die Seite geladen (ms)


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
        self.b_retry = ui.button("Noch einmal versuchen", lambda: self.load(), "primary")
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
        profile.setHttpAcceptLanguage(",".join(QLocale.system().uiLanguages()))
        page = Page(profile, self.web)
        page.setBackgroundColor(QColor(ui.BACK))
        page.newWindowRequested.connect(lambda r: outside(r.requestedUrl()))
        profile.downloadRequested.connect(self.save)
        page.loadFinished.connect(self.loaded)
        page.renderProcessTerminated.connect(lambda *_: self.loaded(False))
        self.web.setPage(page)
        self.web.setContextMenuPolicy(Qt.NoContextMenu)
        self.stack.addWidget(self.web)

    def load(self, again=False):
        """again = still im Hintergrund, die Meldung bleibt so lange stehen."""
        if engine() is None:
            self.tell("DartBridge", "Der eingebaute Browser fehlt. DartBridge öffnet sich deshalb in einem eigenen "
                      "Fenster.", False)
            return QDesktopServices.openUrl(QUrl(self.cfg.dartbridge))
        if not self.web:
            self.build()
        if not again:
            self.tell("DartBridge wird geladen …", "", False)
        self.live = True
        self.web.setUrl(QUrl(self.cfg.dartbridge))

    def loaded(self, ok):
        if not self.live:
            return
        self.failed = not ok
        if ok:
            self.stack.setCurrentWidget(self.web)
        else:
            self.tell("DartBridge antwortet nicht", "Nach dem Einschalten dauert es einen Moment. Bleibt es dabei, "
                      "öffne „Einstellungen → System → Einrichtung öffnen“.")

    def unload(self):
        """Die Seite zeigt laufend Neues an; im Hintergrund soll sie waehrend eines Spiels keine Leistung kosten."""
        if self.web and not self.isVisible():
            self.live = False
            self.web.setUrl(QUrl("about:blank"))

    def save(self, item):
        folder = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        item.setDownloadDirectory(folder)
        item.isFinishedChanged.connect(lambda: ui.tell(self.win, "DartBridge", f"{item.downloadFileName()} "
                                                       f"gespeichert\n\nDie Datei liegt in {folder}."))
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
