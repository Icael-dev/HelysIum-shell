pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import HelysIum
import HelysIum.Config
import qs.components

Item {
    id: root

    required property ScreenState screenState
    readonly property Props props: Props {}

    readonly property bool shouldBeActive: screenState.sidebar && Config.sidebar.enabled
    readonly property real resolvedWidth: computePanelWidth(Tokens.sizes.sidebar.width, parent?.width ?? (QsWindow.window?.width ?? 0))
    property real offsetScale: shouldBeActive ? 0 : 1

    function computePanelWidth(preferredWidth: real, availableWidth: real): real {
        const pref = Math.max(1, preferredWidth);
        if (availableWidth <= 0)
            return pref;
        return Math.max(1, Math.min(pref, Math.floor(availableWidth * 0.7)));
    }

    visible: offsetScale < 1
    anchors.rightMargin: (-implicitWidth - 5) * offsetScale
    implicitWidth: resolvedWidth
    opacity: 1 - offsetScale

    Behavior on offsetScale {
        Anim {}
    }

    Loader {
        id: content

        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.leftMargin: Tokens.padding.large
        anchors.margins: CUtils.clamp(anchors.leftMargin - Config.border.thickness, 0, anchors.leftMargin)
        anchors.bottomMargin: 0

        active: root.shouldBeActive || root.visible

        sourceComponent: Content {
            implicitWidth: Math.max(1, root.implicitWidth - content.anchors.leftMargin - content.anchors.margins)
            props: root.props
            screenState: root.screenState
        }
    }
}
