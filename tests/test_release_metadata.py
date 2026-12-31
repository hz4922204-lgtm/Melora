"""The app version and the installer version must stay in lockstep."""
import re
import unittest
from pathlib import Path

import melora_version

ROOT = Path(__file__).resolve().parent.parent


class ReleaseMetadataTests(unittest.TestCase):
    def test_installer_matches_app_version(self):
        text = (ROOT / "installer" / "Melora.iss").read_text(encoding="utf-8")
        app = re.search(r'#define AppVersion "([^"]+)"', text)
        info = re.search(r"VersionInfoVersion=([0-9.]+)", text)
        self.assertIsNotNone(app)
        self.assertIsNotNone(info)
        self.assertEqual(app.group(1), melora_version.APP_VERSION)
        self.assertEqual(info.group(1), melora_version.APP_VERSION + ".0")
        self.assertRegex(melora_version.APP_VERSION, r"^\d+\.\d+\.\d+$")

    def test_release_tooling_is_present(self):
        for relative in (
            ".github/workflows/tests.yml",
            "installer/release.ps1",
            "installer/make_zip.py",
            "installer/build_installer.ps1",
        ):
            self.assertTrue((ROOT / relative).is_file(),
                            "missing release file: " + relative)

    def test_icon_assets_are_present(self):
        for relative in ("assets/melora.ico", "assets/melora.png"):
            path = ROOT / relative
            self.assertTrue(path.is_file(), "missing icon: " + relative)
            self.assertGreater(path.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
