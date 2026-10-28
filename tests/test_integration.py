import os
import shutil
import tempfile
import threading
import unittest

import pikepdf

from support import ensure_testdata

from pdftool.batch import BatchRunner
from pdftool.pdfops import PasswordIncorrectError, inspect_pdf, unlock_pdf
from pdftool.signature import has_digital_signature


class PdfOperationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.testdata = ensure_testdata()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.workdir = cls.tmp.name

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def path(self, name):
        return os.path.join(self.testdata, name)

    def copy(self, name):
        dst = os.path.join(self.workdir, name)
        shutil.copy2(self.path(name), dst)
        return dst

    def test_plain_is_not_encrypted(self):
        info = inspect_pdf(self.path("plain.pdf"))
        self.assertFalse(info["encrypted"])
        self.assertTrue(info["can_copy"])
        self.assertFalse(info["needs_password"])
        self.assertEqual(info["pages"], 3)

    def test_copy_locked_rc4(self):
        info = inspect_pdf(self.path("copy_locked_rc4.pdf"))
        self.assertTrue(info["encrypted"])
        self.assertFalse(info["can_copy"])
        self.assertFalse(info["needs_password"])
        self.assertEqual(info["pages"], 3)

    def test_copy_locked_aes256(self):
        info = inspect_pdf(self.path("copy_locked_aes256.pdf"))
        self.assertTrue(info["encrypted"])
        self.assertFalse(info["can_copy"])
        self.assertFalse(info["needs_password"])
        self.assertEqual(info["pages"], 3)

    def test_user_password_required(self):
        info = inspect_pdf(self.path("user_pw.pdf"))
        self.assertTrue(info["encrypted"])
        self.assertTrue(info["needs_password"])

    def test_image_heavy_is_large(self):
        info = inspect_pdf(self.path("image_heavy.pdf"))
        self.assertEqual(info["pages"], 1)
        self.assertGreater(os.path.getsize(self.path("image_heavy.pdf")), 500 * 1024)

    def _assert_unlocked_copy(self, name):
        src = self.copy(name)
        before = len(pikepdf.open(src).pages)
        dst = os.path.join(self.workdir, f"{name}_out.pdf")
        unlock_pdf(src, dst)
        with pikepdf.open(dst) as pdf:
            self.assertFalse(pdf.is_encrypted)
            self.assertEqual(len(pdf.pages), before)
        with pikepdf.open(src) as pdf:
            self.assertTrue(pdf.is_encrypted)
        return dst

    def test_unlock_rc4_without_password(self):
        self._assert_unlocked_copy("copy_locked_rc4.pdf")

    def test_unlock_aes256_without_password(self):
        self._assert_unlocked_copy("copy_locked_aes256.pdf")

    def test_unlock_with_wrong_password_creates_no_output(self):
        src = self.copy("user_pw.pdf")
        dst = os.path.join(self.workdir, "wrong_out.pdf")
        with self.assertRaises(PasswordIncorrectError):
            unlock_pdf(src, dst, "wrong-password")
        self.assertFalse(os.path.exists(dst))

    def test_unlock_with_correct_password(self):
        src = self.copy("user_pw.pdf")
        dst = os.path.join(self.workdir, "correct_out.pdf")
        unlock_pdf(src, dst, "open123")
        with pikepdf.open(dst) as pdf:
            self.assertFalse(pdf.is_encrypted)
            self.assertEqual(len(pdf.pages), 3)

    def test_signature_detection_on_testdata(self):
        self.assertFalse(has_digital_signature(self.path("plain.pdf")))
        self.assertTrue(has_digital_signature(self.path("signed_like.pdf")))


class BatchRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.testdata = ensure_testdata()
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _copy(self, name):
        dst = os.path.join(self.tmp.name, name)
        shutil.copy2(os.path.join(self.testdata, name), dst)
        return dst

    def _runner(self, gs_path, events):
        config = {"ghostscript_path": gs_path, "timeout_seconds": 10}
        return BatchRunner(config, threading.Event(), events.append)

    def test_unlock_wrong_password_reports_and_keeps_no_output(self):
        src = self._copy("user_pw.pdf")
        events = []
        summary = self._runner("", events).run(
            "unlock", [src], password_provider=lambda path: "nope"
        )
        self.assertEqual(summary["failed"], 1)
        rows = [event[1] for event in events if event[0] == "row"]
        self.assertEqual(len(rows), 1)
        self.assertIn("密碼錯誤", rows[0]["message"])
        outputs = [
            name
            for name in os.listdir(self.tmp.name)
            if name.startswith("user_pw_unlocked")
        ]
        self.assertEqual(outputs, [])

    def test_unlock_missing_password_counts_as_cancelled(self):
        src = self._copy("user_pw.pdf")
        events = []
        summary = self._runner("", events).run(
            "unlock", [src], password_provider=lambda path: None
        )
        self.assertEqual(summary["cancelled"], 1)
        outputs = [
            name
            for name in os.listdir(self.tmp.name)
            if name.startswith("user_pw_unlocked")
        ]
        self.assertEqual(outputs, [])

    def _read_bytes(self, path):
        with open(path, "rb") as fh:
            return fh.read()

    def test_unlock_success_writes_copy(self):
        src = self._copy("copy_locked_aes256.pdf")
        original = self._read_bytes(src)
        events = []
        summary = self._runner("", events).run("unlock", [src])
        self.assertEqual(summary["ok"], 1)
        rows = [event[1] for event in events if event[0] == "row"]
        self.assertTrue(rows[0]["ok"])
        self.assertTrue(os.path.isfile(rows[0]["output"]))
        with pikepdf.open(rows[0]["output"]) as pdf:
            self.assertFalse(pdf.is_encrypted)
        self.assertEqual(self._read_bytes(src), original)

    def test_batch_unlock_folder_into_output_dir(self):
        from pdftool.paths import expand_pdf_paths

        folder = os.path.join(self.tmp.name, "batch_in")
        os.makedirs(os.path.join(folder, "sub"), exist_ok=True)
        shutil.copy2(os.path.join(self.testdata, "copy_locked_rc4.pdf"), os.path.join(folder, "a.pdf"))
        shutil.copy2(os.path.join(self.testdata, "copy_locked_aes256.pdf"), os.path.join(folder, "sub", "a.pdf"))
        out = os.path.join(self.tmp.name, "batch_out")
        os.makedirs(out, exist_ok=True)
        files, skipped = expand_pdf_paths([folder])
        self.assertEqual((len(files), skipped), (2, 0))
        events = []
        config = {"ghostscript_path": "", "timeout_seconds": 10}
        summary = BatchRunner(config, threading.Event(), events.append, out).run("unlock", files)
        self.assertEqual(summary["ok"], 2)
        # 兩個子資料夾裡同名的 a.pdf 不能互相覆蓋。
        self.assertEqual(sorted(os.listdir(out)), ["a_unlocked(1).pdf", "a_unlocked.pdf"])
        self.assertEqual(sorted(os.listdir(folder)), ["a.pdf", "sub"])

    def test_compress_missing_ghostscript_fails_gracefully(self):
        src = self._copy("plain.pdf")
        events = []
        summary = self._runner(
            os.path.join(self.tmp.name, "missing.exe"), events
        ).run("compress", [src], level="ebook")
        self.assertEqual(summary["failed"], 1)
        rows = [event[1] for event in events if event[0] == "row"]
        self.assertIn("Ghostscript", rows[0]["message"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "plain_compressed.pdf")))

    def test_cancel_before_start_skips_all(self):
        src = self._copy("plain.pdf")
        events = []
        cancel = threading.Event()
        cancel.set()
        config = {"ghostscript_path": "", "timeout_seconds": 10}
        summary = BatchRunner(config, cancel, events.append).run("unlock", [src])
        self.assertEqual(summary["cancelled"], 1)
        self.assertEqual([event for event in events if event[0] == "row"], [])


if __name__ == "__main__":
    unittest.main()
