"""「覆蓋原始檔案」：解除限制與壓縮成功後取代原檔，失敗時原檔不變、不留暫存檔。"""

import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

import pikepdf
from support import ensure_testdata

from pdftool.batch import BatchRunner


class OverwriteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.rows = []
        self.data = ensure_testdata()

    def _runner(self, overwrite):
        return BatchRunner({"ghostscript_path": None}, threading.Event(),
                           lambda m: self.rows.append(m[1]) if m[0] == "row" else None, overwrite=overwrite)

    def _copy(self, name):
        dst = os.path.join(self.tmp.name, name)
        shutil.copy(os.path.join(self.data, name), dst)
        return dst

    def test_unlock_overwrites_original(self):
        path = self._copy("copy_locked_rc4.pdf")
        summary = self._runner(True).run("unlock", [path])
        self.assertEqual(summary["ok"], 1)
        self.assertEqual(os.listdir(self.tmp.name), ["copy_locked_rc4.pdf"])
        with pikepdf.open(path) as pdf:
            self.assertFalse(pdf.is_encrypted)
        self.assertEqual(self.rows[0]["output"], path)

    def test_unlock_default_keeps_original(self):
        path = self._copy("copy_locked_rc4.pdf")
        self._runner(False).run("unlock", [path])
        self.assertEqual(len(os.listdir(self.tmp.name)), 2)
        with pikepdf.open(path) as pdf:
            self.assertTrue(pdf.is_encrypted)

    def test_replace_failure_keeps_original_and_cleans_temp(self):
        path = self._copy("copy_locked_rc4.pdf")
        with open(path, "rb") as fh:
            original = fh.read()
        with mock.patch("pdftool.batch.os.replace", side_effect=PermissionError("locked")):
            summary = self._runner(True).run("unlock", [path])
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(os.listdir(self.tmp.name), ["copy_locked_rc4.pdf"])
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), original)

    def test_compress_overwrite_commits(self):
        path = self._copy("plain.pdf")
        runner = self._runner(True)
        dst = runner._target(path, "compressed")
        with open(dst, "wb") as fh:
            fh.write(b"%PDF-new")
        self.assertEqual(runner._commit(path, dst), path)
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), b"%PDF-new")
        self.assertEqual(os.listdir(self.tmp.name), ["plain.pdf"])


if __name__ == "__main__":
    unittest.main()
