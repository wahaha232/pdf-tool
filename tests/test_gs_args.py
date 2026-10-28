import unittest

from support import PROJECT  # noqa: F401

from pdftool.compress import build_gs_args


class BuildGsArgsTests(unittest.TestCase):
    def setUp(self):
        self.gs = r"C:\Program Files\gs\gs10.04.0\bin\gswin64c.exe"
        self.src = r"C:\work\範例 檔.pdf"
        self.dst = r"C:\work\範例 檔_compressed.pdf"

    def test_each_level_maps_to_expected_setting(self):
        cases = {
            "extreme": "/screen",
            "screen": "/screen",
            "極限": "/screen",
            "recommended": "/ebook",
            "ebook": "/ebook",
            "建議": "/ebook",
            "low": "/printer",
            "printer": "/printer",
            "低": "/printer",
        }
        for level, setting in cases.items():
            with self.subTest(level=level):
                args = build_gs_args(self.gs, self.src, self.dst, level)
                self.assertIn(f"-dPDFSETTINGS={setting}", args)

    def test_basic_structure(self):
        args = build_gs_args(self.gs, self.src, self.dst, "ebook")
        self.assertEqual(args[0], self.gs)
        self.assertIn("-sDEVICE=pdfwrite", args)
        self.assertIn("-dBATCH", args)
        self.assertIn("-dNOPAUSE", args)
        self.assertIn(f"-sOutputFile={self.dst}", args)
        self.assertEqual(args[-1], self.src)

    def test_invalid_level_raises(self):
        with self.assertRaises(ValueError):
            build_gs_args(self.gs, self.src, self.dst, "ultra")
        with self.assertRaises(ValueError):
            build_gs_args(self.gs, self.src, self.dst, "")

    def test_empty_paths_raise(self):
        with self.assertRaises(ValueError):
            build_gs_args("", self.src, self.dst, "ebook")
        with self.assertRaises(ValueError):
            build_gs_args(self.gs, "", self.dst, "ebook")
        with self.assertRaises(ValueError):
            build_gs_args(self.gs, self.src, "", "ebook")


if __name__ == "__main__":
    unittest.main()
