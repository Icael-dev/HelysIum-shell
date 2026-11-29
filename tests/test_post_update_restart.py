import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SH = REPO_ROOT / "install.sh"
PKGBUILD_PATH = REPO_ROOT / "packaging" / "arch" / "PKGBUILD"
HOOK_PATH = REPO_ROOT / "packaging" / "arch" / "helysium-shell-update.hook"
POST_UPGRADE_SCRIPT = REPO_ROOT / "packaging" / "arch" / "helysium-shell-post-upgrade"
UPDATE_MONITOR_QML = REPO_ROOT / "daemons" / "UpdateMonitor.qml"
SHELL_QML = REPO_ROOT / "shell.qml"
VERSION_PATH = REPO_ROOT / "VERSION"


def _write_exe(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class TestInstallShPostUpdateRestart(unittest.TestCase):
    def _stage_and_run_install(
        self,
        *,
        qs_list_output: str,
        qs_rc: int = 0,
        helysium_rc: int = 0,
        extra_env: dict[str, str] | None = None,
    ) -> tuple[subprocess.CompletedProcess[str], list[str]]:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            repo = tmp / "repo"
            pkg_dir = repo / "packaging" / "arch"
            pkg_dir.mkdir(parents=True)
            script = repo / "install.sh"
            shutil.copy2(INSTALL_SH, script)
            shutil.copy2(PKGBUILD_PATH, pkg_dir / "PKGBUILD")

            bin_dir = tmp / "bin"
            bin_dir.mkdir()
            log_file = tmp / "calls.log"
            log_file.write_text("", encoding="utf-8")
            os_rel = tmp / "os-release"
            os_rel.write_text('ID=arch\nPRETTY_NAME="Arch Linux"\n', encoding="utf-8")

            srcinfo = (
                "pkgbase = helysium-shell\n"
                "\tpkgver = 0.1.3\n"
                "\tpkgrel = 1\n"
                "\tdepends = qt6-base\n"
                "pkgname = helysium-shell\n"
            )
            srcinfo_file = tmp / "srcinfo.txt"
            srcinfo_file.write_text(srcinfo, encoding="utf-8")
            qs_out_file = tmp / "qs_out.txt"
            qs_out_file.write_text(qs_list_output, encoding="utf-8")

            _write_exe(
                bin_dir / "pacman",
                f"""#!/usr/bin/env bash
printf 'pacman %s\\n' "$*" >> "{log_file}"
case "$1" in
  -Qq) exit 0 ;;
  -T) exit 0 ;;
  *) exit 0 ;;
esac
""",
            )
            _write_exe(
                bin_dir / "sudo",
                f"""#!/usr/bin/env bash
printf 'sudo %s\\n' "$*" >> "{log_file}"
exit 0
""",
            )
            _write_exe(
                bin_dir / "git",
                f"""#!/usr/bin/env bash
printf 'git %s\\n' "$*" >> "{log_file}"
exit 0
""",
            )
            _write_exe(
                bin_dir / "yay",
                f"""#!/usr/bin/env bash
printf 'yay %s\\n' "$*" >> "{log_file}"
exit 0
""",
            )
            _write_exe(
                bin_dir / "makepkg",
                f"""#!/usr/bin/env bash
printf 'makepkg %s\\n' "$*" >> "{log_file}"
if [[ "$1" == "--printsrcinfo" ]]; then
  cat "{srcinfo_file}"
  exit 0
fi
exit 0
""",
            )
            _write_exe(
                bin_dir / "qs",
                f"""#!/usr/bin/env bash
printf 'qs %s\\n' "$*" >> "{log_file}"
cat "{qs_out_file}"
exit {qs_rc}
""",
            )
            _write_exe(
                bin_dir / "helysium",
                f"""#!/usr/bin/env bash
printf 'helysium %s\\n' "$*" >> "{log_file}"
exit {helysium_rc}
""",
            )

            env = {
                "PATH": f"{bin_dir}:/usr/bin:/bin",
                "HOME": str(tmp),
                "TMPDIR": str(tmp),
                "HELYSIUM_OS_RELEASE": str(os_rel),
            }
            if extra_env:
                env.update(extra_env)

            proc = subprocess.run(
                ["bash", str(script)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            calls = [line for line in log_file.read_text(encoding="utf-8").splitlines() if line]
            return proc, calls

    def test_active_instance_in_graphical_session_restarts_once_after_makepkg(self) -> None:
        proc, calls = self._stage_and_run_install(
            qs_list_output='[{"pid": 4242, "config": "helysium"}]\n',
            extra_env={"WAYLAND_DISPLAY": "wayland-1"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("makepkg -Cfsi", calls)
        self.assertIn("qs -c helysium list -j", calls)
        self.assertEqual(calls.count("helysium shell -r -d"), 1)
        self.assertLess(calls.index("makepkg -Cfsi"), calls.index("helysium shell -r -d"))
        self.assertIn("restarted cleanly", proc.stdout.lower())

    def test_inactive_instance_does_not_launch_shell(self) -> None:
        proc, calls = self._stage_and_run_install(
            qs_list_output="No running instances for config helysium\n",
            extra_env={"WAYLAND_DISPLAY": "wayland-1"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("qs -c helysium list -j", calls)
        self.assertNotIn("helysium shell -r -d", calls)
        self.assertNotIn("helysium shell -d", calls)
        self.assertIn("not starting automatically", proc.stdout.lower())

    def test_no_graphical_session_skips_qs_and_prints_instruction(self) -> None:
        proc, calls = self._stage_and_run_install(
            qs_list_output='[{"pid": 4242}]\n',
            extra_env={},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(any(c.startswith("qs ") for c in calls))
        self.assertFalse(any(c.startswith("helysium ") for c in calls))
        self.assertIn("helysium shell -r -d", proc.stdout)

    def test_ssh_session_skips_qs_even_if_wayland_set(self) -> None:
        proc, calls = self._stage_and_run_install(
            qs_list_output='[{"pid": 4242}]\n',
            extra_env={"WAYLAND_DISPLAY": "wayland-1", "SSH_CONNECTION": "10.0.0.1 12345 10.0.0.2 22"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(any(c.startswith("qs ") for c in calls))
        self.assertFalse(any(c.startswith("helysium ") for c in calls))
        self.assertIn("helysium shell -r -d", proc.stdout)

    def test_restart_failure_warns_without_failing_install(self) -> None:
        proc, calls = self._stage_and_run_install(
            qs_list_output='[{"pid": 4242}]\n',
            helysium_rc=1,
            extra_env={"HYPRLAND_INSTANCE_SIGNATURE": "sig123"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(calls.count("helysium shell -r -d"), 1)
        self.assertIn("failed to restart helysium-shell", proc.stderr.lower())


class TestPacmanHookAndMarker(unittest.TestCase):
    def test_pacman_hook_is_post_transaction_upgrade_only(self) -> None:
        self.assertTrue(HOOK_PATH.is_file())
        content = HOOK_PATH.read_text(encoding="utf-8")
        self.assertIn("Operation = Upgrade", content)
        self.assertIn("Type = Package", content)
        self.assertIn("Target = helysium-shell", content)
        self.assertIn("When = PostTransaction", content)
        self.assertIn("Exec = /usr/lib/helysium/helysium-shell-post-upgrade", content)

        pkgbuild = PKGBUILD_PATH.read_text(encoding="utf-8")
        self.assertIn("helysium-shell-post-upgrade", pkgbuild)
        self.assertIn("/usr/share/libalpm/hooks/helysium-shell-update.hook", pkgbuild)

    def test_post_upgrade_script_never_runs_gui_or_quickshell(self) -> None:
        self.assertTrue(POST_UPGRADE_SCRIPT.is_file())
        self.assertTrue(os.access(POST_UPGRADE_SCRIPT, os.X_OK))
        # Strip comments before checking for forbidden runtime commands
        code_lines = [
            line for line in POST_UPGRADE_SCRIPT.read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("#")
        ]
        code = "\n".join(code_lines)
        for forbidden in ("quickshell", "qs ", "helysium shell", "notify-send", "dbus", "systemctl", "hyprctl", "WAYLAND_DISPLAY"):
            self.assertNotIn(forbidden, code, f"Post-upgrade root hook must not invoke {forbidden!r}")

    def test_post_upgrade_script_creates_atomic_marker_and_rejects_symlink_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            marker_dir = tmp / "run-helysium"
            fake_ver = tmp / "version"
            _write_exe(fake_ver, '#!/bin/sh\necho "HelysIum-shell 0.1.3 (test)"\n')

            env = {
                "PATH": "/usr/bin:/bin",
                "HELYSIUM_UPDATE_MARKER_DIR": str(marker_dir),
                "HELYSIUM_VERSION_BIN": str(fake_ver),
            }
            proc = subprocess.run([str(POST_UPGRADE_SCRIPT)], env=env, capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            marker_file = marker_dir / "update-marker"
            self.assertTrue(marker_file.is_file())
            self.assertEqual(stat.S_IMODE(marker_file.stat().st_mode), 0o644)
            data = json.loads(marker_file.read_text(encoding="utf-8"))
            self.assertEqual(data["version"], "0.1.3")
            self.assertIsInstance(data["timestamp"], int)
            self.assertGreater(data["timestamp"], 0)

            # Symlink marker dir must be safely ignored without writing through it
            real_target = tmp / "real-target"
            real_target.mkdir()
            symlink_dir = tmp / "symlink-dir"
            symlink_dir.symlink_to(real_target)
            env_sym = dict(env, HELYSIUM_UPDATE_MARKER_DIR=str(symlink_dir))
            proc_sym = subprocess.run([str(POST_UPGRADE_SCRIPT)], env=env_sym, capture_output=True, text=True, check=False)
            self.assertEqual(proc_sym.returncode, 0, proc_sym.stderr)
            self.assertFalse((real_target / "update-marker").exists())


class TestUpdateMonitorDaemonAndVersion(unittest.TestCase):
    def test_update_monitor_is_wired_in_shell_qml_and_safe(self) -> None:
        shell_qml = SHELL_QML.read_text(encoding="utf-8")
        self.assertIn("UpdateMonitor {}", shell_qml)

        qml = UPDATE_MONITOR_QML.read_text(encoding="utf-8")
        self.assertIn("/run/helysium-shell/update-marker", qml)
        # Ignores pre-existing marker at startup so offline upgrades never auto-notify/relaunch
        self.assertIn("if (!root.initialLoadDone)", qml)
        # Deduplicates repeated loads of the same marker timestamp
        self.assertIn("marker.timestamp <= root.initialTimestamp || marker.timestamp <= root.lastNotifiedTimestamp", qml)
        # Only triggers restart on explicit user action click
        self.assertIn('--action=restart=', qml)
        self.assertIn('if (text.trim() === "restart")', qml)
        self.assertIn('Quickshell.execDetached(["helysium", "shell", "-r", "-d"])', qml)
        # Prevents concurrent restarts & reports failure via watchdog
        self.assertIn("if (root.restartInProgress)", qml)
        self.assertIn("restartWatchdog", qml)
        # Fallback toast if notify-send fails
        self.assertIn("Toaster.toast(", qml)

    def test_shell_version_is_synchronized_with_pkgbuild(self) -> None:
        version = VERSION_PATH.read_text(encoding="utf-8").strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        pkgbuild = PKGBUILD_PATH.read_text(encoding="utf-8")
        self.assertRegex(pkgbuild, re.compile(rf"^pkgver={re.escape(version)}$", re.M))
        self.assertRegex(pkgbuild, re.compile(r"^pkgrel=1$", re.M))


if __name__ == "__main__":
    unittest.main()
