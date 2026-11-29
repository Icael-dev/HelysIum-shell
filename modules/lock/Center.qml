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
    property bool showSideColumns: true
    readonly property real centerScale: Math.min(1, Math.max(0.25, (lock.screen?.height ?? 1440) / 1440))
    readonly property int centerWidth: computeCenterWidth(Tokens.sizes.lock.centerWidth, lock.screen?.height ?? 1440, availableWidth, showSideColumns)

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

    Layout.preferredWidth: centerWidth
    Layout.alignment: Qt.AlignHCenter
    Layout.fillWidth: false
    Layout.fillHeight: true

    spacing: Tokens.spacing.largeIncreased

    Clock {
        Layout.alignment: Qt.AlignHCenter
        Layout.topMargin: Tokens.padding.large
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
        Layout.topMargin: Tokens.spacing.extraExtraLarge * root.centerScale
        Layout.bottomMargin: Tokens.spacing.extraLarge * root.centerScale
        centerWidth: root.centerWidth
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
