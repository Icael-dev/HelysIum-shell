pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import qs.services

Singleton {
    id: root

    readonly property alias state: props.state
    readonly property alias running: props.running
    readonly property alias paused: props.paused
    readonly property alias elapsed: props.elapsed
    readonly property alias pid: props.pid
    readonly property alias lastError: props.lastError
    readonly property alias lastOutputPath: props.lastOutputPath
    readonly property bool busy: props.state === "starting" || props.state === "stopping" || commandProc.running
    property int refCount: 0

    // Internal transition & process bookkeeping
    property string _pendingAction: ""
    property int _commandSeq: 0
    property int _handledCommandSeq: 0
    property int _commandTimeoutSeq: 0
    property bool _commandExited: false
    property bool _commandTimedOut: false
    property string _commandStdout: ""
    property string _commandStderr: ""

    property int _statusSeq: 0
    property int _handledStatusSeq: 0
    property int _statusTimeoutSeq: 0
    property bool _statusExited: false
    property bool _statusTimedOut: false
    property string _statusStdout: ""
    property string _statusStderr: ""

    function start(extraArgs = []): void {
        if (commandProc.running || props.state === "starting" || props.state === "stopping" || props.running)
            return;

        const args = extraArgs ? Array.from(extraArgs) : [];
        const hasRegion = args.some(a => a === "-r" || a === "--region" || (a.startsWith("-") && !a.startsWith("--") && a.includes("r")));

        props.state = "starting";
        props.running = false;
        props.paused = false;
        props.elapsed = 0;
        props.pid = -1;
        props.lastError = "";

        _runCommand("start", ["helysium", "record", "start", ...args, "--json"], hasRegion ? 120000 : 15000);
    }

    function stop(): void {
        if (commandProc.running || props.state === "starting" || props.state === "stopping")
            return;

        props.state = "stopping";
        props.running = false;
        props.paused = false;

        _runCommand("stop", ["helysium", "record", "stop", "--json"], 20000);
    }

    function pause(): void {
        if (commandProc.running || props.state !== "recording")
            return;

        _runCommand("pause", ["helysium", "record", "pause", "--json"], 10000);
    }

    function resume(): void {
        if (commandProc.running || props.state !== "paused")
            return;

        _runCommand("resume", ["helysium", "record", "resume", "--json"], 10000);
    }

    function togglePause(): void {
        if (props.state === "paused")
            resume();
        else if (props.state === "recording")
            pause();
    }

    function refresh(): void {
        if (statusProc.running || commandProc.running)
            return;

        _runStatus(["helysium", "record", "status", "--json"]);
    }

    function clearError(): void {
        if (statusProc.running || commandProc.running)
            return;

        _runStatus(["helysium", "record", "status", "--json", "--clear-error"]);
    }

    function _runCommand(action: string, cmd: list<string>, timeoutMs: int): void {
        // Invalidate any in-flight status poll so a late response cannot overwrite this command
        _statusSeq += 1;
        _handledStatusSeq = _statusSeq;
        statusTimeout.stop();

        _commandSeq += 1;
        _commandTimeoutSeq = _commandSeq;
        _pendingAction = action;
        _commandExited = false;
        _commandTimedOut = false;
        _commandStdout = "";
        _commandStderr = "";
        commandTimeout.interval = timeoutMs;
        commandTimeout.restart();
        commandProc.exec(cmd);
    }

    function _runStatus(cmd: list<string>): void {
        _statusSeq += 1;
        _statusTimeoutSeq = _statusSeq;
        _statusExited = false;
        _statusTimedOut = false;
        _statusStdout = "";
        _statusStderr = "";
        statusTimeout.restart();
        statusProc.exec(cmd);
    }

    function _parsePayload(rawText: string): var {
        const trimmed = (rawText || "").trim();
        if (!trimmed)
            return null;

        const lines = trimmed.split("\n");
        for (let i = lines.length - 1; i >= 0; i--) {
            const line = lines[i].trim();
            if (!line)
                continue;
            try {
                const parsed = JSON.parse(line);
                if (parsed && typeof parsed === "object" && typeof parsed.state === "string") {
                    if (["idle", "recording", "paused", "error"].includes(parsed.state))
                        return parsed;
                }
            } catch (e) {
                return null;
            }
            break;
        }
        return null;
    }

    function _setError(message: string): void {
        props.state = "error";
        props.running = false;
        props.paused = false;
        props.pid = -1;
        props.lastError = message;
    }

    function _applyCliPayload(payload: var, preserveError: bool): void {
        const cliState = payload.state;

        if (cliState === "recording") {
            props.state = "recording";
            props.running = true;
            props.paused = false;
            props.pid = typeof payload.pid === "number" ? payload.pid : -1;
            props.elapsed = typeof payload.elapsed === "number" && payload.elapsed >= 0 ? payload.elapsed : 0;
            if (!preserveError)
                props.lastError = "";
        } else if (cliState === "paused") {
            props.state = "paused";
            props.running = true;
            props.paused = true;
            props.pid = typeof payload.pid === "number" ? payload.pid : -1;
            props.elapsed = typeof payload.elapsed === "number" && payload.elapsed >= 0 ? payload.elapsed : props.elapsed;
            if (!preserveError)
                props.lastError = "";
        } else if (cliState === "idle") {
            props.state = "idle";
            props.running = false;
            props.paused = false;
            props.pid = -1;
            props.elapsed = 0;
            if (typeof payload.output_path === "string" && payload.output_path.length > 0)
                props.lastOutputPath = payload.output_path;
            if (!preserveError)
                props.lastError = "";
        } else if (cliState === "error") {
            const errMsg = typeof payload.error === "string" && payload.error.length > 0
                ? payload.error
                : "Recorder error";
            _setError(errMsg);
        }
    }

    function _handleCommandExit(seq: int, code: int): void {
        if (seq !== _commandSeq || seq === _handledCommandSeq)
            return;
        _handledCommandSeq = seq;

        const action = _pendingAction;
        _pendingAction = "";

        if (_commandTimedOut) {
            _setError(`Recorder command '${action}' timed out`);
            Qt.callLater(refresh);
            return;
        }

        const stdoutText = _commandStdout || commandStdoutCollector.text || "";
        const stderrText = (_commandStderr || commandStderrCollector.text || "").trim();
        const payload = _parsePayload(stdoutText);

        if (code === 0) {
            if (payload) {
                _applyCliPayload(payload, false);
            } else {
                _setError(`Invalid JSON response from helysium record ${action}`);
                Qt.callLater(refresh);
            }
            return;
        }

        if (code === 2) {
            // Cancelled by user (e.g. slurp cancelled): not an error
            props.state = "idle";
            props.running = false;
            props.paused = false;
            props.pid = -1;
            props.elapsed = 0;
            props.lastError = "";
            return;
        }

        if (code === 3) {
            // Conflict: never treat as success; surface error and reconcile with authoritative CLI state
            const conflictMsg = (payload && typeof payload.error === "string" && payload.error.length > 0)
                ? payload.error
                : (stderrText.length > 0 ? stderrText : `Recorder conflict during '${action}'`);
            props.lastError = conflictMsg;
            if (payload && payload.state !== "error") {
                _applyCliPayload(payload, true);
            } else {
                props.state = "error";
                props.running = false;
                props.paused = false;
                Qt.callLater(refresh);
            }
            return;
        }

        // Exit code 1 or unexpected non-zero exit code
        const errMsg = (payload && typeof payload.error === "string" && payload.error.length > 0)
            ? payload.error
            : (stderrText.length > 0 ? stderrText : `helysium record ${action} failed (exit code ${code})`);
        _setError(errMsg);
    }

    function _handleStatusExit(seq: int, code: int): void {
        if (seq !== _statusSeq || seq === _handledStatusSeq)
            return;
        _handledStatusSeq = seq;

        // Ignore stale poll results if an explicit command started in the meantime
        if (commandProc.running || _pendingAction.length > 0)
            return;

        if (_statusTimedOut) {
            _setError("Recorder status check timed out");
            return;
        }

        const stdoutText = _statusStdout || statusStdoutCollector.text || "";
        const stderrText = (_statusStderr || statusStderrCollector.text || "").trim();
        const payload = _parsePayload(stdoutText);

        if (code === 0) {
            if (payload)
                _applyCliPayload(payload, false);
            else
                _setError("Invalid JSON response from helysium record status");
            return;
        }

        const errMsg = (payload && typeof payload.error === "string" && payload.error.length > 0)
            ? payload.error
            : (stderrText.length > 0 ? stderrText : `helysium record status failed (exit code ${code})`);
        _setError(errMsg);
    }

    Component.onCompleted: refresh()

    PersistentProperties {
        id: props

        property string state: "idle"
        property bool running: false
        property bool paused: false
        property real elapsed: 0 // Might get too large for int
        property int pid: -1
        property string lastError: ""
        property string lastOutputPath: ""

        reloadableId: "recorder"
    }

    Process {
        id: commandProc

        stdout: StdioCollector {
            id: commandStdoutCollector

            onStreamFinished: root._commandStdout = text
        }

        stderr: StdioCollector {
            id: commandStderrCollector

            onStreamFinished: root._commandStderr = text
        }

        onRunningChanged: {
            if (running) {
                root._commandExited = false;
                return;
            }

            const seq = root._commandSeq;
            if (seq === root._handledCommandSeq)
                return;

            commandTimeout.stop();
            if (!root._commandExited && !root._commandTimedOut && root._pendingAction.length > 0) {
                root._handledCommandSeq = seq;
                root._pendingAction = "";
                root._setError("Could not launch 'helysium' CLI. Is it installed and in PATH?");
            }
        }

        onExited: code => {
            const seq = root._commandSeq;
            if (seq === root._handledCommandSeq)
                return;

            root._commandExited = true;
            commandTimeout.stop();
            Qt.callLater(() => root._handleCommandExit(seq, code));
        }
    }

    Process {
        id: statusProc

        stdout: StdioCollector {
            id: statusStdoutCollector

            onStreamFinished: root._statusStdout = text
        }

        stderr: StdioCollector {
            id: statusStderrCollector

            onStreamFinished: root._statusStderr = text
        }

        onRunningChanged: {
            if (running) {
                root._statusExited = false;
                return;
            }

            const seq = root._statusSeq;
            if (seq === root._handledStatusSeq)
                return;

            statusTimeout.stop();
            if (!root._statusExited && !root._statusTimedOut) {
                root._handledStatusSeq = seq;
                if (!commandProc.running && root._pendingAction.length === 0)
                    root._setError("Could not launch 'helysium' CLI. Is it installed and in PATH?");
            }
        }

        onExited: code => {
            const seq = root._statusSeq;
            if (seq === root._handledStatusSeq)
                return;

            root._statusExited = true;
            statusTimeout.stop();
            Qt.callLater(() => root._handleStatusExit(seq, code));
        }
    }

    Timer {
        id: commandTimeout

        interval: 15000
        repeat: false
        onTriggered: {
            const seq = root._commandTimeoutSeq;
            if (seq !== root._commandSeq || seq === root._handledCommandSeq)
                return;
            if (!commandProc.running && root._pendingAction.length === 0)
                return;

            root._commandTimedOut = true;
            root._handleCommandExit(seq, -1);
            if (commandProc.running)
                commandProc.running = false;
        }
    }

    Timer {
        id: statusTimeout

        interval: 5000
        repeat: false
        onTriggered: {
            const seq = root._statusTimeoutSeq;
            if (seq !== root._statusSeq || seq === root._handledStatusSeq)
                return;

            root._statusTimedOut = true;
            root._handleStatusExit(seq, -1);
            if (statusProc.running)
                statusProc.running = false;
        }
    }

    // Poll while utilities drawer is open or while a recording is active (to catch unexpected crashes)
    Timer {
        interval: 1000
        running: root.refCount > 0 || props.running
        repeat: true
        triggeredOnStart: true

        onTriggered: root.refresh()
    }

    Connections {
        function onSecondsChanged(): void {
            props.elapsed++;
        }

        enabled: props.state === "recording"
        target: Time
    }
}
