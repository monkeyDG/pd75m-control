import QtQuick
import QtQuick.Layouts
import "."

ColumnLayout {
    id: page
    property alias board: board
    readonly property int hid: board.picked.length ? board.picked[0] : 0
    readonly property var changes: app.remapped[board.keyLayer] || {}
    readonly property var current: hid ? changes[hid] : undefined
    property string kind: "key"
    property bool listening: false
    spacing: 0
    onHidChanged: { listening = false; kind = hid ? app.kindOf(board.keyLayer, hid) : "key" }
    function assign(a) { listening = false; app.setAction(board.keyLayer, hid, a, swap.checked && swap.visible) }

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
    Board { id: board; Layout.fillWidth: true; Layout.topMargin: 24; showActions: true }

    ColumnLayout {
        visible: !page.hid
        Layout.fillWidth: true; Layout.topMargin: 32
        spacing: 0
        RowLayout {
            spacing: 16
            Txt { kind: "headline"; text: "Changed keys" }
            Txt { kind: "caption"; text: "Click a key to change it. Saved on the keyboard."; Layout.topMargin: 4 }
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
            Txt { kind: "headline"; text: (board.keyLayer === "fn" ? "Fn + " : "") + app.keyName(page.hid) }
            Txt { muted: true; visible: page.current !== undefined; text: "\u2192  " + (page.current || "") }
            Btn { kind: "link"; text: "Reset"; visible: page.current !== undefined; onClicked: app.resetKey(board.keyLayer, page.hid) }
        }
        RowLayout {
            spacing: 16
            Field {
                label: "Action"
                Select {
                    Layout.preferredWidth: 184
                    options: [{ id: "key", name: "Another key" }, { id: "shortcuts", name: "Shortcut" }, { id: "media", name: "Media" }, { id: "mouse", name: "Mouse" }, { id: "off", name: "Nothing" }]
                    value: page.kind
                    onPicked: (id) => { page.kind = id; if (id === "off") page.assign({ type: "off" }) }
                }
            }
            Field {
                visible: page.kind !== "off"
                label: ({ key: "Key", shortcuts: "Shortcut", media: "Command", mouse: "Button" })[page.kind] || ""
                Select {
                    id: target
                    readonly property var list: app.choices[page.kind === "key" ? "keys" : page.kind] || []
                    Layout.preferredWidth: 184
                    options: list.map(o => ({ id: o.name, name: o.name, data: o }))
                    value: page.current
                    placeholder: "Choose"
                    onPicked: (id) => {
                        var o = list.find(x => x.name === id)
                        page.assign(page.kind === "key" ? { type: "key", hid: o.hid, mods: 0 } : page.kind === "shortcuts" ? { type: "key", hid: o.hid, mods: o.mods } : { type: page.kind, code: o.code })
                    }
                }
            }
            Btn {
                visible: page.kind === "key"
                Layout.alignment: Qt.AlignBottom
                text: page.listening ? "Press it now" : "Press a key"
                onClicked: { page.listening = !page.listening; if (page.listening) forceActiveFocus() }
                onActiveFocusChanged: if (!activeFocus) page.listening = false
                Keys.priority: Keys.BeforeItem
                Keys.onPressed: (e) => {
                    if (!page.listening) return
                    e.accepted = true
                    var h = app.hidFromScan(e.nativeScanCode)
                    if (h) page.assign({ type: "key", hid: h, mods: 0 })
                }
            }
        }
        Check { id: swap; visible: page.kind === "key" && board.keyLayer === "base"; text: "Swap the two keys"; checked: true }
    }
    Item { Layout.fillHeight: true }
}
