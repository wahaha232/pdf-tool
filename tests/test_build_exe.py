import importlib.util
import os
import tempfile
import unittest

from support import PROJECT

_spec = importlib.util.spec_from_file_location("build_exe", os.path.join(PROJECT, "scripts", "build_exe.py"))
build_exe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_exe)


def _touch(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


class BundleGhostscriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.install = os.path.join(self.tmp.name, "gs10.08.0")
        self.dist = os.path.join(self.tmp.name, "dist")

    def test_copies_exe_dll_and_license_with_notice(self):
        exe = _touch(os.path.join(self.install, "bin", "gswin64c.exe"))
        _touch(os.path.join(self.install, "bin", "gsdll64.dll"), b"dll")
        _touch(os.path.join(self.install, "bin", "gswin64.exe"))
        _touch(os.path.join(self.install, "LICENSE"), b"AGPL")
        dest_bin, _ = build_exe.bundle_ghostscript(exe, self.dist)
        self.assertEqual(dest_bin, os.path.join(self.dist, "ghostscript", "bin"))
        self.assertEqual(sorted(os.listdir(dest_bin)), ["gsdll64.dll", "gswin64c.exe"])
        gs_root = os.path.join(self.dist, "ghostscript")
        self.assertTrue(os.path.isfile(os.path.join(gs_root, "LICENSE")))
        with open(os.path.join(gs_root, "GHOSTSCRIPT-NOTICE.txt"), encoding="utf-8") as fh:
            notice = fh.read()
        self.assertIn("AGPL", notice)
        self.assertIn("LICENSE", notice)

    def test_copying_from_doc_folder(self):
        exe = _touch(os.path.join(self.install, "bin", "gswin64c.exe"))
        _touch(os.path.join(self.install, "bin", "gsdll64.dll"))
        _touch(os.path.join(self.install, "doc", "COPYING"), b"AGPL text")
        build_exe.bundle_ghostscript(exe, self.dist)
        self.assertTrue(os.path.isfile(os.path.join(self.dist, "ghostscript", "COPYING")))

    def test_accepts_bin_folder(self):
        _touch(os.path.join(self.install, "bin", "gswin64c.exe"))
        _touch(os.path.join(self.install, "bin", "gsdll64.dll"))
        dest_bin, _ = build_exe.bundle_ghostscript(os.path.join(self.install, "bin"), self.dist)
        self.assertTrue(os.path.isfile(os.path.join(dest_bin, "gsdll64.dll")))

    def test_missing_dll_stops(self):
        exe = _touch(os.path.join(self.install, "bin", "gswin64c.exe"))
        with self.assertRaises(SystemExit):
            build_exe.bundle_ghostscript(exe, self.dist)
        self.assertFalse(os.path.exists(self.dist))


class TrimAndZipTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dist = os.path.join(self.tmp.name, "dist", "PDFTool")
        self.tkdnd = os.path.join(self.dist, "_internal", "tkinterdnd2", "tkdnd")
        self.tcl = os.path.join(self.dist, "_internal", "_tcl_data")

    def test_trim_keeps_win_x64_and_tcl_encodings(self):
        for platform in ("win-x64", "win-x86", "linux-x64", "osx-arm64"):
            _touch(os.path.join(self.tkdnd, platform, "lib.dll"), b"1234")
        _touch(os.path.join(self.tcl, "tzdata", "Asia", "Taipei"), b"12")
        _touch(os.path.join(self.tcl, "msgs", "zh_tw.msg"), b"12")
        _touch(os.path.join(self.tcl, "encoding", "cp950.enc"))
        _touch(os.path.join(self.dist, "_internal", "_tk_data", "msgs", "zh_cn.msg"))
        self.assertEqual(build_exe.trim_unused(self.dist), 4 * 3 + 2 * 2)
        self.assertEqual(os.listdir(self.tkdnd), ["win-x64"])
        self.assertEqual(os.listdir(self.tcl), ["encoding"])
        self.assertTrue(os.path.isdir(os.path.join(self.dist, "_internal", "_tk_data", "msgs")))
        self.assertEqual(build_exe.trim_unused(self.dist), 0)  # 重複執行不出錯

    def test_trim_leaves_tkdnd_alone_without_win_x64(self):
        _touch(os.path.join(self.tkdnd, "win-arm64", "lib.dll"))
        build_exe.trim_unused(self.dist)
        self.assertEqual(os.listdir(self.tkdnd), ["win-arm64"])

    def test_zip_has_top_folder_and_skips_personal_settings(self):
        import zipfile

        _touch(os.path.join(self.dist, "PDFTool.exe"), b"exe")
        _touch(os.path.join(self.dist, "_internal", "settings.json"), b"{}")  # 不在根目錄，不是個人設定
        _touch(os.path.join(self.dist, "settings.json"), b"{}")
        _touch(os.path.join(self.dist, "Config.json"), b"{}")
        path = build_exe.make_zip(self.dist, "9.9.9")
        self.assertEqual(path, os.path.join(self.tmp.name, "dist", "PDFTool-9.9.9-win64.zip"))
        self.assertFalse(os.path.exists(path + ".part"))
        with zipfile.ZipFile(path) as zf:
            self.assertIsNone(zf.testzip())
            self.assertEqual(sorted(zf.namelist()), ["PDFTool/PDFTool.exe", "PDFTool/_internal/settings.json"])
            self.assertEqual(zf.read("PDFTool/PDFTool.exe"), b"exe")


class StripDebugTests(unittest.TestCase):
    def test_without_strip_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            _touch(os.path.join(tmp, "a.dll"))
            original = build_exe.find_strip
            build_exe.find_strip = lambda: None
            try:
                self.assertIsNone(build_exe.strip_debug(tmp))
            finally:
                build_exe.find_strip = original

    @unittest.skipUnless(build_exe.find_strip(), "需要 GNU strip（MinGW binutils）")
    def test_strips_debug_and_program_still_runs(self):
        # 用 strip 自己的副本當樣本：MinGW 編譯、帶除錯資訊的機率高，而且處理後可以執行 --version 驗證。
        with tempfile.TemporaryDirectory() as tmp:
            sample = os.path.join(tmp, "objdump.exe")
            source = os.path.join(os.path.dirname(build_exe.find_strip()), "objdump.exe")
            if not os.path.isfile(source):
                self.skipTest("找不到 objdump.exe 樣本")
            import shutil
            import subprocess

            shutil.copy2(source, sample)
            saved = build_exe.strip_debug(tmp)
            self.assertGreaterEqual(saved, 0)
            out = subprocess.run([sample, "--version"], capture_output=True, text=True, timeout=30)
            self.assertEqual(out.returncode, 0)


if __name__ == "__main__":
    unittest.main()
