"""2026-10-29 審查 P0：會產生錯誤輸出或刪除檔案的問題。"""

import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

import pikepdf
from support import ensure_testdata
from test_pageops import make_pdf

import pdftool.batch as batch_module
import pdftool.proc as compress_module
from pdftool.batch import BatchRunner
from pdftool.compress import build_gs_args, compress_pdf
from pdftool.gsfind import find_ghostscript
from pdftool.organizer import Organizer
from pdftool.pageops import extract_pages, merge_pdfs, remove_pages
from pdftool.pdfops import PasswordIncorrectError, PdfToolError, unlock_pdf
from pdftool.repair import repair_pdf

GS = find_ghostscript()
USER_PW = "open123"


def pages_of(path, password=""):
    with pikepdf.open(path, password=password) as pdf:
        return len(pdf.pages)


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.testdata = ensure_testdata()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def copy(self, name, as_name=None):
        dst = os.path.join(self.tmp.name, as_name or name)
        shutil.copy2(os.path.join(self.testdata, name), dst)
        return dst


@unittest.skipUnless(GS, "需要 Ghostscript")
class CompressPasswordTests(_Base):
    """有開啟密碼的 PDF：以前會輸出 1 頁空白並回報「壓縮完成」。"""

    def test_without_password_raises_and_writes_nothing(self):
        src = self.copy("user_pw.pdf")
        dst = os.path.join(self.tmp.name, "out.pdf")
        with self.assertRaises(PasswordIncorrectError):
            compress_pdf(src, dst, "screen", GS, timeout=120)
        self.assertFalse(os.path.exists(dst))
        self.assertFalse(os.path.exists(dst + ".part"))

    def test_with_password_keeps_all_pages(self):
        src = self.copy("user_pw.pdf")
        dst = os.path.join(self.tmp.name, "out.pdf")
        result = compress_pdf(src, dst, "screen", GS, timeout=120, password=USER_PW)
        self.assertTrue(result["ok"] or result["bigger"], result["message"])
        if result["ok"]:
            self.assertEqual(pages_of(dst), pages_of(src, USER_PW))

    def test_batch_asks_password(self):
        src = self.copy("user_pw.pdf")
        asked = []
        rows = []
        runner = BatchRunner({"ghostscript_path": GS, "timeout_seconds": 120}, threading.Event(),
                             lambda m: rows.append(m[1]) if m[0] == "row" else None)
        runner.run("compress", [src], level="screen",
                   password_provider=lambda p: asked.append(p) or USER_PW)
        self.assertEqual(asked, [src])
        self.assertNotEqual(rows[0]["status"], "失敗", rows)

    def test_gs_args_carry_password(self):
        args = build_gs_args(GS, "a.pdf", "b.pdf", "ebook", password="pw")
        self.assertIn("-sPDFPassword=pw", args)
        self.assertEqual(args[-1], "a.pdf")


class CompressPageCountTests(_Base):
    def test_page_count_mismatch_is_failure(self):
        src = os.path.join(self.tmp.name, "three.pdf")
        pdf = pikepdf.new()
        for _ in range(3):
            pdf.add_blank_page()
        pdf.save(src, compress_streams=False, object_stream_mode=pikepdf.ObjectStreamMode.disable)
        one = pikepdf.new()
        one.add_blank_page()
        import io

        buffer = io.BytesIO()
        one.save(buffer)
        payload = buffer.getvalue()
        self.assertLess(len(payload), os.path.getsize(src))

        def factory(args, **kwargs):
            out = [a for a in args if a.startswith("-sOutputFile=")][0].split("=", 1)[1]
            proc = mock.Mock(returncode=0)
            proc.communicate.side_effect = lambda timeout=None: (open(out, "wb").write(payload), (b"", b""))[1]
            proc.poll.return_value = 0
            return proc

        dst = os.path.join(self.tmp.name, "out.pdf")
        with mock.patch.object(compress_module.subprocess, "Popen", factory):
            result = compress_pdf(src, dst, "ebook", sys.executable)
        self.assertFalse(result["ok"])
        self.assertIn("頁數", result["message"])
        self.assertFalse(os.path.exists(dst))
        self.assertFalse(os.path.exists(dst + ".part"))


