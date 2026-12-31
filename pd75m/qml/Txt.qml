import QtQuick
import "."

// The only four text styles: title 28/36, headline 18/24, body 14/20, caption 12/16.
Text {
    property string kind: "body"
    property bool muted: false
    readonly property var spec: ({ title: [28, 36, 600], headline: [18, 24, 600], body: [14, 20, 400], caption: [12, 16, 400] })[kind]
    font.family: Theme.face
    font.pixelSize: spec[0]
    font.weight: spec[2]
    lineHeightMode: Text.FixedHeight
    lineHeight: spec[1]
    color: muted || kind === "caption" ? Theme.textSecondary : Theme.textPrimary
    verticalAlignment: Text.AlignVCenter
    elide: wrapMode === Text.NoWrap ? Text.ElideRight : Text.ElideNone
}
