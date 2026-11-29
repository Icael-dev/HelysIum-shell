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
        Layout.preferredWidth: 1
        Layout.minimumWidth: 0
        Layout.fillHeight: true
        visible: root.showSideColumns
        spacing: Tokens.spacing.medium

        WeatherInfo {
            id: weatherInfo

            Layout.fillWidth: true
            rootHeight: root.height
        }

        Fetch {
            Layout.fillWidth: true
            rootHeight: root.height
            compact: weatherInfo.showForecast && root.height < 840
        }

        Media {
            Layout.fillWidth: true
            Layout.fillHeight: true
            lock: root.lock
            compact: root.height < 840
        }
    }

    Center {
        lock: root.lock
        availableWidth: root.width
        availableHeight: root.height
        showSideColumns: root.showSideColumns
    }

    ColumnLayout {
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        Layout.minimumWidth: 0
        Layout.fillHeight: true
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