class PercentPathTests(_Base):
    def test_gs_args_escape_percent(self):
        args = build_gs_args("gs.exe", "a.pdf", r"C:\x%d\out%d.pdf", "ebook")
        self.assertIn(r"-sOutputFile=C:\x%%d\out%%d.pdf", args)

    @unittest.skipUnless(GS, "需要 Ghostscript")
    def test_compress_to_percent_name(self):
        src = self.copy("image_heavy.pdf")
        dst = os.path.join(self.tmp.name, "out%d.pdf")
        result = compress_pdf(src, dst, "screen", GS, timeout=120)
        self.assertTrue(result["ok"], result["message"])
        self.assertTrue(os.path.isfile(dst))
        self.assertEqual(pages_of(dst), pages_of(src))
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["image_heavy.pdf", "out%d.pdf"])

    @unittest.skipUnless(GS, "需要 Ghostscript")
    def test_repair_ghostscript_to_percent_name(self):
        from pdftool.repair import _repair_with_ghostscript

        src = self.copy("plain.pdf")
        dst = os.path.join(self.tmp.name, "fixed%d.pdf")
        result = _repair_with_ghostscript(src, dst, GS, 60, "qpdf 無法開啟")
        self.assertEqual(result["pages"], 3)
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["fixed%d.pdf", "plain.pdf"])

    @unittest.skipUnless(GS, "需要 Ghostscript")
    def test_repair_ghostscript_passes_password(self):
        from pdftool.repair import _repair_with_ghostscript

        src = self.copy("user_pw.pdf")
        dst = os.path.join(self.tmp.name, "fixed.pdf")
        result = _repair_with_ghostscript(src, dst, GS, 60, "qpdf 無法開啟", password=USER_PW)
        self.assertEqual(result["pages"], pages_of(src, USER_PW))


