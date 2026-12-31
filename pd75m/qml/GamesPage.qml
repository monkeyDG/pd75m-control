import QtQuick
import QtQuick.Layouts
import "."

Flickable {
    id: page
    readonly property var g: app.games
    readonly property bool ready: app.wired && app.lighting.source === "live"
    contentHeight: col.implicitHeight + 24
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ColumnLayout {
        id: col
        width: Math.min(parent.width, 680)
        spacing: 0
        Txt { text: "Games"; kind: "title" }

        Txt { text: "Apex Legends"; kind: "headline"; Layout.topMargin: 32; Layout.bottomMargin: 4 }
        Line {
            text: "React while I play"
            hint: page.ready ? "Short effects over your lighting, only while Apex is in front" : "Needs the cable, and My mix on the Lighting page"
            Check { checked: page.g.apex; Accessible.name: "React while I play Apex Legends"; onToggled: app.setGame("apex", checked) }
        }
        Repeater {
            model: [{ id: "ultimate", name: "Ultimate", hint: "A blue wave from the key" },
                    { id: "tactical", name: "Tactical", hint: "A small cyan ring" },
                    { id: "heal", name: "Healing", hint: "The number row fills with cyan" }]
            Line {
                required property var modelData
                text: modelData.name; hint: modelData.hint
                Btn { text: "Try"; enabled: page.ready; Accessible.name: "Try " + modelData.name; onClicked: app.tryGame(modelData.id) }
                Select { implicitWidth: 144; options: app.gameKeys[modelData.id]; value: page.g[modelData.id]; onPicked: (id) => app.setGame(modelData.id, id) }
            }
        }
        Txt { kind: "caption"; Layout.topMargin: 8; text: "Choose the keys you use in Apex. The app cannot tell if an ability was ready, or if you are typing in chat." }

        Txt { text: "Low health test"; kind: "headline"; Layout.topMargin: 32; Layout.bottomMargin: 4 }
        Line {
            text: "Listen to Apex's official live events"
            hint: page.g.live_test ? page.g.state : "Checks if your matches share health and ultimate events"
            Check { checked: page.g.live_test; Accessible.name: "Listen to live events"; onToggled: app.setGame("live_test", checked) }
        }
        Line {
            visible: page.g.live_test
            text: "Steam launch options"; hint: "Apex, Properties, General, Launch options. Remove them after the test."
            Btn { text: "Copy"; onClicked: app.copyLaunch() }
        }
    }
}
