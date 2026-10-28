import os
import tempfile
import unittest

from support import PROJECT  # noqa: F401

from pdftool.signature import has_digital_signature


class DigitalSignatureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _write(self, name, payload, mode="wb"):
        path = os.path.join(self.tmp.name, name)
        with open(path, mode) as fh:
            fh.write(payload)
        return path

    def test_marker_detected(self):
        path = self._write("signed.pdf", b"%PDF-1.7\n/ByteRange [0 100 200 300]\n")
        self.assertTrue(has_digital_signature(path))

    def test_marker_across_chunk_boundary(self):
        chunk = 1024 * 1024
        payload = b"A" * (chunk - 4) + b"/ByteRange" + b"B" * 16
        path = self._write("boundary.pdf", payload)
        self.assertTrue(has_digital_signature(path))

    def test_missing_marker(self):
        path = self._write("plain.pdf", b"%PDF-1.7\n" + b"C" * 5000)
        self.assertFalse(has_digital_signature(path))

    def test_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            has_digital_signature(os.path.join(self.tmp.name, "nope.pdf"))


if __name__ == "__main__":
    unittest.main()
