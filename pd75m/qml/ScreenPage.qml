import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts
import PD75M 1.0
import "."

ColumnLayout {
    id: page
    readonly property bool busy: app.progress >= 0
    spacing: 0
    FileDialog { id: dialog; title: "Choose a GIF"; nameFilters: ["Images (*.gif *.webp *.png *.apng *.jpg *.jpeg)"]; onAccepted: app.openGif(selectedFile) }
    Txt { text: "Screen"; kind: "title" }
    RowLayout {
        Layout.fillWidth: true; Layout.topMargin: 32
        spacing: 32
        Rectangle {
            Layout.preferredWidth: 288; Layout.preferredHeight: 288; Layout.alignment: Qt.AlignTop
            color: "black"; border.color: Theme.border; border.width: app.gif.ready ? 0 : 1
            ScreenItem { anchors.fill: parent }
            Txt { anchors.centerIn: parent; visible: !app.gif.ready; text: "Drop a GIF here"; muted: true }
        }
        ColumnLayout {
            Layout.preferredWidth: 288; Layout.maximumWidth: 288; Layout.alignment: Qt.AlignTop
            spacing: 0
            Txt { Layout.fillWidth: true; kind: "headline"; text: app.gif.ready ? app.gif.name : "No GIF chosen" }
            Txt {
                Layout.fillWidth: true; Layout.topMargin: 4; muted: true; visible: app.gif.ready; wrapMode: Text.WordWrap
                text: app.gif.frames + " frames, " + app.gif.seconds.toFixed(1) + " s" + (app.gif.total > app.gif.frames ? ", shortened from " + app.gif.total + " to fit" : "")
            }
            Btn { Layout.topMargin: 12; text: app.gif.ready ? "Choose another" : "Choose a GIF"; enabled: !page.busy; onClicked: dialog.open() }
            Check { Layout.topMargin: 24; visible: app.gif.ready; enabled: !page.busy; text: "Crop to fill the screen"; checked: app.gif.fill; onToggled: app.setScreen("fill", checked) }
            Range {
                Layout.fillWidth: true; Layout.topMargin: 12; visible: app.gif.ready; enabled: !page.busy
                label: "Speed"; reading: value.toFixed(2) + "x"; from: .25; to: 3; value: app.gif.speed
                onMoved: (v) => pace.queue(v)
                Timer { id: pace; interval: 180; property real v: 1; function queue(x) { v = x; restart() } onTriggered: app.setScreen("speed", v) }
            }
            Btn {
                Layout.topMargin: 24; Layout.fillWidth: true; visible: app.gif.ready && !page.busy
                kind: "primary"; text: "Send to keyboard"
                enabled: app.wired; onClicked: app.uploadGif()
            }
            ColumnLayout {      // as tall as the button it replaces
                visible: page.busy
                Layout.topMargin: 24; Layout.fillWidth: true; Layout.preferredHeight: Theme.control
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    Txt { text: app.progress > 0 ? "Sending " + Math.floor(app.progress * 100) + "%" : "Getting ready"; Layout.fillWidth: true }
                    Txt { text: app.sendLeft; muted: true }
                }
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 4; radius: 2; color: Theme.border
                    Accessible.role: Accessible.ProgressBar; Accessible.name: "Sending to keyboard"
                    Rectangle { width: parent.width * Math.max(0, app.progress); height: 4; radius: 2; color: Theme.accent }
                }
            }
            Txt { Layout.fillWidth: true; Layout.topMargin: 8; kind: "caption"; wrapMode: Text.WordWrap; visible: text; text: page.busy ? "Keep the cable in until it is done." : app.gif.note ? app.gif.note : app.gif.ready && !app.wired ? "Connect the cable to send" : "" }
        }
        Item { Layout.fillWidth: true }
    }
    Item { Layout.fillHeight: true }
}
