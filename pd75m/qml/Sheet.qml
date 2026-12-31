import QtQuick
import QtQuick.Templates as T
import "."

T.Popup {
    id: p
    padding: 12
    implicitWidth: contentWidth + 2 * padding
    implicitHeight: contentHeight + 2 * padding
    onOpened: glass.sync()
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 90 } }
    background: Glass { id: glass; radius: 2 * Theme.radius }
}
