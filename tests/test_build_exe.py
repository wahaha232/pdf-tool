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
