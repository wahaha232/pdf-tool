import os
import tempfile
import unittest

import pikepdf
from support import PROJECT  # noqa: F401
from test_pageops import make_pdf, page_ids

from pdftool.organizer import Organizer, PageRef
from pdftool.pdfops import PasswordIncorrectError
from pdftool.render import Renderer


class OrganizerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = make_pdf(os.path.join(self.tmp.name, "a.pdf"), 4)          # 頁 1-4
        self.b = make_pdf(os.path.join(self.tmp.name, "b.pdf"), 2, start=11)  # 頁 11-12
        self.org = Organizer()
        self.org.open_file(self.a)

    def ids(self):
        return [int(os.path.basename(p.source) == "b.pdf") * 10 + p.index + 1 for p in self.org.pages]

    def test_move_forward_and_backward(self):
        self.assertEqual(self.org.move([0], 3), [2])          # 第 1 頁移到第 4 頁之前
        self.assertEqual(self.ids(), [2, 3, 1, 4])
        self.assertEqual(self.org.move([2, 3], 0), [0, 1])    # 1、4 移到最前面
        self.assertEqual(self.ids(), [1, 4, 2, 3])
        self.assertEqual(self.org.move([0], 4), [3])          # 移到最後
        self.assertEqual(self.ids(), [4, 2, 3, 1])

    def test_move_noop_does_not_add_undo(self):
        self.org.move([1], 1)
        self.assertFalse(self.org.can_undo)

    def test_insert_rotate_delete_undo(self):
        self.org.insert_file(self.b, at=1)
        self.assertEqual(self.ids(), [1, 11, 12, 2, 3, 4])
        self.org.rotate([1, 2], 90)
        self.org.rotate([2], 270)
        self.assertEqual([p.rotation for p in self.org.pages[1:3]], [90, 0])
        self.org.delete([0, 5])
        self.assertEqual(self.ids(), [11, 12, 2, 3])
        self.assertTrue(self.org.undo())
        self.assertEqual(self.ids(), [1, 11, 12, 2, 3, 4])
        self.org.undo()
        self.org.undo()
        self.org.undo()
        self.assertEqual(self.ids(), [1, 2, 3, 4])
        self.assertFalse(self.org.undo())

    def test_delete_all_refused(self):
        with self.assertRaises(ValueError):
            self.org.delete([0, 1, 2, 3])

    def test_save_mixes_sources_and_rotation(self):
        self.org.insert_file(self.b)
        self.org.move([4], 0)
        self.org.rotate([0], 90)
        self.org.delete([2])
        dst = self.org.save(os.path.join(self.tmp.name, "out.pdf"))
        self.assertEqual(page_ids(dst), [11, 1, 3, 4, 12])
        with pikepdf.open(dst) as pdf:
            self.assertEqual(int(pdf.pages[0].get("/Rotate", 0)), 90)
            self.assertEqual(int(pdf.pages[1].get("/Rotate", 0)), 0)

    def test_password_remembered(self):
        locked = make_pdf(os.path.join(self.tmp.name, "locked.pdf"), 1, start=21, password="pw")
        asked = []
        self.org.insert_file(locked, password_provider=lambda path: asked.append(path) or "pw")
        dst = self.org.save(os.path.join(self.tmp.name, "out.pdf"))
        self.assertEqual(len(asked), 1)
        self.assertEqual(page_ids(dst)[-1], 21)
        with self.assertRaises(PasswordIncorrectError):
            Organizer().insert_file(locked, password_provider=lambda path: None)

    def test_page_label(self):
        self.assertEqual(PageRef(self.a, 2).label(), "a.pdf 第 3 頁")


class RendererTests(unittest.TestCase):
    def test_thumbnail_size_and_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = make_pdf(os.path.join(tmp, "a.pdf"), 1)  # 101 x 200
            renderer = Renderer()
            try:
                upright = renderer.thumbnail(path, 0, max_size=100)
                turned = renderer.thumbnail(path, 0, max_size=100, rotation=90)
            finally:
                renderer.close()
            self.assertEqual(max(upright.size), 100)
            self.assertLess(upright.size[0], upright.size[1])
            self.assertGreater(turned.size[0], turned.size[1])


if __name__ == "__main__":
    unittest.main()
