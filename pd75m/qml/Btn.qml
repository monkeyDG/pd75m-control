import QtQuick
import QtQuick.Templates as T
import "."

// kind: "primary" (one per page at most), "plain" (outlined), "link" (text only)
T.AbstractButton {
    id: b
    property string kind: "plain"
    implicitHeight: kind === "link" ? 24 : Theme.control
    implicitWidth: label.implicitWidth + (kind === "link" ? 0 : 24)
    hoverEnabled: true
    opacity: enabled ? 1 : .45
    Accessible.name: text
    background: Rectangle {
        visible: b.kind !== "link" || b.visualFocus
        radius: Theme.radius
        color: b.kind === "primary" ? (b.down ? Qt.darker(Theme.accent, 1.15) : b.hovered ? Qt.lighter(Theme.accent, 1.08) : Theme.accent)
             : b.hovered && b.kind === "plain" ? Theme.raised : "transparent"
        border.width: b.visualFocus ? 2 : b.kind === "plain" ? 1 : 0
        border.color: b.visualFocus ? Theme.textPrimary : Theme.outline
    }
    contentItem: Txt {
        id: label
        text: b.text
        horizontalAlignment: Text.AlignHCenter
        color: b.kind === "primary" ? Theme.accentInk : b.kind === "link" && !b.hovered ? Theme.textSecondary : Theme.textPrimary
        font.weight: b.kind === "primary" ? 600 : 400
        font.underline: b.kind === "link" && b.hovered
    }
}
