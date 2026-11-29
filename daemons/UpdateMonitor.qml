import QtQuick
import Quickshell
import Quickshell.Io
import HelysIum
import HelysIum.I18n

Scope {
    id: root

    readonly property string markerPath: Quickshell.env("HELYSIUM_UPDATE_MARKER_PATH") || "/run/helysium-shell/update-marker"

    property bool initialLoadDone: false
    property real initialTimestamp: 0
    property real lastNotifiedTimestamp: 0
    property string pendingVersion: ""
    property bool restartInProgress: false

    function parseMarker(rawText: string): var {
        const trimmed = (rawText || "").trim();
        if (!trimmed)
            return null;

        try {
            const parsed = JSON.parse(trimmed);
            if (!parsed || typeof parsed !== "object")
                return null;
            const ts = Number(parsed.timestamp);
            if (!Number.isFinite(ts) || ts <= 0)
                return null;
            const ver = typeof parsed.version === "string" ? parsed.version.trim() : "";
            return {
                version: ver,
                timestamp: ts
            };
        } catch (e) {
            return null;
        }
    }

    function handleMarkerContent(rawText: string): void {
        const marker = root.parseMarker(rawText);
        if (!marker) {
            if (!root.initialLoadDone)
                root.initialLoadDone = true;
            return;
        }

        // Ignore any marker that already existed before this shell instance started
        // (e.g. upgrade happened while shell was stopped or right before install.sh restarted it).
        if (!root.initialLoadDone) {
            root.initialTimestamp = marker.timestamp;
            root.initialLoadDone = true;
            return;
        }

        if (marker.timestamp <= root.initialTimestamp || marker.timestamp <= root.lastNotifiedTimestamp)
            return;

        root.lastNotifiedTimestamp = marker.timestamp;
        root.pendingVersion = marker.version;
        root.showUpdateNotification(marker.version);
    }

    function showUpdateNotification(version: string): void {
        if (notifyProc.running)
            return;

        const body = version && version !== "unknown"
            ? Tr.tr("Version %1 was installed. Restart the shell to apply the update.").arg(version)
            : Tr.tr("A new version was installed. Restart the shell to apply the update.");

        notifyProc.command = [
            "notify-send",
            "-a", "HelysIum",
            "-i", "system-software-update",
            "-u", "normal",
            "--action=restart=" + Tr.tr("Restart Shell"),
            Tr.tr("HelysIum-shell updated"),
            body
        ];
        notifyProc.running = true;
    }

    function triggerUserRestart(): void {
        if (root.restartInProgress)
            return;

        root.restartInProgress = true;
        Quickshell.execDetached(["helysium", "shell", "-r", "-d"]);
        restartWatchdog.restart();
    }

    FileView {
        id: markerFile

        path: root.markerPath
        watchChanges: true

        onFileChanged: reload()
        onLoaded: root.handleMarkerContent(text())
        onLoadFailed: {
            if (!root.initialLoadDone)
                root.initialLoadDone = true;
        }
    }

    // Periodic check so a marker created after shell startup (when the file did
    // not exist yet for FileView to watch) is detected promptly after pacman/AUR upgrades.
    Timer {
        id: pollTimer

        interval: 15000
        repeat: true
        running: true
        onTriggered: {
            if (!root.restartInProgress)
                markerFile.reload();
        }
    }

    Process {
        id: notifyProc

        stdout: StdioCollector {
            onStreamFinished: {
                if (text.trim() === "restart")
                    root.triggerUserRestart();
            }
        }

        onExited: code => {
            if (code !== 0)
                Toaster.toast(Tr.tr("HelysIum-shell updated"), Tr.tr("Run 'helysium shell -r -d' to apply the update"), "system_update", Toast.Info);
        }
    }

    Timer {
        id: restartWatchdog

        interval: 10000
        repeat: false
        onTriggered: {
            root.restartInProgress = false;
            Toaster.toast(Tr.tr("Shell restart failed"), Tr.tr("Run 'helysium shell -r -d' manually to apply the update"), "error", Toast.Error);
        }
    }
}
