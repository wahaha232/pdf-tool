import unittest

from support import PROJECT  # noqa: F401

from pdftool.format import format_change_ratio, format_size, format_size_change

MB = 1024 * 1024
KB = 1024


class FormatSizeTests(unittest.TestCase):
    def test_units(self):
        self.assertEqual(format_size(0), "0 B")
        self.assertEqual(format_size(512), "512 B")
        self.assertEqual(format_size(1023), "1023 B")
        self.assertEqual(format_size(KB), "1 KB")
        self.assertEqual(format_size(350 * KB), "350 KB")
        self.assertEqual(format_size(int(1.2 * MB)), "1.2 MB")
        self.assertEqual(format_size(MB), "1 MB")

    def test_negative_raises(self):
        with self.assertRaises(ValueError):
            format_size(-1)


class FormatSizeChangeTests(unittest.TestCase):
    def test_smaller(self):
        self.assertEqual(
            format_size_change(int(1.2 * MB), 350 * KB), "1.2 MB → 350 KB（-72%）"
        )
        self.assertEqual(format_size_change(1000, 290), "1000 B → 290 B（-71%）")

    def test_larger_has_plus_sign(self):
        self.assertEqual(format_size_change(100, 200), "100 B → 200 B（+100%）")

    def test_unchanged(self):
        self.assertEqual(format_size_change(2048, 2048), "2 KB → 2 KB（0%）")

    def test_zero_before(self):
        self.assertEqual(format_size_change(0, 100), "0 B → 100 B（—）")

    def test_ratio_only(self):
        self.assertEqual(format_change_ratio(1000, 290), "-71%")
        self.assertEqual(format_change_ratio(100, 200), "+100%")

    def test_invalid(self):
        with self.assertRaises(ValueError):
            format_size_change(-1, 10)
        with self.assertRaises(ValueError):
            format_size_change(None, 10)


if __name__ == "__main__":
    unittest.main()
