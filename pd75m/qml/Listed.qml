import QtQuick
import QtQuick.Templates as T
import "."

// One line of a plain list: optional swatch, name, detail.
T.AbstractButton {
    id: r
    property string detail
    property real nameWidth: 120
    property var swatch                 // color, or undefined
    implicitHeight: 32
    hoverEnabled: true
    background: Rectangle {
        color: r.hovered ? Theme.raised : "transparent"; radius: Theme.radius
        border.width: r.visualFocus ? 2 : 0; border.color: Theme.accent
    }
    contentItem: Item {
        Rectangle { x: 8; anchors.verticalCenter: parent.verticalCenter; width: 12; height: 12; radius: 2; visible: !!r.swatch; color: r.swatch || "transparent" }
        Txt { id: name; x: r.swatch !== undefined ? 32 : 8; width: r.nameWidth; anchors.verticalCenter: parent.verticalCenter; text: r.text }
        Txt { anchors.left: name.right; anchors.leftMargin: 16; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: r.detail; muted: true }
    }
}
