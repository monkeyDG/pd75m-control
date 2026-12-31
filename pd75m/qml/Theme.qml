pragma Singleton
import QtQuick

// Semantic tokens. 60% surface, 30% raised, 10% accent. The accent means exactly three things:
// the primary action, what is active, and the one figure that matters. Contrast: tests/test_ui.py.
QtObject {
    readonly property color surface: "#17181b"
    readonly property color raised: "#202226"
    readonly property color border: "#3a3d44"
    readonly property color outline: "#6b7079"       // edge of anything you can operate (3:1)
    readonly property color textPrimary: "#f2f3f5"
    readonly property color textSecondary: "#a5a9b1"
    readonly property color accent: "#5b9bf5"
    readonly property color accentInk: "#0c1524"
    readonly property color warning: "#e8b061"

    readonly property string face: "Segoe UI Variable Text"
    readonly property int radius: 4                  // controls; menus and sheets use twice this
    readonly property int control: 32                // height
    property Item backdrop                           // what floating glass looks through to
}
