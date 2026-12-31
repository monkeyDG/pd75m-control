import QtQuick
import PD75M 1.0
import "."

// Lighting: click or drag to select. Keys: click to select, drag one key onto another. All drawing happens in BoardItem (app.py).
Item {
    id: board
    property var selected: ({})
    property string keyLayer: "base"
    property bool showActions: false
    readonly property var picked: Object.keys(selected).map(Number)
    readonly property string target: showActions ? keyLayer : "light"      // what copy and paste work on
    signal edited()
    signal menuWanted(int key, real x, real y)
    signal opened()
    function cancel() { if (area.moved) area.letGo(); else select([]) }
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
        chosen: area.moved ? [area.from] : board.picked
        drop: area.moved && area.key !== area.from ? area.key : 0
        actions: board.showActions
        layerName: board.keyLayer
    }
    MouseArea {
        id: area
        property int key: 0
        property int from: 0            // Keys page: the key being pressed or dragged
        property point start
        property bool moved: false
        property bool copying: false
        property bool adding: true
        anchors.fill: art
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: moved ? (copying ? Qt.DragCopyCursor : Qt.ClosedHandCursor) : key ? Qt.PointingHandCursor : Qt.ArrowCursor
        function change(k) {
            var s = Object.assign({}, board.selected)
            if (adding) s[k] = true; else delete s[k]
            board.selected = s
            board.edited()
        }
        function letGo() { from = 0; moved = false }
        onExited: key = 0
        onCanceled: letGo()
        onPressed: (m) => {
            board.forceActiveFocus()
            var k = art.keyAt(m.x, m.y)
            letGo()
            if (m.button === Qt.RightButton) { if (k && !board.selected[k]) board.select([k]); return }
            if (!k) { board.select([]); return }
            if (board.showActions) { from = k; start = Qt.point(m.x, m.y); return }
            adding = !board.selected[k]
            change(k)
        }
        onPositionChanged: (m) => {
            key = art.keyAt(m.x, m.y)
            if (!(pressedButtons & Qt.LeftButton)) return
            copying = !!(m.modifiers & Qt.ControlModifier)
            if (from && Math.abs(m.x - start.x) + Math.abs(m.y - start.y) > 10) moved = true
            if (key && !board.showActions && !!board.selected[key] !== adding) change(key)
        }
        onReleased: (m) => {
            var k = art.keyAt(m.x, m.y), f = from, dragged = moved
            letGo()
            if (m.button === Qt.RightButton) { if (k && board.selected[k]) board.menuWanted(k, m.x, m.y); return }
            if (!f) return
            if (!dragged && m.modifiers & Qt.ControlModifier) { adding = !board.selected[f]; change(f) }
            else if (!dragged) board.select(board.selected[f] && board.picked.length === 1 ? [] : [f])
            else if (k && k !== f) { app.dropKey(board.keyLayer, f, k, !!(m.modifiers & Qt.ControlModifier)); board.select([k]) }
        }
        onDoubleClicked: (m) => {
            var k = art.keyAt(m.x, m.y)
            if (!k || m.button !== Qt.LeftButton || m.modifiers & Qt.ControlModifier) return
            letGo()
            board.select(board.showActions ? [k] : app.alike(k))
            if (board.showActions) board.opened()
        }
    }
}
