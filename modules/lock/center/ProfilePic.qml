pragma ComponentBehavior: Bound

import QtQuick
import M3Shapes
import HelysIum
import HelysIum.Config
import HelysIum.Multimedia
import qs.components
import qs.components.effects
import qs.services
import qs.utils

Item {
    id: root

    required property int centerWidth
    property int maxSize: 0
    readonly property color bgColour: Colours.tPalette.m3surfaceContainerHighest

    implicitWidth: maxSize > 0 ? maxSize : Math.round(centerWidth * 0.7)
    implicitHeight: {
        CUtils.dependency(shape.height); // Force update when shape height changes
        return shape.pathBounds().height;
    }

    MaterialShape {
        id: shape

        anchors.centerIn: parent
        implicitSize: root.implicitWidth

        shape: MaterialShape.ClamShell
        color: Qt.alpha(root.bgColour, 1)
        opacity: root.bgColour.a
        layer.enabled: true
    }

    MaterialIcon {
        anchors.centerIn: parent

        text: "person"
        color: Colours.palette.m3onSurfaceVariant
        fontStyle: Tokens.font.icon.size(Math.max(12, Math.round(root.implicitWidth * 0.35))).build()
        visible: !pfp.ready
    }

    Visual {
        id: pfp

        anchors.fill: shape
        source: `${Paths.home}/.face`

        layer.enabled: true
        layer.effect: Mask {
            maskSource: shape
        }
    }
}
