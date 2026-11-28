import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RECORDER_QML = REPO_ROOT / "services" / "Recorder.qml"
RECORD_CARD_QML = REPO_ROOT / "modules" / "utilities" / "cards" / "Record.qml"
CLI_SRC = REPO_ROOT.parent / "HelysIum-cli" / "src"


class TestRecorderServiceContract(unittest.TestCase):
    def setUp(self) -> None:
        self.qml = RECORDER_QML.read_text(encoding="utf-8")

    def test_no_pidof_or_pkill_in_recorder_service(self) -> None:
        self.assertNotIn("pidof", self.qml)
        self.assertNotIn("pkill", self.qml)

    def test_explicit_cli_commands_and_json_contract(self) -> None:
        self.assertIn('["helysium", "record", "start", ...args, "--json"]', self.qml)
        self.assertIn('["helysium", "record", "stop", "--json"]', self.qml)
        self.assertIn('["helysium", "record", "pause", "--json"]', self.qml)
        self.assertIn('["helysium", "record", "resume", "--json"]', self.qml)
        self.assertIn('["helysium", "record", "status", "--json"]', self.qml)
        self.assertIn('["helysium", "record", "status", "--json", "--clear-error"]', self.qml)

    def test_all_six_states_and_public_api_preserved(self) -> None:
        for state_name in ("idle", "starting", "recording", "paused", "stopping", "error"):
            self.assertIn(f'"{state_name}"', self.qml)

        # Compatibility with modules/utilities/cards/Record.qml and ServiceRef
        for prop in ("state", "running", "paused", "elapsed", "pid", "lastError", "lastOutputPath", "busy", "refCount"):
            self.assertRegex(self.qml, rf"\bproperty\s+[\w<>]+\s+{prop}\b")

        for fn in ("start", "stop", "pause", "resume", "togglePause", "refresh", "clearError"):
            self.assertRegex(self.qml, rf"\bfunction\s+{fn}\s*\(")

    def test_no_optimistic_running_before_cli_confirmation(self) -> None:
        # Extract start() function body and ensure it sets starting + running = false, never running = true
        m = re.search(r"function start\([^)]*\)[^{]*\{(.*?)\n    \}", self.qml, re.S)
        self.assertIsNotNone(m)
        start_body = m.group(1)
        self.assertIn('props.state = "starting"', start_body)
        self.assertIn("props.running = false", start_body)
        self.assertNotIn("props.running = true", start_body)

    def test_exit_codes_timeout_and_cli_missing_handled(self) -> None:
        self.assertIn("if (code === 0)", self.qml)
        self.assertIn("if (code === 2)", self.qml)
        self.assertIn("if (code === 3)", self.qml)
        self.assertIn("Could not launch 'helysium' CLI", self.qml)
        self.assertIn("Invalid JSON response", self.qml)
        self.assertIn("commandTimeout", self.qml)
        self.assertIn("statusTimeout", self.qml)
        for token in (
            "_commandSeq",
            "_handledCommandSeq",
            "_commandTimeoutSeq",
            "_statusSeq",
            "_handledStatusSeq",
            "_statusTimeoutSeq",
        ):
            self.assertIn(token, self.qml)

    def test_record_card_usages_still_supported(self) -> None:
        card = RECORD_CARD_QML.read_text(encoding="utf-8")
        self.assertNotIn("pidof", card)
        self.assertNotIn("pkill", card)
        for state_name in ("starting", "recording", "paused", "stopping", "error"):
            self.assertIn(f'"{state_name}"', card)
        self.assertIn("Recorder.state", card)
        self.assertIn("Recorder.running", card)
        self.assertIn("Recorder.paused", card)
        self.assertIn("Recorder.busy", card)
        self.assertIn("Recorder.elapsed", card)
        self.assertIn("Recorder.lastError", card)
        self.assertIn("Recorder.start()", card)
        self.assertIn('Recorder.start(["-r"])', card)
        self.assertIn('Recorder.start(["-s"])', card)
        self.assertIn('Recorder.start(["-sr"])', card)
        self.assertIn("Recorder.stop()", card)
        self.assertIn("Recorder.togglePause()", card)
        self.assertIn("Recorder.refresh()", card)
        self.assertIn("Recorder.clearError()", card)
        self.assertIn("disabled: Recorder.running || Recorder.busy", card)
        self.assertIn('disabled: Recorder.busy || Recorder.state === "stopping"', card)
        # Ensure clearError() is only called on an explicit user click, never in Component.onCompleted or bindings
        self.assertEqual(card.count("Recorder.clearError()"), 1)
        self.assertIn("onClicked: Recorder.clearError()", card)

    def test_qmllint_syntax_clean(self) -> None:
        qmllint = (
            "/usr/lib/qt6/bin/qmllint"
            if Path("/usr/lib/qt6/bin/qmllint").exists()
            else shutil.which("qmllint6")
        )
        if not qmllint:
            self.skipTest("Qt6 qmllint not installed")
        for qml_file in (RECORDER_QML, RECORD_CARD_QML):
            proc = subprocess.run(
                [qmllint, str(qml_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            combined = proc.stdout + "\n" + proc.stderr
            self.assertNotIn("Syntax error", combined, combined)
            self.assertNotIn("Unexpected token", combined, combined)
            self.assertNotIn("Expected token", combined, combined)
            self.assertNotIn("Error:", combined, combined)


class TestRecorderCliProtocolAlignment(unittest.TestCase):
    """Verify exact command/JSON/exit-code alignment against sibling HelysIum-cli."""

    def setUp(self) -> None:
        if not CLI_SRC.is_dir():
            self.skipTest("Sibling HelysIum-cli repository not present")
        self.tmp_obj = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tmp_obj.name)
        self.bin_dir = self.tmp / "bin"
        self.bin_dir.mkdir()
        self.state_home = self.tmp / "state"
        self.config_home = self.tmp / "config"
        self.recs_dir = self.tmp / "recordings"
        self.state_home.mkdir()
        self.config_home.mkdir()
        self.recs_dir.mkdir()

        # Install fake gpu-screen-recorder and fake slurp on PATH
        gsr = self.bin_dir / "gpu-screen-recorder"
        gsr.write_text(
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            'OUT=""\n'
            'while [[ $# -gt 0 ]]; do\n'
            '  if [[ "$1" == "-o" ]]; then shift; OUT="$1"; fi\n'
            '  shift\n'
            'done\n'
            'trap \'printf "fake-mp4-data" > "$OUT"; exit 0\' INT\n'
            'trap ":" USR2\n'
            'while true; do sleep 0.05 & wait $! || true; done\n',
            encoding="utf-8",
        )
        gsr.chmod(gsr.stat().st_mode | stat.S_IXUSR)

        slurp = self.bin_dir / "slurp"
        slurp.write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
        slurp.chmod(slurp.stat().st_mode | stat.S_IXUSR)

        self.env = os.environ.copy()
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"
        self.env["PYTHONPATH"] = str(CLI_SRC)
        self.env["PATH"] = f"{self.bin_dir}:{self.env.get('PATH', '')}"
        self.env["XDG_STATE_HOME"] = str(self.state_home)
        self.env["XDG_CONFIG_HOME"] = str(self.config_home)
        self.env["XDG_VIDEOS_DIR"] = str(self.recs_dir)
        self.env["HELYSIUM_RECORDINGS_DIR"] = str(self.recs_dir)

    def tearDown(self) -> None:
        self.tmp_obj.cleanup()

    def _run_cli(self, *args: str) -> tuple[int, dict | None]:
        # Run CLI with mocked Hyprland monitors so test works headless without compositor
        code = (
            "import sys\n"
            "from unittest import mock\n"
            "import helysium\n"
            "from helysium.subcommands import record\n"
            "record.STARTUP_CHECK_SECONDS = 0.05\n"
            "record.STARTUP_POLL_INTERVAL = 0.01\n"
            "with mock.patch('helysium.subcommands.record.hypr.message', "
            "return_value=[{'name': 'eDP-1', 'focused': True, 'x': 0, 'y': 0, 'width': 1920, 'height': 1200, 'refreshRate': 60.0}]):\n"
            "    sys.argv = ['helysium', *sys.argv[1:]]\n"
            "    helysium.main()\n"
        )
        proc = subprocess.run(
            [sys.executable, "-B", "-c", code, *args],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        payload = None
        if proc.stdout.strip():
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
        return proc.returncode, payload

    def test_shell_command_matrix_matches_cli_contract(self) -> None:
        # 1. Initial idle status
        rc, st = self._run_cli("record", "status", "--json")
        self.assertEqual(rc, 0)
        self.assertEqual(st["state"], "idle")

        # 2. Region cancel (-sr as passed by Record.qml) -> exit code 2, cancelled=True
        rc, cancelled = self._run_cli("record", "start", "-sr", "--json")
        self.assertEqual(rc, 2)
        self.assertEqual(cancelled["state"], "idle")
        self.assertTrue(cancelled["cancelled"])

        # 3. Start -> exit 0, recording
        rc, started = self._run_cli("record", "start", "-s", "--json")
        self.assertEqual(rc, 0)
        self.assertEqual(started["state"], "recording")
        self.assertIsInstance(started["pid"], int)

        # 4. Duplicate start -> exit 3 (conflict)
        rc, conflict = self._run_cli("record", "start", "--json")
        self.assertEqual(rc, 3)
        self.assertEqual(conflict["state"], "recording")
        self.assertTrue(conflict["error"])

        # 5. Pause -> exit 0, paused
        rc, paused = self._run_cli("record", "pause", "--json")
        self.assertEqual(rc, 0)
        self.assertEqual(paused["state"], "paused")

        # 6. Resume -> exit 0, recording
        rc, resumed = self._run_cli("record", "resume", "--json")
        self.assertEqual(rc, 0)
        self.assertEqual(resumed["state"], "recording")

        # 7. Stop -> exit 0, idle + output_path
        rc, stopped = self._run_cli("record", "stop", "--json")
        self.assertEqual(rc, 0)
        self.assertEqual(stopped["state"], "idle")
        self.assertTrue(Path(stopped["output_path"]).is_file())

        # 8. Stop while idle -> exit 3 (conflict)
        rc, stop_conflict = self._run_cli("record", "stop", "--json")
        self.assertEqual(rc, 3)
        self.assertEqual(stop_conflict["state"], "idle")

        # 9. Invalid region -> exit 1 + persisted error, cleared only via --clear-error
        rc, err = self._run_cli("record", "start", "-r", "bad", "--json")
        self.assertEqual(rc, 1)
        self.assertEqual(err["state"], "error")

        rc, st_err = self._run_cli("record", "status", "--json")
        self.assertEqual(rc, 0)
        self.assertEqual(st_err["state"], "error")

        rc, st_clr = self._run_cli("record", "status", "--json", "--clear-error")
        self.assertEqual(rc, 0)
        self.assertEqual(st_clr["state"], "idle")


class TestRecorderSequenceAndTimeoutLogic(unittest.TestCase):
    """Deterministically execute the JS state-machine logic extracted from services/Recorder.qml in Node."""

    @staticmethod
    def _extract_js_functions(qml_text: str) -> str:
        # Extract all top-level `function ... { ... }` blocks from Recorder.qml and strip QML type annotations.
        pattern = re.compile(r"^    function ([A-Za-z0-9_]+)\(([^)]*)\)(?::\s*[\w<>]+)?\s*\{(.*?)^    \}", re.M | re.S)
        chunks: list[str] = []
        for match in pattern.finditer(qml_text):
            name, params, body = match.group(1), match.group(2), match.group(3)
            clean_params = re.sub(r":\s*[\w<>]+", "", params)
            chunks.append(f"function {name}({clean_params}) {{{body}\n}}")
        if not chunks:
            raise AssertionError("Failed to extract JS functions from Recorder.qml")
        return "\n\n".join(chunks)

    def _run_node_scenario(self, scenario_js: str) -> dict:
        if not shutil.which("node"):
            self.skipTest("node not installed")
        qml_text = RECORDER_QML.read_text(encoding="utf-8")
        extracted = self._extract_js_functions(qml_text)

        harness = f"""
const props = {{
    state: "idle",
    running: false,
    paused: false,
    elapsed: 0,
    pid: -1,
    lastError: "",
    lastOutputPath: "",
}};

let _pendingAction = "";
let _commandSeq = 0;
let _handledCommandSeq = 0;
let _commandTimeoutSeq = 0;
let _commandExited = false;
let _commandTimedOut = false;
let _commandStdout = "";
let _commandStderr = "";

let _statusSeq = 0;
let _handledStatusSeq = 0;
let _statusTimeoutSeq = 0;
let _statusExited = false;
let _statusTimedOut = false;
let _statusStdout = "";
let _statusStderr = "";

const deferred = [];
const Qt = {{
    callLater(fn) {{ deferred.push(fn); }},
}};
function flushDeferred() {{
    while (deferred.length > 0) {{
        const fn = deferred.shift();
        fn();
    }}
}}

let refreshCalls = 0;
let commandExecs = [];
let statusExecs = [];
let spawnFailsSilently = false;
let emitOnExitWhenKilled = false;

const commandStdoutCollector = {{ text: "" }};
const commandStderrCollector = {{ text: "" }};
const statusStdoutCollector = {{ text: "" }};
const statusStderrCollector = {{ text: "" }};

const commandTimeout = {{
    interval: 15000,
    active: false,
    restart() {{ this.active = true; }},
    stop() {{ this.active = false; }},
}};
const statusTimeout = {{
    interval: 5000,
    active: false,
    restart() {{ this.active = true; }},
    stop() {{ this.active = false; }},
}};

const commandProc = {{
    _running: false,
    get running() {{ return this._running; }},
    set running(val) {{
        if (this._running === val) return;
        this._running = val;
        onCommandRunningChanged(val);
        if (!val && emitOnExitWhenKilled) {{
            onCommandExited(143);
        }}
    }},
    exec(cmd) {{
        commandExecs.push(cmd);
        if (!spawnFailsSilently) {{
            this.running = true;
        }}
    }},
}};

const statusProc = {{
    _running: false,
    get running() {{ return this._running; }},
    set running(val) {{
        if (this._running === val) return;
        this._running = val;
        onStatusRunningChanged(val);
    }},
    exec(cmd) {{
        statusExecs.push(cmd);
        this.running = true;
    }},
}};

{extracted}

const origRefresh = refresh;
refresh = function() {{
    refreshCalls += 1;
    origRefresh();
}};

function onCommandRunningChanged(running) {{
    if (running) {{
        _commandExited = false;
        return;
    }}
    const seq = _commandSeq;
    if (seq === _handledCommandSeq) return;
    commandTimeout.stop();
    if (!_commandExited && !_commandTimedOut && _pendingAction.length > 0) {{
        _handledCommandSeq = seq;
        _pendingAction = "";
        _setError("Could not launch 'helysium' CLI. Is it installed and in PATH?");
    }}
}}

function onCommandExited(code) {{
    const seq = _commandSeq;
    if (seq === _handledCommandSeq) return;
    _commandExited = true;
    commandTimeout.stop();
    Qt.callLater(() => _handleCommandExit(seq, code));
}}

function triggerCommandTimeout() {{
    const seq = _commandTimeoutSeq;
    if (seq !== _commandSeq || seq === _handledCommandSeq) return;
    if (!commandProc.running && _pendingAction.length === 0) return;
    _commandTimedOut = true;
    _handleCommandExit(seq, -1);
    if (commandProc.running) commandProc.running = false;
}}

function onStatusRunningChanged(running) {{
    if (running) {{
        _statusExited = false;
        return;
    }}
    const seq = _statusSeq;
    if (seq === _handledStatusSeq) return;
    statusTimeout.stop();
    if (!_statusExited && !_statusTimedOut) {{
        _handledStatusSeq = seq;
        if (!commandProc.running && _pendingAction.length === 0) {{
            _setError("Could not launch 'helysium' CLI. Is it installed and in PATH?");
        }}
    }}
}}

function onStatusExited(code) {{
    const seq = _statusSeq;
    if (seq === _handledStatusSeq) return;
    _statusExited = true;
    statusTimeout.stop();
    Qt.callLater(() => _handleStatusExit(seq, code));
}}

function triggerStatusTimeout() {{
    const seq = _statusTimeoutSeq;
    if (seq !== _statusSeq || seq === _handledStatusSeq) return;
    _statusTimedOut = true;
    _handleStatusExit(seq, -1);
    if (statusProc.running) statusProc.running = false;
}}

const result = (() => {{
{scenario_js}
}})();
console.log(JSON.stringify(result));
"""
        proc = subprocess.run(
            ["node", "-e", harness],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_timeout_with_running_changed_and_on_exited_finalizes_once_preserving_action(self) -> None:
        res = self._run_node_scenario(
            """
            emitOnExitWhenKilled = true;
            start([]);
            // Timeout fires while commandProc.running is true; killing it also fires onRunningChanged + onExited.
            triggerCommandTimeout();
            const errBeforeFlush = props.lastError;
            const deferredCount = deferred.length;
            flushDeferred();
            return {
                state: props.state,
                running: props.running,
                errBeforeFlush,
                lastError: props.lastError,
                deferredCount,
                refreshCalls,
                pendingAction: _pendingAction,
                handledSeq: _handledCommandSeq,
                commandSeq: _commandSeq,
            };
            """
        )
        self.assertEqual(res["state"], "error")
        self.assertFalse(res["running"])
        self.assertEqual(res["errBeforeFlush"], "Recorder command 'start' timed out")
        self.assertEqual(res["lastError"], "Recorder command 'start' timed out")
        self.assertEqual(res["deferredCount"], 1)
        self.assertEqual(res["refreshCalls"], 1)
        self.assertEqual(res["pendingAction"], "")
        self.assertEqual(res["handledSeq"], res["commandSeq"])

    def test_stale_deferred_command_callback_ignored_after_new_command(self) -> None:
        res = self._run_node_scenario(
            """
            start([]);
            const firstSeq = _commandSeq;
            // Command 1 exits and queues a deferred callback, but before it runs, a new command starts.
            _commandStdout = JSON.stringify({ state: "error", error: "stale error from cmd 1" });
            onCommandExited(1);
            commandProc._running = false;
            props.state = "idle";
            props.running = false;

            // Start command 2 before deferred callback from command 1 executes.
            start(["-s"]);
            const secondSeq = _commandSeq;
            flushDeferred(); // Runs stale callback from firstSeq

            return {
                firstSeq,
                secondSeq,
                state: props.state,
                lastError: props.lastError,
                pendingAction: _pendingAction,
                handledSeq: _handledCommandSeq,
            };
            """
        )
        self.assertEqual(res["firstSeq"], 1)
        self.assertEqual(res["secondSeq"], 2)
        self.assertEqual(res["state"], "starting")
        self.assertEqual(res["lastError"], "")
        self.assertEqual(res["pendingAction"], "start")
        self.assertEqual(res["handledSeq"], 0)

    def test_stale_status_response_ignored_after_invalidation(self) -> None:
        res = self._run_node_scenario(
            """
            // Launch a status poll
            origRefresh();
            const pollSeq = _statusSeq;
            _statusStdout = JSON.stringify({ state: "idle", pid: null, elapsed: 0, output_path: "/tmp/old.mp4" });
            onStatusExited(0);
            statusProc._running = false;

            // Before deferred status callback executes, a start command runs and succeeds
            start([]);
            _commandStdout = JSON.stringify({ state: "recording", pid: 4242, elapsed: 3 });
            _handleCommandExit(_commandSeq, 0);
            commandProc._running = false;

            // Now flush the stale status callback from pollSeq
            flushDeferred();

            return {
                pollSeq,
                currentStatusSeq: _statusSeq,
                state: props.state,
                running: props.running,
                pid: props.pid,
                elapsed: props.elapsed,
                lastOutputPath: props.lastOutputPath,
            };
            """
        )
        self.assertGreater(res["currentStatusSeq"], res["pollSeq"])
        self.assertEqual(res["state"], "recording")
        self.assertTrue(res["running"])
        self.assertEqual(res["pid"], 4242)
        self.assertEqual(res["elapsed"], 3)
        self.assertEqual(res["lastOutputPath"], "")

    def test_failed_spawn_with_running_false_recovers_on_timeout(self) -> None:
        res = self._run_node_scenario(
            """
            spawnFailsSilently = true;
            start([]);
            const stateWhilePending = props.state;
            const procRunning = commandProc.running;
            // Even though commandProc.running never became true, commandTimeout must recover.
            triggerCommandTimeout();
            return {
                stateWhilePending,
                procRunning,
                finalState: props.state,
                running: props.running,
                lastError: props.lastError,
                pendingAction: _pendingAction,
            };
            """
        )
        self.assertEqual(res["stateWhilePending"], "starting")
        self.assertFalse(res["procRunning"])
        self.assertEqual(res["finalState"], "error")
        self.assertFalse(res["running"])
        self.assertEqual(res["lastError"], "Recorder command 'start' timed out")
        self.assertEqual(res["pendingAction"], "")


if __name__ == "__main__":
    unittest.main()
