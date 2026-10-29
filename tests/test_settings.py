import json
import os
import tempfile
import unittest

from support import PROJECT  # noqa: F401

from pdftool.settings import DEFAULTS, load_settings, resolve_theme, save_settings


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "sub", "settings.json")

    def test_missing_file_gives_defaults(self):
        self.assertEqual(load_settings(self.path), DEFAULTS)

    def test_roundtrip(self):
        settings = dict(DEFAULTS, theme="dark", close_to_tray=True)
        save_settings(settings, self.path)
        self.assertEqual(load_settings(self.path), settings)
        self.assertFalse(os.path.exists(self.path + ".part"))

    def test_invalid_values_fall_back_per_field(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"theme": "neon", "minimize_to_tray": "yes", "close_to_tray": True}, fh)
        settings = load_settings(self.path)
        self.assertEqual(settings["theme"], "system")
        self.assertTrue(settings["minimize_to_tray"])
        self.assertTrue(settings["close_to_tray"])

    def test_broken_json(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{oops")
        self.assertEqual(load_settings(self.path), DEFAULTS)

    def test_resolve_theme(self):
        self.assertEqual(resolve_theme("dark"), "dark")
        self.assertEqual(resolve_theme("system", detector=lambda: "Dark"), "dark")
        self.assertEqual(resolve_theme("system", detector=lambda: None), "light")

        def broken():
            raise RuntimeError

        self.assertEqual(resolve_theme("system", detector=broken), "light")


if __name__ == "__main__":
    unittest.main()
