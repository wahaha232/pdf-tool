import os
import tempfile
import unittest

from support import PROJECT  # noqa: F401

from pdftool.paths import build_output_path


class BuildOutputPathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = os.path.join(self.tmp.name, "report.pdf")
        with open(self.src, "wb") as fh:
            fh.write(b"%PDF-1.4\n")

    def test_same_directory_with_suffix(self):
        expected = os.path.join(self.tmp.name, "report_compressed.pdf")
        self.assertEqual(build_output_path(self.src, "compressed"), expected)

    def test_existing_output_gets_numbered(self):
        first = build_output_path(self.src, "compressed")
        with open(first, "wb") as fh:
            fh.write(b"x")
        second = build_output_path(self.src, "compressed")
        self.assertEqual(second, os.path.join(self.tmp.name, "report_compressed(1).pdf"))
        with open(second, "wb") as fh:
            fh.write(b"x")
        third = build_output_path(self.src, "compressed")
        self.assertEqual(third, os.path.join(self.tmp.name, "report_compressed(2).pdf"))

    def test_suffix_with_leading_underscore(self):
        self.assertEqual(
            build_output_path(self.src, "_unlocked"),
            os.path.join(self.tmp.name, "report_unlocked.pdf"),
        )

    def test_empty_suffix_raises(self):
        with self.assertRaises(ValueError):
            build_output_path(self.src, "")
        with self.assertRaises(ValueError):
            build_output_path(self.src, "_")

    def test_non_pdf_source_still_gets_pdf_output(self):
        src = os.path.join(self.tmp.name, "note.txt")
        with open(src, "wb") as fh:
            fh.write(b"x")
        self.assertEqual(
            build_output_path(src, "compressed"),
            os.path.join(self.tmp.name, "note_compressed.pdf"),
        )


if __name__ == "__main__":
    unittest.main()
