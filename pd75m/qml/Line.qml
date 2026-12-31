import QtQuick
import QtQuick.Layouts
import "."

// One setting: name and hint on the left, its control on the right.
Item {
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
