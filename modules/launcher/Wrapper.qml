pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import HelysIum.Config
import qs.components
import qs.modules.launcher.services

Item {
    id: root

    required property ShellScreen screen
    required property ScreenState screenState
    required property var panels

    readonly property bool shouldBeActive: screenState.launcher && Config.launcher.enabled

    readonly property real maxHeight: computeMaxHeight(screen.height, Config.border.thickness, screenState.dashboard, panels.dashboard.nonAnimHeight)
    readonly property real maxWidth: Math.max(1, Math.floor(screen.width * 0.9))

    property real offsetScale: shouldBeActive ? 0 : 1

    function computeMaxHeight(screenHeight: real, borderThickness: real, dashboardOpen: bool, dashboardHeight: real): real {
        const safeH = Math.max(1, screenHeight);
        const upperBound = Math.max(1, safeH - Math.max(0, borderThickness) * 2);
        let max = upperBound;
        if (dashboardOpen)
            max -= Math.max(0, dashboardHeight);
        return Math.max(1, Math.min(max, upperBound));
    }

    onShouldBeActiveChanged: {
        if (shouldBeActive)
            implicitHeight = Qt.binding(() => content.implicitHeight);
        else
            implicitHeight = implicitHeight; // Break binding during close anim
    }

    visible: offsetScale < 1
    anchors.bottomMargin: (-implicitHeight - 5) * offsetScale
    implicitHeight: content.implicitHeight
    implicitWidth: content.implicitWidth || Math.min(630, maxWidth) // Hard coded fallback for first open
    opacity: 1 - offsetScale

    Component.onCompleted: Qt.callLater(() => Apps) // Load apps on init

    Behavior on offsetScale {
        Anim {}
    }

    Loader {
        id: content

        anchors.top: parent.top
        anchors.horizontalCenter: parent.horizontalCenter

        active: root.shouldBeActive || root.visible

        sourceComponent: Content {
            screenState: root.screenState
            panels: root.panels
            maxHeight: root.maxHeight
            maxWidth: root.maxWidth
        }
    }
}
