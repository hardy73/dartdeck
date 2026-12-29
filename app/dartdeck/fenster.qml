// Android-Fenster: DartDeck ist fuer Waydroid der Wayland-Server und zeigt dessen Bild samt eigenen Knoepfen.
import QtQuick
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
    property string keyboardLayout: ""              // leer = amerikanisch
    property string keyboardVariant: ""

    property var words: ({})                        // Uebersetzungen {deutsch: ...}, siehe sprache.py

    function tr(text) { return words[text] || text }

    signal closeRequested()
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

        Shortcut { sequence: "F11"; context: Qt.ApplicationShortcut; enabled: win.visible; onActivated: root.toggle() }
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

        component RoundButton: Rectangle {
            id: b
            property string kind
            property string tip
            signal clicked()
            readonly property bool hot: area.containsMouse || area.pressed
            width: 54; height: 54; radius: 27
            color: kind === "close" ? Qt.rgba(0.78, 0.18, 0.18, hot ? 1 : 0.72) : Qt.rgba(0.08, 0.09, 0.12, hot ? 1 : 0.72)
            border { width: 1.5; color: "#6effffff" }
            Accessible.role: Accessible.Button
            Accessible.name: tip
            Accessible.onPressAction: clicked()
            Canvas {
                anchors.fill: parent
                property string kind: b.kind
                onKindChanged: requestPaint()
                onPaint: {
                    const c = getContext("2d"); c.reset()
                    c.strokeStyle = "white"; c.lineWidth = 4; c.lineCap = "round"; c.lineJoin = "round"
                    const lines = { close: [[19, 19, 35, 35], [35, 19, 19, 35]], back: [[31, 17, 21, 27, 31, 37]],
                        window: [[23, 16, 23, 23, 16, 23], [31, 38, 31, 31, 38, 31]],
                        full: [[17, 25, 17, 17, 25, 17], [37, 29, 37, 37, 29, 37]] }[kind] || []
                    for (const l of lines) {
                        c.beginPath(); c.moveTo(l[0], l[1])
                        for (let i = 2; i < l.length; i += 2) c.lineTo(l[i], l[i + 1])
                        c.stroke()
                    }
                }
            }
            MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: b.clicked() }
            Rectangle {
                visible: area.containsMouse
                anchors { right: parent.right; top: parent.bottom; topMargin: 8 }
                width: hint.implicitWidth + 20; height: hint.implicitHeight + 12; radius: 6; color: "#e61a2029"
                Text { id: hint; anchors.centerIn: parent; color: "#e8edf3"; font.pixelSize: 15; text: b.tip }
            }
        }
        Row {
            anchors { right: parent.right; top: parent.top; margins: 16 }
            spacing: 16
            RoundButton { kind: "back"; tip: root.tr("Zurück"); visible: !root.loading && !root.locked; onClicked: root.back() }
            RoundButton { kind: root.fullscreen ? "window" : "full"
                tip: root.fullscreen ? root.tr("Fenstermodus (F11)") : root.tr("Vollbild (F11)"); onClicked: root.toggle() }
            RoundButton { kind: "close"; tip: root.tr("App schließen (Strg+Q)"); visible: root.fullscreen
                onClicked: root.closeRequested() }
        }
    }
}
