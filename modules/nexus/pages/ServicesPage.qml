import QtQuick
import QtQuick.Layouts
import Quickshell
import HelysIum.Config
import HelysIum.I18n
import HelysIum.Services
import qs.components.controls
import qs.services
import qs.modules.nexus.common

PageBase {
    id: root

    // Lyrics backends, ordered to match config::LyricsBackend (Auto, Local, LRCLIB, NetEase)
    readonly property list<MenuItem> lyricsItems: [
        MenuItem {
            text: Tr.trCtx("Auto", "lyrics backend")
        },
        MenuItem {
            text: Tr.trCtx("Local", "lyrics backend")
        },
        MenuItem {
            text: "LRCLIB"
        },
        MenuItem {
            text: "NetEase"
        }
    ]

    // GPU types, ordered to match config::GpuType (Auto, Nvidia, Generic, None)
    readonly property list<MenuItem> gpuItems: [
        MenuItem {
            text: Tr.trCtx("Auto", "gpu type")
        },
        MenuItem {
            text: "NVIDIA"
        },
        MenuItem {
            text: Tr.trCtx("Generic", "gpu type")
        },
        MenuItem {
            text: Tr.trCtx("None", "gpu type")
        }
    ]

    readonly property list<int> sleepDelayPresets: [0, 5, 10, 15, 20, 30, 45, 60]
    readonly property string adminSleepOverride: SessionManager.detectAdminSleepOverride()
    readonly property list<MenuItem> sleepDelayItems: [
        MenuItem {
            text: Tr.tr("Disabled (suspend only)")
        },
        MenuItem {
            text: Tr.tr("5 minutes")
        },
        MenuItem {
            text: Tr.tr("10 minutes")
        },
        MenuItem {
            text: Tr.tr("15 minutes")
        },
        MenuItem {
            text: Tr.tr("20 minutes")
        },
        MenuItem {
            text: Tr.tr("30 minutes")
        },
        MenuItem {
            text: Tr.tr("45 minutes")
        },
        MenuItem {
            text: Tr.tr("60 minutes")
        },
        MenuItem {
            text: Tr.tr("Custom")
        }
    ]

    function sleepDelayPresetIndex(minutes: int): int {
        const idx = sleepDelayPresets.indexOf(minutes);
        return idx >= 0 ? idx : sleepDelayPresets.length;
    }

    title: Tr.tr("Services")

    ColumnLayout {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        width: root.cappedWidth
        spacing: Tokens.spacing.extraSmall / 2

        // Detected running players, used as default-player options
        Variants {
            id: playerVariants

            model: [...new Set(Players.list.map(p => Players.getIdentity(p)).filter(id => id))]

            MenuItem {
                required property string modelData

                text: modelData
                icon: modelData === GlobalConfig.services.defaultPlayer ? "check" : ""
                activeIcon: "music_note"
            }
        }

        // Notifications
        SectionHeader {
            first: true
            text: Tr.tr("Notifications")
        }

        NavRow {
            first: true
            last: true
            icon: "notifications"
            text: Tr.tr("Notifications")
            subtext: Tr.tr("Notifications, toasts, timeouts")
            onClicked: root.nState.openSubPage(1)
        }

        // Polling
        SectionHeader {
            text: Tr.tr("Polling")
        }

        StepperRow {
            first: true
            label: Tr.tr("Media refresh")
            // TRANSLATORS: ms is the millisecond unit, leave it untranslated
            subtext: Tr.tr("How often the media position updates (ms)")
            value: GlobalConfig.dashboard.mediaUpdateInterval
            from: 100
            to: 2000
            stepSize: 50
            onMoved: v => GlobalConfig.dashboard.mediaUpdateInterval = v
        }

        StepperRow {
            label: Tr.tr("System stats refresh")
            // TRANSLATORS: CPU and GPU are hardware abbreviations, leave them untranslated
            subtext: Tr.tr("CPU, memory and GPU update interval (seconds)")
            value: GlobalConfig.dashboard.resourceUpdateInterval / 1000
            from: 0.5
            to: 10
            stepSize: 0.5
            onMoved: v => GlobalConfig.dashboard.resourceUpdateInterval = Math.round(v * 1000)
        }

        StepperRow {
            last: true
            label: Tr.tr("Wi-Fi rescan")
            subtext: Tr.tr("How often available networks are rescanned (seconds)")
            value: GlobalConfig.nexus.networkRescanInterval / 1000
            from: 5
            to: 120
            stepSize: 5
            onMoved: v => GlobalConfig.nexus.networkRescanInterval = Math.round(v * 1000)
        }

        // Media & lyrics
        SectionHeader {
            text: Tr.tr("Media & lyrics")
        }

        SelectRow {
            first: true
            label: Tr.tr("Lyrics backend")
            subtext: Tr.tr("Source used to fetch synced lyrics")
            menuItems: root.lyricsItems
            active: root.lyricsItems[Lyrics.preferredBackend] ?? root.lyricsItems[0]
            onSelected: item => Lyrics.preferredBackend = root.lyricsItems.indexOf(item)
        }

        SelectRow {
            last: true
            label: Tr.tr("Default player")
            subtext: Tr.tr("Preferred media player when several are open")
            menuItems: playerVariants.instances
            active: menuItems.find(i => i.text === GlobalConfig.services.defaultPlayer) ?? null
            fallbackIcon: "music_note"
            fallbackText: GlobalConfig.services.defaultPlayer || Tr.trCtx("Auto", "default media player")
            onSelected: item => GlobalConfig.services.defaultPlayer = item.text
        }

        // Input increments
        SectionHeader {
            text: Tr.tr("Input increments")
        }

        StepperRow {
            first: true
            label: Tr.tr("Volume step")
            subtext: Tr.tr("Amount the volume changes per scroll (%)")
            value: Math.round(GlobalConfig.services.audioIncrement * 100)
            from: 1
            to: 50
            stepSize: 1
            onMoved: v => GlobalConfig.services.audioIncrement = v / 100
        }

        StepperRow {
            label: Tr.tr("Brightness step")
            subtext: Tr.tr("Amount the brightness changes per scroll (%)")
            value: Math.round(GlobalConfig.services.brightnessIncrement * 100)
            from: 1
            to: 50
            stepSize: 1
            onMoved: v => GlobalConfig.services.brightnessIncrement = v / 100
        }

        StepperRow {
            last: true
            label: Tr.tr("Max volume")
            subtext: Tr.tr("Upper limit for output volume (%)")
            value: Math.round(GlobalConfig.services.maxVolume * 100)
            from: 50
            to: 200
            stepSize: 5
            onMoved: v => GlobalConfig.services.maxVolume = v / 100
        }

        // Service tuning
        SectionHeader {
            text: Tr.tr("Service tuning")
        }

        StepperRow {
            first: true
            // TRANSLATORS: bars of a spectrum analyser, not the taskbar
            label: Tr.tr("Visualiser bars")
            subtext: Tr.tr("Number of bars in the audio visualisers")
            value: GlobalConfig.services.visualiserBars
            from: 10
            to: 120
            stepSize: 2
            onMoved: v => GlobalConfig.services.visualiserBars = v
        }

        ToggleRow {
            text: Tr.tr("Smart colour scheme")
            subtext: Tr.tr("Derive theme mode and variant from the wallpaper")
            checked: GlobalConfig.services.smartScheme
            onToggled: GlobalConfig.services.smartScheme = checked
        }

        SelectRow {
            last: true
            label: Tr.tr("GPU")
            subtext: Gpu.name ? Tr.tr("Monitoring: %1").arg(Gpu.name) : Tr.tr("Override for GPU type")
            menuOnTop: true
            menuItems: root.gpuItems
            active: root.gpuItems[GlobalConfig.services.gpuType]
            onSelected: item => GlobalConfig.services.gpuType = root.gpuItems.indexOf(item)
        }

        // Power & sleep
        SectionHeader {
            text: Tr.tr("Power & sleep")
        }

        SelectRow {
            first: true
            last: GlobalConfig.session.suspendHibernateDelayMinutes <= 0 && !root.adminSleepOverride
            label: Tr.tr("Suspend then hibernate delay")
            subtext: Tr.tr("Applies to system sleep: hibernate automatically after this delay")
            menuOnTop: true
            menuItems: root.sleepDelayItems
            active: root.sleepDelayItems[root.sleepDelayPresetIndex(GlobalConfig.session.suspendHibernateDelayMinutes)]
            onSelected: item => {
                const idx = root.sleepDelayItems.indexOf(item);
                if (idx >= 0 && idx < root.sleepDelayPresets.length)
                    GlobalConfig.session.suspendHibernateDelayMinutes = root.sleepDelayPresets[idx];
                else if (GlobalConfig.session.suspendHibernateDelayMinutes <= 0)
                    GlobalConfig.session.suspendHibernateDelayMinutes = 15;
            }
        }

        StepperRow {
            visible: GlobalConfig.session.suspendHibernateDelayMinutes > 0
            last: !root.adminSleepOverride
            label: Tr.tr("Custom hibernation delay")
            subtext: Tr.tr("Delay before hibernating during system sleep (minutes, 5–240)")
            value: SessionManager.normalizeSuspendHibernateDelay(GlobalConfig.session.suspendHibernateDelayMinutes)
            from: 5
            to: 240
            stepSize: 1
            onMoved: v => GlobalConfig.session.suspendHibernateDelayMinutes = SessionManager.normalizeSuspendHibernateDelay(Math.round(v))
        }

        InfoRow {
            visible: root.adminSleepOverride !== ""
            last: true
            label: Tr.tr("System override detected")
            value: `/etc/systemd/sleep.conf.d/${root.adminSleepOverride}`
        }
    }
}
