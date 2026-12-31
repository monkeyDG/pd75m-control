import QtQuick
import QtQuick.Templates as T
import "."

// The right-click menu of a key. Each page fills it with KeyMenu.Entry.
T.Menu {
    id: menu
    property int key: 0                 // the key that was clicked; the actions apply to every selected key
    component Entry: T.MenuItem {
        id: e
        property string shortcut
        implicitWidth: 232; implicitHeight: Theme.control
        opacity: enabled ? 1 : .45
        background: Rectangle { radius: Theme.radius; color: Theme.textPrimary; opacity: e.highlighted && e.enabled ? .1 : 0 }
        contentItem: Item {
            Txt { x: 8; anchors.verticalCenter: parent.verticalCenter; text: e.text }
            Txt { anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; text: e.shortcut; muted: true }
        }
    }
    component Line: T.MenuSeparator {
        implicitWidth: 232; implicitHeight: 9
        contentItem: Item { Rectangle { y: 4; width: parent.width; height: 1; color: Theme.border } }
    }
    function show(k, x, y) { key = k; popup(parent, x, y) }
    padding: 4; margins: 8
    implicitWidth: 240
    implicitHeight: contentHeight + 8
    onOpened: glass.sync()
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 90 } }
    background: Glass { id: glass; radius: 2 * Theme.radius }
    contentItem: ListView { implicitHeight: contentHeight; model: menu.contentModel; currentIndex: menu.currentIndex; interactive: false }
}
