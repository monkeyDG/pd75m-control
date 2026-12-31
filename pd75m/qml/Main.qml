import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Templates as T
import "."

ApplicationWindow {
    id: win
    width: 1064; height: 680
    minimumWidth: 920; minimumHeight: 640
    title: "PD75M Control"
    color: Theme.surface
    property int tab: 0
    readonly property var board: tab === 1 ? keysPage.board : lightingPage.board
    onVisibilityChanged: app.setVisible(visible && visibility !== Window.Minimized)
    onVisibleChanged: app.setVisible(visible)
    onTabChanged: { lightingPage.board.select([]); keysPage.board.select([]) }
    Component.onCompleted: Theme.backdrop = page
    Shortcut { sequences: [StandardKey.Undo]; onActivated: app.undo() }
    Shortcut { sequences: [StandardKey.SelectAll]; enabled: win.tab === 0 && app.lighting.source === "live"; onActivated: win.board.select(app.keys.map(k => k.hid)) }
    readonly property bool editing: board.picked.length > 0 && (tab === 1 || tab === 0 && app.lighting.source === "live")
    Shortcut { sequences: [StandardKey.Redo, "Ctrl+Shift+Z"]; onActivated: app.redo() }
    Shortcut { sequences: [StandardKey.Copy]; enabled: win.editing; onActivated: app.copyKeys(win.board.target, win.board.picked) }
    Shortcut { sequences: [StandardKey.Paste]; enabled: win.editing; onActivated: app.pasteKeys(win.board.target, win.board.picked) }
    Shortcut { sequence: "Delete"; enabled: win.editing && win.tab === 1; onActivated: app.resetKeys(win.board.target, win.board.picked) }
    Shortcut { sequence: "Esc"; onActivated: win.board.cancel() }

    Item {
        id: page
        anchors.fill: parent
        Rectangle { anchors.fill: parent; color: Theme.surface }
        DropArea { anchors.fill: parent; onDropped: (d) => { if (d.hasUrls) { win.tab = 2; app.openGif(d.urls[0]) } } }
        ColumnLayout {
            anchors.fill: parent
            // The page is as wide as the keyboard drawing may get (Board.qml), so headings and settings line up with it.
            anchors.rightMargin: Math.max(32, win.width - 240 - Math.min(1200, Math.max(648, (win.height - 344) * 697 / 293)))
            anchors.leftMargin: 208 + 32; anchors.topMargin: 24; anchors.bottomMargin: 16
            spacing: 16
            RowLayout {
                visible: app.interrupted || app.message.length > 0
                Layout.fillWidth: true
                spacing: 16
                Txt {
                    Layout.fillWidth: true; color: Theme.warning; wrapMode: Text.WordWrap
                    text: app.interrupted ? "A save was interrupted, so sending is paused. Unplug the cable, switch the keyboard off for 5 seconds, then switch it on and reconnect."
                                          : app.message.charAt(0).toUpperCase() + app.message.slice(1)
                }
                Btn { text: "I did that"; visible: app.interrupted; onClicked: app.restarted() }
            }
            StackLayout {
                Layout.fillWidth: true; Layout.fillHeight: true
                currentIndex: win.tab
                LightingPage { id: lightingPage }
                KeysPage { id: keysPage }
                ScreenPage {}
                GamesPage {}
                SettingsPage {}
            }
        }
    }

    Rectangle {
        width: 208; height: parent.height; color: Theme.raised
        Column {
            x: 8; y: 8; width: 192; spacing: 2
            Txt { text: "PD75M"; height: 48; leftPadding: 12; font.weight: 600 }
            Repeater {
                model: ["Lighting", "Keys", "Screen", "Games", "Settings"]
                T.AbstractButton {
                    id: nav
                    required property string modelData
                    required property int index
                    readonly property bool on: win.tab === index
                    width: 192; height: 36; text: modelData; hoverEnabled: true
                    onClicked: win.tab = index
                    background: Rectangle {
                        radius: Theme.radius; color: Qt.alpha(Theme.textPrimary, nav.on ? .1 : nav.hovered ? .05 : 0)
                        border.width: nav.visualFocus ? 2 : 0; border.color: Theme.accent
                        Rectangle { visible: nav.on; width: 3; height: 16; radius: 1.5; anchors.verticalCenter: parent.verticalCenter; color: Theme.accent }
                    }
                    contentItem: Txt { leftPadding: 12; text: nav.text; muted: !nav.on && !nav.hovered }
                }
            }
        }
        Column {
            x: 20; anchors.bottom: parent.bottom; anchors.bottomMargin: 16
            Txt { text: app.linkText }
            Txt { kind: "caption"; visible: text; text: app.saving ? "Saving to keyboard" : app.battery >= 0 ? "Battery " + app.battery + "%" : "" }
        }
    }

    Item {
        id: toast
        property bool shown: false
        x: 208 + (parent.width - 208 - width) / 2; y: parent.height - height - 24
        width: label.implicitWidth + 32; height: 40
        opacity: shown ? 1 : 0; visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 120 } }
        Glass { anchors.fill: parent; radius: 8 }
        Txt { id: label; anchors.centerIn: parent }
        Timer { id: hide; interval: 2200; onTriggered: toast.shown = false }
        Connections { target: app; function onToast(t) { label.text = t; toast.shown = true; hide.restart() } }
    }
}
