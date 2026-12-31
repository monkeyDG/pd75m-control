import QtQuick
import QtQuick.Layouts
import "."

// A muted label above its control.
ColumnLayout {
    property alias label: l.text
    spacing: 4
    Txt { id: l; muted: true }
}
