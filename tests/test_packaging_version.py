import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PKGBUILD_PATH = REPO_ROOT / "packaging" / "arch" / "PKGBUILD"
VERSION_PATH = REPO_ROOT / "VERSION"


class TestShellPackagingAndVersion(unittest.TestCase):
    def test_version_file_and_pkgbuild_are_synchronized(self) -> None:
        version = VERSION_PATH.read_text(encoding="utf-8").strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")

        pkgbuild = PKGBUILD_PATH.read_text(encoding="utf-8")
        pkgver_match = re.search(r"^pkgver=([^\s]+)$", pkgbuild, re.M)
        pkgrel_match = re.search(r"^pkgrel=(\d+)$", pkgbuild, re.M)
        self.assertIsNotNone(pkgver_match)
        self.assertIsNotNone(pkgrel_match)
        self.assertEqual(pkgver_match.group(1), version)
        self.assertGreaterEqual(int(pkgrel_match.group(1)), 1)
        self.assertIn("VERSION", pkgbuild)

        cmake = (REPO_ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn("git describe --tags", cmake)
        self.assertIn("${CMAKE_SOURCE_DIR}/VERSION", cmake)

    def test_pkgbuild_license_and_dependencies_are_accurate(self) -> None:
        pkgbuild = PKGBUILD_PATH.read_text(encoding="utf-8")
        self.assertIn("license=('GPL-3.0-only')", pkgbuild)

        if shutil.which("makepkg"):
            srcinfo = subprocess.check_output(
                ["makepkg", "--printsrcinfo"],
                cwd=PKGBUILD_PATH.parent,
                text=True,
            )
            archs = re.findall(r"^\tarch = (.+)$", srcinfo, re.M)
            self.assertEqual(archs, ["x86_64"])
            deps = set(re.findall(r"^\tdepends = (.+)$", srcinfo, re.M))
            makedeps = set(re.findall(r"^\tmakedepends = (.+)$", srcinfo, re.M))
            optdeps = re.findall(r"^\toptdepends = (.+)$", srcinfo, re.M)
            for required_dep in (
                "aubio",
                "bluez",
                "brightnessctl",
                "ddcutil",
                "gpu-screen-recorder",
                "helysium-cli",
                "libcava",
                "libnotify",
                "libqalculate",
                "libxml2",
                "lm_sensors",
                "networkmanager",
                "pipewire",
                "power-profiles-daemon",
                "qt6-base",
                "qt6-declarative",
                "qt6-imageformats",
                "qt6-m3shapes-git",
                "qt6-multimedia",
                "qt6-wayland",
                "quickshell-git",
                "slurp",
                "swappy",
                "ttf-cascadia-code-nerd",
                "ttf-material-symbols-variable",
                "upower",
                "wl-clipboard",
            ):
                self.assertIn(required_dep, deps)
            self.assertIn("qt6-shadertools", makedeps)
            self.assertNotIn("qt6-shadertools", deps)
            self.assertTrue(any(o.startswith("hyprland:") for o in optdeps))
            self.assertTrue(any(o.startswith("ttf-rubik-vf:") for o in optdeps))
            for promoted in ("helysium-cli", "libnotify", "libxml2", "brightnessctl", "ddcutil", "networkmanager", "power-profiles-daemon", "swappy", "wl-clipboard"):
                self.assertFalse(any(o.startswith(f"{promoted}:") for o in optdeps), f"{promoted} should not remain in optdepends")
            self.assertIn(f"\tpkgver = {VERSION_PATH.read_text(encoding='utf-8').strip()}", srcinfo)

    def test_no_python_bytecode_tracked_in_git(self) -> None:
        if not shutil.which("git"):
            self.skipTest("git not available")
        tracked = subprocess.check_output(["git", "ls-files"], cwd=REPO_ROOT, text=True).splitlines()
        pyc_files = [p for p in tracked if p.endswith((".pyc", ".pyo")) or "__pycache__/" in p]
        self.assertEqual(pyc_files, [])

    def test_official_logo_asset_and_qml_migration(self) -> None:
        logo_png = REPO_ROOT / "assets" / "logo.png"
        logo_svg = REPO_ROOT / "assets" / "logo.svg"
        self.assertTrue(logo_png.is_file(), "assets/logo.png must exist")
        self.assertFalse(logo_svg.exists(), "legacy assets/logo.svg must be removed")
        # Verify PNG signature
        self.assertTrue(logo_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

        logo_qml = (REPO_ROOT / "components" / "Logo.qml").read_text(encoding="utf-8")
        self.assertIn("assets/logo.png", logo_qml)
        self.assertNotIn("PathSvg", logo_qml)

        sysinfo_qml = (REPO_ROOT / "utils" / "SysInfo.qml").read_text(encoding="utf-8")
        self.assertIn("assets/logo.png", sysinfo_qml)
        self.assertNotIn("assets/logo.svg", sysinfo_qml)

    def test_official_wallpaper_asset_and_qml_migration(self) -> None:
        wall_jpeg = REPO_ROOT / "assets" / "wallpaper.jpeg"
        wall_webp = REPO_ROOT / "assets" / "wallpaper.webp"
        self.assertTrue(wall_jpeg.is_file(), "assets/wallpaper.jpeg must exist")
        self.assertFalse(wall_webp.exists(), "legacy assets/wallpaper.webp must be removed")
        # Verify JPEG signature
        self.assertTrue(wall_jpeg.read_bytes().startswith(b"\xff\xd8\xff"))

        wallpapers_qml = (REPO_ROOT / "services" / "Wallpapers.qml").read_text(encoding="utf-8")
        self.assertIn("assets/wallpaper.jpeg", wallpapers_qml)
        self.assertNotIn("assets/wallpaper.webp", wallpapers_qml)

        select_qml = (
            REPO_ROOT / "modules" / "nexus" / "pages" / "wallandstyle" / "WallpaperSelect.qml"
        ).read_text(encoding="utf-8")
        self.assertIn("assets/wallpaper.jpeg", select_qml)
        self.assertNotIn("assets/wallpaper.webp", select_qml)


if __name__ == "__main__":
    unittest.main()
