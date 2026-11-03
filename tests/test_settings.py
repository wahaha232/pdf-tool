import json
import os
import tempfile
import unittest

from support import PROJECT  # noqa: F401

from unittest import mock

from pdftool import settings as settings_mod
from pdftool.settings import DEFAULTS, load_settings, resolve_theme, save_settings, settings_path


class PortablePathTests(unittest.TestCase):
    """打包後的 exe 把偏好設定存在 exe 旁邊，資料夾不能寫入時才存 %APPDATA%。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = os.path.join(self.tmp.name, "PDFTool")
        self.appdata = os.path.join(self.tmp.name, "AppData")
        os.makedirs(self.app)
        patcher = mock.patch.dict(os.environ, {"APPDATA": self.appdata})
        patcher.start()
        self.addCleanup(patcher.stop)
        settings_mod._writable.cache_clear()
        self.addCleanup(settings_mod._writable.cache_clear)

    def appdata_file(self):
        return os.path.join(self.appdata, "PDFTool", "settings.json")

    def test_frozen_uses_exe_folder(self):
        self.assertEqual(settings_path(frozen=True, folder=self.app), os.path.join(self.app, "settings.json"))
        self.assertEqual(os.listdir(self.app), [])  # 寫入測試不留下暫存檔

    def test_source_run_uses_appdata(self):
        self.assertEqual(settings_path(frozen=False, folder=self.app), self.appdata_file())

    def test_read_only_folder_falls_back_to_appdata(self):
        with mock.patch.object(settings_mod.tempfile, "mkstemp", side_effect=PermissionError):
            self.assertEqual(settings_path(frozen=True, folder=self.app), self.appdata_file())

    def test_old_appdata_settings_are_carried_over(self):
        save_settings(dict(DEFAULTS, theme="dark"), self.appdata_file())
        portable = os.path.join(self.app, "settings.json")
        self.assertEqual(load_settings(portable, fallback=self.appdata_file())["theme"], "dark")
        save_settings(dict(DEFAULTS, theme="light"), portable)
        self.assertEqual(load_settings(portable, fallback=self.appdata_file())["theme"], "light")

    def test_default_load_reads_appdata_when_portable_file_missing(self):
        save_settings(dict(DEFAULTS, close_to_tray=True), self.appdata_file())
        with mock.patch.object(settings_mod.sys, "frozen", True, create=True), \
                mock.patch("pdftool.config.app_dir", return_value=self.app):
            self.assertEqual(settings_path(), os.path.join(self.app, "settings.json"))
            self.assertTrue(load_settings()["close_to_tray"])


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
