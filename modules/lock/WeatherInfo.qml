import QtQuick
import HelysIum.Config
import qs.components
import qs.services
import qs.modules.lock.weather

StyledRect {
    id: root

    required property int rootHeight

    implicitHeight: brief.implicitHeight + Tokens.padding.extraLarge * 2
    radius: Tokens.rounding.extraExtraLarge
    color: Colours.tPalette.m3surfaceContainer

    Timer {
        running: true
        triggeredOnStart: true
        repeat: true
        interval: 900000 // 15 minutes
        onTriggered: Weather.reload()
    }

    BriefInfo {
        id: brief

        anchors.centerIn: parent
        rootHeight: root.rootHeight
    }
}
