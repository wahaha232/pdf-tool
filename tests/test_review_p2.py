"""2026-10-29 審查 P2：小錯誤與整理。"""

import importlib.util
import os
import sys
import tempfile
import unittest
from unittest import mock

from support import PROJECT

from pdftool._local.duration import format_duration
from pdftool._local.rank import rank_levels_by_size
from pdftool.settings import DEFAULTS, load_settings, save_settings

_spec = importlib.util.spec_from_file_location("build_exe", os.path.join(PROJECT, "scripts", "build_exe.py"))
build_exe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_exe)


def _touch(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


class DurationRolloverTests(unittest.TestCase):
    def test_seconds_round_up_to_a_minute(self):
        self.assertEqual(format_duration(59.996), "1 min 00 s")
        self.assertEqual(format_duration(59.994), "59.99 s")

    def test_minutes_round_up_to_an_hour(self):
        self.assertEqual(format_duration(3599.6), "1 h 00 min")
        self.assertEqual(format_duration(3599.4), "59 min 59 s")


class RankTypeTests(unittest.TestCase):
    def test_bool_and_non_numbers_rejected(self):
        for value in (True, False, "5", [1], {}):
            with self.subTest(value=value):
                with self.assertRaises(TypeError):
                    rank_levels_by_size({"screen": value, "ebook": 1})

    def test_numbers_and_none_accepted(self):
        self.assertEqual(rank_levels_by_size({"screen": 2.5, "ebook": 1, "printer": None}),
                         ["ebook", "screen", "printer"])


class RequirementsTests(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(PROJECT, name), encoding="utf-8") as fh:
            return [line.strip() for line in fh if line.strip()]

    def test_reportlab_only_for_development(self):
        self.assertFalse(any(line.lower().startswith("reportlab") for line in self.read("requirements.txt")))
        dev = self.read("requirements-dev.txt")
        self.assertEqual(dev[0], "-r requirements.txt")
        self.assertTrue(any(line.lower().startswith("reportlab") for line in dev))


class SettingsBareFileNameTests(unittest.TestCase):
    def test_save_with_file_name_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                save_settings(dict(DEFAULTS, theme="dark"), "settings.json")
                self.assertEqual(load_settings("settings.json")["theme"], "dark")
            finally:
                os.chdir(cwd)


class BuildExeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_shortcut_script_escapes_quotes(self):
        exe = r"C:\Users\O'Brien\dist\PDFTool\PDFTool.exe"
        script = build_exe.shortcut_script(exe)
        self.assertIn(r"$l.TargetPath = 'C:\Users\O''Brien\dist\PDFTool\PDFTool.exe';", script)
        self.assertIn(r"$l.WorkingDirectory = 'C:\Users\O''Brien\dist\PDFTool';", script)

    def test_strip_failure_does_not_stop_build(self):
        folder = os.path.join(self.tmp.name, "tess")
        _touch(os.path.join(folder, "a.dll"))
        _touch(os.path.join(folder, "b.exe"))
        # 用 python 當 strip：對 DLL 執行一定失敗。
        saved = build_exe.strip_debug(folder, strip=sys.executable)
        self.assertEqual(saved, 0)

    def test_notices_have_no_local_paths(self):
        install = os.path.join(self.tmp.name, "MyMachine-gs10")
        exe = _touch(os.path.join(install, "bin", "gswin64c.exe"))
        _touch(os.path.join(install, "bin", "gsdll64.dll"))
        dist = os.path.join(self.tmp.name, "dist")
        build_exe.bundle_ghostscript(exe, dist)
        with open(os.path.join(dist, "ghostscript", "GHOSTSCRIPT-NOTICE.txt"), encoding="utf-8") as fh:
            self.assertNotIn(install, fh.read())

        tess_dir = os.path.join(self.tmp.name, "MyMachine-tess")
        tess = _touch(os.path.join(tess_dir, "tesseract.exe"))
        tessdata = os.path.join(self.tmp.name, "td")
        for name in build_exe.OCR_DATA:
            _touch(os.path.join(tessdata, name + ".traineddata"))
        _touch(os.path.join(tessdata, "pdf.ttf"))
        with mock.patch.object(build_exe, "tesseract_dlls", return_value=[]), \
                mock.patch.object(build_exe, "strip_debug", return_value=None):
            build_exe.bundle_tesseract(tess, [tessdata], dist)
        with open(os.path.join(dist, "tesseract", "TESSERACT-NOTICE.txt"), encoding="utf-8") as fh:
            self.assertNotIn(tess_dir, fh.read())

    def test_version_file(self):
        path = os.path.join(self.tmp.name, "version.txt")
        build_exe.write_version_file(path, "1.2.3")
        from PyInstaller.utils.win32.versioninfo import load_version_info_from_text_file

        info = load_version_info_from_text_file(path)
        self.assertEqual(tuple(info.ffi.fileVersionMS.to_bytes(4, "big")[i] for i in (1, 3)), (1, 2))
        text = str(info)
        self.assertIn("1.2.3", text)
        self.assertIn("PDFTool.exe", text)

    def test_build_passes_version_file(self):
        captured = {}
        with mock.patch.object(build_exe.subprocess, "run", side_effect=lambda args, **k: captured.update(args=args)), \
                mock.patch.object(build_exe.shutil, "copy2"), \
                mock.patch.object(build_exe, "trim_unused", return_value=0):  # 不要動到真正的 dist
            build_exe.build()
        args = captured["args"]
        self.assertIn("--version-file", args)
        self.assertTrue(os.path.isfile(args[args.index("--version-file") + 1]))


class SelfCheckOkTests(unittest.TestCase):
    def test_ok_reflects_results(self):
        from pdftool.__main__ import all_checks_passed

        good = {"encryption_roundtrip": True, "unlock_xmp_ok": True, "render_ok": True, "thumbnail_ok": True, "theme_ok": True,
                "tray_ok": True, "ghostscript_ran": None, "ocr_ran": None}
        self.assertTrue(all_checks_passed(good))
        for key, bad in (("render_ok", False), ("ghostscript_ran", False), ("ocr_ran", False),
                         ("encryption_roundtrip", False), ("unlock_xmp_ok", False), ("tray_ok", False)):
            with self.subTest(key=key):
                self.assertFalse(all_checks_passed(dict(good, **{key: bad})))


class LocalMarkersTests(unittest.TestCase):
    def test_no_experiment_markers_in_local(self):
        folder = os.path.join(PROJECT, "pdftool", "_local")
        for name in os.listdir(folder):
            if name.endswith(".py"):
                with open(os.path.join(folder, name), encoding="utf-8") as fh:
                    text = fh.read()
                with self.subTest(name=name):
                    for marker in ("[地端]", "[雲端]", "tmp/projects"):
                        self.assertNotIn(marker, text)


class ReadmeTests(unittest.TestCase):
    def test_mentions_outputs_unencrypted(self):
        with open(os.path.join(PROJECT, "README.md"), encoding="utf-8") as fh:
            self.assertIn("所有輸出都不加密", fh.read())


if __name__ == "__main__":
    unittest.main()
