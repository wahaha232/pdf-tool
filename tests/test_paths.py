import os
import tempfile
import unittest

from support import PROJECT  # noqa: F401

from pdftool.paths import build_output_path, expand_pdf_paths, is_output_file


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

    def test_out_dir(self):
        out = os.path.join(self.tmp.name, "out")
        os.makedirs(out)
        self.assertEqual(
            build_output_path(self.src, "compressed", out_dir=out),
            os.path.join(out, "report_compressed.pdf"),
        )


def _touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"%PDF-1.4\n")
    return path


class ExpandPdfPathsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def test_folder_is_searched_recursively_and_sorted(self):
        b = _touch(os.path.join(self.root, "scan", "b.pdf"))
        a = _touch(os.path.join(self.root, "scan", "a.PDF"))
        sub = _touch(os.path.join(self.root, "scan", "sub", "c.pdf"))
        _touch(os.path.join(self.root, "scan", "note.txt"))
        found, skipped = expand_pdf_paths([os.path.join(self.root, "scan")])
        self.assertEqual(found, [a, b, sub])
        self.assertEqual(skipped, 0)

    def test_outputs_inside_folder_are_skipped(self):
        keep = _touch(os.path.join(self.root, "d", "report.pdf"))
        _touch(os.path.join(self.root, "d", "report_compressed.pdf"))
        _touch(os.path.join(self.root, "d", "report_unlocked(2).pdf"))
        found, skipped = expand_pdf_paths([os.path.join(self.root, "d")])
        self.assertEqual(found, [keep])
        self.assertEqual(skipped, 2)

    def test_explicit_files_kept_and_non_pdf_ignored(self):
        out = _touch(os.path.join(self.root, "x_compressed.pdf"))
        txt = _touch(os.path.join(self.root, "x.txt"))
        found, skipped = expand_pdf_paths([out, txt, os.path.join(self.root, "missing.pdf")])
        self.assertEqual((found, skipped), ([out], 0))

    def test_is_output_file(self):
        self.assertTrue(is_output_file("a_compressed.pdf"))
        self.assertTrue(is_output_file("A_UNLOCKED(12).PDF"))
        self.assertFalse(is_output_file("compressed.pdf"))
        self.assertFalse(is_output_file("a_compressed_v2.pdf"))


if __name__ == "__main__":
    unittest.main()
