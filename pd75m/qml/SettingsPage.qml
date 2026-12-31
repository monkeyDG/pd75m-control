import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts
import "."

Flickable {
    contentHeight: col.implicitHeight + 24
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    FileDialog { id: saveDlg; fileMode: FileDialog.SaveFile; defaultSuffix: "json"; nameFilters: ["Backup (*.json)"]; onAccepted: app.exportTo(selectedFile) }
    FileDialog { id: openDlg; nameFilters: ["Backup (*.json)"]; onAccepted: app.importFrom(selectedFile) }
    component Line: Item {
        property alias text: l.text
        property string hint
        default property alias body: slot.data
        Layout.fillWidth: true; implicitHeight: hint ? 60 : 48
        opacity: enabled ? 1 : .45
        Column {
            anchors.verticalCenter: parent.verticalCenter
            Txt { id: l }
            Txt { kind: "caption"; text: hint; visible: hint }
        }
        Row { id: slot; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; spacing: 16 }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
    }
    ColumnLayout {
        id: col
        width: Math.min(parent.width, 680)
        spacing: 0
        Txt { text: "Settings"; kind: "title" }

        Txt { text: "Keyboard"; kind: "headline"; Layout.topMargin: 32; Layout.bottomMargin: 4 }
        Line {
            text: "Lighting on 2.4G"; hint: "Your moving mix needs the cable"
            Select { options: [{ id: "keep", name: "Leave as it is" }, { id: "picture", name: "Still picture of my mix" }, { id: "builtin", name: "Built-in effect" }]; value: app.prefs.wireless; onPicked: (id) => app.setPref("wireless", id) }
        }
        Line {
            text: "Sleep after"; enabled: app.wired
            Select { options: [{ id: 1, name: "1 minute" }, { id: 2, name: "5 minutes" }, { id: 3, name: "30 minutes" }, { id: 0, name: "Never" }]; value: app.prefs.sleep; onPicked: (id) => app.setPref("sleep", id) }
        }
        Line {
            text: "Key response"; enabled: app.wired
            Select { options: [1, 2, 3, 4, 5].map(n => ({ id: n, name: "Level " + n })); value: app.prefs.response; onPicked: (id) => app.setPref("response", id) }
        }
        Line {
            text: "Block shortcuts"; enabled: app.wired
            Check { text: "Win"; checked: app.prefs.lock_win; onToggled: app.setPref("lock_win", checked) }
            Check { text: "Alt+Tab"; checked: app.prefs.lock_alttab; onToggled: app.setPref("lock_alttab", checked) }
            Check { text: "Alt+F4"; checked: app.prefs.lock_altf4; onToggled: app.setPref("lock_altf4", checked) }
        }

        Txt { text: "Lights off"; kind: "headline"; Layout.topMargin: 32; Layout.bottomMargin: 4 }
        Line { text: "When the PC is locked"; Check { checked: app.prefs.lock; Accessible.name: "Lights off when the PC is locked"; onToggled: app.setPref("lock", checked) } }
        Line {
            text: "When idle for"
            Select { options: [{ id: 0, name: "Never" }, { id: 5, name: "5 minutes" }, { id: 15, name: "15 minutes" }, { id: 30, name: "30 minutes" }]; value: app.prefs.minutes; onPicked: (id) => app.setPref("minutes", id) }
        }

        Txt { text: "App"; kind: "headline"; Layout.topMargin: 32; Layout.bottomMargin: 4 }
        Line { text: "Start with Windows"; Check { checked: app.prefs.autostart; Accessible.name: "Start with Windows"; onToggled: app.setPref("autostart", checked) } }
        Line {
            text: "Backup"
            Btn { text: "Save to file"; onClicked: saveDlg.open() }
            Btn { text: "Restore"; onClicked: openDlg.open() }
        }
        Line { text: "Send everything again"; hint: "After using the old ARMOURY app"; Btn { text: "Send"; onClicked: app.resend() } }
    }
}
