pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import HelysIum.Config
import qs.components

Item {
    id: root

    required property ScreenState screenState
    required property bool sidebarVisible
    readonly property real nonAnimWidth: content.implicitWidth

    readonly property bool shouldBeActive: screenState.session && Config.session.enabled
    property real offsetScale: shouldBeActive ? 0 : 1
    property real sidebarOffset: sidebarVisible ? 14 : 0

    function computeSessionHeight(preferredHeight: real, screenHeight: real): real {
        const pref = Math.max(1, preferredHeight);
        if (screenHeight <= 0)
            return pref;
        return Math.max(1, Math.min(pref, Math.floor(screenHeight * 0.9)));
    }

    visible: offsetScale < 1
    anchors.rightMargin: (-implicitWidth - 5 - sidebarOffset) * offsetScale
    implicitWidth: content.implicitWidth
    implicitHeight: computeSessionHeight(content.implicitHeight || 510, (QsWindow.window as QsWindow)?.screen?.height ?? 0) // Hard coded fallback for first open
    opacity: 1 - offsetScale

    Behavior on offsetScale {
        Anim {}
    }

    Loader {
        id: content

        anchors.verticalCenter: parent.verticalCenter
        anchors.left: parent.left

        active: root.shouldBeActive || root.visible

        sourceComponent: Content {
            screenState: root.screenState
        }
    }
}
