import QtQuick
import QtQuick.Templates as T
import "."

T.ComboBox {
    id: c
    property var options: []            // [{id, name}]
    property var value
    property string placeholder
    signal picked(var id)
    model: options
    textRole: "name"
    implicitWidth: 200
    implicitHeight: Theme.control
    opacity: enabled ? 1 : .45
    // The value decides what is shown; ComboBox's own index is only told about it.
    readonly property int at: { for (var i = 0; i < options.length; i++) if (options[i].id === value) return i; return -1 }
    function follow() { currentIndex = at }
    onAtChanged: Qt.callLater(follow)
    onOptionsChanged: Qt.callLater(follow)
    Component.onCompleted: follow()
    displayText: at >= 0 ? options[at].name : placeholder
    onActivated: (i) => { picked(options[i].id); Qt.callLater(follow) }
    background: Rectangle {
        radius: Theme.radius
        color: c.hovered || c.popup.visible ? Theme.raised : "transparent"
        border.width: c.visualFocus ? 2 : 1
        border.color: c.visualFocus || c.popup.visible ? Theme.accent : Theme.outline
    }
    contentItem: Txt { leftPadding: 12; rightPadding: 28; text: c.displayText; muted: c.at < 0 }
    indicator: Text {
        x: c.width - width - 10; anchors.verticalCenter: parent.verticalCenter
        text: "\uE70D"; font.family: "Segoe Fluent Icons"; font.pixelSize: 10; color: Theme.textSecondary
    }
    delegate: T.ItemDelegate {
        id: row
        required property var modelData
        required property int index
        width: ListView.view.width; height: Theme.control
        highlighted: c.highlightedIndex === index
        background: Rectangle { radius: Theme.radius; color: Theme.textPrimary; opacity: row.highlighted ? .1 : 0 }
        contentItem: Txt { leftPadding: 8; text: row.modelData.name; color: c.at === row.index ? Theme.accent : Theme.textPrimary }
    }
    popup: Sheet {
        y: c.height + 4
        width: c.width; padding: 4
        implicitHeight: Math.min(list.contentHeight + 8, 296)
        margins: 8
        contentItem: ListView {
            id: list
            clip: true
            model: c.delegateModel
            currentIndex: c.highlightedIndex
            boundsBehavior: Flickable.StopAtBounds
            Rectangle {
                visible: list.contentHeight > list.height
                parent: list; anchors.right: parent.right
                y: list.visibleArea.yPosition * list.height; width: 3; height: list.visibleArea.heightRatio * list.height
                radius: 1.5; color: Theme.outline
            }
        }
    }
}
