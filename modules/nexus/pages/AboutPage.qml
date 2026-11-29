import QtQuick
import QtQuick.Layouts
import Quickshell.Io
import HelysIum
import HelysIum.Config
import HelysIum.I18n
import qs.components
import qs.services
import qs.utils
import qs.modules.nexus.common

PageBase {
    id: root

    property string quickshellVersion
    property string cliVersion

    function parseCliVersion(rawText: string): string {
        const text = (rawText || "").trim();
        if (!text)
            return "";
        const direct = text.match(/HelysIum-cli:\s*v?(\d+(?:\.\d+)*)/i);
        if (direct)
            return direct[1];
        const pkg = text.match(/helysium-cli\S*\s+(\d+(?:\.\d+)*)/i);
        return pkg ? pkg[1] : "";
    }

    title: Tr.tr("About")

    ColumnLayout {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        width: root.cappedWidth
        spacing: Tokens.spacing.extraSmall / 2

        // e.g. "Quickshell 0.3.0 (revision ...)"
        Process {
            running: true
            command: ["quickshell", "--version"]
            stdout: StdioCollector {
                onStreamFinished: root.quickshellVersion = text.trim().split(" ")[1] ?? ""
            }
        }

        // Parsed from `helysium --version`; the sh wrapper avoids a warning when
        // the CLI isn't installed or fails to launch
        Process {
            running: true
            command: ["sh", "-c", "helysium --version 2>/dev/null"]
            stdout: StdioCollector {
                onStreamFinished: root.cliVersion = root.parseCliVersion(text)
            }
        }

        // Hero
        ConnectedRect {
            Layout.fillWidth: true
            first: true
            last: true
            implicitHeight: hero.implicitHeight + Tokens.padding.extraLarge * 2

            ColumnLayout {
                id: hero

                anchors.centerIn: parent
                width: parent.width - Tokens.padding.largeIncreased * 2
                spacing: Tokens.spacing.small

                AnimatedLogo {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: implicitWidth
                    Layout.preferredHeight: implicitHeight
                }

                StyledText {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: Tokens.spacing.small
                    text: "HelysIum"
                    font: Tokens.font.headline.builders.large.width(110).build()
                }

                StyledText {
                    Layout.alignment: Qt.AlignHCenter
                    text: CUtils.version ? `v${CUtils.version}` : "…"
                    color: Colours.palette.m3onSurfaceVariant
                    font: Tokens.font.body.medium
                }
            }
        }

        // System
        SectionHeader {
            text: Tr.tr("System")
        }

        InfoRow {
            first: true
            label: Tr.tr("Hostname")
            value: SysInfo.hostname
        }

        InfoRow {
            label: Tr.trCtx("Device", "system model name")
            value: SysInfo.device
        }

        InfoRow {
            label: Tr.tr("Distro")
            value: SysInfo.osPrettyName || SysInfo.osName
        }

        InfoRow {
            label: Tr.tr("Kernel")
            value: SysInfo.kernel
        }

        InfoRow {
            last: true
            // TRANSLATORS: BIOS or UEFI firmware version
            label: Tr.tr("Firmware")
            value: SysInfo.firmware
        }

        // Software
        SectionHeader {
            text: Tr.tr("Software")
        }

        InfoRow {
            first: true
            label: Tr.trCtx("Shell", "the helysium shell itself, not a unix shell")
            value: CUtils.version || "…"
        }

        InfoRow {
            label: Tr.trCtx("CLI", "the helysium command line tool")
            value: root.cliVersion || "…"
        }

        InfoRow {
            label: "Quickshell"
            value: root.quickshellVersion || "…"
        }

        InfoRow {
            last: true
            label: "Qt"
            value: CUtils.qtVersion || "…"
        }

        // Credits
        SectionHeader {
            text: Tr.tr("Credits")
        }

        InfoRow {
            first: true
            label: Tr.tr("License")
            value: "GPL-3.0-only"
        }

        InfoRow {
            label: Tr.tr("Project")
            value: "HelysIum (Icael-dev)"
        }

        InfoRow {
            last: true
            label: Tr.tr("Upstream")
            value: "Based on caelestia-dots/shell (see NOTICE)"
        }
    }
}
