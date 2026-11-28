pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import HelysIum.Components
import HelysIum.Config
import HelysIum.I18n
import qs.components
import qs.components.controls
import qs.components.misc
import qs.services

StyledRect {
    id: root

    required property var props
    required property ScreenState screenState
    readonly property real nonAnimHeight: btnLayout.implicitHeight + (errorBanner.visible ? errorBanner.implicitHeight + layout.spacing : 0) + listOrControls.implicitHeight + layout.spacing + layout.anchors.margins * 2

    implicitHeight: layout.implicitHeight + layout.anchors.margins * 2

    radius: Tokens.rounding.large
    color: Colours.tPalette.m3surfaceContainer

    Ref {
        service: Recorder
    }

    ColumnLayout {
        id: layout

        anchors.fill: parent
        anchors.margins: Tokens.padding.large
        spacing: Tokens.spacing.medium

        RowLayout {
            id: btnLayout

            spacing: Tokens.spacing.medium

            StyledRect {
                implicitWidth: implicitHeight
                implicitHeight: {
                    const h = icon.implicitHeight + Tokens.padding.small * 2;
                    return h - (h % 2);
                }

                radius: Tokens.rounding.full
                color: Recorder.state === "error" ? Colours.palette.m3errorContainer : Recorder.running ? Colours.palette.m3secondary : Colours.palette.m3secondaryContainer

                MaterialIcon {
                    id: icon

                    anchors.centerIn: parent
                    anchors.verticalCenterOffset: 1
                    text: "screen_record"
                    color: Recorder.state === "error" ? Colours.palette.m3onErrorContainer : Recorder.running ? Colours.palette.m3onSecondary : Colours.palette.m3onSecondaryContainer
                    fontStyle: Tokens.font.icon.large
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0

                StyledText {
                    Layout.fillWidth: true
                    text: Tr.tr("Screen recorder")
                    font: Tokens.font.body.medium
                    elide: Text.ElideRight
                }

                StyledText {
                    Layout.fillWidth: true
                    text: {
                        switch (Recorder.state) {
                        case "starting":
                            return Tr.trCtx("Starting...", "recorder state");
                        case "recording":
                            return Tr.trCtx("Running...", "recorder state");
                        case "paused":
                            return Tr.trCtx("Paused", "recorder state");
                        case "stopping":
                            return Tr.trCtx("Stopping...", "recorder state");
                        case "error":
                            return Tr.trCtx("Error", "recorder state");
                        default:
                            return Tr.trCtx("Ready", "recorder state");
                        }
                    }
                    color: Recorder.state === "error" ? Colours.palette.m3error : Colours.palette.m3onSurfaceVariant
                    font: Tokens.font.body.small
                    elide: Text.ElideRight
                    animate: true
                }
            }

            SplitButton {
                disabled: Recorder.running || Recorder.busy

                active: menuItems.find(m => root.props.recordingMode === m.icon + m.text) ?? menuItems[0]
                menu.onItemSelected: item => root.props.recordingMode = item.icon + item.text

                menuItems: [
                    MenuItem {
                        icon: "fullscreen"
                        text: Tr.tr("Record fullscreen")
                        activeText: Tr.trCtx("Fullscreen", "recording mode")
                        onClicked: Recorder.start()
                    },
                    MenuItem {
                        icon: "screenshot_region"
                        text: Tr.tr("Record region")
                        activeText: Tr.trCtx("Region", "recording mode")
                        onClicked: Recorder.start(["-r"])
                    },
                    MenuItem {
                        icon: "select_to_speak"
                        text: Tr.tr("Record fullscreen with sound")
                        activeText: Tr.trCtx("Fullscreen", "recording mode")
                        onClicked: Recorder.start(["-s"])
                    },
                    MenuItem {
                        icon: "volume_up"
                        text: Tr.tr("Record region with sound")
                        activeText: Tr.trCtx("Region", "recording mode")
                        onClicked: Recorder.start(["-sr"])
                    }
                ]
            }
        }

        StyledRect {
            id: errorBanner

            Layout.fillWidth: true
            implicitHeight: errorRow.implicitHeight + Tokens.padding.small * 2
            visible: Recorder.state === "error" || Recorder.lastError.length > 0
            radius: Tokens.rounding.normal
            color: Colours.palette.m3errorContainer

            RowLayout {
                id: errorRow

                anchors.fill: parent
                anchors.margins: Tokens.padding.small
                spacing: Tokens.spacing.small

                MaterialIcon {
                    text: "error"
                    color: Colours.palette.m3onErrorContainer
                    fontStyle: Tokens.font.icon.medium
                }

                StyledText {
                    Layout.fillWidth: true
                    text: Recorder.lastError.length > 0 ? Recorder.lastError : Tr.tr("Recording error")
                    color: Colours.palette.m3onErrorContainer
                    font: Tokens.font.body.small
                    wrapMode: Text.Wrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                }

                IconButton {
                    isRound: true
                    icon: "refresh"
                    disabled: Recorder.busy
                    type: IconButton.Text
                    inactiveOnColour: Colours.palette.m3onErrorContainer
                    font: Tokens.font.icon.small
                    onClicked: Recorder.refresh()
                }

                IconButton {
                    isRound: true
                    icon: "close"
                    disabled: Recorder.busy
                    type: IconButton.Text
                    inactiveOnColour: Colours.palette.m3onErrorContainer
                    font: Tokens.font.icon.small
                    onClicked: Recorder.clearError()
                }
            }
        }

        Loader {
            id: listOrControls

            property string viewMode: {
                if (Recorder.state === "recording" || Recorder.state === "paused" || Recorder.state === "stopping")
                    return "controls";
                if (Recorder.state === "starting")
                    return "starting";
                return "list";
            }

            asynchronous: true
            Layout.fillWidth: true
            Layout.preferredHeight: implicitHeight
            sourceComponent: viewMode === "controls" ? recordingControls : viewMode === "starting" ? startingControls : recordingList
            clip: Layout.preferredHeight < implicitHeight

            Behavior on Layout.preferredHeight {
                id: locHeightAnim

                enabled: false

                Anim {}
            }

            Behavior on viewMode {
                SequentialAnimation {
                    Anim {
                        target: listOrControls
                        property: "opacity"
                        to: 0
                        type: Anim.DefaultEffects
                    }
                    PropertyAction {
                        target: locHeightAnim
                        property: "enabled"
                        value: true
                    }
                    PropertyAction {}
                    ParallelAnimation {
                        SequentialAnimation {
                            PauseAnimation {
                                duration: 100
                            }
                            PropertyAction {
                                target: locHeightAnim
                                property: "enabled"
                                value: false
                            }
                        }
                        Anim {
                            target: listOrControls
                            property: "opacity"
                            to: 1
                            type: Anim.SlowEffects
                        }
                    }
                }
            }
        }
    }

    Component {
        id: recordingList

        RecordingList {
            props: root.props
            screenState: root.screenState
        }
    }

    Component {
        id: startingControls

        RowLayout {
            spacing: Tokens.spacing.medium

            StyledRect {
                radius: Tokens.rounding.full
                color: Colours.palette.m3secondaryContainer

                implicitWidth: startingBadge.implicitWidth + Tokens.padding.medium * 2
                implicitHeight: startingBadge.implicitHeight + Tokens.padding.large

                StyledText {
                    id: startingBadge

                    anchors.centerIn: parent
                    text: Tr.trCtx("STARTING", "recording status")
                    color: Colours.palette.m3onSecondaryContainer
                    font: Tokens.font.mono.small
                }
            }

            StyledText {
                Layout.fillWidth: true
                text: Tr.tr("Starting recording...")
                color: Colours.palette.m3onSurfaceVariant
                font: Tokens.font.body.medium
                elide: Text.ElideRight
            }
        }
    }

    Component {
        id: recordingControls

        RowLayout {
            spacing: Tokens.spacing.medium

            StyledRect {
                radius: Tokens.rounding.full
                color: Recorder.state === "stopping" ? Colours.palette.m3surfaceVariant : Recorder.paused ? Colours.palette.m3tertiary : Colours.palette.m3error

                implicitWidth: recText.implicitWidth + Tokens.padding.medium * 2
                implicitHeight: recText.implicitHeight + Tokens.padding.large

                StyledText {
                    id: recText

                    anchors.centerIn: parent
                    animate: true
                    text: Recorder.state === "stopping" ? Tr.trCtx("STOPPING", "recording status") : Recorder.paused ? Tr.trCtx("PAUSED", "recording status") : Tr.trCtx("REC", "recording status")
                    color: Recorder.state === "stopping" ? Colours.palette.m3onSurfaceVariant : Recorder.paused ? Colours.palette.m3onTertiary : Colours.palette.m3onError
                    font: Tokens.font.mono.small
                }

                Behavior on implicitWidth {
                    Anim {}
                }

                SequentialAnimation on opacity {
                    running: Recorder.state === "recording"
                    alwaysRunToEnd: true
                    loops: Animation.Infinite

                    Anim {
                        from: 1
                        to: 0
                        duration: Tokens.anim.durations.large
                        easing: Tokens.anim.emphasizedAccel
                    }
                    Anim {
                        from: 0
                        to: 1
                        duration: Tokens.anim.durations.extraLarge
                        easing: Tokens.anim.emphasizedDecel
                    }
                }
            }

            StyledText {
                Layout.fillWidth: true
                text: {
                    if (Recorder.state === "stopping")
                        return Tr.tr("Stopping recording...");

                    const elapsed = Recorder.elapsed;

                    const hours = Math.floor(elapsed / 3600);
                    const mins = Math.floor((elapsed % 3600) / 60);
                    const secs = Math.floor(elapsed % 60).toString().padStart(2, "0");

                    let time;
                    if (hours > 0)
                        time = `${hours}:${mins.toString().padStart(2, "0")}:${secs}`;
                    else
                        time = `${mins}:${secs}`;

                    // TRANSLATORS: %1 = elapsed recording duration, e.g. 01:23
                    return Tr.tr("Recording for %1").arg(time);
                }
                font: Tokens.font.body.medium
                elide: Text.ElideMiddle
            }

            ButtonRow {
                spacing: Tokens.spacing.extraSmall

                IconButton {
                    shapeMorph: true
                    isRound: true
                    label.animate: true
                    icon: Recorder.paused ? "play_arrow" : "pause"
                    isToggle: true
                    checked: Recorder.paused
                    disabled: Recorder.busy || Recorder.state === "stopping"
                    type: IconButton.Tonal
                    font: Tokens.font.icon.medium
                    onClicked: {
                        Recorder.togglePause();
                        internalChecked = Recorder.paused;
                    }

                    implicitWidth: {
                        // Ensure even size so icon is centered properly
                        const h = label.implicitHeight + Tokens.padding.large * 2;
                        if (h % 2 !== 0)
                            return h + 1;
                        return h;
                    }
                }

                IconButton {
                    shapeMorph: true
                    isRound: true
                    icon: "stop"
                    disabled: Recorder.busy || Recorder.state === "stopping"
                    inactiveColour: Colours.palette.m3error
                    inactiveOnColour: Colours.palette.m3onError
                    font: Tokens.font.icon.medium
                    onClicked: Recorder.stop()

                    implicitWidth: {
                        // Ensure even size so icon is centered properly
                        const h = label.implicitHeight + Tokens.padding.large * 2;
                        if (h % 2 !== 0)
                            return h + 1;
                        return h;
                    }
                }
            }
        }
    }
}
