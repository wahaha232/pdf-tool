import os
import sys
import tempfile
import unittest
from unittest import mock

from support import PROJECT  # noqa: F401

import pdftool.proc as compress_module  # Ghostscript 由 proc.run_process 啟動
from pdftool.compress import compress_pdf


class _FakeProcess:
    def __init__(self, output, payload):
        self._output = output
        self._payload = payload
        self.returncode = 0

    def communicate(self, timeout=None):
        with open(self._output, "wb") as fh:
            fh.write(self._payload)
        return b"", b""

    def poll(self):
        return 0

    def kill(self):
        pass


def _fake_popen(payload, captured):
    def factory(args, **kwargs):
        target = [arg for arg in args if arg.startswith("-sOutputFile=")][0]
        output = target.split("=", 1)[1]
        captured["output"] = output
        return _FakeProcess(output, payload)

    return factory


def _pdf_bytes(pages, padding=0):
    """pages 頁的空白 PDF；padding 加在頁面內容裡，用來控制檔案大小。"""
    import io

    import pikepdf

    pdf = pikepdf.new()
    for _ in range(pages):
        pdf.add_blank_page()
        if padding:
            pdf.pages[-1].Contents = pdf.make_stream(b"%" + b"x" * padding + b"\n")
    buffer = io.BytesIO()
    pdf.save(buffer, compress_streams=False)
    return buffer.getvalue()


class CompressOutputPathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = os.path.join(self.tmp.name, "a.pdf")
        self.original = _pdf_bytes(3, padding=2000)
        with open(self.src, "wb") as fh:
            fh.write(self.original)
        self.dst = os.path.join(self.tmp.name, "a_compressed.pdf")

    def test_writes_to_part_file_then_renames_to_destination(self):
        captured = {}
        with mock.patch.object(
            compress_module.subprocess, "Popen", _fake_popen(_pdf_bytes(3), captured)
        ):
            result = compress_pdf(self.src, self.dst, "ebook", sys.executable)
        self.assertEqual(captured["output"], self.dst + ".part")
        self.assertTrue(result["ok"])
        self.assertEqual(result["output"], self.dst)
        self.assertTrue(os.path.isfile(self.dst))
        self.assertFalse(os.path.exists(self.dst + ".part"))

    def test_bigger_output_keeps_source_and_writes_nothing(self):
        with mock.patch.object(
            compress_module.subprocess,
            "Popen",
            _fake_popen(_pdf_bytes(3, padding=5000), {}),
        ):
            result = compress_pdf(self.src, self.dst, "ebook", sys.executable)
        self.assertFalse(result["ok"])
        self.assertTrue(result["bigger"])
        self.assertFalse(os.path.exists(self.dst))
        self.assertFalse(os.path.exists(self.dst + ".part"))
        with open(self.src, "rb") as fh:
            self.assertEqual(fh.read(), self.original)


class CompressErrorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = os.path.join(self.tmp.name, "a.pdf")
        with open(self.src, "wb") as fh:
            fh.write(b"%PDF-1.4\n")

    def test_missing_ghostscript_raises(self):
        with self.assertRaises(FileNotFoundError):
            compress_pdf(
                self.src,
                os.path.join(self.tmp.name, "out.pdf"),
                "ebook",
                os.path.join(self.tmp.name, "gswin64c.exe"),
            )

    def test_missing_source_raises(self):
        with self.assertRaises(FileNotFoundError):
            compress_pdf(
                os.path.join(self.tmp.name, "nope.pdf"),
                os.path.join(self.tmp.name, "out.pdf"),
                "ebook",
                sys.executable,
            )

    def test_invalid_level_raises_value_error(self):
        with self.assertRaises(ValueError):
            compress_pdf(
                self.src,
                os.path.join(self.tmp.name, "out.pdf"),
                "ultra",
                sys.executable,
            )


if __name__ == "__main__":
    unittest.main()
