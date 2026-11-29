pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Effects
import qs.components

Item {
    id: root

    property bool skipIntroAnimation: false
    property real blurAmount: skipIntroAnimation ? 0.0 : 0.6

    signal animationCompleted

    implicitWidth: logo.implicitWidth
    implicitHeight: logo.implicitHeight

    Logo {
        id: logo

        anchors.centerIn: parent
        transformOrigin: Item.Center
        scale: root.skipIntroAnimation ? 1.0 : 0.86
        opacity: root.skipIntroAnimation ? 1.0 : 0.0

        layer.enabled: root.blurAmount > 0
        layer.effect: MultiEffect {
            blurEnabled: true
            blur: root.blurAmount
            blurMax: 32
        }
    }

    SequentialAnimation {
        id: mainSequence

        running: root.visible
        loops: 1

        ParallelAnimation {
            NumberAnimation {
                target: logo
                property: "opacity"
                from: root.skipIntroAnimation ? 1.0 : 0.0
                to: 1.0
                duration: root.skipIntroAnimation ? 0 : 450
                easing.type: Easing.OutCubic
            }

            NumberAnimation {
                target: logo
                property: "scale"
                from: root.skipIntroAnimation ? 1.0 : 0.86
                to: 1.0
                duration: root.skipIntroAnimation ? 0 : 600
                easing.type: Easing.OutCubic
            }

            NumberAnimation {
                target: root
                property: "blurAmount"
                from: root.skipIntroAnimation ? 0.0 : 0.6
                to: 0.0
                duration: root.skipIntroAnimation ? 0 : 500
                easing.type: Easing.OutCubic
            }
        }

        ScriptAction {
            script: {
                root.animationCompleted();
                ambientPulse.start();
            }
        }
    }

    SequentialAnimation {
        id: ambientPulse

        loops: Animation.Infinite
        paused: !root.visible

        NumberAnimation {
            target: logo
            property: "scale"
            from: 1.0
            to: 1.03
            duration: 3200
            easing.type: Easing.InOutSine
        }

        NumberAnimation {
            target: logo
            property: "scale"
            from: 1.03
            to: 1.0
            duration: 3200
            easing.type: Easing.InOutSine
        }
    }
}
