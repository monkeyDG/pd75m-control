import QtQuick
import QtQuick.Templates as T
import "."

Row {
    id: t
    property var options: []
    property var value
    signal picked(var id)
    spacing: 24
    Repeater {
        model: t.options
        T.AbstractButton {
            id: b
            required property var modelData
            readonly property bool on: t.value === modelData.id
            text: modelData.name
            implicitWidth: label.implicitWidth; implicitHeight: 32
            hoverEnabled: true
            onClicked: t.picked(modelData.id)
            contentItem: Txt { id: label; text: b.text; muted: !b.on && !b.hovered }
            background: Item {
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 2; color: Theme.accent; visible: b.on }
                Rectangle { anchors.fill: parent; anchors.margins: -4; radius: Theme.radius; color: "transparent"; border.width: 2; border.color: Theme.textPrimary; visible: b.visualFocus }
            }
        }
    }
}
