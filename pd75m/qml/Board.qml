import QtQuick
import PD75M 1.0
import "."

// Click or drag to select. All drawing happens in BoardItem (app.py).
Item {
    id: board
    property var selected: ({})
    property string keyLayer: "base"
    property bool showActions: false
    readonly property var picked: Object.keys(selected).map(Number)
    signal edited()
    // The whole keyboard, case included (BoardItem.W and H). Never so tall that the settings below run out of room.
    readonly property real drawn: Math.min(width, 1200, Math.max(400, (Window.height - (app.interrupted || app.message ? 400 : 344)) * 697 / 293))
    implicitHeight: drawn * 293 / 697
    function select(list) {
        var s = {}
        for (var i = 0; i < list.length; i++) s[list[i]] = true
        selected = s
        edited()
    }
    BoardItem {
        id: art
        width: board.drawn; height: board.implicitHeight
        chosen: board.picked
        actions: board.showActions
        layerName: board.keyLayer
    }
    MouseArea {
        id: area
        property int key: 0
        property bool adding: true
        anchors.fill: art
        hoverEnabled: true
        cursorShape: key ? Qt.PointingHandCursor : Qt.ArrowCursor
        function change(k) {
            var s = Object.assign({}, board.selected)
            if (adding) s[k] = true; else delete s[k]
            board.selected = s
            board.edited()
        }
        onExited: key = 0
        onPressed: (m) => {
            var k = art.keyAt(m.x, m.y)
            if (!k) { board.select([]); return }
            if (board.showActions) { board.select(board.selected[k] ? [] : [k]); return }
            adding = !board.selected[k]
            change(k)
        }
        onPositionChanged: (m) => {
            key = art.keyAt(m.x, m.y)
            if (pressed && key && !board.showActions && !!board.selected[key] !== adding) change(key)
        }
    }
}
