import QtQuick
import QtQuick.Templates as T
import "."

// Shows what a key does. Opens one searchable list of everything it could do instead.
T.AbstractButton {
    id: c
    property string value               // the name of the current action, or empty
    property string placeholder
    signal picked(var action)
    function show() { field.text = ""; sheet.search(); sheet.open(); field.forceActiveFocus() }
    implicitWidth: 264; implicitHeight: Theme.control
    opacity: enabled ? 1 : .45
    hoverEnabled: true
    Accessible.name: "Does " + (value || placeholder)
    onClicked: show()
    background: Rectangle {
        radius: Theme.radius; color: c.hovered || sheet.visible ? Theme.raised : "transparent"
        border.width: c.visualFocus ? 2 : 1; border.color: c.visualFocus || sheet.visible ? Theme.accent : Theme.outline
    }
    contentItem: Item {
        Txt { x: 12; width: parent.width - 40; anchors.verticalCenter: parent.verticalCenter; text: c.value || c.placeholder; muted: !c.value }
        Text {
            anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
            text: "\uE70D"; font.family: "Segoe Fluent Icons"; font.pixelSize: 10; color: Theme.textSecondary
        }
    }
    Sheet {
        id: sheet
        function search() {
            list.model = app.findActions(field.text)
            // Until something is typed only the current action is marked, so Enter alone never changes a key.
            list.currentIndex = field.text ? 0 : list.model.findIndex(o => o.name === c.value)
            if (list.currentIndex > 0) list.positionViewAtIndex(list.currentIndex, ListView.Center); else list.positionViewAtBeginning()
        }
        function pick(i) { var o = list.model[i]; if (o) { close(); if (o.name !== c.value) c.picked(o.action) } }
        focus: true
        y: -height - 4; margins: 8; padding: 4
        contentWidth: c.width - 8; contentHeight: 300
        contentItem: Item {
            TextInput {
                id: field
                x: 8; width: parent.width - 16; height: Theme.control; clip: true; maximumLength: 40
                verticalAlignment: TextInput.AlignVCenter; color: Theme.textPrimary; font.family: Theme.face; font.pixelSize: 14
                selectByMouse: true
                Accessible.name: "Find an action"
                Txt { text: "Type to find"; muted: true; visible: !field.text; anchors.verticalCenter: parent.verticalCenter }
                onTextEdited: sheet.search()
                onAccepted: sheet.pick(list.currentIndex)
                Keys.onUpPressed: list.decrementCurrentIndex()
                Keys.onDownPressed: list.incrementCurrentIndex()
            }
            Rectangle { y: Theme.control + 3; width: parent.width; height: 1; color: Theme.border }
            Txt { visible: list.count === 0; x: 8; y: Theme.control + 14; text: "Nothing found"; muted: true }
            ListView {
                id: list
                anchors.fill: parent; anchors.topMargin: Theme.control + 8
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                highlightMoveDuration: 0
                delegate: T.ItemDelegate {
                    id: row
                    required property var modelData
                    required property int index
                    width: ListView.view.width; height: Theme.control
                    onClicked: sheet.pick(index)
                    background: Rectangle { radius: Theme.radius; color: Theme.textPrimary; opacity: row.ListView.isCurrentItem ? .1 : row.hovered ? .05 : 0 }
                    contentItem: Item {
                        Txt { x: 8; anchors.verticalCenter: parent.verticalCenter; text: row.modelData.name; color: row.modelData.name === c.value ? Theme.accent : Theme.textPrimary }
                        Txt { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: row.modelData.group; muted: true }
                    }
                }
                Rectangle {
                    visible: list.contentHeight > list.height
                    parent: list; anchors.right: parent.right
                    y: list.visibleArea.yPosition * list.height; width: 3; height: list.visibleArea.heightRatio * list.height
                    radius: 1.5; color: Theme.outline
                }
            }
        }
    }
}
