import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Hyprland
import HelysIum.Config
import qs.components
import qs.services

Item {
    id: root

    required property ShellScreen screen
    required property HyprlandToplevel client
    readonly property var resolvedSize: computeWindowInfoSize(screen?.width ?? 0, screen?.height ?? 0, Tokens.sizes.winfo.heightMult, child.implicitWidth, Tokens.sizes.winfo.detailsWidth)

    function computeWindowInfoSize(screenWidth: real, screenHeight: real, heightMult: real, preferredWidth: real, baseDetailsWidth: real): var {
        const safeW = Math.max(1, screenWidth);
        const safeH = Math.max(1, screenHeight);
        const maxW = Math.max(1, Math.floor(safeW * 0.9));
        const maxH = Math.max(1, Math.floor(safeH * 0.9));
        const height = Math.max(1, Math.min(Math.round(safeH * heightMult), maxH));
        const width = Math.max(1, Math.min(Math.max(1, preferredWidth), maxW));
        const detailsWidth = Math.max(1, Math.min(baseDetailsWidth, Math.floor(maxW * 0.5)));
        return {
            width: width,
            height: height,
            detailsWidth: detailsWidth
        };
    }

    implicitWidth: resolvedSize.width
    implicitHeight: resolvedSize.height

    RowLayout {
        id: child

        anchors.fill: parent
        anchors.margins: Tokens.padding.large

        spacing: Tokens.spacing.medium

        Preview {
            screen: root.screen
            client: root.client
        }

        ColumnLayout {
            spacing: Tokens.spacing.medium

            Layout.preferredWidth: root.resolvedSize.detailsWidth
            Layout.fillHeight: true

            StyledRect {
                Layout.fillWidth: true
                Layout.fillHeight: true

                color: Colours.tPalette.m3surfaceContainer
                radius: Tokens.rounding.large
                clip: true

                Details {
                    client: root.client
                }
            }

            StyledRect {
                Layout.fillWidth: true
                Layout.preferredHeight: buttons.implicitHeight

                color: Colours.tPalette.m3surfaceContainer
                radius: Tokens.rounding.large

                Buttons {
                    id: buttons

                    client: root.client
                }
            }
        }
    }
}
