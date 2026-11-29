import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
NEXUS_QML = REPO_ROOT / "modules" / "nexus" / "Nexus.qml"
WINDOW_FACTORY_QML = REPO_ROOT / "modules" / "nexus" / "WindowFactory.qml"
DASH_MEDIA_QML = REPO_ROOT / "modules" / "dashboard" / "Media.qml"
DASH_PERF_QML = REPO_ROOT / "modules" / "dashboard" / "Performance.qml"
DASH_CONTENT_QML = REPO_ROOT / "modules" / "dashboard" / "Content.qml"
DASH_WRAPPER_QML = REPO_ROOT / "modules" / "dashboard" / "Wrapper.qml"
SIDEBAR_WRAPPER_QML = REPO_ROOT / "modules" / "sidebar" / "Wrapper.qml"
UTILITIES_WRAPPER_QML = REPO_ROOT / "modules" / "utilities" / "Wrapper.qml"
NOTIFS_CONTENT_QML = REPO_ROOT / "modules" / "notifications" / "Content.qml"
LAUNCHER_WRAPPER_QML = REPO_ROOT / "modules" / "launcher" / "Wrapper.qml"
LAUNCHER_CONTENT_QML = REPO_ROOT / "modules" / "launcher" / "Content.qml"
LAUNCHER_LIST_QML = REPO_ROOT / "modules" / "launcher" / "ContentList.qml"
LAUNCHER_APPLIST_QML = REPO_ROOT / "modules" / "launcher" / "AppList.qml"
LAUNCHER_WALLLIST_QML = REPO_ROOT / "modules" / "launcher" / "WallpaperList.qml"
LAUNCHER_APPITEM_QML = REPO_ROOT / "modules" / "launcher" / "items" / "AppItem.qml"
LAUNCHER_ACTIONITEM_QML = REPO_ROOT / "modules" / "launcher" / "items" / "ActionItem.qml"
LAUNCHER_WALLITEM_QML = REPO_ROOT / "modules" / "launcher" / "items" / "WallpaperItem.qml"
LOCK_SURFACE_QML = REPO_ROOT / "modules" / "lock" / "LockSurface.qml"
LOCK_CONTENT_QML = REPO_ROOT / "modules" / "lock" / "Content.qml"
LOCK_CENTER_QML = REPO_ROOT / "modules" / "lock" / "Center.qml"
LOCK_WEATHER_QML = REPO_ROOT / "modules" / "lock" / "WeatherInfo.qml"
DASH_WEATHER_QML = REPO_ROOT / "modules" / "dashboard" / "WeatherTab.qml"
WINFO_QML = REPO_ROOT / "modules" / "windowinfo" / "WindowInfo.qml"
POPOUTS_WRAPPER_QML = REPO_ROOT / "modules" / "bar" / "popouts" / "Wrapper.qml"
POPOUTS_PASSWORD_QML = REPO_ROOT / "modules" / "bar" / "popouts" / "WirelessPassword.qml"
SESSION_WRAPPER_QML = REPO_ROOT / "modules" / "session" / "Wrapper.qml"


def _extract_qml_function(qml_text: str, name: str) -> str:
    pattern = re.compile(
        rf"^(?P<indent>[ \t]+)function ({re.escape(name)})\(([^)]*)\)(?::\s*[\w<>]+)?\s*\{{(.*?)^(?P=indent)\}}",
        re.M | re.S,
    )
    match = pattern.search(qml_text)
    if not match:
        raise AssertionError(f"Function {name} not found")
    params = re.sub(r":\s*[\w<>]+", "", match.group(3))
    return f"function {match.group(2)}({params}) {{{match.group(4)}\n}}"


