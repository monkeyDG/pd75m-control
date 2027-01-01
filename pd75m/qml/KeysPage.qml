import QtQuick
import QtQuick.Layouts
import "."

ColumnLayout {
    id: page
    property alias board: board
    readonly property int hid: board.picked.length ? board.picked[0] : 0
    readonly property bool several: board.picked.length > 1
    readonly property var changes: app.remapped[board.keyLayer] || {}
    readonly property var current: board.picked.every(h => changes[h] === changes[hid]) ? changes[hid] : ""      // "" = they differ
    property bool listening: false
    spacing: 0
    onHidChanged: listening = false
    function assign(a) { listening = false; app.setActions(board.keyLayer, board.picked, a, swap.checked && swap.visible) }
    Connections {
        target: board
        function onMenuWanted(k, x, y) { menu.show(k, x, y) }
        function onOpened() { does.show() }
    }

    RowLayout {
        Layout.fillWidth: true
        Txt { text: "Keys"; kind: "title"; Layout.fillWidth: true }
        Btn { kind: "link"; text: "Undo"; visible: app.canUndo; onClicked: app.undo() }
    }
    Tabs {
        Layout.topMargin: 8
        options: [{ id: "base", name: "Normal" }, { id: "fn", name: "Holding Fn" }]
        value: board.keyLayer
        onPicked: (id) => { board.select([]); board.keyLayer = id }
    }
    Board { id: board; Layout.fillWidth: true; Layout.topMargin: 24; showActions: true; Keys.onReturnPressed: if (page.hid) does.show() }

    ColumnLayout {
        visible: !page.hid
        Layout.fillWidth: true; Layout.topMargin: 32
        spacing: 0
        RowLayout {
            spacing: 16
            Txt { kind: "headline"; text: "Changed keys" }
            Txt { kind: "caption"; text: "Click a key to change it, or drag it onto another to swap them"; Layout.topMargin: 4 }
        }
        Txt { visible: Object.keys(page.changes).length === 0; Layout.topMargin: 12; muted: true; text: "None" }
        Flow {
            Layout.fillWidth: true; Layout.topMargin: 8; Layout.leftMargin: -8
            Repeater {
                model: Object.keys(page.changes)
                Listed {
                    required property string modelData
                    width: 264; nameWidth: 64
                    text: app.keyName(Number(modelData)); detail: "\u2192  " + (page.changes[modelData] || "")
                    onClicked: board.select([Number(modelData)])
                }
            }
        }
    }
    ColumnLayout {
        visible: !!page.hid
        Layout.fillWidth: true; Layout.topMargin: 32
        spacing: 12
        RowLayout {
            Layout.preferredHeight: 24; Layout.maximumHeight: 24
            spacing: 16
            Btn { kind: "link"; text: "\u2190  Back"; onClicked: board.select([]) }
            Txt { kind: "headline"; text: (board.keyLayer === "fn" ? "Fn + " : "") + (page.several ? board.picked.length + " keys" : app.keyName(page.hid)) }
            Txt { muted: true; visible: !!page.current; text: "\u2192  " + page.current }
            Btn { kind: "link"; text: "Reset"; visible: page.current !== undefined; onClicked: app.resetKeys(board.keyLayer, board.picked) }
        }
        RowLayout {
            spacing: 16
            Field {
                label: "Does"
                ActionPicker {
                    id: does
                    value: page.current || ""
                    placeholder: page.current === "" ? "Different actions" : "Unchanged"
                    onPicked: (a) => page.assign(a)
                }
            }
            Btn {
                Layout.alignment: Qt.AlignBottom
                text: page.listening ? "Press it now" : "Press a key"
                onClicked: { page.listening = !page.listening; if (page.listening) forceActiveFocus() }
                onActiveFocusChanged: if (!activeFocus) page.listening = false
                Keys.priority: Keys.BeforeItem
                Keys.onShortcutOverride: (e) => { if (page.listening) e.accepted = true }     // or Esc would never arrive
                Keys.onPressed: (e) => {
                    if (!page.listening) return
                    e.accepted = true
                    var h = app.hidFromScan(e.nativeScanCode)
                    if (h) page.assign({ type: "key", hid: h, mods: 0 })
                }
            }
        }
        Check { id: swap; visible: !page.several && board.keyLayer === "base" && page.hid !== 0xAF; text: "Swap with the key I choose"; checked: true }
    }
    Txt {
        visible: app.lost.text.length > 0
        Layout.topMargin: 16
        kind: "caption"; text: app.lost.text; color: app.lost.vital ? Theme.warning : Theme.textSecondary
    }
    Item { Layout.fillHeight: true }

    KeyMenu {
        id: menu
        parent: board
        KeyMenu.Entry { text: "Copy action"; shortcut: "Ctrl+C"; onTriggered: app.copyKeys(board.keyLayer, board.picked) }
        KeyMenu.Entry { text: "Paste action"; shortcut: "Ctrl+V"; enabled: app.clipKind === "action"; onTriggered: app.pasteKeys(board.keyLayer, board.picked) }
        KeyMenu.Line {}
        KeyMenu.Entry { text: "Turn off"; onTriggered: page.assign({ type: "off" }) }
        KeyMenu.Entry { text: "Reset"; shortcut: "Del"; enabled: page.current !== undefined; onTriggered: app.resetKeys(board.keyLayer, board.picked) }
    }
}
