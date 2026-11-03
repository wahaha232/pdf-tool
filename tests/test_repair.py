import io
import os
import tempfile
import unittest

import pikepdf
from support import PROJECT

from pdftool.gsfind import find_ghostscript
from pdftool.pdfops import PdfToolError
from pdftool.repair import repair_pdf

GS = find_ghostscript()


def _sample_bytes(pages=3):
    pdf = pikepdf.new()
    for _ in range(pages):
        pdf.add_blank_page()
    buffer = io.BytesIO()
    pdf.save(buffer, compress_streams=False, object_stream_mode=pikepdf.ObjectStreamMode.disable)
    return buffer.getvalue()


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = _sample_bytes()

    def _write(self, name, blob):
        path = os.path.join(self.tmp.name, name)
        with open(path, "wb") as fh:
            fh.write(blob)
        return path

    def _check(self, dst, pages):
        with pikepdf.open(dst) as pdf:
            self.assertEqual(len(pdf.pages), pages)
            self.assertEqual(list(pdf.get_warnings()), [])  # 修好的檔案重新開啟不應再有警告

    def test_broken_xref_fixed_by_qpdf(self):
        src = self._write("bad.pdf", self.data.replace(b"xref", b"xrxx", 1))
        dst = os.path.join(self.tmp.name, "fixed.pdf")
        result = repair_pdf(src, dst)
        self.assertEqual(result["method"], "qpdf")
        self.assertTrue(result["warnings"])
        self._check(dst, 3)

    def test_truncated_file_fixed_by_qpdf(self):
        src = self._write("cut.pdf", self.data[: int(len(self.data) * 0.8)])
        dst = os.path.join(self.tmp.name, "fixed.pdf")
        self.assertEqual(repair_pdf(src, dst)["method"], "qpdf")
        self._check(dst, 3)

    def test_junk_fails_without_output(self):
        src = self._write("junk.pdf", b"%PDF-1.7\n" + b"junk" * 100)
        dst = os.path.join(self.tmp.name, "fixed.pdf")
        with self.assertRaises(PdfToolError):
            repair_pdf(src, dst, gs_exe=GS)
        self.assertFalse(os.path.exists(dst))
        self.assertFalse(os.path.exists(dst + ".part"))

    def test_unopenable_without_ghostscript_explains(self):
        src = self._write("junk.pdf", b"%PDF-1.7\n" + b"junk" * 100)
        with self.assertRaisesRegex(PdfToolError, "需要 Ghostscript"):
            repair_pdf(src, os.path.join(self.tmp.name, "fixed.pdf"), gs_exe=None)

    @unittest.skipUnless(GS, "需要 Ghostscript")
    def test_ghostscript_rewrite_path(self):
        # 找不到 qpdf 修不好、Ghostscript 修得好的穩定樣本，直接驗證 Ghostscript 重寫這條路徑。
        from pdftool.repair import _repair_with_ghostscript

        # 要用有內容的檔案：只有空白頁的輸出會被判定為「Ghostscript 讀不到內容」。
        with open(os.path.join(PROJECT, "testdata", "plain.pdf"), "rb") as fh:
            src = self._write("ok.pdf", fh.read())
        dst = os.path.join(self.tmp.name, "fixed.pdf")
        result = _repair_with_ghostscript(src, dst, GS, 60, "qpdf 無法開啟")
        self.assertEqual(result["method"], "ghostscript")
        self.assertEqual(result["pages"], 3)
        self._check(dst, 3)


if __name__ == "__main__":
    unittest.main()
