// Android-Fenster: DartDeck ist fuer Waydroid der Wayland-Server und zeigt dessen Bild samt eigenen Knoepfen.
import QtQuick
import QtQuick.Effects
import QtQuick.Window
import QtWayland.Compositor
import QtWayland.Compositor.XdgShell

WaylandCompositor {
    id: root
    socketName: "dartdeck-0"

    property size android: Qt.size(1920, 1080)      // Aufloesung von Android; das Fenster skaliert nur
    property bool fullscreen: true
    property bool loading: true
    property string text: ""
    property real fraction: -1
    property string notice: ""
    property bool picture: false                    // Android hat ein Fenster geoeffnet
    property var top: null
    property string remote: ""                      // Schritt der Fernsteuerung; leer = der Benutzer bedient Android
    property bool remoteHelp: false                 // „Selbst bedienen“ anbieten
    property bool handed: false                     // Benutzer hat voruebergehend uebernommen
    readonly property bool locked: remote !== "" && !handed
    property int volume: -1                             // Prozent; -1 = laesst sich nicht stellen
    signal volumeWanted(int percent)
    property real solid: 1                          // Deckkraft des offenen Menues; Schrift und Linien bleiben voll
    property real grow: 1                           // Schriftvergroesserung von Fedora, Chromium macht sie auch mit
    property string keyboardLayout: ""              // leer = amerikanisch
    property string keyboardVariant: ""

    property var words: ({})                        // Uebersetzungen {deutsch: ...}, siehe sprache.py

    function tr(text) { return words[text] || text }

    // Autodarts ueber DartBridge: Das kennt Quelle, Adresse und Zustand, auch wenn Autodarts woanders laeuft
    property string bridge: ""                      // Adresse von DartBridge
    property var board: null                        // {status, running, event, link}, null = Autodarts ist nicht die Quelle
    property bool boardGone: false                  // DartBridge antwortet nicht mehr
    property string work: ""                        // laufender Befehl: reset | calibrate | start
    property string said: ""                        // sein Ergebnis, kurz zu lesen
    readonly property var tone: toneOf(board, boardGone, work)

    // Farbe der Lasche wie die Statusanzeige in Autodarts (autodarts_brett.py); "" = bereit, dann bleibt sie grau
    function toneOf(b, gone, work) {
        const make = (text, color, blink) => ({ text: text, color: color || "", blink: !!blink })
        if (!b) return make("")
        const status = String(b.status || ""), link = String(b.link || "")
        if (gone) return make(root.tr("DartBridge antwortet nicht"), "#e5484d")
        if (/nicht erreichbar/i.test(link)) return make(root.tr("Autodarts antwortet nicht"), "#e5484d")
        if (work === "calibrate" || /^calib/i.test(status)) return make(root.tr("Kalibriert …"), "#a070f0", true)
        if (!link.startsWith("verbunden") || /^start/i.test(status)) return make(root.tr("Board startet"), "#2a6cf0", true)
        if (/^stopping/i.test(status)) return make(root.tr("Board hält an"), "#2a6cf0", true)
        if (/^(offline|error)/i.test(status)) return make(root.tr("Board antwortet nicht"), "#e5484d")
        if (!b.running || /^stopped/i.test(status)) return make(root.tr("Board angehalten"), "#f07a1a")
        if (/takeout/i.test(status)) return make(root.tr("Pfeile ziehen"), "#ffc21a")
        return make(root.tr("Autodarts bereit"))
    }
    function call(method, path, wait, done) {       // done(Antwort) oder done(null)
        const r = new XMLHttpRequest(), late = wait + Date.now()
        r.onreadystatechange = () => {
            if (r.readyState !== XMLHttpRequest.DONE) return
            let answer = null
            try { if (r.status === 200) answer = JSON.parse(r.responseText) } catch (e) {}
            done(answer)
        }
        r.open(method, root.bridge.replace(/\/$/, "") + path)
        r.send()
        return { stale: () => Date.now() > late, stop: () => r.abort() }
    }
    property var asking: null
    property int misses: 0
    property string oldEvent: ""                    // Ereignis vor dem Befehl, also nicht sein Ergebnis
    function look() {
        if (asking) {
            if (!asking.stale()) return
            asking.stop()
        }
        asking = call("GET", "/api/status?part=inputs", 5000, (answer) => {
            asking = null
            const inputs = answer ? answer.inputs || {} : null
            misses = inputs ? 0 : misses + 1
            boardGone = misses > 2                  // ein Aussetzer ist noch keine Stoerung
            if (inputs) board = inputs.source === "autodarts" && inputs.board && "link" in inputs.board ? inputs.board : null
            if (board && board.event !== oldEvent) oldEvent = ""       // ab jetzt zaehlt jedes Ereignis
            if (work === "calibrate" && calibrated.running && board && oldEvent === "" && /calib/i.test(board.event))
                finish(!/fail/i.test(board.event))
        })
    }
    function run(what) {
        work = what; said = ""; oldEvent = board ? String(board.event || "") : ""
        call("POST", "/api/autodarts/" + what, 60000, (answer) => {
            // Kalibrieren dauert manchmal laenger, als DartBridge wartet; dann kommt das Ergebnis mit dem Zustand
            if (what === "calibrate" && answer && !answer.ok && answer.unconfirmed) return calibrated.restart()
            finish(!!answer && answer.ok === true && !/fail/i.test(String(answer.reaction || "")))
        })
    }
    function finish(ok) {
        calibrated.stop()
        said = !ok ? root.tr("Hat nicht geklappt") : work === "calibrate" ? root.tr("Kalibriert")
                   : work === "reset" ? root.tr("Zurückgesetzt") : ""
        work = ""
        saidTimer.restart(); look()
    }
    Timer { id: calibrated; interval: 40000; onTriggered: root.finish(false) }
    Timer { id: saidTimer; interval: 3000; onTriggered: root.said = "" }
    Timer { interval: 1000; repeat: true; triggeredOnStart: true
        running: win.visible && !root.loading && root.bridge !== ""; onTriggered: root.look() }

    signal closeRequested()
    property bool pub: false                       // Kneipenmodus: ohne „Fenster“
    signal diagnoseRequested()
    signal modeChanged(bool full)

    onRemoteChanged: if (remote === "") { handed = false; remoteHelp = false }
    onCreatedChanged: if (created) {
        defaultSeat.keymap.layout = keyboardLayout
        defaultSeat.keymap.variant = keyboardVariant
    }
    onAndroidChanged: if (top) resize(top)

    function present() {
        if (!win.visible) {            // sonst uebernimmt der Fenstermodus die Groesse des letzten Vollbilds
            win.visibility = Window.Hidden
            win.width = 1280; win.height = 720
        }
        if (fullscreen) win.showFullScreen(); else win.showNormal()
        win.raise(); win.requestActivate()
    }
    function toggle() {
        fullscreen = !fullscreen; present(); modeChanged(fullscreen)
    }
    function back() { defaultSeat.sendKeyEvent(Qt.Key_Back, true); defaultSeat.sendKeyEvent(Qt.Key_Back, false) }
    function closeAndroid() { if (top) top.sendClose() }      // Waydroid beendet damit die offenen Apps
    function notify(t) { notice = t; noticeTimer.restart() }

    // Waydroid legt sein Touchgeraet bei jeder Groessenmeldung neu an, auch bei gleicher Groesse; bei mehreren
    // kurz nacheinander meldet Android es doppelt an und verliert Beruehrungen. Darum kommt die Groesse nur einmal,
    // danach 0x0 ("bleibt so"). Qt wiederholt bei jedem Fokuswechsel die zuletzt gesendete Meldung, also auch 0x0.
    function resize(toplevel) { toplevel.sendMaximized(android); keep(toplevel) }
    function keep(toplevel) { toplevel.sendConfigure(Qt.size(0, 0), [XdgToplevel.MaximizedState]) }

    // Qt teilt Groesse und Lage jedes Bildes durch die Skalierung des Bildschirms (z. B. 1,25), Beruehrungen aber nicht.
    // Hier bleibt ein Punkt von Android ein Punkt; erst "scene" passt alles ins Fenster ein.
    function unscale(item) {
        if (!(item instanceof WaylandQuickItem) || item.objectName === "unscaled") return
        item.objectName = "unscaled"
        const ratio = win.Screen.devicePixelRatio
        let x = Math.round(item.x * ratio), y = Math.round(item.y * ratio)
        const fit = () => {
            const size = item.surface ? item.surface.destinationSize : null
            if (size && size.width > 0 && size.height > 0) { item.width = size.width; item.height = size.height }
            item.x = x; item.y = y
        }
        const watch = () => {
            if (item.surface) item.surface.subsurfacePositionChanged.connect(p => { x = p.x; y = p.y; fit() })
            fit()
        }
        const inner = () => { for (let i = 0; i < item.children.length; i++) unscale(item.children[i]) }
        for (const changed of [item.widthChanged, item.heightChanged, item.xChanged, item.yChanged]) changed.connect(fit)
        item.surfaceChanged.connect(watch)
        item.childrenChanged.connect(inner)
        watch(); inner()
    }

    function drop(index) {
        surfaces.remove(index)
        if (surfaces.count === 0) { picture = false; top = null }
    }

    WaylandOutput { sizeFollowsWindow: true; window: win }

    XdgShell {
        onToplevelCreated: (toplevel, xdgSurface) => {
            root.resize(toplevel)
            toplevel.setMaximized.connect(() => root.keep(toplevel))
            surfaces.append({ xdg: xdgSurface })
            root.top = toplevel
            root.picture = true
        }
    }
    ListModel { id: surfaces; dynamicRoles: true }

    property var content: Window {
        id: win
        width: 1280; height: 720
        minimumWidth: 480; minimumHeight: 320
        color: root.loading ? "#0b0e13" : "black"
        title: "DartDeck"
        onClosing: (e) => { e.accepted = false; root.closeRequested() }

        Shortcut { sequence: "F11"; context: Qt.ApplicationShortcut; enabled: win.visible && !root.pub; onActivated: root.toggle() }
        Shortcut { sequence: "Ctrl+Q"; onActivated: root.closeRequested() }
        Shortcut { sequence: "F12"; onActivated: root.diagnoseRequested() }

        Item {
            id: scene
            objectName: "scene"                    // player.py sucht sie
            visible: !root.loading
            enabled: !root.locked                   // nimmt Android Maus, Finger und Tastatur weg
            width: root.android.width; height: root.android.height
            anchors.centerIn: parent
            scale: Math.min(win.width / width, win.height / height)
            Repeater {
                model: surfaces
                WaylandQuickItem {
                    surface: model.xdg ? model.xdg.surface : null
                    focusOnClick: true
                    touchEventsEnabled: true
                    smooth: true
                    Component.onCompleted: { root.unscale(this); takeFocus() }
                    onVisibleChanged: if (visible) takeFocus()
                    onEnabledChanged: if (enabled) takeFocus()
                    onSurfaceDestroyed: root.drop(index)
                }
            }
        }

        Column {
            visible: root.loading
            anchors.centerIn: parent
            spacing: 30
            Canvas {
                id: ring
                width: 96; height: 96
                anchors.horizontalCenter: parent.horizontalCenter
                property real start: 0
                property real part: root.fraction
                onStartChanged: requestPaint()
                onPartChanged: requestPaint()
                NumberAnimation on start { running: (root.loading || root.remote !== "") && win.visible; loops: Animation.Infinite
                    from: 0; to: 2 * Math.PI; duration: 1600 }
                onPaint: {
                    const c = getContext("2d"); c.reset(); c.lineWidth = 8; c.lineCap = "round"
                    c.strokeStyle = "#263140"; c.beginPath(); c.arc(48, 48, 43, 0, 2 * Math.PI); c.stroke()
                    const a = part >= 0 ? -Math.PI / 2 : start
                    c.strokeStyle = "#4cc38a"; c.beginPath()
                    c.arc(48, 48, 43, a, a + (part >= 0 ? 2 * Math.PI * part : Math.PI / 2)); c.stroke()
                }
            }
            Text {
                width: Math.min(win.width - 40, 900)
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; textFormat: Text.PlainText
                color: "white"; font.pixelSize: 23
                text: root.text + (root.fraction >= 0 ? "  " + Math.round(root.fraction * 100) + " %" : "")
            }
        }

        Rectangle {
            visible: root.notice !== ""
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 30 }
            width: Math.min(720, win.width - 40); height: banner.implicitHeight + 28
            radius: 10; color: "#7a4b00"
            Text { id: banner; anchors { fill: parent; margins: 14 } wrapMode: Text.Wrap; textFormat: Text.PlainText
                horizontalAlignment: Text.AlignHCenter; color: "white"; font.pixelSize: 17; text: root.notice }
            Timer { id: noticeTimer; interval: 12000; onTriggered: root.notice = "" }
        }

        // Fernsteuerung: DartDeck bedient Android, der Benutzer soll nicht dazwischenklicken
        Rectangle {
            anchors.fill: parent
            visible: root.locked && !root.loading
            color: "#59000000"
            border { width: 6; color: "#4cc38a" }
            MouseArea {
                anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons
                cursorShape: Qt.BusyCursor
                onPressed: flash.restart()
                onWheel: (w) => { w.accepted = true }
            }
            Rectangle {                             // pulsierender Rahmen: es passiert noch etwas
                anchors.fill: parent; color: "transparent"
                border { width: 6; color: "#0b0e13" }
                SequentialAnimation on opacity { running: root.locked && win.visible; loops: Animation.Infinite
                    NumberAnimation { from: 0; to: 0.75; duration: 900; easing.type: Easing.InOutSine }
                    NumberAnimation { from: 0.75; to: 0; duration: 900; easing.type: Easing.InOutSine } }
            }
        }
        Rectangle {
            id: panel
            property int seconds: 0
            visible: root.remote !== "" && !root.loading
            onVisibleChanged: seconds = 0
            anchors.horizontalCenter: parent.horizontalCenter
            y: root.handed ? 16 : parent.height - height - 26       // Rueckfragen des Play Store stehen unten
            width: Math.min(root.handed ? 700 : 820, win.width - 40); height: Math.max(row.implicitHeight, 72) + 32
            radius: 14; color: "#f2141922"
            border { width: 2; color: root.handed ? "#e0a030" : "#4cc38a" }
            SequentialAnimation {
                id: flash
                NumberAnimation { target: panel; property: "scale"; to: 1.05; duration: 90 }
                NumberAnimation { target: panel; property: "scale"; to: 1; duration: 160 }
            }
            Timer { interval: 1000; repeat: true; running: panel.visible; onTriggered: panel.seconds++ }
            MouseArea { anchors.fill: parent }      // auch hier nichts zu Android durchlassen
            Row {
                id: row
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 20 }
                spacing: 20
                Canvas {
                    id: spinner
                    width: 56; height: 56; anchors.verticalCenter: parent.verticalCenter
                    rotation: ring.start * 180 / Math.PI
                    onPaint: {
                        const c = getContext("2d"); c.reset(); c.lineWidth = 6; c.lineCap = "round"
                        c.strokeStyle = "#263140"; c.beginPath(); c.arc(28, 28, 24, 0, 2 * Math.PI); c.stroke()
                        c.strokeStyle = "#4cc38a"; c.beginPath(); c.arc(28, 28, 24, 0, Math.PI / 2); c.stroke()
                    }
                }
                Column {
                    width: row.width - spinner.width - buttons.width - 40
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 5
                    Text {
                        width: parent.width; wrapMode: Text.Wrap; color: "white"; font { pixelSize: 19; bold: true }
                        text: root.handed ? root.tr("Du bedienst Android gerade selbst")
                                          : "Android wird ferngesteuert – bitte nichts anklicken"
                    }
                    Text {
                        width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText
                        color: "#e8edf3"; font.pixelSize: 16; text: root.handed ? root.tr("DartDeck wartet solange und macht danach von selbst weiter.")
                                          : root.remote
                    }
                    Text {
                        color: "#9aa7b5"; font.pixelSize: 14
                        text: root.tr("Läuft seit {time} Minuten").replace("{time}", Math.floor(panel.seconds / 60) + ":"
                              + String(panel.seconds % 60).padStart(2, "0"))
                    }
                }
                Column {
                    id: buttons
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8
                    PanelButton { visible: root.remoteHelp; text: root.handed ? root.tr("Wieder sperren") : root.tr("Selbst bedienen")
                        onClicked: root.handed = !root.handed }
                    PanelButton { text: root.tr("Abbrechen"); onClicked: root.closeRequested() }
                }
            }
        }
        component PanelButton: Rectangle {
            id: pb
            property alias text: caption.text
            signal clicked()
            width: 156; height: 38; radius: 8
            color: pbArea.containsMouse ? "#364252" : "#263140"
            Accessible.role: Accessible.Button
            Accessible.name: text
            Accessible.onPressAction: clicked()
            Text { id: caption; anchors.centerIn: parent; color: "#e8edf3"; font.pixelSize: 15 }
            MouseArea { id: pbArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: pb.clicked() }
        }

        // Menue am rechten Rand zum Herausziehen oder Antippen, gleich wie in autodarts_fenster/content.js
        component Lines: Canvas {
            property var lines: []
            property string ink: "#e8edf3"
            onInkChanged: requestPaint()
            width: 26 * root.grow; height: width; scale: 1 / root.grow      // sonst unscharf
            onWidthChanged: requestPaint()
            onLinesChanged: requestPaint()
            onPaint: {
                const c = getContext("2d"); c.reset(); c.scale(root.grow, root.grow)
                c.strokeStyle = ink; c.lineWidth = 3; c.lineCap = "round"; c.lineJoin = "round"
                for (const l of lines) {
                    c.beginPath(); c.moveTo(l[0], l[1])
                    for (let i = 2; i < l.length; i += 2) c.lineTo(l[i], l[i + 1])
                    c.stroke()
                }
            }
        }
        component Entry: Rectangle {
            id: entry
            property string text: ""
            property var lines: []
            property color fill: "#263140"
            readonly property bool inner: width < menu.wide - 24     // im Rahmen: Texte stehen trotzdem untereinander
            signal clicked()
            width: menu.wide - 24; height: 60; radius: 12; opacity: enabled ? 1 : 0.45
            color: menu.veil(press.pressed ? Qt.lighter(fill, 1.3) : fill)
            Accessible.role: Accessible.Button
            Accessible.name: text
            Accessible.onPressAction: clicked()
            Item {
                x: entry.inner ? 12 : 16; width: 26; height: parent.height
                Lines { anchors.centerIn: parent; lines: entry.lines }
            }
            Text { x: entry.inner ? 46 : 56; anchors.verticalCenter: parent.verticalCenter; text: entry.text; color: "#e8edf3"
                style: menu.outline; styleColor: "#a0000000"
                font { family: "sans-serif"; pixelSize: 18; weight: Font.DemiBold } }
            MouseArea { id: press; anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                onClicked: { menuTimer.restart(); entry.clicked() } }
        }
        component VolumeSlider: Rectangle {             // Lautstaerke von Android; das ganze Feld ist der Regler
            id: slider
            property int value: Math.max(0, root.volume)
            readonly property int shown: hold.pressed ? hold.want : value
            width: menu.wide - 24; height: 60; radius: 12; color: menu.veil("#263140")
            enabled: root.volume >= 0 && !root.loading
            opacity: enabled ? 1 : 0.45
            Accessible.role: Accessible.Slider
            Accessible.name: root.tr("Lautstärke")
            Item {
                width: parent.width * slider.shown / 100; height: parent.height; clip: true
                Rectangle { width: slider.width; height: slider.height; radius: 12; color: menu.veil("#2c7a57") }
            }
            Item {
                x: 16; width: 26; height: parent.height
                Lines { anchors.centerIn: parent; lines: [[3, 10, 7, 10, 13, 5, 13, 21, 7, 16, 3, 16, 3, 10],
                    [17.5, 9.5, 19, 13, 17.5, 16.5], [20.5, 6, 23.5, 13, 20.5, 20]] }
            }
            Text { x: 56; anchors.verticalCenter: parent.verticalCenter; color: "#e8edf3"
                text: slider.enabled ? slider.shown + " %" : root.tr("Lautstärke")
                style: menu.outline; styleColor: "#a0000000"
                font { family: "sans-serif"; pixelSize: 18; weight: Font.DemiBold } }
            MouseArea {
                id: hold
                property int want: 0
                anchors.fill: parent; cursorShape: Qt.PointingHandCursor; preventStealing: true
                function move(mouse, first) {
                    const now = Math.round(Math.max(0, Math.min(1, (mouse.x - 12) / (width - 24))) * 100)
                    menuTimer.restart()
                    if (now === want && !first) return
                    want = now
                    root.volume = now                   // sonst springt der Regler beim Loslassen kurz zurueck
                    root.volumeWanted(now)
                }
                onPressed: (m) => move(m, true)
                onPositionChanged: (m) => move(m, false)
            }
        }
        component FramePart: Item {                     // Stueck eines Rahmens: Oben bleibt eine Luecke fuer die Ueberschrift
            id: part
            property color ink
            clip: true
            Rectangle { x: -part.x; y: 10 - part.y; width: part.parent.width; height: part.parent.height - 10; radius: 14
                color: "transparent"; border { width: 2; color: part.ink } }
        }
        MouseArea {                                     // ein Tipp daneben schliesst das Menue
            anchors.fill: parent; visible: menu.open
            onPressed: menu.open = false
        }
        Item {
            id: menu
            readonly property int wide: 236
            property bool open: false
            property real drag: 0
            readonly property int outline: root.solid < 1 ? Text.Raised : Text.Normal      // Schrift lesbar halten
            function veil(c) { return Qt.alpha(c, root.solid) }
            readonly property real out: Math.max(0, Math.min(wide, (open ? wide : 0) - drag))     // so weit ist es draussen
            property real shown: out
            Behavior on shown { enabled: !grip.pressed; NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
            width: 36 + shown; height: Math.max(72, panelBox.height)
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            scale: Math.min(root.grow, (win.height - 16) / height); transformOrigin: Item.Right     // passt auch in kleine Fenster
            onOpenChanged: { calibrate.sure = false; if (open && !root.loading) root.volumeWanted(-1) }     // nur nachsehen
            Timer { id: menuTimer; interval: 10000; running: menu.open
                onTriggered: if (root.work) restart(); else menu.open = false }
            // Ein offenes Menue behaelt seine Form, sonst rutscht „Beenden“ unter den Finger
            property bool hasBoard: false
            readonly property bool wantsBoard: !!root.board
            onWantsBoardChanged: if (!open) hasBoard = wantsBoard
            onShownChanged: if (shown === 0) hasBoard = wantsBoard
            Connections { target: win; function onVisibleChanged() { menu.open = false } }

            RectangularShadow { anchors.fill: gripPlate; blur: 12; color: "#88000000"; radius: 16; opacity: gripPlate.opacity
                visible: !menu.open || root.solid === 1 }       // schiene sonst durch
            Rectangle {
                id: gripPlate
                width: 36; height: 72; anchors.verticalCenter: parent.verticalCenter
                readonly property bool lit: root.tone.color !== "" && !(root.tone.blink && blink.off)
                readonly property color fill: lit ? root.tone.color : "#263140"
                color: menu.open ? menu.veil(fill) : fill; topLeftRadius: 16; bottomLeftRadius: 16
                opacity: menu.open ? 1 : 0.55
                Timer { id: blink; property bool off: false; interval: 500; repeat: true
                    running: root.tone.blink && win.visible; onTriggered: off = !off; onRunningChanged: off = false }
                Accessible.role: Accessible.Button
                Accessible.name: root.tr("Menü")
                Accessible.onPressAction: menu.open = !menu.open
                Lines { anchors.centerIn: parent; rotation: menu.open ? 180 : 0; lines: [[16, 5, 8, 13, 16, 21]]
                    ink: gripPlate.lit && /^#f/.test(root.tone.color) ? "#141922" : "#e8edf3" }     // auf Gelb und Orange dunkel
                MouseArea {
                    id: grip
                    property real from: 0
                    property bool moved: false
                    anchors.fill: parent; cursorShape: Qt.PointingHandCursor; preventStealing: true
                    // der Griff wandert mit: Weg im Fenster messen
                    function at(mouse) { return mapToItem(win.contentItem, mouse.x, mouse.y).x / menu.scale }
                    onPressed: (m) => { from = at(m); moved = false }
                    onPositionChanged: (m) => {
                        if (Math.abs(at(m) - from) > 8) moved = true
                        if (moved) menu.drag = at(m) - from
                    }
                    onReleased: (m) => {
                        const way = at(m) - from
                        menu.open = !moved ? !menu.open : menu.open ? way < 40 : way < -40
                        menu.drag = 0
                    }
                    onCanceled: menu.drag = 0
                }
            }
            Item {
                x: 36; width: menu.shown; height: parent.height; clip: menu.shown < menu.wide
                visible: menu.shown > 0
                RectangularShadow { anchors.fill: panelBox; blur: 12; color: "#88000000"; radius: 18; visible: root.solid === 1 }
                Rectangle {
                    id: panelBox
                    width: menu.wide; height: entries.height + 24; anchors.verticalCenter: parent.verticalCenter
                    color: menu.veil("#141922"); topLeftRadius: 18; bottomLeftRadius: 18
                    MouseArea { anchors.fill: parent }  // nichts zu Android durchlassen
                    Column {
                        id: entries
                        x: 12; y: 12; spacing: 10
                        Item {                          // alles von Autodarts in einem Rahmen in der Farbe der Lasche
                            id: group
                            readonly property color ink: root.tone.color || "#56677b"
                            readonly property real gap: (width - title.width) / 2 - 7
                            visible: menu.hasBoard; width: menu.wide - 24; height: inside.y + inside.height + 10
                            FramePart { width: group.gap; height: 24; ink: group.ink }
                            FramePart { x: group.width - group.gap; width: group.gap; height: 24; ink: group.ink }
                            FramePart { y: 24; width: group.width; height: group.height - 24; ink: group.ink }
                            Text {
                                id: title
                                anchors.horizontalCenter: parent.horizontalCenter; height: 22; verticalAlignment: Text.AlignVCenter
                                text: "Autodarts"; color: root.tone.color ? Qt.tint(root.tone.color, "#4dffffff") : "#e8edf3"
                                style: menu.outline; styleColor: "#a0000000"
                                font { family: "sans-serif"; pixelSize: 16; weight: Font.DemiBold }
                            }
                            Column {
                                id: inside
                                x: 10; y: 24; width: parent.width - 20; spacing: 8
                                Text {
                                    width: parent.width; height: 22; horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
                                    fontSizeMode: Text.HorizontalFit; minimumPixelSize: 12
                                    text: root.said || root.tone.text || root.tr("Nicht mehr die Quelle")
                                    color: "#e8edf3"; style: menu.outline; styleColor: "#a0000000"
                                    font { family: "sans-serif"; pixelSize: 16 }
                                }
                                Entry {
                                    readonly property string what: root.board && root.board.running === false ? "start" : "reset"
                                    width: parent.width; enabled: !!root.board && !root.boardGone && root.work === ""
                                    text: what === "start" ? root.tr("Starten") : root.tr("Reset")
                                    lines: what === "start" ? [[8, 5, 20, 13, 8, 21, 8, 5]]
                                        : [[21, 13, 20.4, 16.1, 18.7, 18.7, 16.1, 20.4, 13, 21, 9.9, 20.4, 7.3, 18.7, 5.6, 16.1, 5, 13,
                                            5.6, 9.9, 7.3, 7.3, 9.9, 5.6, 13, 5, 16.1, 5.6, 18.4, 7.1], [19, 2, 19, 8, 13, 8]]
                                    onClicked: root.run(what)
                                }
                                Entry {                         // mit Pfeilen im Board geht das schief, darum einmal nachfragen
                                    id: calibrate
                                    property bool sure: false
                                    width: parent.width
                                    enabled: !!root.board && !root.boardGone && root.work === "" && root.board.running !== false
                                    text: sure ? root.tr("Pfeile raus? Los") : root.tr("Kalibrieren"); fill: sure ? "#8a5a10" : "#263140"
                                    lines: [[13, 2, 13, 8], [13, 18, 13, 24], [2, 13, 8, 13], [18, 13, 24, 13], [13, 13, 13.01, 13]]
                                    onClicked: { if (sure) root.run("calibrate"); sure = !sure }
                                    Timer { interval: 4000; running: calibrate.sure; onTriggered: calibrate.sure = false }
                                }
                            }
                        }
                        Entry {                         // Android zeigt selbst keine Zurueck-Taste
                            enabled: !root.loading && !root.locked      // nicht weglassen: Die anderen Knoepfe rutschten sonst
                            text: root.tr("Zurück"); lines: [[16, 5, 8, 13, 16, 21]]
                            onClicked: root.back()
                        }
                        VolumeSlider {}
                        Entry {
                            visible: !root.pub
                            text: root.fullscreen ? root.tr("Fenster") : root.tr("Vollbild")
                            lines: root.fullscreen ? [[9, 2, 9, 9, 2, 9], [17, 24, 17, 17, 24, 17]]
                                                   : [[3, 11, 3, 3, 11, 3], [23, 15, 23, 23, 15, 23]]
                            onClicked: { menu.open = false; root.toggle() }
                        }
                        Entry {
                            text: root.tr("Beenden"); fill: "#a33a40"; lines: [[6, 6, 20, 20], [20, 6, 6, 20]]
                            onClicked: { menu.open = false; root.closeRequested() }
                        }
                    }
                }
            }
        }
    }
}
