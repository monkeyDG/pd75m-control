import QtQuick
import QtQuick.Templates as T
import "."

T.CheckBox {
    id: c
    implicitHeight: 24
    implicitWidth: text ? label.implicitWidth : 16
    opacity: enabled ? 1 : .45
    indicator: Rectangle {
        y: 4; width: 16; height: 16; radius: 3
        color: c.checked ? Theme.accent : "transparent"
        border.width: c.visualFocus ? 2 : c.checked ? 0 : 1
        border.color: c.visualFocus ? Theme.textPrimary : Theme.outline
        Text { anchors.centerIn: parent; visible: c.checked; text: "\uE73E"; font.family: "Segoe Fluent Icons"; font.pixelSize: 11; color: Theme.accentInk }
    }
    contentItem: Txt { id: label; leftPadding: 24; text: c.text }
}
