import QtQuick
import QtQuick.Templates as T
import "."

// Shows the current color. The palette stays out of sight until it is needed.
T.AbstractButton {
    id: c
    property color value: "#ff00ff"
    property bool random: false
    signal picked(string color)
    signal randomPicked(bool on)
    readonly property var presets: [["Magenta", "#ff00ff"], ["Cyan", "#00ffff"], ["Blue", "#3b5bff"], ["Green", "#00ff66"], ["Yellow", "#ffe100"], ["Orange", "#ff7a00"], ["Red", "#ff0033"], ["White", "#ffffff"]]
    readonly property string named: { for (var i = 0; i < presets.length; i++) if (Qt.colorEqual(value, presets[i][1])) return presets[i][0]; return value.toString().toUpperCase() }
    implicitWidth: 160; implicitHeight: Theme.control
    opacity: enabled ? 1 : .45
    hoverEnabled: true
    Accessible.name: "Color " + named
    onClicked: { sheet.gather(); sheet.load(); sheet.open() }
    component Swatch: Rectangle {
        id: w
        property string shade
        property bool on
        signal clicked()
        width: 22; height: 22; radius: 2; color: shade
        Rectangle { anchors.fill: parent; anchors.margins: -3; radius: 5; color: "transparent"; border.width: 2; border.color: Theme.accent; visible: w.on }
        MouseArea { anchors.fill: parent; onClicked: w.clicked() }
    }
    background: Rectangle {
        radius: Theme.radius; color: c.hovered || sheet.visible ? Theme.raised : "transparent"
        border.width: c.visualFocus ? 2 : 1; border.color: c.visualFocus || sheet.visible ? Theme.accent : Theme.outline
    }
    contentItem: Item {
        Rectangle { x: 8; anchors.verticalCenter: parent.verticalCenter; width: 16; height: 16; radius: 2; color: c.value; visible: !c.random }
        Txt { x: c.random ? 12 : 32; anchors.verticalCenter: parent.verticalCenter; text: c.random ? "Random" : c.named }
    }
    Sheet {
        id: sheet
        property var used: []           // the mix's own colors, listed once so they hold still while a color is dragged
        function gather() {
            used = app.groups.filter(g => !g.rainbow && !g.off).map(g => g.color)
                .filter((x, i, all) => all.indexOf(x) === i && !c.presets.some(p => Qt.colorEqual(p[1], x))).slice(0, 8)
        }
        focus: true
        property real h: 0; property real s: 1; property real v: 1
        function load() { h = Math.max(0, c.value.hsvHue); s = c.value.hsvSaturation; v = c.value.hsvValue }
        function send() { c.picked(Qt.hsva(h, s, v, 1).toString()) }
        y: -height - 4; margins: 8
        contentWidth: 232; contentHeight: col.implicitHeight
        contentItem: Column {
            id: col
            spacing: 12
            Row {
                spacing: 8
                Repeater {
                    model: c.presets
                    Swatch {
                        required property var modelData
                        shade: modelData[1]
                        on: !c.random && Qt.colorEqual(c.value, shade)
                        onClicked: { c.picked(shade); Qt.callLater(sheet.load) }
                    }
                }
            }
            Column {
                visible: sheet.used.length > 0
                spacing: 4
                Txt { kind: "caption"; text: "In use" }
                Row {
                    spacing: 8
                    Repeater {
                        model: sheet.used
                        Swatch {
                            required property string modelData
                            shade: modelData
                            on: !c.random && Qt.colorEqual(c.value, shade)
                            onClicked: { c.picked(shade); Qt.callLater(sheet.load) }
                        }
                    }
                }
            }
            Rectangle {
                width: 232; height: 120; radius: 2; color: Qt.hsva(sheet.h, 1, 1, 1)
                Rectangle { anchors.fill: parent; radius: 2; gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: "#ffffffff" } GradientStop { position: 1; color: "#00ffffff" } } }
                Rectangle { anchors.fill: parent; radius: 2; gradient: Gradient { GradientStop { position: 0; color: "#00000000" } GradientStop { position: 1; color: "#ff000000" } } }
                Rectangle { x: sheet.s * parent.width - 6; y: (1 - sheet.v) * parent.height - 6; width: 12; height: 12; radius: 6; color: "transparent"; border.width: 2; border.color: sheet.v > .6 && sheet.s < .5 ? "black" : "white" }
                MouseArea {
                    anchors.fill: parent
                    function at(m) { sheet.s = Math.min(1, Math.max(0, m.x / width)); sheet.v = 1 - Math.min(1, Math.max(0, m.y / height)); sheet.send() }
                    onPressed: (m) => at(m)
                    onPositionChanged: (m) => at(m)
                }
            }
            Rectangle {
                width: 232; height: 12; radius: 2
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: "#ff0000" } GradientStop { position: .167; color: "#ffff00" }
                    GradientStop { position: .333; color: "#00ff00" } GradientStop { position: .5; color: "#00ffff" }
                    GradientStop { position: .667; color: "#0000ff" } GradientStop { position: .833; color: "#ff00ff" }
                    GradientStop { position: 1; color: "#ff0000" }
                }
                Rectangle { x: sheet.h * parent.width - 3; y: -2; width: 6; height: 16; radius: 2; color: "white"; border.color: "black" }
                MouseArea {
                    anchors.fill: parent; anchors.margins: -4
                    function at(m) { sheet.h = Math.min(.999, Math.max(0, (m.x - 4) / 232)); sheet.send() }
                    onPressed: (m) => at(m)
                    onPositionChanged: (m) => at(m)
                }
            }
            Item {
                width: 232; height: 32
                Rectangle {
                    width: 100; height: 32; radius: Theme.radius; color: Theme.surface; border.color: hex.activeFocus ? Theme.accent : Theme.outline
                    TextInput {
                        id: hex
                        anchors.fill: parent; anchors.leftMargin: 8; verticalAlignment: TextInput.AlignVCenter
                        text: c.value.toString().toUpperCase(); color: Theme.textPrimary; font.family: Theme.face; font.pixelSize: 14
                        selectByMouse: true; maximumLength: 7
                        validator: RegularExpressionValidator { regularExpression: /#?[0-9a-fA-F]{6}/ }
                        onAccepted: { c.picked(text[0] === "#" ? text : "#" + text); sheet.close() }
                    }
                }
                Check { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: "Random"; checked: c.random; onToggled: c.randomPicked(checked) }
            }
        }
    }
}
