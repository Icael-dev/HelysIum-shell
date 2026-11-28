import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PAGE_REGISTRY = REPO_ROOT / "modules" / "nexus" / "PageRegistry.qml"
PAGE_COMP_REGISTRY = REPO_ROOT / "modules" / "nexus" / "PageCompRegistry.qml"
ABOUT_PAGE = REPO_ROOT / "modules" / "nexus" / "pages" / "AboutPage.qml"
TOGGLES_CARD = REPO_ROOT / "modules" / "utilities" / "cards" / "Toggles.qml"


def _extract_qml_function(qml_text: str, name: str) -> str:
    pattern = re.compile(rf"^    function ({re.escape(name)})\(([^)]*)\)(?::\s*[\w<>]+)?\s*\{{(.*?)^    \}}", re.M | re.S)
    match = pattern.search(qml_text)
    if not match:
        raise AssertionError(f"Function {name} not found")
    params = re.sub(r":\s*[\w<>]+", "", match.group(2))
    return f"function {match.group(1)}({params}) {{{match.group(3)}\n}}"


class TestShell26Fixes(unittest.TestCase):
    def test_nexus_has_no_placeholder_pages_and_registries_align(self) -> None:
        reg = PAGE_REGISTRY.read_text(encoding="utf-8")
        comp = PAGE_COMP_REGISTRY.read_text(encoding="utf-8")

        self.assertNotIn('label: Tr.tr("Updates")', reg)
        self.assertNotIn('label: Tr.tr("Plugins")', reg)

        # Verify pageComps array contains no PlaceholderComp entries
        m = re.search(r"readonly property list<Component> pageComps:\s*\[(.*?)\n    \]", comp, re.S)
        self.assertIsNotNone(m)
        page_comps_block = m.group(1)
        self.assertNotIn("PlaceholderComp", page_comps_block)

        # Count active page entries in PageRegistry (excluding commented-out TODO block)
        active_lines = [line for line in reg.splitlines() if not line.lstrip().startswith("//")]
        page_count = sum(1 for line in active_lines if "label: Tr.tr(" in line)
        comp_count = len(re.findall(r"^        Component \{", page_comps_block, re.M))
        self.assertEqual(page_count, 9)
        self.assertEqual(comp_count, page_count)

    def test_about_page_cli_version_parser(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not installed")
        fn_js = _extract_qml_function(ABOUT_PAGE.read_text(encoding="utf-8"), "parseCliVersion")
        script = f"""
{fn_js}
console.log(JSON.stringify({{
    direct_only: parseCliVersion("HelysIum-cli: 0.1.2\\n\\nPackages:\\n    helysium-shell  not installed\\n    helysium-cli    not installed\\n"),
    direct_and_pkg: parseCliVersion("HelysIum-cli: 0.1.2\\n\\nPackages:\\n    helysium-cli    0.1.2-1\\n"),
    pkg_only: parseCliVersion("Packages:\\n    helysium-cli    0.1.3-1\\n"),
    empty: parseCliVersion(""),
    missing: parseCliVersion("command not found"),
}}));
"""
        proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout.strip())
        self.assertEqual(res["direct_only"], "0.1.2")
        self.assertEqual(res["direct_and_pkg"], "0.1.2")
        self.assertEqual(res["pkg_only"], "0.1.3")
        self.assertEqual(res["empty"], "")
        self.assertEqual(res["missing"], "")

    def test_toggles_wallpaper_playing_live_detection(self) -> None:
        toggles_text = TOGGLES_CARD.read_text(encoding="utf-8")
        self.assertNotIn("TODO: hide wallpaper playing toggle", toggles_text)
        self.assertIn('item.id === "wallpaperPlaying" && !root.isLiveWallpaper(Wallpapers.current)', toggles_text)

        if not shutil.which("node"):
            self.skipTest("node not installed")
        fn_js = _extract_qml_function(toggles_text, "isLiveWallpaper")
        script = f"""
{fn_js}
console.log(JSON.stringify({{
    jpeg: isLiveWallpaper("/etc/xdg/quickshell/helysium/assets/wallpaper.jpeg"),
    png: isLiveWallpaper("/home/user/Pictures/wall.png"),
    webp: isLiveWallpaper("/home/user/Pictures/wall.webp"),
    empty: isLiveWallpaper(""),
    mp4: isLiveWallpaper("/home/user/Pictures/live.mp4"),
    webm_upper: isLiveWallpaper("/home/user/Pictures/loop.WEBM"),
    gif: isLiveWallpaper("/home/user/Pictures/anim.gif"),
    mkv_query: isLiveWallpaper("/home/user/Pictures/clip.mkv?v=1"),
}}));
"""
        proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout.strip())
        self.assertFalse(res["jpeg"])
        self.assertFalse(res["png"])
        self.assertFalse(res["webp"])
        self.assertFalse(res["empty"])
        self.assertTrue(res["mp4"])
        self.assertTrue(res["webm_upper"])
        self.assertTrue(res["gif"])
        self.assertTrue(res["mkv_query"])


if __name__ == "__main__":
    unittest.main()
