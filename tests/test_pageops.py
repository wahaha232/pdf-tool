import os
import tempfile
import unittest

import pikepdf
from support import PROJECT  # noqa: F401

from pdftool.pageops import (
    extract_pages,
    format_page_list,
    merge_pdfs,
    page_set,
    parse_page_ranges,
    remove_pages,
    split_pdf,
)
from pdftool.pdfops import PasswordIncorrectError


def make_pdf(path, count, start=1, password=None):
    """每一頁的寬度是 100 + 頁號，用來辨認是哪一頁。"""
    pdf = pikepdf.new()
    for number in range(start, start + count):
        pdf.add_blank_page(page_size=(100 + number, 200))
    kwargs = {}
    if password:
        kwargs["encryption"] = pikepdf.Encryption(owner="owner", user=password)
    pdf.save(path, **kwargs)
    pdf.close()
    return path


def page_ids(path, password=""):
    with pikepdf.open(path, password=password) as pdf:
        return [int(float(page.mediabox[2])) - 100 for page in pdf.pages]


class ParsePageRangesTests(unittest.TestCase):
    def test_mixed_ranges(self):
        self.assertEqual(parse_page_ranges("1-3, 5，8-", 9), [[0, 1, 2], [4], [7, 8]])

    def test_open_start(self):
        self.assertEqual(parse_page_ranges("-2", 5), [[0, 1]])

    def test_errors(self):
        for text, count in (("", 3), ("0", 3), ("4", 3), ("3-1", 5), ("a", 3), ("1-2-3", 5)):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_page_ranges(text, count)

    def test_page_set_dedupes_and_sorts(self):
        self.assertEqual(page_set("5, 1-3, 2", 5), [0, 1, 2, 4])

    def test_format_page_list(self):
        self.assertEqual(format_page_list([0, 1, 2, 4, 6, 7]), "1-3,5,7-8")
        self.assertEqual(format_page_list([3]), "4")


class PageOpsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        self.five = make_pdf(os.path.join(self.dir, "five.pdf"), 5)

    def _out(self, name):
        return os.path.join(self.dir, name)

    def test_merge_keeps_order(self):
        other = make_pdf(self._out("other.pdf"), 2, start=11)
        dst = merge_pdfs([other, self.five], self._out("merged.pdf"))
        self.assertEqual(page_ids(dst), [11, 12, 1, 2, 3, 4, 5])

    def test_merge_needs_two(self):
        with self.assertRaises(ValueError):
            merge_pdfs([self.five], self._out("m.pdf"))

    def test_merge_asks_password(self):
        locked = make_pdf(self._out("locked.pdf"), 1, start=21, password="pw")
        asked = []
        dst = merge_pdfs([self.five, locked], self._out("m.pdf"),
                         password_provider=lambda path: asked.append(path) or "pw")
        self.assertEqual(asked, [locked])
        self.assertEqual(page_ids(dst)[-1], 21)
        with pikepdf.open(dst) as pdf:
            self.assertFalse(pdf.is_encrypted)

    def test_merge_wrong_password_leaves_no_output(self):
        locked = make_pdf(self._out("locked.pdf"), 1, password="pw")
        dst = self._out("m.pdf")
        with self.assertRaises(PasswordIncorrectError):
            merge_pdfs([self.five, locked], dst, password_provider=lambda path: "bad")
        self.assertFalse(os.path.exists(dst))

    def test_split_every(self):
        outs = split_pdf(self.five, self.dir, every=2)
        self.assertEqual([os.path.basename(p) for p in outs],
                         ["five_p1-2.pdf", "five_p3-4.pdf", "five_p5.pdf"])
        self.assertEqual([page_ids(p) for p in outs], [[1, 2], [3, 4], [5]])

    def test_split_ranges_and_name_collision(self):
        outs = split_pdf(self.five, self.dir, ranges="1, 1, 4-")
        self.assertEqual([os.path.basename(p) for p in outs],
                         ["five_p1.pdf", "five_p1(1).pdf", "five_p4-5.pdf"])
        self.assertEqual(page_ids(outs[2]), [4, 5])

    def test_split_requires_one_mode(self):
        with self.assertRaises(ValueError):
            split_pdf(self.five, self.dir)
        with self.assertRaises(ValueError):
            split_pdf(self.five, self.dir, every=0)

    def test_remove_pages(self):
        result = remove_pages(self.five, self._out("r.pdf"), "2, 4-5")
        self.assertEqual(result, {"removed": 3, "remaining": 2})
        self.assertEqual(page_ids(self._out("r.pdf")), [1, 3])

    def test_remove_all_refused(self):
        with self.assertRaises(ValueError):
            remove_pages(self.five, self._out("r.pdf"), "1-5")
        self.assertFalse(os.path.exists(self._out("r.pdf")))

    def test_extract_keeps_given_order(self):
        result = extract_pages(self.five, self._out("e.pdf"), "5, 1-2, 1")
        self.assertEqual(result, {"extracted": 3})
        self.assertEqual(page_ids(self._out("e.pdf")), [5, 1, 2])

    def test_source_untouched(self):
        with open(self.five, "rb") as fh:
            before = fh.read()
        remove_pages(self.five, self._out("r.pdf"), "1")
        with open(self.five, "rb") as fh:
            self.assertEqual(fh.read(), before)


if __name__ == "__main__":
    unittest.main()
