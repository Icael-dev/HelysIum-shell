from pathlib import Path
import unittest


REPO_ROOT = Path(__file__).resolve().parent.parent


class BrandingAndMediaTests(unittest.TestCase):
    def test_legacy_unlicensed_assets_removed(self) -> None:
        for rel in ("assets/kurukuru.gif", "assets/bongocat.gif", "assets/dino.png"):
            self.assertFalse((REPO_ROOT / rel).exists(), f"{rel} should be removed")

        # Official HelysIum logo and wallpaper must remain intact
        self.assertTrue((REPO_ROOT / "assets/logo.png").is_file())
        self.assertTrue((REPO_ROOT / "assets/wallpaper.jpeg").is_file())

    def test_animated_logo_uses_helysium_logo_component(self) -> None:
        content = (REPO_ROOT / "modules/nexus/common/AnimatedLogo.qml").read_text(encoding="utf-8")
        self.assertIn("Logo {", content)
        self.assertNotIn("PathSvg", content)
        self.assertNotIn("QtQuick.Shapes", content)
        self.assertIn("signal animationCompleted", content)
        self.assertIn("property bool skipIntroAnimation", content)

    def test_userpaths_preserves_custom_properties_with_empty_defaults(self) -> None:
        content = (REPO_ROOT / "plugin/src/HelysIum/Config/userpaths.hpp").read_text(encoding="utf-8")
        for prop in ("sessionGif", "mediaGif", "noNotifsPic", "lockNoNotifsPic"):
            self.assertIn(f'CONFIG_PROPERTY(QString, {prop}, u""_s)', content)
        for legacy in ("kurukuru.gif", "bongocat.gif", "dino.png"):
            self.assertNotIn(legacy, content)

    def test_media_and_notif_fallbacks_preserve_user_overrides(self) -> None:
        media_qml = (REPO_ROOT / "modules/dashboard/dash/Media.qml").read_text(encoding="utf-8")
        self.assertIn("Config.paths.mediaGif.trim()", media_qml)
        self.assertNotIn("bongocat", media_qml.lower())

        sidebar_qml = (REPO_ROOT / "modules/sidebar/NotifDock.qml").read_text(encoding="utf-8")
        self.assertIn("Config.paths.noNotifsPic.trim()", sidebar_qml)
        self.assertIn("notifications_paused", sidebar_qml)

        lock_qml = (REPO_ROOT / "modules/lock/NotifDock.qml").read_text(encoding="utf-8")
        self.assertIn("Config.paths.lockNoNotifsPic.trim()", lock_qml)
        self.assertIn("notifications_paused", lock_qml)

    def test_readme_has_no_legacy_video_or_assets(self) -> None:
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("0840f496-575c-4ca6-83a8-87bb01a85c5f", readme)
        for legacy in ("kurukuru.gif", "bongocat.gif", "dino.png"):
            self.assertNotIn(legacy, readme)

    def test_about_page_shows_credits_and_no_static_plugins_zero(self) -> None:
        about = (REPO_ROOT / "modules/nexus/pages/AboutPage.qml").read_text(encoding="utf-8")
        self.assertNotIn("pluginCount", about)
        self.assertNotIn("Loaded plugins", about)
        self.assertIn('Tr.tr("Credits")', about)
        self.assertIn("GPL-3.0-only", about)
        self.assertIn("NOTICE", about)


if __name__ == "__main__":
    unittest.main()