class TestResponsiveSizing(unittest.TestCase):
    def test_nexus_has_no_width_height_binding_loop(self) -> None:
        nexus = NEXUS_QML.read_text(encoding="utf-8")
        self.assertIn("implicitWidth: resolvedSize.width", nexus)
        self.assertIn("implicitHeight: resolvedSize.height", nexus)
        self.assertNotIn("implicitWidth: Math.round(implicitHeight", nexus)

        wf = WINDOW_FACTORY_QML.read_text(encoding="utf-8")
        self.assertIn("Math.min(contentItem.Tokens.sizes.nexus.minWidth", wf)
        self.assertIn("Math.min(contentItem.Tokens.sizes.nexus.minHeight", wf)

    def test_nexus_size_scenarios(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not installed")
        fn_js = _extract_qml_function(NEXUS_QML.read_text(encoding="utf-8"), "computeNexusSize")
        script = f"""
{fn_js}
const ratio = 16.0 / 9.0;
const hm = 0.7;
console.log(JSON.stringify({{
    hd_1366: computeNexusSize(1366, 768, hm, ratio),
    fhd_1920: computeNexusSize(1920, 1080, hm, ratio),
    wuxga_125: computeNexusSize(1920 / 1.25, 1200 / 1.25, hm, ratio),
    portrait_1080: computeNexusSize(1080, 1920, hm, ratio),
    narrow_600: computeNexusSize(600, 500, hm, ratio),
    tiny_320: computeNexusSize(320, 240, hm, ratio),
    zero_fallback: computeNexusSize(0, 0, hm, ratio),
}}));
"""
        proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout.strip())

        # Wide reference 1920x1080 preserves exact 1344x756 (16:9)
        self.assertEqual(res["fhd_1920"], {"width": 1344, "height": 756})

        # 1920x1200 @ 1.25x (1536x960 logical): 1195x672 (16:9), fits within 0.9 * 1536 = 1382
        self.assertEqual(res["wuxga_125"], {"width": 1195, "height": 672})

        # 1366x768 @ 1x: 956x538 (16:9), fits within 0.9 * 1366 = 1229
        self.assertEqual(res["hd_1366"], {"width": 956, "height": 538})

        # Portrait 1080x1920: clamped to 0.9 * 1080 = 972 wide (never 2389!), preserves 16:9 -> 972x547
        self.assertEqual(res["portrait_1080"], {"width": 972, "height": 547})

        # Narrow 600x500: clamped to 540x304, positive and <= 0.9 * screen
        self.assertEqual(res["narrow_600"], {"width": 540, "height": 304})

        # Tiny 320x240 and zero fallback: strictly positive and bounded
        for key, (sw, sh) in [
            ("hd_1366", (1366, 768)),
            ("fhd_1920", (1920, 1080)),
            ("wuxga_125", (1536, 960)),
            ("portrait_1080", (1080, 1920)),
            ("narrow_600", (600, 500)),
            ("tiny_320", (320, 240)),
        ]:
            w, h = res[key]["width"], res[key]["height"]
            self.assertGreater(w, 0, key)
            self.assertGreater(h, 0, key)
            self.assertLessEqual(w, int(sw * 0.9), key)
            self.assertLessEqual(h, int(sh * 0.9), key)
            self.assertAlmostEqual(w / h, 16.0 / 9.0, delta=0.03, msg=key)

        self.assertGreater(res["zero_fallback"]["width"], 0)
        self.assertGreater(res["zero_fallback"]["height"], 0)

    def test_dashboard_media_and_performance_width_clamping(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not installed")
        for path in (DASH_MEDIA_QML, DASH_PERF_QML):
            fn_js = _extract_qml_function(path.read_text(encoding="utf-8"), "computeClampedWidth")
            script = f"""
{fn_js}
console.log(JSON.stringify({{
    fhd: computeClampedWidth(1000, 1816),
    wuxga_125: computeClampedWidth(1000, 1432),
    hd_1366: computeClampedWidth(1000, 1262),
    portrait_1080: computeClampedWidth(1000, 976),
    narrow_600: computeClampedWidth(1000, 520),
    perf_placeholder_narrow: computeClampedWidth(700, 520),
    unconstrained: computeClampedWidth(1000, 0),
}}));
"""
            proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout.strip())
            # Wide screens preserve 1000 verbatim
            self.assertEqual(res["fhd"], 1000)
            self.assertEqual(res["wuxga_125"], 1000)
            self.assertEqual(res["hd_1366"], 1000)
            self.assertEqual(res["unconstrained"], 1000)
            # Portrait & narrow screens clamp cleanly to available width
            self.assertEqual(res["portrait_1080"], 976)
            self.assertEqual(res["narrow_600"], 520)
            self.assertEqual(res["perf_placeholder_narrow"], 520)

        wrapper = DASH_WRAPPER_QML.read_text(encoding="utf-8")
        content = DASH_CONTENT_QML.read_text(encoding="utf-8")
        self.assertIn("maxWidth: root.maxAvailableWidth", wrapper)
        self.assertIn("maxWidth: root.maxPaneWidth", content)

    def test_secondary_panels_sidebar_utilities_notifs_width_scenarios(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not installed")
        for path in (SIDEBAR_WRAPPER_QML, UTILITIES_WRAPPER_QML, NOTIFS_CONTENT_QML):
            fn_js = _extract_qml_function(path.read_text(encoding="utf-8"), "computePanelWidth")
            script = f"""
{fn_js}
console.log(JSON.stringify({{
    hd_1366: computePanelWidth(430, 1366),
    hd_1280: computePanelWidth(430, 1280),
    fhd_1920: computePanelWidth(430, 1920),
    wuxga_1536: computePanelWidth(430, 1536),
    portrait_1080: computePanelWidth(430, 1080),
    narrow_600: computePanelWidth(430, 600),
    tiny_320: computePanelWidth(430, 320),
    zero_fallback: computePanelWidth(430, 0),
}}));
"""
            proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout.strip())
            # Preserves 430 on standard and portrait screens >= 615px wide
            for k in ("hd_1366", "hd_1280", "fhd_1920", "wuxga_1536", "portrait_1080", "zero_fallback"):
                self.assertEqual(res[k], 430, f"{path.name}:{k}")
            # Clamps cleanly on narrow/tiny screens without overflow or negative widths
            self.assertEqual(res["narrow_600"], 420, path.name)
            self.assertEqual(res["tiny_320"], 224, path.name)
            self.assertLessEqual(res["narrow_600"], 600)
            self.assertGreater(res["tiny_320"], 0)

    def test_launcher_width_and_height_guards(self) -> None:
        wrapper = LAUNCHER_WRAPPER_QML.read_text(encoding="utf-8")
        content = LAUNCHER_CONTENT_QML.read_text(encoding="utf-8")
        clist = LAUNCHER_LIST_QML.read_text(encoding="utf-8")
        app_item = LAUNCHER_APPITEM_QML.read_text(encoding="utf-8")
        action_item = LAUNCHER_ACTIONITEM_QML.read_text(encoding="utf-8")
        wall_item = LAUNCHER_WALLITEM_QML.read_text(encoding="utf-8")

        self.assertIn("computeMaxHeight(", wrapper)
        self.assertIn("maxWidth: root.maxWidth", wrapper)
        self.assertIn("Math.max(1, root.maxHeight - search.implicitHeight - root.padding * 3)", content)
        self.assertIn("Math.min(root.maxHeight, root.Tokens.sizes.launcher.wallpaperHeight)", clist)
        # Verify AppItem and ActionItem elide titles and clamp widths cleanly
        self.assertEqual(app_item.count("elide: Text.ElideRight"), 2)
        self.assertEqual(action_item.count("elide: Text.ElideRight"), 2)
        self.assertIn("Math.max(0, parent.width)", app_item)
        self.assertIn("Math.max(0, parent.width)", action_item)
        self.assertIn("Math.max(0, image.width - Tokens.padding.medium * 2)", wall_item)

        if not shutil.which("node"):
            self.skipTest("node not installed")
        fn_width = _extract_qml_function(clist, "computeLauncherWidth")
        fn_maxh = _extract_qml_function(wrapper, "computeMaxHeight")
        fn_applist = _extract_qml_function(LAUNCHER_APPLIST_QML.read_text(encoding="utf-8"), "computeListHeight")
        fn_wall = _extract_qml_function(LAUNCHER_WALLLIST_QML.read_text(encoding="utf-8"), "computeWallpaperLayout")
        script = f"""
{fn_width}
{fn_maxh}
{fn_applist}
{fn_wall}
const avail = w => Math.max(1, Math.floor(w * 0.9) - 32);
console.log(JSON.stringify({{
    apps_1920: computeLauncherWidth(600, avail(1920)),
    apps_1536: computeLauncherWidth(600, avail(1536)),
    apps_1366: computeLauncherWidth(600, avail(1366)),
    apps_1280: computeLauncherWidth(600, avail(1280)),
    apps_1080: computeLauncherWidth(600, avail(1080)),
    apps_600: computeLauncherWidth(600, avail(600)),
    wall_1920: computeLauncherWidth(720, avail(1920)),
    wall_600: computeLauncherWidth(720, avail(600)),
    maxh_1080: computeMaxHeight(1080, 10, false, 0),
    maxh_1080_dash: computeMaxHeight(1080, 10, true, 360),
    maxh_240: computeMaxHeight(240, 10, false, 0),
    maxh_240_dash: computeMaxHeight(240, 10, true, 360),
    applist_empty: computeListHeight(57, 8, 8, 0),
    applist_one: computeListHeight(57, 8, 8, 1),
    applist_five: computeListHeight(57, 8, 8, 5),
    wall_layout_1920: computeWallpaperLayout(1920, avail(1920), 200, 280, 200, 12, 16, 4, 20, 40, 0, 28, 5, 10),
    wall_layout_600: computeWallpaperLayout(600, avail(600), 200, 280, 200, 12, 16, 4, 20, 40, 0, 28, 5, 10),
    wall_layout_600_dash: computeWallpaperLayout(600, avail(600), 120, 280, 200, 12, 16, 4, 20, 40, 0, 28, 5, 10),
    wall_layout_600_sidebar: computeWallpaperLayout(600, avail(600), 200, 280, 200, 12, 16, 4, 20, 40, 420, 28, 5, 10),
    wall_layout_320: computeWallpaperLayout(320, avail(320), 152, 280, 200, 12, 16, 4, 20, 40, 0, 28, 5, 10),
    wall_layout_empty: computeWallpaperLayout(1920, avail(1920), 200, 280, 200, 12, 16, 4, 20, 40, 0, 28, 5, 0),
    wall_layout_zero_screen: computeWallpaperLayout(0, 0, 0, 280, 200, 12, 16, 4, 20, 40, 0, 28, 5, 10),
}}));
"""
        proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout.strip())
        for k in ("apps_1920", "apps_1536", "apps_1366", "apps_1280", "apps_1080"):
            self.assertEqual(res[k], 600, k)
        self.assertEqual(res["wall_1920"], 720)
        self.assertEqual(res["apps_600"], 508)
        self.assertEqual(res["wall_600"], 508)

        # Wrapper maxHeight never exceeds screen.height - border*2 and stays >= 1
        self.assertEqual(res["maxh_1080"], 1060)
        self.assertEqual(res["maxh_1080_dash"], 700)
        self.assertEqual(res["maxh_240"], 220)
        self.assertLessEqual(res["maxh_240"], 240)
        self.assertEqual(res["maxh_240_dash"], 1)

        # AppList implicitHeight is 0 when empty (never negative) and exact when non-empty
        self.assertEqual(res["applist_empty"], 0)
        self.assertEqual(res["applist_one"], 57)
        self.assertEqual(res["applist_five"], 57 * 5 + 8 * 4)

        # Wallpaper layout: 1920x1080 preserves 280px & 5 items; 600x500 (with/without sidebar) & 320x240 show >= 1 item
        self.assertEqual(res["wall_layout_1920"]["numItems"], 5)
        self.assertEqual(res["wall_layout_1920"]["cardImageWidth"], 280)
        self.assertEqual(res["wall_layout_600"]["numItems"], 1)
        # 600x500 with Dashboard reducing available wallpaper height to 120px:
        # card shrinks proportionally to 120x68 (68 + 52 chrome = 120 <= 120) preserving 16:9
        self.assertEqual(res["wall_layout_600_dash"]["numItems"], 3)
        self.assertEqual(res["wall_layout_600_dash"]["cardImageWidth"], 120)
        self.assertEqual(res["wall_layout_600_dash"]["cardImageHeight"], 68)
        self.assertLessEqual(res["wall_layout_600_dash"]["cardImageHeight"] + 52, 120)
        self.assertAlmostEqual(
            res["wall_layout_600_dash"]["cardImageWidth"] / res["wall_layout_600_dash"]["cardImageHeight"],
            16.0 / 9.0,
            delta=0.05,
        )
        self.assertEqual(res["wall_layout_600_sidebar"]["numItems"], 1)
        self.assertGreater(res["wall_layout_600_sidebar"]["cardImageWidth"], 0)
        self.assertEqual(res["wall_layout_320"]["numItems"], 1)
        self.assertGreater(res["wall_layout_320"]["cardImageWidth"], 0)
        self.assertLessEqual(res["wall_layout_320"]["cardImageWidth"], 256 - 24)
        self.assertGreater(res["wall_layout_320"]["cardImageHeight"], 0)
        self.assertAlmostEqual(
            res["wall_layout_320"]["cardImageWidth"] / res["wall_layout_320"]["cardImageHeight"],
            16.0 / 9.0,
            delta=0.05,
        )
        # Empty count or zero screen never forces an item
        self.assertEqual(res["wall_layout_empty"]["numItems"], 0)
        self.assertEqual(res["wall_layout_zero_screen"]["numItems"], 0)

    def test_lock_screen_surface_center_and_weather_scenarios(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not installed")
        lock_content = LOCK_CONTENT_QML.read_text(encoding="utf-8")
        lock_surface = LOCK_SURFACE_QML.read_text(encoding="utf-8")
        lock_center = LOCK_CENTER_QML.read_text(encoding="utf-8")
        lock_weather = LOCK_WEATHER_QML.read_text(encoding="utf-8")
        lock_fetch = (REPO_ROOT / "modules" / "lock" / "Fetch.qml").read_text(encoding="utf-8")
        lock_media = (REPO_ROOT / "modules" / "lock" / "Media.qml").read_text(encoding="utf-8")

        self.assertIn("readonly property bool showSideColumns: root.width >= 760", lock_content)
        # Symmetry: both side columns share equal preferredWidth & minimumWidth
        self.assertEqual(lock_content.count("Layout.preferredWidth: 1"), 2)
        self.assertEqual(lock_content.count("Layout.minimumWidth: 0"), 2)
        self.assertIn("availableHeight: root.height", lock_content)

        # Dynamic lockContent resizing: expandProgress animated instead of breaking implicitWidth/implicitHeight bindings
        self.assertIn('property: "expandProgress"', lock_surface)
        self.assertNotIn('property: "implicitWidth"', lock_surface)
        self.assertNotIn('properties: "implicitWidth,implicitHeight"', lock_surface)

        # SHELL-33: Hourly forecast removed from Lock Screen only; current weather & Dashboard forecast preserved
        lock_brief = (REPO_ROOT / "modules" / "lock" / "weather" / "BriefInfo.qml").read_text(encoding="utf-8")
        dashboard_weather = (REPO_ROOT / "modules" / "dashboard" / "WeatherTab.qml").read_text(encoding="utf-8")
        weather_service = (REPO_ROOT / "services" / "Weather.qml").read_text(encoding="utf-8")

        self.assertFalse((REPO_ROOT / "modules" / "lock" / "weather" / "Forecast.qml").exists())
        self.assertNotIn("Forecast", lock_weather)
        self.assertNotIn("showForecast", lock_weather)
        self.assertIn("BriefInfo {", lock_weather)
        self.assertIn("Weather.reload()", lock_weather)
        self.assertIn("Weather.description", lock_brief)
        self.assertIn("Weather.temp", lock_brief)
        self.assertIn("Weather.icon", lock_brief)
        self.assertIn("Weather.forecast", dashboard_weather)
        self.assertIn("hourlyForecast", weather_service)

        # Left-column compact vertical budget wiring
        self.assertIn("property bool compact: false", lock_fetch)
        self.assertIn("property bool compact: false", lock_media)

        surface_js = _extract_qml_function(lock_surface, "computeLockSurfaceSize")
        anim_js = _extract_qml_function(lock_surface, "computeAnimatedSize")
        center_js = _extract_qml_function(lock_center, "computeCenterWidth")
        pfp_js = _extract_qml_function(lock_center, "computeProfilePicSize")

        script = f"""
{surface_js}
{anim_js}
{center_js}
{pfp_js}
const screens = {{
    svga_800: [800, 600],
    wsvga_1024: [1024, 600],
    hd_1366: [1366, 768],
    hd_1280: [1280, 720],
    fhd_1920: [1920, 1080],
    qhd_2560: [2560, 1440],
    wuxga_1536: [1536, 960],
    portrait_1080: [1080, 1920],
    narrow_600: [600, 500],
    tiny_320: [320, 240],
}};
const out = {{}};
for (const [k, [sw, sh]] of Object.entries(screens)) {{
    const s = computeLockSurfaceSize(sw, sh, 0.7, 16.0 / 9.0, 32);
    const showSide = s.contentWidth >= 760;
    const cw = computeCenterWidth(600, sh, s.contentWidth, showSide);
    const pfp = computeProfilePicSize(cw, s.contentHeight);
    const sideWidth = showSide ? Math.floor((s.contentWidth - cw - 80) / 2) : 0;
    // Conservative upper-bound estimate for left-column cards (simplified WeatherInfo + Fetch + Media + 2x12 spacing)
    const weatherH = s.contentHeight > 550 ? 186 : 140;
    const fetchH = s.contentHeight < 640 ? 165 : 250;
    const mediaH = s.contentHeight < 840 ? 126 : 158;
    const leftTotalH = weatherH + fetchH + mediaH + 24;
    // Dynamic resize after initAnim (expandProgress === 1) must match targetSize exactly
    const animW = computeAnimatedSize(112, s.width, 1);
    const animH = computeAnimatedSize(112, s.height, 1);
    out[k] = {{ s, showSide, cw, pfp, sideWidth, leftTotalH, animW, animH }};
}}
out.zero_fallback = computeLockSurfaceSize(0, 0, 0.7, 16.0 / 9.0, 32);
out.anim_start = [computeAnimatedSize(112, 1344, 0), computeAnimatedSize(112, 756, 0)];
out.anim_mid = [computeAnimatedSize(112, 1344, 0.5), computeAnimatedSize(112, 756, 0.5)];
console.log(JSON.stringify(out));
"""
        proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout.strip())

        # Reference 1920x1080 preserved verbatim: 1344x756, 3 columns, center=450, left column fits with breathing room
        self.assertEqual(res["fhd_1920"]["s"]["width"], 1344)
        self.assertEqual(res["fhd_1920"]["s"]["height"], 756)
        self.assertTrue(res["fhd_1920"]["showSide"])
        self.assertEqual(res["fhd_1920"]["cw"], 450)
        self.assertLessEqual(res["fhd_1920"]["leftTotalH"], res["fhd_1920"]["s"]["contentHeight"])

        # 2560x1440 fits comfortably
        self.assertLessEqual(res["qhd_2560"]["leftTotalH"], res["qhd_2560"]["s"]["contentHeight"])

        # Compact geometries (800x600, 1024x600, 1280x720, 1920x1080): ProfilePic never overflows height
        for k in ("svga_800", "wsvga_1024", "hd_1280", "fhd_1920", "narrow_600", "tiny_320"):
            self.assertGreater(res[k]["pfp"], 0, k)
            self.assertLessEqual(res[k]["pfp"], int(res[k]["s"]["contentHeight"] * 0.30), k)
            self.assertLessEqual(res[k]["pfp"], res[k]["cw"], k)
            # lockBg (animW/animH at progress=1) always matches targetSize & stays strictly >= content
            self.assertEqual(res[k]["animW"], res[k]["s"]["width"], k)
            self.assertEqual(res[k]["animH"], res[k]["s"]["height"], k)
            self.assertGreater(res[k]["animW"], res[k]["s"]["contentWidth"], k)
            self.assertGreater(res[k]["animH"], res[k]["s"]["contentHeight"], k)

        # Animation bounds at start (progress=0) and midpoint (progress=0.5)
        self.assertEqual(res["anim_start"], [112, 112])
        self.assertEqual(res["anim_mid"], [728, 434])

        # 1536x960 (1920x1200@1.25x): 1195x672, 3 columns, center=400
        self.assertEqual(res["wuxga_1536"]["s"]["width"], 1195)
        self.assertEqual(res["wuxga_1536"]["s"]["height"], 672)
        self.assertTrue(res["wuxga_1536"]["showSide"])
        self.assertEqual(res["wuxga_1536"]["cw"], 400)

        # 1366x768 & 1280x720: 3 columns
        self.assertEqual(res["hd_1366"]["s"]["width"], 956)
        self.assertEqual(res["hd_1366"]["cw"], 320)
        self.assertEqual(res["hd_1280"]["s"]["width"], 896)
        self.assertEqual(res["hd_1280"]["cw"], 300)

        # Portrait 1080x1920: clamped to 993x1344 (never 2389!), center capped to 432, sideWidth >= 220
        self.assertEqual(res["portrait_1080"]["s"]["width"], 993)
        self.assertEqual(res["portrait_1080"]["s"]["height"], 1344)
        self.assertTrue(res["portrait_1080"]["showSide"])
        self.assertEqual(res["portrait_1080"]["cw"], 432)
        self.assertGreaterEqual(res["portrait_1080"]["sideWidth"], 220)

        # Narrow 600x500 & tiny 320x240: side columns hidden, center gets safe positive width <= contentWidth
        for k, (sw, sh) in [("narrow_600", (600, 500)), ("tiny_320", (320, 240))]:
            self.assertFalse(res[k]["showSide"], k)
            self.assertLessEqual(res[k]["s"]["width"], int(sw * 0.92), k)
            self.assertLessEqual(res[k]["s"]["height"], int(sh * 0.92), k)
            self.assertGreater(res[k]["cw"], 0, k)
            self.assertLessEqual(res[k]["cw"], res[k]["s"]["contentWidth"], k)

        # Zero fallback: strictly positive
        self.assertGreater(res["zero_fallback"]["width"], 0)
        self.assertGreater(res["zero_fallback"]["contentWidth"], 0)

    def test_weather_tab_windowinfo_popouts_and_session_responsive_scenarios(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not installed")
        self.assertIn("Math.min(400,", POPOUTS_PASSWORD_QML.read_text(encoding="utf-8"))

        weather_js = _extract_qml_function(DASH_WEATHER_QML.read_text(encoding="utf-8"), "computeClampedWidth")
        winfo_js = _extract_qml_function(WINFO_QML.read_text(encoding="utf-8"), "computeWindowInfoSize")
        popout_js = _extract_qml_function(POPOUTS_WRAPPER_QML.read_text(encoding="utf-8"), "computePopoutDimension")
        session_js = _extract_qml_function(SESSION_WRAPPER_QML.read_text(encoding="utf-8"), "computeSessionHeight")

        script = f"""
{weather_js}
{winfo_js}
{popout_js}
{session_js}
console.log(JSON.stringify({{
    weather_1920: computeClampedWidth(840, 1816),
    weather_600: computeClampedWidth(840, 520),
    weather_320: computeClampedWidth(840, 240),
    winfo_1920: computeWindowInfoSize(1920, 1080, 0.7, 1100, 500),
    winfo_1080_portrait: computeWindowInfoSize(1080, 1920, 0.7, 1100, 500),
    winfo_600: computeWindowInfoSize(600, 500, 0.7, 1100, 500),
    winfo_320: computeWindowInfoSize(320, 240, 0.7, 1100, 500),
    winfo_zero: computeWindowInfoSize(0, 0, 0.7, 0, 500),
    popout_w_1920: computePopoutDimension(400, 1920, 60),
    popout_w_320: computePopoutDimension(400, 320, 60),
    popout_h_240: computePopoutDimension(400, 240, 20),
    popout_empty: computePopoutDimension(0, 1920, 60),
    session_1080: computeSessionHeight(510, 1080),
    session_500: computeSessionHeight(510, 500),
    session_240: computeSessionHeight(510, 240),
    session_zero: computeSessionHeight(510, 0),
}}));
"""
        proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout.strip())

        # WeatherTab: 840 preserved on wide, clamped on narrow/tiny
        self.assertEqual(res["weather_1920"], 840)
        self.assertEqual(res["weather_600"], 520)
        self.assertEqual(res["weather_320"], 240)

        # WindowInfo: preserved on 1920x1080, clamped on portrait/narrow/tiny, positive on zero
        self.assertEqual(res["winfo_1920"], {"width": 1100, "height": 756, "detailsWidth": 500})
        self.assertEqual(res["winfo_1080_portrait"]["width"], 972)
        self.assertLessEqual(res["winfo_1080_portrait"]["detailsWidth"], 486)
        self.assertEqual(res["winfo_600"]["width"], 540)
        self.assertEqual(res["winfo_600"]["detailsWidth"], 270)
        self.assertEqual(res["winfo_320"]["width"], 288)
        self.assertEqual(res["winfo_320"]["height"], 168)
        self.assertGreater(res["winfo_zero"]["width"], 0)
        self.assertGreater(res["winfo_zero"]["height"], 0)

        # Popouts: preserved on 1920x1080, clamped on 320x240, 0 when closed
        self.assertEqual(res["popout_w_1920"], 400)
        self.assertEqual(res["popout_w_320"], 260)
        self.assertEqual(res["popout_h_240"], 220)
        self.assertEqual(res["popout_empty"], 0)

        # Session: 510 preserved on 1080p, clamped to 90% on 500p/240p
        self.assertEqual(res["session_1080"], 510)
        self.assertEqual(res["session_500"], 450)
        self.assertEqual(res["session_240"], 216)
        self.assertEqual(res["session_zero"], 510)


if __name__ == "__main__":
    unittest.main()
