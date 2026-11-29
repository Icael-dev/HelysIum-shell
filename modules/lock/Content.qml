import QtQuick
import QtQuick.Layouts
import HelysIum.Config
import qs.components
import qs.services

RowLayout {
    id: root

    required property var lock
    readonly property bool showSideColumns: root.width >= 760

    spacing: showSideColumns ? Tokens.spacing.largeIncreased * 2 : 0

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.showSideColumns
        spacing: Tokens.spacing.medium

        WeatherInfo {
            Layout.fillWidth: true
            rootHeight: root.height
        }

        Fetch {
            Layout.fillWidth: true
            rootHeight: root.height
        }

        Media {
            Layout.fillWidth: true
            Layout.fillHeight: true
            lock: root.lock
        }
    }

    Center {
        lock: root.lock
        availableWidth: root.width
        showSideColumns: root.showSideColumns
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.showSideColumns
        spacing: Tokens.spacing.medium

        Resources {
            Layout.fillWidth: true
        }

        StyledRect {
            Layout.fillWidth: true
            Layout.fillHeight: true

            bottomRightRadius: Tokens.rounding.extraLarge
            radius: Tokens.rounding.medium
            color: Colours.tPalette.m3surfaceContainer

            NotifDock {
                lock: root.lock
            }
        }
    }
}
