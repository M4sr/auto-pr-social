import os
import unittest
from unittest import mock

from prsocial import platform_signup as ps


class BrowserCandidatesTest(unittest.TestCase):
    def _run(self, env=None, which=None, files=()):
        env = dict(env or {})
        for key in ("PRSOCIAL_BROWSER", "PRSOCIAL_CHROMIUM"):
            env.setdefault(key, "")
        files = set(files)

        def fake_which(name):
            return (which or {}).get(name)

        def fake_isfile(path):
            return path in files

        with mock.patch.object(ps, "is_termux", return_value=False), \
                mock.patch.object(ps.shutil, "which", side_effect=fake_which), \
                mock.patch.object(ps.os.path, "isfile", side_effect=fake_isfile), \
                mock.patch.object(ps.os, "access", return_value=True), \
                mock.patch.dict(os.environ, env, clear=False):
            return ps.browser_candidates()

    def test_desktop_prefers_brave_before_playwright(self):
        out = self._run(
            which={"brave-browser": "/usr/bin/brave-browser"},
            files={"/usr/bin/brave-browser"},
        )
        self.assertEqual(out[0], ("brave-browser", "/usr/bin/brave-browser"))
        self.assertEqual(out[-1], ("Playwright Chromium", None))

    def test_desktop_falls_back_to_playwright_without_system_browser(self):
        out = self._run()
        self.assertEqual(out, [("Playwright Chromium", None)])

    def test_env_override_wins(self):
        out = self._run(
            env={"PRSOCIAL_BROWSER": "/opt/brave/brave"},
            which={"brave-browser": "/usr/bin/brave-browser"},
            files={"/opt/brave/brave", "/usr/bin/brave-browser"},
        )
        self.assertEqual(out[0], ("brave", "/opt/brave/brave"))

    def test_termux_uses_system_chromium_without_desktop_paths(self):
        prefix = "/data/data/com.termux/files/usr"
        chromium = prefix + "/bin/chromium"
        with mock.patch.object(ps, "is_termux", return_value=True), \
                mock.patch.object(ps, "_termux_prefix", return_value=prefix), \
                mock.patch.object(ps.shutil, "which",
                                  side_effect=lambda name: "/usr/bin/brave-browser"), \
                mock.patch.object(ps.os.path, "isfile",
                                  side_effect=lambda p: p == chromium), \
                mock.patch.object(ps.os, "access", return_value=True), \
                mock.patch.dict(os.environ, {"PRSOCIAL_BROWSER": "",
                                             "PRSOCIAL_CHROMIUM": ""}, clear=False):
            out = ps.browser_candidates()
        self.assertEqual(out[0], ("chromium", chromium))
        self.assertEqual(out[-1], ("Playwright Chromium", None))
        self.assertNotIn("/usr/bin/brave-browser", [exe for _label, exe in out])


if __name__ == "__main__":
    unittest.main()