class SameFileTests(_Base):
    def assertUntouched(self, path, before):
        self.assertTrue(os.path.isfile(path))
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), before)

    def read(self, path):
        with open(path, "rb") as fh:
            return fh.read()

    def test_unlock_same_file_keeps_source(self):
        src = self.copy("copy_locked_aes256.pdf")
        before = self.read(src)
        with self.assertRaises(PdfToolError):
            unlock_pdf(src, src)
        self.assertUntouched(src, before)

    def test_unlock_failure_removes_only_part(self):
        src = self.copy("copy_locked_rc4.pdf")
        dst = os.path.join(self.tmp.name, "existing.pdf")
        with open(dst, "wb") as fh:
            fh.write(b"keep me")
        with mock.patch.object(pikepdf.Pdf, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                unlock_pdf(src, dst)
        self.assertEqual(self.read(dst), b"keep me")
        self.assertFalse(os.path.exists(dst + ".part"))

    def test_same_file_with_different_spelling(self):
        src = self.copy("plain.pdf")
        other = os.path.join(self.tmp.name, ".", "PLAIN.pdf")
        before = self.read(src)
        with self.assertRaises(PdfToolError):
            unlock_pdf(src, other)
        self.assertUntouched(src, before)

    def test_compress_same_file(self):
        src = self.copy("plain.pdf")
        with self.assertRaises(PdfToolError):
            compress_pdf(src, src, "ebook", sys.executable)

    def test_repair_same_file(self):
        src = self.copy("plain.pdf")
        before = self.read(src)
        with self.assertRaises(PdfToolError):
            repair_pdf(src, src)
        self.assertUntouched(src, before)

    def test_page_ops_same_file(self):
        src = make_pdf(os.path.join(self.tmp.name, "a.pdf"), 3)
        other = make_pdf(os.path.join(self.tmp.name, "b.pdf"), 2)
        before = self.read(src)
        for call in (lambda: remove_pages(src, src, "1"),
                     lambda: extract_pages(src, src, "1"),
                     lambda: merge_pdfs([src, other], src)):
            with self.assertRaises(PdfToolError):
                call()
            self.assertUntouched(src, before)

    def test_organizer_save_over_source(self):
        src = make_pdf(os.path.join(self.tmp.name, "a.pdf"), 3)
        before = self.read(src)
        org = Organizer()
        org.open_file(src)
        org.delete([0])
        with self.assertRaises(PdfToolError):
            org.save(src)
        self.assertUntouched(src, before)

    def test_ocr_same_file(self):
        from pdftool.ocr import ocr_pdf

        # plain.pdf 每一頁都有文字，會全部略過：以前會直接把結果存回來源檔。
        src = self.copy("plain.pdf")
        before = self.read(src)
        tessdata = os.path.join(self.tmp.name, "tessdata")
        os.makedirs(tessdata)
        for name in ("eng.traineddata", "pdf.ttf"):
            open(os.path.join(tessdata, name), "wb").close()
        with self.assertRaises(PdfToolError):
            ocr_pdf(src, src, sys.executable, tessdata, langs=("eng",))
        self.assertUntouched(src, before)


class BatchIsolationTests(_Base):
    def _runner(self, rows):
        return BatchRunner({"ghostscript_path": sys.executable}, threading.Event(),
                           lambda m: rows.append(m[1]) if m[0] == "row" else None)

    def test_unexpected_exception_only_fails_that_file(self):
        a, b = self.copy("plain.pdf", "a.pdf"), self.copy("plain.pdf", "b.pdf")
        errors = iter([pikepdf.PdfError("壞掉"), MemoryError()])

        def fake_compress(src, dst, *args, **kwargs):
            raise next(errors)

        rows = []
        with mock.patch.object(batch_module, "compress_pdf", fake_compress):
            summary = self._runner(rows).run("compress", [a, b], level="ebook")
        self.assertEqual(summary["failed"], 2)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row["status"] == "失敗" for row in rows))

    def test_pdfium_error_in_ocr_isolated(self):
        import pypdfium2 as pdfium

        a, b = self.copy("plain.pdf", "a.pdf"), self.copy("plain.pdf", "b.pdf")
        calls = []

        def fake_ocr(src, dst, *args, **kwargs):
            calls.append(src)
            if len(calls) == 1:
                raise pdfium.PdfiumError("boom")
            return {"pages": 3, "ocr_pages": 3, "skipped_pages": 0, "output": dst,
                    "_": shutil.copy2(src, dst)}

        rows = []
        with mock.patch.object(batch_module, "ocr_pdf", fake_ocr):
            summary = self._runner(rows).run("ocr", [a, b], options={"langs": ["eng"]})
        self.assertEqual((summary["failed"], summary["ok"]), (1, 1))

    def test_password_provider_error_is_row_failure(self):
        src = self.copy("user_pw.pdf")

        def broken(path):
            raise RuntimeError("對話框壞了")

        rows = []
        summary = self._runner(rows).run("repair", [src], password_provider=broken)
        self.assertEqual(summary["failed"], 1)
        self.assertIn("對話框壞了", rows[0]["message"])


class PumpTests(unittest.TestCase):
    def test_pump_reschedules_and_reports_handler_error(self):
        import queue

        from pdftool.ui import PdfToolApp

        scheduled = []
        status = []
        fake = types.SimpleNamespace(
            _queue=queue.Queue(),
            root=types.SimpleNamespace(after=lambda ms, fn: scheduled.append(fn)),
            status_var=types.SimpleNamespace(set=status.append),
        )
        fake._handle = mock.Mock(side_effect=[RuntimeError("壞訊息"), None])
        fake._pump = lambda: PdfToolApp._pump(fake)
        fake._queue.put(("bad",))
        fake._queue.put(("good",))
        PdfToolApp._pump(fake)
        self.assertEqual(len(scheduled), 1)
        self.assertEqual(fake._handle.call_count, 2)
        self.assertTrue(any("壞訊息" in text for text in status))


if __name__ == "__main__":
    unittest.main()
