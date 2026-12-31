import QtQuick
import QtQuick.Templates as T
import "."

// Label, value, and a slider without steps (unless stepSize is set).
Column {
    id: d
    property string label
    property string reading
    property alias from: s.from
    property alias to: s.to
    property alias stepSize: s.stepSize
    property real value
    signal moved(real v)
    spacing: 4
    opacity: enabled ? 1 : .45
    Item {
        width: parent.width; height: 20
        Txt { text: d.label; muted: true }
        Txt { text: d.reading; anchors.right: parent.right }
    }
    T.Slider {
        id: s
        width: parent.width; height: 24
        snapMode: stepSize > 0 ? T.Slider.SnapAlways : T.Slider.NoSnap
        onMoved: d.moved(value)
        Accessible.name: d.label
        Binding on value { value: d.value; when: !s.pressed }
        background: Rectangle {
            y: 10; width: parent.width; height: 4; radius: 2; color: Theme.border
            Rectangle { width: s.visualPosition * (parent.width - 16) + 8; height: 4; radius: 2; color: Theme.textSecondary }
        }
        handle: Rectangle {     // turns to glass while held, so the track shows through
            x: s.visualPosition * (s.width - 16); y: 4; width: 16; height: 16; radius: 8
            color: s.pressed ? "#59f2f3f5" : Theme.textPrimary
            border.width: s.pressed || s.visualFocus ? 2 : 0
            border.color: s.visualFocus && !s.pressed ? Theme.accent : Theme.textPrimary
        }
    }
}
