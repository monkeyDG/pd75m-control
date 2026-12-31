import QtQuick
import QtQuick.Effects
import "."

// Only for what floats over content: menus, sheets, messages. Light blur, a dense tint so text keeps its
// contrast over any key color, and a thin bright rim instead of a shadow.
Item {
    id: g
    property real radius: 8
    function sync() {
        if (!Theme.backdrop || !visible) return
        var o = g.mapToItem(Theme.backdrop, 0, 0)
        grab.sourceRect = Qt.rect(o.x, o.y, Math.max(1, g.width), Math.max(1, g.height))
    }
    onVisibleChanged: Qt.callLater(sync)
    onWidthChanged: Qt.callLater(sync)
    onHeightChanged: Qt.callLater(sync)
    Component.onCompleted: Qt.callLater(sync)
    ShaderEffectSource { id: grab; anchors.fill: parent; sourceItem: Theme.backdrop; live: g.visible; visible: false }
    Rectangle { id: shape; anchors.fill: parent; radius: g.radius; visible: false; layer.enabled: true }
    MultiEffect {
        anchors.fill: parent; source: grab
        blurEnabled: true; blur: 1; blurMax: 24; autoPaddingEnabled: false
        maskEnabled: true; maskSource: shape
    }
    Rectangle { anchors.fill: parent; radius: g.radius; color: Qt.alpha(Theme.raised, .9); border.color: Theme.outline }
}
