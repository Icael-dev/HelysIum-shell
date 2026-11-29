import QtQuick
import QtQuick.Layouts
import HelysIum.Config
import qs.components
import qs.services
import qs.modules.lock.center

ColumnLayout {
    id: root

    required property var lock
    property real availableWidth: 0
    property real availableHeight: 0
    property bool showSideColumns: true
    readonly property real centerScale: Math.min(1, Math.max(0.25, (lock.screen?.height ?? 1440) / 1440))
    readonly property int centerWidth: computeCenterWidth(Tokens.sizes.lock.centerWidth, lock.screen?.height ?? 1440, availableWidth, showSideColumns)
    readonly property int profilePicSize: computeProfilePicSize(centerWidth, availableHeight)

    function computeCenterWidth(baseCenterWidth: real, screenHeight: real, availWidth: real, sideCols: bool): int {
        const safeH = Math.max(1, screenHeight);
        const scale = Math.min(1, Math.max(0.25, safeH / 1440));
        const preferred = Math.max(1, Math.round(baseCenterWidth * scale));
        if (availWidth <= 0)
            return preferred;
        const safeAvail = Math.max(1, Math.floor(availWidth));
        if (sideCols)
            return Math.max(1, Math.min(preferred, Math.floor(safeAvail * 0.45)));
        const expanded = Math.max(preferred, Math.min(baseCenterWidth, Math.floor(safeAvail * 0.85)));
        return Math.max(1, Math.min(expanded, safeAvail));
    }

    function computeProfilePicSize(centerW: real, availH: real): int {
        const safeW = Math.max(1, centerW);
        const fromWidth = Math.round(safeW * 0.65);
        if (availH <= 0)
            return Math.max(1, Math.min(fromWidth, 280));
        const safeH = Math.max(1, availH);
        const fromHeight = Math.round(safeH * 0.28);
        return Math.max(1, Math.min(fromWidth, fromHeight, 280));
    }

    Layout.preferredWidth: centerWidth
    Layout.alignment: Qt.AlignHCenter
    Layout.fillWidth: false
    Layout.fillHeight: true

    spacing: Math.round(Tokens.spacing.largeIncreased * Math.max(0.5, root.centerScale))

    Clock {
        Layout.alignment: Qt.AlignHCenter
        Layout.topMargin: Math.round(Tokens.padding.large * Math.max(0.5, root.centerScale))
        centerScale: root.centerScale
    }

    StyledText {
        Layout.alignment: Qt.AlignHCenter

        text: Time.format("dddd • d MMM").toUpperCase()
        color: Colours.palette.m3onSurface
        font: Tokens.font.title.builders.medium.weight(Font.DemiBold).build()
    }

    ProfilePic {
        Layout.alignment: Qt.AlignHCenter
        Layout.topMargin: Math.round(Tokens.spacing.extraExtraLarge * root.centerScale * 0.75)
        Layout.bottomMargin: Math.round(Tokens.spacing.extraLarge * root.centerScale * 0.75)
        centerWidth: root.centerWidth
        maxSize: root.profilePicSize
    }

    PasswordInput {
        Layout.alignment: Qt.AlignHCenter
        centerScale: Math.max(0.8, root.centerScale)
        centerWidth: root.centerWidth
        lock: root.lock
    }

    StateMessage {
        Layout.fillWidth: true
        pam: root.lock.pam
    }
}
