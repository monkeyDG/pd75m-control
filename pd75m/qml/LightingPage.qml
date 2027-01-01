import QtQuick
import QtQuick.Layouts
import "."

ColumnLayout {
    id: page
    readonly property bool live: app.lighting.source === "live"
    readonly property bool any: board.picked.length > 0
    property alias board: board
    property var spec: ({ effect: "", color: "#ff00ff", colorful: false })
    spacing: 0
    function sync() { if (any) spec = app.specOf(board.picked[0]) }
    function title() {
        for (var i = 0; i < app.groups.length; i++) {
            var g = app.groups[i]
            if (g.hids.length === board.picked.length && g.hids.every(h => board.selected[h])) return g.title
        }
        return board.picked.length === 1 ? app.keyName(board.picked[0]) : board.picked.length + " keys"
    }
    Connections { target: app; function onChanged() { page.sync() } }

    RowLayout {
        Layout.fillWidth: true
        spacing: 16
        Txt { text: "Lighting"; kind: "title"; Layout.fillWidth: true }
        Btn { kind: "link"; text: "Undo"; visible: app.canUndo; onClicked: app.undo() }
        Btn { id: save; kind: "link"; text: "Save look"; visible: page.live; onClicked: name.show() }
        Select {
            id: looks
            readonly property int active: { for (var i = app.scenes.length - 1; i >= 0; i--) if (app.scenes[i].active) return i; return -1 }
            visible: page.live
            Layout.preferredWidth: 224
            options: app.scenes.map((s, i) => ({ id: i, name: s.name }))
            value: active
            placeholder: "Custom look"
            onPicked: (i) => { board.select([]); app.useScene(i) }
        }
    }
    Tabs {
        Layout.topMargin: 8
        options: [{ id: "live", name: "My mix" }, { id: "builtin", name: "Built-in effects" }]
        value: app.lighting.source
        onPicked: (id) => { board.select([]); app.setSource(id) }
    }
    Board {
        id: board
        Layout.fillWidth: true
        Layout.topMargin: 24
        enabled: page.live
        onEdited: page.sync()
        onMenuWanted: (k, x, y) => menu.show(k, x, y)
    }
    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: 32
        spacing: 48
        // Left: what the keys show. A list until keys are selected, then their two settings.
        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            spacing: 0
            RowLayout {
                Layout.fillWidth: true; Layout.preferredHeight: 24; Layout.maximumHeight: 24
                spacing: 16
                Btn { kind: "link"; text: "\u2190  Back"; visible: page.live && page.any; onClicked: board.select([]) }
                Txt { kind: "headline"; text: !page.live ? "Effect" : page.any ? page.title() : "Keys" }
                Txt { kind: "caption"; visible: page.live && !page.any; text: "Click or drag across keys. Right-click for more."; Layout.topMargin: 4 }
                Item { Layout.fillWidth: true }
            }
            ColumnLayout {
                visible: page.live && !page.any
                Layout.fillWidth: true; Layout.topMargin: 8; Layout.leftMargin: -8
                spacing: 0
                Repeater {
                    model: app.groups.slice(0, 4)
                    Listed {
                        required property var modelData
                        Layout.fillWidth: true
                        text: modelData.title; detail: modelData.effect + (modelData.rainbow && modelData.effect !== "Rainbow" ? ", random colors" : "")
                        swatch: modelData.rainbow ? "" : modelData.off ? Theme.border : modelData.color
                        onClicked: board.select(modelData.hids)
                    }
                }
            }
            RowLayout {
                visible: page.live && page.any
                Layout.topMargin: 12
                spacing: 16
                Field {
                    label: "Effect"
                    Select { Layout.preferredWidth: 184; options: app.effectList; value: page.spec.effect; onPicked: (id) => app.paint(board.picked, { effect: id }) }
                }
                Field {
                    label: "Color"
                    visible: page.spec.effect !== "wave" && page.spec.effect !== "off"
                    ColorField {
                        value: page.spec.color; random: page.spec.colorful
                        onPicked: (col) => app.paint(board.picked, { color: col, colorful: false })
                        onRandomPicked: (on) => app.paint(board.picked, { colorful: on })
                    }
                }
            }
            RowLayout {
                id: builtin
                readonly property int mode: app.builtin.mode
                readonly property bool sideways: [11, 12, 16, 18].indexOf(mode) >= 0
                visible: !page.live
                Layout.topMargin: 12
                spacing: 16
                Field {
                    label: "Pattern"
                    Select {
                        Layout.preferredWidth: 184
                        options: ["Static", "Single on", "Single off", "Starlight", "Falling", "Colourful", "Breath", "Spectrum", "Outward", "Scrolling", "Rolling", "Rotating", "Explode", "Launch", "Ripples", "Flowing", "Pulsating", "Tilt", "Shuttle"].map((n, i) => ({ id: i + 1, name: n }))
                        value: builtin.mode
                        onPicked: (id) => app.setBuiltin({ mode: id, direction: id === 10 ? 2 : 0 })
                    }
                }
                Field {
                    label: "Color"
                    visible: builtin.mode !== 6 && builtin.mode !== 8
                    ColorField {
                        value: app.builtin.color; random: app.builtin.colorful
                        onPicked: (col) => app.setBuiltin({ color: col, colorful: false })
                        onRandomPicked: (on) => app.setBuiltin({ colorful: on })
                    }
                }
                Field {
                    label: "Direction"
                    visible: builtin.sideways || builtin.mode === 10
                    Select {
                        Layout.preferredWidth: 104
                        options: builtin.sideways ? [{ id: 0, name: "Left" }, { id: 1, name: "Right" }] : [{ id: 2, name: "Up" }, { id: 3, name: "Down" }]
                        value: app.builtin.direction
                        onPicked: (id) => app.setBuiltin({ direction: id })
                    }
                }
            }
            Txt { kind: "caption"; visible: !page.live; Layout.topMargin: 12; text: "Saved on the keyboard, so it runs without this app." + (app.hasPreview ? "" : " No preview for this pattern.") }
        }
        // Right: applies to the whole board.
        ColumnLayout {
            Layout.preferredWidth: 256; Layout.maximumWidth: 256
            Layout.alignment: Qt.AlignTop
            spacing: 12
            Txt { kind: "headline"; text: "Whole board" }
            Range {
                Layout.fillWidth: true; visible: page.live
                label: "Speed"; reading: app.speedText; from: 0; to: 1; value: app.lighting.speed
                onMoved: (v) => app.setLight("speed", v)
            }
            Range {
                Layout.fillWidth: true; visible: page.live
                label: "Brightness"; reading: Math.round(value * 100) + "%"; from: 0; to: 1; value: app.lighting.brightness
                onMoved: (v) => app.setLight("brightness", v)
            }
            Range {
                Layout.fillWidth: true; visible: !page.live && builtin.mode !== 1
                label: "Speed"; reading: value + " of 5"; from: 1; to: 5; stepSize: 1; value: app.builtin.speed
                onMoved: (v) => app.setBuiltin({ speed: v })
            }
            Range {
                Layout.fillWidth: true; visible: !page.live
                label: "Brightness"; reading: value + " of 5"; from: 0; to: 5; stepSize: 1; value: app.builtin.brightness
                onMoved: (v) => app.setBuiltin({ brightness: v })
            }
        }
    }
    Item { Layout.fillHeight: true }

    KeyMenu {
        id: menu
        parent: board
        KeyMenu.Entry { text: "Copy lighting"; shortcut: "Ctrl+C"; onTriggered: app.copyKeys("light", board.picked) }
        KeyMenu.Entry { text: "Paste lighting"; shortcut: "Ctrl+V"; enabled: app.clipKind === "light"; onTriggered: app.pasteKeys("light", board.picked) }
        KeyMenu.Line {}
        KeyMenu.Entry { text: "Select matching keys"; shortcut: "Double-click"; onTriggered: board.select(app.alike(menu.key)) }
        KeyMenu.Entry { text: "Select row"; onTriggered: board.select(app.rowOf(menu.key)) }
    }

    Sheet {
        id: name
        focus: true
        function show() { field.text = ""; open(); field.forceActiveFocus() }
        parent: save
        x: save.width - width; y: save.height + 4; margins: 8
        contentWidth: 264; contentHeight: box.implicitHeight
        contentItem: ColumnLayout {
            id: box
            spacing: 12
            RowLayout {
                spacing: 8
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 32; radius: Theme.radius; color: Theme.surface; border.color: field.activeFocus ? Theme.accent : Theme.outline
                    TextInput {
                        id: field
                        anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; clip: true; maximumLength: 40
                        verticalAlignment: TextInput.AlignVCenter; color: Theme.textPrimary; font.family: Theme.face; font.pixelSize: 14
                        Txt { text: "Name"; muted: true; visible: !field.text; anchors.verticalCenter: parent.verticalCenter }
                        onAccepted: if (text.trim()) { app.saveScene(text); name.close() }
                    }
                }
                Btn { kind: "primary"; text: "Save"; enabled: field.text.trim().length > 0; onClicked: { app.saveScene(field.text); name.close() } }
            }
            Btn { kind: "link"; visible: looks.active >= 0; text: visible ? "Delete \"" + app.scenes[looks.active].name + "\"" : ""; onClicked: { var i = looks.active; name.close(); app.deleteScene(i) } }
        }
    }
}
