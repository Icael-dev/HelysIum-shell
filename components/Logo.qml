import QtQuick
import Quickshell
import qs.services

Item {
    id: root

    readonly property real designWidth: 1287
    readonly property real designHeight: 1222

    // Kept for API compatibility with existing callers; the official HelysIum
    // logo preserves its native palette and transparency without recolouring.
    property color topColour: Colours.palette.m3primary
    property color bottomColour: Colours.palette.m3onSurface

    implicitWidth: 128
    implicitHeight: Math.round(128 * (designHeight / designWidth))

    Image {
        anchors.fill: parent
        source: Quickshell.shellPath("assets/logo.png")
        fillMode: Image.PreserveAspectFit
        asynchronous: true
        smooth: true
        mipmap: true
        cache: true
    }
}
